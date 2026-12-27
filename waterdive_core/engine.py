"""Core WaterDive computer-use loop with safety gating, mid-run steering, TTS, and overlay events."""

from __future__ import annotations

import queue
import threading
import time
from typing import Callable

from .actions import Action, AuditLogger, classify_action_safety
from .audio import SpeechSynthesizer
from .backends import DisplayBackend, create_backend
from .backends.base import ActionResult
from .config import Config
from .providers import AIProvider, create_provider


class WaterDiveEngine:
    """Runs the observe -> think -> confirm -> act loop across Gemini, Claude, or Mock."""

    def __init__(
        self,
        config: Config,
        *,
        backend: DisplayBackend | None = None,
        provider: AIProvider | None = None,
        tts: SpeechSynthesizer | None = None,
        on_log: Callable[[str], None] | None = None,
        on_text: Callable[[str], None] | None = None,
        on_action: Callable[[Action, ActionResult], None] | None = None,
        on_annotate: Callable[[Action], None] | None = None,
        on_state: Callable[[str], None] | None = None,
        confirm_callback: Callable[[Action, str], bool] | None = None,
    ) -> None:
        self.config = config
        self.backend = backend or create_backend(config)
        self.provider = provider or create_provider(config)
        self.audit = AuditLogger(config.audit_log)
        self.tts = tts or SpeechSynthesizer(
            enabled=config.tts_enabled,
            engine=config.tts_engine,
            piper_model=config.piper_model,
        )

        self._owns_tts = tts is None
        self._on_log = on_log
        self._on_text = on_text
        self._on_action = on_action
        self._on_annotate = on_annotate
        self._on_state = on_state
        self._confirm_callback = confirm_callback

        self._stop_event = threading.Event()
        self._steer_queue: queue.Queue[str] = queue.Queue()
        self.is_running = False

    def stop(self) -> None:
        """Emergency stop: halts the agent loop and silences TTS immediately."""
        self._stop_event.set()
        self.tts.stop()
        self._emit_state("stopped")

    def steer(self, text: str) -> None:
        """Queue a mid-task user instruction to steer the agent on the next turn."""
        clean = (text or "").strip()
        if clean:
            self._steer_queue.put(clean)
            self._emit_log(f"[STEER] {clean}")

    def close(self) -> None:
        self.stop()
        if self._owns_tts:
            self.tts.close()

    def _emit_log(self, msg: str) -> None:
        if self._on_log is not None:
            try:
                self._on_log(msg)
            except Exception:
                pass

    def _emit_text(self, text: str) -> None:
        if self._on_text is not None:
            try:
                self._on_text(text)
            except Exception:
                pass

    def _emit_action(self, action: Action, result: ActionResult) -> None:
        if self._on_action is not None:
            try:
                self._on_action(action, result)
            except Exception:
                pass

    def _emit_annotate(self, action: Action) -> None:
        if self.config.overlay_enabled and self._on_annotate is not None:
            try:
                self._on_annotate(action)
            except Exception:
                pass

    def _emit_state(self, state: str) -> None:
        if self._on_state is not None:
            try:
                self._on_state(state)
            except Exception:
                pass

    def _drain_steer(self) -> str | None:
        items: list[str] = []
        while True:
            try:
                items.append(self._steer_queue.get_nowait())
            except queue.Empty:
                break
        return " | ".join(items) if items else None

    def _wait_interruptible(self, seconds: float) -> None:
        if seconds > 0.0 and not self._stop_event.is_set():
            self._stop_event.wait(timeout=seconds)

    def _confirm_action(self, action: Action, reason: str) -> bool:
        if self._confirm_callback is not None:
            self._emit_state("confirm")
            self.tts.speak(f"Confirmation needed: {action.spoken_summary()}", interrupt=True)
            approved = bool(self._confirm_callback(action, reason))
            self._emit_state("acting")
            return approved
        # Default safe fallback if no interactive handler is wired: deny mutating sensitive action.
        return False

    def run(
        self,
        prompt: str,
        *,
        audio_bytes: bytes | None = None,
        audio_mime: str = "audio/wav",
    ) -> str:
        """Execute a full computer-use task and return the final assistant summary."""
        prompt = (prompt or "").strip()
        if not prompt and not audio_bytes:
            return ""

        self._stop_event.clear()
        self._drain_steer()
        self.is_running = True
        self._error_logged = False
        final_text = ""

        mode = "DRY-RUN" if self.config.dry_run else ("LIVE+CONFIRM" if self.config.confirm else "LIVE")
        in_game_mode = self.config.game_mode != "off"
        unlimited_steps = in_game_mode
        gm_tag = f" game={self.config.game_mode} steps=unlimited" if in_game_mode else ""
        ctx_tag = "" if self.config.use_context else " context=off"
        self._emit_log(
            f"[START] provider={self.provider.name} model={self.provider.model} "
            f"backend={self.backend.name} mode={mode} speed={self.config.action_speed} "
            f"res={self.config.max_image_width}x{self.config.max_image_height} q={self.config.jpeg_quality}{gm_tag}{ctx_tag}"
            + (" voice=direct-audio" if audio_bytes else "")
        )
        self.audit.log(
            "task_start",
            {
                "prompt": prompt or "[direct voice audio]",
                "provider": self.provider.name,
                "model": self.provider.model,
                "backend": self.backend.name,
                "dry_run": self.config.dry_run,
                "confirm": self.config.confirm,
                "game_mode": self.config.game_mode,
                "unlimited_steps": unlimited_steps,
                "use_context": self.config.use_context,
                "direct_audio": bool(audio_bytes),
            },
        )

        try:
            self._emit_state("thinking")
            # Gemini built-in Computer Use strictly requires image/png; JSON-action mode can use faster JPEG.
            prefer_jpeg = not (self.provider.name == "gemini" and getattr(self.provider, "_use_builtin_cu", True))
            frame = self.backend.capture(prefer_jpeg=prefer_jpeg)
            if self._stop_event.is_set():
                self._emit_log("[STOPPED] Halted by user.")
                return final_text
            if audio_bytes and self.provider.name == "gemini":
                turn = self.provider.start_task(prompt, frame, audio_bytes=audio_bytes, audio_mime=audio_mime)
            else:
                turn = self.provider.start_task(prompt, frame)

            step_num = 0
            empty_retries = 0
            while unlimited_steps or step_num < self.config.max_steps:
                step_num += 1
                if self._stop_event.is_set():
                    self._emit_log("[STOPPED] Halted by user.")
                    self.audit.log("task_stopped", {"step": step_num})
                    break

                pending_turn_text = (turn.text or "").strip()
                if pending_turn_text:
                    final_text = pending_turn_text

                # Guard against false "[DONE] Completed in 1 step(s)." when the model returned
                # neither spoken text nor any mouse/keyboard action.
                if not pending_turn_text and not turn.actions:
                    if self.config.retry_empty_response and empty_retries < 1 and not self._stop_event.is_set():
                        empty_retries += 1
                        self._emit_log(f"[RETRY] Step {step_num} returned no output — retrying once with a fresh screenshot…")
                        self.audit.log("empty_response_retry", {"step": step_num})
                        frame = self.backend.capture(prefer_jpeg=prefer_jpeg)
                        if self._stop_event.is_set():
                            self._emit_log("[STOPPED] Halted by user.")
                            break
                        retry_prompt = (
                            f"{prompt}\n\n"
                            "(Previous response was empty. Inspect the attached screenshot and either execute "
                            "the needed mouse/keyboard action immediately or give a brief answer.)"
                        ).strip()
                        self.provider.reset()
                        if audio_bytes and self.provider.name == "gemini":
                            turn = self.provider.start_task(retry_prompt, frame, audio_bytes=audio_bytes, audio_mime=audio_mime)
                        else:
                            turn = self.provider.start_task(retry_prompt, frame)
                        step_num -= 1
                        continue
                    warn_msg = "AI returned no text or actions. Try rephrasing, checking the API/model, or enabling a higher resolution."
                    self._emit_text(warn_msg)
                    self._emit_log(f"[WARN] {warn_msg}")
                    self.audit.log("task_empty", {"steps": step_num})
                    if self.config.tts_enabled and not self._stop_event.is_set():
                        self.tts.speak("The AI returned an empty response. Check the WaterDive log.", interrupt=False)
                    break

                empty_retries = 0

                if turn.done or not turn.actions:
                    if pending_turn_text:
                        self._emit_text(pending_turn_text)
                        self._emit_log(f"[AI] {pending_turn_text}")
                        self.audit.log("assistant_text", {"step": step_num, "text": pending_turn_text})
                        if self.config.tts_enabled and not self._stop_event.is_set():
                            self.tts.speak(pending_turn_text, interrupt=False)
                    self._emit_log(f"[DONE] Completed in {step_num} step(s).")
                    self.audit.log("task_done", {"steps": step_num, "final_text": final_text})
                    break

                # Fire mouse/keyboard inputs immediately upon receiving model output
                # before writing text logs, audit JSONL, or queuing TTS.
                self._emit_state("acting")
                batch_results: list[tuple[Action, ActionResult]] = []
                batch_halted = False
                announced_text = False

                for action in turn.actions:
                    if self._stop_event.is_set():
                        batch_halted = True
                        break

                    if batch_halted:
                        res = ActionResult(ok=False, message="halted due to prior error", is_error=True)
                        batch_results.append((action, res))
                        continue

                    # Strict keyboard-only mode: reject all mouse/pointer actions immediately.
                    if action.kind in {
                        "click",
                        "double_click",
                        "triple_click",
                        "right_click",
                        "middle_click",
                        "move",
                        "mouse_down",
                        "mouse_up",
                        "drag",
                        "scroll",
                        "cursor_position",
                    }:
                        msg = "Mouse input is disabled (keyboard-only mode). Use Tab, Shift+Tab, arrows, Space, Enter, Page_Down, or hotkeys instead."
                        res = ActionResult(ok=False, message=msg, is_error=True)
                        self._emit_log(f"[STEP {step_num}:SKIP] {action.kind} blocked (keyboard-only)")
                        self._emit_action(action, res)
                        batch_results.append((action, res))
                        continue

                    if action.kind == "type":
                        # Never move/click mouse to focus before typing in keyboard-only mode.
                        action.x = None
                        action.y = None

                    decision, reason = classify_action_safety(
                        action,
                        always_confirm_mutating=(not self.config.dry_run and self.config.confirm and not in_game_mode),
                        game_mode=in_game_mode,
                    )
                    if decision == "blocked":
                        res = ActionResult(ok=False, message=f"Blocked: {reason}", is_error=True)
                        self._emit_log(f"[BLOCKED] {action.summary()} — {reason}")
                        self.audit.log("action_blocked", {"step": step_num, "reason": reason}, action=action)
                        self._emit_action(action, res)
                        batch_results.append((action, res))
                        batch_halted = True
                        continue

                    if decision == "require_confirmation":
                        if not self._confirm_action(action, reason):
                            res = ActionResult(ok=False, message=f"User denied: {reason}", is_error=True)
                            self._emit_log(f"[DENIED] {action.summary()} — {reason}")
                            self.audit.log("action_denied", {"step": step_num, "reason": reason}, action=action)
                            self._emit_action(action, res)
                            batch_results.append((action, res))
                            continue

                    if self._stop_event.is_set():
                        batch_halted = True
                        break

                    res = self.backend.execute(action, dry_run=self.config.dry_run, stop_event=self._stop_event)

                    if not announced_text and pending_turn_text:
                        announced_text = True
                        self._emit_text(pending_turn_text)
                        self._emit_log(f"[AI] {pending_turn_text}")
                        self.audit.log("assistant_text", {"step": step_num, "text": pending_turn_text})
                        if self.config.tts_enabled and not self._stop_event.is_set():
                            self.tts.speak(pending_turn_text, interrupt=False)
                    elif self.config.tts_enabled and self.config.narrate_actions and not pending_turn_text and not self._stop_event.is_set():
                        spoken = action.spoken_summary()
                        if spoken:
                            self.tts.speak(spoken, interrupt=False)

                    tag = "OK" if res.ok else "ERR"
                    self._emit_log(f"[STEP {step_num}:{tag}] {res.message}")
                    self.audit.log(
                        "action_executed",
                        {"step": step_num, "ok": res.ok, "result": res.message, "dry_run": self.config.dry_run},
                        action=action,
                    )
                    self._emit_action(action, res)
                    batch_results.append((action, res))

                    if not res.ok:
                        batch_halted = True
                    elif action.kind != "screenshot" and self.config.step_delay_seconds > 0.0:
                        self._wait_interruptible(self.config.step_delay_seconds)

                if not announced_text and pending_turn_text and not self._stop_event.is_set():
                    self._emit_text(pending_turn_text)
                    self._emit_log(f"[AI] {pending_turn_text}")
                    self.audit.log("assistant_text", {"step": step_num, "text": pending_turn_text})
                    if self.config.tts_enabled:
                        self.tts.speak(pending_turn_text, interrupt=False)

                if self._stop_event.is_set():
                    self._emit_log("[STOPPED] Halted by user.")
                    self.audit.log("task_stopped", {"step": step_num})
                    break

                if not unlimited_steps and step_num >= self.config.max_steps:
                    msg = f"Reached max step limit ({self.config.max_steps})."
                    self._emit_log(f"[LIMIT] {msg}")
                    self.audit.log("max_steps_reached", {"max_steps": self.config.max_steps})
                    if self.config.tts_enabled:
                        self.tts.speak(msg)
                    break

                self._emit_state("thinking")
                frame = self.backend.capture(prefer_jpeg=prefer_jpeg)
                if self._stop_event.is_set():
                    self._emit_log("[STOPPED] Halted by user.")
                    break
                steer = self._drain_steer()
                if self.config.use_context:
                    turn = self.provider.continue_task(batch_results, frame, user_steer=steer)
                else:
                    fresh_prompt = f"{prompt}\n\nUser update: {steer}".strip() if steer else prompt
                    self.provider.reset()
                    turn = self.provider.start_task(fresh_prompt, frame)

            return final_text
        except Exception as exc:
            if self._stop_event.is_set():
                self._emit_log("[STOPPED] Halted by user.")
                return final_text
            err = f"Error: {exc}"
            self._error_logged = True
            self._emit_log(f"[ERROR] {err}")
            self.audit.log("task_error", {"error": str(exc)})
            if self.config.tts_enabled:
                self.tts.speak("I hit an error. Check the WaterDive log for details.")
            raise
        finally:
            self.is_running = False
            if not self._stop_event.is_set():
                self._emit_state("idle")
