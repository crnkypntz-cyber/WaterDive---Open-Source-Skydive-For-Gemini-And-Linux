#!/usr/bin/env python3
"""WaterDive CLI — lightweight Linux Skydive alternative for Gemini & Claude."""

from __future__ import annotations

import argparse
import sys
from typing import Sequence

from waterdive_core import Config, __version__, load_env_file
from waterdive_core.actions import Action
from waterdive_core.audio import (
    MicRecorder,
    SpeechTranscriber,
    detect_audio_input_available,
    detect_available_stt,
    detect_available_tts,
    probe_local_stt,
)
from waterdive_core.backends import create_backend, detect_session_type
from waterdive_core.config import GAME_MODE_PRESETS, parse_resolution
from waterdive_core.engine import WaterDiveEngine
from waterdive_core.hotkeys import detect_global_hotkey_support, normalize_ptt_key, ptt_key_label
from waterdive_core.providers import probe_local_endpoint, probe_ollama, provider_status


def build_parser(*, default_backend: str = "auto", include_prompt: bool = True, description: str | None = None) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=description
        or "WaterDive: lightweight open-source Skydive alternative for Linux (Gemini, Claude, Ollama & Local AI)."
    )
    if include_prompt:
        parser.add_argument("prompt", nargs="?", help="Task instruction for the AI agent.")
    parser.add_argument(
        "--provider",
        choices=["gemini", "claude", "ollama", "local", "mock"],
        default=None,
        help="AI provider (default: gemini). Use `ollama` for Ollama or `local` for LM Studio/llama.cpp/vLLM.",
    )
    parser.add_argument("--model", default="", help="Override model ID (e.g. gemini-helium, claude-sonnet-5-6, qwen3-vl:8b, gemma3:12b, gpt-oss:20b).")
    parser.add_argument("--base-url", default="", help="Base URL for Ollama (http://127.0.0.1:11434) or OpenAI-compatible local server (http://127.0.0.1:1234/v1).")
    parser.add_argument("--api-key", default="", help="Optional bearer token for local OpenAI-compatible servers.")
    parser.add_argument(
        "--backend",
        choices=["auto", "wayland", "x11", "mock"],
        default=default_backend,
        help=f"Display/input backend (default: {default_backend}).",
    )
    parser.add_argument("--monitor", type=int, default=1, help="Monitor index (1-based).")
    parser.add_argument("--max-steps", type=int, default=20, help="Maximum agent loop turns.")
    parser.add_argument("--image", default=None, help="Static PNG/JPG fallback frame (safe dry-run testing).")
    parser.add_argument("--speed", choices=["deliberate", "balanced", "fast"], default=None, help="Action pacing.")
    parser.add_argument(
        "--game-mode",
        nargs="?",
        const="game",
        default=None,
        choices=["off", "snake", "game", "fps"],
        help="Low-res fast screenshot mode for games: snake (320x180), game (480x270), fps/Minecraft/CS (640x360).",
    )
    parser.add_argument("--resolution", default="", help="Custom screenshot max resolution (e.g. 320x180, 480x270, 640x360, 1280x800). Works in and out of Game Mode.")
    parser.add_argument("--quality", type=int, default=0, help="Custom screenshot JPEG quality (25-95). Works in and out of Game Mode.")
    parser.add_argument("--no-context", action="store_true", help="Disable prior-response/prompt context (each step sees only current frame & prompt).")
    parser.add_argument("--live", action="store_true", help="Enable live OS mouse/keyboard input (default).")
    parser.add_argument("--dry-run", action="store_true", help="Simulate actions safely without sending real mouse/keyboard input.")
    parser.add_argument("--confirm", action="store_true", help="Prompt before executing mutating or sensitive actions.")
    parser.add_argument("--tts", choices=["auto", "piper", "espeak-ng", "spd-say", "festival", "gemini", "off"], default="auto", help="Text-to-speech engine.")
    parser.add_argument("--no-tts", action="store_true", help="Disable spoken AI output.")
    parser.add_argument("--stt", choices=["auto", "direct", "gemini", "local", "faster-whisper", "off"], default="auto", help="Speech-to-text engine (`direct` sends audio straight to Gemini; `local` uses --stt-url).")
    parser.add_argument("--stt-url", default="", help="Local OpenAI-compatible STT URL (e.g. http://127.0.0.1:8080/v1/audio/transcriptions).")
    parser.add_argument("--stt-model", default="", help="Model name for local STT URL endpoint (default: whisper-1).")
    parser.add_argument("--ptt-key", default=None, help="Tap-to-speak hotkey (default: right_alt; also left_alt, right_ctrl, f9, scroll_lock, pause, insert, off).")
    parser.add_argument("--piper-model", default="", help="Path to optional Piper .onnx voice model.")
    parser.add_argument("--voice", action="store_true", help="Record prompt from microphone instead of typing.")
    parser.add_argument("--record-seconds", type=float, default=5.0, help="Seconds to record when using --voice.")
    parser.add_argument("--no-overlay", action="store_true", help="Disable on-screen guidance overlay.")
    parser.add_argument("--audit-log", default="waterdive_audit.jsonl", help="Path to JSONL audit log.")
    parser.add_argument("--check", action="store_true", help="Print detected backend, provider, mic, STT, TTS, and hotkey status.")
    parser.add_argument("--version", action="version", version=f"waterdive {__version__}")
    return parser


