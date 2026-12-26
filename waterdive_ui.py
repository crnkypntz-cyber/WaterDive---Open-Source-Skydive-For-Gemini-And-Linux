#!/usr/bin/env python3
"""WaterDive GUI launcher — auto-detects Wayland or X11 and opens the floating pill."""

from __future__ import annotations

import sys
from typing import Sequence

from waterdive import args_to_config, build_parser, print_doctor
from waterdive_core.backends import detect_session_type


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser(
        default_backend="auto",
        include_prompt=False,
        description="WaterDive GUI — Skydive-style floating pill for Gemini & Claude on Linux.",
    )
    args = parser.parse_args(argv)
    config = args_to_config(args)

    if args.check:
        print_doctor(config)
        return 0

    try:
        from waterdive_core.gui import launch_gui
    except ImportError as exc:
        print(
            "PySide6 is required for the WaterDive GUI. Install with: pip install 'PySide6>=6.7.0'\n"
            f"Details: {exc}",
            file=sys.stderr,
        )
        return 1

    session = detect_session_type()
    qt_platform = "wayland" if (args.backend == "wayland" or (args.backend == "auto" and session == "wayland")) else ("xcb" if (args.backend == "x11" or session == "x11") else None)
    return launch_gui(config, qt_platform=qt_platform)


if __name__ == "__main__":
    raise SystemExit(main())
