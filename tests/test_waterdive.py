"""Fast offline unit tests for WaterDive core, providers, backends, audio, and CLI."""

from __future__ import annotations

import json
import sys
import wave
import io
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import waterdive
from waterdive_core.actions import (
    Action,
    AuditLogger,
    classify_action_safety,
    denormalize_coord,
    parse_key_combo,
    scale_coord,
)
from waterdive_core.audio import _pcm_int16_to_wav_bytes, SpeechSynthesizer
from waterdive_core.backends import MockBackend, WaylandBackend, X11Backend, detect_session_type
from waterdive_core.backends.base import ActionResult, ScreenFrame
from waterdive_core.config import Config, default_model_for, load_env_file
from waterdive_core.engine import WaterDiveEngine
from waterdive_core.providers import ClaudeProvider, GeminiProvider, MockProvider
from waterdive_core.providers.claude import _HALT_TEXT, _parse_claude_call
from waterdive_core.providers.gemini import _extract_gemini_text, _parse_gemini_call


def test_env_loader_and_config(tmp_path: Path, monkeypatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text('# comment\nWATERDIVE_TEST_KEY="hello_world"\nWATERDIVE_TEST_TWO=abc\n', encoding="utf-8")
    monkeypatch.delenv("WATERDIVE_TEST_KEY", raising=False)
    monkeypatch.setenv("WATERDIVE_TEST_TWO", "preset")
    load_env_file(env_file)
    assert waterdive.args_to_config(waterdive.build_parser().parse_args(["--provider", "claude"])).model == default_model_for("claude")
    import os

    assert os.environ["WATERDIVE_TEST_KEY"] == "hello_world"
    assert os.environ["WATERDIVE_TEST_TWO"] == "preset"


def test_coordinate_helpers_and_key_combos() -> None:
    assert denormalize_coord(0, 1920) == 0
    assert denormalize_coord(500, 1920) == 960
    assert denormalize_coord(999, 1920) == 1918
    assert denormalize_coord(1200, 1920) == 1919

    assert scale_coord(640, 1280, 2560) == 1280
    assert scale_coord(400, 800, 1600) == 800

    assert parse_key_combo("Control-Shift+Return") == ["ctrl", "shift", "enter"]
    assert parse_key_combo(["Cmd", "C"]) == ["super", "C"]


def test_safety_classification_and_audit_log(tmp_path: Path) -> None:
    a_safe = Action(kind="click", x=10, y=20)
    assert classify_action_safety(a_safe)[0] == "allowed"
    assert classify_action_safety(a_safe, always_confirm_mutating=True)[0] == "require_confirmation"

    a_rm = Action(kind="type", text="rm -rf /tmp/foo")
    assert classify_action_safety(a_rm)[0] == "require_confirmation"

    a_blocked = Action(kind="click", safety_decision="blocked", safety_reason="policy")
    assert classify_action_safety(a_blocked) == ("blocked", "policy")

    log_path = tmp_path / "audit.jsonl"
    logger = AuditLogger(log_path)
    logger.log("test_event", {"step": 1}, action=a_safe)
    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    rec = json.loads(lines[0])
    assert rec["event"] == "test_event"
    assert rec["action"]["kind"] == "click"


def test_mock_backend_capture_and_zoom() -> None:
    backend = MockBackend(max_width=640, max_height=480)
    frame = backend.capture()
    assert frame.display_width == 640
    assert frame.sent_width == 640
    assert frame.mime_type == "image/jpeg"
    assert len(frame.data) > 100

    zres = backend.execute(Action(kind="zoom", region=(100, 100, 300, 260)), dry_run=True)
    assert zres.ok and zres.frame is not None
    assert zres.frame.display_width == 640  # keeps original display coords

    cres = backend.execute(Action(kind="click", x=50, y=60), dry_run=True)
    assert cres.ok and "DRY-RUN" in cres.message


def test_gemini_provider_parsing_and_request_shape() -> None:
    step_click = SimpleNamespace(
        type="function_call",
        id="fc-1",
        name="click",
        arguments={"x": 500, "y": 250, "intent": "Click login"},
    )
    a = _parse_gemini_call(step_click, 1920, 1080)
    assert a.kind == "click" and a.x == 960 and a.y == 270 and a.intent == "Click login"

    step_drag = SimpleNamespace(
        type="function_call",
        id="fc-2",
        name="drag_and_drop",
        arguments={"start_x": 100, "start_y": 100, "end_x": 900, "end_y": 500},
    )
    d = _parse_gemini_call(step_drag, 1000, 1000)
    assert d.kind == "drag" and (d.x, d.y, d.end_x, d.end_y) == (100, 100, 900, 500)

    step_hk = SimpleNamespace(
        type="function_call",
        id="fc-3",
        name="hotkey",
        arguments={"keys": ["Control", "s"], "safety_decision": {"decision": "require_confirmation", "reason": "save"}},
    )
    hk = _parse_gemini_call(step_hk, 1000, 1000)
    assert hk.keys == ["ctrl", "s"]
    assert hk.safety_decision == "require_confirmation"

    interaction = SimpleNamespace(
        id="int-1",
        steps=[
            SimpleNamespace(
                type="model_output",
                content=[SimpleNamespace(type="text", text="Opening menu.")],
            ),
            step_click,
        ],
    )
    assert _extract_gemini_text(interaction) == "Opening menu."

    # Verify provider wires previous_interaction_id without touching network.
    fake_calls = []

    class FakeClient:
        class interactions:
            @staticmethod
            def create(**kwargs):
                fake_calls.append(kwargs)
                return interaction

    prov = GeminiProvider(model="gemini-helium", system_prompt="sys")
    assert prov._use_builtin_cu is False
    prov._use_builtin_cu = True
    prov._client = FakeClient()
    frame = ScreenFrame(data=b"img", mime_type="image/jpeg", display_width=1920, display_height=1080, sent_width=1280, sent_height=720)
    turn1 = prov.start_task("hi", frame)
    assert len(turn1.actions) == 1
    assert fake_calls[0]["tools"][0]["environment"] == "desktop"
    prov.continue_task([(turn1.actions[0], ActionResult(ok=True, message="done"))], frame, user_steer="faster")
    assert fake_calls[1]["previous_interaction_id"] == "int-1"

    # Direct audio bypasses separate STT round-trip.
    from waterdive_core.config import GEMINI_MODELS

    assert "gemini-2.5-flash" not in GEMINI_MODELS
    assert "gemini-3.5-flash-lite" in GEMINI_MODELS
    prov.start_task("", frame, audio_bytes=b"RIFFwave", audio_mime="audio/wav")
    audio_blocks = [b for b in fake_calls[2]["input"] if b.get("type") == "audio"]
    assert len(audio_blocks) == 1 and audio_blocks[0]["mime_type"] == "audio/wav"


def test_claude_provider_toolset_and_batch_halt() -> None:
    frame = ScreenFrame(data=b"img", mime_type="image/jpeg", display_width=2560, display_height=1440, sent_width=1280, sent_height=720)

    blk = SimpleNamespace(type="tool_use", id="tu_1", toolset_name="computer", name="left_click", input={"coordinate": [640, 360], "text": "shift"})
    a = _parse_claude_call(blk, frame)
    assert a.kind == "click" and (a.x, a.y) == (1280, 720) and a.modifiers == "shift"

    zblk = SimpleNamespace(type="tool_use", id="tu_2", toolset_name="computer", name="zoom", input={"region": [100, 100, 200, 200]})
    za = _parse_claude_call(zblk, frame)
    assert za.kind == "zoom" and za.region == (200, 200, 400, 400)

    captured_kwargs = []

    class FakeClaude:
        class messages:
            @staticmethod
            def create(**kwargs):
                captured_kwargs.append(kwargs)
                return SimpleNamespace(content=[SimpleNamespace(type="text", text="Done")], stop_reason="end_turn")

    prov = ClaudeProvider(model="claude-sonnet-5-6", system_prompt="sys", history_image_keep=1)
    prov._client = FakeClaude()
    prov.start_task("click", frame)

    # Confirm API 2026-10-21 compatibility: no temperature/top_p/top_k, no beta header.
    assert "temperature" not in captured_kwargs[0]
    assert "top_p" not in captured_kwargs[0]
    assert "top_k" not in captured_kwargs[0]
    assert captured_kwargs[0]["tools"] == [{"type": "computer_toolset_20260801"}]

    # First action fails -> second must get halt text with matching toolset_name.
    prov.continue_task(
        [
            (a, ActionResult(ok=False, message="boom", is_error=True)),
            (za, ActionResult(ok=True, message="never run")),
        ],
        frame,
    )
    user_msg = prov._messages[-2]["content"]
    assert user_msg[0]["toolset_name"] == "computer" and user_msg[0]["is_error"] is True
    assert user_msg[1]["toolset_name"] == "computer" and user_msg[1]["content"] == _HALT_TEXT
    assert prov._messages[-1]["role"] == "assistant"


def test_engine_end_to_end_and_confirmation_gate(tmp_path: Path) -> None:
    cfg = Config(
        provider="mock",
        display_backend="mock",
        tts_enabled=False,
        dry_run=True,
        audit_log=str(tmp_path / "e2e.jsonl"),
        max_steps=5,
        action_speed="fast",
    )
    logs: list[str] = []
    annotations: list[Action] = []
    engine = WaterDiveEngine(
        cfg,
        backend=MockBackend(),
        provider=MockProvider(),
        on_log=logs.append,
        on_annotate=annotations.append,
    )
    try:
        out = engine.run("Click submit")
    finally:
        engine.close()

    assert "Mock demo completed" in out
    assert len(annotations) == 0
    assert any("keyboard-only" in line for line in logs)
    assert any("[DONE]" in line for line in logs)
    assert (tmp_path / "e2e.jsonl").is_file()


def test_session_detection_and_wav_encoding(monkeypatch) -> None:
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    assert detect_session_type() == "wayland"
    monkeypatch.setenv("XDG_SESSION_TYPE", "x11")
    assert detect_session_type() == "x11"

    wav = _pcm_int16_to_wav_bytes(b"\x00\x00" * 1600, sample_rate=16000)
    with wave.open(io.BytesIO(wav), "rb") as wf:
        assert wf.getframerate() == 16000
        assert wf.getnchannels() == 1
        assert wf.getnframes() == 1600

    tts = SpeechSynthesizer(enabled=False, engine="off")
    tts.speak("should not block")
    tts.close()


def test_x11_and_wayland_live_dispatch_with_mocked_subprocess() -> None:
    x11 = X11Backend()
    x11._xdotool = "/usr/bin/xdotool"
    with patch("subprocess.run") as mock_run:
        res = x11.execute(Action(kind="click", x=100, y=200, modifiers="shift"), dry_run=False)
        assert res.ok
        cmds = [c.args[0] for c in mock_run.call_args_list]
        assert any("keydown" in c and "Shift_L" in c for c in cmds)
        assert any("keyup" in c and "Shift_L" in c for c in cmds)

    with patch("subprocess.run") as mock_run:
        res = x11.execute(Action(kind="drag", x=10, y=20, end_x=110, end_y=220), dry_run=False)
        assert res.ok
        cmds = [c.args[0] for c in mock_run.call_args_list]
        assert any("mousedown" in c for c in cmds) and any("mouseup" in c for c in cmds)
        assert any("60" in c and "120" in c for c in cmds)  # midpoint step

    with patch("subprocess.run") as mock_run:
        res = x11.execute(Action(kind="hotkey", keys=["ctrl", "+"]), dry_run=False)
        assert res.ok
        assert "Control_L+plus" in mock_run.call_args_list[0].args[0]

    wl = WaylandBackend()
    wl._ydotool = "/usr/bin/ydotool"
    wl._wtype = "/usr/bin/wtype"
    with patch("subprocess.run") as mock_run:
        res = wl.execute(Action(kind="type", text="hello", press_enter=True), dry_run=False)
        assert res.ok
        assert any("wtype" in str(c.args[0][0]) for c in mock_run.call_args_list)

    with patch("subprocess.run") as mock_run:
        res = wl.execute(Action(kind="hotkey", keys=["ctrl", "C"]), dry_run=False)
        assert res.ok
        cmd = mock_run.call_args_list[0].args[0]
        assert cmd == ["/usr/bin/wtype", "-M", "ctrl", "-k", "c", "-m", "ctrl"]

    with patch("subprocess.run") as mock_run:
        res = wl.execute(Action(kind="click", x=50, y=60, modifiers="shift"), dry_run=False)
        assert res.ok
        cmds = [c.args[0] for c in mock_run.call_args_list]
        assert any("42:1" in c for c in cmds) and any("42:0" in c for c in cmds)

    with patch("subprocess.run") as mock_run:
        res = wl.execute(Action(kind="drag", x=0, y=0, end_x=100, end_y=200), dry_run=False)
        assert res.ok
        cmds = [c.args[0] for c in mock_run.call_args_list]
        assert any("0x40" in c for c in cmds) and any("0x80" in c for c in cmds)
        assert any("50" in c and "100" in c for c in cmds)  # midpoint step


def test_right_alt_tap_to_speak_detector_and_defaults() -> None:
    from waterdive_core.hotkeys import EVDEV_KEY_CODES, TapDetector, normalize_ptt_key, ptt_key_label

    assert Config().ptt_key == "right_alt"
    assert normalize_ptt_key("AltGr") == "right_alt"
    assert normalize_ptt_key("Right Alt") == "right_alt"
    assert normalize_ptt_key("alt_r") == "right_alt"
    assert ptt_key_label("right_alt") == "Right Alt"

    det = TapDetector(EVDEV_KEY_CODES["right_alt"], max_tap_seconds=0.65)
    # Clean solo tap triggers once on release
    assert det.handle_key(100, 1, now=1.0) is False
    assert det.handle_key(100, 0, now=1.18) is True
    # Holding Right Alt with another key (chord) must NOT trigger
    assert det.handle_key(100, 1, now=2.0) is False
    assert det.handle_key(15, 1, now=2.1) is False  # Tab
    assert det.handle_key(15, 0, now=2.15) is False
    assert det.handle_key(100, 0, now=2.2) is False
    # Holding longer than max_tap_seconds must NOT trigger
    assert det.handle_key(100, 1, now=3.0) is False
    assert det.handle_key(100, 0, now=4.0) is False


def test_ollama_and_local_providers_and_system_prompt() -> None:
    from waterdive_core.config import DEFAULT_SYSTEM_PROMPT, models_for
    from waterdive_core.providers import OllamaProvider, OpenAICompatLocalProvider, create_provider
    from waterdive_core.providers.ollama import _extract_json_object, _parse_model_turn

    # Unified system prompt clearly communicates keyboard-only vision, instant control, voice, and action-first mandate.
    for phrase in ("ALWAYS ACT, DO NOT JUST INSTRUCT", "KEYBOARD-ONLY", "Live Desktop Vision", "Instant Keyboard Control", "Right Alt"):
        assert phrase in DEFAULT_SYSTEM_PROMPT
    assert "Dry-Run/Safe mode" not in DEFAULT_SYSTEM_PROMPT
    default_cfg = Config()
    assert default_cfg.dry_run is False and default_cfg.confirm is True
    assert default_cfg.action_speed == "fast"

    assert "qwen3-vl:8b" in models_for("ollama")
    assert "gemma3:12b" in models_for("ollama")
    assert "gpt-oss:20b" in models_for("ollama")

    frame = ScreenFrame(
        data=b"fakejpg",
        mime_type="image/jpeg",
        display_width=1920,
        display_height=1080,
        sent_width=1280,
        sent_height=720,
    )

    # Strip <think>...</think> and parse fenced JSON cleanly.
    raw = '<think>Checking screen layout...</think>\n```json\n{"say": "Clicking Submit.", "done": false, "actions": [{"kind": "click", "x": 500, "y": 500, "intent": "Click Submit"}]}\n```'
    assert _extract_json_object(raw)["say"] == "Clicking Submit."
    turn = _parse_model_turn(raw, frame, provider_name="ollama")
    assert turn.text == "Clicking Submit." and not turn.done
    assert turn.actions[0].kind == "click"
    assert (turn.actions[0].x, turn.actions[0].y) == (960, 540)

    # Plain prose reply degrades gracefully to spoken finish.
    plain = _parse_model_turn("<think>Done</think> All finished!", frame, provider_name="ollama")
    assert plain.done is True and plain.actions == [] and plain.text == "All finished!"

    # Test OllamaProvider request shape and image pruning without hitting the network.
    sent_requests: list[tuple[str, dict, dict | None]] = []

    def fake_http(url, *, payload=None, headers=None, timeout=120.0):
        sent_requests.append((url, payload or {}, headers))
        if "/api/chat" in url:
            return {"message": {"content": '{"say": "Done", "done": true, "actions": []}'}}
        return {"choices": [{"message": {"content": '{"say": "Local done", "done": true, "actions": []}'}}]}

    ol_cfg = Config(provider="ollama", model="qwen3-vl:8b", api_base="http://127.0.0.1:11434")
    ol_prov = create_provider(ol_cfg)
    assert isinstance(ol_prov, OllamaProvider)
    with patch("waterdive_core.providers.ollama._http_json", side_effect=fake_http):
        t1 = ol_prov.start_task("Open settings", frame)
        assert t1.done is True and t1.text == "Done"
    assert sent_requests[0][0] == "http://127.0.0.1:11434/api/chat"
    assert sent_requests[0][1]["model"] == "qwen3-vl:8b"
    assert "YOUR POWER, PROCESSING & ABILITIES" in sent_requests[0][1]["messages"][0]["content"]
    assert "KEYBOARD-ONLY ACTION OUTPUT CONTRACT" in sent_requests[0][1]["messages"][0]["content"]

    # Test OpenAICompatLocalProvider (LM Studio / llama.cpp / vLLM) with bearer token.
    loc_cfg = Config(
        provider="local",
        model="gpt-oss-20b",
        api_base="http://127.0.0.1:1234/v1/",
        api_key="tok-123",
    )
    loc_prov = create_provider(loc_cfg)
    assert isinstance(loc_prov, OpenAICompatLocalProvider)
    with patch("waterdive_core.providers.ollama._http_json", side_effect=fake_http):
        t2 = loc_prov.start_task("Check screen", frame)
        assert t2.done is True and t2.text == "Local done"
    assert sent_requests[1][0] == "http://127.0.0.1:1234/v1/chat/completions"
    assert sent_requests[1][2] == {"Authorization": "Bearer tok-123"}
    user_parts = sent_requests[1][1]["messages"][1]["content"]
    assert user_parts[1]["type"] == "image_url"
    assert user_parts[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_game_mode_presets_and_resolution_parsing() -> None:
    from waterdive_core.config import GAME_MODE_PRESETS, parse_resolution

    assert parse_resolution("320x180") == (320, 180)
    assert parse_resolution("640X360") == (640, 360)
    assert parse_resolution("bad") is None

    c_snake = Config(game_mode="snake")
    assert (c_snake.max_image_width, c_snake.max_image_height, c_snake.jpeg_quality) == GAME_MODE_PRESETS["snake"]
    assert c_snake.history_image_keep == 1

    c_fps = Config(game_mode="fps")
    assert (c_fps.max_image_width, c_fps.max_image_height) == (640, 360)

    # CLI --game-mode sets fast speed automatically unless overridden.
    args = waterdive.build_parser().parse_args(["--game-mode", "snake", "--backend", "mock"])
    cfg = waterdive.args_to_config(args)
    assert cfg.game_mode == "snake" and cfg.action_speed == "fast"
    assert (cfg.max_image_width, cfg.max_image_height) == (320, 180)

    # Custom --resolution overrides the preset dimensions.
    args_custom = waterdive.build_parser().parse_args(["--game-mode", "game", "--resolution", "240x135"])
    cfg_custom = waterdive.args_to_config(args_custom)
    assert (cfg_custom.max_image_width, cfg_custom.max_image_height) == (240, 135)

    # Verify fast_resize backend captures at the lowered resolution.
    backend = MockBackend(max_width=320, max_height=180, jpeg_quality=45, fast_resize=True)
    frame = backend.capture()
    assert frame.sent_width <= 320 and frame.sent_height <= 180


def test_engine_uses_png_for_gemini_computer_use(tmp_path: Path) -> None:
    seen_mimes: list[str] = []

    class FakeGeminiProvider(MockProvider):
        name = "gemini"

        def start_task(self, prompt: str, frame: ScreenFrame, **kwargs):
            seen_mimes.append(frame.mime_type)
            return super().start_task(prompt, frame)

        def continue_task(self, actions_and_results, frame: ScreenFrame, *, user_steer=None):
            seen_mimes.append(frame.mime_type)
            return super().continue_task(actions_and_results, frame, user_steer=user_steer)

    cfg = Config(
        provider="gemini",
        display_backend="mock",
        tts_enabled=False,
        dry_run=True,
        game_mode="game",
        audit_log=str(tmp_path / "gemini_png.jsonl"),
        action_speed="fast",
    )
    engine = WaterDiveEngine(cfg, backend=MockBackend(max_width=480, max_height=270, fast_resize=True), provider=FakeGeminiProvider())
    try:
        engine.run("Click submit")
    finally:
        engine.close()

    assert seen_mimes and all(m == "image/png" for m in seen_mimes)


def test_game_mode_skips_confirm_and_input_bugfixes(tmp_path: Path) -> None:
    import subprocess

    # Key parsing fixes for +/- and game keys
    assert parse_key_combo("-") == ["-"]
    assert parse_key_combo("+") == ["+"]
    assert parse_key_combo("arrow_up") == ["up"]
    assert parse_key_combo("left_arrow") == ["left"]
    assert parse_key_combo("spacebar") == ["space"]

    # Game Mode skips confirmation prompts for normal keyboard/mouse & ctrl+q,
    # while still blocking destructive shell commands & ctrl+alt+delete.
    key_w = Action(kind="key", keys=["w"])
    assert classify_action_safety(key_w, always_confirm_mutating=True, game_mode=False)[0] == "require_confirmation"
    assert classify_action_safety(key_w, always_confirm_mutating=True, game_mode=True)[0] == "allowed"
    assert classify_action_safety(Action(kind="hotkey", keys=["ctrl", "q"]), game_mode=True)[0] == "allowed"
    assert classify_action_safety(Action(kind="hotkey", keys=["ctrl", "alt", "delete"]), game_mode=True)[0] == "require_confirmation"
    assert classify_action_safety(Action(kind="type", text="rm -rf /"), game_mode=True)[0] == "require_confirmation"

    # Wayland automatically falls back from wtype to ydotool on CalledProcessError.
    wl = WaylandBackend()
    wl._ydotool = "/usr/bin/ydotool"
    wl._wtype = "/usr/bin/wtype"

    calls: list[list[str]] = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        if cmd[0] == "/usr/bin/wtype":
            raise subprocess.CalledProcessError(1, cmd)
        return subprocess.CompletedProcess(cmd, 0)

    with patch("subprocess.run", side_effect=fake_run):
        res = wl.execute(Action(kind="key", keys=["space"]), dry_run=False)
        assert res.ok
        assert any(c[0] == "/usr/bin/ydotool" and "57:1" in c for c in calls)

    # key_down reads action.text fallback when action.keys is empty.
    with patch("subprocess.run") as mock_run:
        res = wl.execute(Action(kind="key_down", text="w"), dry_run=False)
        assert res.ok
        assert mock_run.call_args_list[0].args[0] == ["/usr/bin/ydotool", "key", "17:1"]


def test_cli_check_and_mock_run(capsys) -> None:
    rc = waterdive.main(["--check", "--backend", "mock"])
    assert rc == 0
    out = capsys.readouterr().out
    assert "WaterDive" in out
    assert "Gemini" in out and "Claude" in out
    assert "Ollama" in out and "Local OpenAI API" in out
    assert "Right Alt" in out

    rc_custom = waterdive.main(["--check", "--backend", "mock", "--ptt-key", "f9", "--provider", "ollama", "--base-url", "http://127.0.0.1:11434"])
    assert rc_custom == 0
    assert "F9" in capsys.readouterr().out

    rc2 = waterdive.main(["hello world", "--provider", "mock", "--backend", "mock", "--dry-run", "--no-tts", "--speed", "fast"])
    assert rc2 == 0
    out2 = capsys.readouterr().out
    assert "Mock demo completed" in out2


def test_local_url_stt_normalization_multipart_and_request() -> None:
    import json
    from waterdive_core.audio import SpeechTranscriber, _encode_multipart_audio, normalize_stt_url

    assert normalize_stt_url("http://127.0.0.1:8080") == "http://127.0.0.1:8080/v1/audio/transcriptions"
    assert normalize_stt_url("http://127.0.0.1:8080/v1") == "http://127.0.0.1:8080/v1/audio/transcriptions"
    assert normalize_stt_url("http://127.0.0.1:8080/v1/audio/transcriptions") == "http://127.0.0.1:8080/v1/audio/transcriptions"

    body, ctype = _encode_multipart_audio(b"RIFFWAVE", model="whisper-1")
    assert ctype.startswith("multipart/form-data; boundary=")
    assert b'name="model"' in body and b"whisper-1" in body and b"RIFFWAVE" in body

    captured: dict[str, object] = {}

    class _FakeResp:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self) -> bytes:
            return json.dumps({"text": "  open terminal  "}).encode("utf-8")

    def fake_urlopen(req, timeout=30.0):
        captured["url"] = req.full_url
        captured["auth"] = req.get_header("Authorization")
        captured["content_type"] = req.get_header("Content-type")
        captured["data"] = req.data
        return _FakeResp()

    st = SpeechTranscriber(engine="local", url="http://127.0.0.1:9000", model="whisper-large", api_key="secret-k")
    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        text = st.transcribe(b"RIFFFAKEWAV")

    assert text == "open terminal"
    assert captured["url"] == "http://127.0.0.1:9000/v1/audio/transcriptions"
    assert captured["auth"] == "Bearer secret-k"
    assert str(captured["content_type"]).startswith("multipart/form-data; boundary=")
    assert b"whisper-large" in bytes(captured["data"])


def test_immediate_stop_and_game_mode_unlimited_steps(tmp_path: Path) -> None:
    import threading
    import time
    from waterdive_core.providers.base import ProviderTurn

    # 1. wait action honors stop_event and returns immediately instead of sleeping full duration.
    ev = threading.Event()
    ev.set()
    t0 = time.monotonic()
    res = MockBackend().execute(Action(kind="wait", seconds=5.0), dry_run=False, stop_event=ev)
    assert (not res.ok) and "stopped" in res.message and (time.monotonic() - t0) < 0.5

    # 2. Game Mode ignores max_steps=1 and keeps stepping until turn.done.
    class MultiStepProvider(MockProvider):
        def __init__(self) -> None:
            super().__init__()
            self.calls = 0

        def start_task(self, prompt: str, frame: ScreenFrame, **kwargs):
            self.calls += 1
            return ProviderTurn(text="step 1", actions=[Action(kind="key", keys=["w"])], done=False)

        def continue_task(self, actions_and_results, frame: ScreenFrame, *, user_steer=None):
            self.calls += 1
            done = self.calls >= 3
            return ProviderTurn(text=f"step {self.calls}", actions=[Action(kind="screenshot")] if not done else [], done=done)

    logs: list[str] = []
    prov = MultiStepProvider()
    cfg = Config(
        provider="mock",
        display_backend="mock",
        tts_enabled=False,
        dry_run=True,
        game_mode="snake",
        max_steps=1,
        audit_log=str(tmp_path / "game_unlimited.jsonl"),
        action_speed="fast",
    )
    engine = WaterDiveEngine(cfg, backend=MockBackend(max_width=320, max_height=180, fast_resize=True), provider=prov, on_log=logs.append)
    try:
        engine.run("Play snake")
    finally:
        engine.close()

    assert prov.calls == 3
    assert any("steps=unlimited" in line for line in logs)

    # 3. engine.stop() halts a running game-mode loop immediately without speaking/erroring.
    class InfiniteProvider(MockProvider):
        def __init__(self, eng_ref: list[WaterDiveEngine]) -> None:
            super().__init__()
            self.calls = 0
            self.eng_ref = eng_ref

        def start_task(self, prompt: str, frame: ScreenFrame, **kwargs):
            self.calls += 1
            return ProviderTurn(text="running", actions=[Action(kind="key", keys=["d"])], done=False)

        def continue_task(self, actions_and_results, frame: ScreenFrame, *, user_steer=None):
            self.calls += 1
            if self.calls == 2:
                self.eng_ref[0].stop()
            return ProviderTurn(text="should not run after stop", actions=[Action(kind="key", keys=["d"])], done=False)

    eng_ref: list[WaterDiveEngine] = []
    inf_prov = InfiniteProvider(eng_ref)
    stop_logs: list[str] = []
    eng2 = WaterDiveEngine(cfg, backend=MockBackend(max_width=320, max_height=180, fast_resize=True), provider=inf_prov, on_log=stop_logs.append)
    eng_ref.append(eng2)
    try:
        eng2.run("Run until stop")
    finally:
        eng2.close()

    assert inf_prov.calls == 2
    assert not any("[ERROR]" in line for line in stop_logs)


def test_wayland_fast_grim_stdout_and_cached_output() -> None:
    import io
    import os
    import subprocess
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (64, 48), (10, 20, 30)).save(buf, format="PNG")
    png_bytes = buf.getvalue()

    wl = WaylandBackend()
    wl._grim = "/usr/bin/grim"
    wl._hyprctl = "/usr/bin/hyprctl"
    wl._swaymsg = None

    grim_cmds: list[list[str]] = []
    hypr_calls = 0

    def fake_check_output(cmd, **kwargs):
        nonlocal hypr_calls
        if cmd[0] == "/usr/bin/hyprctl":
            hypr_calls += 1
            return '[{"name": "DP-1", "focused": true}]'
        raise AssertionError(f"Unexpected check_output cmd: {cmd}")

    def fake_run(cmd, **kwargs):
        if cmd[0] == "/usr/bin/grim":
            grim_cmds.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, stdout=png_bytes)
        raise AssertionError(f"Unexpected run cmd: {cmd}")

    with (
        patch.dict(os.environ, {"HYPRLAND_INSTANCE_SIGNATURE": "test-sig"}, clear=False),
        patch("subprocess.check_output", side_effect=fake_check_output),
        patch("subprocess.run", side_effect=fake_run),
    ):
        wl.capture_image()
        wl.capture_image()

    assert hypr_calls == 1
    assert len(grim_cmds) == 2
    assert grim_cmds[0] == ["/usr/bin/grim", "-o", "DP-1", "-t", "png", "-l", "0", "-"]


