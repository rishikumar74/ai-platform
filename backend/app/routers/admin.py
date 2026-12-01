from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import ActivityLog, AIQuery, Document, DocumentChunk, Goal, Task, User
from ..schemas import AdminUserUpdate
from ..security import require_admin
from ..services import llm, vector_store
from ..services.activity import log_activity
from ..services.embeddings import embedder_info

router = APIRouter(prefix="/api/admin", tags=["Admin"])
settings = get_settings()


def _dir_size(path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.exists() else 0


def _counts(db: Session, model, column) -> dict[int, int]:
    return dict(db.execute(select(column, func.count()).select_from(model).group_by(column)).all())


@router.get("/stats")
def platform_stats(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    today = date.today()
    start = datetime.combine(today - timedelta(days=13), datetime.min.time())
    signups = {(today - timedelta(days=13 - i)).isoformat(): 0 for i in range(14)}
    for (created,) in db.execute(select(User.created_at).where(User.created_at >= start)).all():
        signups[created.date().isoformat()] = signups.get(created.date().isoformat(), 0) + 1
    ai_types = dict(db.execute(select(AIQuery.query_type, func.count()).group_by(AIQuery.query_type)).all())

    db_path = settings.sqlalchemy_url.replace("sqlite:///", "")
    db_size = 0
    if settings.sqlalchemy_url.startswith("sqlite"):
        from pathlib import Path

        db_size = sum(p.stat().st_size for p in Path(db_path).parent.glob(Path(db_path).name + "*") if p.is_file())
    info = embedder_info()
    return {
        "users": {
            "total": db.scalar(select(func.count(User.id))) or 0,
            "active": db.scalar(select(func.count(User.id)).where(User.is_active == 1)) or 0,
            "admins": db.scalar(select(func.count(User.id)).where(User.role == "admin")) or 0,
        },
        "tasks": {
            "total": db.scalar(select(func.count(Task.id))) or 0,
            "completed": db.scalar(select(func.count(Task.id)).where(Task.status == "completed")) or 0,
            "overdue": db.scalar(select(func.count(Task.id)).where(Task.status != "completed", Task.deadline < today)) or 0,
        },
        "goals": db.scalar(select(func.count(Goal.id))) or 0,
        "documents": db.scalar(select(func.count(Document.id))) or 0,
        "chunks": db.scalar(select(func.count(DocumentChunk.id))) or 0,
        "ai": {"total": sum(ai_types.values()), "by_type": ai_types},
        "signups": [{"date": d, "users": n} for d, n in signups.items()],
        "storage": {
            "database": "SQLite" if settings.sqlalchemy_url.startswith("sqlite") else settings.sqlalchemy_url.split(":")[0],
            "database_bytes": db_size,
            "uploads_bytes": _dir_size(settings.uploads_path),
            "vectors_bytes": _dir_size(settings.vectors_path),
            "vector_indexes": len(list(settings.vectors_path.glob("*.faiss"))),
        },
        "system": {
            "vector_db": "FAISS (IndexFlatIP, cosine similarity, one index per user)",
            "embedding": info["signature"],
            "embedding_fallback": info["fallback_reason"],
            "llm_configured": llm.is_configured(),
            "llm_model": settings.llm_model,
            "llm_base_url": settings.llm_base_url,
            "api_docs": "/docs",
        },
        "recent_activity": [
            {"id": a.id, "user": name, "description": a.description, "created_at": a.created_at}
            for a, name in db.execute(
                select(ActivityLog, User.full_name).join(User, User.id == ActivityLog.user_id)
                .where(ActivityLog.action != "login").order_by(ActivityLog.id.desc()).limit(12)
            ).all()
        ],
    }


@router.get("/users")
def list_users(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    tasks = _counts(db, Task, Task.user_id)
    done = dict(db.execute(select(Task.user_id, func.count()).where(Task.status == "completed").group_by(Task.user_id)).all())
    docs = _counts(db, Document, Document.user_id)
    ai = _counts(db, AIQuery, AIQuery.user_id)
    users = db.scalars(select(User).order_by(User.id)).all()
    return [
        {
            "id": u.id,
            "full_name": u.full_name,
            "email": u.email,
            "role": u.role,
            "is_active": bool(u.is_active),
            "created_at": u.created_at,
            "last_login_at": u.last_login_at,
            "tasks": tasks.get(u.id, 0),
            "completed": done.get(u.id, 0),
            "documents": docs.get(u.id, 0),
            "ai_queries": ai.get(u.id, 0),
        }
        for u in users
    ]


@router.patch("/users/{user_id}")
def update_user(user_id: int, data: AdminUserUpdate, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.id == admin.id and (data.role == "user" or data.is_active is False):
        raise HTTPException(status_code=400, detail="You cannot remove your own admin access or disable your own account.")
    changes = []
    if data.role is not None and data.role != user.role:
        user.role = data.role
        changes.append(f"role={data.role}")
    if data.is_active is not None and bool(user.is_active) != data.is_active:
        user.is_active = int(data.is_active)
        changes.append("enabled" if data.is_active else "disabled")
    if changes:
        log_activity(db, admin.id, "admin_user_updated", "admin", f"Admin updated {user.email} ({', '.join(changes)})")
    db.commit()
    return {"id": user.id, "role": user.role, "is_active": bool(user.is_active)}


@router.delete("/users/{user_id}", status_code=204)
def delete_user(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.id == admin.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account.")
    for doc in user.documents:
        (settings.uploads_path / doc.stored_name).unlink(missing_ok=True)
    for f in settings.vectors_path.glob(f"user_{user.id}.*"):
        f.unlink()
    vector_store._cache.pop(user.id, None)
    log_activity(db, admin.id, "admin_user_deleted", "admin", f"Admin deleted user {user.email}")
    db.delete(user)
    db.commit()
    return Response(status_code=204)
