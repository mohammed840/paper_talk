import json
import logging
from typing import List, Dict, Optional, AsyncGenerator

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


async def chat_completion(
    messages: List[Dict[str, str]],
    model: Optional[str] = None,
    temperature: float = 0.3,
    max_tokens: int = 2048,
) -> str:
    """
    Call OpenRouter chat completion endpoint.
    messages: list of {role, content} dicts.
    Returns the assistant's response text.
    """
    model = model or settings.OPENROUTER_MODEL

    if not settings.OPENROUTER_API_KEY:
        raise ValueError("OPENROUTER_API_KEY is not set")

    payload = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }

    headers = {
        "Authorization": f"Bearer {settings.OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": settings.BASE_URL,
        "X-Title": "PaperTalk",
    }

    async with httpx.AsyncClient(timeout=120.0) as client:
        response = await client.post(
            f"{settings.OPENROUTER_BASE_URL}/chat/completions",
            headers=headers,
            json=payload,
        )

        if response.status_code != 200:
            error_text = response.text[:500]
            logger.error(f"OpenRouter API error {response.status_code}: {error_text}")
            raise RuntimeError(f"OpenRouter API error {response.status_code}: {error_text}")

        data = response.json()

        choices = data.get("choices", [])
        if not choices:
            logger.error(f"OpenRouter returned no choices: {data}")
            raise RuntimeError("OpenRouter returned no choices")

        content = choices[0].get("message", {}).get("content", "")
        if not content:
            logger.warning("OpenRouter returned empty content")

        return content


async def grounded_answer(
    query: str,
    context_chunks: List[Dict],
    chat_history: List[Dict[str, str]] = None,
    current_page: Optional[int] = None,
    mode: str = "ask",
    clip_context: Optional[str] = None,
) -> str:
    """
    Generate a grounded answer using retrieved chunks.
    mode: 'ask', 'summarize_page', 'summarize_section', 'contributions', 'general'
    """
    context_text = ""
    for i, chunk in enumerate(context_chunks):
        page_info = f"[Pages {chunk['page_start']}-{chunk['page_end']}]"
        context_text += f"\n--- Chunk {i+1} {page_info} ---\n{chunk['text']}\n"

    system_prompt = """You are PaperTalk, an AI research assistant. You answer questions about a research paper using ONLY the document excerpts provided below.

CITATION FORMAT — you MUST follow this exactly:
- After every factual claim, add a citation like: [Page 5: "exact words from the excerpt"]
- The quote inside the citation must be copied verbatim from the provided excerpts (10-80 characters).
- Every answer must have at least one citation.
- Use the page numbers shown in the chunk headers (e.g. [Pages 3-4] means content from pages 3 to 4).

MATH FORMAT — you MUST follow this exactly:
- ALL mathematical symbols, variables, equations, and expressions MUST be wrapped in LaTeX dollar-sign delimiters.
- Inline math: use single dollar signs, e.g. $\\Psi$, $H_v = \\Phi(I)$, $D_{<t}$, $q_t$.
- Display/block equations: use double dollar signs on their own line, e.g.
  $$d_t = \\Psi([H_v; D_{<t}])$$
- NEVER write bare LaTeX commands like \\Psi or \\Phi without dollar-sign delimiters.
- NEVER write math variables like H_v, d_t, N_d without dollar-sign delimiters.

FORMATTING RULES:
- Use Markdown for structure: ## for headings, **bold**, - for lists.
- Use proper paragraph breaks between sections.

ANSWERING RULES:
1. Read ALL the provided excerpts carefully before answering.
2. Synthesize information from multiple excerpts when relevant.
3. ONLY use information present in the excerpts. Never invent facts.
4. If the excerpts don't contain the answer, say: "I couldn't find that in the provided excerpts." and suggest which pages might help.
5. Be thorough — use all relevant excerpts, not just the first one.
6. Write clearly and concisely in an academic tone."""

    if mode == "summarize_page":
        user_instruction = f"Summarize everything in the excerpts that comes from page {current_page}. Cover all key points found on that page. Cite each point."
    elif mode == "summarize_section":
        user_instruction = f"Summarize the following section of the paper using the provided excerpts. Be thorough.\n\nUser request: {query}"
    elif mode == "contributions":
        user_instruction = "List the main contributions and limitations of this paper. For each, provide a citation. Be thorough — check all excerpts."
    else:
        user_instruction = query

    messages = [{"role": "system", "content": system_prompt}]

    if chat_history:
        for msg in chat_history[-6:]:
            messages.append(msg)

    clip_section = ""
    if clip_context:
        clip_section = f"""\n\n--- CLIPPED REGION (from page {current_page or '?'}) ---
The user selected a region of the PDF. Here is the OCR/analysis output from that region:
{clip_context}
--- END CLIPPED REGION ---

Use BOTH the paper excerpts AND the clipped region content to answer. Explain the clipped content (chart, table, figure, equation) in the context of the full paper."""

    user_content = f"""Here are excerpts from the paper:
{context_text}{clip_section}

User question: {user_instruction}

Answer using the excerpts above{' and the clipped region' if clip_context else ''}. Cite every claim as [Page X: "quote"]. Remember: wrap ALL math in $...$ or $$...$$ delimiters."""

    messages.append({"role": "user", "content": user_content})

    return await chat_completion(messages)


