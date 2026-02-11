import logging
import uuid
from pathlib import Path
from typing import Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

ELEVENLABS_BASE = "https://api.elevenlabs.io/v1"


async def speech_to_text(audio_data: bytes, content_type: str = "audio/webm") -> str:
    """
    Send audio to ElevenLabs STT and return transcribed text.
    """
    if not settings.ELEVENLABS_API_KEY:
        raise ValueError("ELEVENLABS_API_KEY is not set")

    ext_map = {
        "audio/webm": "webm",
        "audio/wav": "wav",
        "audio/mpeg": "mp3",
        "audio/mp4": "m4a",
        "audio/ogg": "ogg",
    }
    ext = ext_map.get(content_type, "webm")
    filename = f"recording.{ext}"

    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            f"{ELEVENLABS_BASE}/speech-to-text",
            headers={"xi-api-key": settings.ELEVENLABS_API_KEY},
            files={"file": (filename, audio_data, content_type)},
            data={"model_id": "scribe_v1"},
        )

        if response.status_code != 200:
            error = response.text[:500]
            logger.error(f"ElevenLabs STT error {response.status_code}: {error}")
            raise RuntimeError(f"ElevenLabs STT error: {error}")

        data = response.json()
        text = data.get("text", "")
        if not text:
            logger.warning(f"ElevenLabs STT returned empty text. Response: {data}")
        return text


async def text_to_speech(
    text: str,
    voice_id: Optional[str] = None,
    model_id: str = "eleven_multilingual_v2",
) -> str:
    """
    Convert text to speech using ElevenLabs TTS.
    Returns the path to the saved audio file.
    """
    if not settings.ELEVENLABS_API_KEY:
        raise ValueError("ELEVENLABS_API_KEY is not set")

    voice_id = voice_id or settings.ELEVENLABS_VOICE_ID

    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            f"{ELEVENLABS_BASE}/text-to-speech/{voice_id}",
            headers={
                "xi-api-key": settings.ELEVENLABS_API_KEY,
                "Content-Type": "application/json",
            },
            json={
                "text": text,
                "model_id": model_id,
                "voice_settings": {
                    "stability": 0.5,
                    "similarity_boost": 0.75,
                },
            },
        )

        if response.status_code != 200:
            error = response.text[:500]
            logger.error(f"ElevenLabs TTS error {response.status_code}: {error}")
            raise RuntimeError(f"ElevenLabs TTS error: {error}")

        audio_filename = f"{uuid.uuid4().hex}.mp3"
        audio_path = settings.audio_path / audio_filename

        audio_path.write_bytes(response.content)
        logger.info(f"TTS audio saved: {audio_path}")

        return audio_filename
