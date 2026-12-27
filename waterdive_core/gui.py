"""Lightweight PySide6 Skydive-style floating pill GUI with expandable drawer, mic input, TTS, and overlay."""

from __future__ import annotations

import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from .actions import Action
from .audio import (
    MicRecorder,
    SpeechSynthesizer,
    SpeechTranscriber,
    detect_audio_input_available,
    detect_available_stt,
    detect_available_tts,
)
from .backends import create_backend, detect_session_type
from .config import GAME_MODE_PRESETS, Config, default_base_url_for, default_model_for, models_for
from .engine import WaterDiveEngine
from .hotkeys import (
    EVDEV_KEY_CODES,
    GlobalHotkeyListener,
    TapDetector,
    matches_qt_ptt_key,
    normalize_ptt_key,
    ptt_key_label,
)
from .overlay import AnnotationOverlay
from .providers import provider_status

_STYLE = """
QWidget#PillRoot {
    background-color: rgba(17, 22, 33, 238);
    border: 1px solid rgba(110, 155, 235, 95);
    border-radius: 20px;
}
QWidget#DrawerFrame {
    background-color: rgba(14, 18, 28, 244);
    border: 1px solid rgba(90, 130, 200, 80);
    border-radius: 14px;
}
QLabel {
    color: #e6eefc;
    font-size: 12px;
}
QLabel#MutedLabel {
    color: #8ea0be;
    font-size: 11px;
}
QLabel#BrandLabel {
    color: #f4f8ff;
    font-size: 13px;
    font-weight: 700;
}
QLineEdit {
    background-color: rgba(255, 255, 255, 16);
    color: #f4f8ff;
    border: 1px solid rgba(140, 175, 230, 65);
    border-radius: 13px;
    padding: 6px 12px;
    font-size: 12px;
}
QLineEdit:focus {
    border: 1px solid #38bdf8;
    background-color: rgba(255, 255, 255, 24);
}
QPushButton {
    background-color: rgba(255, 255, 255, 18);
    color: #eaf2ff;
    border: 1px solid rgba(160, 190, 235, 50);
    border-radius: 12px;
    padding: 5px 10px;
    font-size: 12px;
    font-weight: 600;
}
QPushButton:hover {
    background-color: rgba(56, 189, 248, 48);
    border-color: rgba(56, 189, 248, 160);
}
QPushButton#MicBtnActive {
    background-color: rgba(239, 68, 68, 210);
    border-color: #fca5a5;
    color: #ffffff;
}
QPushButton#StopBtn {
    background-color: rgba(220, 38, 38, 195);
    border-color: rgba(252, 165, 165, 180);
    color: #ffffff;
}
QPushButton#StopBtn:hover {
    background-color: rgba(239, 68, 68, 240);
}
QPushButton#SendBtn {
    background-color: rgba(37, 99, 235, 220);
    border-color: rgba(147, 197, 253, 180);
    color: #ffffff;
}
QPushButton#SendBtn:hover {
    background-color: rgba(59, 130, 246, 250);
}
QPushButton#LiveBtn {
    background-color: rgba(22, 163, 74, 210);
    border-color: rgba(134, 239, 172, 190);
    color: #ffffff;
}
QPushButton#LiveBtn:hover {
    background-color: rgba(34, 197, 94, 235);
}
QPushButton#GameBtn {
    background-color: rgba(124, 58, 237, 215);
    border-color: rgba(196, 181, 253, 190);
    color: #ffffff;
}
QPushButton#GameBtn:hover {
    background-color: rgba(139, 92, 246, 240);
}
QComboBox, QSpinBox {
    background-color: rgba(255, 255, 255, 16);
    color: #edf4ff;
    border: 1px solid rgba(140, 175, 230, 60);
    border-radius: 8px;
    padding: 3px 6px;
    font-size: 11px;
}
QPlainTextEdit {
    background-color: rgba(8, 11, 18, 200);
    color: #d8e5fb;
    border: 1px solid rgba(110, 145, 200, 50);
    border-radius: 10px;
    font-family: monospace;
    font-size: 11px;
    padding: 6px;
}
QCheckBox {
    color: #dbe7fb;
    font-size: 12px;
    spacing: 6px;
}
QGroupBox {
    color: #93c5fd;
    font-size: 11px;
    font-weight: 700;
    border: 1px solid rgba(110, 155, 235, 55);
    border-radius: 10px;
    margin-top: 8px;
    padding: 8px 10px 8px 10px;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 5px;
}
QTabWidget::pane {
    border: 1px solid rgba(90, 130, 200, 60);
    border-radius: 10px;
    background-color: rgba(12, 16, 26, 200);
    padding: 4px;
}
QTabBar::tab {
    background-color: rgba(255, 255, 255, 14);
    color: #b7c8e6;
    border: 1px solid rgba(110, 155, 235, 40);
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 5px 14px;
    margin-right: 4px;
    font-size: 12px;
    font-weight: 600;
}
QTabBar::tab:selected {
    background-color: rgba(37, 99, 235, 180);
    color: #ffffff;
    border-color: rgba(147, 197, 253, 140);
}
QProgressBar {
    background-color: rgba(255, 255, 255, 18);
    border: none;
    border-radius: 3px;
}
QProgressBar::chunk {
    background-color: #38bdf8;
    border-radius: 3px;
}
QFrame#ConfirmBar {
    background-color: rgba(120, 53, 15, 225);
    border: 1px solid #fbbf24;
    border-radius: 12px;
}
"""

_STATE_COLORS = {
    "idle": "#38bdf8",
    "listening": "#ef4444",
    "transcribing": "#f59e0b",
    "thinking": "#a78bfa",
    "acting": "#22c55e",
    "speaking": "#06b6d4",
    "confirm": "#fbbf24",
    "stopped": "#94a3b8",
}


