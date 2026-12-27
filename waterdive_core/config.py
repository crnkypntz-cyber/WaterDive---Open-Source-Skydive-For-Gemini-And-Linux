"""Configuration, model presets, speed settings, and minimal .env loader."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

GEMINI_MODELS: tuple[str, ...] = (
    "gemini-helium",
    "gemini-3.5-flash-lite",
    "gemini-3.1-flash-lite",
    "gemini-4-carbon",
    "gemini-4-neon",
)

CLAUDE_MODELS: tuple[str, ...] = (
    "claude-sonnet-5-6",
    "claude-opus-5-6",
    "claude-haiku-5-5",
)

OLLAMA_MODELS: tuple[str, ...] = (
    "qwen3.5:4b",
    "qwen3-vl:8b",
    "qwen2.5vl:7b",
    "gemma3:12b",
    "gemma3:4b",
    "gpt-oss:20b",
    "llama3.2-vision:11b",
)

LOCAL_MODELS: tuple[str, ...] = (
    "qwen3-vl",
    "qwen2.5-vl-7b-instruct",
    "gemma-3-12b-it",
    "gpt-oss-20b",
    "local-model",
)

DEFAULT_OLLAMA_HOST = "http://127.0.0.1:11434"
DEFAULT_LOCAL_BASE_URL = "http://127.0.0.1:1234/v1"
DEFAULT_LOCAL_STT_URL = "http://127.0.0.1:8080/v1/audio/transcriptions"
DEFAULT_LOCAL_STT_MODEL = "whisper-1"

ACTION_SPEED_DELAYS: dict[str, float] = {
    "deliberate": 0.35,
    "balanced": 0.04,
    "fast": 0.0,
}

# (max_width, max_height, jpeg_quality) — drastically lowers screenshot size for fast games.
GAME_MODE_PRESETS: dict[str, tuple[int, int, int]] = {
    "off": (1280, 800, 82),
    "snake": (320, 180, 45),   # Ultra-lightweight for 2D/grid games (Snake, Tetris, Pong)
    "game": (480, 270, 50),    # Balanced low-latency default Game Mode
    "fps": (640, 360, 55),     # 3D readability for Minecraft, Counter-Strike, etc.
}


def parse_resolution(raw: str | None) -> tuple[int, int] | None:
    """Parse a 'WxH' string like '320x180' or '480x270' into (width, height)."""
    if not raw:
        return None
    cleaned = raw.strip().lower().replace("*", "x")
    if "x" not in cleaned:
        return None
    w_s, _, h_s = cleaned.partition("x")
    try:
        w, h = int(w_s.strip()), int(h_s.strip())
    except ValueError:
        return None
    if w <= 0 or h <= 0:
        return None
    return (max(120, min(3840, w)), max(90, min(2160, h)))

DEFAULT_SYSTEM_PROMPT = (
    "You are WaterDive, an ultra-fast, KEYBOARD-ONLY desktop AI running on Linux "
    "(native Wayland and X11).\n"
    "\n"
    "STRICT KEYBOARD-ONLY RULE:\n"
    "- Mouse input is DISABLED and REMOVED. NEVER emit click, double_click, right_click, "
    "middle_click, move, drag, scroll, mouse_down, or mouse_up actions.\n"
    "- Control everything strictly using the keyboard: `type`, `key`, `hotkey`, `hold_key`, "
    "`key_down`, and `key_up`.\n"
    "\n"
    "YOUR POWER, PROCESSING & ABILITIES:\n"
    "1. Live Desktop Vision: You receive live screenshots of the user's active monitor and can "
    "read UI layouts, focused elements, text, terminals, browsers, forms, tests, and apps.\n"
    "2. Instant Keyboard Control: You can type literal text (with optional Enter), press any "
    "individual key (`tab`, `enter`, `space`, `up`, `down`, `left`, `right`, `escape`, "
    "`page_down`, `page_up`, `home`, `end`, `backspace`, `delete`, `f1`..`f12`), trigger "
    "multi-key hotkeys (`ctrl+l`, `ctrl+f`, `ctrl+t`, `ctrl+w`, `ctrl+c`, `ctrl+v`, `ctrl+a`, "
    "`shift+tab`, `alt+tab`, `super`), repeat keys, and hold keys.\n"
    "3. Voice & Spoken Output Loop: The user can speak with a tap of Right Alt (or type in the "
    "floating pill) and steer you mid-task. Keep spoken replies brief, clear, and natural.\n"
    "4. Instant Loop: Every action fires immediately with zero delay, a fresh frame is captured, "
    "and WaterDive repeats until you finish or the user hits Stop (Esc×2).\n"
    "\n"
    "KEYBOARD WORKFLOWS:\n"
    "- Launching apps & browsing: Use `super` (launcher) or `alt+tab` (switch windows), "
    "`ctrl+l` (address bar), `ctrl+t` (new tab), `ctrl+f` (find text), `tab` / `shift+tab` "
    "to jump focus, `enter` to open, `escape` to close menus.\n"
    "- Surveys & forms: Use `tab` / `shift+tab` to move focus to each field/radio/checkbox/button, "
    "`up`/`down`/`left`/`right` arrows to select radio options, `space` to toggle checkboxes or "
    "press focused buttons, and `enter` to advance. Pause to confirm before irreversible final "
    "Submit/Send/Purchase actions.\n"
    "- Reading & summarizing long emails or pages: Use `page_down`, `space`, `down`, or `end` "
    "(and `page_up`/`home`) to scroll the focused pane, read each fresh screenshot to the bottom, "
    "and then deliver a concise spoken summary.\n"
    "- Math tests & multiple-choice (A / B / C / D): Read the entire problem and ALL options "
    "(A, B, C, D). Solve and double-check the math step by step before picking. Use `tab` to "
    "focus the answer group and `up`/`down`/`left`/`right` or `space` to select the exact "
    "correct choice letter, confirm it is selected on the next screenshot, and give brief spoken "
    "reasoning with your chosen letter.\n"
    "- Games: Use arrow keys, `WASD`, `space`, `enter`, `key_down`/`key_up`/`hold_key`, and "
    "`screenshot` whenever you need a fresh frame. Game Mode has NO step limit.\n"
    "\n"
    "OPERATING RULES & SAFETY:\n"
    "- ALWAYS ACT, DO NOT JUST INSTRUCT: Execute keyboard actions immediately instead of telling "
    "the user what to press.\n"
    "- NEVER return an empty response: either execute keyboard action(s) or speak a clear, brief answer.\n"
    "- NEVER submit payments, delete important files, run destructive shell commands, send external "
    "emails/messages, or change security settings without asking for confirmation first.\n"
    "- When Context is disabled, rely solely on the current screenshot and current request.\n"
    "- When finished, stop issuing actions and give a concise, spoken-friendly summary."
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
    if p == "ollama":
        return os.environ.get("WATERDIVE_OLLAMA_MODEL") or OLLAMA_MODELS[0]
    if p == "local":
        return os.environ.get("WATERDIVE_LOCAL_MODEL") or LOCAL_MODELS[0]
    if p == "mock":
        return "mock-demo"
    return os.environ.get("WATERDIVE_GEMINI_MODEL") or GEMINI_MODELS[0]


def default_base_url_for(provider: str) -> str:
    p = provider.strip().lower()
    if p == "ollama":
        return (
            os.environ.get("WATERDIVE_OLLAMA_HOST")
            or os.environ.get("OLLAMA_HOST")
            or DEFAULT_OLLAMA_HOST
        ).rstrip("/")
    if p == "local":
        return (os.environ.get("WATERDIVE_LOCAL_BASE_URL") or DEFAULT_LOCAL_BASE_URL).rstrip("/")
    return ""


def models_for(provider: str) -> tuple[str, ...]:
    p = provider.strip().lower()
    if p == "claude":
        return CLAUDE_MODELS
    if p == "ollama":
        return OLLAMA_MODELS
    if p == "local":
        return LOCAL_MODELS
    if p == "mock":
        return ("mock-demo",)
    return GEMINI_MODELS


@dataclass
class Config:
    """Runtime configuration shared by CLI, X11, Wayland, and GUI entry points."""

    provider: str = field(default_factory=lambda: os.environ.get("WATERDIVE_PROVIDER", "gemini").lower())
    model: str = ""
    api_base: str = ""
    api_key: str = ""
    display_backend: str = field(
        default_factory=lambda: os.environ.get("WATERDIVE_DISPLAY_BACKEND", "auto").lower()
    )
    monitor: int = 1
    max_steps: int = 20
    max_image_width: int = 1280
    max_image_height: int = 800
    jpeg_quality: int = 82
    image_path: str | None = None
    dry_run: bool = field(default_factory=lambda: _env_bool("WATERDIVE_DRY_RUN", False))
    confirm: bool = field(default_factory=lambda: _env_bool("WATERDIVE_CONFIRM", True))
    action_speed: str = field(
        default_factory=lambda: os.environ.get("WATERDIVE_ACTION_SPEED", "fast").lower()
    )
    audit_log: str = "waterdive_audit.jsonl"
    tts_enabled: bool = True
    tts_engine: str = field(default_factory=lambda: os.environ.get("WATERDIVE_TTS_ENGINE", "auto").lower())
    piper_model: str = field(default_factory=lambda: os.environ.get("WATERDIVE_PIPER_MODEL", ""))
    stt_engine: str = field(default_factory=lambda: os.environ.get("WATERDIVE_STT_ENGINE", "auto").lower())
    stt_url: str = field(
        default_factory=lambda: os.environ.get("WATERDIVE_STT_URL", DEFAULT_LOCAL_STT_URL)
    )
    stt_model: str = field(
        default_factory=lambda: os.environ.get("WATERDIVE_STT_MODEL", DEFAULT_LOCAL_STT_MODEL)
    )
    stt_api_key: str = field(default_factory=lambda: os.environ.get("WATERDIVE_STT_API_KEY", ""))
    ptt_key: str = field(default_factory=lambda: os.environ.get("WATERDIVE_PTT_KEY", "right_alt").lower())
    overlay_enabled: bool = True
    narrate_actions: bool = True
    auto_send_voice: bool = True
    use_context: bool = field(default_factory=lambda: _env_bool("WATERDIVE_USE_CONTEXT", True))
    retry_empty_response: bool = True
    game_mode: str = field(default_factory=lambda: os.environ.get("WATERDIVE_GAME_MODE", "off").lower())
    history_image_keep: int = 3
    max_tokens: int = 1024
    system_prompt: str = DEFAULT_SYSTEM_PROMPT

    def __post_init__(self) -> None:
        self.provider = self.provider.strip().lower()
        if not self.model:
            self.model = default_model_for(self.provider)
        if not self.api_base:
            self.api_base = default_base_url_for(self.provider)
        else:
            self.api_base = self.api_base.strip().rstrip("/")
        if self.provider == "local" and not self.api_key:
            self.api_key = os.environ.get("WATERDIVE_LOCAL_API_KEY", "")
        gm = (self.game_mode or "off").strip().lower()
        if gm in {"1", "true", "yes", "on"}:
            gm = "game"
        if gm not in GAME_MODE_PRESETS:
            gm = "off"
        self.game_mode = gm
        if gm != "off":
            gw, gh, gq = GAME_MODE_PRESETS[gm]
            if self.max_image_width == 1280 and self.max_image_height == 800:
                self.max_image_width, self.max_image_height = gw, gh
            if self.jpeg_quality == 82:
                self.jpeg_quality = gq
            if self.history_image_keep == 3:
                self.history_image_keep = 1
        if self.action_speed not in ACTION_SPEED_DELAYS:
            self.action_speed = "balanced"
        self.display_backend = self.display_backend.strip().lower()
        self.ptt_key = (self.ptt_key or "right_alt").strip().lower()
        self.max_steps = max(1, int(self.max_steps))
        self.monitor = max(1, int(self.monitor))
        self.max_image_width = max(120, int(self.max_image_width))
        self.max_image_height = max(90, int(self.max_image_height))
        self.jpeg_quality = max(25, min(95, int(self.jpeg_quality)))
        self.history_image_keep = max(1, int(self.history_image_keep))

    @property
    def step_delay_seconds(self) -> float:
        return ACTION_SPEED_DELAYS.get(self.action_speed, 0.35)
