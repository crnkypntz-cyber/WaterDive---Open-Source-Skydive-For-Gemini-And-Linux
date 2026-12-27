"""Unified desktop action model, coordinate scaling, safety checks, and JSONL audit log."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Action:
    """Provider-agnostic desktop action executed by an X11, Wayland, or mock backend.

    All coordinates stored on `Action` are in real display pixel space (top-left origin),
    after any normalization (Gemini 0-999) or screenshot-to-display scaling (Claude).
    """

    kind: str
    x: int | None = None
    y: int | None = None
    end_x: int | None = None
    end_y: int | None = None
    region: tuple[int, int, int, int] | None = None
    text: str | None = None
    keys: list[str] = field(default_factory=list)
    modifiers: str | None = None
    direction: str | None = None
    amount: int = 3
    repeat: int = 1
    seconds: float = 1.0
    press_enter: bool = False
    intent: str = ""
    safety_decision: str = "allowed"  # allowed | require_confirmation | blocked
    safety_reason: str = ""
    source_provider: str = ""
    source_tool_name: str = ""
    call_id: str = ""

    def summary(self) -> str:
        """Concise human-readable description for GUI logs, TTS, and confirmation prompts."""
        loc = f" at ({self.x}, {self.y})" if self.x is not None and self.y is not None else ""
        if self.kind in {"click", "double_click", "triple_click", "right_click", "middle_click", "move"}:
            base = f"{self.kind.replace('_', ' ')}{loc}"
            if self.modifiers:
                base += f" [{self.modifiers}]"
        elif self.kind == "drag":
            base = f"drag ({self.x}, {self.y}) -> ({self.end_x}, {self.end_y})"
        elif self.kind == "type":
            preview = (self.text or "").replace("\n", "\\n")
            if len(preview) > 60:
                preview = preview[:57] + "..."
            base = f"type \"{preview}\"" + (" + Enter" if self.press_enter else "")
        elif self.kind in {"key", "hotkey", "hold_key"}:
            combo = "+".join(self.keys) if self.keys else (self.text or "")
            base = f"{self.kind.replace('_', ' ')} {combo}"
            if self.repeat > 1:
                base += f" x{self.repeat}"
            if self.kind == "hold_key":
                base += f" ({self.seconds:.1f}s)"
        elif self.kind == "scroll":
            base = f"scroll {self.direction or 'down'} {self.amount}{loc}"
        elif self.kind == "wait":
            base = f"wait {self.seconds:.1f}s"
        elif self.kind == "zoom" and self.region:
            base = f"zoom region {self.region}"
        elif self.kind == "annotate":
            base = f"highlight{loc}: {self.text or self.intent}"
        else:
            base = f"{self.kind}{loc}"
        return base

    def spoken_summary(self) -> str:
        """Short phrase suitable for TTS narration."""
        if self.intent:
            clean = self.intent.strip()
            return clean if len(clean) <= 140 else clean[:137] + "..."
        if self.kind == "click":
            return "Clicking."
        if self.kind == "type":
            return "Typing."
        if self.kind == "scroll":
            return f"Scrolling {self.direction or 'down'}."
        if self.kind in {"key", "hotkey"}:
            return f"Pressing {' '.join(self.keys) or self.text or 'key'}."
        if self.kind == "screenshot":
            return ""
        if self.kind == "zoom":
            return "Zooming in."
        return self.summary()


def denormalize_coord(value: float | int, extent: int, scale: int = 1000) -> int:
    """Convert a normalized coordinate (0..999 / 0..1000) into clamped display pixels."""
    if extent <= 1:
        return 0
    px = int(round((float(value) / float(scale)) * extent))
    return max(0, min(extent - 1, px))


def scale_coord(
    value: float | int,
    source_extent: int,
    target_extent: int,
    *,
    strict: bool = False,
) -> int:
    """Convert a screenshot-space pixel coordinate into real display pixels."""
    if source_extent <= 0 or target_extent <= 0:
        return 0
    val = float(value)
    if strict and (val < 0 or val >= source_extent):
        raise ValueError(f"Coordinate {value} is outside screenshot extent {source_extent}")
    px = int(round(val * (target_extent / source_extent)))
    return max(0, min(target_extent - 1, px))


def parse_key_combo(raw: str | list[str]) -> list[str]:
    """Normalize key names/combos like 'ctrl+shift+s' or ['Control', 'c'] into canonical tokens."""
    if isinstance(raw, str):
        stripped = raw.strip()
        if stripped in {"+", "-", " "}:
            parts = ["space" if stripped == " " else stripped]
        else:
            parts = [p.strip() for p in stripped.replace("-", "+").split("+") if p.strip()]
    else:
        parts = [str(p).strip() for p in raw if str(p).strip()]
    aliases = {
        "cmd": "super",
        "command": "super",
        "meta": "super",
        "win": "super",
        "windows": "super",
        "super_l": "super",
        "control": "ctrl",
        "control_l": "ctrl",
        "control_r": "ctrl",
        "ctl": "ctrl",
        "alt_l": "alt",
        "alt_r": "alt",
        "option": "alt",
        "shift_l": "shift",
        "shift_r": "shift",
        "esc": "escape",
        "return": "enter",
        "del": "delete",
        "bs": "backspace",
        "spacebar": "space",
        "pgup": "page_up",
        "pgdn": "page_down",
        "pageup": "page_up",
        "pagedown": "page_down",
        "arrowup": "up",
        "arrowdown": "down",
        "arrowleft": "left",
        "arrowright": "right",
        "arrow_up": "up",
        "arrow_down": "down",
        "arrow_left": "left",
        "arrow_right": "right",
        "up_arrow": "up",
        "down_arrow": "down",
        "left_arrow": "left",
        "right_arrow": "right",
    }
    normalized: list[str] = []
    for p in parts:
        low = p.lower()
        normalized.append(aliases.get(low, p if len(p) == 1 else low))
    return normalized


_SENSITIVE_TEXT_HINTS = (
    "rm -rf",
    "sudo ",
    "mkfs",
    "dd if=",
    "shutdown",
    "reboot",
    "passwd",
    "chmod 777",
    "curl | sh",
    "curl|sh",
)

_CRITICAL_KEY_COMBOS = {
    frozenset({"ctrl", "alt", "delete"}),
    frozenset({"ctrl", "alt", "f1"}),
    frozenset({"ctrl", "alt", "f2"}),
}

_SENSITIVE_KEY_COMBOS = _CRITICAL_KEY_COMBOS | {
    frozenset({"ctrl", "q"}),
}


def classify_action_safety(
    action: Action,
    *,
    always_confirm_mutating: bool = False,
    game_mode: bool = False,
) -> tuple[str, str]:
    """Classify an action as allowed, require_confirmation, or blocked.

    In `game_mode`, keyboard and mouse inputs execute immediately without asking for
    confirmation (while still blocking upstream policy blocks and destructive commands).
    """
    if action.safety_decision == "blocked":
        return "blocked", action.safety_reason or "Blocked by model safety policy"
    if action.safety_decision == "require_confirmation" and not game_mode:
        return "require_confirmation", action.safety_reason or "Flagged by model safety policy"

    if action.kind in {"screenshot", "cursor_position", "zoom", "wait", "move", "annotate"}:
        return "allowed", ""

    if action.kind == "type" and action.text:
        lower = action.text.lower()
        for hint in _SENSITIVE_TEXT_HINTS:
            if hint in lower:
                return "require_confirmation", f"Text contains potentially destructive command: {hint.strip()!r}"

    if action.kind in {"key", "hotkey"}:
        combo = frozenset(k.lower() for k in action.keys)
        restricted = _CRITICAL_KEY_COMBOS if game_mode else _SENSITIVE_KEY_COMBOS
        if combo in restricted:
            return "require_confirmation", f"Sensitive shortcut: {'+'.join(action.keys)}"

    if always_confirm_mutating and not game_mode:
        return "require_confirmation", f"Confirmation mode active for {action.kind}"

    return "allowed", ""


class AuditLogger:
    """Thread-safe append-only JSONL logger for all WaterDive steps and actions."""

    def __init__(self, path: str | Path = "waterdive_audit.jsonl") -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def log(self, event: str, payload: dict[str, Any] | None = None, action: Action | None = None) -> None:
        record: dict[str, Any] = {
            "ts": round(time.time(), 3),
            "event": event,
        }
        if action is not None:
            record["action"] = asdict(action)
        if payload:
            record.update(payload)
        line = json.dumps(record, ensure_ascii=False)
        with self._lock:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as f:
                    f.write(line + "\n")
            except OSError:
                pass
