"""AI provider factory and SDK availability helpers."""

from __future__ import annotations

import os

from ..config import Config, default_model_for
from .base import AIProvider, ProviderTurn
from .claude import ClaudeProvider
from .gemini import GeminiProvider
from .mock import MockProvider

__all__ = [
    "AIProvider",
    "ClaudeProvider",
    "GeminiProvider",
    "MockProvider",
    "ProviderTurn",
    "create_provider",
    "provider_status",
]


def provider_status() -> dict[str, dict[str, bool]]:
    """Report which SDKs and API keys are currently available."""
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
    return {
        "gemini": {
            "sdk": has_genai,
            "api_key": bool(os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")),
        },
        "claude": {
            "sdk": has_anthropic,
            "api_key": bool(os.environ.get("ANTHROPIC_API_KEY")),
        },
    }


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
    if choice == "mock":
        return MockProvider(model=model, system_prompt=config.system_prompt)
    raise ValueError(f"Unknown provider {choice!r}. Choose 'gemini', 'claude', or 'mock'.")
