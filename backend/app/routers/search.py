import json
import time

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AIQuery, User
from ..security import get_current_user
from ..services import rag
from ..services.activity import log_activity
from ..services.embeddings import embedder_info

router = APIRouter(prefix="/api/search", tags=["Semantic Search"])


@router.get("")
def semantic_search(
    q: str = Query(min_length=2, max_length=500),
    k: int = Query(default=8, ge=1, le=25),
    document_id: int | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Vector search over all document chunks (no LLM). Returns chunks ranked by cosine similarity."""
    started = time.perf_counter()
    results = rag.retrieve(db, user.id, q.strip(), [document_id] if document_id else None, k, min_ratio=0.2)
    elapsed_ms = round((time.perf_counter() - started) * 1000, 1)
    db.add(AIQuery(user_id=user.id, query_type="search", question=q.strip(), answer=f"{len(results)} results", sources_json=json.dumps(results[:3]), llm_used=0))
    log_activity(db, user.id, "semantic_search", "ai", f"Searched: \"{q.strip()[:90]}\"")
    db.commit()
    info = embedder_info()
    return {"query": q.strip(), "results": results, "took_ms": elapsed_ms, "embedding": info["signature"]}
