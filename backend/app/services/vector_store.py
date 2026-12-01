"""FAISS vector store. One index per user, stored at data/vectors/user_<id>.faiss.

Vector ids are DocumentChunk primary keys, so a search result maps straight back to the chunk
row (text, document, position) in SQLite.
"""
import json
import logging
import threading

import faiss
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import DocumentChunk
from .embeddings import embed_texts, get_embedder

log = logging.getLogger(__name__)
_lock = threading.RLock()
_cache: dict[int, faiss.Index] = {}


def _paths(user_id: int):
    base = get_settings().vectors_path
    return base / f"user_{user_id}.faiss", base / f"user_{user_id}.json"


def _new_index(dim: int) -> faiss.Index:
    # Inner product on L2-normalised vectors == cosine similarity
    return faiss.IndexIDMap2(faiss.IndexFlatIP(dim))


def _save(user_id: int, index: faiss.Index) -> None:
    idx_path, meta_path = _paths(user_id)
    faiss.write_index(index, str(idx_path))
    meta_path.write_text(json.dumps({"signature": get_embedder().signature, "count": int(index.ntotal)}))


def _rebuild(db: Session, user_id: int) -> faiss.Index:
    embedder = get_embedder()
    index = _new_index(embedder.dim)
    chunks = db.execute(select(DocumentChunk.id, DocumentChunk.text).where(DocumentChunk.user_id == user_id)).all()
    if chunks:
        log.info("Re-indexing %d chunks for user %d with %s", len(chunks), user_id, embedder.signature)
        for start in range(0, len(chunks), 128):
            batch = chunks[start : start + 128]
            vecs = embed_texts([c.text for c in batch])
            index.add_with_ids(vecs, np.array([c.id for c in batch], dtype="int64"))
    _save(user_id, index)
    return index


def _load(db: Session, user_id: int) -> faiss.Index:
    if user_id in _cache:
        return _cache[user_id]
    idx_path, meta_path = _paths(user_id)
    index = None
    if idx_path.exists() and meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text())
            if meta.get("signature") == get_embedder().signature:
                index = faiss.read_index(str(idx_path))
            else:
                log.info("Embedding model changed for user %d, rebuilding index", user_id)
        except Exception as exc:
            log.warning("Vector index for user %d unreadable (%s), rebuilding", user_id, exc)
    if index is None:
        index = _rebuild(db, user_id)
    _cache[user_id] = index
    return index


def add_chunks(db: Session, user_id: int, chunk_ids: list[int], texts: list[str]) -> None:
    if not chunk_ids:
        return
    with _lock:
        index = _load(db, user_id)
        ids = np.array(chunk_ids, dtype="int64")
        # A freshly (re)built index may already contain these rows; keep ids unique.
        index.remove_ids(ids)
        index.add_with_ids(embed_texts(texts), ids)
        _save(user_id, index)


def remove_chunks(db: Session, user_id: int, chunk_ids: list[int]) -> None:
    if not chunk_ids:
        return
    with _lock:
        index = _load(db, user_id)
        index.remove_ids(np.array(chunk_ids, dtype="int64"))
        _save(user_id, index)


def search(db: Session, user_id: int, query: str, k: int, allowed_chunk_ids: set[int] | None = None) -> list[tuple[int, float]]:
    """Return [(chunk_id, cosine_score)] best first."""
    with _lock:
        index = _load(db, user_id)
        if index.ntotal == 0:
            return []
        qv = embed_texts([query])
        fetch = index.ntotal if allowed_chunk_ids is not None else min(k, index.ntotal)
        scores, ids = index.search(qv, fetch)
    results = []
    for cid, score in zip(ids[0].tolist(), scores[0].tolist()):
        if cid == -1:
            continue
        if allowed_chunk_ids is not None and cid not in allowed_chunk_ids:
            continue
        results.append((int(cid), float(score)))
        if len(results) >= k:
            break
    return results
