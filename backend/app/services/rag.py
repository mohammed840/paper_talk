import json
import logging
import re
from typing import List, Dict, Optional, Tuple

from app.services.faiss_index import search_index, get_chunks_by_page, get_all_chunks
from app.services.openrouter_client import grounded_answer, grounded_answer_stream
from app.schemas import Citation, RetrievedChunk

logger = logging.getLogger(__name__)


def parse_citations(answer: str) -> List[Citation]:
    """
    Extract citations from the answer text.
    Expected format: [Page X: "quote"] or [Page X: 'quote'] or [Page X: quote]
    """
    citations = []
    seen = set()
    matched_spans = set()

    patterns = [
        r'\[Page\s+(\d+):\s*["\u201c](.+?)["\u201d]\]',
        r'\[Page\s+(\d+):\s*\'(.+?)\'\]',
        r'\[p\.?\s*(\d+):\s*["\u201c](.+?)["\u201d]\]',
        r'\[p\.?\s*(\d+):\s*\'(.+?)\'\]',
        r'\[Page\s+(\d+):\s*(.+?)\]',
        r'\[p\.?\s*(\d+):\s*(.+?)\]',
    ]

    for pattern in patterns:
        matches = re.finditer(pattern, answer, re.IGNORECASE)
        for match in matches:
            span = (match.start(), match.end())
            if any(s <= span[0] < e or s < span[1] <= e for s, e in matched_spans):
                continue
            matched_spans.add(span)
            page = int(match.group(1))
            quote = match.group(2).strip()
            key = (page, quote[:50])
            if key not in seen:
                seen.add(key)
                if len(quote) > 120:
                    quote = quote[:120].rsplit(" ", 1)[0] + "..."
                citations.append(Citation(page=page, quote=quote))

    return citations


async def rag_answer(
    paper_id: int,
    query: str,
    chat_history: List[Dict[str, str]] = None,
    current_page: Optional[int] = None,
    mode: str = "ask",
    top_k: int = None,
    clip_context: Optional[str] = None,
) -> Tuple[str, List[Citation], List[RetrievedChunk]]:
    """
    Full RAG pipeline: retrieve chunks -> generate grounded answer -> parse citations.
    Returns (answer_text, citations, retrieved_chunks).
    """
    raw_chunks = []

    if mode == "summarize_page" and current_page:
        # Direct page-based retrieval — no vector search needed
        raw_chunks = get_chunks_by_page(paper_id, current_page)
        logger.info(f"Page {current_page} direct retrieval: {len(raw_chunks)} chunks")

    elif mode == "contributions":
        # For contributions, we need broad coverage — use all chunks but cap it
        all_chunks = get_all_chunks(paper_id)
        # Pick intro (first ~3), conclusion/discussion (last ~5), and middle samples
        if len(all_chunks) <= 16:
            raw_chunks = all_chunks
        else:
            intro = all_chunks[:3]
            conclusion = all_chunks[-5:]
            # Also vector-search for contribution-related content
            searched = await search_index(paper_id, "contributions limitations results conclusions main findings", top_k=10)
            # Merge without duplicates
            seen_idx = set()
            for c in intro + conclusion + searched:
                ci = c.get("chunk_index")
                if ci not in seen_idx:
                    seen_idx.add(ci)
                    raw_chunks.append(c)
        logger.info(f"Contributions retrieval: {len(raw_chunks)} chunks")

    else:
        # Standard vector search for general questions
        effective_top_k = top_k or 12
        raw_chunks = await search_index(paper_id, query, top_k=effective_top_k)

        # If user is on a specific page, also pull in page-local chunks
        if current_page:
            page_chunks = get_chunks_by_page(paper_id, current_page)
            # Merge: page chunks first, then vector results (dedup)
            seen_idx = {c.get("chunk_index") for c in page_chunks}
            combined = list(page_chunks)
            for c in raw_chunks:
                if c.get("chunk_index") not in seen_idx:
                    seen_idx.add(c.get("chunk_index"))
                    combined.append(c)
            raw_chunks = combined[:16]

    if not raw_chunks:
        return (
            "I couldn't find relevant content in the paper. The document may not have been processed yet.",
            [],
            [],
        )

    retrieved = []
    for chunk in raw_chunks:
        preview = chunk["text"][:200] + "..." if len(chunk["text"]) > 200 else chunk["text"]
        retrieved.append(RetrievedChunk(
            page_start=chunk["page_start"],
            page_end=chunk["page_end"],
            chunk_preview=preview,
            score=chunk.get("score", 0.0),
        ))

    answer = await grounded_answer(
        query=query,
        context_chunks=raw_chunks,
        chat_history=chat_history,
        current_page=current_page,
        mode=mode,
        clip_context=clip_context,
    )

    citations = parse_citations(answer)

    if not citations and raw_chunks:
        top_chunk = raw_chunks[0]
        snippet = top_chunk["text"][:80].strip()
        citations = [Citation(page=top_chunk["page_start"], quote=snippet)]
        logger.warning("No citations parsed from LLM response, added fallback citation")

    return answer, citations, retrieved


async def rag_answer_stream(
    paper_id: int,
    query: str,
    chat_history: List[Dict[str, str]] = None,
    current_page: Optional[int] = None,
    mode: str = "ask",
    top_k: int = None,
    clip_context: Optional[str] = None,
):
    """
    Streaming RAG pipeline: retrieve chunks -> stream grounded answer tokens.
    Yields tokens as they arrive from the LLM.
    """
    raw_chunks = []

    if mode == "summarize_page" and current_page:
        raw_chunks = get_chunks_by_page(paper_id, current_page)
    elif mode == "contributions":
        all_chunks = get_all_chunks(paper_id)
        if len(all_chunks) <= 16:
            raw_chunks = all_chunks
        else:
            intro = all_chunks[:3]
            conclusion = all_chunks[-5:]
            searched = await search_index(paper_id, "contributions limitations results conclusions main findings", top_k=10)
            seen_idx = set()
            for c in intro + conclusion + searched:
                ci = c.get("chunk_index")
                if ci not in seen_idx:
                    seen_idx.add(ci)
                    raw_chunks.append(c)
    else:
        effective_top_k = top_k or 12
        raw_chunks = await search_index(paper_id, query, top_k=effective_top_k)
        if current_page:
            page_chunks = get_chunks_by_page(paper_id, current_page)
            seen_idx = {c.get("chunk_index") for c in page_chunks}
            combined = list(page_chunks)
            for c in raw_chunks:
                if c.get("chunk_index") not in seen_idx:
                    seen_idx.add(c.get("chunk_index"))
                    combined.append(c)
            raw_chunks = combined[:16]

    if not raw_chunks:
        yield "I couldn't find relevant content in the paper. The document may not have been processed yet."
        return

    async for token in grounded_answer_stream(
        query=query,
        context_chunks=raw_chunks,
        chat_history=chat_history,
        current_page=current_page,
        mode=mode,
        clip_context=clip_context,
    ):
        yield token
