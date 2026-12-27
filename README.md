<p align="center">
  <img src="assets/waterdive-logo.png" alt="WaterDive Logo" width="128" height="128" />
</p>

# WaterDive

**WaterDive** is a free, lightweight, open-source Linux alternative to ChatGPT's **Skydive** app. It lets **Google Gemini**, **Anthropic Claude**, **Ollama**, or **any local OpenAI-compatible AI** (**Qwen**, **Gemma**, **gpt-oss**, Llama Vision, LM Studio, llama.cpp, vLLM) see your screen, explain what it is doing out loud, listen to your voice with a single tap of **Right Alt**, and control your **mouse and keyboard** on both **Wayland** and maybe **X11** desktops.

> **TL;DR — Quick Controls**
> - **Tap `Right Alt`** once to start talking, tap **`Right Alt`** again to send (works globally on Wayland & X11 with `evdev` + `input` group, or while the pill is focused without extra setup).
> - **Click `Safe` → `LIVE`** (or pass `--live`) to let the AI actually move your mouse, click, drag, scroll, and type on your keyboard.
> - **Press `Esc` twice** (within 1 second) or click **`Stop`** to halt immediately and silence speech.
> - This is a beta software it can break your computer if you are not careful
> - Your data on your screen is available while you are prompting never give AI sensitive personal info.

---

## Table of Contents

