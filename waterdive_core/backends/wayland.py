"""Wayland display and input backend using grim/spectacle/gnome-screenshot + ydotool/wtype/dotool."""

from __future__ import annotations

import json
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

# Minimal Linux evdev keycode map for `ydotool key <code>:1 <code>:0`
_EVDEV_CODES: dict[str, int] = {
    "escape": 1,
    "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "8": 9, "9": 10, "0": 11,
    "-": 12, "=": 13, "backspace": 14, "tab": 15,
    "q": 16, "w": 17, "e": 18, "r": 19, "t": 20, "y": 21, "u": 22, "i": 23, "o": 24, "p": 25,
    "[": 26, "]": 27, "enter": 28, "ctrl": 29,
    "a": 30, "s": 31, "d": 32, "f": 33, "g": 34, "h": 35, "j": 36, "k": 37, "l": 38,
    ";": 39, "'": 40, "`": 41, "shift": 42, "\\": 43,
    "z": 44, "x": 45, "c": 46, "v": 47, "b": 48, "n": 49, "m": 50,
    ",": 51, ".": 52, "/": 53, "alt": 56, "space": 57, "capslock": 58,
    "f1": 59, "f2": 60, "f3": 61, "f4": 62, "f5": 63, "f6": 64,
    "f7": 65, "f8": 66, "f9": 67, "f10": 68, "f11": 87, "f12": 88,
    "home": 102, "up": 103, "page_up": 104, "left": 105, "right": 106,
    "end": 107, "down": 108, "page_down": 109, "insert": 110, "delete": 111,
    "super": 125,
}

