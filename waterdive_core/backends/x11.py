"""X11 display and input backend using mss (capture) and xdotool (mouse/keyboard)."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..actions import Action
from .base import ActionResult, DisplayBackend, require_pil

if TYPE_CHECKING:
    from PIL import Image

_X11_KEY_MAP = {
    "ctrl": "Control_L",
    "alt": "Alt_L",
    "shift": "Shift_L",
    "super": "Super_L",
    "enter": "Return",
    "escape": "Escape",
    "tab": "Tab",
    "backspace": "BackSpace",
    "delete": "Delete",
    "space": "space",
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
    "home": "Home",
    "end": "End",
    "page_up": "Page_Up",
    "page_down": "Page_Down",
    "insert": "Insert",
    "+": "plus",
    "-": "minus",
    "=": "equal",
    ",": "comma",
    ".": "period",
    "/": "slash",
    "\\": "backslash",
    ";": "semicolon",
    "'": "apostrophe",
    "`": "grave",
    "[": "bracketleft",
    "]": "bracketright",
}


def _to_xdotool_key(token: str) -> str:
    low = token.lower()
    if low in _X11_KEY_MAP:
        return _X11_KEY_MAP[low]
    if low.startswith("f") and low[1:].isdigit():
        return low.upper()
    if len(token) == 1 and token.isalpha():
        return token.lower()
    return token


class X11Backend(DisplayBackend):
    """Lightweight X11 backend: mss (or scrot/import fallback) + xdotool."""

    name = "x11"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._xdotool = shutil.which("xdotool")
        self._scrot = shutil.which("scrot")
        self._import = shutil.which("import")
        self._mss: Any = None

    def capabilities(self) -> dict[str, Any]:
        has_mss = False
        try:
            import mss  # noqa: F401

            has_mss = True
        except Exception:
            pass
        return {
            "backend": self.name,
            "display": os.environ.get("DISPLAY", ""),
            "capture": "mss" if has_mss else ("scrot" if self._scrot else ("import" if self._import else "missing")),
            "input": "xdotool" if self._xdotool else "missing",
        }

    def capture_image(self) -> Image.Image:
        pil_image = require_pil()
        # Fast path: reuse mss instance across frames (avoids X11 reconnect overhead in Game Mode).
        try:
            import mss

            if self._mss is None:
                self._mss = mss.mss()
            idx = self.monitor if self.monitor < len(self._mss.monitors) else 1
            mon = self._mss.monitors[idx]
            self._monitor_offset = (int(mon.get("left", 0)), int(mon.get("top", 0)))
            shot = self._mss.grab(mon)
            return pil_image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        except Exception:
            if self._mss is not None:
                try:
                    self._mss.close()
                except Exception:
                    pass
                self._mss = None

        # Fallback: scrot or ImageMagick import
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            tmp = tf.name
        try:
            if self._scrot:
                subprocess.run([self._scrot, "-o", tmp], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return pil_image.open(tmp).convert("RGB")
            if self._import:
                subprocess.run([self._import, "-window", "root", tmp], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return pil_image.open(tmp).convert("RGB")
        finally:
            Path(tmp).unlink(missing_ok=True)

        raise RuntimeError(
            "X11 screen capture failed. Install `mss` (pip install mss) or `scrot` / `imagemagick`."
        )

    def cursor_position(self) -> tuple[int, int]:
        if not self._xdotool:
            return self._last_cursor
        try:
            out = subprocess.check_output([self._xdotool, "getmouselocation", "--shell"], text=True, timeout=3)
            vals: dict[str, int] = {}
            for line in out.splitlines():
                if "=" in line:
                    k, _, v = line.partition("=")
                    if v.strip().isdigit():
                        vals[k.strip()] = int(v.strip())
            if "X" in vals and "Y" in vals:
                self._last_cursor = (vals["X"], vals["Y"])
        except Exception:
            pass
        return self._last_cursor

    def _run_xdo(self, *args: str) -> None:
        if not self._xdotool:
            raise RuntimeError(
                "X11 live input requires `xdotool`. Install with: "
                "sudo pacman -S xdotool (Arch/CachyOS) or sudo apt install xdotool (Ubuntu/Mint)."
            )
        subprocess.run([self._xdotool, *args], check=True, timeout=15)

    def _with_modifiers(self, mods: str | None, fn) -> None:
        mod_keys = [_to_xdotool_key(m.strip()) for m in (mods or "").split("+") if m.strip()]
        for k in mod_keys:
            self._run_xdo("keydown", k)
        try:
            fn()
        finally:
            for k in reversed(mod_keys):
                self._run_xdo("keyup", k)

    def _abs_xy(self, x: int | None, y: int | None) -> tuple[int, int]:
        ox, oy = getattr(self, "_monitor_offset", (0, 0))
        return (int(x or 0) + ox, int(y or 0) + oy)

    def _execute_live(self, action: Action) -> ActionResult:
        try:
            kind = action.kind
            if kind == "move":
                ax, ay = self._abs_xy(action.x, action.y)
                self._run_xdo("mousemove", "--sync", str(ax), str(ay))
            elif kind in {"click", "right_click", "middle_click", "double_click", "triple_click"}:
                button = {"right_click": "3", "middle_click": "2"}.get(kind, "1")
                repeat = {"double_click": "2", "triple_click": "3"}.get(kind, "1")
                cmd: list[str] = []
                if action.x is not None and action.y is not None:
                    ax, ay = self._abs_xy(action.x, action.y)
                    cmd.extend(["mousemove", "--sync", str(ax), str(ay)])
                cmd.extend(["click", "--repeat", repeat, "--delay", "25", button])
                self._with_modifiers(action.modifiers, lambda: self._run_xdo(*cmd))
            elif kind == "mouse_down":
                if action.x is not None and action.y is not None:
                    ax, ay = self._abs_xy(action.x, action.y)
                    cmd = ["mousemove", "--sync", str(ax), str(ay), "mousedown", "1"]
                else:
                    cmd = ["mousedown", "1"]
                self._run_xdo(*cmd)
            elif kind == "mouse_up":
                if action.x is not None and action.y is not None:
                    ax, ay = self._abs_xy(action.x, action.y)
                    cmd = ["mousemove", "--sync", str(ax), str(ay), "mouseup", "1"]
                else:
                    cmd = ["mouseup", "1"]
                self._run_xdo(*cmd)
            elif kind == "drag":
                sx, sy = self._abs_xy(action.x, action.y)
                ex, ey = self._abs_xy(
                    action.end_x if action.end_x is not None else action.x,
                    action.end_y if action.end_y is not None else action.y,
                )
                def _do_drag() -> None:
                    self._run_xdo("mousemove", "--sync", str(sx), str(sy), "mousedown", "1")
                    time.sleep(0.03)
                    # Intermediate step improves drag-and-drop reliability in GTK/Qt/browsers.
                    mx, my = (sx + ex) // 2, (sy + ey) // 2
                    self._run_xdo("mousemove", "--sync", str(mx), str(my))
                    time.sleep(0.025)
                    self._run_xdo("mousemove", "--sync", str(ex), str(ey), "mouseup", "1")
                self._with_modifiers(action.modifiers, _do_drag)
                self._last_cursor = (ex, ey)
            elif kind == "scroll":
                btn = {"up": "4", "down": "5", "left": "6", "right": "7"}.get((action.direction or "down").lower(), "5")
                clicks = max(1, min(50, int(action.amount or 3)))
                if action.x is not None and action.y is not None:
                    ax, ay = self._abs_xy(action.x, action.y)
                    cmd = ["mousemove", "--sync", str(ax), str(ay)]
                else:
                    cmd = []
                cmd.extend(["click", "--repeat", str(clicks), "--delay", "12", btn])
                self._run_xdo(*cmd)
            elif kind == "type":
                if action.x is not None and action.y is not None:
                    ax, ay = self._abs_xy(action.x, action.y)
                    self._run_xdo("mousemove", "--sync", str(ax), str(ay), "click", "1")
                    time.sleep(0.02)
                if action.text:
                    self._run_xdo("type", "--clearmodifiers", "--delay", "8", "--", action.text)
                if action.press_enter:
                    self._run_xdo("key", "Return")
            elif kind in {"key", "hotkey"}:
                tokens = action.keys or ([action.text] if action.text else [])
                # Keep raw uppercase only when no modifier keys are held.
                has_mod = any(t.lower() in {"ctrl", "alt", "shift", "super"} for t in tokens)
                mapped = [_to_xdotool_key(t) if (has_mod or len(t) != 1 or not t.isalpha()) else t for t in tokens if t]
                combo = "+".join(mapped)
                if combo:
                    self._run_xdo("key", "--repeat", str(max(1, min(100, action.repeat))), "--delay", "30", combo)
            elif kind == "key_down":
                tokens = action.keys or ([action.text] if action.text else [])
                for t in tokens:
                    self._run_xdo("keydown", _to_xdotool_key(t))
            elif kind == "key_up":
                tokens = action.keys or ([action.text] if action.text else [])
                for t in tokens:
                    self._run_xdo("keyup", _to_xdotool_key(t))
            elif kind == "hold_key":
                tokens = action.keys or ([action.text] if action.text else [])
                xkeys = [_to_xdotool_key(t) for t in tokens if t]
                for k in xkeys:
                    self._run_xdo("keydown", k)
                try:
                    time.sleep(max(0.05, min(30.0, float(action.seconds))))
                finally:
                    for k in reversed(xkeys):
                        self._run_xdo("keyup", k)
            else:
                return ActionResult(ok=False, message=f"Unsupported X11 action: {kind}", is_error=True)
            return ActionResult(ok=True, message=f"[X11] {action.summary()}")
        except Exception as exc:
            return ActionResult(ok=False, message=f"X11 error: {exc}", is_error=True)
