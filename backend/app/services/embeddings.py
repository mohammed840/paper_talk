import logging
from typing import List, Optional

import numpy as np
import httpx

from app.config import settings

logger = logging.getLogger(__name__)

_local_model = None


def _get_local_model():
    """Lazy-load the local sentence-transformers model."""
    global _local_model
    if _local_model is None:
        from sentence_transformers import SentenceTransformer
        logger.info(f"Loading local embedding model: {settings.LOCAL_EMBED_MODEL}")
        _local_model = SentenceTransformer(settings.LOCAL_EMBED_MODEL)
    return _local_model


async def embed_texts_openrouter(texts: List[str]) -> Optional[np.ndarray]:
    """Try to get embeddings from OpenRouter. Returns None if unavailable."""
    if not settings.OPENROUTER_API_KEY or not settings.OPENROUTER_EMBED_MODEL:
        return None

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                f"{settings.OPENROUTER_BASE_URL}/embeddings",
                headers={
                    "Authorization": f"Bearer {settings.OPENROUTER_API_KEY}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": settings.OPENROUTER_EMBED_MODEL,
                    "input": texts,
                },
            )
            if response.status_code == 200:
                data = response.json()
                embeddings = [item["embedding"] for item in data["data"]]
                return np.array(embeddings, dtype=np.float32)
            else:
                logger.warning(f"OpenRouter embeddings failed ({response.status_code}), falling back to local")
                return None
    except Exception as e:
        logger.warning(f"OpenRouter embeddings error: {e}, falling back to local")
        return None


def embed_texts_local(texts: List[str]) -> np.ndarray:
    """Get embeddings using local sentence-transformers model."""
    model = _get_local_model()
    embeddings = model.encode(texts, show_progress_bar=False, normalize_embeddings=True)
    return np.array(embeddings, dtype=np.float32)


async def embed_texts(texts: List[str]) -> np.ndarray:
    """
    Get embeddings for a list of texts.
    Tries OpenRouter first, falls back to local model.
    """
    if not texts:
        return np.array([], dtype=np.float32)

    result = await embed_texts_openrouter(texts)
    if result is not None:
        return result

    return embed_texts_local(texts)


async def embed_query(query: str) -> np.ndarray:
    """Embed a single query string."""
    result = await embed_texts([query])
    return result[0] if len(result) > 0 else np.array([], dtype=np.float32)


def get_embedding_dim() -> int:
    """Get the dimension of the embedding model."""
    model = _get_local_model()
    return model.get_sentence_embedding_dimension()
