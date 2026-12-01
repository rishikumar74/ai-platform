"""Retrieval-Augmented Generation: retrieve relevant chunks, then answer with the LLM."""
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Document, DocumentChunk
from . import llm, vector_store

RAG_SYSTEM_PROMPT = (
    "You are a precise assistant that answers questions using ONLY the provided document excerpts. "
    "Cite the excerpts you used inline as [1], [2], etc. If the excerpts do not contain the answer, say "
    "\"I could not find this in your documents.\" Do not invent facts. Keep answers clear and well structured."
)


def retrieve(db: Session, user_id: int, question: str, document_ids: list[int] | None = None, k: int | None = None, min_ratio: float = 0.35) -> list[dict]:
    k = k or get_settings().rag_top_k
    allowed = None
    if document_ids:
        allowed = set(
            db.scalars(
                select(DocumentChunk.id).where(DocumentChunk.user_id == user_id, DocumentChunk.document_id.in_(document_ids))
            ).all()
        )
        if not allowed:
            return []
    hits = vector_store.search(db, user_id, question, k, allowed)
    if not hits:
        return []
    rows = {
        c.id: c
        for c in db.scalars(select(DocumentChunk).where(DocumentChunk.id.in_([h[0] for h in hits]))).all()
    }
    doc_names = {
        d.id: d.filename
        for d in db.scalars(select(Document).where(Document.id.in_({c.document_id for c in rows.values()}))).all()
    }
    # Drop weak matches: keep results that score at least min_ratio of the best hit.
    hits = [h for h in hits if h[1] > 0] or hits[:1]
    best = hits[0][1]
    hits = [h for h in hits if h[1] >= best * min_ratio] or hits[:1]
    sources = []
    for cid, score in hits:
        chunk = rows.get(cid)
        if chunk is None:  # index out of sync with DB; skip silently
            continue
        sources.append(
            {
                "document_id": chunk.document_id,
                "filename": doc_names.get(chunk.document_id, "unknown"),
                "chunk_index": chunk.chunk_index,
                "score": round(score, 4),
                "text": chunk.text,
            }
        )
    return sources


def build_context(sources: list[dict]) -> str:
    return "\n\n".join(
        f"[{i}] (from \"{s['filename']}\", chunk {s['chunk_index'] + 1})\n{s['text']}" for i, s in enumerate(sources, 1)
    )


def generate_answer(question: str, sources: list[dict], history: list[dict] | None = None) -> str:
    messages = [{"role": "system", "content": RAG_SYSTEM_PROMPT}]
    if history:
        messages.extend(history[-6:])
    messages.append(
        {"role": "user", "content": f"Document excerpts:\n\n{build_context(sources)}\n\nQuestion: {question}"}
    )
    return llm.chat(messages, temperature=0.2)


_WORD = re.compile(r"[a-z0-9]+")


def extractive_answer(question: str, sources: list[dict], max_sentences: int = 4) -> str:
    """Fallback used when no LLM key is configured: pick the sentences from the retrieved chunks
    that share the most keywords with the question. Clearly labelled as extractive."""
    q_words = {w for w in _WORD.findall(question.lower()) if len(w) > 2}
    scored = []
    for si, s in enumerate(sources, 1):
        for sent in re.split(r"(?<=[.!?])\s+|\n+", s["text"]):
            sent = sent.strip()
            if len(sent) < 25:
                continue
            words = set(_WORD.findall(sent.lower()))
            overlap = len(q_words & words)
            if overlap:
                scored.append((overlap + s["score"], si, sent))
    if not scored:
        return "I could not find a direct answer in your documents. Review the retrieved passages below."
    scored.sort(key=lambda x: -x[0])
    seen, lines = set(), []
    for _, si, sent in scored:
        if sent in seen:
            continue
        seen.add(sent)
        lines.append(f"- {sent} [{si}]")
        if len(lines) >= max_sentences:
            break
    return (
        "Most relevant passages from your documents (extractive mode, no LLM configured):\n\n" + "\n".join(lines)
    )


def answer_question(db: Session, user_id: int, question: str, document_ids: list[int] | None = None, k: int | None = None) -> tuple[str, list[dict], bool]:
    sources = retrieve(db, user_id, question, document_ids, k)
    if not sources:
        return (
            "No documents are available to search yet. Upload a PDF, TXT or DOCX file on the Knowledge Base page first.",
            [],
            False,
        )
    if not llm.is_configured():
        return extractive_answer(question, sources), sources, False
    return generate_answer(question, sources), sources, True
