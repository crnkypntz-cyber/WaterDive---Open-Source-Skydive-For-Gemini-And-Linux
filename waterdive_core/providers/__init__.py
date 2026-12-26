"""AI provider factory and SDK availability helpers."""

from __future__ import annotations

import os

from ..config import Config, default_model_for
from .base import AIProvider, ProviderTurn
from .claude import ClaudeProvider
from .gemini import GeminiProvider
from .mock import MockProvider
from .ollama import OllamaProvider, OpenAICompatLocalProvider, probe_local_endpoint, probe_ollama

__all__ = [
    "AIProvider",
    "ClaudeProvider",
    "GeminiProvider",
    "MockProvider",
    "OllamaProvider",
    "OpenAICompatLocalProvider",
    "ProviderTurn",
    "create_provider",
    "probe_local_endpoint",
    "probe_ollama",
    "provider_status",
]


def provider_status(*, check_local: bool = False) -> dict[str, dict[str, object]]:
    """Report which SDKs, API keys, and (optionally) local AI servers are available."""
    has_genai = False
    try:
        from google import genai  # noqa: F401

        has_genai = True
    except Exception:
        pass
    has_anthropic = False
    try:
        import anthropic  # noqa: F401

        has_anthropic = True
    except Exception:
        pass
    status: dict[str, dict[str, object]] = {
        "gemini": {
            "sdk": has_genai,
            "api_key": bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")),
        },
        "claude": {
            "sdk": has_anthropic,
            "api_key": bool(os.environ.get("ANTHROPIC_API_KEY")),
        },
        "ollama": {
            "sdk": True,
            "reachable": probe_ollama(timeout=0.6)["reachable"] if check_local else False,
        },
        "local": {
            "sdk": True,
            "reachable": probe_local_endpoint(timeout=0.6)["reachable"] if check_local else False,
        },
    }
    return status


def create_provider(config: Config) -> AIProvider:
    choice = config.provider.strip().lower()
    model = config.model or default_model_for(choice)
    if choice == "gemini":
        return GeminiProvider(
            model=model,
            system_prompt=config.system_prompt,
            max_tokens=config.max_tokens,
            history_image_keep=config.history_image_keep,
        )
    if choice == "claude":
        return ClaudeProvider(
            model=model,
            system_prompt=config.system_prompt,
            max_tokens=config.max_tokens,
            history_image_keep=config.history_image_keep,
        )
    if choice == "ollama":
        return OllamaProvider(
            model=model,
            system_prompt=config.system_prompt,
            api_base=config.api_base,
            max_tokens=config.max_tokens,
            history_image_keep=min(config.history_image_keep, 2),
        )
    if choice == "local":
        return OpenAICompatLocalProvider(
            model=model,
            system_prompt=config.system_prompt,
            api_base=config.api_base,
            api_key=config.api_key,
            max_tokens=config.max_tokens,
            history_image_keep=min(config.history_image_keep, 2),
        )
    if choice == "mock":
        return MockProvider(model=model, system_prompt=config.system_prompt)
    raise ValueError(f"Unknown provider {choice!r}. Choose 'gemini', 'claude', 'ollama', 'local', or 'mock'.")
