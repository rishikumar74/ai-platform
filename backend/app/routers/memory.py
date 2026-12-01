"""AI Memory: everything the AI remembers about the user, visible and editable."""
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AIMemory, User
from ..security import get_current_user
from ..services.activity import log_activity

router = APIRouter(prefix="/api/memory", tags=["AI Memory"])
KINDS = ("preference", "decision", "requirement", "plan", "note")
PREFS = {"capacity_hours": ("Focused work hours per day", 0.5, 16), "day_start": ("Work day starts at (HH:MM)", None, None)}


class MemoryIn(BaseModel):
    kind: str = Field(default="note")
    content: str = Field(min_length=2, max_length=2000)
    pinned: bool = False


class MemoryUpdate(BaseModel):
    content: str | None = Field(default=None, min_length=2, max_length=2000)
    pinned: bool | None = None
    kind: str | None = None


class PrefsIn(BaseModel):
    capacity_hours: float | None = Field(default=None, ge=0.5, le=16)
    day_start: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


def _out(m: AIMemory) -> dict:
    return {"id": m.id, "kind": m.kind, "key": m.key, "content": m.content, "source": m.source, "pinned": bool(m.pinned),
            "created_at": m.created_at, "updated_at": m.updated_at}


@router.get("")
def list_memory(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(AIMemory).where(AIMemory.user_id == user.id).order_by(AIMemory.pinned.desc(), AIMemory.updated_at.desc())).all()
    return [_out(m) for m in rows]


@router.post("", status_code=201)
def add_memory(data: MemoryIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if data.kind not in KINDS:
        raise HTTPException(status_code=422, detail=f"kind must be one of {', '.join(KINDS)}")
    m = AIMemory(user_id=user.id, kind=data.kind, content=data.content.strip(), pinned=int(data.pinned), source="you")
    db.add(m)
    log_activity(db, user.id, "memory_added", "ai", f"Added to AI memory: \"{data.content.strip()[:80]}\"")
    db.commit()
    return _out(m)


@router.put("/{memory_id:int}")
def update_memory(memory_id: int, data: MemoryUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    m = db.get(AIMemory, memory_id)
    if m is None or m.user_id != user.id:
        raise HTTPException(status_code=404, detail="Memory not found.")
    if data.content is not None:
        m.content = data.content.strip()
    if data.pinned is not None:
        m.pinned = int(data.pinned)
    if data.kind is not None and data.kind in KINDS and not m.key:
        m.kind = data.kind
    db.commit()
    return _out(m)


@router.delete("/{memory_id:int}", status_code=204)
def delete_memory(memory_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    m = db.get(AIMemory, memory_id)
    if m is None or m.user_id != user.id:
        raise HTTPException(status_code=404, detail="Memory not found.")
    db.delete(m)
    log_activity(db, user.id, "memory_deleted", "ai", f"Removed from AI memory: \"{m.content[:80]}\"")
    db.commit()
    return Response(status_code=204)


@router.get("/preferences")
def get_prefs(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = {m.key: m.content for m in db.scalars(select(AIMemory).where(AIMemory.user_id == user.id, AIMemory.kind == "preference", AIMemory.key.is_not(None))).all()}
    return {"capacity_hours": float(rows["capacity_hours"]) if rows.get("capacity_hours") else None, "day_start": rows.get("day_start")}


@router.put("/preferences")
def set_prefs(data: PrefsIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    for key, value in data.model_dump(exclude_unset=True).items():
        m = db.scalar(select(AIMemory).where(AIMemory.user_id == user.id, AIMemory.key == key))
        if value is None:
            if m:
                db.delete(m)
            continue
        if m is None:
            m = AIMemory(user_id=user.id, kind="preference", key=key, source="you", pinned=1, content="")
            db.add(m)
        m.content = f"{value:g}" if isinstance(value, float) else str(value)
    log_activity(db, user.id, "preferences_updated", "ai", "Updated AI planning preferences")
    db.commit()
    return get_prefs(user, db)
