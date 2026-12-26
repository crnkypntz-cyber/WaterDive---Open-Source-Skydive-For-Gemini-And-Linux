"""Abstract provider interface shared by Gemini, Claude, and Mock agents."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from ..actions import Action
from ..backends.base import ActionResult, ScreenFrame


@dataclass
class ProviderTurn:
    """Normalized response from a single AI turn."""

    text: str = ""
    actions: list[Action] = field(default_factory=list)
    done: bool = False


class AIProvider(ABC):
    """Stateful computer-use session provider."""

    name: str = "base"

    def __init__(self, *, model: str, system_prompt: str, max_tokens: int = 1024, history_image_keep: int = 3) -> None:
        self.model = model
        self.system_prompt = system_prompt
        self.max_tokens = max_tokens
        self.history_image_keep = max(1, history_image_keep)

    @abstractmethod
    def reset(self) -> None:
        """Clear conversation state for a fresh task."""

    @abstractmethod
    def start_task(self, prompt: str, frame: ScreenFrame) -> ProviderTurn:
        """Send the initial user prompt and screenshot frame."""

    @abstractmethod
    def continue_task(
        self,
        actions_and_results: list[tuple[Action, ActionResult]],
        frame: ScreenFrame,
        *,
        user_steer: str | None = None,
    ) -> ProviderTurn:
        """Report tool execution results and the updated screenshot frame."""
