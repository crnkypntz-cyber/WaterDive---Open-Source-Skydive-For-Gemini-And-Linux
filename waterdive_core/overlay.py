"""PySide6 click-through screen annotation overlay (Skydive-style target rings & callout notes)."""

from __future__ import annotations

import time
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget


@dataclass
class OverlayMark:
    x: int | None = None
    y: int | None = None
    region: tuple[int, int, int, int] | None = None
    label: str = ""
    color: str = "#38bdf8"
    expires_at: float = 0.0


class AnnotationOverlay(QWidget):
    """Full-screen transparent click-through overlay that draws AI focus rings and notes.

    Works on X11 and Wayland compositors supporting WindowTransparentForInput.
    Gracefully stays invisible if no marks are active.
    """

    def __init__(self, monitor_index: int = 1) -> None:
        super().__init__(None)
        self._marks: list[OverlayMark] = []
        self._monitor_index = max(1, monitor_index)

        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

        self._sync_geometry()

        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._tick)

    def _sync_geometry(self) -> None:
        screens = QGuiApplication.screens()
        if not screens:
            return
        idx = min(len(screens) - 1, max(0, self._monitor_index - 1))
        self.setGeometry(screens[idx].geometry())

    def set_monitor(self, monitor_index: int) -> None:
        self._monitor_index = max(1, monitor_index)
        self._sync_geometry()

    def show_point(
        self,
        display_x: int,
        display_y: int,
        *,
        label: str = "",
        color: str = "#38bdf8",
        duration_s: float = 2.6,
    ) -> None:
        self._sync_geometry()
        self._marks.append(
            OverlayMark(
                x=int(display_x),
                y=int(display_y),
                label=(label or "")[:80],
                color=color,
                expires_at=time.monotonic() + max(0.4, duration_s),
            )
        )
        if not self.isVisible():
            self.show()
        if not self._timer.isActive():
            self._timer.start()
        self.update()

    def show_region(
        self,
        region: tuple[int, int, int, int],
        *,
        label: str = "",
        color: str = "#a78bfa",
        duration_s: float = 2.8,
    ) -> None:
        self._sync_geometry()
        self._marks.append(
            OverlayMark(
                region=region,
                label=(label or "")[:80],
                color=color,
                expires_at=time.monotonic() + max(0.4, duration_s),
            )
        )
        if not self.isVisible():
            self.show()
        if not self._timer.isActive():
            self._timer.start()
        self.update()

    def clear_marks(self) -> None:
        self._marks.clear()
        self._timer.stop()
        self.hide()

    def _tick(self) -> None:
        now = time.monotonic()
        self._marks = [m for m in self._marks if m.expires_at > now]
        if not self._marks:
            self._timer.stop()
            self.hide()
            return
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        if not self._marks:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        now = time.monotonic()
        font = QFont("Inter", 10, QFont.Weight.DemiBold)
        painter.setFont(font)

        geo = self.geometry()
        dpr = self.devicePixelRatioF() or 1.0

        for mark in self._marks:
            remaining = max(0.0, mark.expires_at - now)
            alpha = int(255 * min(1.0, remaining / 0.8))
            base = QColor(mark.color)
            base.setAlpha(alpha)
            glow = QColor(mark.color)
            glow.setAlpha(int(alpha * 0.28))

            if mark.region is not None:
                x0, y0, x1, y1 = mark.region
                rect = QRectF(x0 / dpr, y0 / dpr, max(12, (x1 - x0) / dpr), max(12, (y1 - y0) / dpr))
                painter.setPen(QPen(glow, 8))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(rect, 10, 10)
                painter.setPen(QPen(base, 2.5))
                painter.drawRoundedRect(rect, 10, 10)
                anchor = QPointF(rect.left(), rect.top() - 8)
            elif mark.x is not None and mark.y is not None:
                px = mark.x / dpr
                py = mark.y / dpr
                pulse = 1.0 + 0.18 * (1.0 - min(1.0, remaining / 2.2))
                r = 22.0 * pulse
                painter.setPen(QPen(glow, 10))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(px, py), r, r)
                painter.setPen(QPen(base, 2.8))
                painter.drawEllipse(QPointF(px, py), 16.0, 16.0)
                painter.setBrush(base)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.drawEllipse(QPointF(px, py), 4.0, 4.0)
                anchor = QPointF(px + 24, py - 14)
            else:
                continue

            if mark.label:
                fm = painter.fontMetrics()
                tw = fm.horizontalAdvance(mark.label)
                th = fm.height()
                box_x = min(max(8.0, anchor.x()), max(8.0, geo.width() - tw - 28.0))
                box_y = max(8.0, anchor.y() - th)
                pill_rect = QRectF(box_x, box_y, tw + 20, th + 10)
                path = QPainterPath()
                path.addRoundedRect(pill_rect, 9, 9)
                bg = QColor(15, 20, 30, int(alpha * 0.92))
                painter.fillPath(path, bg)
                painter.setPen(QPen(base, 1.4))
                painter.drawPath(path)
                txt_col = QColor(240, 246, 255, alpha)
                painter.setPen(txt_col)
                painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, mark.label)

        painter.end()
