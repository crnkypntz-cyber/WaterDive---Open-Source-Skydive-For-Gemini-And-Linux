"""Anthropic Claude Computer Use provider (`computer_toolset_20260801`, SDK 2.0+ / API 2026-10-21)."""

from __future__ import annotations

import os
from typing import Any

from ..actions import Action, parse_key_combo, scale_coord
from ..backends.base import ActionResult, ScreenFrame
from .base import AIProvider, ProviderTurn

_TOOLSET_NAME = "computer"
_TOOLSET_TYPE = "computer_toolset_20260801"
_HALT_TEXT = "Stopped before running because an earlier action in this batch failed."


def _parse_claude_call(block: Any, frame: ScreenFrame) -> Action:
    """Map a Claude `computer_toolset_20260801` tool_use block into a unified Action.

    Per Anthropic docs, every coordinate Claude emits is in the pixel space of the full
    screenshot we sent (NOT the display resolution, and NOT a zoom crop).
    """
    member = str(getattr(block, "name", "") or "")
    call_id = str(getattr(block, "id", "") or "")
    raw_input = getattr(block, "input", None) or {}
    if not isinstance(raw_input, dict):
        try:
            raw_input = dict(raw_input)
        except Exception:
            raw_input = {}

    sw, sh = frame.sent_width, frame.sent_height
    dw, dh = frame.display_width, frame.display_height

    def _map_pt(pt: Any) -> tuple[int, int]:
        return (scale_coord(pt[0], sw, dw), scale_coord(pt[1], sh, dh))

    x: int | None = None
    y: int | None = None
    if "coordinate" in raw_input and raw_input["coordinate"]:
        x, y = _map_pt(raw_input["coordinate"])

    base_kwargs: dict[str, Any] = {
        "source_provider": "claude",
        "source_tool_name": member,
        "call_id": call_id,
    }

    if member == "screenshot":
        return Action(kind="screenshot", **base_kwargs)
    if member == "cursor_position":
        return Action(kind="cursor_position", **base_kwargs)
    if member == "zoom":
        reg = raw_input.get("region")
        if isinstance(reg, (list, tuple)) and len(reg) == 4:
            x0, y0 = _map_pt((reg[0], reg[1]))
            x1, y1 = _map_pt((reg[2], reg[3]))
            return Action(kind="zoom", region=(x0, y0, x1, y1), **base_kwargs)
        return Action(kind="zoom", **base_kwargs)
    if member in {"left_click", "right_click", "middle_click", "double_click", "triple_click"}:
        kind = "click" if member == "left_click" else member
        return Action(kind=kind, x=x, y=y, modifiers=raw_input.get("text") or None, **base_kwargs)
    if member == "mouse_move":
        return Action(kind="move", x=x, y=y, **base_kwargs)
    if member == "left_mouse_down":
        return Action(kind="mouse_down", x=x, y=y, **base_kwargs)
    if member == "left_mouse_up":
        return Action(kind="mouse_up", x=x, y=y, **base_kwargs)
    if member == "left_click_drag":
        start = raw_input.get("start_coordinate")
        end = raw_input.get("coordinate")
        sx, sy = _map_pt(start) if start else (None, None)
        ex, ey = _map_pt(end) if end else (None, None)
        return Action(
            kind="drag",
            x=sx,
            y=sy,
            end_x=ex,
            end_y=ey,
            modifiers=raw_input.get("text") or None,
            **base_kwargs,
        )
    if member == "scroll":
        return Action(
            kind="scroll",
            x=x,
            y=y,
            direction=str(raw_input.get("scroll_direction", "down")).lower(),
            amount=int(raw_input.get("scroll_amount", 3) or 3),
            **base_kwargs,
        )
    if member == "type":
        return Action(kind="type", text=str(raw_input.get("text", "")), **base_kwargs)
    if member == "key":
        return Action(
            kind="key",
            keys=parse_key_combo(str(raw_input.get("text", ""))),
            repeat=max(1, min(100, int(raw_input.get("repeat", 1) or 1))),
            **base_kwargs,
        )
    if member == "hold_key":
        return Action(
            kind="hold_key",
            keys=parse_key_combo(str(raw_input.get("text", ""))),
            seconds=max(0.05, min(30.0, float(raw_input.get("duration", 1.0) or 1.0))),
            **base_kwargs,
        )
    if member == "wait":
        return Action(kind="wait", seconds=max(0.05, min(30.0, float(raw_input.get("duration", 1.0) or 1.0))), **base_kwargs)
    return Action(kind=member or "unknown", x=x, y=y, **base_kwargs)


def _content_blocks_to_dicts(content: list[Any]) -> list[dict[str, Any]]:
    """Convert SDK response blocks into plain dicts for clean history management & pruning."""
    out: list[dict[str, Any]] = []
    for block in content:
        if isinstance(block, dict):
            out.append(block)
            continue
        btype = getattr(block, "type", None)
        if btype == "text":
            out.append({"type": "text", "text": getattr(block, "text", "")})
        elif btype == "tool_use":
            item: dict[str, Any] = {
                "type": "tool_use",
                "id": getattr(block, "id", ""),
                "name": getattr(block, "name", ""),
                "input": dict(getattr(block, "input", None) or {}),
            }
            ts_name = getattr(block, "toolset_name", None)
            if ts_name:
                item["toolset_name"] = ts_name
            out.append(item)
        elif btype == "thinking":
            # Preserve thinking blocks only if signature present, matching API contract.
            sig = getattr(block, "signature", None)
            if sig:
                out.append({"type": "thinking", "thinking": getattr(block, "thinking", ""), "signature": sig})
    return out