def test_mouse_workflows_fast_delays_and_immediate_dispatch(tmp_path: Path) -> None:
    import subprocess
    from types import SimpleNamespace
    from waterdive_core.config import ACTION_SPEED_DELAYS, DEFAULT_SYSTEM_PROMPT
    from waterdive_core.providers.base import ProviderTurn
    from waterdive_core.providers.gemini import _parse_gemini_call

    # Faster post-output action delays + new auto_send_voice toggle default.
    assert ACTION_SPEED_DELAYS["fast"] <= 0.03
    assert ACTION_SPEED_DELAYS["balanced"] <= 0.15
    assert Config().auto_send_voice is True
    # System prompt teaches surveys/forms & scrolling over email content panes.
    low_prompt = DEFAULT_SYSTEM_PROMPT.lower()
    assert "survey" in low_prompt and "scroll" in low_prompt and "email" in low_prompt

    # Gemini scroll supports both magnitude_in_pixels and amount fallback.
    a1 = _parse_gemini_call(SimpleNamespace(name="scroll", arguments={"direction": "down", "magnitude_in_pixels": 500, "x": 500, "y": 500}, id="c1"), 1000, 1000)
    assert a1.kind == "scroll" and a1.amount == 5 and a1.direction == "down"
    a2 = _parse_gemini_call(SimpleNamespace(name="scroll", arguments={"direction": "up", "amount": 6, "x": 500, "y": 500}, id="c2"), 1000, 1000)
    assert a2.kind == "scroll" and a2.amount == 6 and a2.direction == "up"

    # X11 chains mousemove + click / scroll into a single xdotool invocation.
    x11 = X11Backend()
    x11._xdotool = "/usr/bin/xdotool"
    xdo_calls: list[list[str]] = []
    with patch("subprocess.run", side_effect=lambda cmd, **kw: xdo_calls.append(cmd)):
        r1 = x11.execute(Action(kind="click", x=300, y=400), dry_run=False)
        r2 = x11.execute(Action(kind="scroll", x=500, y=600, direction="down", amount=6), dry_run=False)
    assert r1.ok and r2.ok
    assert len(xdo_calls) == 2
    assert xdo_calls[0][:4] == ["/usr/bin/xdotool", "mousemove", "--sync", "300"] and "click" in xdo_calls[0]
    assert xdo_calls[1][:4] == ["/usr/bin/xdotool", "mousemove", "--sync", "500"] and "5" in xdo_calls[1]

    # Wayland updates _last_cursor and supports dotool scroll fallback with normalized mouseto coords.
    wl = WaylandBackend()
    wl._ydotool = None
    wl._dotool = "/usr/bin/dotool"
    wl._last_display_w, wl._last_display_h = 1000, 1000
    wl_inputs: list[str] = []
    with patch("subprocess.run", side_effect=lambda cmd, **kw: wl_inputs.append(kw.get("input", "")) or subprocess.CompletedProcess(cmd, 0)):
        r3 = wl.execute(Action(kind="scroll", x=250, y=350, direction="down", amount=5), dry_run=False)
    assert r3.ok
    assert wl._last_cursor == (250, 350)
    assert wl_inputs == ["mouseto 0.2500 0.3500\n", "wheel -5\n"]

    # Engine executes turn actions BEFORE emitting/speaking turn.text.
    events: list[str] = []

    class TrackingBackend(MockBackend):
        def execute(self, action, *, dry_run=True, stop_event=None):
            events.append(f"exec:{action.kind}")
            return super().execute(action, dry_run=dry_run, stop_event=stop_event)

    class OneShotProvider(MockProvider):
        def __init__(self) -> None:
            super().__init__()
            self.done = False

        def start_task(self, prompt: str, frame: ScreenFrame, **kwargs):
            return ProviderTurn(text="Pressing Tab", actions=[Action(kind="key", keys=["tab"])], done=False)

        def continue_task(self, actions_and_results, frame: ScreenFrame, *, user_steer=None):
            return ProviderTurn(text="Finished", actions=[], done=True)

    cfg = Config(provider="mock", display_backend="mock", tts_enabled=False, dry_run=True, action_speed="fast", audit_log=str(tmp_path / "order.jsonl"))
    eng = WaterDiveEngine(
        cfg,
        backend=TrackingBackend(),
        provider=OneShotProvider(),
        on_text=lambda t: events.append(f"text:{t}"),
    )
    try:
        eng.run("Move focus")
    finally:
        eng.close()

    assert events.index("exec:key") < events.index("text:Pressing Tab")


