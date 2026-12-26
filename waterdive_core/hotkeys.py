"""Lightweight tap-to-speak hotkey support (default: Right Alt) for Wayland and X11."""

from __future__ import annotations

import selectors
import threading
import time
from typing import Callable

# Linux evdev key codes (from linux/input-event-codes.h)
EVDEV_KEY_CODES: dict[str, int] = {
    "right_alt": 100,    # KEY_RIGHTALT (AltGr on international layouts)
    "left_alt": 56,      # KEY_LEFTALT
    "right_ctrl": 97,    # KEY_RIGHTCTRL
    "left_ctrl": 29,     # KEY_LEFTCTRL
    "right_super": 126,  # KEY_RIGHTMETA
    "f8": 66,
    "f9": 67,
    "f10": 68,
    "f12": 88,
    "scroll_lock": 70,
    "pause": 119,
    "insert": 110,
}

# Human-friendly display labels
KEY_LABELS: dict[str, str] = {
    "right_alt": "Right Alt",
    "left_alt": "Left Alt",
    "right_ctrl": "Right Ctrl",
    "left_ctrl": "Left Ctrl",
    "right_super": "Right Super",
    "f8": "F8",
    "f9": "F9",
    "f10": "F10",
    "f12": "F12",
    "scroll_lock": "Scroll Lock",
    "pause": "Pause",
    "insert": "Insert",
    "off": "Off",
}

# X11 keysym / XKB nativeVirtualKey values for fallback in-window matching
_QT_VIRTUAL_KEYS: dict[str, set[int]] = {
    "right_alt": {0xFFEA, 0xFE03, 0xFE04},  # XK_Alt_R, XK_ISO_Level3_Shift (AltGr), XK_ISO_Level5_Shift
    "left_alt": {0xFFE9},
    "right_ctrl": {0xFFE4},
    "left_ctrl": {0xFFE3},
    "right_super": {0xFFEC},
    "scroll_lock": {0xFF14},
    "pause": {0xFF13},
    "insert": {0xFF63},
    "f8": {0xFFC5},
    "f9": {0xFFC6},
    "f10": {0xFFC7},
    "f12": {0xFFC9},
}

DEFAULT_PTT_KEY = "right_alt"


def normalize_ptt_key(raw: str | None) -> str:
    """Normalize user-supplied key strings like 'Right Alt', 'alt_r', 'altgr' -> 'right_alt'."""
    if not raw:
        return DEFAULT_PTT_KEY
    norm = raw.strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "alt_r": "right_alt",
        "ralt": "right_alt",
        "altgr": "right_alt",
        "alt_gr": "right_alt",
        "alt_l": "left_alt",
        "lalt": "left_alt",
        "ctrl_r": "right_ctrl",
        "rctrl": "right_ctrl",
        "ctrl_l": "left_ctrl",
        "lctrl": "left_ctrl",
        "meta_r": "right_super",
        "super_r": "right_super",
        "none": "off",
        "disabled": "off",
    }
    norm = aliases.get(norm, norm)
    return norm if (norm in EVDEV_KEY_CODES or norm == "off") else DEFAULT_PTT_KEY


def ptt_key_label(key_name: str) -> str:
    norm = normalize_ptt_key(key_name)
    return KEY_LABELS.get(norm, norm)


def matches_qt_ptt_key(event, key_name: str = DEFAULT_PTT_KEY) -> bool:
    """Return True if a PySide6 QKeyEvent matches the configured tap-to-speak key.

    Checks Linux evdev+8 nativeScanCode (so Right Alt = 108 matches even when mapped to AltGr)
    and X11 nativeVirtualKey keysyms.
    """
    norm = normalize_ptt_key(key_name)
    if norm == "off":
        return False
    evdev_code = EVDEV_KEY_CODES.get(norm)
    try:
        sc = int(event.nativeScanCode())
        if evdev_code is not None and sc == evdev_code + 8:
            return True
    except Exception:
        pass
    try:
        vk = int(event.nativeVirtualKey())
        if vk in _QT_VIRTUAL_KEYS.get(norm, set()):
            return True
    except Exception:
        pass
    if norm == "right_alt":
        try:
            from PySide6.QtCore import Qt

            if event.key() in {Qt.Key.Key_AltGr, Qt.Key.Key_Mode_switch}:
                return True
        except Exception:
            pass
    return False