async def grounded_answer_stream(
    query: str,
    context_chunks: List[Dict],
    chat_history: List[Dict[str, str]] = None,
    current_page: Optional[int] = None,
    mode: str = "ask",
    clip_context: Optional[str] = None,
) -> AsyncGenerator[str, None]:
    """
    Streaming version of grounded_answer. Yields tokens as they arrive.
    """
    context_text = ""
    for i, chunk in enumerate(context_chunks):
        page_info = f"[Pages {chunk['page_start']}-{chunk['page_end']}]"
        context_text += f"\n--- Chunk {i+1} {page_info} ---\n{chunk['text']}\n"

    system_prompt = """You are PaperTalk, an AI research assistant. You answer questions about a research paper using ONLY the document excerpts provided below.

CITATION FORMAT — you MUST follow this exactly:
- After every factual claim, add a citation like: [Page 5: "exact words from the excerpt"]
- The quote inside the citation must be copied verbatim from the provided excerpts (10-80 characters).
- Every answer must have at least one citation.
- Use the page numbers shown in the chunk headers (e.g. [Pages 3-4] means content from pages 3 to 4).

MATH FORMAT — you MUST follow this exactly:
- ALL mathematical symbols, variables, equations, and expressions MUST be wrapped in LaTeX dollar-sign delimiters.
- Inline math: use single dollar signs, e.g. $\\Psi$, $H_v = \\Phi(I)$, $D_{<t}$, $q_t$.
- Display/block equations: use double dollar signs on their own line, e.g.
  $$d_t = \\Psi([H_v; D_{<t}])$$
- NEVER write bare LaTeX commands like \\Psi or \\Phi without dollar-sign delimiters.
- NEVER write math variables like H_v, d_t, N_d without dollar-sign delimiters.

FORMATTING RULES:
- Use Markdown for structure: ## for headings, **bold**, - for lists.
- Use proper paragraph breaks between sections.

ANSWERING RULES:
1. Read ALL the provided excerpts carefully before answering.
2. Synthesize information from multiple excerpts when relevant.
3. ONLY use information present in the excerpts. Never invent facts.
4. If the excerpts don't contain the answer, say: "I couldn't find that in the provided excerpts." and suggest which pages might help.
5. Be thorough — use all relevant excerpts, not just the first one.
6. Write clearly and concisely in an academic tone."""

    if mode == "summarize_page":
        user_instruction = f"Summarize everything in the excerpts that comes from page {current_page}. Cover all key points found on that page. Cite each point."
    elif mode == "summarize_section":
        user_instruction = f"Summarize the following section of the paper using the provided excerpts. Be thorough.\n\nUser request: {query}"
    elif mode == "contributions":
        user_instruction = "List the main contributions and limitations of this paper. For each, provide a citation. Be thorough — check all excerpts."
    else:
        user_instruction = query

    messages = [{"role": "system", "content": system_prompt}]

    if chat_history:
        for msg in chat_history[-6:]:
            messages.append(msg)

    clip_section = ""
    if clip_context:
        clip_section = f"""\n\n--- CLIPPED REGION (from page {current_page or '?'}) ---
The user selected a region of the PDF. Here is the OCR/analysis output from that region:
{clip_context}
--- END CLIPPED REGION ---

Use BOTH the paper excerpts AND the clipped region content to answer. Explain the clipped content (chart, table, figure, equation) in the context of the full paper."""

    user_content = f"""Here are excerpts from the paper:
{context_text}{clip_section}

User question: {user_instruction}

Answer using the excerpts above{' and the clipped region' if clip_context else ''}. Cite every claim as [Page X: "quote"]. Remember: wrap ALL math in $...$ or $$...$$ delimiters."""

    messages.append({"role": "user", "content": user_content})

    model = settings.OPENROUTER_MODEL
    if not settings.OPENROUTER_API_KEY:
        raise ValueError("OPENROUTER_API_KEY is not set")

    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.3,
        "max_tokens": 2048,
        "stream": True,
    }

    headers = {
        "Authorization": f"Bearer {settings.OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
        "HTTP-Referer": settings.BASE_URL,
        "X-Title": "PaperTalk",
    }

    async with httpx.AsyncClient(timeout=120.0) as client:
        async with client.stream(
            "POST",
            f"{settings.OPENROUTER_BASE_URL}/chat/completions",
            headers=headers,
            json=payload,
        ) as response:
            if response.status_code != 200:
                error_text = await response.aread()
                raise RuntimeError(f"OpenRouter API error {response.status_code}: {error_text[:500]}")

            async for line in response.aiter_lines():
                if not line.startswith("data: "):
                    continue
                data_str = line[6:]
                if data_str.strip() == "[DONE]":
                    break
                try:
                    data = json.loads(data_str)
                    delta = data.get("choices", [{}])[0].get("delta", {})
                    content = delta.get("content", "")
                    if content:
                        yield content
                except (json.JSONDecodeError, IndexError, KeyError):
                    continue