def test_empty_response_retry_warn_context_toggle_and_math_prompt(tmp_path: Path) -> None:
    from types import SimpleNamespace
    from waterdive_core.config import DEFAULT_SYSTEM_PROMPT
    from waterdive_core.providers.base import ProviderTurn
    from waterdive_core.providers.gemini import _extract_gemini_text

    # 1. System prompt includes keyboard-only math test A/B/C/D reasoning.
    low = DEFAULT_SYSTEM_PROMPT.lower()
    assert "math" in low and "a, b, c, d" in low and "tab" in low
    assert "keyboard-only" in low and "never return an empty response" in low

    # 2. Granular CLI resolution, quality, and --no-context work in & out of Game Mode.
    args = waterdive.build_parser().parse_args(["--game-mode", "fps", "--resolution", "800x450", "--quality", "72", "--no-context"])
    cfg_cli = waterdive.args_to_config(args)
    assert (cfg_cli.max_image_width, cfg_cli.max_image_height, cfg_cli.jpeg_quality) == (800, 450, 72)
    assert cfg_cli.use_context is False

    # 3. Gemini _extract_gemini_text handles interaction.outputs fallback.
    fake_inter = SimpleNamespace(steps=[], outputs=[SimpleNamespace(type="output_text", text="Answer is B")], output_text=None)
    assert _extract_gemini_text(fake_inter) == "Answer is B"

    # 4. Empty response retries once; if still empty, logs [WARN] instead of false [DONE] 1 step(s).
    class AlwaysEmptyProvider(MockProvider):
        def __init__(self) -> None:
            super().__init__()
            self.starts = 0

        def start_task(self, prompt: str, frame: ScreenFrame, **kwargs):
            self.starts += 1
            return ProviderTurn(text="", actions=[], done=True)

    emp = AlwaysEmptyProvider()
    logs: list[str] = []
    cfg_emp = Config(provider="mock", display_backend="mock", tts_enabled=False, dry_run=True, retry_empty_response=True, audit_log=str(tmp_path / "empty.jsonl"))
    eng_emp = WaterDiveEngine(cfg_emp, backend=MockBackend(), provider=emp, on_log=logs.append)
    try:
        eng_emp.run("Solve 2+2")
    finally:
        eng_emp.close()

    assert emp.starts == 2
    assert any("[RETRY]" in ln for ln in logs)
    assert any("[WARN]" in ln for ln in logs)
    assert not any("[DONE] Completed in 1 step(s)." in ln for ln in logs)

    # 5. use_context=False calls reset()+start_task() on each step instead of continue_task().
    class StatelessCheckProvider(MockProvider):
        def __init__(self) -> None:
            super().__init__()
            self.resets = 0
            self.starts = 0
            self.continues = 0

        def reset(self) -> None:
            self.resets += 1

        def start_task(self, prompt: str, frame: ScreenFrame, **kwargs):
            self.starts += 1
            if self.starts == 1:
                return ProviderTurn(text="Checking", actions=[Action(kind="screenshot")], done=False)
            return ProviderTurn(text="Selected B", actions=[], done=True)

        def continue_task(self, actions_and_results, frame: ScreenFrame, *, user_steer=None):
            self.continues += 1
            return ProviderTurn(text="Should not be called", actions=[], done=True)

    sp = StatelessCheckProvider()
    ctx_logs: list[str] = []
    cfg_ctx = Config(provider="mock", display_backend="mock", tts_enabled=False, dry_run=True, use_context=False, audit_log=str(tmp_path / "noctx.jsonl"))
    eng_ctx = WaterDiveEngine(cfg_ctx, backend=MockBackend(), provider=sp, on_log=ctx_logs.append)
    try:
        eng_ctx.run("Pick answer B")
    finally:
        eng_ctx.close()

    assert sp.starts == 2
    assert sp.continues == 0
    assert sp.resets == 1
    assert any("context=off" in ln for ln in ctx_logs)


