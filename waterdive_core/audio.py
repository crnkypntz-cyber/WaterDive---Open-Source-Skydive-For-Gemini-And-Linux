"""Lightweight Linux microphone input (PTT + VAD meter), STT routing, and interruptible TTS output."""

from __future__ import annotations

import io
import os
import queue
import shutil
import subprocess
import tempfile
import threading
import wave
from pathlib import Path
from typing import Callable


def detect_available_tts() -> str:
    """Return the best available local Linux TTS engine name, or 'off'."""
    if shutil.which("piper"):
        return "piper"
    if shutil.which("espeak-ng"):
        return "espeak-ng"
    if shutil.which("spd-say"):
        return "spd-say"
    if shutil.which("festival"):
        return "festival"
    if shutil.which("espeak"):
        return "espeak"
    return "off"


def detect_audio_input_available() -> bool:
    """Check whether sounddevice + numpy can be imported."""
    try:
        import numpy  # noqa: F401
        import sounddevice  # noqa: F401

        return True
    except Exception:
        return False


def normalize_stt_url(raw_url: str | None) -> str:
    """Normalize a local STT base URL or full endpoint to /v1/audio/transcriptions."""
    base = (raw_url or os.environ.get("WATERDIVE_STT_URL") or "http://127.0.0.1:8080/v1/audio/transcriptions").strip().rstrip("/")
    if base.endswith("/audio/transcriptions"):
        return base
    if base.endswith("/v1"):
        return f"{base}/audio/transcriptions"
    return f"{base}/v1/audio/transcriptions"


def probe_local_stt(url: str | None = None, timeout: float = 0.8) -> dict[str, object]:
    """Quickly check if a local STT HTTP server is reachable."""
    import urllib.error
    import urllib.request

    endpoint = normalize_stt_url(url)
    # Try /models on the same host prefix first (lightweight GET).
    models_url = endpoint.replace("/audio/transcriptions", "/models")
    try:
        req = urllib.request.Request(models_url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout):
            return {"reachable": True, "url": endpoint}
    except urllib.error.HTTPError as exc:
        # Any HTTP response (even 404/405) proves the server is up and listening.
        if exc.code < 500:
            return {"reachable": True, "url": endpoint}
    except Exception:
        pass
    return {"reachable": False, "url": endpoint}


def detect_available_stt(*, has_gemini_key: bool | None = None, stt_url: str | None = None) -> str:
    """Pick the best available speech-to-text engine (local URL -> gemini -> faster-whisper)."""
    if os.environ.get("WATERDIVE_STT_URL"):
        return "local"
    if has_gemini_key is None:
        has_gemini_key = bool(os.environ.get("GEMINI_API_KEY"))
    if has_gemini_key:
        try:
            from google import genai  # noqa: F401

            return "gemini"
        except Exception:
            pass
    try:
        import faster_whisper  # noqa: F401

        return "faster-whisper"
    except Exception:
        pass
    if stt_url:
        return "local"
    return "off"


