import logging
from typing import List, Dict

from app.config import settings

logger = logging.getLogger(__name__)


def chunk_pages(pages: List[Dict], chunk_size: int = None, chunk_overlap: int = None) -> List[Dict]:
    """
    Chunk page texts into overlapping segments with metadata.
    Each page dict has {page_number: int, text: str}.
    Returns list of {chunk_index, text, page_start, page_end}.
    """
    chunk_size = chunk_size or settings.CHUNK_SIZE
    chunk_overlap = chunk_overlap or settings.CHUNK_OVERLAP

    if not pages:
        return []

    sorted_pages = sorted(pages, key=lambda p: p["page_number"])

    annotated_chars: List[Dict] = []
    for page in sorted_pages:
        page_num = page["page_number"]
        text = page.get("text", "")
        if not text:
            continue
        for ch in text:
            annotated_chars.append({"char": ch, "page": page_num})
        annotated_chars.append({"char": "\n", "page": page_num})

    if not annotated_chars:
        return []

    chunks = []
    chunk_index = 0
    start = 0

    while start < len(annotated_chars):
        end = min(start + chunk_size, len(annotated_chars))

        chunk_text = "".join(ac["char"] for ac in annotated_chars[start:end])
        page_start = annotated_chars[start]["page"]
        page_end = annotated_chars[end - 1]["page"]

        chunk_text = chunk_text.strip()
        if chunk_text:
            chunks.append({
                "chunk_index": chunk_index,
                "text": chunk_text,
                "page_start": page_start,
                "page_end": page_end,
            })
            chunk_index += 1

        if end >= len(annotated_chars):
            break

        start = end - chunk_overlap
        if start <= (end - chunk_size):
            start = end

    logger.info(f"Created {len(chunks)} chunks from {len(sorted_pages)} pages")
    return chunks


def format_citation(page: int, quote: str, max_quote_len: int = 120) -> Dict:
    """Format a citation dict with page number and truncated quote."""
    if len(quote) > max_quote_len:
        quote = quote[:max_quote_len].rsplit(" ", 1)[0] + "..."
    return {"page": page, "quote": quote.strip()}
