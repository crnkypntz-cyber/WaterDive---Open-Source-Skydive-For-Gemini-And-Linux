"""Google Gemini Computer Use provider (`google-genai` Interactions API)."""

from __future__ import annotations

import json
import os
from typing import Any

from ..actions import Action, denormalize_coord, parse_key_combo
from ..backends.base import ActionResult, ScreenFrame
from .base import AIProvider, ProviderTurn
from .ollama import _JSON_ACTION_CONTRACT, _format_results_text, _parse_model_turn

# Gemini models that do not have Google's built-in `computer_use` tool enabled
# automatically run via WaterDive's JSON action contract instead.
_NON_BUILTIN_CU_MODELS: tuple[str, ...] = (
    "gemini-3.1-flash-lite",
    "gemini-2.0-flash",
)


def _supports_builtin_computer_use(model: str) -> bool:
    low = (model or "").strip().lower()
    return not any(low.startswith(prefix) for prefix in _NON_BUILTIN_CU_MODELS)


def _normalize_safety(raw: Any) -> tuple[str, str]:
    """Extract (decision, reason) from Gemini's optional safety_decision field."""
    if not raw:
        return "allowed", ""
    if isinstance(raw, dict):
        decision = str(raw.get("decision") or raw.get("status") or "allowed").lower()
        reason = str(raw.get("explanation") or raw.get("reason") or "")
    else:
        decision = str(getattr(raw, "decision", None) or getattr(raw, "status", None) or "allowed").lower()
        reason = str(getattr(raw, "explanation", None) or getattr(raw, "reason", None) or "")
    if "block" in decision:
        return "blocked", reason
    if "confirm" in decision or "require" in decision:
        return "require_confirmation", reason
    return "allowed", reason


def _parse_gemini_call(step: Any, display_w: int, display_h: int) -> Action:
    """Map a Gemini `computer_use` function_call step into a unified Action."""
    nested = step.get("function_call") if isinstance(step, dict) else getattr(step, "function_call", None)
    target = nested if nested is not None else step
    if isinstance(target, dict):
        fname = str(target.get("name") or "")
        call_id = str(target.get("id") or (step.get("id") if isinstance(step, dict) else getattr(step, "id", "")) or "")
        args = target.get("arguments") or target.get("args") or {}
    else:
        fname = str(getattr(target, "name", "") or "")
        call_id = str(getattr(target, "id", "") or getattr(step, "id", "") or "")
        args = getattr(target, "arguments", None) or getattr(target, "args", None) or {}
    if not isinstance(args, dict):
        try:
            args = dict(args)
        except Exception:
            args = {}

    intent = str(args.get("intent") or "")
    safety_decision, safety_reason = _normalize_safety(args.get("safety_decision"))

    x = denormalize_coord(args["x"], display_w, 1000) if "x" in args and args["x"] is not None else None
    y = denormalize_coord(args["y"], display_h, 1000) if "y" in args and args["y"] is not None else None

    base_kwargs: dict[str, Any] = {
        "x": x,
        "y": y,
        "intent": intent,
        "safety_decision": safety_decision,
        "safety_reason": safety_reason,
        "source_provider": "gemini",
        "source_tool_name": fname,
        "call_id": call_id,
    }

    alias_map = {
        "click_at": "click",
        "left_click": "click",
        "hover_at": "move",
        "move_cursor": "move",
        "mouse_move": "move",
        "left_click_drag": "drag_and_drop",
    }
    norm_fname = alias_map.get(fname, fname)
    if norm_fname in {"click", "double_click", "triple_click", "middle_click", "right_click", "mouse_down", "mouse_up", "move"}:
        return Action(kind=norm_fname, **base_kwargs)
    if norm_fname == "drag_and_drop":
        sx = denormalize_coord(args.get("start_x", 0), display_w, 1000)
        sy = denormalize_coord(args.get("start_y", 0), display_h, 1000)
        ex = denormalize_coord(args.get("end_x", 0), display_w, 1000)
        ey = denormalize_coord(args.get("end_y", 0), display_h, 1000)
        base_kwargs["x"] = sx
        base_kwargs["y"] = sy
        return Action(kind="drag", end_x=ex, end_y=ey, **base_kwargs)
    if fname == "type":
        return Action(
            kind="type",
            text=str(args.get("text", "")),
            press_enter=bool(args.get("press_enter", False)),
            **base_kwargs,
        )
    if fname in {"press_key", "key_down", "key_up"}:
        kind = "key" if fname == "press_key" else fname
        return Action(kind=kind, keys=parse_key_combo(str(args.get("key", ""))), **base_kwargs)
    if fname == "hotkey":
        raw_keys = args.get("keys") or []
        return Action(kind="hotkey", keys=parse_key_combo(raw_keys), **base_kwargs)
    if fname == "scroll":
        raw_mag = args.get("magnitude_in_pixels")
        if raw_mag is None:
            raw_mag = args.get("magnitude")
        if raw_mag is None:
            raw_amt = args.get("amount")
            notches = max(1, min(20, int(raw_amt))) if raw_amt is not None else 3
        else:
            mag = int(raw_mag or 300)
            # Convert pixel magnitude into wheel notches (bounded 1..20)
            notches = max(1, min(20, int(round(mag / 100))))
        return Action(
            kind="scroll",
            direction=str(args.get("direction", "down")).lower(),
            amount=notches,
            **base_kwargs,
        )
    if fname == "wait":
        return Action(kind="wait", seconds=float(args.get("seconds", 1.0)), **base_kwargs)
    if fname == "take_screenshot":
        return Action(kind="screenshot", **base_kwargs)
    return Action(kind=fname or "unknown", **base_kwargs)


