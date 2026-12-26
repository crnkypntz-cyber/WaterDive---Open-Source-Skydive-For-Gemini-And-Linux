"""Offline demo provider for smoke-testing WaterDive UI, overlay, and TTS with zero API cost."""

from __future__ import annotations

from ..actions import Action
from ..backends.base import ActionResult, ScreenFrame
from .base import AIProvider, ProviderTurn


class MockProvider(AIProvider):
    """Simulates a 2-step Skydive turn (highlight + click Submit, then summarize aloud)."""

    name = "mock"

    def __init__(self, **kwargs) -> None:
        super().__init__(
            model=kwargs.get("model", "mock-demo"),
            system_prompt=kwargs.get("system_prompt", ""),
        )
        self._step = 0

    def reset(self) -> None:
        self._step = 0

    def start_task(self, prompt: str, frame: ScreenFrame) -> ProviderTurn:
        self._step = 1
        cx = frame.display_width // 2
        cy = frame.display_height // 2
        return ProviderTurn(
            text=f"Demo mode active. I heard: {prompt}. Moving to the center button.",
            actions=[
                Action(
                    kind="click",
                    x=cx,
                    y=cy,
                    intent="Clicking the center Submit button",
                    source_provider="mock",
                    source_tool_name="click",
                    call_id="mock-1",
                )
            ],
            done=False,
        )

    def continue_task(
        self,
        actions_and_results: list[tuple[Action, ActionResult]],
        frame: ScreenFrame,
        *,
        user_steer: str | None = None,
    ) -> ProviderTurn:
        self._step += 1
        return ProviderTurn(
            text="All done! Mock demo completed cleanly with no real OS input.",
            actions=[],
            done=True,
        )
