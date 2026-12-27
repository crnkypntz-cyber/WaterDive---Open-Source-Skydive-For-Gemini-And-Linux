"""Dependency-free Ollama & OpenAI-compatible Local AI providers (Qwen, Gemma, gpt-oss, etc.).

Uses only Python's standard library (`urllib.request`, `json`, `re`) so local AI support
adds zero extra package weight.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any

from ..actions import Action, denormalize_coord, parse_key_combo
from ..backends.base import ActionResult, ScreenFrame
from ..config import DEFAULT_LOCAL_BASE_URL, DEFAULT_OLLAMA_HOST
from .base import AIProvider, ProviderTurn

_JSON_ACTION_CONTRACT = """
LOCAL AI ACTION OUTPUT CONTRACT (respond with ONE valid JSON object per turn, no extra text):
{
  "say": "Short, natural spoken sentence explaining what you are doing or your final answer.",
  "done": false,
  "actions": [
    {"kind": "click", "x": 500, "y": 500, "intent": "Click the Submit button"}
  ]
}

Coordinates:
- Always use NORMALIZED coordinates in the range 0..999 (x=0 left, x=999 right, y=0 top, y=999 bottom).
- WaterDive automatically scales them to the user's real monitor resolution.

Supported action objects inside "actions":
- {"kind": "click"|"double_click"|"triple_click"|"right_click"|"middle_click"|"move", "x": 0-999, "y": 0-999, "modifiers": "optional shift|ctrl|alt|super", "intent": "..."}
- {"kind": "drag", "x": 0-999, "y": 0-999, "end_x": 0-999, "end_y": 0-999, "intent": "..."}
- {"kind": "type", "text": "hello", "press_enter": false, "x": optional, "y": optional, "intent": "..."}
- {"kind": "key"|"hotkey", "keys": ["ctrl", "c"], "repeat": 1, "intent": "..."}
- {"kind": "scroll", "direction": "up"|"down"|"left"|"right", "amount": 3, "x": optional, "y": optional, "intent": "..."}
- {"kind": "wait", "seconds": 1.0, "intent": "..."}
- {"kind": "screenshot", "intent": "Inspect updated screen"}

