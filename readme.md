# WaterDive

**WaterDive** is a free, lightweight, open-source Linux alternative to ChatGPT's **Skydive** app. It lets **Google Gemini** or **Anthropic Claude** see your screen, explain what it is doing out loud, listen to your voice with a single tap of **Right Alt**, and control your **mouse and keyboard** on both **Wayland** and **X11** desktops.

> **TL;DR — Quick Controls**
> - **Tap `Right Alt`** once to start talking, tap **`Right Alt`** again to send (works globally on Wayland & X11 with `evdev` + `input` group, or while the pill is focused without extra setup).
> - **Click `Safe` → `LIVE`** (or pass `--live`) to let the AI actually move your mouse, click, drag, scroll, and type on your keyboard.
> - **Press `Esc` twice** (within 1 second) or click **`Stop`** to halt immediately and silence speech.

---

## Table of Contents

1. [What WaterDive Can Do](#what-waterdive-can-do)
2. [How Safe Mode vs Live Mouse & Keyboard Control Works](#how-safe-mode-vs-live-mouse--keyboard-control-works)
3. [Quick Start (5 Minutes)](#quick-start-5-minutes)
4. [System Dependencies by Linux Distro](#system-dependencies-by-linux-distro)
5. [Wayland Permissions & `ydotoold` Setup](#wayland-permissions--ydotoold-setup)
6. [Global `Right Alt` Tap-to-Speak Setup](#global-right-alt-tap-to-speak-setup)
7. [API Keys & Model Selection (Gemini & Claude)](#api-keys--model-selection-gemini--claude)
8. [Voice Setup (Microphone, STT, and Spoken AI Output)](#voice-setup-microphone-stt-and-spoken-ai-output)
9. [Using the Floating Pill GUI](#using-the-floating-pill-gui)
10. [Hotkeys & Controls Reference](#hotkeys--controls-reference)
11. [CLI Reference & Examples](#cli-reference--examples)
12. [Supported Mouse & Keyboard Actions](#supported-mouse--keyboard-actions)
13. [Configuration & `.env` Variables](#configuration--env-variables)
14. [Project Layout](#project-layout)
15. [Troubleshooting](#troubleshooting)
16. [Safety, Privacy & Audit Logs](#safety-privacy--audit-logs)
17. [Running Tests](#running-tests)
18. [License](#license)

---

## What WaterDive Can Do

- **Full Gemini & Claude Computer-Use Support**
  - **Google Gemini** (`google-genai>=2.7.0`) via the Interactions API desktop `computer_use` toolset (`gemini-helium` default; also supports `gemini-4-carbon`, `gemini-4-neon`, `gemini-2.5-flash`). Includes `0–999` normalized coordinate scaling, action `intent` narration, prompt-injection detection, and upstream `safety_decision` flags.
  - **Anthropic Claude** (`anthropic>=2.0.0`) via the Messages API `computer_toolset_20260801` (`claude-sonnet-5-6` default; also supports `claude-opus-5-6`, `claude-haiku-5-5`). Supports all 17 member tools including full-resolution `zoom`, sequential batch execution with exact halt-on-error semantics, screenshot-to-display coordinate scaling, and sliding image-history pruning.
  - **Offline Mock Mode** (`--provider mock`) to test the GUI, overlay, voice UI, and logs at zero API cost.
- **Native Wayland & X11 Editions**
  - **`waterdive_wayland.py`** — Wayland capture (`grim` on wlroots/Hyprland/Sway/Niri, `spectacle` on KDE Plasma, `gnome-screenshot` on GNOME) and input (`ydotool` + `wtype`, with `dotool` fallback).
  - **`waterdive_x11.py`** — X11 capture (`mss`, with `scrot`/`import` fallback) and input (`xdotool`).
  - **`waterdive_ui.py` / `waterdive.py`** — Auto-detects Wayland vs X11 from `XDG_SESSION_TYPE`, `WAYLAND_DISPLAY`, and `DISPLAY`.
- **Tap-to-Speak Voice Input (`Right Alt` default)**
  - Clean **solo-tap detection** so pressing `Right Alt` + another key (e.g., `AltGr` characters or window shortcuts) will **not** accidentally trigger the microphone.
  - Live microphone level meter right inside the floating pill.
  - STT routing: Gemini audio transcription (zero heavy local model needed), optional offline `faster-whisper`, or optional `SpeechRecognition`.
- **Spoken AI Output (Interruptible TTS)**
  - Speaks AI replies and short action summaries out loud while working.
  - Supports free offline local Linux engines (`piper`, `espeak-ng`, `spd-say`, `festival`) and optional studio-quality **Gemini Cloud TTS** (`gemini-3.8-flash-tts`).
  - Interrupts immediately whenever you tap `Right Alt` to speak, click **Muted**, or hit **Stop / `Esc×2`**.
- **Skydive-Style Floating Pill & On-Screen Overlay**
  - Draggable, translucent, always-on-top dark pill with status dot, text/steer box, mic meter, **`Safe` / `LIVE`** badge, **`Speak` / `Muted`** toggle, **`Stop`**, and expandable settings/log drawer.
  - Transparent click-through **on-screen annotation overlay** drawing pulsing target rings, zoom boxes, and short callout notes over your desktop.
  - **Mid-run steering**: Type a follow-up instruction while the AI is mid-task to redirect it on the next turn without restarting.
- **Lightweight by Design**
  - Lazy imports keep CLI startup fast and allow skipping unused SDKs or audio/GUI extras.
  - Screenshots are resized proportionally to `1280×800` JPEG by default, and Claude old-image history is pruned automatically to keep token usage and RAM low.

---

## How Safe Mode vs Live Mouse & Keyboard Control Works

WaterDive starts in **Dry-Run (`Safe`) mode by default** so nothing moves on your desktop until you explicitly enable control.

| Mode | Pill Button | CLI Flag | Behavior |
| --- | --- | --- | --- |
| **Dry-Run (Default)** | `Safe` | *(default)* | Captures screenshots, runs the AI, highlights targets on the overlay, speaks replies, and logs what it *would* click/type — **no real OS mouse or keyboard input is emitted**. |
| **Live + Confirm (Recommended)** | `LIVE` + `Confirm actions` checked | `--live --confirm` | **AI controls your mouse & keyboard**, and pauses for your approval (`Allow` / `Deny`) before mutating or sensitive actions. |
| **Live Auto** | `LIVE` + `Confirm actions` unchecked | `--live` | **AI controls your mouse & keyboard directly** without pausing for every click/keystroke, while still pausing for destructive text hints (`rm -rf`, `sudo `, `mkfs`, etc.), sensitive shortcuts (`Ctrl+Alt+Delete`, `Ctrl+Q`), and upstream model safety flags. |

You can switch between `Safe` and `LIVE` at any time by clicking the **`Safe` / `LIVE`** button right on the floating pill (or toggling **Dry-run** in the drawer).

---

## Quick Start (5 Minutes)

### 1. Clone and create a virtual environment

```bash
git clone https://github.com/crnkypntz-cyber/WaterDive---Open-Source-Skydive-For-Gemini-And-Linux.git
cd WaterDive---Open-Source-Skydive-For-Gemini-And-Linux

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### 2. Configure your API key

```bash
cp .env.example .env
```

Open `.env` and add **at least one** key:

```env
GEMINI_API_KEY="your-gemini-api-key"
ANTHROPIC_API_KEY="your-anthropic-api-key"
```

### 3. Run the health check

```bash
python waterdive.py --check
```

Example output:

```text
WaterDive v0.2.0
  Session detected : wayland
  Active backend   : {'backend': 'wayland', 'compositor': 'hyprland', 'wayland_display': 'wayland-1', 'capture': 'grim', 'input': 'ydotool, wtype'}
  Mode             : DRY-RUN (no OS input)
  Gemini           : sdk=yes, key=yes
  Claude           : sdk=yes, key=yes
  Mic input        : ready
  Tap-to-speak key : Right Alt (global (evdev, 1 keyboard(s)))
  STT engine       : gemini
  TTS engine       : espeak-ng
```

### 4. Try the safe zero-cost demo first

```bash
python waterdive_ui.py --provider mock --backend mock
```

### 5. Launch WaterDive for real

```bash
# Auto-detect Wayland or X11
python waterdive_ui.py

# Dedicated Wayland edition
python waterdive_wayland.py

# Dedicated X11 edition
python waterdive_x11.py

# Start directly in LIVE mode with confirmation prompts
python waterdive_ui.py --live --confirm
```

---

## System Dependencies by Linux Distro

Install Python, PortAudio (for microphone input), a lightweight offline TTS engine (`espeak-ng`), and the screen/input tools for your display server.

### CachyOS / Arch Linux

```bash
# Core: Python, audio, lightweight TTS
sudo pacman -Syu --needed python python-pip portaudio espeak-ng

# X11 edition (capture fallback + mouse/keyboard control)
sudo pacman -S --needed xdotool scrot

# Wayland edition (Hyprland / Sway / Niri / LabWC / River)
sudo pacman -S --needed grim ydotool wtype
```

### Ubuntu / Linux Mint / Debian

```bash
# Core: Python, audio, lightweight TTS
sudo apt update
sudo apt install -y python3-venv python3-pip portaudio19-dev espeak-ng

# X11 edition
sudo apt install -y xdotool scrot

# Wayland edition
sudo apt install -y grim ydotool wtype
# KDE Plasma Wayland fallback capture: sudo apt install -y kde-spectacle
# GNOME Wayland fallback capture:      sudo apt install -y gnome-screenshot
```

### Fedora

```bash
sudo dnf install -y python3 python3-pip portaudio-devel espeak-ng xdotool scrot grim ydotool wtype
```

### Optional Minimal Python Installs

If you only need one AI provider or want to keep your virtualenv ultra-slim, use extras from `pyproject.toml`:

```bash
pip install -e ".[gemini,gui,audio,screen,hotkey]"   # Gemini + GUI + voice + Right Alt
pip install -e ".[claude,gui,audio,screen,hotkey]"   # Claude + GUI + voice + Right Alt
pip install -e ".[all,dev]"                          # Everything + pytest
```

---

## Wayland Permissions & `ydotoold` Setup

On X11, `xdotool` works immediately out of the box. On **Wayland**, compositors isolate apps from controlling other windows, so WaterDive uses **`ydotool`** (via Linux `/dev/uinput`) for mouse movement, clicks, drags, scrolls, and key holds, plus **`wtype`** (when installed) for fast, layout-aware typing and shortcuts on wlroots compositors.

### 1. Grant access to `/dev/uinput` (and keyboard devices for global `Right Alt`)

```bash
# Add your user to the input group
sudo usermod -aG input "$USER"

# Ensure /dev/uinput is writable by the input group
echo 'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"' | \
  sudo tee /etc/udev/rules.d/80-uinput.rules

sudo udevadm control --reload-rules
sudo udevadm trigger
```

**Log out and log back in** (or reboot) for the group change to take effect.

### 2. Start the `ydotoold` daemon

On Arch / CachyOS / systemd distros:

```bash
# Try user service first; fall back to system service if your distro ships a system unit
systemctl --user enable --now ydotool 2>/dev/null || sudo systemctl enable --now ydotool
```

Or run it manually in a terminal for testing:

```bash
ydotoold --socket-path="$XDG_RUNTIME_DIR/.ydotool_socket" --socket-own="$(id -u):$(id -g)"
```

If you use a custom socket path, export it before launching WaterDive:

```bash
export YDOTOOL_SOCKET="$XDG_RUNTIME_DIR/.ydotool_socket"
```

### 3. Verify Wayland tools

```bash
python waterdive_wayland.py --check
```

Make sure `capture` shows `grim` (or `spectacle` / `gnome-screenshot`) and `input` shows `ydotool` (without `(start ydotoold)`).

---

## Global `Right Alt` Tap-to-Speak Setup

The default tap-to-speak hotkey is **`Right Alt`** (`right_alt` / Linux evdev `KEY_RIGHTALT`, code `100`).

- **How it works:**
  - **Tap `Right Alt` once** (press and release cleanly within `0.65s` without pressing another key) → silences any active AI speech and **starts recording**.
  - **Tap `Right Alt` again** → stops recording, transcribes what you said, and sends it to the AI (or **steers** it if a task is already running!).
  - **Chords are ignored:** Holding `Right Alt` while pressing another key (like `Right Alt + Tab` or `AltGr + e`) will **not** trigger the microphone.
- **Global (works even when WaterDive is NOT focused, on BOTH Wayland and X11):**
  - Requires `evdev` (included in `requirements.txt`) **and** membership in the `input` group (same group used by `ydotool` above!).
  - No compositor-specific hotkey config required.
- **Window-only fallback:**
  - If `evdev` isn't installed or your user isn't in `input`, `Right Alt` still works automatically whenever the WaterDive pill has keyboard focus (matching both `Alt_R` and `AltGr` / `ISO_Level3_Shift` / Linux scan code `108`).
  - WaterDive skips the window-only handler whenever the global `evdev` listener is active, so a tap never double-triggers.
- **Changing the tap-to-speak key:**
  - GUI: Open the **`▾`** drawer and change **`Tap key:`** (`right_alt`, `left_alt`, `right_ctrl`, `f8`, `f9`, `f10`, `f12`, `scroll_lock`, `pause`, `insert`, or `off`).
  - CLI: `--ptt-key f9` (or `--ptt-key off`)
  - `.env`: `WATERDIVE_PTT_KEY="right_alt"`

---

## API Keys & Model Selection (Gemini & Claude)

You only need **one** provider key to use WaterDive, though having both lets you switch mid-session from the floating pill drawer.

### Google Gemini

1. Create a key in Google AI Studio: https://aistudio.google.com/apikey
2. Set `GEMINI_API_KEY` in `.env` or export it:
   ```bash
   export GEMINI_API_KEY="your-gemini-key"
   ```
3. Supported preset models:
   - **`gemini-helium`** *(default)* — fast, efficient, great everyday desktop control.
   - **`gemini-4-carbon`** — deep reasoning for complex multi-step apps.
   - **`gemini-4-neon`** — frontier reasoning alternative.
   - **`gemini-2.5-flash`** — lightweight legacy option.
   *(The model box in the GUI is editable, so you can type any future Gemini model ID directly.)*

### Anthropic Claude

1. Create a key in the Anthropic Console: https://console.anthropic.com/
2. Set `ANTHROPIC_API_KEY` in `.env` or export it:
   ```bash
   export ANTHROPIC_API_KEY="your-anthropic-key"
   ```
3. Supported preset models:
   - **`claude-sonnet-5-6`** *(default)* — best balance of speed, accuracy, and cost for desktop control.
   - **`claude-opus-5-6`** — strongest long-horizon reasoning and coding tasks.
   - **`claude-haiku-5-5`** — fastest, lowest-cost model for simple workflows.
4. WaterDive uses the GA **`computer_toolset_20260801`** client toolset on the `anthropic>=2.0.0` SDK (no beta headers, no deprecated `temperature`/`top_p`/`top_k` parameters).

---

## Voice Setup (Microphone, STT, and Spoken AI Output)

### Speech-to-Text (Mic → Text)

Set `WATERDIVE_STT_ENGINE` (or pick **`STT:`** in the drawer):

| Option | Weight | Requirements | Notes |
| --- | --- | --- | --- |
| **`auto`** *(default)* | Light | Picks best available | Prefers `gemini` → `faster-whisper` → `speech_recognition` |
| **`gemini`** | Zero local ML | `GEMINI_API_KEY` + `google-genai` | Accurate, fast, tiny footprint (works even while **Claude** runs the desktop!) |
| **`faster-whisper`** | Medium (CPU) | `pip install faster-whisper` | 100% offline local transcription (defaults to `tiny.en`, override with `WATERDIVE_WHISPER_MODEL`) |
| **`speech_recognition`** | Light | `pip install SpeechRecognition` | Fallback wrapper |
| **`off`** | None | — | Typing only |

> **Using Claude only?** You can either set a free `GEMINI_API_KEY` solely for voice transcription, or install `pip install faster-whisper` for completely offline voice input!

### Text-to-Speech (AI → Speakers)

Set `WATERDIVE_TTS_ENGINE` (or pick **`TTS:`** in the drawer):

| Option | Quality | Requirements | Notes |
| --- | --- | --- | --- |
| **`auto`** *(default)* | Depends | Best installed local engine | Checks `piper` → `espeak-ng` → `spd-say` → `festival` → `espeak` |
| **`espeak-ng`** | Robotic, instant | `espeak-ng` package | Tiny, zero-config, great for fast feedback |
| **`piper`** | Very natural (local) | `piper` binary + `.onnx` model | Set `WATERDIVE_PIPER_MODEL=/path/to/voice.onnx` |
| **`spd-say`** | System default | Speech Dispatcher | Often preinstalled on Ubuntu/Mint/Fedora |
| **`festival`** | Classic offline | `festival` package | Fallback local TTS |
| **`gemini`** | Studio expressive | `GEMINI_API_KEY` + `google-genai` | Uses `gemini-3.8-flash-tts` (voice via `WATERDIVE_GEMINI_VOICE`, default `Kore`), falls back to local TTS on error |
| **`off`** | Silent | — | Text/overlay only |

---

## Using the Floating Pill GUI

Launch with `python waterdive_ui.py` (or `waterdive_wayland.py` / `waterdive_x11.py`).

### Pill Bar (Collapsed View)

- **Status Dot** — Color reflects live state:
  - Blue = Idle · Red = Listening · Amber = Transcribing / Confirm needed · Purple = Thinking · Green = Acting on desktop · Cyan = Speaking · Gray = Stopped
- **Drag Anywhere** — Left-click and drag the pill to reposition it on any monitor.
- **Prompt / Steer Box** — Type a command and press `Enter`, or type while WaterDive is already working to **steer** it mid-task.
- **Level Bar** — Moves with your microphone volume while recording.
- **`Mic` / `Rec`** — Manual button equivalent of tapping **`Right Alt`**.
- **`Safe` / `LIVE`** — Green **`LIVE`** means the AI can control your real mouse & keyboard; **`Safe`** means dry-run simulation only.
- **`Speak` / `Muted`** — Toggle spoken AI output immediately.
- **`Go`** — Submit typed prompt.
- **`Stop`** — Immediately stops the agent loop, stops recording, clears overlay marks, and silences speech.
- **`▾` / `▴`** — Expands or collapses the settings & log drawer.
- **`✕`** — Quits WaterDive cleanly.

### Expandable Drawer

- **Provider / Model / Backend** — Switch between `gemini`, `claude`, and `mock`; switch between `auto`, `wayland`, `x11`, and `mock`.
- **Speed** — `deliberate` (0.90s pause so you can watch), `balanced` (0.35s default), `fast` (0.08s).
- **Monitor / Max steps** — Choose target monitor (1-based) and loop turn cap.
- **TTS / STT / Tap key** — Change voice engines or tap-to-speak key (`right_alt` default) on the fly.
- **Dry-run / Confirm actions / On-screen overlay / Clear marks** — Safety and visual annotation controls.
- **Live Log & Status Line** — Shows every turn, action, coordinate, safety check, API key presence, mic status, and hotkey mode.

---

## Hotkeys & Controls Reference

| Action | Default Shortcut | Scope |
| --- | --- | --- |
| **Tap to speak / Stop & send** | **`Right Alt`** (solo tap) | Global (`evdev` + `input` group) or in-window |
| **Emergency Stop** | **`Esc` × 2** (within 1s) | WaterDive window |
| **Submit / Steer mid-task** | **`Enter`** | Pill input box |
| **Move floating pill** | **Left-click & drag** | Anywhere on pill |

---

## CLI Reference & Examples

```bash
# Check detected session, capture/input tools, API keys, mic, STT, TTS, and Right Alt hotkey
python waterdive.py --check
python waterdive_wayland.py --check
python waterdive_x11.py --check

# Zero-cost offline smoke test (no API key or real OS input)
python waterdive.py "Click the submit button" --provider mock --backend mock --no-tts

# Gemini dry-run on a static PNG
python waterdive.py "Find the submit button" --provider gemini --image frame.png --max-steps 2

# Claude live desktop control with confirmation before every mutating action
python waterdive.py "Open a terminal and check disk space" --provider claude --live --confirm

# Wayland edition in CLI mode with live mouse/keyboard control
python waterdive_wayland.py "Open Firefox and search for weather" --cli --live --confirm

# X11 edition in CLI mode with live mouse/keyboard control
python waterdive_x11.py "Open settings" --cli --live --confirm

# Voice-prompted CLI run (records 6s from mic and speaks response aloud)
python waterdive.py --voice --record-seconds 6 --provider gemini --live --confirm

# Use a different tap-to-speak key in the GUI
python waterdive_ui.py --ptt-key f9

# Use natural Gemini TTS voice while Claude drives the desktop
python waterdive_ui.py --provider claude --tts gemini --stt gemini --live --confirm
```

### All CLI Flags

| Flag | Default | Description |
| --- | --- | --- |
| `--provider` | `gemini` | `gemini`, `claude`, or `mock` |
| `--model` | provider preset | Override model ID |
| `--backend` | `auto` (`wayland` / `x11` in dedicated scripts) | `auto`, `wayland`, `x11`, or `mock` |
| `--monitor` | `1` | Target monitor index (1-based) |
| `--max-steps` | `20` | Maximum AI turns per task |
| `--image` | *(none)* | Static PNG/JPG for safe offline testing |
| `--speed` | `balanced` | `deliberate`, `balanced`, or `fast` |
| `--live` | off (dry-run) | Allow real OS mouse and keyboard input |
| `--confirm` | off in live CLI / on in GUI | Ask before executing mutating/sensitive actions |
| `--tts` | `auto` | `auto`, `piper`, `espeak-ng`, `spd-say`, `festival`, `gemini`, `off` |
| `--no-tts` | off | Silence spoken AI output |
| `--stt` | `auto` | `auto`, `gemini`, `faster-whisper`, `speech_recognition`, `off` |
| `--ptt-key` | `right_alt` | Tap-to-speak hotkey (`right_alt`, `left_alt`, `right_ctrl`, `f8`–`f12`, `scroll_lock`, `pause`, `insert`, `off`) |
| `--piper-model` | *(none)* | Path to a local `.onnx` Piper voice model |
| `--voice` | off | Record the prompt from your microphone (CLI mode) |
| `--record-seconds` | `5.0` | Recording duration for `--voice` |
| `--no-overlay` | off | Disable click-through on-screen annotations |
| `--audit-log` | `waterdive_audit.jsonl` | Path to JSONL audit log |
| `--check` | off | Print system diagnostics and exit |
| `--cli` | off | Run `waterdive_wayland.py` or `waterdive_x11.py` in CLI mode |

---

## Supported Mouse & Keyboard Actions

Both **X11** (`xdotool`) and **Wayland** (`ydotool` / `wtype` / `dotool`) execute:

- **Mouse**: Move cursor, left click, right click, middle click, double click, triple click, modifier clicks (`shift+click`, `ctrl+click`, `alt+click`, `super+click`), mouse down/up, smooth **drag-and-drop** (with settle pauses and midpoint step for GTK/Qt/browser reliability), 4-way scroll (`up`/`down`/`left`/`right`), and cursor position queries.
- **Keyboard**: Literal text typing (with optional click-to-focus & `Enter`), single key presses (`Return`, `Escape`, `Tab`, `BackSpace`, `Delete`, arrows, `F1`–`F12`, punctuation keysyms), multi-key hotkeys (`ctrl+c`, `ctrl+shift+t`, `alt+tab`, `super`), key repeats, `key_down`/`key_up`, and `hold_key`.
- **Vision**: Full-screen capture (scaled to `1280×800` max budget) and full-resolution region **`zoom`** (for Claude reading dense/small UI text).

---

## Configuration & `.env` Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | `""` | Google Gemini API key (computer use, STT, optional TTS) |
| `ANTHROPIC_API_KEY` | `""` | Anthropic Claude API key |
| `WATERDIVE_PROVIDER` | `gemini` | Default provider (`gemini`, `claude`, `mock`) |
| `WATERDIVE_DISPLAY_BACKEND` | `auto` | Default backend (`auto`, `wayland`, `x11`, `mock`) |
| `WATERDIVE_GEMINI_MODEL` | `gemini-helium` | Default Gemini model |
| `WATERDIVE_CLAUDE_MODEL` | `claude-sonnet-5-6` | Default Claude model |
| `WATERDIVE_TTS_ENGINE` | `auto` | Default TTS engine |
| `WATERDIVE_GEMINI_TTS_MODEL` | `gemini-3.8-flash-tts` | Model used when `--tts gemini` |
| `WATERDIVE_GEMINI_VOICE` | `Kore` | Voice name for Gemini Cloud TTS |
| `WATERDIVE_STT_ENGINE` | `auto` | Default STT engine |
| `WATERDIVE_GEMINI_STT_MODEL` | `gemini-helium` | Model used when `--stt gemini` |
| `WATERDIVE_WHISPER_MODEL` | `tiny.en` | Model size for optional `faster-whisper` |
| `WATERDIVE_PTT_KEY` | `right_alt` | Default tap-to-speak hotkey |
| `WATERDIVE_PIPER_MODEL` | `""` | Path to local Piper `.onnx` voice file |
| `WATERDIVE_ACTION_SPEED` | `balanced` | `deliberate`, `balanced`, or `fast` |
| `WATERDIVE_DRY_RUN` | `1` | `1` = safe dry-run, `0` = start in `LIVE` mode |
| `WATERDIVE_CONFIRM` | `1` | `1` = confirm mutating/sensitive actions, `0` = auto |

---

## Project Layout

```text
├── waterdive.py          # Main CLI launcher (auto Wayland/X11 + --check doctor)
├── waterdive_ui.py       # Floating pill GUI launcher (auto Wayland/X11)
├── waterdive_wayland.py  # Dedicated Wayland edition (grim + ydotool/wtype)
├── waterdive_x11.py      # Dedicated X11 edition (mss + xdotool)
├── waterdive_core/
│   ├── config.py         # Settings, model presets, speed presets, .env loader
│   ├── actions.py        # Unified Action schema, coordinate scaling, safety gates, JSONL audit log
│   ├── audio.py          # Mic recorder, RMS meter, STT router, interruptible TTS queue
│   ├── hotkeys.py        # Right Alt tap detector, global evdev listener (Wayland+X11), Qt fallback
│   ├── engine.py         # Core observe -> think -> confirm -> act loop + steering
│   ├── overlay.py        # Transparent click-through annotation overlay
│   ├── gui.py            # PySide6 Skydive-style floating pill & expandable drawer
│   ├── backends/         # base.py, x11.py, wayland.py, mock.py
│   └── providers/        # base.py, gemini.py, claude.py, mock.py
├── tests/
│   └── test_waterdive.py # Fast offline unit tests
├── requirements.txt
├── pyproject.toml
├── .env.example
└── LICENSE
```

---

## Troubleshooting

- **AI doesn't actually move the mouse or type:**
  - Check that **`LIVE`** (green) is enabled on the floating pill (or pass `--live` in CLI). WaterDive starts in **`Safe`** (dry-run) mode by default.
  - Run `python waterdive.py --check` to verify `input` isn't `missing`.
- **Wayland: `ydotool` fails or says socket not found:**
  - Make sure `ydotoold` is running (`systemctl --user status ydotool` or `sudo systemctl status ydotool`).
  - Make sure you added your user to the `input` group, added `/etc/udev/rules.d/80-uinput.rules`, and **logged out & back in**.
  - On Hyprland/Sway, installing `wtype` makes typing and key combos much smoother alongside `ydotool`.
- **`Right Alt` only works when WaterDive is focused:**
  - Install `evdev` (`pip install evdev`) and make sure your user is in the `input` group (`sudo usermod -aG input "$USER"`, then re-login).
  - Run `python waterdive.py --check` and confirm it says `Tap-to-speak key : Right Alt (global (evdev, ...))`.
- **No microphone detected / `sounddevice` error:**
  - Install PortAudio (`portaudio` on Arch/CachyOS, `portaudio19-dev` on Ubuntu/Mint, `portaudio-devel` on Fedora) and check your default input device in PipeWire/PulseAudio (`pavucontrol`).
- **No voice output (TTS is silent):**
  - Install `espeak-ng` (quickest zero-config fix) or `piper` + an `.onnx` voice model.
  - Confirm the pill button says **`Speak`** (not `Muted`).
- **Wayland screen capture fails on KDE or GNOME:**
  - Install `spectacle` (KDE Plasma) or `gnome-screenshot` (GNOME); WaterDive automatically falls back to them when `grim` isn't available.
- **Clicks land slightly off on HiDPI / fractional scaling monitors:**
  - WaterDive scales screenshots down proportionally and maps clicks back to full capture dimensions. If a Wayland compositor reports logical vs physical coords differently, try matching monitor scale (`100%` or `200%`) or testing with `--speed deliberate` and the on-screen overlay turned on to inspect exact target rings.
- **Overlay intercepts clicks on a specific Wayland compositor:**
  - Uncheck **On-screen overlay** in the drawer or pass `--no-overlay`.
- **Claude says `ANTHROPIC_API_KEY is not set` or Gemini says `GEMINI_API_KEY is not set`:**
  - Make sure `.env` is in your working directory (or export the variable in your shell).

---

## Safety, Privacy & Audit Logs

- **Dry-run by default** — no mouse or keyboard actions run until you opt into `LIVE` / `--live`.
- **Layered safety checks** — honors Gemini/Claude upstream safety flags (`require_confirmation` / `blocked`), plus local guardrails for destructive commands (`rm -rf`, `sudo `, `mkfs`, `dd if=`, `shutdown`, `reboot`, `passwd`, `chmod 777`, `curl | sh`) and risky shortcuts (`Ctrl+Alt+Delete`, `Ctrl+Q`).
- **Audit trail** — every task, AI reply, planned/executed action, confirmation result, and error is appended to `waterdive_audit.jsonl`.
- **Privacy** — screenshots and microphone audio are sent only to the AI provider you explicitly choose (or kept 100% local if you use `faster-whisper` + `piper`/`espeak-ng` + mock mode).

---

## Running Tests

```bash
pip install pytest
pytest -v
```

The test suite runs completely offline (no API key, display server, or microphone needed) and verifies config/env loading, coordinate scaling, safety gates, Gemini & Claude tool parsing and batch halt semantics, `Right Alt` tap detection (including chord rejection), X11/Wayland mouse & keyboard dispatch, audio WAV/TTS helpers, the agent loop, and CLI diagnostics.

## License

MIT — see [LICENSE](LICENSE).
