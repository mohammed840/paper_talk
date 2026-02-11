import logging

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import Paper, PageText
from app.schemas import TTSRequest, TTSResponse
from app.services.groq_tts import text_to_speech
from app.services.audio_utils import get_audio_url

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["speech"])


@router.post("/tts", response_model=TTSResponse)
async def tts_endpoint(req: TTSRequest):
    """Convert text to speech using Groq TTS."""
    if not req.text.strip():
        raise HTTPException(status_code=400, detail="Text is required")

    try:
        audio_filename = text_to_speech(req.text)
    except Exception as e:
        logger.error(f"TTS failed: {e}")
        raise HTTPException(status_code=500, detail=f"TTS failed: {e}")

    return TTSResponse(audio_url=get_audio_url(audio_filename))


@router.get("/tts/page/{paper_id}/{page_number}")
async def tts_page_endpoint(
    paper_id: int,
    page_number: int,
    db: AsyncSession = Depends(get_db),
):
    """
    Get TTS audio for a specific page of a paper.
    Returns the page text and audio URL for sequential reading.
    """
    paper = await db.get(Paper, paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    if page_number < 1 or page_number > paper.total_pages:
        raise HTTPException(status_code=400, detail=f"Invalid page number (1-{paper.total_pages})")

    result = await db.execute(
        select(PageText).where(
            PageText.paper_id == paper_id,
            PageText.page_number == page_number,
        )
    )
    page_text = result.scalar_one_or_none()

    if not page_text or not page_text.text.strip():
        raise HTTPException(status_code=404, detail=f"No text found for page {page_number}")

    text = page_text.text.strip()

    try:
        audio_filename = text_to_speech(text)
    except Exception as e:
        logger.error(f"Page TTS failed: {e}")
        raise HTTPException(status_code=500, detail=f"TTS failed: {e}")

    return {
        "audio_url": get_audio_url(audio_filename),
        "text": text,
        "page_number": page_number,
        "total_pages": paper.total_pages,
    }
