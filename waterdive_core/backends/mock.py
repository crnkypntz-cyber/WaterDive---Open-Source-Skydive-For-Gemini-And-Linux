"""Static-image / mock backend for zero-risk dry-runs, UI previews, and CI tests."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..actions import Action
from .base import ActionResult, DisplayBackend, require_pil

if TYPE_CHECKING:
    from PIL import Image


def _generate_demo_desktop(width: int = 1280, height: int = 720) -> Image.Image:
    pil_image = require_pil()
    from PIL import ImageDraw

    img = pil_image.new("RGB", (width, height), (20, 24, 34))
    draw = ImageDraw.Draw(img)
    # Minimal mock window so coordinate targeting demos look realistic.
    draw.rectangle([160, 100, 1120, 620], fill=(32, 38, 52), outline=(88, 130, 210), width=2)
    draw.rectangle([160, 100, 1120, 144], fill=(42, 50, 68))
    draw.text((190, 115), "WaterDive Demo Desktop (no live capture needed)", fill=(230, 236, 248))
    draw.rectangle([500, 340, 780, 405], fill=(56, 128, 255), outline=(140, 185, 255), width=2)
    draw.text((590, 365), "Submit", fill=(255, 255, 255))
    return img


class MockBackend(DisplayBackend):
    """Loads a static image file (or synthesizes a demo canvas) and never emits OS input."""

    name = "mock"

    def __init__(self, image_path: str | Path | None = None, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.image_path = Path(image_path) if image_path else None

    def capabilities(self) -> dict[str, Any]:
        return {
            "backend": self.name,
            "capture": str(self.image_path) if self.image_path else "synthetic demo image",
            "input": "simulated (dry-run only)",
        }

    def capture_image(self) -> Image.Image:
        if self.image_path and self.image_path.is_file():
            return require_pil().open(self.image_path).convert("RGB")
        return _generate_demo_desktop(self.max_width, min(self.max_height, 720))

    def _execute_live(self, action: Action) -> ActionResult:
        return ActionResult(ok=True, message=f"[MOCK] {action.summary()}")