_WTYPE_KEY_MAP: dict[str, str] = {
    "enter": "Return",
    "escape": "Escape",
    "backspace": "BackSpace",
    "tab": "Tab",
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
    "super": "logo",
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

_YDOTOOL_BTN = {
    "left": "0xC0",
    "right": "0xC1",
    "middle": "0xC2",
}


class WaylandBackend(DisplayBackend):
    """Native Wayland backend for Hyprland, Sway, Niri, KDE Plasma, and GNOME.

    Capture priority: grim (wlroots) -> spectacle (KDE) -> gnome-screenshot (GNOME).
    Input priority: ydotool (universal via ydotoold/uinput) + wtype (fast wlroots typing).
    """

    name = "wayland"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._grim = shutil.which("grim")
        self._spectacle = shutil.which("spectacle")
        self._gnome_shot = shutil.which("gnome-screenshot")
        self._ydotool = shutil.which("ydotool")
        self._wtype = shutil.which("wtype")
        self._dotool = shutil.which("dotool")
        self._hyprctl = shutil.which("hyprctl")
        self._swaymsg = shutil.which("swaymsg")
        self._cached_output: str | None = None
        self._output_probed = False

    def _detect_compositor(self) -> str:
        if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
            return "hyprland"
        if os.environ.get("SWAYSOCK"):
            return "sway"
        desktop = (os.environ.get("XDG_CURRENT_DESKTOP") or "").lower()
        if "kde" in desktop or "plasma" in desktop:
            return "kde"
        if "gnome" in desktop:
            return "gnome"
        return desktop or "wayland"

    def _select_wlroots_output(self) -> str | None:
        """Pick and cache the target monitor output name on Hyprland/Sway."""
        if self._output_probed:
            return self._cached_output
        self._output_probed = True
        try:
            if self._hyprctl and os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
                data = json.loads(subprocess.check_output([self._hyprctl, "monitors", "-j"], text=True, timeout=3))
                if data:
                    idx = min(len(data) - 1, max(0, self.monitor - 1))
                    self._cached_output = str(data[idx].get("name", "")) or None
                    return self._cached_output
            if self._swaymsg and os.environ.get("SWAYSOCK"):
                data = json.loads(subprocess.check_output([self._swaymsg, "-t", "get_outputs"], text=True, timeout=3))
                active = [o for o in data if o.get("active")]
                if active:
                    idx = min(len(active) - 1, max(0, self.monitor - 1))
                    self._cached_output = str(active[idx].get("name", "")) or None
                    return self._cached_output
        except Exception:
            pass
        return None

    def _ydotoold_ready(self) -> bool:
        if not self._ydotool:
            return False
        sock = os.environ.get("YDOTOOL_SOCKET")
        if sock:
            return Path(sock).exists()
        for candidate in (
            Path(os.environ.get("XDG_RUNTIME_DIR", "")) / ".ydotool_socket",
            Path("/tmp/.ydotool_socket"),
        ):
            if str(candidate) and candidate.exists():
                return True
        return False

    def capabilities(self) -> dict[str, Any]:
        capture = "grim" if self._grim else ("spectacle" if self._spectacle else ("gnome-screenshot" if self._gnome_shot else "missing"))
        inp_parts = []
        if self._ydotool:
            inp_parts.append("ydotool" + ("" if self._ydotoold_ready() else " (start ydotoold)"))
        if self._wtype:
            inp_parts.append("wtype")
        if self._dotool:
            inp_parts.append("dotool")
        return {
            "backend": self.name,
            "compositor": self._detect_compositor(),
            "wayland_display": os.environ.get("WAYLAND_DISPLAY", ""),
            "capture": capture,
            "input": ", ".join(inp_parts) if inp_parts else "missing",
        }

    def capture_image(self) -> Image.Image:
        import io

        pil_image = require_pil()
        if self._grim:
            output = self._select_wlroots_output()
            base_cmd = [self._grim]
            if output:
                base_cmd.extend(["-o", output])
            # Fast zero-disk path: uncompressed PNG level 0 straight to stdout for real-time games.
            try:
                proc = subprocess.run(
                    [*base_cmd, "-t", "png", "-l", "0", "-"],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    timeout=5,
                )
                if proc.stdout:
                    return pil_image.open(io.BytesIO(proc.stdout)).convert("RGB")
            except Exception:
                pass

        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            tmp = tf.name
        try:
            if self._grim:
                cmd = [self._grim]
                output = self._select_wlroots_output()
                if output:
                    cmd.extend(["-o", output])
                cmd.append(tmp)
                subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
                return pil_image.open(tmp).convert("RGB")
            if self._spectacle:
                subprocess.run(
                    [self._spectacle, "-b", "-n", "-o", tmp],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                )
                return pil_image.open(tmp).convert("RGB")
            if self._gnome_shot:
                subprocess.run(
                    [self._gnome_shot, "-f", tmp],
                    check=True,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=10,
                )
                return pil_image.open(tmp).convert("RGB")
        finally:
            Path(tmp).unlink(missing_ok=True)

        raise RuntimeError(
            "Wayland screen capture failed. Install one of:\n"
            "  - Hyprland/Sway/wlroots: grim\n"
            "  - KDE Plasma: spectacle\n"
            "  - GNOME: gnome-screenshot"
        )

    def cursor_position(self) -> tuple[int, int]:
        if self._hyprctl and os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
            try:
                out = subprocess.check_output([self._hyprctl, "cursorpos"], text=True, timeout=2).strip()
                x_s, _, y_s = out.partition(",")
                self._last_cursor = (int(x_s.strip()), int(y_s.strip()))
            except Exception:
                pass
        return self._last_cursor

    def _run_ydotool(self, *args: str) -> None:
        if not self._ydotool:
            raise RuntimeError(
                "Wayland pointer control requires `ydotool` (plus running `ydotoold` daemon). "
                "Install: sudo pacman -S ydotool (Arch/CachyOS) or sudo apt install ydotool (Ubuntu/Mint)."
            )
        subprocess.run([self._ydotool, *args], check=True, timeout=15)

    def _move_abs(self, x: int, y: int) -> None:
        if self._ydotool:
            self._run_ydotool("mousemove", "--absolute", "-x", str(x), "-y", str(y))
        elif self._dotool:
            subprocess.run([self._dotool], input=f"mouseto {x} {y}\n", text=True, check=True, timeout=10)
        else:
            raise RuntimeError("No Wayland pointer driver found. Install `ydotool` (recommended) or `dotool`.")
        self._last_cursor = (x, y)

    def _send_key_combo_ydotool(self, keys: list[str], *, hold_seconds: float = 0.0) -> None:
        codes = [_EVDEV_CODES.get(k.lower()) for k in keys]
        if not codes or any(c is None for c in codes):
            raise RuntimeError(f"Unsupported evdev key token in {keys}. Install `wtype` for full keysym support.")
        down = [f"{c}:1" for c in codes if c is not None]
        up = [f"{c}:0" for c in reversed(codes) if c is not None]
        if hold_seconds > 0:
            self._run_ydotool("key", *down)
            try:
                time.sleep(min(30.0, hold_seconds))
            finally:
                self._run_ydotool("key", *up)
        else:
            self._run_ydotool("key", *down, *up)

    def _send_key_combo_wtype(self, keys: list[str]) -> None:
        assert self._wtype is not None
        mods: list[str] = []
        regular: list[str] = []
        for k in keys:
            low = k.lower()
            if low in {"ctrl", "alt", "shift", "super"}:
                mods.append("logo" if low == "super" else low)
            else:
                regular.append(_WTYPE_KEY_MAP.get(low, low if (mods and len(k) == 1 and k.isalpha()) else k))
        cmd = [self._wtype]
        for m in mods:
            cmd.extend(["-M", m])
        for r in regular:
            cmd.extend(["-k", r])
        for m in reversed(mods):
            cmd.extend(["-m", m])
        subprocess.run(cmd, check=True, timeout=10)

    def _with_modifiers(self, mods: str | None, fn) -> None:
        mod_tokens = [m.strip().lower() for m in (mods or "").split("+") if m.strip()]
        codes = [_EVDEV_CODES[m] for m in mod_tokens if m in _EVDEV_CODES]
        if codes and self._ydotool:
            self._run_ydotool("key", *(f"{c}:1" for c in codes))
        try:
            fn()
        finally:
            if codes and self._ydotool:
                self._run_ydotool("key", *(f"{c}:0" for c in reversed(codes)))

    def _execute_live(self, action: Action) -> ActionResult:
        try:
            kind = action.kind
            if kind == "move":
                self._move_abs(action.x or 0, action.y or 0)
            elif kind in {"click", "right_click", "middle_click", "double_click", "triple_click"}:
                if action.x is not None and action.y is not None:
                    self._move_abs(action.x, action.y)
                btn_key = {"right_click": "right", "middle_click": "middle"}.get(kind, "left")
                repeat = {"double_click": 2, "triple_click": 3}.get(kind, 1)
                def _do_click() -> None:
                    if self._ydotool:
                        code = _YDOTOOL_BTN[btn_key]
                        self._run_ydotool("click", "--repeat", str(repeat), "--next-delay", "30", code)
                    elif self._dotool:
                        cmd = "\n".join(f"click {btn_key}" for _ in range(repeat)) + "\n"
                        subprocess.run([self._dotool], input=cmd, text=True, check=True, timeout=10)
                    else:
                        raise RuntimeError("No Wayland click driver found. Install `ydotool` or `dotool`.")
                self._with_modifiers(action.modifiers, _do_click)
            elif kind == "mouse_down":
                if action.x is not None and action.y is not None:
                    self._move_abs(action.x, action.y)
                self._run_ydotool("click", "0x40")
            elif kind == "mouse_up":
                if action.x is not None and action.y is not None:
                    self._move_abs(action.x, action.y)
                self._run_ydotool("click", "0x80")
            elif kind == "drag":
                sx, sy = action.x or 0, action.y or 0
                ex = action.end_x if action.end_x is not None else sx
                ey = action.end_y if action.end_y is not None else sy
                def _do_drag() -> None:
                    self._move_abs(sx, sy)
                    time.sleep(0.02)
                    self._run_ydotool("click", "0x40")
                    time.sleep(0.03)
                    self._move_abs((sx + ex) // 2, (sy + ey) // 2)
                    time.sleep(0.025)
                    self._move_abs(ex, ey)
                    time.sleep(0.025)
                    self._run_ydotool("click", "0x80")
                self._with_modifiers(action.modifiers, _do_drag)
                self._last_cursor = (ex, ey)
            elif kind == "scroll":
                if action.x is not None and action.y is not None:
                    self._move_abs(action.x, action.y)
                amt = max(1, min(30, int(action.amount or 3)))
                d = (action.direction or "down").lower()
                if self._ydotool:
                    if d == "up":
                        self._run_ydotool("mousemove", "--wheel", "-x", "0", "-y", str(amt))
                    elif d == "down":
                        self._run_ydotool("mousemove", "--wheel", "-x", "0", "-y", str(-amt))
                    elif d == "left":
                        self._run_ydotool("mousemove", "--wheel", "-x", str(-amt), "-y", "0")
                    else:
                        self._run_ydotool("mousemove", "--wheel", "-x", str(amt), "-y", "0")
                elif self._dotool:
                    wheel_cmd = f"wheel {amt}\n" if d == "up" else (f"wheel {-amt}\n" if d == "down" else (f"hwheel {-amt}\n" if d == "left" else f"hwheel {amt}\n"))
                    subprocess.run([self._dotool], input=wheel_cmd, text=True, check=True, timeout=10)
                else:
                    raise RuntimeError("No Wayland scroll driver found. Install `ydotool` or `dotool`.")
            elif kind == "type":
                if action.x is not None and action.y is not None:
                    self._move_abs(action.x, action.y)
                    if self._ydotool:
                        self._run_ydotool("click", _YDOTOOL_BTN["left"])
                        time.sleep(0.03)
                if action.text:
                    typed = False
                    if self._wtype:
                        try:
                            subprocess.run([self._wtype, "--", action.text], check=True, timeout=15)
                            typed = True
                        except subprocess.CalledProcessError:
                            if not (self._ydotool or self._dotool):
                                raise
                    if not typed:
                        if self._ydotool:
                            try:
                                self._run_ydotool("type", "--key-delay", "10", "--", action.text)
                            except subprocess.CalledProcessError:
                                self._run_ydotool("type", "--", action.text)
                        elif self._dotool:
                            subprocess.run([self._dotool], input=f"type {action.text}\n", text=True, check=True, timeout=15)
                        else:
                            raise RuntimeError("Install `wtype` or `ydotool` to type on Wayland.")
                if action.press_enter:
                    sent_enter = False
                    if self._wtype:
                        try:
                            self._send_key_combo_wtype(["enter"])
                            sent_enter = True
                        except subprocess.CalledProcessError:
                            if not self._ydotool:
                                raise
                    if not sent_enter:
                        self._send_key_combo_ydotool(["enter"])
            elif kind in {"key", "hotkey"}:
                tokens = action.keys or ([action.text] if action.text else [])
                for _ in range(max(1, min(100, action.repeat))):
                    sent_key = False
                    if self._wtype:
                        try:
                            self._send_key_combo_wtype(tokens)
                            sent_key = True
                        except subprocess.CalledProcessError:
                            if not self._ydotool:
                                raise
                    if not sent_key:
                        self._send_key_combo_ydotool(tokens)
            elif kind == "hold_key":
                tokens = action.keys or ([action.text] if action.text else [])
                self._send_key_combo_ydotool(tokens, hold_seconds=max(0.05, min(30.0, float(action.seconds))))
            elif kind in {"key_down", "key_up"}:
                tokens = action.keys or ([action.text] if action.text else [])
                suffix = ":1" if kind == "key_down" else ":0"
                codes = [f"{_EVDEV_CODES[k.lower()]}{suffix}" for k in tokens if k.lower() in _EVDEV_CODES]
                if codes:
                    self._run_ydotool("key", *codes)
            else:
                return ActionResult(ok=False, message=f"Unsupported Wayland action: {kind}", is_error=True)
            return ActionResult(ok=True, message=f"[Wayland] {action.summary()}")
        except Exception as exc:
            hint = ""
            if "ydotool" in str(exc).lower() and not self._ydotoold_ready():
                hint = " (Hint: start `ydotoold` and ensure your user is in the `input` group with /dev/uinput access.)"
            return ActionResult(ok=False, message=f"Wayland error: {exc}{hint}", is_error=True)
