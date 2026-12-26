#!/usr/bin/env python3
"""WaterDive — dedicated Wayland edition (grim/spectacle/gnome-screenshot + ydotool/wtype, QT_QPA_PLATFORM=wayland)."""

from __future__ import annotations

import os
import sys
from typing import Sequence

from waterdive import args_to_config, build_parser, print_doctor, run_cli


def main(argv: Sequence[str] | None = None) -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "wayland")
    parser = build_parser(
        default_backend="wayland",
        include_prompt=True,
        description="WaterDive Wayland edition — Gemini & Claude desktop assistant using grim + ydotool/wtype.",
    )
    parser.add_argument("--cli", action="store_true", help="Run in headless CLI mode instead of launching the GUI.")
    args = parser.parse_args(argv)
    args.backend = "wayland" if args.backend == "auto" else args.backend
    config = args_to_config(args)

    if args.check:
        print_doctor(config)
        return 0
    if args.cli or args.prompt or args.voice:
        return run_cli(config, args.prompt, voice=args.voice, record_seconds=args.record_seconds)

    try:
        from waterdive_core.gui import launch_gui
    except ImportError as exc:
        print(
            "PySide6 is required for the WaterDive Wayland GUI. Install with: pip install 'PySide6>=6.7.0'\n"
            f"Details: {exc}",
            file=sys.stderr,
        )
        return 1
    return launch_gui(config, qt_platform="wayland")


if __name__ == "__main__":
    raise SystemExit(main())