1. [High-Level Architecture & How WaterDive Works](#high-level-architecture--how-waterdive-works)
2. [What WaterDive Can Do](#what-waterdive-can-do)
3. [Unified AI System Prompt (Power, Processing & Abilities)](#unified-ai-system-prompt-power-processing--abilities)
4. [How Safe Mode vs Live Mouse & Keyboard Control Works](#how-safe-mode-vs-live-mouse--keyboard-control-works)
5. [Quick Start (5 Minutes)](#quick-start-5-minutes)
6. [Ollama & Local AI Setup (Qwen, Gemma, gpt-oss, LM Studio, llama.cpp, vLLM)](#ollama--local-ai-setup-qwen-gemma-gpt-oss-lm-studio-llamacpp-vllm)
7. [Cloud API Keys & Model Selection (Gemini & Claude)](#cloud-api-keys--model-selection-gemini--claude)
8. [System Dependencies by Linux Distro](#system-dependencies-by-linux-distro)
9. [Wayland Permissions & `ydotoold` Setup](#wayland-permissions--ydotoold-setup)
10. [Global `Right Alt` Tap-to-Speak Setup](#global-right-alt-tap-to-speak-setup)
11. [Voice Setup (Microphone, STT, and Spoken AI Output)](#voice-setup-microphone-stt-and-spoken-ai-output)
12. [Using the Floating Pill GUI](#using-the-floating-pill-gui)
13. [Hotkeys & Controls Reference](#hotkeys--controls-reference)
14. [CLI Reference & Examples](#cli-reference--examples)
15. [Supported Mouse & Keyboard Actions](#supported-mouse--keyboard-actions)
16. [Configuration & `.env` Variables](#configuration--env-variables)
17. [Project Layout](#project-layout)
18. [Troubleshooting](#troubleshooting)
19. [Safety, Privacy & Audit Logs](#safety-privacy--audit-logs)
20. [Running Tests](#running-tests)
21. [Uninstall Guide](#uninstall-guide)
22. [License](#license)

---

## High-Level Architecture & How WaterDive Works

WaterDive separates **what the AI thinks** from **how Linux sees and controls the desktop**. That clean boundary makes it lightweight, easy to audit, and able to swap seamlessly between cloud models (Gemini, Claude) and 100% local models (Ollama, Qwen, Gemma, gpt-oss) without changing a line of desktop automation code.

```mermaid
flowchart LR
    User["You (Voice via Right Alt or Text)"] --> Pill["Floating Pill GUI / CLI"]
    Pill --> Engine["WaterDiveEngine Loop"]
    Screen["Desktop Screen (Wayland grim / X11 mss)"] --> Engine
    Engine --> Provider["AI Provider\n(Gemini | Claude | Ollama | Local AI | Mock)"]
    Provider --> Prompt["Unified System Prompt\n(Vision, Mouse/KB, Voice, Safety)"]
    Provider --> Actions["Normalized Action Plan\n(click, drag, type, hotkey, scroll, zoom)"]
    Actions --> Safety["Safety Gate & Audit Log\n(Dry-Run / Confirm / JSONL)"]
    Safety --> Backend["OS Backend\n(Wayland ydotool/wtype | X11 xdotool)"]
    Safety --> Overlay["Click-Through Annotation Overlay"]
    Provider --> TTS["Interruptible TTS\n(piper / espeak-ng / spd-say / Gemini)"]
```

### The 5-Stage Real-Time Processing Loop

1. **Input (Voice or Text):** Tap `Right Alt` to speak (transcribed via Gemini audio or offline `faster-whisper`) or type directly into the floating pill. Typing while the AI is working **steers** it on the very next step.
2. **Observe (Screen Capture):** The active backend (`WaylandBackend` or `X11Backend`) captures your target monitor and scales it down to a compact `1280×800` JPEG frame so both cloud APIs and local GPUs process frames quickly with low RAM/VRAM usage.
3. **Think (Provider Abstraction):** The screenshot, latest action results, any mid-run user steering, and the **unified capability-aware system prompt** are sent to whichever AI you chose:
   - **Gemini** (`google-genai` Interactions API)
   - **Claude** (`anthropic` Messages API `computer_toolset_20260801`)
   - **Ollama** (zero-dependency native `/api/chat` HTTP client)
   - **Local OpenAI-compatible servers** (zero-dependency `/v1/chat/completions` HTTP client for LM Studio, llama.cpp, vLLM, Jan, LocalAI)
4. **Gate & Log (Safety Layer):** Every returned action is translated to real monitor pixels, checked against local destructive-command/shortcut guardrails plus any upstream model safety flags, logged to `waterdive_audit.jsonl`, and (in `Safe` mode or `Confirm` mode) paused or simulated before touching your OS.
5. **Act, Highlight & Speak:** WaterDive draws a pulsing target ring on the transparent overlay, executes the mouse/keyboard action(s) on your desktop, speaks the AI's short explanation aloud via interruptible TTS, captures a fresh screenshot, and repeats until the task is done (or you hit `Stop` / `Esc×2`).

---

## What WaterDive Can Do

- **Cloud & Local AI Support in One App**
  - **Google Gemini** (`google-genai>=2.7.0`, default `gemini-helium`, also `gemini-3.5-flash-lite`, `gemini-4-carbon`, `gemini-4-neon`).
  - **Anthropic Claude** (`anthropic>=2.0.0`, default `claude-sonnet-5-6`, also `claude-opus-5-6`, `claude-haiku-5-5`, all 17 `computer_toolset_20260801` tools including full-res `zoom`).
  - **Ollama** (zero extra Python dependencies — runs **Qwen**, **Gemma**, **gpt-oss**, Llama Vision, etc. completely locally over `http://127.0.0.1:11434`).
  - **Local OpenAI-Compatible Servers** (zero extra Python dependencies — connects to **LM Studio**, **llama.cpp `llama-server`**, **vLLM**, **Jan**, or **LocalAI**).
  - **Offline Mock Mode** (`--provider mock`) for zero-cost smoke tests.
- **Native Wayland & X11 Editions**
  - **`waterdive_wayland.py`** — `grim` (Hyprland / Sway / Niri / wlroots), `spectacle` (KDE Plasma), or `gnome-screenshot` (GNOME) + `ydotool` / `wtype` / `dotool`.
  - **`waterdive_x11.py`** — `mss` (with `scrot`/`import` fallback) + `xdotool`.
  - **`waterdive_ui.py` / `waterdive.py`** — Auto-detects Wayland vs X11.
- **Tap-to-Speak Voice Input (`Right Alt` default)** & **Interruptible Spoken Output (TTS)**
  - Clean solo-tap detection (ignores `Right Alt` / `AltGr` chords), live mic meter, Gemini/Whisper STT routing, and `piper` / `espeak-ng` / `spd-say` / `festival` / optional Gemini Cloud TTS.
- **Skydive-Style Floating Pill & Click-Through Overlay**
  - Draggable translucent pill with status dot, prompt/steer input, **`Safe` / `LIVE`** toggle, **`Speak` / `Muted`** toggle, **`Stop`**, expandable drawer with editable **Local URL**, and live desktop annotation rings.

---

## Unified AI System Prompt (Power, Processing & Abilities)

Every connected AI — **Gemini**, **Claude**, **Ollama**, and **Local OpenAI-compatible models** — receives WaterDive's unified `DEFAULT_SYSTEM_PROMPT` (defined in `waterdive_core/config.py`). It clearly tells the model what it can perceive, control, and process so it behaves consistently and powerfully across every backend:

- **Live Desktop Vision:** Knows it receives live screenshots of the active monitor (plus full-resolution `zoom` inspection when supported).
- **Full Mouse Control:** Move, left/right/middle/double/triple click, modifier clicks (`shift`, `ctrl`, `alt`, `super`), mouse down/up, smooth drag-and-drop, and 4-way scroll.
- **Full Keyboard Control:** Literal text typing (with optional click-to-focus + Enter), single keys, multi-key hotkeys (`ctrl+c`, `ctrl+shift+t`, `alt+tab`, `super`), repeats, and key holds.
- **Visual On-Screen Guidance:** Knows every targeted coordinate/region is highlighted live with a transparent click-through ring and callout note.
- **Voice & Spoken Output Loop:** Knows the user taps `Right Alt` to speak and can steer mid-task, and that its replies are spoken aloud via TTS (so it stays concise and spoken-friendly).
- **Real-Time Processing Loop & Safety:** Knows each step returns a fresh screenshot + execution status, adapts if an action fails, prefers fast shortcuts where appropriate, logs to `waterdive_audit.jsonl`, and pauses before destructive/sensitive actions.

For **Ollama** and **Local OpenAI-compatible** providers, WaterDive automatically appends a strict JSON action contract (`0–999` normalized coordinates) and strips `<think>...</think>` blocks emitted by reasoning models like **Qwen** and **gpt-oss**.

---

## How Safe Mode vs Live Mouse & Keyboard Control Works

WaterDive starts in **Dry-Run (`Safe`) mode by default** so nothing moves on your desktop until you explicitly enable control.

| Mode | Pill Button | CLI Flag | Behavior |
| --- | --- | --- | --- |
| **Dry-Run (Default)** | `Safe` | *(default)* | Captures screenshots, runs the AI, highlights targets on the overlay, speaks replies, and logs what it *would* click/type — **no real OS mouse or keyboard input is emitted**. |
| **Live + Confirm (Recommended)** | `LIVE` + `Confirm actions` checked | `--live --confirm` | **AI controls your mouse & keyboard**, and pauses for your approval (`Allow` / `Deny`) before mutating or sensitive actions. |
| **Live Auto** | `LIVE` + `Confirm actions` unchecked | `--live` | **AI controls your mouse & keyboard directly** without pausing for every click/keystroke, while still pausing for destructive text hints (`rm -rf`, `sudo `, `mkfs`, etc.), sensitive shortcuts (`Ctrl+Alt+Delete`, `Ctrl+Q`), and upstream model safety flags. |

Switch between `Safe` and `LIVE` anytime by clicking the **`Safe` / `LIVE`** button on the floating pill.

---

## Quick Start (5 Minutes)

### 1. Clone 

```bash
❯ git clone https://github.com/crnkypntz-cyber/WaterDive---Open-Source-Skydive-For-Gemini-And-Linux.git
  cd WaterDive---Open-Source-Skydive-For-Gemini-And-Linux

  python3 -m venv .venv
  source .venv/bin/activate.fish
  pip install -r requirements.txt
```

### 2. Choose Cloud API key(s), Local AI, or both

Copy the example config and open it in your preferred terminal editor (**nano**, **vim**, etc.):

```bash
cp .env.example .env

# Edit with nano:
nano .env

# Or edit with vim:
vim .env
# start
python waterdive_wayland.py
# start ydtool for input in wayland
set -Ux YDOTOOL_SOCKET /run/user/(id -u)/.ydotool_socket
```

Or export your Gemini key directly in **fish**:

```fish
python3 -m venv .venv
source .venv/bin/activate (.fish)
set -x GEMINI_API_KEY "your-key-here"
python waterdive_ui.py
```

- **Cloud:** Set `GEMINI_API_KEY` and/or `ANTHROPIC_API_KEY` in `.env`.
- **Local / Ollama:** No API key required! Just start Ollama or your local server (see next section).

### 3. Verify everything with `--check`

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
  Ollama           : online at http://127.0.0.1:11434 (qwen3-vl:8b, gemma3:12b, gpt-oss:20b)
  Local OpenAI API : offline at http://127.0.0.1:1234/v1
  Mic input        : ready
  Tap-to-speak key : Right Alt (global (evdev, 1 keyboard(s)))
  STT engine       : gemini
  TTS engine       : espeak-ng
```

### 4. Launch

```bash
# Auto-detect Wayland or X11 GUI
python waterdive_ui.py

# Dedicated Wayland / X11 editions
python waterdive_wayland.py
python waterdive_x11.py

# Zero-cost offline demo
python waterdive_ui.py --provider mock --backend mock
```

---

## Ollama & Local AI Setup (Qwen, Gemma, gpt-oss, LM Studio, llama.cpp, vLLM)

WaterDive's local AI connectors use Python's built-in `urllib.request` — **zero extra pip packages** and **100% private** (your screenshots never leave your machine when paired with offline STT `faster-whisper` and local TTS `piper`/`espeak-ng`).

### Option A: Ollama (Recommended for Local Models)

#### 1. Install and start Ollama on Linux

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama serve   # or: sudo systemctl enable --now ollama
```

#### 2. Pull a model (Vision models are required to "see" your screen!)

| Model | Command | Best For | Approx. VRAM/RAM |
| --- | --- | --- | --- |
| **Qwen 3 VL (8B)** *(default)* | `ollama pull qwen3-vl:8b` | Best all-around local desktop vision & UI grounding | ~6–8 GB |
| **Qwen 2.5 VL (7B)** | `ollama pull qwen2.5vl:7b` | Very strong button/text coordinate accuracy | ~5–7 GB |
| **Gemma 3 (12B)** | `ollama pull gemma3:12b` | Strong multimodal reasoning + clean spoken replies | ~8–10 GB |
| **Gemma 3 (4B)** | `ollama pull gemma3:4b` | Lightweight laptops / lower VRAM | ~3–4 GB |
| **gpt-oss (20B)** | `ollama pull gpt-oss:20b` | Strong reasoning/planning (pair with a vision build/adapter if your tag accepts images) | ~12–16 GB |
| **Llama 3.2 Vision (11B)** | `ollama pull llama3.2-vision:11b` | Solid alternative desktop vision model | ~7–9 GB |

> **Tip for `gpt-oss` or text-only local models:** For live screenshot clicking, make sure the tag you pull supports image input (such as `qwen3-vl:8b`, `qwen2.5vl:7b`, or `gemma3:12b`). Text-only models can still answer questions and plan shortcuts/commands, but vision models see the actual screen coordinates.

#### 3. Run WaterDive with Ollama

```bash
# GUI with Qwen 3 VL (safe dry-run first)
python waterdive_ui.py --provider ollama --model qwen3-vl:8b

# GUI with Gemma 3 12B and LIVE mouse/keyboard control + confirmation
python waterdive_ui.py --provider ollama --model gemma3:12b --live --confirm

# GUI with gpt-oss 20B on a remote LAN Ollama server
python waterdive_ui.py --provider ollama --model gpt-oss:20b --base-url http://192.168.1.50:11434

# Dedicated Wayland edition + Ollama CLI mode
python waterdive_wayland.py "Open a terminal and check free disk space" --provider ollama --model qwen3-vl:8b --cli --live --confirm
```

In the GUI drawer, select **`Provider: ollama`**, type any installed model tag in **`Model:`**, and optionally edit **`Local URL:`** (`http://127.0.0.1:11434` by default).

### Option B: LM Studio, llama.cpp, vLLM, Jan, or LocalAI (`--provider local`)

Any server exposing an OpenAI-compatible `/v1/chat/completions` endpoint works with `--provider local`:

| Server | Typical `--base-url` |
| --- | --- |
| **LM Studio** | `http://127.0.0.1:1234/v1` *(default)* |
| **llama.cpp (`llama-server`)** | `http://127.0.0.1:8080/v1` |
| **vLLM** | `http://127.0.0.1:8000/v1` |
| **Ollama (OpenAI-compat mode)** | `http://127.0.0.1:11434/v1` |

Examples:

```bash
# LM Studio running Qwen or Gemma
python waterdive_ui.py --provider local --base-url http://127.0.0.1:1234/v1 --model qwen3-vl

# llama.cpp server running Gemma 3 or gpt-oss
python waterdive_ui.py --provider local --base-url http://127.0.0.1:8080/v1 --model gemma-3-12b-it --live --confirm

# vLLM server with optional bearer API key
python waterdive_ui.py --provider local --base-url http://127.0.0.1:8000/v1 --model gpt-oss-20b --api-key my-local-token
```

### 100% Offline, Zero-Cloud Stack

For a completely private local setup with zero internet calls:

```bash
pip install faster-whisper
sudo pacman -S --needed espeak-ng   # or install Piper + .onnx voice

python waterdive_ui.py \
  --provider ollama \
  --model qwen3-vl:8b \
  --stt faster-whisper \
  --tts espeak-ng \
  --live --confirm
```

---

## Cloud API Keys & Model Selection (Gemini & Claude)

You only need **one** key if you use a cloud provider (or none at all with Ollama/Local AI).

### Google Gemini

1. Get a key at https://aistudio.google.com/apikey
2. Export or add to `.env`: `GEMINI_API_KEY="your-gemini-key"`
3. Preset models: `gemini-helium` *(default)*, `gemini-3.5-flash-lite` *(fastest)*, `gemini-4-carbon`, `gemini-4-neon`.

### Anthropic Claude

1. Get a key at https://console.anthropic.com/
2. Export or add to `.env`: `ANTHROPIC_API_KEY="your-anthropic-key"`
3. Preset models: `claude-sonnet-5-6` *(default)*, `claude-opus-5-6`, `claude-haiku-5-5`.
4. Uses the GA **`computer_toolset_20260801`** client toolset on `anthropic>=2.0.0` (no beta headers, no deprecated `temperature`/`top_p`/`top_k` params).

---

## System Dependencies by Linux Distro

### CachyOS / Arch Linux

```bash
sudo pacman -Syu --needed python python-pip portaudio espeak-ng
sudo pacman -S --needed xdotool scrot           # X11
sudo pacman -S --needed grim ydotool wtype      # Wayland (wlroots/Hyprland/Sway/Niri)
```

### Ubuntu / Linux Mint / Debian

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip portaudio19-dev espeak-ng
sudo apt install -y xdotool scrot               # X11
sudo apt install -y grim ydotool wtype          # Wayland (or kde-spectacle / gnome-screenshot)
```

### Fedora

```bash
sudo dnf install -y python3 python3-pip portaudio-devel espeak-ng xdotool scrot grim ydotool wtype
```

### Optional Minimal Python Installs

```bash
pip install -e ".[gemini,gui,audio,screen,hotkey]"   # Gemini + GUI + voice + Right Alt
pip install -e ".[claude,gui,audio,screen,hotkey]"   # Claude + GUI + voice + Right Alt
pip install -e ".[gui,audio,screen,hotkey]"          # Ollama/Local AI only (zero cloud SDKs!)
pip install -e ".[all,dev]"                          # Everything + pytest
```

---

## Wayland Permissions & `ydotoold` Setup

On X11, `xdotool` works out of the box. On **Wayland**, `ydotool` needs access to `/dev/uinput` and a running `ydotoold` daemon:

```bash
sudo usermod -aG input "$USER"
echo 'KERNEL=="uinput", GROUP="input", MODE="0660", OPTIONS+="static_node=uinput"' | \
  sudo tee /etc/udev/rules.d/80-uinput.rules
sudo udevadm control --reload-rules
sudo udevadm trigger
```

**Log out and back in**, then start `ydotoold`:

```bash
systemctl --user enable --now ydotool 2>/dev/null || sudo systemctl enable --now ydotool
```

Verify with `python waterdive_wayland.py --check`.

---

## Global `Right Alt` Tap-to-Speak Setup

The default tap-to-speak hotkey is **`Right Alt`** (`right_alt` / Linux evdev `KEY_RIGHTALT`, code `100`).

- **Tap `Right Alt` once** (clean solo tap within `0.65s`) → interrupts AI speech and **starts listening**.
- **Tap `Right Alt` again** → stops recording, transcribes, and sends (or **steers** the running task).
- **Chords are ignored** (`Right Alt + Tab` or `AltGr + e` won't trigger the mic).
- **Global on both Wayland & X11:** Requires `evdev` (in `requirements.txt`) + membership in the `input` group. Without those, `Right Alt` still works whenever the WaterDive pill is focused.
- **Change hotkey:** Drawer **`Tap key:`**, CLI `--ptt-key f9`, or `.env` `WATERDIVE_PTT_KEY="right_alt"`.

---

## Voice Setup (Microphone, STT, and Spoken AI Output)

### Speech-to-Text (`WATERDIVE_STT_ENGINE` / `--stt`)

| Option | Weight | Requirements | Notes |
| --- | --- | --- | --- |
| **`auto`** *(default)* | Light | Best available | Uses `local` if `WATERDIVE_STT_URL` is set; otherwise sends audio **straight to Gemini** (0 extra round-trip!) → `gemini-3.5-flash-lite` STT → `faster-whisper` |
| **`direct`** | Zero local ML | `provider=gemini` | Attaches raw mic WAV audio directly inside the Gemini Interactions call alongside the screenshot |
| **`local`** | Zero pip deps | Local server URL | Posts WAV audio to any OpenAI-compatible `/v1/audio/transcriptions` endpoint (`whisper.cpp` server, Speaches / `faster-whisper-server`, LocalAI, vLLM) via `WATERDIVE_STT_URL` / `--stt-url` |
| **`gemini`** | Zero local ML | `GEMINI_API_KEY` | Fast transcription using **`gemini-3.5-flash-lite`** (works even when Claude or Ollama drives the desktop!) |
| **`faster-whisper`** | Medium (CPU) | `pip install faster-whisper` | 100% offline transcription (`WATERDIVE_WHISPER_MODEL=tiny.en`) |
| **`off`** | None | — | Typing only |

### Text-to-Speech (`WATERDIVE_TTS_ENGINE` / `--tts`)

| Option | Quality | Requirements | Notes |
| --- | --- | --- | --- |
| **`auto`** *(default)* | Depends | Best installed local engine | Checks `piper` → `espeak-ng` → `spd-say` → `festival` → `espeak` |
| **`espeak-ng`** | Robotic, instant | `espeak-ng` | Tiny, zero-config |
| **`piper`** | Very natural (local) | `piper` + `.onnx` voice | Set `WATERDIVE_PIPER_MODEL=/path/to/voice.onnx` |
| **`spd-say`** | System default | Speech Dispatcher | Often preinstalled |
| **`festival`** | Classic offline | `festival` | Fallback local TTS |
| **`gemini`** | Studio expressive | `GEMINI_API_KEY` | Uses `gemini-3.8-flash-tts` (`WATERDIVE_GEMINI_VOICE=Kore`) |
| **`off`** | Silent | — | Text/overlay only |

---

## Using the Floating Pill GUI

- **Pinned Above Taskbar:** Opens centered at the bottom of the screen right above your taskbar/panel (`availableGeometry()`), and expands **upward** so the pill never slips off-screen.
- **Status Dot:** Blue = Idle · Red = Listening · Amber = Transcribing / Confirm · Purple = Thinking · Green = Acting · Cyan = Speaking · Gray = Stopped.
- **Movable (`⋮⋮` Grip or Pill):** Drag the pill anywhere on screen (uses native `startSystemMove()` on Wayland and direct move on X11).
- **Prompt / Steer Box** to type tasks or redirect mid-task.
- **`Mic` / `Rec` + Level Bar** (or tap **`Right Alt`**).
- **`Safe` / `LIVE`** button to toggle real mouse & keyboard control.
- **`Speak` / `Muted`** toggle for spoken AI output.
- **`Go` / `Stop`** (`Esc×2` also triggers emergency stop immediately — cancels pending STT, stops TTS/recorder, clears overlay, and ignores late callbacks).
- **`Settings ▴` Panel:** Expands upward with two clean tabs:
  - **Settings:** Beginner-friendly grouped toggles (*Safe preview mode*, *Ask me before sensitive actions*, *Show on-screen click & scroll highlights*, *Narrate each click & key out loud*, *Speak AI replies out loud*, *Auto-send voice right after speaking*, *Use previous responses & prompts (context)*, *Auto-retry if AI returns no output*), **AI Service** (Provider, Model, Local URL), **Speed, Screen & Resolution** (Speed, Game Mode, Backend, Monitor, Max Steps, **Width**, **Height**, **Quality**, **Frames Kept**, **Max Tokens** — editable both in and out of Game Mode), and **Voice & Microphone** (Reply Voice, Mic STT, STT Server URL, STT Model, Tap Key).
  - **Activity Log:** Live action/scroll log with `Clear Log` button and status footer.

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
python waterdive.py --check
python waterdive.py "Click submit" --provider mock --backend mock --no-tts
python waterdive.py "Open terminal" --provider ollama --model qwen3-vl:8b --live --confirm
python waterdive.py "Check open windows" --provider local --base-url http://127.0.0.1:1234/v1 --model gemma-3-12b-it
python waterdive.py "Open settings" --provider claude --live --confirm
python waterdive.py --voice --record-seconds 6 --provider gemini --live --confirm
python waterdive_wayland.py "Open browser" --cli --live --confirm
python waterdive_x11.py "Open browser" --cli --live --confirm
```

| Flag | Default | Description |
| --- | --- | --- |
| `--provider` | `gemini` | `gemini`, `claude`, `ollama`, `local`, or `mock` |
| `--model` | provider preset | Override model ID (e.g. `qwen3-vl:8b`, `gemma3:12b`, `gpt-oss:20b`) |
| `--base-url` | provider default | URL for Ollama (`http://127.0.0.1:11434`) or OpenAI-compatible server (`http://127.0.0.1:1234/v1`) |
| `--api-key` | `""` | Optional bearer token for local OpenAI-compatible servers |
| `--backend` | `auto` | `auto`, `wayland`, `x11`, or `mock` |
| `--monitor` | `1` | Target monitor index (1-based) |
| `--max-steps` | `20` | Maximum AI turns per task *(ignored / unlimited in Game Mode)* |
| `--image` | *(none)* | Static PNG/JPG for safe offline testing |
| `--speed` | `balanced` | `deliberate`, `balanced`, or `fast` |
| `--game-mode` | `off` | Low-res fast mode for games (no step limit, fast real-time screenshots, no input confirms): `snake` (`320×180`), `game` (`480×270`), `fps` (`640×360` for Minecraft/Counter-Strike) |
| `--resolution` | *(preset)* | Custom screenshot cap (e.g. `--resolution 320x180` or `480x270`) |
| `--live` | off (dry-run) | Enable real OS mouse & keyboard control |
| `--confirm` | off in live CLI / on in GUI | Ask before executing mutating/sensitive actions |
| `--tts` / `--no-tts` | `auto` | Choose or disable spoken AI output |
| `--stt` | `auto` | `auto`, `direct`, `gemini`, `local`, `faster-whisper`, `off` |
| `--stt-url` | *(default local)* | OpenAI-compatible STT URL (e.g. `http://127.0.0.1:8080/v1/audio/transcriptions`) |
| `--stt-model` | `whisper-1` | Model name for local STT URL endpoint |
| `--ptt-key` | `right_alt` | Tap-to-speak hotkey (`right_alt`, `left_alt`, `right_ctrl`, `f8`–`f12`, `scroll_lock`, `pause`, `insert`, `off`) |
| `--piper-model` | *(none)* | Path to local `.onnx` Piper voice file |
| `--voice` / `--record-seconds` | off / `5.0` | Record CLI prompt from mic |
| `--no-overlay` | off | Disable click-through overlay |
| `--audit-log` | `waterdive_audit.jsonl` | Path to JSONL audit log |
| `--check` | off | Print system, backend, provider, Ollama/local, mic, STT, TTS, and hotkey diagnostics |
| `--cli` | off | Run `waterdive_wayland.py` / `waterdive_x11.py` in CLI mode |

---

## Supported Mouse & Keyboard Actions

- **Mouse:** Move, left/right/middle/double/triple click, modifier clicks (`shift`, `ctrl`, `alt`, `super`), mouse down/up, smooth drag-and-drop (midpoint step + settle pauses), 4-way scroll, cursor position.
- **Keyboard:** Text typing (optional click-to-focus + Enter), single keys, punctuation keysyms, multi-key hotkeys (`ctrl+c`, `ctrl+shift+t`, `alt+tab`, `super`), repeats, `key_down`/`key_up`, `hold_key`.
- **Vision:** Full-screen capture (`1280×800` JPEG budget) and full-res region `zoom` (Claude).

---

## Configuration & `.env` Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | `""` | Google Gemini API key |
| `ANTHROPIC_API_KEY` | `""` | Anthropic Claude API key |
| `WATERDIVE_OLLAMA_HOST` | `http://127.0.0.1:11434` | Ollama server URL (also checks `OLLAMA_HOST`) |
| `WATERDIVE_OLLAMA_MODEL` | `qwen3-vl:8b` | Default Ollama model |
| `WATERDIVE_LOCAL_BASE_URL` | `http://127.0.0.1:1234/v1` | OpenAI-compatible local AI server URL |
| `WATERDIVE_LOCAL_MODEL` | `qwen3-vl` | Default local OpenAI-compatible model |
| `WATERDIVE_LOCAL_API_KEY` | `""` | Optional bearer token for local server |
| `WATERDIVE_PROVIDER` | `gemini` | `gemini`, `claude`, `ollama`, `local`, `mock` |
| `WATERDIVE_DISPLAY_BACKEND` | `auto` | `auto`, `wayland`, `x11`, `mock` |
| `WATERDIVE_GEMINI_MODEL` | `gemini-helium` | Default Gemini model |
| `WATERDIVE_CLAUDE_MODEL` | `claude-sonnet-5-6` | Default Claude model |
| `WATERDIVE_TTS_ENGINE` | `auto` | Default TTS engine |
| `WATERDIVE_GEMINI_TTS_MODEL` | `gemini-3.8-flash-tts` | Gemini Cloud TTS model |
| `WATERDIVE_GEMINI_VOICE` | `Kore` | Gemini Cloud TTS voice |
| `WATERDIVE_STT_ENGINE` | `auto` | Default STT engine (`auto`, `direct`, `gemini`, `local`, `faster-whisper`, `off`) |
| `WATERDIVE_STT_URL` | `http://127.0.0.1:8080/v1/audio/transcriptions` | Local OpenAI-compatible STT URL |
| `WATERDIVE_STT_MODEL` | `whisper-1` | Model name sent to local STT URL |
| `WATERDIVE_STT_API_KEY` | `""` | Optional bearer token for local STT URL |
| `WATERDIVE_GEMINI_STT_MODEL` | `gemini-3.5-flash-lite` | Fast Gemini STT model |
| `WATERDIVE_WHISPER_MODEL` | `tiny.en` | Local `faster-whisper` model size |
| `WATERDIVE_PTT_KEY` | `right_alt` | Default tap-to-speak hotkey |
| `WATERDIVE_PIPER_MODEL` | `""` | Path to local Piper `.onnx` voice file |
| `WATERDIVE_ACTION_SPEED` | `balanced` | `deliberate`, `balanced`, or `fast` |
| `WATERDIVE_DRY_RUN` | `1` | `1` = safe dry-run, `0` = start in `LIVE` |
| `WATERDIVE_CONFIRM` | `1` | `1` = confirm sensitive/mutating actions, `0` = auto |

---

## Project Layout

```text
├── waterdive.py          # Main CLI launcher (auto Wayland/X11 + --check doctor)
├── waterdive_ui.py       # Floating pill GUI launcher (auto Wayland/X11)
├── waterdive_wayland.py  # Dedicated Wayland edition (grim + ydotool/wtype)
├── waterdive_x11.py      # Dedicated X11 edition (mss + xdotool)
├── waterdive_core/
│   ├── config.py         # Settings, unified capability system prompt, presets, .env loader
│   ├── actions.py        # Unified Action schema, coordinate scaling, safety gates, JSONL audit log
│   ├── audio.py          # Mic recorder, RMS meter, STT router, interruptible TTS queue
│   ├── hotkeys.py        # Right Alt tap detector, global evdev listener (Wayland+X11), Qt fallback
│   ├── engine.py         # Core observe -> think -> confirm -> act loop + steering
│   ├── overlay.py        # Transparent click-through annotation overlay
│   ├── gui.py            # PySide6 Skydive-style floating pill & drawer
│   ├── backends/         # base.py, x11.py, wayland.py, mock.py
│   └── providers/        # base.py, gemini.py, claude.py, ollama.py, mock.py
├── assets/
│   ├── waterdive-logo.png # Crisp 256×256 pixel-art app icon & README logo
│   └── waterdive-logo.jpg # Original 32×32 pixel-art logo
├── tests/
│   └── test_waterdive.py # Fast offline unit tests
├── requirements.txt
├── pyproject.toml
├── .env.example
└── LICENSE
```

---

## Troubleshooting

- **Ollama / Local AI says "Could not reach local AI server":** Start Ollama (`ollama serve`) or your LM Studio / llama.cpp / vLLM server and verify the URL with `python waterdive.py --check`.
- **Local model answers in plain text instead of clicking:** Switch to a vision-capable tag (`qwen3-vl:8b`, `qwen2.5vl:7b`, or `gemma3:12b`). WaterDive speaks plain text replies gracefully if a model doesn't emit JSON actions.
- **AI doesn't actually move mouse or type:** Make sure **`LIVE`** (green) is active on the pill (or pass `--live` in CLI).
- **Wayland `ydotool` error:** Start `ydotoold`, add yourself to `input`, install `/etc/udev/rules.d/80-uinput.rules`, and re-login.
- **`Right Alt` only works when WaterDive is focused:** Install `evdev` and add yourself to the `input` group, then re-login.
- **No mic / no sound:** Install PortAudio + `espeak-ng` (or `piper`) and verify the pill shows **`Speak`**.

---

## Safety, Privacy & Audit Logs

- **Dry-run by default** — zero OS input until you enable `LIVE` / `--live`.
- **Layered safety checks** — honors upstream safety flags plus local guardrails for destructive commands (`rm -rf`, `sudo `, `mkfs`, `dd if=`, `shutdown`, `reboot`, `passwd`, `chmod 777`, `curl | sh`) and risky shortcuts (`Ctrl+Alt+Delete`, `Ctrl+Q`).
- **Audit trail** — every event is appended to `waterdive_audit.jsonl`.
- **Full privacy option** — pair `--provider ollama` (or `--provider local`) with `--stt faster-whisper` and `--tts espeak-ng`/`piper` for 100% local, offline operation.

---

## Running Tests

```bash
pip install pytest
pytest -v
```

---

## Uninstall Guide

Follow the steps you need — you can stop after step 2 if you only want to remove WaterDive itself while keeping your system packages and Ollama models.

### 1. Stop WaterDive (and optional `ydotoold`)

Close the floating pill (`✕` button or `Ctrl+C` in the terminal). If you enabled `ydotoold` solely for WaterDive on Wayland, stop and disable it:

```bash
systemctl --user disable --now ydotool 2>/dev/null || true
sudo systemctl disable --now ydotool 2>/dev/null || true
```

### 2. Remove WaterDive files, virtualenv, config, and logs

If you installed it as an editable package inside a virtualenv:

```bash
source .venv/bin/activate
pip uninstall -y waterdive
deactivate
```

Then delete the repository folder (which also removes `.venv`, `.env`, and `waterdive_audit.jsonl`):

```bash
cd ..
rm -rf WaterDive---Open-Source-Skydive-For-Gemini-And-Linux
```

*(If you only want to reset your keys/logs without deleting the repo, run `rm -f .env waterdive_audit.jsonl` inside the repo instead.)*

### 3. Undo optional Wayland `/dev/uinput` & `input` group changes

Only run this if no other tool on your system needs `ydotool` or raw `/dev/input` access:

```bash
sudo rm -f /etc/udev/rules.d/80-uinput.rules
sudo udevadm control --reload-rules
sudo udevadm trigger

# Optional: remove yourself from the input group (takes effect after re-login)
sudo gpasswd -d "$USER" input
```

### 4. Remove optional system packages

Only remove packages you installed exclusively for WaterDive:

```bash
# CachyOS / Arch Linux
sudo pacman -Rns xdotool scrot grim ydotool wtype espeak-ng portaudio

# Ubuntu / Linux Mint / Debian
sudo apt remove -y xdotool scrot grim ydotool wtype espeak-ng portaudio19-dev
sudo apt autoremove -y

# Fedora
sudo dnf remove -y xdotool scrot grim ydotool wtype espeak-ng portaudio-devel
```

### 5. Remove optional Ollama models or local voice caches

```bash
# Remove specific Ollama models you pulled for WaterDive
ollama rm qwen3-vl:8b qwen2.5vl:7b gemma3:12b gemma3:4b gpt-oss:20b llama3.2-vision:11b

# Optional: remove cached faster-whisper models (if installed)
rm -rf ~/.cache/huggingface/hub/models--Systran--faster-whisper-*
```

To remove **Ollama** completely as well, follow the official Linux uninstall steps:

```bash
sudo systemctl stop ollama
sudo systemctl disable ollama
sudo rm -f /etc/systemd/system/ollama.service
sudo rm -f "$(command -v ollama)"
sudo rm -rf /usr/share/ollama ~/.ollama
```

---

## License

MIT — see [LICENSE](LICENSE).
