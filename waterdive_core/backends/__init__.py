"""Display backend session detection and factory."""

from __future__ import annotations

import os
from typing import Any

from ..config import Config
from .base import ActionResult, DisplayBackend, ScreenFrame
from .mock import MockBackend
from .wayland import WaylandBackend
from .x11 import X11Backend

__all__ = [
    "ActionResult",
    "DisplayBackend",
    "MockBackend",
    "ScreenFrame",
    "WaylandBackend",
    "X11Backend",
    "create_backend",
    "detect_session_type",
]


def detect_session_type() -> str:
    """Detect whether the current Linux session is Wayland, X11, or headless."""
    session = (os.environ.get("XDG_SESSION_TYPE") or "").strip().lower()
    if session in {"wayland", "x11"}:
        return session
    if os.environ.get("WAYLAND_DISPLAY"):
        return "wayland"
    if os.environ.get("DISPLAY"):
        return "x11"
    return "mock"


def create_backend(config: Config) -> DisplayBackend:
    """Instantiate the requested or auto-detected display backend."""
    common: dict[str, Any] = {
        "monitor": config.monitor,
        "max_width": config.max_image_width,
        "max_height": config.max_image_height,
        "jpeg_quality": config.jpeg_quality,
        "fast_resize": config.game_mode != "off" or config.action_speed == "fast",
    }
    if config.image_path:
        return MockBackend(image_path=config.image_path, **common)

    choice = config.display_backend.strip().lower()
    if choice == "auto":
        choice = detect_session_type()

    if choice == "wayland":
        return WaylandBackend(**common)
    if choice == "x11":
        return X11Backend(**common)
    return MockBackend(**common)
