import logging
import uuid
from pathlib import Path

from app.config import settings

logger = logging.getLogger(__name__)


def save_audio_upload(audio_data: bytes, extension: str = "webm") -> Path:
    """Save uploaded audio data to storage and return the file path."""
    filename = f"upload_{uuid.uuid4().hex}.{extension}"
    filepath = settings.audio_path / filename
    filepath.write_bytes(audio_data)
    logger.info(f"Saved uploaded audio: {filepath} ({len(audio_data)} bytes)")
    return filepath


def get_audio_url(filename: str) -> str:
    """Get the public URL for an audio file (relative so it works behind proxies)."""
    return f"/storage/audio/{filename}"


def cleanup_old_audio(max_age_hours: int = 24):
    """Remove audio files older than max_age_hours."""
    import time
    cutoff = time.time() - (max_age_hours * 3600)
    audio_dir = settings.audio_path
    removed = 0
    for f in audio_dir.glob("*"):
        if f.is_file() and f.stat().st_mtime < cutoff:
            f.unlink()
            removed += 1
    if removed:
        logger.info(f"Cleaned up {removed} old audio files")