def args_to_config(args: argparse.Namespace) -> Config:
    load_env_file()
    kwargs = {
        "display_backend": args.backend,
        "monitor": args.monitor,
        "max_steps": args.max_steps,
        "image_path": args.image,
        "audit_log": args.audit_log,
        "tts_enabled": (not args.no_tts) and (args.tts != "off"),
        "tts_engine": "off" if args.no_tts else args.tts,
        "stt_engine": args.stt,
        "overlay_enabled": not args.no_overlay,
    }
    if args.no_context:
        kwargs["use_context"] = False
    if args.dry_run:
        kwargs["dry_run"] = True
    elif args.live:
        kwargs["dry_run"] = False
    if args.confirm:
        kwargs["confirm"] = True
    elif args.live:
        kwargs["confirm"] = False
    if args.game_mode is not None:
        kwargs["game_mode"] = args.game_mode
        if args.game_mode in GAME_MODE_PRESETS and args.game_mode != "off" and args.speed is None:
            kwargs["action_speed"] = "fast"
    if args.speed is not None:
        kwargs["action_speed"] = args.speed
    parsed_res = parse_resolution(args.resolution)
    if parsed_res is not None:
        kwargs["max_image_width"], kwargs["max_image_height"] = parsed_res
    if args.quality:
        kwargs["jpeg_quality"] = max(25, min(95, int(args.quality)))
    if args.provider:
        kwargs["provider"] = args.provider
    if args.model:
        kwargs["model"] = args.model
    if args.base_url:
        kwargs["api_base"] = args.base_url
    if args.api_key:
        kwargs["api_key"] = args.api_key
    if args.stt_url:
        kwargs["stt_url"] = args.stt_url
    if args.stt_model:
        kwargs["stt_model"] = args.stt_model
    if args.piper_model:
        kwargs["piper_model"] = args.piper_model
    if args.ptt_key is not None:
        kwargs["ptt_key"] = normalize_ptt_key(args.ptt_key)
    return Config(**kwargs)


