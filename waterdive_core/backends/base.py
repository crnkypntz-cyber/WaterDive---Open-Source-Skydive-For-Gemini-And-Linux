"""Base abstractions and image-scaling utilities for X11, Wayland, and Mock backends."""

from __future__ import annotations

import base64
import io
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..actions import Action

if TYPE_CHECKING:
    from PIL import Image


def require_pil():
    """Import Pillow lazily so --check and CLI help work even before .venv is activated."""
    try:
        from PIL import Image

        return Image
    except ImportError as exc:
        raise RuntimeError(
            "Pillow is required for screen capture and image scaling. "
            "Activate your virtualenv (`source .venv/bin/activate`) or run: pip install pillow"
        ) from exc


@dataclass
class ScreenFrame:
    """Captured screen frame preserving real display resolution and model-ready scaled bytes."""

    data: bytes
    mime_type: str
    display_width: int
    display_height: int
    sent_width: int
    sent_height: int
    raw_png: bytes | None = None

    @property
    def base64_data(self) -> str:
        return base64.b64encode(self.data).decode("ascii")


@dataclass
class ActionResult:
    """Outcome of executing a single desktop action."""

    ok: bool
    message: str = "ok"
    is_error: bool = False
    frame: ScreenFrame | None = None
    cursor_pos: tuple[int, int] | None = None


def encode_pil_frame(
    img: Image.Image,
    *,
    max_width: int = 1280,
    max_height: int = 800,
    prefer_jpeg: bool = True,
    jpeg_quality: int = 82,
    fast_resize: bool = False,
) -> ScreenFrame:
    """Resize a PIL image proportionally to fit model limits and encode it compactly."""
    pil_image = require_pil()
    display_w, display_h = img.size
    rgb = img.convert("RGB")

    # Compute uniform scale factor (never upscale).
    scale = min(1.0, max_width / max(1, display_w), max_height / max(1, display_h))
    sent_w = max(1, int(round(display_w * scale)))
    sent_h = max(1, int(round(display_h * scale)))

    if (sent_w, sent_h) != (display_w, display_h):
        # BILINEAR is significantly faster than LANCZOS for low-res Game Mode frames.
        resample = pil_image.Resampling.BILINEAR if fast_resize else pil_image.Resampling.LANCZOS
        resized = rgb.resize((sent_w, sent_h), resample)
    else:
        resized = rgb

    buf = io.BytesIO()
    if prefer_jpeg:
        resized.save(buf, format="JPEG", quality=jpeg_quality, optimize=not fast_resize)
        mime = "image/jpeg"
    else:
        resized.save(buf, format="PNG", compress_level=1 if fast_resize else 6, optimize=False)
        mime = "image/png"

    return ScreenFrame(
        data=buf.getvalue(),
        mime_type=mime,
        display_width=display_w,
        display_height=display_h,
        sent_width=sent_w,
        sent_height=sent_h,
    )


def crop_pil_region(
    img: Image.Image,
    region: tuple[int, int, int, int],
    *,
    max_width: int = 1280,
    max_height: int = 800,
    prefer_jpeg: bool = True,
    jpeg_quality: int = 85,
) -> ScreenFrame:
    """Crop a display-resolution region for Claude's `zoom` tool and fit within frame budget."""
    dw, dh = img.size
    x0, y0, x1, y1 = region
    left = max(0, min(dw - 1, int(min(x0, x1))))
    top = max(0, min(dh - 1, int(min(y0, y1))))
    right = max(left + 1, min(dw, int(max(x0, x1))))
    bottom = max(top + 1, min(dh, int(max(y0, y1))))
    cropped = img.crop((left, top, right, bottom))
    frame = encode_pil_frame(
        cropped,
        max_width=max_width,
        max_height=max_height,
        prefer_jpeg=prefer_jpeg,
        jpeg_quality=jpeg_quality,
    )
    return ScreenFrame(
        data=frame.data,
        mime_type=frame.mime_type,
        display_width=dw,
        display_height=dh,
        sent_width=frame.sent_width,
        sent_height=frame.sent_height,
    )


class DisplayBackend(ABC):
    """Abstract Linux display & input backend."""

    name: str = "base"

    def __init__(
        self,
        *,
        monitor: int = 1,
        max_width: int = 1280,
        max_height: int = 800,
        jpeg_quality: int = 82,
        fast_resize: bool = False,
    ) -> None:
        self.monitor = max(1, monitor)
        self.max_width = max_width
        self.max_height = max_height
        self.jpeg_quality = jpeg_quality
        self.fast_resize = fast_resize
        self._last_cursor: tuple[int, int] = (0, 0)

    @abstractmethod
    def capture_image(self) -> Image.Image:
        """Capture the target monitor as a full-resolution PIL Image."""

    def capture(self, *, prefer_jpeg: bool = True) -> ScreenFrame:
        img = self.capture_image()
        self._last_display_w, self._last_display_h = img.size
        return encode_pil_frame(
            img,
            max_width=self.max_width,
            max_height=self.max_height,
            prefer_jpeg=prefer_jpeg,
            jpeg_quality=self.jpeg_quality,
            fast_resize=self.fast_resize,
        )

    def capture_region(self, region: tuple[int, int, int, int], *, prefer_jpeg: bool = True) -> ScreenFrame:
        img = self.capture_image()
        return crop_pil_region(
            img,
            region,
            max_width=self.max_width,
            max_height=self.max_height,
            prefer_jpeg=prefer_jpeg,
            jpeg_quality=self.jpeg_quality,
        )

    def cursor_position(self) -> tuple[int, int]:
        return self._last_cursor

    def execute(self, action: Action, *, dry_run: bool = True, stop_event: Any = None) -> ActionResult:
        """Execute an action (or simulate it safely when dry_run=True)."""
        if stop_event is not None and stop_event.is_set():
            return ActionResult(ok=False, message="stopped by user", is_error=True)
        if action.kind == "screenshot":
            return ActionResult(ok=True, message="captured screenshot", frame=self.capture())
        if action.kind == "zoom":
            if not action.region:
                return ActionResult(ok=False, message="missing zoom region", is_error=True)
            return ActionResult(ok=True, message=f"zoomed {action.region}", frame=self.capture_region(action.region))
        if action.kind == "cursor_position":
            pos = self.cursor_position()
            return ActionResult(ok=True, message=f"cursor at {pos}", cursor_pos=pos)
        if action.kind == "wait":
            import time

            secs = max(0.0, min(30.0, float(action.seconds)))
            if not dry_run:
                if stop_event is not None:
                    if stop_event.wait(timeout=secs):
                        return ActionResult(ok=False, message="stopped during wait", is_error=True)
                else:
                    time.sleep(secs)
            return ActionResult(ok=True, message=f"waited {secs:.2f}s")
        if action.kind == "annotate":
            return ActionResult(ok=True, message=action.text or action.intent or "annotated")

        if action.x is not None and action.y is not None:
            self._last_cursor = (int(action.x), int(action.y))

        if dry_run:
            return ActionResult(ok=True, message=f"[DRY-RUN:{self.name}] {action.summary()}")

        return self._execute_live(action)

    @abstractmethod
    def _execute_live(self, action: Action) -> ActionResult:
        """Perform actual OS mouse/keyboard input."""

    def capabilities(self) -> dict[str, Any]:
        return {"backend": self.name}