def test_screen_click_aliases_hyprctl_ydotool_and_monitor_offset() -> None:
    import os
    import subprocess
    from types import SimpleNamespace
    from waterdive_core.providers.gemini import _parse_gemini_call

    # 1. Gemini click/move aliases normalize properly so clicks are never rejected.
    assert _parse_gemini_call(SimpleNamespace(name="click_at", arguments={"x": 500, "y": 500}, id="a1"), 1920, 1080).kind == "click"
    assert _parse_gemini_call(SimpleNamespace(name="left_click", arguments={"x": 500, "y": 500}, id="a2"), 1920, 1080).kind == "click"
    assert _parse_gemini_call(SimpleNamespace(name="hover_at", arguments={"x": 500, "y": 500}, id="a3"), 1920, 1080).kind == "move"
    assert _parse_gemini_call(SimpleNamespace(name="left_click_drag", arguments={"start_x": 0, "start_y": 0, "end_x": 500, "end_y": 500}, id="a4"), 1000, 1000).kind == "drag"

    # 2. Wayland uses exact hyprctl movecursor on Hyprland and falls back to legacy ydotool `click 1`.
    wl = WaylandBackend()
    wl._hyprctl = "/usr/bin/hyprctl"
    wl._ydotool = "/usr/bin/ydotool"
    wl._dotool = None
    cmds: list[list[str]] = []

    def fake_run(cmd, **kw):
        cmds.append(cmd)
        if cmd == ["/usr/bin/ydotool", "click", "0xC0"]:
            raise subprocess.CalledProcessError(1, cmd)
        return subprocess.CompletedProcess(cmd, 0)

    with (
        patch.dict(os.environ, {"HYPRLAND_INSTANCE_SIGNATURE": "sig"}, clear=False),
        patch("subprocess.run", side_effect=fake_run),
    ):
        res = wl.execute(Action(kind="click", x=640, y=360), dry_run=False)
    assert res.ok
    assert ["/usr/bin/hyprctl", "dispatch", "movecursor", "640", "360"] in cmds
    assert ["/usr/bin/ydotool", "click", "0xC0"] in cmds
    assert ["/usr/bin/ydotool", "click", "1"] in cmds

    # 3. X11 applies multi-monitor (left, top) offset when clicking.
    x11 = X11Backend()
    x11._xdotool = "/usr/bin/xdotool"
    x11._monitor_offset = (1920, 0)
    xdo_cmds: list[list[str]] = []
    with patch("subprocess.run", side_effect=lambda cmd, **kw: xdo_cmds.append(cmd)):
        xr = x11.execute(Action(kind="click", x=100, y=200), dry_run=False)
    assert xr.ok
    assert xdo_cmds[0][:5] == ["/usr/bin/xdotool", "mousemove", "--sync", "2020", "200"]


