import logging
import uuid
from pathlib import Path

from groq import Groq

from app.config import settings

logger = logging.getLogger(__name__)


def text_to_speech(text: str, voice: str = "autumn") -> str:
    """
    Convert text to speech using Groq TTS (canopylabs/orpheus-v1-english).
    Returns the filename of the saved audio file.
    """
    if not settings.GROQ_API_KEY:
        raise ValueError("GROQ_API_KEY is not set")

    client = Groq(api_key=settings.GROQ_API_KEY)

    audio_filename = f"{uuid.uuid4().hex}.wav"
    audio_path = settings.audio_path / audio_filename

    response = client.audio.speech.create(
        model="canopylabs/orpheus-v1-english",
        voice="autumn",
        response_format="wav",
        input=text[:4000],
    )
    response.write_to_file(str(audio_path))

    logger.info(f"Groq TTS audio saved: {audio_path}")
    return audio_filename