def _pcm_int16_to_wav_bytes(pcm_bytes: bytes, sample_rate: int = 16000, channels: int = 1) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def _play_wav_bytes(wav_bytes: bytes) -> None:
    """Play WAV audio bytes using sounddevice if available, else aplay/paplay/pw-play."""
    try:
        import numpy as np
        import sounddevice as sd

        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            sr = wf.getframerate()
            ch = wf.getnchannels()
            sw = wf.getsampwidth()
            frames = wf.readframes(wf.getnframes())
        if sw == 2:
            data = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        else:
            data = np.frombuffer(frames, dtype=np.uint8).astype(np.float32) / 128.0 - 1.0
        if ch > 1:
            data = data.reshape(-1, ch)
        sd.play(data, sr)
        sd.wait()
        return
    except Exception:
        pass

    for player in ("pw-play", "paplay", "aplay"):
        if shutil.which(player):
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                tf.write(wav_bytes)
                tmp = tf.name
            try:
                subprocess.run([player, tmp], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            finally:
                Path(tmp).unlink(missing_ok=True)
            return


class SpeechSynthesizer:
    """Non-blocking, interruptible TTS queue supporting local Linux engines and optional Gemini TTS."""

    def __init__(
        self,
        *,
        enabled: bool = True,
        engine: str = "auto",
        piper_model: str = "",
        rate_wpm: int = 175,
        on_speaking_change: Callable[[bool], None] | None = None,
    ) -> None:
        self.enabled = enabled
        self.engine = engine.strip().lower() or "auto"
        self.piper_model = piper_model
        self.rate_wpm = rate_wpm
        self.on_speaking_change = on_speaking_change

        self._queue: queue.Queue[str | None] = queue.Queue()
        self._proc_lock = threading.Lock()
        self._current_proc: subprocess.Popen[bytes] | None = None
        self._cancel_flag = threading.Event()
        self._shutdown = threading.Event()
        self._worker = threading.Thread(target=self._run, name="waterdive-tts", daemon=True)
        self._worker.start()

    @property
    def active_engine(self) -> str:
        if self.engine == "auto":
            return detect_available_tts()
        return self.engine

    def speak(self, text: str, *, interrupt: bool = False) -> None:
        """Queue text to be spoken aloud. Set interrupt=True to silence current output first."""
        clean = " ".join((text or "").split()).strip()
        if not self.enabled or not clean or self.active_engine == "off":
            return
        if interrupt:
            self.stop()
        self._cancel_flag.clear()
        self._queue.put(clean)

    def stop(self) -> None:
        """Immediately clear pending utterances and terminate any active TTS subprocess."""
        self._cancel_flag.set()
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        with self._proc_lock:
            if self._current_proc is not None and self._current_proc.poll() is None:
                try:
                    self._current_proc.terminate()
                except OSError:
                    pass
                self._current_proc = None
        try:
            import sounddevice as sd

            sd.stop()
        except Exception:
            pass

    def close(self) -> None:
        self._shutdown.set()
        self.stop()
        self._queue.put(None)

    def _set_speaking(self, state: bool) -> None:
        if self.on_speaking_change is not None:
            try:
                self.on_speaking_change(state)
            except Exception:
                pass

    def _run(self) -> None:
        while not self._shutdown.is_set():
            item = self._queue.get()
            if item is None:
                break
            if self._cancel_flag.is_set() or not self.enabled:
                continue
            self._set_speaking(True)
            try:
                self._synthesize_and_play(item)
            except Exception:
                pass
            finally:
                self._set_speaking(False)

    def _run_proc(self, cmd: list[str], stdin_data: bytes | None = None) -> None:
        with self._proc_lock:
            if self._cancel_flag.is_set():
                return
            self._current_proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE if stdin_data is not None else subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            proc = self._current_proc
        try:
            proc.communicate(input=stdin_data, timeout=60)
        except subprocess.TimeoutExpired:
            proc.kill()
        finally:
            with self._proc_lock:
                if self._current_proc is proc:
                    self._current_proc = None

    def _synthesize_and_play(self, text: str) -> None:
        eng = self.active_engine
        if eng == "gemini" and os.environ.get("GEMINI_API_KEY"):
            if self._try_gemini_tts(text):
                return
            eng = detect_available_tts()

        if eng == "piper" and shutil.which("piper") and self.piper_model and Path(self.piper_model).is_file():
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
                tmp_wav = tf.name
            try:
                self._run_proc(["piper", "--model", self.piper_model, "--output_file", tmp_wav], stdin_data=text.encode("utf-8"))
                if not self._cancel_flag.is_set() and Path(tmp_wav).stat().st_size > 44:
                    _play_wav_bytes(Path(tmp_wav).read_bytes())
                    return
            finally:
                Path(tmp_wav).unlink(missing_ok=True)
            eng = "espeak-ng" if shutil.which("espeak-ng") else "spd-say"

        if eng == "espeak-ng" and shutil.which("espeak-ng"):
            self._run_proc(["espeak-ng", "-s", str(self.rate_wpm), text])
        elif eng == "espeak" and shutil.which("espeak"):
            self._run_proc(["espeak", "-s", str(self.rate_wpm), text])
        elif eng == "spd-say" and shutil.which("spd-say"):
            self._run_proc(["spd-say", "--wait", text])
        elif eng == "festival" and shutil.which("festival"):
            self._run_proc(["festival", "--tts"], stdin_data=text.encode("utf-8"))

    def _try_gemini_tts(self, text: str) -> bool:
        """Optional studio-quality Gemini cloud TTS (`gemini-3.8-flash-tts`)."""
        try:
            import base64
            from google import genai

            client = genai.Client()
            resp = client.models.generate_content(
                model=os.environ.get("WATERDIVE_GEMINI_TTS_MODEL", "gemini-3.8-flash-tts"),
                contents=text,
                config={
                    "response_modalities": ["AUDIO"],
                    "speech_config": {
                        "voice_config": {
                            "prebuilt_voice_config": {"voice_name": os.environ.get("WATERDIVE_GEMINI_VOICE", "Kore")}
                        }
                    },
                },
            )
            for cand in getattr(resp, "candidates", []) or []:
                content = getattr(cand, "content", None)
                for part in getattr(content, "parts", []) or []:
                    inline = getattr(part, "inline_data", None)
                    if inline and getattr(inline, "data", None):
                        raw = inline.data
                        if isinstance(raw, str):
                            raw = base64.b64decode(raw)
                        if raw[:4] != b"RIFF":
                            raw = _pcm_int16_to_wav_bytes(raw, sample_rate=24000)
                        if not self._cancel_flag.is_set():
                            _play_wav_bytes(raw)
                        return True
        except Exception:
            return False
        return False


class MicRecorder:
    """Push-to-talk and live-level microphone recorder using sounddevice + numpy."""

    def __init__(
        self,
        *,
        sample_rate: int = 16000,
        channels: int = 1,
        on_level: Callable[[float], None] | None = None,
    ) -> None:
        self.sample_rate = sample_rate
        self.channels = channels
        self.on_level = on_level
        self._frames: list[bytes] = []
        self._stream = None
        self._lock = threading.Lock()
        self.is_recording = False

    def start(self) -> None:
        """Start capturing microphone audio."""
        if self.is_recording:
            return
        try:
            import numpy as np
            import sounddevice as sd
        except ImportError as exc:
            raise RuntimeError(
                "Microphone recording requires `sounddevice` and `numpy`. "
                "Install with: pip install sounddevice numpy (and portaudio system library)."
            ) from exc

        with self._lock:
            self._frames = []

        def _callback(indata, _frame_count, _time_info, _status) -> None:
            pcm = (np.clip(indata, -1.0, 1.0) * 32767.0).astype(np.int16)
            with self._lock:
                self._frames.append(pcm.tobytes())
            if self.on_level is not None:
                rms = float(np.sqrt(np.mean(np.square(indata))))
                level = min(1.0, rms * 6.0)
                try:
                    self.on_level(level)
                except Exception:
                    pass

        self._stream = sd.InputStream(
            samplerate=self.sample_rate,
            channels=self.channels,
            dtype="float32",
            callback=_callback,
        )
        self._stream.start()
        self.is_recording = True

    def stop(self) -> bytes:
        """Stop recording and return WAV audio bytes."""
        if not self.is_recording:
            return b""
        self.is_recording = False
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
        if self.on_level is not None:
            try:
                self.on_level(0.0)
            except Exception:
                pass
        with self._lock:
            pcm = b"".join(self._frames)
            self._frames = []
        if not pcm:
            return b""
        return _pcm_int16_to_wav_bytes(pcm, sample_rate=self.sample_rate, channels=self.channels)

    def record_seconds(self, seconds: float) -> bytes:
        """Convenience helper for CLI push-to-talk or timed recording."""
        import time

        self.start()
        try:
            time.sleep(max(0.2, seconds))
        finally:
            wav_bytes = self.stop()
        return wav_bytes


def _encode_multipart_audio(
    wav_bytes: bytes,
    *,
    model: str = "whisper-1",
    filename: str = "audio.wav",
    boundary: str = "----WaterDiveAudioBoundary7f3a",
) -> tuple[bytes, str]:
    """Build a minimal multipart/form-data body using only stdlib bytes."""
    parts: list[bytes] = []
    # model field
    parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="model"\r\n\r\n'
        f"{model}\r\n".encode("utf-8")
    )
    # file field
    parts.append(
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: audio/wav\r\n\r\n".encode("utf-8")
    )
    parts.append(wav_bytes)
    parts.append(f"\r\n--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


class SpeechTranscriber:
    """Lightweight speech-to-text router (local URL -> Gemini 3.5 Flash-Lite -> faster-whisper)."""

    def __init__(
        self,
        engine: str = "auto",
        *,
        url: str = "",
        model: str = "",
        api_key: str = "",
    ) -> None:
        self.engine = engine.strip().lower() or "auto"
        self.url = url or os.environ.get("WATERDIVE_STT_URL", "")
        self.model = model or os.environ.get("WATERDIVE_STT_MODEL", "whisper-1")
        self.api_key = api_key or os.environ.get("WATERDIVE_STT_API_KEY", "")
        self._whisper_model = None

    @property
    def active_engine(self) -> str:
        if self.engine == "auto":
            return detect_available_stt(stt_url=self.url or None)
        return self.engine

    def transcribe(self, wav_bytes: bytes) -> str:
        """Transcribe WAV audio bytes into text."""
        if not wav_bytes:
            return ""
        eng = self.active_engine
        if eng in {"local", "local-url"}:
            return self._transcribe_local_url(wav_bytes)
        if eng == "gemini":
            return self._transcribe_gemini(wav_bytes)
        if eng == "faster-whisper":
            return self._transcribe_faster_whisper(wav_bytes)
        raise RuntimeError(
            "No STT engine is configured. Set WATERDIVE_STT_URL to your local transcription server "
            "(e.g. whisper.cpp / Speaches / LocalAI), set GEMINI_API_KEY, or install `faster-whisper`."
        )

    def _transcribe_local_url(self, wav_bytes: bytes) -> str:
        import json
        import urllib.error
        import urllib.request

        endpoint = normalize_stt_url(self.url)
        body, content_type = _encode_multipart_audio(wav_bytes, model=self.model)
        headers = {
            "Content-Type": content_type,
            "Accept": "application/json",
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        req = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8", errors="replace").strip()
        except urllib.error.HTTPError as exc:
            err_body = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace")[:300]
            except Exception:
                pass
            raise RuntimeError(f"Local STT HTTP {exc.code} from {endpoint}: {err_body or exc.reason}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"Could not reach local STT server at {endpoint} ({exc.reason}). "
                "Start your local Whisper/transcription server or check WATERDIVE_STT_URL."
            ) from exc

        try:
            data = json.loads(raw)
            if isinstance(data, dict):
                return str(data.get("text") or "").strip()
        except Exception:
            pass
        return raw

    def _transcribe_gemini(self, wav_bytes: bytes) -> str:
        from google import genai
        from google.genai import types

        client = genai.Client()
        model_name = os.environ.get("WATERDIVE_GEMINI_STT_MODEL", "gemini-3.5-flash-lite")
        resp = client.models.generate_content(
            model=model_name,
            contents=[
                "Transcribe the user's speech accurately and concisely. Return only the spoken words with no commentary.",
                types.Part.from_bytes(data=wav_bytes, mime_type="audio/wav"),
            ],
        )
        return (getattr(resp, "text", "") or "").strip()

    def _transcribe_faster_whisper(self, wav_bytes: bytes) -> str:
        from faster_whisper import WhisperModel

        if self._whisper_model is None:
            model_size = os.environ.get("WATERDIVE_WHISPER_MODEL", "tiny.en")
            self._whisper_model = WhisperModel(model_size, device="cpu", compute_type="int8")
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            tf.write(wav_bytes)
            tmp = tf.name
        try:
            segments, _info = self._whisper_model.transcribe(tmp, vad_filter=True)
            return " ".join(seg.text.strip() for seg in segments).strip()
        finally:
            Path(tmp).unlink(missing_ok=True)