def test_gemini_dict_responses_and_direct_audio_retry(tmp_path: Path) -> None:
    from waterdive_core.providers.base import ProviderTurn
    from waterdive_core.providers.gemini import GeminiProvider, _extract_gemini_text

    # 1. Dict-shaped Gemini interaction steps & outputs parse cleanly.
    inter_dict = {
        "id": "ix-99",
        "steps": [
            {"type": "model_output", "content": [{"type": "text", "text": "Clicking A"}]},
            {"type": "function_call", "function_call": {"name": "click_at", "id": "fc-1", "arguments": {"x": 500, "y": 500}}},
        ],
    }
    assert _extract_gemini_text(inter_dict) == "Clicking A"
    prov = GeminiProvider(model="gemini-helium", system_prompt="test")
    prov._use_builtin_cu = True
    turn = prov._process_interaction(inter_dict, 1000, 1000)
    assert turn.text == "Clicking A"
    assert len(turn.actions) == 1 and turn.actions[0].kind == "click"
    assert (turn.actions[0].x, turn.actions[0].y) == (500, 500)

    # 2. Direct-audio retry preserves audio_bytes & emits visible warning text if still empty.
    seen_audio: list[bytes | None] = []
    texts: list[str] = []

    class AudioRetryProvider(MockProvider):
        name = "gemini"

        def __init__(self) -> None:
            super().__init__()
            self.calls = 0

        def start_task(self, prompt: str, frame: ScreenFrame, *, audio_bytes=None, audio_mime="audio/wav"):
            self.calls += 1
            seen_audio.append(audio_bytes)
            return ProviderTurn(text="", actions=[], done=True)

    ap = AudioRetryProvider()
    cfg = Config(provider="gemini", display_backend="mock", tts_enabled=False, dry_run=True, retry_empty_response=True, audit_log=str(tmp_path / "audio_retry.jsonl"))
    eng = WaterDiveEngine(cfg, backend=MockBackend(), provider=ap, on_text=texts.append)
    try:
        eng.run("", audio_bytes=b"RIFFWAV", audio_mime="audio/wav")
    finally:
        eng.close()

    assert ap.calls == 2
    assert seen_audio == [b"RIFFWAV", b"RIFFWAV"]
    assert texts and "no text or actions" in texts[0]