When the task is complete (or needs the user's help), return:
{"say": "Concise spoken summary.", "done": true, "actions": []}
""".strip()

_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)


def _strip_thinking(text: str) -> str:
    """Strip <think>...</think> blocks emitted by reasoning models like Qwen or gpt-oss."""
    return _THINK_RE.sub("", text or "").strip()


def _extract_json_object(raw_text: str) -> dict[str, Any] | None:
    """Extract the first valid JSON object from raw model output (handles fences & prose)."""
    cleaned = _strip_thinking(raw_text)
    if not cleaned:
        return None

    # 1. Direct JSON parse
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except Exception:
        pass

    # 2. Markdown code fence
    for match in _FENCE_RE.finditer(cleaned):
        try:
            obj = json.loads(match.group(1))
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue

    # 3. Balanced brace scan from the last/first JSON object candidate
    decoder = json.JSONDecoder()
    for idx, ch in enumerate(cleaned):
        if ch != "{":
            continue
        try:
            obj, _end = decoder.raw_decode(cleaned[idx:])
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue
    return None


def _parse_local_action(
    raw: dict[str, Any],
    display_w: int,
    display_h: int,
    *,
    provider_name: str,
    idx: int,
) -> Action:
    """Convert a JSON action dict into a unified WaterDive Action."""
    kind = str(raw.get("kind") or raw.get("action") or "unknown").strip().lower()
    alias_map = {
        "left_click": "click",
        "drag_and_drop": "drag",
        "left_click_drag": "drag",
        "press_key": "key",
        "mouse_move": "move",
        "take_screenshot": "screenshot",
    }
    kind = alias_map.get(kind, kind)

    def _opt_coord(key: str, extent: int) -> int | None:
        if key not in raw or raw[key] is None:
            return None
        return denormalize_coord(raw[key], extent, 1000)

    x = _opt_coord("x", display_w)
    y = _opt_coord("y", display_h)
    end_x = _opt_coord("end_x", display_w)
    end_y = _opt_coord("end_y", display_h)

    raw_keys = raw.get("keys")
    if isinstance(raw_keys, str):
        keys = parse_key_combo(raw_keys)
    elif isinstance(raw_keys, list):
        keys = parse_key_combo(raw_keys)
    elif raw.get("key"):
        keys = parse_key_combo(str(raw["key"]))
    else:
        keys = []

    intent = str(raw.get("intent") or "").strip()
    return Action(
        kind=kind,
        x=x,
        y=y,
        end_x=end_x,
        end_y=end_y,
        text=str(raw["text"]) if "text" in raw and raw["text"] is not None else None,
        keys=keys,
        modifiers=str(raw["modifiers"]) if raw.get("modifiers") else None,
        direction=str(raw.get("direction", "down")).lower() if kind == "scroll" else None,
        amount=max(1, min(30, int(raw.get("amount", 3) or 3))),
        repeat=max(1, min(100, int(raw.get("repeat", 1) or 1))),
        seconds=max(0.05, min(30.0, float(raw.get("seconds", 1.0) or 1.0))),
        press_enter=bool(raw.get("press_enter", False)),
        intent=intent,
        source_provider=provider_name,
        source_tool_name=kind,
        call_id=f"{provider_name}-{idx}",
    )


def _parse_model_turn(
    raw_text: str,
    frame: ScreenFrame,
    *,
    provider_name: str,
) -> ProviderTurn:
    """Parse a model's text reply into a ProviderTurn with spoken text and Actions."""
    obj = _extract_json_object(raw_text)
    if obj is None:
        # Model answered in plain prose -> speak it and finish gracefully.
        clean = _strip_thinking(raw_text)
        return ProviderTurn(text=clean, actions=[], done=True)

    say = str(obj.get("say") or obj.get("message") or obj.get("response") or "").strip()
    raw_actions = obj.get("actions")
    if raw_actions is None and obj.get("action") and isinstance(obj["action"], dict):
        raw_actions = [obj["action"]]
    elif raw_actions is None and obj.get("kind"):
        raw_actions = [obj]

    actions: list[Action] = []
    if isinstance(raw_actions, list):
        for i, item in enumerate(raw_actions, start=1):
            if isinstance(item, dict):
                actions.append(
                    _parse_local_action(
                        item,
                        frame.display_width,
                        frame.display_height,
                        provider_name=provider_name,
                        idx=i,
                    )
                )

    done = bool(obj.get("done", len(actions) == 0))
    if done and actions:
        # Respect explicit actions if the model provided both.
        done = False
    return ProviderTurn(text=say, actions=actions, done=(done or len(actions) == 0))


def _http_json(
    url: str,
    *,
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
    timeout: float = 120.0,
) -> dict[str, Any]:
    req_headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=req_headers, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", errors="replace")[:400]
        except Exception:
            pass
        raise RuntimeError(f"HTTP {exc.code} from {url}: {body or exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Could not reach local AI server at {url} ({exc.reason}). "
            "Make sure Ollama (`ollama serve`) or your local AI server is running."
        ) from exc


def probe_ollama(host: str | None = None, timeout: float = 1.5) -> dict[str, Any]:
    """Quickly check if Ollama is running and return available model names."""
    base = (host or os.environ.get("WATERDIVE_OLLAMA_HOST") or os.environ.get("OLLAMA_HOST") or DEFAULT_OLLAMA_HOST).rstrip("/")
    try:
        data = _http_json(f"{base}/api/tags", timeout=timeout)
        models = [str(m.get("name", "")) for m in (data.get("models") or []) if m.get("name")]
        return {"reachable": True, "host": base, "models": models}
    except Exception:
        return {"reachable": False, "host": base, "models": []}


def probe_local_endpoint(base_url: str | None = None, timeout: float = 1.5) -> dict[str, Any]:
    """Quickly check if an OpenAI-compatible local AI server (LM Studio, llama.cpp, vLLM) responds."""
    base = (base_url or os.environ.get("WATERDIVE_LOCAL_BASE_URL") or DEFAULT_LOCAL_BASE_URL).rstrip("/")
    try:
        headers: dict[str, str] = {}
        key = os.environ.get("WATERDIVE_LOCAL_API_KEY", "")
        if key:
            headers["Authorization"] = f"Bearer {key}"
        data = _http_json(f"{base}/models", headers=headers, timeout=timeout)
        models = [str(m.get("id", "")) for m in (data.get("data") or []) if m.get("id")]
        return {"reachable": True, "base_url": base, "models": models}
    except Exception:
        return {"reachable": False, "base_url": base, "models": []}


def _format_results_text(actions_and_results: list[tuple[Action, ActionResult]], user_steer: str | None) -> str:
    lines = ["Results from the previous step:"]
    for action, result in actions_and_results:
        status = "OK" if result.ok else "ERROR"
        lines.append(f"- [{status}] {action.summary()} -> {result.message}")
    if user_steer:
        lines.append(f"\nUser update while running: {user_steer}")
    lines.append("\nInspect the new screenshot and return the next JSON object.")
    return "\n".join(lines)


class _BaseLocalProvider(AIProvider):
    """Shared history pruning and system-prompt composition for local AI servers."""

    def __init__(
        self,
        *,
        model: str,
        system_prompt: str,
        api_base: str = "",
        api_key: str = "",
        max_tokens: int = 1024,
        history_image_keep: int = 2,
        timeout: float = 120.0,
    ) -> None:
        combined_prompt = f"{system_prompt.strip()}\n\n{_JSON_ACTION_CONTRACT}"
        super().__init__(
            model=model,
            system_prompt=combined_prompt,
            max_tokens=max_tokens,
            history_image_keep=history_image_keep,
        )
        self.api_base = api_base.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._messages: list[dict[str, Any]] = []

    def reset(self) -> None:
        self._messages = [{"role": "system", "content": self.system_prompt}]


class OllamaProvider(_BaseLocalProvider):
    """Native Ollama `/api/chat` provider for Qwen, Gemma, gpt-oss, Llama Vision, etc."""

    name = "ollama"

    def __init__(self, *, api_base: str = "", **kwargs: Any) -> None:
        resolved = (
            api_base
            or os.environ.get("WATERDIVE_OLLAMA_HOST")
            or os.environ.get("OLLAMA_HOST")
            or DEFAULT_OLLAMA_HOST
        )
        super().__init__(api_base=resolved, **kwargs)

    def _prune_old_images(self) -> None:
        idxs = [i for i, m in enumerate(self._messages) if m.get("images")]
        excess = len(idxs) - self.history_image_keep
        if excess <= 0:
            return
        for i in idxs[:excess]:
            self._messages[i] = {k: v for k, v in self._messages[i].items() if k != "images"}

    def _request(self, frame: ScreenFrame) -> ProviderTurn:
        self._prune_old_images()
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": self._messages,
            "stream": False,
            "format": "json",
            "options": {
                "num_predict": self.max_tokens,
                "temperature": 0.2,
            },
        }
        data = _http_json(f"{self.api_base}/api/chat", payload=payload, timeout=self.timeout)
        if data.get("error"):
            raise RuntimeError(f"Ollama error: {data['error']}")
        msg = data.get("message") or {}
        content = str(msg.get("content") or "").strip()
        if not content and msg.get("thinking"):
            # Thinking models (e.g. qwen3.5:4b) can fill num_predict inside `thinking` when format=json is set.
            turn_from_think = _parse_model_turn(str(msg["thinking"]), frame, provider_name=self.name)
            if turn_from_think.actions or turn_from_think.text:
                self._messages.append({"role": "assistant", "content": str(msg["thinking"])})
                return turn_from_think
        if not content:
            # Retry once with thinking disabled and no strict json schema lock.
            retry_payload: dict[str, Any] = {
                "model": self.model,
                "messages": self._messages,
                "stream": False,
                "think": False,
                "options": {
                    "num_predict": self.max_tokens,
                    "temperature": 0.2,
                },
            }
            try:
                data2 = _http_json(f"{self.api_base}/api/chat", payload=retry_payload, timeout=self.timeout)
                msg2 = data2.get("message") or {}
                content = str(msg2.get("content") or msg2.get("thinking") or "").strip()
            except Exception:
                pass
        self._messages.append({"role": "assistant", "content": content})
        return _parse_model_turn(content, frame, provider_name=self.name)

    def start_task(self, prompt: str, frame: ScreenFrame) -> ProviderTurn:
        self.reset()
        self._messages.append(
            {
                "role": "user",
                "content": f"User request: {prompt}\nInspect the screenshot and return your JSON response.",
                "images": [frame.base64_data],
            }
        )
        return self._request(frame)

    def continue_task(
        self,
        actions_and_results: list[tuple[Action, ActionResult]],
        frame: ScreenFrame,
        *,
        user_steer: str | None = None,
    ) -> ProviderTurn:
        self._messages.append(
            {
                "role": "user",
                "content": _format_results_text(actions_and_results, user_steer),
                "images": [frame.base64_data],
            }
        )
        return self._request(frame)


