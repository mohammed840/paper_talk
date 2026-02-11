import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import Paper, Chat, ChatMessage
from app.schemas import ChatRequest, ChatResponse, Citation
from app.services.rag import rag_answer, rag_answer_stream

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
async def chat_with_paper(
    req: ChatRequest,
    db: AsyncSession = Depends(get_db),
):
    """Send a text message and get a grounded answer with citations."""
    paper = await db.get(Paper, req.paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    if paper.status != "ready":
        raise HTTPException(status_code=400, detail=f"Paper is not ready (status: {paper.status})")

    if req.chat_id:
        chat = await db.get(Chat, req.chat_id)
        if not chat or chat.paper_id != req.paper_id:
            raise HTTPException(status_code=404, detail="Chat not found")
    else:
        chat = Chat(paper_id=req.paper_id)
        db.add(chat)
        await db.commit()
        await db.refresh(chat)

    chat_history = []
    if req.chat_id:
        result = await db.execute(
            select(ChatMessage)
            .where(ChatMessage.chat_id == chat.id)
            .order_by(ChatMessage.created_at)
        )
        messages = result.scalars().all()
        for msg in messages[-10:]:
            chat_history.append({"role": msg.role, "content": msg.content})

    mode = "ask"
    msg_lower = req.message.lower().strip()
    if msg_lower.startswith("summarize page") or msg_lower.startswith("summarise page"):
        mode = "summarize_page"
    elif msg_lower.startswith("summarize section") or msg_lower.startswith("summarise section"):
        mode = "summarize_section"
    elif "contributions" in msg_lower and "limitations" in msg_lower:
        mode = "contributions"
    elif msg_lower in ("extract contributions", "contributions and limitations", "extract contributions and limitations"):
        mode = "contributions"

    answer, citations, retrieved = await rag_answer(
        paper_id=req.paper_id,
        query=req.message,
        chat_history=chat_history,
        current_page=req.current_page,
        mode=mode,
        clip_context=req.clip_context,
    )

    user_msg = ChatMessage(
        chat_id=chat.id,
        role="user",
        content=req.message,
    )
    db.add(user_msg)

    assistant_msg = ChatMessage(
        chat_id=chat.id,
        role="assistant",
        content=answer,
        citations_json=json.dumps([c.model_dump() for c in citations]),
    )
    db.add(assistant_msg)
    await db.commit()

    return ChatResponse(
        chat_id=chat.id,
        answer=answer,
        citations=citations,
        retrieved=retrieved,
    )


@router.post("/chat/stream")
async def chat_stream(
    req: ChatRequest,
    db: AsyncSession = Depends(get_db),
):
    """Stream chat response via SSE."""
    paper = await db.get(Paper, req.paper_id)
    if not paper:
        raise HTTPException(status_code=404, detail="Paper not found")
    if paper.status != "ready":
        raise HTTPException(status_code=400, detail=f"Paper is not ready (status: {paper.status})")

    if req.chat_id:
        chat = await db.get(Chat, req.chat_id)
        if not chat or chat.paper_id != req.paper_id:
            raise HTTPException(status_code=404, detail="Chat not found")
    else:
        chat = Chat(paper_id=req.paper_id)
        db.add(chat)
        await db.commit()
        await db.refresh(chat)

    chat_history = []
    if req.chat_id:
        result = await db.execute(
            select(ChatMessage)
            .where(ChatMessage.chat_id == chat.id)
            .order_by(ChatMessage.created_at)
        )
        messages = result.scalars().all()
        for msg in messages[-10:]:
            chat_history.append({"role": msg.role, "content": msg.content})

    mode = "ask"
    msg_lower = req.message.lower().strip()
    if msg_lower.startswith("summarize page") or msg_lower.startswith("summarise page"):
        mode = "summarize_page"
    elif msg_lower.startswith("summarize section") or msg_lower.startswith("summarise section"):
        mode = "summarize_section"
    elif "contributions" in msg_lower and "limitations" in msg_lower:
        mode = "contributions"
    elif msg_lower in ("extract contributions", "contributions and limitations", "extract contributions and limitations"):
        mode = "contributions"

    # Save user message now
    user_msg = ChatMessage(chat_id=chat.id, role="user", content=req.message)
    db.add(user_msg)
    await db.commit()

    chat_id = chat.id

    async def event_generator():
        full_answer = ""
        # Send chat_id first
        yield f"data: {json.dumps({'type': 'chat_id', 'chat_id': chat_id})}\n\n"

        try:
            async for token in rag_answer_stream(
                paper_id=req.paper_id,
                query=req.message,
                chat_history=chat_history,
                current_page=req.current_page,
                mode=mode,
                clip_context=req.clip_context,
            ):
                full_answer += token
                yield f"data: {json.dumps({'type': 'token', 'content': token})}\n\n"
        except Exception as e:
            logger.error(f"Stream error: {e}")
            yield f"data: {json.dumps({'type': 'error', 'content': str(e)})}\n\n"

        # Parse citations from the full answer
        from app.services.rag import parse_citations
        citations = parse_citations(full_answer)
        citations_data = [c.model_dump() for c in citations]

        # Send citations
        yield f"data: {json.dumps({'type': 'citations', 'citations': citations_data})}\n\n"

        # Send done signal
        yield f"data: {json.dumps({'type': 'done'})}\n\n"

        # Save assistant message to DB
        from app.db import async_session
        async with async_session() as save_db:
            assistant_msg = ChatMessage(
                chat_id=chat_id,
                role="assistant",
                content=full_answer,
                citations_json=json.dumps(citations_data),
            )
            save_db.add(assistant_msg)
            await save_db.commit()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