def test_gemini_31_flash_lite_ollama_thinking_and_wayland_scale() -> None:
    import os
    import subprocess
    from waterdive_core.config import ACTION_SPEED_DELAYS, GEMINI_MODELS
    from waterdive_core.providers.gemini import GeminiProvider, _supports_builtin_computer_use
    from waterdive_core.providers.ollama import OllamaProvider

    # 1. Keyboard-only mode uses zero delay for fast speed and skips built-in mouse computer_use tool for all Gemini models.
    assert ACTION_SPEED_DELAYS["fast"] == 0.0
    assert "gemini-3.1-flash-lite" in GEMINI_MODELS
    assert _supports_builtin_computer_use("gemini-3.1-flash-lite") is False
    assert _supports_builtin_computer_use("gemini-3.5-flash-lite") is False

    prov = GeminiProvider(model="gemini-3.1-flash-lite", system_prompt="sys")
    assert prov._use_builtin_cu is False
    assert prov._tools() == []

    # Fake client that rejects built-in tool on first call, then accepts JSON action mode.
    sent_calls: list[dict] = []

    class _FakeInteractions:
        def create(self, **kwargs):
            sent_calls.append(kwargs)
            if "tools" in kwargs:
                raise RuntimeError("Error code: 400 - {'error': {'message': 'Computer Use is not enabled for models/custom-lite'}}")
            return {"id": "ix-fb", "output_text": '{"say": "Pressing Enter", "actions": [{"kind": "key", "keys": ["enter"]}], "done": false}'}

    class _FakeClient:
        interactions = _FakeInteractions()

    prov2 = GeminiProvider(model="custom-lite", system_prompt="sys")
    prov2._use_builtin_cu = True
    prov2._client = _FakeClient()
    frame = ScreenFrame(data=b"img", mime_type="image/jpeg", display_width=1000, display_height=1000, sent_width=1000, sent_height=1000)
    t = prov2.start_task("Solve math", frame)
    assert prov2._use_builtin_cu is False
    assert len(sent_calls) == 2 and "tools" not in sent_calls[1]
    assert len(t.actions) == 1 and t.actions[0].kind == "key" and t.actions[0].keys == ["enter"]

    # 2. Ollama qwen3.5:4b extracts JSON from `thinking` when `content` is empty.
    ol = OllamaProvider(model="qwen3.5:4b", system_prompt="sys")
    fake_ollama_resp = {"message": {"content": "", "thinking": '{"say": "Done", "actions": [{"kind": "click", "x": 200, "y": 300}], "done": false}'}}
    with patch("waterdive_core.providers.ollama._http_json", return_value=fake_ollama_resp):
        ot = ol.start_task("Click it", frame)
    assert len(ot.actions) == 1 and (ot.actions[0].x, ot.actions[0].y) == (200, 300)

    # 3. Wayland converts HiDPI capture pixels to logical coords for hyprctl and supports WATERDIVE_YDOTOOL_ABS_MAX.
    wl = WaylandBackend()
    wl._hyprctl = "/usr/bin/hyprctl"
    wl._swaymsg = None
    wl._dotool = None
    wl._ydotool = "/usr/bin/ydotool"
    wl._output_origin = (1920, 0)
    wl._output_scale = 2.0
    wl._last_display_w, wl._last_display_h = 2000, 1000
    cmds: list[list[str]] = []
    with (
        patch.dict(os.environ, {"HYPRLAND_INSTANCE_SIGNATURE": "sig"}, clear=False),
        patch("subprocess.run", side_effect=lambda cmd, **kw: cmds.append(cmd) or subprocess.CompletedProcess(cmd, 0)),
    ):
        wl._move_abs(1000, 500)
    assert cmds[0] == ["/usr/bin/hyprctl", "dispatch", "movecursor", "2420", "250"]

    cmds.clear()
    wl._output_origin = (0, 0)
    wl._output_scale = 1.0
    with (
        patch.dict(os.environ, {"WATERDIVE_YDOTOOL_ABS_MAX": "32767"}, clear=False),
        patch("subprocess.run", side_effect=lambda cmd, **kw: cmds.append(cmd) or subprocess.CompletedProcess(cmd, 0)),
    ):
        wl._hyprctl = None
        wl._move_abs(1000, 500)
    assert cmds[0][:4] == ["/usr/bin/ydotool", "mousemove", "--absolute", "-x"]
    assert cmds[0][4] == "16384" and cmds[0][6] == "16384"