def _field(obj: Any, name: str, default: Any = None) -> Any:
    """Read a field from either an SDK object or a plain dict."""
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _extract_gemini_text(interaction: Any) -> str:
    parts: list[str] = []
    for step in _field(interaction, "steps") or []:
        stype = _field(step, "type")
        if stype in {"model_output", "message", "text"}:
            content = _field(step, "content")
            if isinstance(content, str) and content.strip():
                parts.append(content.strip())
            else:
                for block in content or []:
                    if isinstance(block, str) and block.strip():
                        parts.append(block.strip())
                        continue
                    btext = _field(block, "text")
                    if btext and _field(block, "type", "text") in {"text", "output_text"}:
                        parts.append(str(btext).strip())
            if not parts and _field(step, "text"):
                parts.append(str(_field(step, "text")).strip())
    if not parts:
        for out in _field(interaction, "outputs") or []:
            if isinstance(out, str) and out.strip():
                parts.append(out.strip())
            elif _field(out, "type") in {"text", "output_text"} and _field(out, "text"):
                parts.append(str(_field(out, "text")).strip())
    if not parts and _field(interaction, "output_text"):
        parts.append(str(_field(interaction, "output_text")).strip())
    return "\n".join(p for p in parts if p).strip()


class GeminiProvider(AIProvider):
    """Gemini desktop computer-use provider using the Interactions API (`google-genai>=2.7.0`)."""

    name = "gemini"

    def __init__(
        self,
        *,
        model: str = "gemini-helium",
        system_prompt: str,
        max_tokens: int = 1024,
        history_image_keep: int = 3,
        enable_prompt_injection_detection: bool = True,
    ) -> None:
        super().__init__(
            model=model,
            system_prompt=system_prompt,
            max_tokens=max_tokens,
            history_image_keep=history_image_keep,
        )
        self.enable_prompt_injection_detection = enable_prompt_injection_detection
        self._client: Any = None
        self._last_interaction_id: str | None = None
        self._use_builtin_cu: bool = _supports_builtin_computer_use(model)

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not os.environ.get("GEMINI_API_KEY") and not os.environ.get("GOOGLE_API_KEY"):
            raise RuntimeError(
                "GEMINI_API_KEY is not set. Export GEMINI_API_KEY or add it to your .env file."
            )
        try:
            from google import genai
        except ImportError as exc:
            raise RuntimeError(
                "Gemini SDK not installed. Run: pip install 'google-genai>=2.7.0'"
            ) from exc
        self._client = genai.Client()
        return self._client

    def _tools(self) -> list[dict[str, Any]]:
        if not self._use_builtin_cu:
            return []
        return [
            {
                "type": "computer_use",
                "environment": "desktop",
                "enable_prompt_injection_detection": self.enable_prompt_injection_detection,
            }
        ]

    def reset(self) -> None:
        self._last_interaction_id = None

    def _build_start_text(self, prompt: str, *, has_audio: bool) -> str:
        prompt_text = f"{self.system_prompt}\n\n"
        if not self._use_builtin_cu:
            prompt_text += f"{_JSON_ACTION_CONTRACT}\n\n"
        if has_audio:
            prompt_text += (
                "The user spoke their request in the attached audio clip. "
                "Listen carefully and IMMEDIATELY execute the request yourself using mouse and keyboard actions. "
                "Do not reply with instructions telling the user what to do."
            )
            if prompt.strip():
                prompt_text += f"\nOptional text note: {prompt.strip()}"
        else:
            prompt_text += (
                f"User request: {prompt}\n"
                "IMMEDIATELY execute this request yourself using mouse and keyboard actions. "
                "Do not reply with instructions telling the user what to do."
            )
        return prompt_text

    def start_task(
        self,
        prompt: str,
        frame: ScreenFrame,
        *,
        audio_bytes: bytes | None = None,
        audio_mime: str = "audio/wav",
    ) -> ProviderTurn:
        import base64

        self.reset()
        client = self._get_client()

        def _make_inputs() -> list[dict[str, Any]]:
            parts: list[dict[str, Any]] = [{"type": "text", "text": self._build_start_text(prompt, has_audio=bool(audio_bytes))}]
            if audio_bytes:
                parts.append(
                    {
                        "type": "audio",
                        "data": base64.b64encode(audio_bytes).decode("ascii"),
                        "mime_type": audio_mime,
                    }
                )
            parts.append({"type": "image", "data": frame.base64_data, "mime_type": frame.mime_type})
            return parts

        create_kwargs: dict[str, Any] = {"model": self.model, "input": _make_inputs()}
        if self._use_builtin_cu:
            create_kwargs["tools"] = self._tools()

        try:
            interaction = client.interactions.create(**create_kwargs)
        except Exception as exc:
            if self._use_builtin_cu and "computer use is not enabled" in str(exc).lower():
                # Automatically fall back to JSON action mode for non-computer-use Gemini models.
                self._use_builtin_cu = False
                interaction = client.interactions.create(model=self.model, input=_make_inputs())
            else:
                raise
        return self._process_interaction(interaction, frame)

    def continue_task(
        self,
        actions_and_results: list[tuple[Action, ActionResult]],
        frame: ScreenFrame,
        *,
        user_steer: str | None = None,
    ) -> ProviderTurn:
        client = self._get_client()
        if not self._use_builtin_cu:
            payload: list[dict[str, Any]] = [
                {"type": "text", "text": _format_results_text(actions_and_results, user_steer)},
                {"type": "image", "data": frame.base64_data, "mime_type": frame.mime_type},
            ]
            kwargs: dict[str, Any] = {"model": self.model, "input": payload}
            if self._last_interaction_id:
                kwargs["previous_interaction_id"] = self._last_interaction_id
            interaction = client.interactions.create(**kwargs)
            return self._process_interaction(interaction, frame)

        payload = []
        for idx, (action, result) in enumerate(actions_and_results):
            status_obj: dict[str, Any] = {"ok": result.ok, "message": result.message}
            if result.is_error:
                status_obj["error"] = result.message
            if result.cursor_pos is not None:
                status_obj["cursor_pos"] = list(result.cursor_pos)

            result_blocks: list[dict[str, Any]] = [
                {"type": "text", "text": json.dumps(status_obj, ensure_ascii=False)}
            ]
            # Attach the fresh screenshot on the last result of the turn (saves tokens on multi-call turns).
            if idx == len(actions_and_results) - 1:
                result_blocks.append(
                    {"type": "image", "data": frame.base64_data, "mime_type": frame.mime_type}
                )
            payload.append(
                {
                    "type": "function_result",
                    "name": action.source_tool_name or action.kind,
                    "call_id": action.call_id,
                    "result": result_blocks,
                }
            )

        if user_steer:
            payload.append({"type": "text", "text": f"User update while running: {user_steer}"})

        kwargs = {
            "model": self.model,
            "input": payload,
            "tools": self._tools(),
        }
        if self._last_interaction_id:
            kwargs["previous_interaction_id"] = self._last_interaction_id

        interaction = client.interactions.create(**kwargs)
        return self._process_interaction(interaction, frame)

    def _process_interaction(self, interaction: Any, frame: ScreenFrame | int, display_h: int | None = None) -> ProviderTurn:
        self._last_interaction_id = _field(interaction, "id")
        if isinstance(frame, ScreenFrame):
            dw, dh = frame.display_width, frame.display_height
            frame_obj: ScreenFrame | None = frame
        else:
            dw, dh = int(frame), int(display_h or 1080)
            frame_obj = None
        text = _extract_gemini_text(interaction)
        if not self._use_builtin_cu:
            if frame_obj is None:
                frame_obj = ScreenFrame(data=b"", mime_type="image/png", display_width=dw, display_height=dh, sent_width=dw, sent_height=dh)
            return _parse_model_turn(text, frame_obj, provider_name=self.name)
        actions: list[Action] = []
        for step in _field(interaction, "steps") or []:
            if _field(step, "type") == "function_call":
                actions.append(_parse_gemini_call(step, dw, dh))
        if not actions:
            for out in _field(interaction, "outputs") or []:
                if _field(out, "type") == "function_call":
                    actions.append(_parse_gemini_call(out, dw, dh))
        return ProviderTurn(text=text, actions=actions, done=(len(actions) == 0))
