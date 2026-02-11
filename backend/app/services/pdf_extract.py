import logging
from pathlib import Path
from typing import List, Dict

import pypdf
import pdfplumber

logger = logging.getLogger(__name__)


def extract_text_pypdf(file_path: str) -> List[Dict]:
    """Extract text from PDF using pypdf. Returns list of {page_number, text}."""
    pages = []
    try:
        reader = pypdf.PdfReader(file_path)
        for i, page in enumerate(reader.pages):
            text = page.extract_text() or ""
            pages.append({"page_number": i + 1, "text": text.strip()})
    except Exception as e:
        logger.error(f"pypdf extraction failed: {e}")
    return pages


def extract_text_pdfplumber(file_path: str) -> List[Dict]:
    """Extract text from PDF using pdfplumber (better for tables). Returns list of {page_number, text}."""
    pages = []
    try:
        with pdfplumber.open(file_path) as pdf:
            for i, page in enumerate(pdf.pages):
                text = page.extract_text() or ""
                pages.append({"page_number": i + 1, "text": text.strip()})
    except Exception as e:
        logger.error(f"pdfplumber extraction failed: {e}")
    return pages


def extract_pdf_text(file_path: str) -> List[Dict]:
    """
    Try pypdf first, fall back to pdfplumber if text yield is low.
    Returns list of {page_number: int, text: str}.
    """
    pages = extract_text_pypdf(file_path)

    if not pages:
        logger.info("pypdf returned no pages, trying pdfplumber")
        pages = extract_text_pdfplumber(file_path)
        return pages

    total_chars = sum(len(p["text"]) for p in pages)
    avg_chars = total_chars / len(pages) if pages else 0

    if avg_chars < 100:
        logger.info(f"pypdf avg chars/page={avg_chars:.0f}, trying pdfplumber")
        plumber_pages = extract_text_pdfplumber(file_path)
        plumber_total = sum(len(p["text"]) for p in plumber_pages)
        if plumber_total > total_chars:
            logger.info("pdfplumber yielded more text, using it")
            return plumber_pages

    return pages


def get_pdf_page_count(file_path: str) -> int:
    """Get total number of pages in a PDF."""
    try:
        reader = pypdf.PdfReader(file_path)
        return len(reader.pages)
    except Exception as e:
        logger.error(f"Failed to get page count: {e}")
        return 0