class TapDetector:
    """Detects a clean solo tap on a single key (ignores chords like Right Alt + Tab)."""

    def __init__(self, target_code: int, *, max_tap_seconds: float = 0.65) -> None:
        self.target_code = target_code
        self.max_tap_seconds = max_tap_seconds
        self._down_at: float | None = None
        self._chorded = False

    def handle_key(self, code: int, value: int, now: float | None = None) -> bool:
        """Process a Linux key event (value: 0=up, 1=down, 2=repeat).

        Returns True exactly once when a clean solo tap completes.
        """
        ts = time.monotonic() if now is None else now
        if code == self.target_code:
            if value == 1:
                self._down_at = ts
                self._chorded = False
            elif value == 0:
                was_tap = (
                    self._down_at is not None
                    and not self._chorded
                    and (ts - self._down_at) <= self.max_tap_seconds
                )
                self._down_at = None
                self._chorded = False
                return was_tap
        elif value == 1 and self._down_at is not None:
            # Another key was pressed while holding target_code -> treat as chord, not tap.
            self._chorded = True
        return False


def detect_global_hotkey_support() -> str:
    """Report whether system-wide tap-to-speak listening is available."""
    try:
        import evdev
    except ImportError:
        return "window-only (install optional `evdev` for global Right Alt)"

    readable = 0
    for path in evdev.list_devices():
        try:
            dev = evdev.InputDevice(path)
            caps = dev.capabilities().get(evdev.ecodes.EV_KEY, [])
            if evdev.ecodes.KEY_RIGHTALT in caps:
                readable += 1
            dev.close()
        except Exception:
            continue
    if readable > 0:
        return f"global (evdev, {readable} keyboard(s))"
    return "window-only (add user to `input` group for global Right Alt)"


class GlobalHotkeyListener:
    """Watches Linux /dev/input keyboard devices via evdev for a clean tap-to-speak keypress.

    Works on BOTH Wayland (Hyprland, Sway, KDE, GNOME) and X11 with zero busy-polling.
    Degrades silently to window-only Qt handling if `evdev` or permissions are missing.
    """

    def __init__(
        self,
        on_tap: Callable[[], None],
        *,
        key_name: str = DEFAULT_PTT_KEY,
        max_tap_seconds: float = 0.65,
    ) -> None:
        self.key_name = normalize_ptt_key(key_name)
        self.on_tap = on_tap
        self.max_tap_seconds = max_tap_seconds
        self.active = False
        self.status_message = "disabled"

        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._devices: list = []

    def start(self) -> bool:
        """Start background listener. Returns True if global listening is active."""
        if self.key_name == "off":
            self.status_message = "disabled"
            return False
        target_code = EVDEV_KEY_CODES.get(self.key_name)
        if target_code is None:
            self.status_message = f"unsupported key: {self.key_name}"
            return False

        try:
            import evdev
        except ImportError:
            self.status_message = f"window-only ({ptt_key_label(self.key_name)}; install `evdev` for global)"
            return False

        devices = []
        for path in evdev.list_devices():
            try:
                dev = evdev.InputDevice(path)
                keys = dev.capabilities().get(evdev.ecodes.EV_KEY, [])
                if target_code in keys:
                    devices.append(dev)
                else:
                    dev.close()
            except Exception:
                continue

        if not devices:
            self.status_message = (
                f"window-only ({ptt_key_label(self.key_name)}; add user to `input` group for global)"
            )
            return False

        self._devices = devices
        self._stop_event.clear()
        self.active = True
        self.status_message = f"global ({ptt_key_label(self.key_name)} via evdev)"
        self._thread = threading.Thread(
            target=self._loop,
            args=(target_code,),
            name="waterdive-hotkey",
            daemon=True,
        )
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop_event.set()
        self.active = False
        for dev in self._devices:
            try:
                dev.close()
            except Exception:
                pass
        self._devices = []

    def _loop(self, target_code: int) -> None:
        import evdev

        detector = TapDetector(target_code, max_tap_seconds=self.max_tap_seconds)
        sel = selectors.DefaultSelector()
        for dev in self._devices:
            try:
                sel.register(dev, selectors.EVENT_READ)
            except Exception:
                continue

        try:
            while not self._stop_event.is_set():
                events = sel.select(timeout=0.3)
                for key, _mask in events:
                    dev = key.fileobj
                    try:
                        for ev in dev.read():
                            if ev.type == evdev.ecodes.EV_KEY:
                                if detector.handle_key(ev.code, ev.value):
                                    try:
                                        self.on_tap()
                                    except Exception:
                                        pass
                    except OSError:
                        try:
                            sel.unregister(dev)
                        except Exception:
                            pass
        finally:
            sel.close()
