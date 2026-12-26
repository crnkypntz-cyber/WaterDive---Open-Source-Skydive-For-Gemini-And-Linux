# Waterdive

Single-file Python computer-use loop for Gemini with optional PySide6 UI, push-to-talk microphone input, normalized coordinate scaling, dry-run/confirmation safety gates, and JSONL audit logging.

## Setup

### CachyOS (Arch-based)

```bash
sudo pacman -Syu --needed python python-pip portaudio
python -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install google-genai pyside6 mss pillow sounddevice numpy
```

### Ubuntu / Linux Mint

```bash
sudo apt update
sudo apt install -y python3-venv python3-pip portaudio19-dev
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install google-genai pyside6 mss pillow sounddevice numpy
```

## Environment

```bash
export GEMINI_API_KEY="your-key"
```

## Sanity Check

```bash
python -c "import google.genai, PySide6, mss, PIL, sounddevice, numpy; print('OK')"
```

## Commands

### Single-file CLI (`waterdive.py`)

```bash
# Smoke test with a static PNG (dry-run, no OS input)
python waterdive.py "Find the submit button" --image frame.png --max-steps 2

# Live capture dry-run on monitor 1
python waterdive.py "Check open windows" --max-steps 5

# Interactive confirmation gate
python waterdive.py "Open settings" --live --confirm
```

### Desktop UI + Push-to-Talk Mic (`waterdive_ui.py`)

```bash
# Launch GUI (defaults to dry-run)
python waterdive_ui.py

# Launch with custom model, monitor, step cap, and fallback PNG
python waterdive_ui.py --model gemini-2.5-flash --monitor 1 --max-steps 20 --image frame.png
```

## Safety & Notes

- `dry_run` is enabled by default; actions are appended to `waterdive_audit.jsonl` until you wire an input driver into the executor.
- On Wayland compositors, screen capture or audio routing can differ from X11; start with `--image frame.png` to isolate UI and API wiring.
