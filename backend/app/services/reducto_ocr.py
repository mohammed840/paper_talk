import logging
from typing import List, Dict, Optional

import httpx

from app.config import settings

logger = logging.getLogger(__name__)

REDUCTO_API_URL = "https://platform.reducto.ai/parse"


async def ocr_pdf_with_reducto(file_path: str) -> Optional[List[Dict]]:
    """
    Send a PDF to Reducto for OCR/structured extraction.
    Returns list of {page_number: int, text: str} or None on failure.
    """
    if not settings.REDUCTO_API_KEY:
        logger.warning("REDUCTO_API_KEY not set, skipping OCR")
        return None

    try:
        async with httpx.AsyncClient(timeout=120.0) as client:
            with open(file_path, "rb") as f:
                response = await client.post(
                    REDUCTO_API_URL,
                    headers={"Authorization": f"Bearer {settings.REDUCTO_API_KEY}"},
                    files={"file": (file_path.split("/")[-1], f, "application/pdf")},
                    data={"output_mode": "text"},
                )

            if response.status_code != 200:
                logger.error(f"Reducto API error {response.status_code}: {response.text[:500]}")
                return None

            data = response.json()
            pages = []

            result = data.get("result", data)
            if isinstance(result, list):
                for i, item in enumerate(result):
                    text = ""
                    if isinstance(item, dict):
                        text = item.get("text", "") or item.get("content", "")
                    elif isinstance(item, str):
                        text = item
                    pages.append({"page_number": i + 1, "text": text.strip()})
            elif isinstance(result, dict):
                chunks = result.get("chunks", []) or result.get("pages", [])
                for i, chunk in enumerate(chunks):
                    if isinstance(chunk, dict):
                        text = chunk.get("text", "") or chunk.get("content", "")
                        page_num = chunk.get("page", i + 1)
                    else:
                        text = str(chunk)
                        page_num = i + 1
                    pages.append({"page_number": page_num, "text": text.strip()})

            if pages:
                logger.info(f"Reducto OCR returned {len(pages)} pages")
                return pages
            else:
                logger.warning("Reducto returned no parseable pages")
                return None

    except Exception as e:
        logger.error(f"Reducto OCR failed: {e}")
        return None


def needs_ocr(pages: List[Dict], min_chars: int = None, threshold: float = None) -> bool:
    """
    Heuristic: if a significant fraction of pages have very little text,
    we should try OCR.
    """
    if not pages:
        return True

    min_chars = min_chars or settings.MIN_CHARS_PER_PAGE_FOR_OCR
    threshold = threshold or settings.OCR_PAGE_THRESHOLD

    low_text_pages = sum(1 for p in pages if len(p.get("text", "")) < min_chars)
    ratio = low_text_pages / len(pages)

    if ratio >= threshold:
        logger.info(f"OCR needed: {low_text_pages}/{len(pages)} pages below {min_chars} chars (ratio={ratio:.2f})")
        return True
    return False