class ClaudeProvider(AIProvider):
    """Claude desktop computer-use provider using `computer_toolset_20260801`.

    Note: API version `2026-10-21` (Anthropic Python SDK 2.0+) removed `temperature`,
    `top_p`, and `top_k` — we intentionally omit them here.
    """

    name = "claude"

    def __init__(
        self,
        *,
        model: str = "claude-sonnet-5-6",
        system_prompt: str,
        max_tokens: int = 1024,
        history_image_keep: int = 3,
    ) -> None:
        super().__init__(
            model=model,
            system_prompt=system_prompt,
            max_tokens=max_tokens,
            history_image_keep=history_image_keep,
        )
        self._client: Any = None
        self._messages: list[dict[str, Any]] = []

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not set. Export ANTHROPIC_API_KEY or add it to your .env file."
            )
        try:
            import anthropic
        except ImportError as exc:
            raise RuntimeError(
                "Anthropic SDK not installed. Run: pip install 'anthropic>=2.0.0'"
            ) from exc
        self._client = anthropic.Anthropic()
        return self._client

    def reset(self) -> None:
        self._messages = []

    def _prune_old_images(self) -> None:
        """Keep only the most recent `history_image_keep` image blocks to stay lightweight and cheap."""
        image_refs: list[tuple[list[dict[str, Any]], int]] = []
        for msg in self._messages:
            if msg.get("role") != "user":
                continue
            content = msg.get("content")
            if not isinstance(content, list):
                continue
            for i, block in enumerate(content):
                if block.get("type") == "image":
                    image_refs.append((content, i))
                elif block.get("type") == "tool_result" and isinstance(block.get("content"), list):
                    inner = block["content"]
                    for j, sub in enumerate(inner):
                        if sub.get("type") == "image":
                            image_refs.append((inner, j))
        excess = len(image_refs) - self.history_image_keep
        if excess <= 0:
            return
        for container, idx in image_refs[:excess]:
            container[idx] = {"type": "text", "text": "[older screenshot omitted to save tokens]"}

    def _call_api(self, frame: ScreenFrame) -> ProviderTurn:
        self._prune_old_images()
        client = self._get_client()
        response = client.messages.create(
            model=self.model,
            max_tokens=self.max_tokens,
            system=self.system_prompt,
            tools=[{"type": _TOOLSET_TYPE}],
            messages=self._messages,
        )

        blocks = getattr(response, "content", None) or []
        self._messages.append({"role": "assistant", "content": _content_blocks_to_dicts(blocks)})

        texts: list[str] = []
        actions: list[Action] = []
        for block in blocks:
            btype = getattr(block, "type", None)
            if btype == "text":
                t = str(getattr(block, "text", "")).strip()
                if t:
                    texts.append(t)
            elif btype == "tool_use":
                ts_name = getattr(block, "toolset_name", None)
                if ts_name == _TOOLSET_NAME or ts_name is None:
                    actions.append(_parse_claude_call(block, frame))

        text_out = "\n".join(texts).strip()
        if text_out and actions:
            # Give the first action Claude's spoken narration as its intent for overlay/TTS.
            actions[0].intent = text_out
        done = (len(actions) == 0) or (getattr(response, "stop_reason", "") == "end_turn" and not actions)
        return ProviderTurn(text=text_out, actions=actions, done=done)

    def start_task(self, prompt: str, frame: ScreenFrame) -> ProviderTurn:
        self.reset()
        self._messages.append(
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": frame.mime_type,
                            "data": frame.base64_data,
                        },
                    },
                    {"type": "text", "text": prompt},
                ],
            }
        )
        return self._call_api(frame)

    def continue_task(
        self,
        actions_and_results: list[tuple[Action, ActionResult]],
        frame: ScreenFrame,
        *,
        user_steer: str | None = None,
    ) -> ProviderTurn:
        results_content: list[dict[str, Any]] = []
        failed_earlier = False
        needs_trailing_screenshot = True

        for action, result in actions_and_results:
            entry: dict[str, Any] = {
                "type": "tool_result",
                "tool_use_id": action.call_id,
                "toolset_name": _TOOLSET_NAME,
            }
            if failed_earlier:
                entry["is_error"] = True
                entry["content"] = _HALT_TEXT
                results_content.append(entry)
                continue

            if not result.ok or result.is_error:
                failed_earlier = True
                entry["is_error"] = True
                entry["content"] = result.message or "action failed"
                results_content.append(entry)
                continue

            if action.kind in {"screenshot", "zoom"} and result.frame is not None:
                needs_trailing_screenshot = False
                entry["content"] = [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": result.frame.mime_type,
                            "data": result.frame.base64_data,
                        },
                    }
                ]
            elif action.kind == "cursor_position" and result.cursor_pos is not None:
                # Convert display pixels back to screenshot pixel space.
                sx = scale_coord(result.cursor_pos[0], frame.display_width, frame.sent_width)
                sy = scale_coord(result.cursor_pos[1], frame.display_height, frame.sent_height)
                entry["content"] = f"({sx}, {sy})"
            else:
                entry["content"] = result.message or "ok"

            results_content.append(entry)

        # Keep Claude oriented after action batches that didn't explicitly end with screenshot/zoom.
        if needs_trailing_screenshot and not failed_earlier:
            results_content.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": frame.mime_type,
                        "data": frame.base64_data,
                    },
                }
            )

        if user_steer:
            results_content.append({"type": "text", "text": f"User update: {user_steer}"})

        self._messages.append({"role": "user", "content": results_content})
        return self._call_api(frame)
