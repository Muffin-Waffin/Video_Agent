from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
import os
from pathlib import Path
import subprocess
import tempfile
from typing import Iterator

import httpx
import soundfile as sf

_ELEVENLABS_API_KEY: ContextVar[str | None] = ContextVar("elevenlabs_api_key", default=None)

DEFAULT_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb")
DEFAULT_MODEL_ID = os.getenv("ELEVENLABS_MODEL_ID", "eleven_multilingual_v2")


@contextmanager
def use_elevenlabs_api_key(api_key: str | None) -> Iterator[None]:
    """Scope a per-request ElevenLabs API key to the current execution context."""
    cleaned = api_key.strip() if api_key else None
    token = _ELEVENLABS_API_KEY.set(cleaned or None)
    try:
        yield
    finally:
        _ELEVENLABS_API_KEY.reset(token)


def get_elevenlabs_api_key() -> str | None:
    """Return the active ElevenLabs API key from context or environment."""
    return (_ELEVENLABS_API_KEY.get() or os.getenv("ELEVENLABS_API_KEY") or "").strip() or None


def generate_audio(
    text: str,
    output_path: str | Path | None = None,
    voice_id: str | None = None,
) -> dict[str, str]:
    """Generate narration audio via ElevenLabs API and write a WAV file."""
    api_key = get_elevenlabs_api_key()
    if not api_key:
        raise RuntimeError(
            "Missing ElevenLabs API key. Set ELEVENLABS_API_KEY in .env or add it in the Config tab."
        )

    resolved_path = (
        Path(output_path)
        if output_path is not None
        else Path(__file__).parent / "output" / "output.wav"
    )
    resolved_path.parent.mkdir(parents=True, exist_ok=True)

    vid = voice_id or DEFAULT_VOICE_ID
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{vid}?output_format=mp3_44100_128"

    with httpx.Client(timeout=120.0) as client:
        resp = client.post(
            url,
            headers={
                "xi-api-key": api_key,
                "Content-Type": "application/json",
            },
            json={
                "text": text,
                "model_id": DEFAULT_MODEL_ID,
            },
        )
    if resp.status_code != 200:
        body_lower = resp.text.lower()
        if resp.status_code in (402, 429) or any(
            kw in body_lower for kw in ("quota", "credit", "limit", "exceeded", "too_many")
        ):
            raise RuntimeError(
                f"ElevenLabs API key quota exhausted or rate-limited ({resp.status_code}). "
                "Please add a new ElevenLabs API key in Config or try again later."
            )
        raise RuntimeError(f"ElevenLabs TTS error ({resp.status_code}): {resp.text[:300]}")

    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
        tmp.write(resp.content)
        tmp_mp3 = Path(tmp.name)

    try:
        proc = subprocess.run(
            ["ffmpeg", "-y", "-i", str(tmp_mp3), "-ar", "44100", "-ac", "1", str(resolved_path)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg failed converting ElevenLabs audio: {proc.stderr[-300:]}")
    finally:
        tmp_mp3.unlink(missing_ok=True)

    info = sf.info(str(resolved_path))
    return {
        "filename": resolved_path.name,
        "filePath": str(resolved_path),
        "audio_duration": str(info.duration),
    }
