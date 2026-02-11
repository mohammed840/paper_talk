import logging

from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import Paper, PageText, Chunk
from app.schemas import PaperResponse, ProcessResponse
from app.services.pdf_extract import extract_pdf_text, get_pdf_page_count
from app.services.reducto_ocr import needs_ocr, ocr_pdf_with_reducto
from app.services.chunking import chunk_pages
from app.services.faiss_index import build_index

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["papers"])


async def _process_paper(paper_id: int):
    """Background task to process a paper: extract text, chunk, embed, index."""
    from app.db import async_session

    async with async_session() as db:
        paper = await db.get(Paper, paper_id)
        if not paper:
            logger.error(f"Paper {paper_id} not found for processing")
            return

        try:
            file_path = paper.file_path

            if file_path.endswith(".txt"):
                text = open(file_path, "r", encoding="utf-8").read()
                paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
                pages_data = []
                chars_per_page = 3000
                current_page = 1
                current_text = ""
                for para in paragraphs:
                    if len(current_text) + len(para) > chars_per_page and current_text:
                        pages_data.append({"page_number": current_page, "text": current_text.strip()})
                        current_page += 1
                        current_text = ""
                    current_text += para + "\n\n"
                if current_text.strip():
                    pages_data.append({"page_number": current_page, "text": current_text.strip()})
            else:
                pages_data = extract_pdf_text(file_path)
                total_pages = get_pdf_page_count(file_path)
                paper.total_pages = total_pages

                if needs_ocr(pages_data):
                    logger.info(f"Paper {paper_id}: triggering Reducto OCR")
                    ocr_pages = await ocr_pdf_with_reducto(file_path)
                    if ocr_pages:
                        ocr_map = {p["page_number"]: p["text"] for p in ocr_pages}
                        for page in pages_data:
                            pn = page["page_number"]
                            if pn in ocr_map and len(ocr_map[pn]) > len(page["text"]):
                                page["text"] = ocr_map[pn]
                                page["ocr_used"] = True

            if not paper.total_pages:
                paper.total_pages = len(pages_data)

            for page_data in pages_data:
                pt = PageText(
                    paper_id=paper_id,
                    page_number=page_data["page_number"],
                    text=page_data["text"],
                    ocr_used=1 if page_data.get("ocr_used") else 0,
                )
                db.add(pt)

            chunks_data = chunk_pages(pages_data)

            for chunk_data in chunks_data:
                chunk = Chunk(
                    paper_id=paper_id,
                    chunk_index=chunk_data["chunk_index"],
                    text=chunk_data["text"],
                    page_start=chunk_data["page_start"],
                    page_end=chunk_data["page_end"],
                )
                db.add(chunk)

            await db.commit()

            num_indexed = await build_index(paper_id, chunks_data)

            paper.status = "ready"
            await db.commit()

            logger.info(
                f"Paper {paper_id} processed: {len(pages_data)} pages, "
                f"{len(chunks_data)} chunks, {num_indexed} indexed"
            )

        except Exception as e:
            logger.exception(f"Error processing paper {paper_id}: {e}")
            paper.status = "error"
            paper.error_message = str(e)[:1000]
            await db.commit()


@router.post("/papers/{paper_id}/process", response_model=ProcessResponse)
async def process_paper(
    paper_id: int,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
):
    """Trigger processing of an uploaded paper."""
    paper = await db.get(Paper, paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")

    if paper.status == "ready":
        chunk_count = (await db.execute(
            select(Chunk).where(Chunk.paper_id == paper_id)
        )).scalars().all()
        return ProcessResponse(
            status="ready",
            total_pages=paper.total_pages,
            total_chunks=len(chunk_count),
            message="Paper already processed",
        )

    paper.status = "processing"
    await db.commit()

    background_tasks.add_task(_process_paper, paper_id)

    return ProcessResponse(
        status="processing",
        message="Processing started",
    )


@router.get("/papers", response_model=list[PaperResponse])
async def list_papers(
    db: AsyncSession = Depends(get_db),
):
    """List all uploaded papers, newest first."""
    result = await db.execute(
        select(Paper).order_by(Paper.created_at.desc())
    )
    return result.scalars().all()


@router.get("/papers/{paper_id}", response_model=PaperResponse)
async def get_paper(
    paper_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Get paper metadata and status."""
    paper = await db.get(Paper, paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    return paper


@router.get("/papers/{paper_id}/chats")
async def list_paper_chats(
    paper_id: int,
    db: AsyncSession = Depends(get_db),
):
    """List all chats for a paper, newest first."""
    from app.models import Chat, ChatMessage
    result = await db.execute(
        select(Chat).where(Chat.paper_id == paper_id).order_by(Chat.created_at.desc())
    )
    chats = result.scalars().all()

    chat_list = []
    for chat in chats:
        # Get first user message as preview
        msg_result = await db.execute(
            select(ChatMessage)
            .where(ChatMessage.chat_id == chat.id, ChatMessage.role == "user")
            .order_by(ChatMessage.created_at)
            .limit(1)
        )
        first_msg = msg_result.scalar_one_or_none()
        preview = first_msg.content[:80] if first_msg else "Empty chat"

        # Count messages
        count_result = await db.execute(
            select(ChatMessage).where(ChatMessage.chat_id == chat.id)
        )
        msg_count = len(count_result.scalars().all())

        chat_list.append({
            "id": chat.id,
            "preview": preview,
            "message_count": msg_count,
            "created_at": chat.created_at.isoformat() if chat.created_at else None,
        })

    return chat_list


@router.get("/chats/{chat_id}/messages")
async def get_chat_messages(
    chat_id: int,
    db: AsyncSession = Depends(get_db),
):
    """Load all messages from a previous chat."""
    import json
    from app.models import Chat, ChatMessage
    chat = await db.get(Chat, chat_id)
    if not chat:
        raise HTTPException(status_code=404, detail="Chat not found")

    result = await db.execute(
        select(ChatMessage)
        .where(ChatMessage.chat_id == chat_id)
        .order_by(ChatMessage.created_at)
    )
    messages = result.scalars().all()

    return {
        "chat_id": chat.id,
        "paper_id": chat.paper_id,
        "messages": [
            {
                "role": msg.role,
                "content": msg.content,
                "citations": json.loads(msg.citations_json) if msg.citations_json else [],
                "audio_url": msg.audio_url,
            }
            for msg in messages
        ],
    }