def print_doctor(config: Config) -> None:
    session = detect_session_type()
    backend = create_backend(config)
    pstat = provider_status()
    ol = probe_ollama(config.api_base if config.provider == "ollama" else None, timeout=0.6)
    loc = probe_local_endpoint(config.api_base if config.provider == "local" else None, timeout=0.6)
    stt_probe = probe_local_stt(config.stt_url, timeout=0.6)
    caps = backend.capabilities()
    steps_label = "unlimited" if config.game_mode != "off" else str(config.max_steps)
    print(f"WaterDive v{__version__}")
    print(f"  Session detected : {session}")
    print(f"  Active backend   : {caps}")
    print(f"  Mode             : {'DRY-RUN (no OS input)' if config.dry_run else ('LIVE + CONFIRM' if config.confirm else 'LIVE (auto mouse/keyboard)')}")
    print(f"  Game mode        : {config.game_mode} (max screenshot {config.max_image_width}x{config.max_image_height}, q={config.jpeg_quality}, steps={steps_label})")
    print(f"  Gemini           : sdk={'yes' if pstat['gemini']['sdk'] else 'no'}, key={'yes' if pstat['gemini']['api_key'] else 'no'}")
    print(f"  Claude           : sdk={'yes' if pstat['claude']['sdk'] else 'no'}, key={'yes' if pstat['claude']['api_key'] else 'no'}")
    ol_models = f" ({', '.join(ol['models'][:4])})" if ol["models"] else ""
    print(f"  Ollama           : {'online' if ol['reachable'] else 'offline'} at {ol['host']}{ol_models}")
    loc_models = f" ({', '.join(loc['models'][:4])})" if loc["models"] else ""
    print(f"  Local OpenAI API : {'online' if loc['reachable'] else 'offline'} at {loc['base_url']}{loc_models}")
    print(f"  Local STT URL    : {'online' if stt_probe['reachable'] else 'offline'} at {stt_probe['url']}")
    print(f"  Mic input        : {'ready' if detect_audio_input_available() else 'missing (pip install sounddevice numpy)'}")
    print(f"  Tap-to-speak key : {ptt_key_label(config.ptt_key)} ({detect_global_hotkey_support()})")
    print(f"  STT engine       : {detect_available_stt(stt_url=config.stt_url)}")
    print(f"  TTS engine       : {detect_available_tts()}")


def _cli_confirm(action: Action, reason: str) -> bool:
    try:
        ans = input(f"[CONFIRM] {action.summary()} ({reason}) — allow? [y/N]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return ans in {"y", "yes"}


def run_cli(config: Config, prompt: str | None, *, voice: bool = False, record_seconds: float = 5.0) -> int:
    audio_bytes: bytes | None = None
    if voice or not prompt:
        if not voice:
            print("Provide a prompt string, pass --voice, or run `python waterdive_ui.py` for the GUI.", file=sys.stderr)
            return 2
        recorder = MicRecorder()
        print(f"Listening for {record_seconds:.1f}s… speak now.")
        wav_bytes = recorder.record_seconds(record_seconds)
        if not wav_bytes:
            print("No audio recorded.", file=sys.stderr)
            return 1
        if config.provider == "gemini" and config.stt_engine in {"auto", "direct"}:
            print("Sending audio straight to Gemini…")
            audio_bytes = wav_bytes
            prompt = prompt or ""
        else:
            transcriber = SpeechTranscriber(
                engine=config.stt_engine,
                url=config.stt_url,
                model=config.stt_model,
                api_key=config.stt_api_key,
            )
            prompt = transcriber.transcribe(wav_bytes)
            print(f"Heard: {prompt}")
            if not prompt:
                print("No speech recognized.", file=sys.stderr)
                return 1

    engine = WaterDiveEngine(
        config,
        on_log=print,
        confirm_callback=_cli_confirm if (not config.dry_run and config.confirm) else None,
    )
    try:
        engine.run(prompt or "", audio_bytes=audio_bytes)
    except KeyboardInterrupt:
        engine.stop()
        print("\nInterrupted.")
        return 130
    finally:
        engine.close()
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser(default_backend="auto", include_prompt=True)
    args = parser.parse_args(argv)
    config = args_to_config(args)

    if args.check:
        print_doctor(config)
        return 0
    return run_cli(config, args.prompt, voice=args.voice, record_seconds=args.record_seconds)


if __name__ == "__main__":
    raise SystemExit(main())
