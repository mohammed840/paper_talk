import logging
import pickle
from pathlib import Path
from typing import List, Dict, Tuple, Optional

import numpy as np
import faiss

from app.config import settings
from app.services.embeddings import embed_texts, embed_query, get_embedding_dim

logger = logging.getLogger(__name__)

_indices: Dict[int, faiss.Index] = {}
_chunk_metadata: Dict[int, List[Dict]] = {}


def _index_file(paper_id: int) -> Path:
    return settings.index_path / f"paper_{paper_id}.faiss"


def _meta_file(paper_id: int) -> Path:
    return settings.index_path / f"paper_{paper_id}_meta.pkl"


async def build_index(paper_id: int, chunks: List[Dict]) -> int:
    """
    Build a FAISS index for a paper's chunks.
    chunks: list of {chunk_index, text, page_start, page_end}
    Returns number of vectors indexed.
    """
    if not chunks:
        return 0

    texts = [c["text"] for c in chunks]
    embeddings = await embed_texts(texts)

    if embeddings.size == 0:
        logger.error("No embeddings generated")
        return 0

    dim = embeddings.shape[1]
    index = faiss.IndexFlatIP(dim)
    faiss.normalize_L2(embeddings)
    index.add(embeddings)

    faiss.write_index(index, str(_index_file(paper_id)))
    with open(_meta_file(paper_id), "wb") as f:
        pickle.dump(chunks, f)

    _indices[paper_id] = index
    _chunk_metadata[paper_id] = chunks

    logger.info(f"Built FAISS index for paper {paper_id}: {len(chunks)} vectors, dim={dim}")
    return len(chunks)


def _load_index(paper_id: int) -> bool:
    """Load index from disk if not in memory."""
    if paper_id in _indices:
        return True

    idx_path = _index_file(paper_id)
    meta_path = _meta_file(paper_id)

    if not idx_path.exists() or not meta_path.exists():
        return False

    try:
        _indices[paper_id] = faiss.read_index(str(idx_path))
        with open(meta_path, "rb") as f:
            _chunk_metadata[paper_id] = pickle.load(f)
        return True
    except Exception as e:
        logger.error(f"Failed to load index for paper {paper_id}: {e}")
        return False


async def search_index(paper_id: int, query: str, top_k: int = None) -> List[Dict]:
    """
    Search the FAISS index for a paper.
    Returns list of {chunk_index, text, page_start, page_end, score}.
    """
    top_k = top_k or settings.TOP_K

    if not _load_index(paper_id):
        logger.warning(f"No index found for paper {paper_id}")
        return []

    index = _indices[paper_id]
    metadata = _chunk_metadata[paper_id]

    q_emb = await embed_query(query)
    if q_emb.size == 0:
        return []

    q_emb = q_emb.reshape(1, -1).astype(np.float32)
    faiss.normalize_L2(q_emb)

    k = min(top_k, index.ntotal)
    scores, indices = index.search(q_emb, k)

    results = []
    for score, idx in zip(scores[0], indices[0]):
        if idx < 0 or idx >= len(metadata):
            continue
        chunk = metadata[idx].copy()
        chunk["score"] = float(score)
        results.append(chunk)

    return results


def get_chunks_by_page(paper_id: int, page: int) -> List[Dict]:
    """
    Get all chunks that overlap with a specific page number.
    Uses stored metadata directly — no vector search.
    """
    if not _load_index(paper_id):
        return []

    metadata = _chunk_metadata.get(paper_id, [])
    results = []
    for chunk in metadata:
        if chunk["page_start"] <= page <= chunk["page_end"]:
            c = chunk.copy()
            c["score"] = 1.0
            results.append(c)

    # Also grab adjacent page chunks for context
    for chunk in metadata:
        if chunk not in results:
            if chunk["page_start"] <= page + 1 <= chunk["page_end"] or \
               chunk["page_start"] <= page - 1 <= chunk["page_end"]:
                c = chunk.copy()
                c["score"] = 0.8
                results.append(c)

    return results


def get_all_chunks(paper_id: int) -> List[Dict]:
    """Return all chunks for a paper, sorted by page."""
    if not _load_index(paper_id):
        return []
    metadata = _chunk_metadata.get(paper_id, [])
    results = []
    for chunk in metadata:
        c = chunk.copy()
        c["score"] = 1.0
        results.append(c)
    results.sort(key=lambda c: (c["page_start"], c["chunk_index"]))
    return results


def delete_index(paper_id: int):
    """Remove index from memory and disk."""
    _indices.pop(paper_id, None)
    _chunk_metadata.pop(paper_id, None)

    idx_path = _index_file(paper_id)
    meta_path = _meta_file(paper_id)
    if idx_path.exists():
        idx_path.unlink()
    if meta_path.exists():
        meta_path.unlink()
