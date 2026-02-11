import logging
import uuid
from pathlib import Path

import httpx
from fastapi import APIRouter, UploadFile, File, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from bs4 import BeautifulSoup

from app.db import get_db
from app.models import Paper
from app.schemas import UploadURLRequest, PaperResponse
from app.config import settings

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["upload"])


@router.post("/upload", response_model=PaperResponse)
async def upload_paper(
    file: UploadFile = File(None),
    db: AsyncSession = Depends(get_db),
):
    """Upload a PDF file."""
    if file is None:
        raise HTTPException(status_code=400, detail="No file provided. Use multipart form with 'file' field.")

    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    content = await file.read()
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="Empty file.")

    safe_name = f"{uuid.uuid4().hex}_{file.filename}"
    file_path = settings.pdfs_path / safe_name
    file_path.write_bytes(content)

    paper = Paper(
        title=file.filename.replace(".pdf", "").replace("_", " ").replace("-", " "),
        filename=file.filename,
        file_path=str(file_path),
        status="processing",
    )
    db.add(paper)
    await db.commit()
    await db.refresh(paper)

    logger.info(f"Uploaded paper {paper.id}: {file.filename} ({len(content)} bytes)")
    return paper


@router.post("/upload_url", response_model=PaperResponse)
async def upload_from_url(
    req: UploadURLRequest,
    db: AsyncSession = Depends(get_db),
):
    """Upload a paper from a URL. If it's a PDF URL, download it. Otherwise, fetch HTML."""
    url = req.url.strip()
    if not url:
        raise HTTPException(status_code=400, detail="URL is required.")

    try:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
            response = await client.get(url)
            response.raise_for_status()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to fetch URL: {e}")

    content_type = response.headers.get("content-type", "")
    content = response.content

    if "application/pdf" in content_type or url.lower().endswith(".pdf"):
        safe_name = f"{uuid.uuid4().hex}_downloaded.pdf"
        file_path = settings.pdfs_path / safe_name
        file_path.write_bytes(content)

        paper = Paper(
            title="Downloaded PDF",
            filename=safe_name,
            source_url=url,
            file_path=str(file_path),
            status="processing",
        )
    else:
        soup = BeautifulSoup(content, "html.parser")
        title = soup.title.string if soup.title else "Web Article"
        text = soup.get_text(separator="\n", strip=True)

        safe_name = f"{uuid.uuid4().hex}_article.txt"
        file_path = settings.pdfs_path / safe_name
        file_path.write_text(text, encoding="utf-8")

        paper = Paper(
            title=title[:500],
            filename=safe_name,
            source_url=url,
            file_path=str(file_path),
            status="processing",
        )

    db.add(paper)
    await db.commit()
    await db.refresh(paper)

    logger.info(f"Uploaded paper {paper.id} from URL: {url}")
    return paper