class OpenAICompatLocalProvider(_BaseLocalProvider):
    """OpenAI-compatible `/v1/chat/completions` provider for LM Studio, llama.cpp, vLLM, Jan, etc."""

    name = "local"

    def __init__(self, *, api_base: str = "", **kwargs: Any) -> None:
        resolved = api_base or os.environ.get("WATERDIVE_LOCAL_BASE_URL") or DEFAULT_LOCAL_BASE_URL
        super().__init__(api_base=resolved, **kwargs)

    def _prune_old_images(self) -> None:
        refs: list[tuple[list[dict[str, Any]], int]] = []
        for msg in self._messages:
            content = msg.get("content")
            if isinstance(content, list):
                for i, part in enumerate(content):
                    if isinstance(part, dict) and part.get("type") == "image_url":
                        refs.append((content, i))
        excess = len(refs) - self.history_image_keep
        if excess <= 0:
            return
        for container, i in refs[:excess]:
            container[i] = {"type": "text", "text": "[older screenshot omitted to save context]"}

    def _request(self, frame: ScreenFrame) -> ProviderTurn:
        self._prune_old_images()
        headers: dict[str, str] = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": self._messages,
            "max_tokens": self.max_tokens,
            "temperature": 0.2,
            "stream": False,
        }
        data = _http_json(
            f"{self.api_base}/chat/completions",
            payload=payload,
            headers=headers,
            timeout=self.timeout,
        )
        choices = data.get("choices") or []
        content = ""
        if choices:
            content = str((choices[0].get("message") or {}).get("content") or "")
        self._messages.append({"role": "assistant", "content": content})
        return _parse_model_turn(content, frame, provider_name=self.name)

    def _image_part(self, frame: ScreenFrame) -> dict[str, Any]:
        return {
            "type": "image_url",
            "image_url": {"url": f"data:{frame.mime_type};base64,{frame.base64_data}"},
        }

    def start_task(self, prompt: str, frame: ScreenFrame) -> ProviderTurn:
        self.reset()
        self._messages.append(
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": f"User request: {prompt}\nInspect the screenshot and return your JSON response."},
                    self._image_part(frame),
                ],
            }
        )
        return self._request(frame)

    def continue_task(
        self,
        actions_and_results: list[tuple[Action, ActionResult]],
        frame: ScreenFrame,
        *,
        user_steer: str | None = None,
    ) -> ProviderTurn:
        self._messages.append(
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": _format_results_text(actions_and_results, user_steer)},
                    self._image_part(frame),
                ],
            }
        )
        return self._request(frame)