class StatusDot(QWidget):
    """Tiny glowing status indicator dot inside the floating pill."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(12, 12)
        self._color = QColor(_STATE_COLORS["idle"])

    def set_state(self, state: str) -> None:
        self._color = QColor(_STATE_COLORS.get(state, "#38bdf8"))
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setBrush(self._color)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(1, 1, 10, 10)
        p.end()


class _Bridge(QObject):
    """Marshals background worker events cleanly onto the Qt main thread."""

    log_sig = Signal(str)
    text_sig = Signal(str)
    state_sig = Signal(str)
    level_sig = Signal(int)
    transcript_sig = Signal(str)
    annotate_point_sig = Signal(int, int, str)
    annotate_region_sig = Signal(int, int, int, int, str)
    confirm_sig = Signal(str, str)
    ptt_tap_sig = Signal()
    run_finished_sig = Signal()


class WaterDiveWindow(QWidget):
    """Draggable top-center floating pill with expandable Skydive control drawer."""

    def __init__(self, config: Config) -> None:
        super().__init__(None)
        self.config = config
        self._drag_offset: QPoint | None = None
        self._last_esc_ts = 0.0
        self._task_gen = 0
        self._worker: threading.Thread | None = None
        self._engine: WaterDiveEngine | None = None
        self._confirm_event = threading.Event()
        self._confirm_result = False
        self._hotkey_listener: GlobalHotkeyListener | None = None
        self._ptt_key = normalize_ptt_key(config.ptt_key)
        self._qt_tap_detector = TapDetector(EVDEV_KEY_CODES.get(self._ptt_key, 100))

        self._bridge = _Bridge()
        self._bridge.log_sig.connect(self._append_log)
        self._bridge.text_sig.connect(self._on_ai_text)
        self._bridge.state_sig.connect(self._set_state)
        self._bridge.level_sig.connect(self._on_level)
        self._bridge.transcript_sig.connect(self._on_transcript)
        self._bridge.annotate_point_sig.connect(self._on_annotate_point)
        self._bridge.annotate_region_sig.connect(self._on_annotate_region)
        self._bridge.confirm_sig.connect(self._show_confirm_bar)
        self._bridge.ptt_tap_sig.connect(self._on_toggle_mic)
        self._bridge.run_finished_sig.connect(self._on_run_finished)

        self.tts = SpeechSynthesizer(
            enabled=config.tts_enabled,
            engine=config.tts_engine,
            piper_model=config.piper_model,
            on_speaking_change=lambda speaking: self._bridge.state_sig.emit("speaking" if speaking else "idle"),
        )
        self.recorder = MicRecorder(on_level=lambda lvl: self._bridge.level_sig.emit(int(lvl * 100)))
        self.transcriber = SpeechTranscriber(
            engine=config.stt_engine,
            url=config.stt_url,
            model=config.stt_model,
            api_key=config.stt_api_key,
        )
        self.overlay = AnnotationOverlay(monitor_index=config.monitor)

        self.setWindowTitle("WaterDive")
        icon_path = _app_icon_path()
        if icon_path is not None:
            self.setWindowIcon(QIcon(str(icon_path)))
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setStyleSheet(_STYLE)

        self._build_ui()
        self._user_moved = False
        self._start_hotkey_listener(self._ptt_key)
        self._refresh_status_line()
        self._position_bottom_center()

        # In-window Right Alt tap-to-speak fallback (works even without evdev).
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

        # Double-Esc emergency stop (matches Skydive UX).
        esc = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        esc.activated.connect(self._on_escape_pressed)

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)

        # ---- Floating Pill ----
        self.pill = QWidget(self)
        self.pill.setObjectName("PillRoot")
        self.pill.setCursor(Qt.CursorShape.OpenHandCursor)
        pill_row = QHBoxLayout(self.pill)
        pill_row.setContentsMargins(10, 8, 10, 8)
        pill_row.setSpacing(7)

        self.drag_handle = QLabel("⋮⋮", self.pill)
        self.drag_handle.setObjectName("MutedLabel")
        self.drag_handle.setToolTip("Drag to move WaterDive anywhere on screen")
        self.drag_handle.setCursor(Qt.CursorShape.OpenHandCursor)
        pill_row.addWidget(self.drag_handle)

        self.status_dot = StatusDot(self.pill)
        pill_row.addWidget(self.status_dot)

        icon_path = _app_icon_path()
        if icon_path is not None:
            self.logo_label = QLabel(self.pill)
            pm = QPixmap(str(icon_path)).scaled(
                22, 22, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation
            )
            self.logo_label.setPixmap(pm)
            self.logo_label.setFixedSize(22, 22)
            pill_row.addWidget(self.logo_label)

        self.brand_label = QLabel("WaterDive", self.pill)
        self.brand_label.setObjectName("BrandLabel")
        pill_row.addWidget(self.brand_label)

        self.input_edit = QLineEdit(self.pill)
        self.input_edit.setPlaceholderText("Ask or steer… (tap Right Alt to speak)")
        self.input_edit.setMinimumWidth(260)
        self.input_edit.returnPressed.connect(self._on_submit)
        pill_row.addWidget(self.input_edit, 1)

        self.mic_bar = QProgressBar(self.pill)
        self.mic_bar.setRange(0, 100)
        self.mic_bar.setValue(0)
        self.mic_bar.setTextVisible(False)
        self.mic_bar.setFixedSize(38, 6)
        pill_row.addWidget(self.mic_bar)

        self.mic_btn = QPushButton("Mic", self.pill)
        self.mic_btn.setToolTip(f"Tap to speak (default hotkey: {ptt_key_label(self._ptt_key)})")
        self.mic_btn.clicked.connect(self._on_toggle_mic)
        pill_row.addWidget(self.mic_btn)

        self.live_btn = QPushButton("Safe" if self.config.dry_run else "LIVE", self.pill)
        self.live_btn.setObjectName("" if self.config.dry_run else "LiveBtn")
        self.live_btn.setToolTip("Toggle real OS mouse & keyboard control (Safe = dry-run, LIVE = active control)")
        self.live_btn.clicked.connect(self._on_toggle_live)
        pill_row.addWidget(self.live_btn)

        self.game_btn = QPushButton("Game" if self.config.game_mode == "off" else f"Game:{self.config.game_mode}", self.pill)
        self.game_btn.setObjectName("" if self.config.game_mode == "off" else "GameBtn")
        self.game_btn.setToolTip("Toggle low-res fast Game Mode (Snake 320x180, Game 480x270, Minecraft/CS 640x360)")
        self.game_btn.clicked.connect(self._on_toggle_game_mode)
        pill_row.addWidget(self.game_btn)

        self.tts_btn = QPushButton("Speak" if self.config.tts_enabled else "Muted", self.pill)
        self.tts_btn.setToolTip("Toggle spoken AI output (TTS)")
        self.tts_btn.clicked.connect(self._on_toggle_tts)
        pill_row.addWidget(self.tts_btn)

        self.send_btn = QPushButton("Go", self.pill)
        self.send_btn.setObjectName("SendBtn")
        self.send_btn.clicked.connect(self._on_submit)
        pill_row.addWidget(self.send_btn)

        self.stop_btn = QPushButton("Stop", self.pill)
        self.stop_btn.setObjectName("StopBtn")
        self.stop_btn.setToolTip("Stop immediately (or press Esc twice)")
        self.stop_btn.clicked.connect(self._on_stop)
        pill_row.addWidget(self.stop_btn)

        self.drawer_btn = QPushButton("Settings ▴", self.pill)
        self.drawer_btn.setToolTip("Open easy Settings & Activity Log")
        self.drawer_btn.clicked.connect(self._on_toggle_drawer)
        pill_row.addWidget(self.drawer_btn)

        self.quit_btn = QPushButton("✕", self.pill)
        self.quit_btn.setFixedWidth(28)
        self.quit_btn.setToolTip("Quit WaterDive")
        self.quit_btn.clicked.connect(self.close)
        pill_row.addWidget(self.quit_btn)

        # ---- Confirmation Banner (hidden unless needed; sits above pill) ----
        self.confirm_bar = QFrame(self)
        self.confirm_bar.setObjectName("ConfirmBar")
        c_row = QHBoxLayout(self.confirm_bar)
        c_row.setContentsMargins(12, 8, 12, 8)
        self.confirm_label = QLabel("", self.confirm_bar)
        self.confirm_label.setWordWrap(True)
        c_row.addWidget(self.confirm_label, 1)
        approve_btn = QPushButton("Allow", self.confirm_bar)
        approve_btn.setObjectName("SendBtn")
        approve_btn.clicked.connect(lambda: self._resolve_confirm(True))
        deny_btn = QPushButton("Deny", self.confirm_bar)
        deny_btn.setObjectName("StopBtn")
        deny_btn.clicked.connect(lambda: self._resolve_confirm(False))
        c_row.addWidget(approve_btn)
        c_row.addWidget(deny_btn)
        self.confirm_bar.hide()

        # ---- Expandable Settings & Log Panel (sits above pill so it opens upward) ----
        self.drawer = QWidget(self)
        self.drawer.setObjectName("DrawerFrame")
        d_lay = QVBoxLayout(self.drawer)
        d_lay.setContentsMargins(12, 10, 12, 10)
        d_lay.setSpacing(8)

        self.tabs = QTabWidget(self.drawer)

        # Tab 1: Beginner-friendly Settings
        settings_tab = QWidget()
        s_lay = QVBoxLayout(settings_tab)
        s_lay.setContentsMargins(8, 8, 8, 8)
        s_lay.setSpacing(8)

        # Group 1: Safety & Controls (easy toggles)
        safety_box = QGroupBox("Safety && Controls")
        sg = QGridLayout(safety_box)
        sg.setHorizontalSpacing(14)
        sg.setVerticalSpacing(6)

        self.dry_run_cb = QCheckBox("Safe preview mode (no mouse or keyboard input)")
        self.dry_run_cb.setToolTip("When checked, WaterDive only shows what it would do without moving your mouse or typing.")
        self.dry_run_cb.setChecked(self.config.dry_run)
        self.dry_run_cb.toggled.connect(self._sync_live_button)
        sg.addWidget(self.dry_run_cb, 0, 0)

        self.confirm_cb = QCheckBox("Ask me before sensitive actions")
        self.confirm_cb.setToolTip("Pauses for Allow / Deny before risky clicks, deletions, or commands (auto-skipped in Game Mode).")
        self.confirm_cb.setChecked(self.config.confirm)
        sg.addWidget(self.confirm_cb, 0, 1)

        self.overlay_cb = QCheckBox("Show on-screen click & scroll highlights")
        self.overlay_cb.setToolTip("Draws a pulsing ring where WaterDive clicks or scrolls.")
        self.overlay_cb.setChecked(self.config.overlay_enabled)
        sg.addWidget(self.overlay_cb, 1, 0)

        self.narrate_cb = QCheckBox("Narrate each click & key out loud")
        self.narrate_cb.setToolTip("Speaks a short action cue when the AI clicks, scrolls, or presses a key.")
        self.narrate_cb.setChecked(self.config.narrate_actions)
        sg.addWidget(self.narrate_cb, 1, 1)

        self.speak_cb = QCheckBox("Speak AI replies out loud")
        self.speak_cb.setToolTip("Reads WaterDive's answers and summaries aloud using text-to-speech.")
        self.speak_cb.setChecked(self.config.tts_enabled)
        self.speak_cb.toggled.connect(self._on_speak_checkbox_toggled)
        sg.addWidget(self.speak_cb, 2, 0)

        self.auto_send_voice_cb = QCheckBox("Auto-send voice right after speaking")
        self.auto_send_voice_cb.setToolTip("Turn off to review or edit your transcribed speech in the text box before pressing Go.")
        self.auto_send_voice_cb.setChecked(self.config.auto_send_voice)
        sg.addWidget(self.auto_send_voice_cb, 2, 1)

        self.use_context_cb = QCheckBox("Use previous responses & prompts (context)")
        self.use_context_cb.setToolTip("When on, the AI remembers prior steps/responses in the task. Turn off to treat every step fresh using only the current screenshot & prompt.")
        self.use_context_cb.setChecked(self.config.use_context)
        sg.addWidget(self.use_context_cb, 3, 0)

        self.retry_empty_cb = QCheckBox("Auto-retry if AI returns no output")
        self.retry_empty_cb.setToolTip("Retries once with a fresh screenshot instead of falsely stopping if the model sends a blank reply.")
        self.retry_empty_cb.setChecked(self.config.retry_empty_response)
        sg.addWidget(self.retry_empty_cb, 3, 1)

        s_lay.addWidget(safety_box)

        # Group 2: AI Service & Model
        ai_box = QGroupBox("AI Service")
        ai_lay = QVBoxLayout(ai_box)
        ai_lay.setSpacing(6)
        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Service:"))
        self.provider_cb = QComboBox()
        self.provider_cb.addItems(["gemini", "claude", "ollama", "local", "mock"])
        self.provider_cb.setCurrentText(self.config.provider)
        self.provider_cb.setToolTip("Choose Gemini, Claude, Ollama (local), any OpenAI-compatible Local URL, or Mock test mode.")
        self.provider_cb.currentTextChanged.connect(self._on_provider_changed)
        row1.addWidget(self.provider_cb)

        row1.addWidget(QLabel("Model:"))
        self.model_cb = QComboBox()
        self.model_cb.setEditable(True)
        self.model_cb.setToolTip("Pick a preset model or type any custom model ID.")
        self._populate_models(self.config.provider, self.config.model)
        row1.addWidget(self.model_cb, 1)
        ai_lay.addLayout(row1)

        url_row = QHBoxLayout()
        self.url_label = QLabel("Local URL:")
        url_row.addWidget(self.url_label)
        self.base_url_edit = QLineEdit()
        self.base_url_edit.setPlaceholderText("http://127.0.0.1:11434 (Ollama) or http://127.0.0.1:1234/v1 (LM Studio/llama.cpp)")
        self.base_url_edit.setText(self.config.api_base or default_base_url_for(self.config.provider))
        url_row.addWidget(self.base_url_edit, 1)
        is_local = self.config.provider in {"ollama", "local"}
        self.url_label.setVisible(is_local)
        self.base_url_edit.setVisible(is_local)
        ai_lay.addLayout(url_row)
        s_lay.addWidget(ai_box)

        # Group 3: Speed, Screen & Granular Resolution Controls
        disp_box = QGroupBox("Speed, Screen && Resolution")
        disp_lay = QVBoxLayout(disp_box)
        disp_lay.setSpacing(6)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("Speed:"))
        self.speed_cb = QComboBox()
        self.speed_cb.addItems(["fast", "balanced", "deliberate"])
        self.speed_cb.setCurrentText(self.config.action_speed)
        self.speed_cb.setToolTip("fast = instant response (best for games & scrolling), balanced = smooth, deliberate = slower.")
        row2.addWidget(self.speed_cb)

        row2.addWidget(QLabel("Game Mode:"))
        self.game_cb = QComboBox()
        self.game_cb.addItems(["off", "snake", "game", "fps"])
        self.game_cb.setCurrentText(self.config.game_mode)
        self.game_cb.setToolTip("Presets auto-fill Width/Height/Quality (which you can still fine-tune below). Game modes use unlimited steps + no confirm popups.")
        self.game_cb.currentTextChanged.connect(self._on_game_mode_changed)
        row2.addWidget(self.game_cb)

        row2.addWidget(QLabel("Backend:"))
        self.backend_cb = QComboBox()
        self.backend_cb.addItems(["auto", "wayland", "x11", "mock"])
        self.backend_cb.setCurrentText(self.config.display_backend)
        row2.addWidget(self.backend_cb)

        row2.addWidget(QLabel("Monitor:"))
        self.monitor_sb = QSpinBox()
        self.monitor_sb.setRange(1, 8)
        self.monitor_sb.setValue(self.config.monitor)
        row2.addWidget(self.monitor_sb)

        row2.addWidget(QLabel("Max Steps:"))
        self.steps_sb = QSpinBox()
        self.steps_sb.setRange(1, 100)
        self.steps_sb.setValue(self.config.max_steps)
        self.steps_sb.setToolTip("Limit on AI turns per task (ignored / unlimited when Game Mode is on).")
        row2.addWidget(self.steps_sb)
        disp_lay.addLayout(row2)

        res_row = QHBoxLayout()
        res_row.addWidget(QLabel("Width:"))
        self.res_w_sb = QSpinBox()
        self.res_w_sb.setRange(120, 3840)
        self.res_w_sb.setSingleStep(10)
        self.res_w_sb.setValue(self.config.max_image_width)
        self.res_w_sb.setSuffix(" px")
        self.res_w_sb.setToolTip("Max screenshot width sent to the AI (works in and out of Game Mode).")
        self.res_w_sb.valueChanged.connect(lambda _v: self._refresh_status_line())
        res_row.addWidget(self.res_w_sb)

        res_row.addWidget(QLabel("Height:"))
        self.res_h_sb = QSpinBox()
        self.res_h_sb.setRange(90, 2160)
        self.res_h_sb.setSingleStep(10)
        self.res_h_sb.setValue(self.config.max_image_height)
        self.res_h_sb.setSuffix(" px")
        self.res_h_sb.setToolTip("Max screenshot height sent to the AI (works in and out of Game Mode).")
        self.res_h_sb.valueChanged.connect(lambda _v: self._refresh_status_line())
        res_row.addWidget(self.res_h_sb)

        res_row.addWidget(QLabel("Quality:"))
        self.quality_sb = QSpinBox()
        self.quality_sb.setRange(25, 95)
        self.quality_sb.setValue(self.config.jpeg_quality)
        self.quality_sb.setSuffix("%")
        self.quality_sb.setToolTip("Screenshot JPEG quality (higher = sharper small text/math, lower = faster).")
        self.quality_sb.valueChanged.connect(lambda _v: self._refresh_status_line())
        res_row.addWidget(self.quality_sb)

        res_row.addWidget(QLabel("Frames Kept:"))
        self.history_frames_sb = QSpinBox()
        self.history_frames_sb.setRange(1, 8)
        self.history_frames_sb.setValue(self.config.history_image_keep)
        self.history_frames_sb.setToolTip("Number of recent screenshots retained in history when Context is enabled.")
        res_row.addWidget(self.history_frames_sb)

        res_row.addWidget(QLabel("Max Tokens:"))
        self.max_tokens_sb = QSpinBox()
        self.max_tokens_sb.setRange(256, 8192)
        self.max_tokens_sb.setSingleStep(128)
        self.max_tokens_sb.setValue(self.config.max_tokens)
        self.max_tokens_sb.setToolTip("Maximum response length per AI step (increase for detailed math reasoning).")
        res_row.addWidget(self.max_tokens_sb)
        disp_lay.addLayout(res_row)
        s_lay.addWidget(disp_box)

        # Group 4: Voice & Microphone
        voice_box = QGroupBox("Voice && Microphone")
        v_lay = QVBoxLayout(voice_box)
        v_lay.setSpacing(6)
        v_row = QHBoxLayout()
        v_row.addWidget(QLabel("Reply Voice:"))
        self.tts_cb = QComboBox()
        self.tts_cb.addItems(["auto", "piper", "espeak-ng", "spd-say", "festival", "gemini", "off"])
        self.tts_cb.setCurrentText(self.config.tts_engine)
        self.tts_cb.currentTextChanged.connect(self._on_tts_engine_changed)
        v_row.addWidget(self.tts_cb)

        v_row.addWidget(QLabel("Mic STT:"))
        self.stt_cb = QComboBox()
        self.stt_cb.addItems(["auto", "direct", "gemini", "local", "faster-whisper", "off"])
        self.stt_cb.setCurrentText(self.config.stt_engine)
        self.stt_cb.setToolTip("direct sends mic audio straight to Gemini; local sends audio to your STT Server URL.")
        self.stt_cb.currentTextChanged.connect(self._on_stt_engine_changed)
        v_row.addWidget(self.stt_cb)

        v_row.addWidget(QLabel("Tap Key:"))
        self.ptt_cb = QComboBox()
        self.ptt_cb.addItems(["right_alt", "left_alt", "right_ctrl", "f8", "f9", "f10", "f12", "scroll_lock", "pause", "insert", "off"])
        self.ptt_cb.setCurrentText(self._ptt_key)
        self.ptt_cb.currentTextChanged.connect(self._on_ptt_key_changed)
        v_row.addWidget(self.ptt_cb)
        v_lay.addLayout(v_row)

        stt_url_row = QHBoxLayout()
        self.stt_url_label = QLabel("STT Server URL:")
        stt_url_row.addWidget(self.stt_url_label)
        self.stt_url_edit = QLineEdit()
        self.stt_url_edit.setPlaceholderText("http://127.0.0.1:8080/v1/audio/transcriptions (whisper.cpp / Speaches / LocalAI)")
        self.stt_url_edit.setText(self.config.stt_url)
        self.stt_url_edit.textChanged.connect(lambda txt: setattr(self.transcriber, "url", txt.strip()))
        stt_url_row.addWidget(self.stt_url_edit, 2)

        self.stt_model_label = QLabel("STT Model:")
        stt_url_row.addWidget(self.stt_model_label)
        self.stt_model_edit = QLineEdit()
        self.stt_model_edit.setPlaceholderText("whisper-1")
        self.stt_model_edit.setText(self.config.stt_model)
        self.stt_model_edit.textChanged.connect(lambda txt: setattr(self.transcriber, "model", txt.strip()))
        stt_url_row.addWidget(self.stt_model_edit, 1)

        is_local_stt = self.config.stt_engine == "local"
        self.stt_url_label.setVisible(is_local_stt)
        self.stt_url_edit.setVisible(is_local_stt)
        self.stt_model_label.setVisible(is_local_stt)
        self.stt_model_edit.setVisible(is_local_stt)
        v_lay.addLayout(stt_url_row)
        s_lay.addWidget(voice_box)

        quick_row = QHBoxLayout()
        tip_lbl = QLabel("Tip: Ask things like \"click through this survey\" or \"scroll down and summarize this email\".")
        tip_lbl.setObjectName("MutedLabel")
        quick_row.addWidget(tip_lbl, 1)
        clear_marks_btn = QPushButton("Clear Highlights")
        clear_marks_btn.clicked.connect(self.overlay.clear_marks)
        quick_row.addWidget(clear_marks_btn)
        s_lay.addLayout(quick_row)

        self.tabs.addTab(settings_tab, "Settings")

        # Tab 2: Live Activity Log
        log_tab = QWidget()
        l_lay = QVBoxLayout(log_tab)
        l_lay.setContentsMargins(8, 8, 8, 8)
        l_lay.setSpacing(6)
        self.log_view = QPlainTextEdit(log_tab)
        self.log_view.setReadOnly(True)
        self.log_view.setMinimumHeight(210)
        l_lay.addWidget(self.log_view)
        log_btn_row = QHBoxLayout()
        log_btn_row.addStretch(1)
        clear_log_btn = QPushButton("Clear Log")
        clear_log_btn.clicked.connect(self.log_view.clear)
        log_btn_row.addWidget(clear_log_btn)
        l_lay.addLayout(log_btn_row)

        self.tabs.addTab(log_tab, "Activity Log")
        d_lay.addWidget(self.tabs)

        self.status_line = QLabel("", self.drawer)
        self.status_line.setObjectName("MutedLabel")
        self.status_line.setWordWrap(True)
        d_lay.addWidget(self.status_line)

        self.drawer.hide()

        # Compact live reply strip above the pill so AI responses/errors are always visible.
        self.reply_bar = QFrame(self)
        self.reply_bar.setObjectName("DrawerFrame")
        r_row = QHBoxLayout(self.reply_bar)
        r_row.setContentsMargins(12, 6, 8, 6)
        self.reply_label = QLabel("", self.reply_bar)
        self.reply_label.setWordWrap(True)
        r_row.addWidget(self.reply_label, 1)
        reply_close = QPushButton("×", self.reply_bar)
        reply_close.setFixedWidth(24)
        reply_close.setToolTip("Dismiss reply")
        reply_close.clicked.connect(self._hide_reply_bar)
        r_row.addWidget(reply_close)
        self.reply_bar.hide()

        # Bottom-anchored stacking: drawer, reply bar, and confirm bar expand upward above the pill.
        outer.addWidget(self.drawer)
        outer.addWidget(self.reply_bar)
        outer.addWidget(self.confirm_bar)
        outer.addWidget(self.pill)

    def _populate_models(self, provider: str, selected: str = "") -> None:
        self.model_cb.clear()
        choices = list(models_for(provider))
        self.model_cb.addItems(choices)
        self.model_cb.setCurrentText(selected or default_model_for(provider))

    def _on_provider_changed(self, provider: str) -> None:
        self._populate_models(provider)
        is_local = provider in {"ollama", "local"}
        if hasattr(self, "url_label"):
            self.url_label.setVisible(is_local)
            self.base_url_edit.setVisible(is_local)
            if is_local:
                self.base_url_edit.setText(default_base_url_for(provider))
        self._refresh_status_line()

    def _on_tts_engine_changed(self, engine: str) -> None:
        self.tts.engine = engine
        self._refresh_status_line()

    def _on_stt_engine_changed(self, engine: str) -> None:
        self.transcriber.engine = engine
        is_local = engine == "local"
        if hasattr(self, "stt_url_label"):
            self.stt_url_label.setVisible(is_local)
            self.stt_url_edit.setVisible(is_local)
        if hasattr(self, "stt_model_label"):
            self.stt_model_label.setVisible(is_local)
            self.stt_model_edit.setVisible(is_local)
        self._refresh_status_line()

    def _start_hotkey_listener(self, key_name: str) -> None:
        if self._hotkey_listener is not None:
            self._hotkey_listener.stop()
        self._ptt_key = normalize_ptt_key(key_name)
        self._qt_tap_detector = TapDetector(EVDEV_KEY_CODES.get(self._ptt_key, 100))
        self._hotkey_listener = GlobalHotkeyListener(
            on_tap=self._bridge.ptt_tap_sig.emit,
            key_name=self._ptt_key,
        )
        self._hotkey_listener.start()
        if hasattr(self, "mic_btn"):
            self.mic_btn.setToolTip(f"Tap to speak (hotkey: {ptt_key_label(self._ptt_key)})")
        if hasattr(self, "input_edit"):
            label = ptt_key_label(self._ptt_key)
            hint = f"tap {label} to speak" if self._ptt_key != "off" else "click Mic to speak"
            self.input_edit.setPlaceholderText(f"Ask or steer… ({hint})")

    def _on_ptt_key_changed(self, key_name: str) -> None:
        self._start_hotkey_listener(key_name)
        self._refresh_status_line()

    def _on_toggle_live(self) -> None:
        # Clicking Safe switches to LIVE (enables real mouse & keyboard control); clicking LIVE returns to Safe.
        self.dry_run_cb.setChecked(not self.dry_run_cb.isChecked())

    def _sync_live_button(self, dry_run: bool) -> None:
        self.live_btn.setText("Safe" if dry_run else "LIVE")
        self.live_btn.setObjectName("" if dry_run else "LiveBtn")
        self.live_btn.style().unpolish(self.live_btn)
        self.live_btn.style().polish(self.live_btn)
        self._append_log("[MODE] Dry-run (safe, no mouse/keyboard input)." if dry_run else "[MODE] LIVE — AI can control mouse & keyboard.")

    def _on_toggle_game_mode(self) -> None:
        cur = self.game_cb.currentText().strip().lower()
        self.game_cb.setCurrentText("game" if cur == "off" else "off")

    def _on_game_mode_changed(self, mode: str) -> None:
        gm = mode.strip().lower()
        is_on = gm != "off"
        self.game_btn.setText("Game" if not is_on else f"Game:{gm}")
        self.game_btn.setObjectName("" if not is_on else "GameBtn")
        self.game_btn.style().unpolish(self.game_btn)
        self.game_btn.style().polish(self.game_btn)
        preset = GAME_MODE_PRESETS.get(gm, GAME_MODE_PRESETS["off"])
        if hasattr(self, "res_w_sb"):
            self.res_w_sb.blockSignals(True)
            self.res_h_sb.blockSignals(True)
            self.quality_sb.blockSignals(True)
            self.res_w_sb.setValue(preset[0])
            self.res_h_sb.setValue(preset[1])
            self.quality_sb.setValue(preset[2])
            self.res_w_sb.blockSignals(False)
            self.res_h_sb.blockSignals(False)
            self.quality_sb.blockSignals(False)
        if is_on and gm in GAME_MODE_PRESETS:
            w, h, q = preset
            self.speed_cb.setCurrentText("fast")
            self._append_log(f"[GAME MODE] {gm} ({w}x{h}, q={q}%, speed=fast, steps=unlimited, no confirm prompts — you can still adjust Width/Height/Quality)")
        else:
            self._append_log(f"[GAME MODE] off ({preset[0]}x{preset[1]}, q={preset[2]}%)")
        self._refresh_status_line()

    def _refresh_status_line(self) -> None:
        session = detect_session_type()
        pstat = provider_status()
        g_ok = "key" if pstat["gemini"]["api_key"] else "no-key"
        c_ok = "key" if pstat["claude"]["api_key"] else "no-key"
        mic_ok = "ready" if detect_audio_input_available() else "missing"
        tts_eng = self.tts.active_engine
        stt_eng = self.transcriber.active_engine if self.stt_cb.currentText() == "auto" else self.stt_cb.currentText()
        hk_msg = self._hotkey_listener.status_message if self._hotkey_listener else "off"
        gm = self.game_cb.currentText().strip().lower() if hasattr(self, "game_cb") else self.config.game_mode
        rw = self.res_w_sb.value() if hasattr(self, "res_w_sb") else self.config.max_image_width
        rh = self.res_h_sb.value() if hasattr(self, "res_h_sb") else self.config.max_image_height
        rq = self.quality_sb.value() if hasattr(self, "quality_sb") else self.config.jpeg_quality
        steps_lbl = "unlimited" if gm != "off" else str(self.steps_sb.value())
        ctx_lbl = "on" if (not hasattr(self, "use_context_cb") or self.use_context_cb.isChecked()) else "off"
        self.status_line.setText(
            f"Session: {session} | Res: {rw}x{rh} q={rq}% ({gm}, steps={steps_lbl}, ctx={ctx_lbl}) | Gemini: {g_ok} | Claude: {c_ok} | Mic: {mic_ok} | STT: {stt_eng} | TTS: {tts_eng} | Tap: {hk_msg} | Stop: Esc×2"
        )

    def _position_bottom_center(self) -> None:
        self.adjustSize()
        screen = QApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        x = geo.x() + (geo.width() - self.width()) // 2
        y = geo.y() + geo.height() - self.height() - 14
        self.move(x, y)

    def _resize_anchored(self) -> None:
        """Resize while keeping the bottom edge pinned above the taskbar (or where dragged)."""
        old_bottom = self.y() + self.height()
        old_center_x = self.x() + self.width() // 2
        self.adjustSize()
        if self._user_moved:
            self.move(old_center_x - self.width() // 2, max(0, old_bottom - self.height()))
        else:
            self._position_bottom_center()

    def _hide_reply_bar(self) -> None:
        if hasattr(self, "reply_bar"):
            self.reply_bar.hide()
            self._resize_anchored()

    def _append_log(self, msg: str) -> None:
        self.log_view.appendPlainText(msg)
        if msg.startswith(("[ERROR]", "[WARN]")) and hasattr(self, "reply_bar"):
            self.reply_label.setText(msg[:220])
            self.reply_bar.show()
            self._resize_anchored()

    def _on_ai_text(self, text: str) -> None:
        clean = (text or "").strip()
        if not clean:
            return
        self.status_line.setText(clean[:160])
        if hasattr(self, "reply_bar"):
            self.reply_label.setText(clean[:280])
            self.reply_bar.show()
            self._resize_anchored()

    def _set_state(self, state: str) -> None:
        self.status_dot.set_state(state)

    def _on_level(self, val: int) -> None:
        self.mic_bar.setValue(max(0, min(100, val)))

    def _on_annotate_point(self, x: int, y: int, label: str) -> None:
        if self.overlay_cb.isChecked():
            self.overlay.show_point(x, y, label=label)

    def _on_annotate_region(self, x0: int, y0: int, x1: int, y1: int, label: str) -> None:
        if self.overlay_cb.isChecked():
            self.overlay.show_region((x0, y0, x1, y1), label=label)

    def _on_toggle_drawer(self) -> None:
        show = not self.drawer.isVisible()
        self.drawer.setVisible(show)
        self.drawer_btn.setText("Settings ▾" if show else "Settings ▴")
        self._resize_anchored()

    def _on_speak_checkbox_toggled(self, enabled: bool) -> None:
        self.tts.enabled = bool(enabled)
        self.tts_btn.setText("Speak" if self.tts.enabled else "Muted")
        if not self.tts.enabled:
            self.tts.stop()

    def _on_toggle_tts(self) -> None:
        enabled = not self.tts.enabled
        if hasattr(self, "speak_cb"):
            self.speak_cb.setChecked(enabled)
        else:
            self._on_speak_checkbox_toggled(enabled)

    def _on_toggle_mic(self) -> None:
        if not self.recorder.is_recording:
            self.tts.stop()
            try:
                self.recorder.start()
            except Exception as exc:
                self._append_log(f"[MIC ERR] {exc}")
                self.drawer.show()
                if hasattr(self, "tabs"):
                    self.tabs.setCurrentIndex(1)
                self.drawer_btn.setText("Settings ▾")
                self._resize_anchored()
                return
            self.mic_btn.setObjectName("MicBtnActive")
            self.mic_btn.setText("Rec")
            self.mic_btn.style().unpolish(self.mic_btn)
            self.mic_btn.style().polish(self.mic_btn)
            self._set_state("listening")
            self._append_log("[MIC] Listening… tap Right Alt or click Rec to send.")
        else:
            wav_bytes = self.recorder.stop()
            self.mic_btn.setObjectName("")
            self.mic_btn.setText("Mic")
            self.mic_btn.style().unpolish(self.mic_btn)
            self.mic_btn.style().polish(self.mic_btn)

            provider = self.provider_cb.currentText().strip().lower()
            stt_mode = self.stt_cb.currentText().strip().lower()
            is_running = self._engine is not None and self._engine.is_running

            # Fastest path: send voice audio straight to Gemini with the screenshot (0 extra STT round-trip).
            if provider == "gemini" and stt_mode in {"auto", "direct"} and not is_running and wav_bytes:
                self._set_state("thinking")
                self._append_log("[MIC] Sending audio straight to Gemini…")
                self._start_task("", audio_bytes=wav_bytes, audio_mime="audio/wav")
                return

            self._set_state("transcribing")
            self._append_log("[MIC] Transcribing audio…")
            gen = self._task_gen
            threading.Thread(target=self._transcribe_worker, args=(wav_bytes, gen), daemon=True).start()

    def _transcribe_worker(self, wav_bytes: bytes, gen: int | None = None) -> None:
        if gen is None:
            gen = self._task_gen
        try:
            text = self.transcriber.transcribe(wav_bytes)
            if gen != self._task_gen:
                return
            self._bridge.transcript_sig.emit(text)
        except Exception as exc:
            if gen != self._task_gen:
                return
            self._bridge.log_sig.emit(f"[STT ERR] {exc}")
            self._bridge.state_sig.emit("idle")

    def _on_transcript(self, text: str) -> None:
        clean = (text or "").strip()
        if not clean:
            self._append_log("[STT] No speech detected.")
            self._set_state("idle")
            return
        self._append_log(f"[YOU] {clean}")
        self.input_edit.setText(clean)
        if not hasattr(self, "auto_send_voice_cb") or self.auto_send_voice_cb.isChecked():
            self._on_submit()
        else:
            self._set_state("idle")
            self.input_edit.setFocus()

    def _build_runtime_config(self) -> Config:
        gm = self.game_cb.currentText().strip().lower() if hasattr(self, "game_cb") else self.config.game_mode
        if hasattr(self, "res_w_sb"):
            mw, mh, jq = self.res_w_sb.value(), self.res_h_sb.value(), self.quality_sb.value()
        elif gm != "off" and gm in GAME_MODE_PRESETS:
            mw, mh, jq = GAME_MODE_PRESETS[gm]
        else:
            mw, mh, jq = self.config.max_image_width, self.config.max_image_height, self.config.jpeg_quality
        stt_url = self.stt_url_edit.text().strip() if hasattr(self, "stt_url_edit") else self.config.stt_url
        stt_model = self.stt_model_edit.text().strip() if hasattr(self, "stt_model_edit") else self.config.stt_model
        return Config(
            provider=self.provider_cb.currentText().strip().lower(),
            model=self.model_cb.currentText().strip(),
            api_base=self.base_url_edit.text().strip() if hasattr(self, "base_url_edit") else self.config.api_base,
            api_key=self.config.api_key,
            display_backend=self.backend_cb.currentText().strip().lower(),
            monitor=self.monitor_sb.value(),
            max_steps=self.steps_sb.value(),
            max_image_width=mw,
            max_image_height=mh,
            jpeg_quality=jq,
            image_path=self.config.image_path,
            dry_run=self.dry_run_cb.isChecked(),
            confirm=self.confirm_cb.isChecked(),
            action_speed=self.speed_cb.currentText().strip().lower(),
            audit_log=self.config.audit_log,
            tts_enabled=self.tts.enabled,
            tts_engine=self.tts_cb.currentText().strip().lower(),
            piper_model=self.config.piper_model,
            stt_engine=self.stt_cb.currentText().strip().lower(),
            stt_url=stt_url or self.config.stt_url,
            stt_model=stt_model or self.config.stt_model,
            stt_api_key=self.config.stt_api_key,
            ptt_key=self._ptt_key,
            overlay_enabled=self.overlay_cb.isChecked(),
            narrate_actions=self.narrate_cb.isChecked() if hasattr(self, "narrate_cb") else self.config.narrate_actions,
            auto_send_voice=self.auto_send_voice_cb.isChecked() if hasattr(self, "auto_send_voice_cb") else self.config.auto_send_voice,
            use_context=self.use_context_cb.isChecked() if hasattr(self, "use_context_cb") else self.config.use_context,
            retry_empty_response=self.retry_empty_cb.isChecked() if hasattr(self, "retry_empty_cb") else self.config.retry_empty_response,
            history_image_keep=self.history_frames_sb.value() if hasattr(self, "history_frames_sb") else self.config.history_image_keep,
            max_tokens=self.max_tokens_sb.value() if hasattr(self, "max_tokens_sb") else self.config.max_tokens,
            game_mode=gm,
            system_prompt=self.config.system_prompt,
        )

    def _on_submit(self) -> None:
        prompt = self.input_edit.text().strip()
        if not prompt:
            return
        self.input_edit.clear()

        # If a task is already running, steer it in real time (Skydive behavior!).
        if self._engine is not None and self._engine.is_running:
            self._engine.steer(prompt)
            return

        self._start_task(prompt)

    def _start_task(
        self,
        prompt: str,
        *,
        audio_bytes: bytes | None = None,
        audio_mime: str = "audio/wav",
    ) -> None:
        self._task_gen += 1
        gen = self._task_gen
        cfg = self._build_runtime_config()
        self.overlay.set_monitor(cfg.monitor)
        if prompt:
            self._append_log(f"[TASK] {prompt}")
        elif audio_bytes:
            self._append_log("[TASK] (direct voice audio)")
        if not self.drawer.isVisible():
            self.status_dot.set_state("thinking")

        def _log_bridge(msg: str) -> None:
            if gen == self._task_gen:
                self._bridge.log_sig.emit(msg)

        def _text_bridge(txt: str) -> None:
            if gen == self._task_gen:
                self._bridge.text_sig.emit(txt)

        def _state_bridge(st: str) -> None:
            if gen == self._task_gen:
                self._bridge.state_sig.emit(st)

        def _confirm_bridge(action: Action, reason: str) -> bool:
            if gen != self._task_gen:
                return False
            self._confirm_event.clear()
            self._confirm_result = False
            self._bridge.confirm_sig.emit(action.summary(), reason)
            self._confirm_event.wait(timeout=120)
            return self._confirm_result and gen == self._task_gen

        def _annotate_bridge(action: Action) -> None:
            if gen != self._task_gen:
                return
            label = action.intent or action.summary()
            if action.region is not None:
                x0, y0, x1, y1 = action.region
                self._bridge.annotate_region_sig.emit(x0, y0, x1, y1, label)
            elif action.x is not None and action.y is not None:
                self._bridge.annotate_point_sig.emit(action.x, action.y, label)

        try:
            backend = create_backend(cfg)
            engine = WaterDiveEngine(
                cfg,
                backend=backend,
                tts=self.tts,
                on_log=_log_bridge,
                on_text=_text_bridge,
                on_annotate=_annotate_bridge,
                on_state=_state_bridge,
                confirm_callback=_confirm_bridge,
            )
        except Exception as exc:
            msg = f"[ERROR] Failed to start: {exc}"
            self._append_log(msg)
            self._on_ai_text(f"Error: {exc}")
            self._set_state("idle")
            return
        self._engine = engine

        def _runner() -> None:
            try:
                engine.run(prompt, audio_bytes=audio_bytes, audio_mime=audio_mime)
            except Exception as exc:
                if not getattr(engine, "_error_logged", False):
                    _log_bridge(f"[ERROR] {exc}")
                    _text_bridge(f"Error: {exc}")
                _state_bridge("idle")
            finally:
                if gen == self._task_gen:
                    self._bridge.run_finished_sig.emit()

        self._worker = threading.Thread(target=_runner, name="waterdive-agent", daemon=True)
        self._worker.start()

    def _show_confirm_bar(self, summary: str, reason: str) -> None:
        self.confirm_label.setText(f"Confirm: {summary}  ({reason})")
        self.confirm_bar.show()
        self._resize_anchored()

    def _resolve_confirm(self, approved: bool) -> None:
        self._confirm_result = approved
        self.confirm_bar.hide()
        self._resize_anchored()
        self._confirm_event.set()

    def _on_run_finished(self) -> None:
        self.confirm_bar.hide()
        self._resize_anchored()

    def _on_stop(self) -> None:
        self._task_gen += 1
        if self.recorder.is_recording:
            self.recorder.stop()
            self.mic_btn.setObjectName("")
            self.mic_btn.setText("Mic")
            self.mic_btn.style().unpolish(self.mic_btn)
            self.mic_btn.style().polish(self.mic_btn)
        if self._engine is not None:
            self._engine.stop()
        self._resolve_confirm(False)
        self.tts.stop()
        self.overlay.clear_marks()
        self._set_state("stopped")

    def _on_escape_pressed(self) -> None:
        now = time.monotonic()
        if now - self._last_esc_ts <= 1.0:
            self._append_log("[EMERGENCY STOP] Esc×2 detected.")
            self._on_stop()
        self._last_esc_ts = now

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._user_moved = True
            # On Wayland, compositor-managed move lets frameless windows drag freely.
            win_handle = self.windowHandle()
            if win_handle is not None and os.environ.get("QT_QPA_PLATFORM") == "wayland":
                try:
                    if win_handle.startSystemMove():
                        event.accept()
                        return
                except Exception:
                    pass
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            self.pill.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.drag_handle.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._drag_offset = None
        self.pill.setCursor(Qt.CursorShape.OpenHandCursor)
        self.drag_handle.setCursor(Qt.CursorShape.OpenHandCursor)
        event.accept()

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        # Avoid double-triggering when the global evdev listener is already watching Right Alt.
        if self._hotkey_listener is not None and self._hotkey_listener.active:
            return super().eventFilter(obj, event)
        if self._ptt_key == "off":
            return super().eventFilter(obj, event)
        etype = event.type()
        if etype in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and not event.isAutoRepeat():
            target_code = EVDEV_KEY_CODES.get(self._ptt_key, 100)
            is_target = matches_qt_ptt_key(event, self._ptt_key)
            val = 1 if etype == QEvent.Type.KeyPress else 0
            code = target_code if is_target else -1
            if self._qt_tap_detector.handle_key(code, val):
                self._on_toggle_mic()
                return True
        return super().eventFilter(obj, event)

    def closeEvent(self, event) -> None:  # noqa: N802
        if self._hotkey_listener is not None:
            self._hotkey_listener.stop()
        self._on_stop()
        self.overlay.close()
        self.tts.close()
        super().closeEvent(event)


def _app_icon_path() -> Path | None:
    """Locate the WaterDive app logo asset (prefers crisp upscaled PNG, falls back to JPG)."""
    assets_dir = Path(__file__).resolve().parents[1] / "assets"
    for name in ("waterdive-logo.png", "waterdive-logo.jpg"):
        candidate = assets_dir / name
        if candidate.is_file():
            return candidate
    return None


def _has_desktop_entry(app_id: str) -> bool:
    """Return True only if <app_id>.desktop exists in XDG application directories."""
    data_home = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    data_dirs = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
    for base in [data_home, *(Path(d) for d in data_dirs if d)]:
        if (base / "applications" / f"{app_id}.desktop").is_file():
            return True
    return False


def launch_gui(config: Config, *, qt_platform: str | None = None) -> int:
    """Launch the WaterDive floating pill GUI."""
    if qt_platform and "QT_QPA_PLATFORM" not in os.environ:
        os.environ["QT_QPA_PLATFORM"] = qt_platform
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("WaterDive")
    # Avoid Qt host portal QDBusError when running directly from the repo with no .desktop entry.
    if _has_desktop_entry("waterdive"):
        app.setDesktopFileName("waterdive")
    icon_path = _app_icon_path()
    if icon_path is not None:
        app.setWindowIcon(QIcon(str(icon_path)))
    app.setQuitOnLastWindowClosed(True)
    win = WaterDiveWindow(config)
    win.show()
    return app.exec()
