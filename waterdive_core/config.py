"""Configuration, model presets, speed settings, and minimal .env loader."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

GEMINI_MODELS: tuple[str, ...] = (
    "gemini-helium",
    "gemini-4-carbon",
    "gemini-4-neon",
    "gemini-2.5-flash",
)

CLAUDE_MODELS: tuple[str, ...] = (
    "claude-sonnet-5-6",
    "claude-opus-5-6",
    "claude-haiku-5-5",
)

ACTION_SPEED_DELAYS: dict[str, float] = {
    "deliberate": 0.90,
    "balanced": 0.35,
    "fast": 0.08,
}

DEFAULT_SYSTEM_PROMPT = (
    "You are WaterDive, a fast, helpful desktop computer-use assistant running on Linux. "
    "Observe the screenshot carefully, explain each step briefly and naturally (your words may be spoken aloud to the user), "
    "and take precise actions to complete the user's request. "
    "Never submit payments, permanently delete important files, send external messages, or change security settings "
    "without clearly stating what you are about to do so the user can confirm. "
    "When the task is done, stop calling tools and give a concise spoken-friendly summary."
)


def load_env_file(path: Path | str = ".env") -> None:
    """Load simple KEY=VALUE lines from a .env file without requiring python-dotenv."""
    env_path = Path(path)
    if not env_path.is_file():
        return
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except OSError:
        pass


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def default_model_for(provider: str) -> str:
    p = provider.strip().lower()
    if p == "claude":
        return os.environ.get("WATERDIVE_CLAUDE_MODEL") or CLAUDE_MODELS[0]
    if p == "mock":
        return "mock-demo"
    return os.environ.get("WATERDIVE_GEMINI_MODEL") or GEMINI_MODELS[0]


def models_for(provider: str) -> tuple[str, ...]:
    p = provider.strip().lower()
    if p == "claude":
        return CLAUDE_MODELS
    if p == "mock":
        return ("mock-demo",)
    return GEMINI_MODELS


@dataclass
class Config:
    """Runtime configuration shared by CLI, X11, Wayland, and GUI entry points."""

    provider: str = field(default_factory=lambda: os.environ.get("WATERDIVE_PROVIDER", "gemini").lower())
    model: str = ""
    display_backend: str = field(
        default_factory=lambda: os.environ.get("WATERDIVE_DISPLAY_BACKEND", "auto").lower()
    )
    monitor: int = 1
    max_steps: int = 20
    max_image_width: int = 1280
    max_image_height: int = 800
    jpeg_quality: int = 82
    image_path: str | None = None
    dry_run: bool = field(default_factory=lambda: _env_bool("WATERDIVE_DRY_RUN", True))
    confirm: bool = field(default_factory=lambda: _env_bool("WATERDIVE_CONFIRM", True))
    action_speed: str = field(
        default_factory=lambda: os.environ.get("WATERDIVE_ACTION_SPEED", "balanced").lower()
    )
    audit_log: str = "waterdive_audit.jsonl"
    tts_enabled: bool = True
    tts_engine: str = field(default_factory=lambda: os.environ.get("WATERDIVE_TTS_ENGINE", "auto").lower())
    piper_model: str = field(default_factory=lambda: os.environ.get("WATERDIVE_PIPER_MODEL", ""))
    stt_engine: str = field(default_factory=lambda: os.environ.get("WATERDIVE_STT_ENGINE", "auto").lower())
    ptt_key: str = field(default_factory=lambda: os.environ.get("WATERDIVE_PTT_KEY", "right_alt").lower())
    overlay_enabled: bool = True
    narrate_actions: bool = True
    history_image_keep: int = 3
    max_tokens: int = 1024
    system_prompt: str = DEFAULT_SYSTEM_PROMPT

    def __post_init__(self) -> None:
        self.provider = self.provider.strip().lower()
        if not self.model:
            self.model = default_model_for(self.provider)
        if self.action_speed not in ACTION_SPEED_DELAYS:
            self.action_speed = "balanced"
        self.display_backend = self.display_backend.strip().lower()
        self.ptt_key = (self.ptt_key or "right_alt").strip().lower()
        self.max_steps = max(1, int(self.max_steps))
        self.monitor = max(1, int(self.monitor))
        self.max_image_width = max(320, int(self.max_image_width))
        self.max_image_height = max(240, int(self.max_image_height))
        self.history_image_keep = max(1, int(self.history_image_keep))

    @property
    def step_delay_seconds(self) -> float:
        return ACTION_SPEED_DELAYS.get(self.action_speed, 0.35)
