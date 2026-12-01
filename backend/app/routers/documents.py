import json
import logging
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import AIQuery, Document, DocumentChunk, User
from ..schemas import AskIn, AskOut, ChunkOut, DocumentOut, SourceOut
from ..security import get_current_user
from ..services import doc_workflow, llm, rag, vector_store
from ..services.activity import log_activity
from ..services.document_processor import ALLOWED_TYPES, ExtractionError, chunk_text, extract_text

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/documents", tags=["Documents & RAG"])
settings = get_settings()


def ingest_file(db: Session, user: User, filename: str, content: bytes, commit: bool = True) -> Document:
    """Save file -> extract text -> chunk -> embed -> store in FAISS. Shared by upload and seeding."""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_TYPES:
        raise HTTPException(status_code=400, detail="Only PDF, TXT and DOCX files are supported.")
    if not content:
        raise HTTPException(status_code=400, detail="The file is empty.")
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"File is larger than {settings.max_upload_mb} MB.")

    stored_name = f"{uuid.uuid4().hex}.{ext}"
    path = settings.uploads_path / stored_name
    path.write_bytes(content)
    try:
        text = extract_text(path, ext)
    except ExtractionError as exc:
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail=str(exc))

    chunks = chunk_text(text, settings.chunk_size, settings.chunk_overlap)
    doc = Document(
        user_id=user.id,
        filename=filename[:255],
        stored_name=stored_name,
        file_type=ext,
        size_bytes=len(content),
        num_chunks=len(chunks),
        num_chars=len(text),
        status="ready",
    )
    db.add(doc)
    db.flush()
    rows = [DocumentChunk(document_id=doc.id, user_id=user.id, chunk_index=i, text=c) for i, c in enumerate(chunks)]
    db.add_all(rows)
    db.flush()
    try:
        vector_store.add_chunks(db, user.id, [r.id for r in rows], [r.text for r in rows])
    except Exception as exc:
        log.exception("Embedding failed")
        db.rollback()
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=500, detail=f"Could not index the document: {exc}")
    log_activity(db, user.id, "document_uploaded", "document", f"Uploaded \"{doc.filename}\" ({len(chunks)} chunks)")
    if commit:
        db.commit()
        db.refresh(doc)
    else:
        db.flush()
    return doc


@router.get("", response_model=list[DocumentOut])
def list_documents(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Document).where(Document.user_id == user.id).order_by(Document.id.desc())).all()


@router.post("/upload", response_model=DocumentOut, status_code=201)
async def upload_document(background: BackgroundTasks, file: UploadFile = File(...), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not file.filename:
        raise HTTPException(status_code=400, detail="No file selected.")
    content = await file.read()
    # Embedding is CPU work: run it off the event loop so live updates keep flowing meanwhile
    doc = await run_in_threadpool(ingest_file, db, user, file.filename, content)
    # v3: extract requirements, deadlines, action items and risks in the background (Document -> Workflow)
    background.add_task(doc_workflow.process_document_background, doc.id, user.id)
    return doc


@router.get("/{doc_id}/chunks", response_model=list[ChunkOut])
def document_chunks(doc_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.get(Document, doc_id)
    if doc is None or doc.user_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found.")
    return [ChunkOut(chunk_index=c.chunk_index, text=c.text) for c in sorted(doc.chunks, key=lambda c: c.chunk_index)]


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = db.get(Document, doc_id)
    if doc is None or doc.user_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found.")
    chunk_ids = [c.id for c in doc.chunks]
    vector_store.remove_chunks(db, user.id, chunk_ids)
    (settings.uploads_path / doc.stored_name).unlink(missing_ok=True)
    log_activity(db, user.id, "document_deleted", "document", f"Deleted \"{doc.filename}\"")
    db.delete(doc)
    db.commit()
    return Response(status_code=204)


@router.post("/ask", response_model=AskOut)
def ask(data: AskIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """RAG question answering over the user's documents."""
    try:
        answer, sources, llm_used = rag.answer_question(db, user.id, data.question.strip(), data.document_ids, data.top_k)
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    q = AIQuery(
        user_id=user.id,
        query_type="rag",
        question=data.question.strip(),
        answer=answer,
        sources_json=json.dumps(sources),
        llm_used=int(llm_used),
    )
    db.add(q)
    log_activity(db, user.id, "rag_query", "ai", f"Asked: \"{data.question.strip()[:90]}\"")
    db.commit()
    return AskOut(
        question=q.question,
        answer=answer,
        sources=[SourceOut(**s) for s in sources],
        llm_used=llm_used,
        query_id=q.id,
    )


@router.get("/ask/history")
def ask_history(limit: int = Query(default=20, ge=1, le=100), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(AIQuery).where(AIQuery.user_id == user.id, AIQuery.query_type == "rag").order_by(AIQuery.id.desc()).limit(limit)
    ).all()
    return [
        {
            "id": r.id,
            "question": r.question,
            "answer": r.answer,
            "sources": json.loads(r.sources_json or "[]"),
            "llm_used": bool(r.llm_used),
            "created_at": r.created_at,
        }
        for r in rows
    ]
