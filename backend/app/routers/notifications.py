"""Notifications and the live event stream (Server-Sent Events)."""
import asyncio
import json

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..database import SessionLocal, get_db
from ..models import User, WorkspaceEvent
from ..security import get_current_user, user_from_token
from ..services.realtime import bus

router = APIRouter(prefix="/api", tags=["Notifications & Real-time"])


def _out(e: WorkspaceEvent) -> dict:
    return {"id": e.id, "kind": e.kind, "title": e.title, "detail": e.detail, "severity": e.severity, "entity_type": e.entity_type,
            "entity_id": e.entity_id, "is_read": bool(e.is_read), "created_at": e.created_at}


@router.get("/notifications")
def list_notifications(limit: int = Query(default=30, ge=1, le=100), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(WorkspaceEvent).where(WorkspaceEvent.user_id == user.id).order_by(WorkspaceEvent.id.desc()).limit(limit)).all()
    unread = db.scalar(select(func.count(WorkspaceEvent.id)).where(WorkspaceEvent.user_id == user.id, WorkspaceEvent.is_read == 0)) or 0
    return {"items": [_out(e) for e in rows], "unread": unread}


@router.post("/notifications/{event_id}/read")
def mark_read(event_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.execute(update(WorkspaceEvent).where(WorkspaceEvent.id == event_id, WorkspaceEvent.user_id == user.id).values(is_read=1))
    db.commit()
    return {"ok": True}


@router.post("/notifications/read-all")
def mark_all_read(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.execute(update(WorkspaceEvent).where(WorkspaceEvent.user_id == user.id, WorkspaceEvent.is_read == 0).values(is_read=1))
    db.commit()
    return {"ok": True}


@router.get("/stream")
async def stream(request: Request, token: str = Query(...)):
    """One long-lived SSE connection per browser tab. EventSource cannot send headers, so the JWT
    comes as a query parameter and is validated exactly like the Authorization header."""
    db = SessionLocal()
    try:
        user_id = user_from_token(db, token).id
    finally:
        db.close()
    queue = bus.subscribe(user_id)

    async def events():
        try:
            yield f"event: hello\ndata: {json.dumps({'user_id': user_id})}\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=20)
                    yield f"data: {json.dumps(msg, default=str)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"  # comment line keeps proxies from closing the connection
        finally:
            bus.unsubscribe(user_id, queue)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"})
