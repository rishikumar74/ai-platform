"""Real-time sync: an in-process publish/subscribe bus streamed to the browser over Server-Sent Events.

Every database commit that touches a user's tasks, goals, documents, plans, memory, notifications or
activity is published automatically (SQLAlchemy session hooks), so no router has to remember to do it.
The browser keeps one EventSource connection open and refreshes only the panels whose topic changed.

Extension point: EventBus is the only class that knows how messages travel. For several backend
processes, replace publish()/subscribe() with Redis pub/sub (same message format); nothing else changes.
"""
import asyncio
import logging
from collections import defaultdict
from datetime import datetime

from sqlalchemy import event

log = logging.getLogger(__name__)

TOPICS = {
    "Task": "tasks",
    "TaskDependency": "tasks",
    "Goal": "goals",
    "Document": "documents",
    "DocumentInsight": "documents",
    "AIPlan": "plans",
    "WorkspaceEvent": "notifications",
    "ActivityLog": "activity",
    "AIMemory": "memory",
    "AgentSession": "agent",
}


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[int, set[asyncio.Queue]] = defaultdict(set)
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self, user_id: int) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=200)
        self._subs[user_id].add(q)
        return q

    def unsubscribe(self, user_id: int, q: asyncio.Queue) -> None:
        self._subs[user_id].discard(q)
        if not self._subs[user_id]:
            self._subs.pop(user_id, None)

    def listeners(self, user_id: int) -> int:
        return len(self._subs.get(user_id, ()))

    def _deliver(self, user_id: int, message: dict) -> None:
        for q in list(self._subs.get(user_id, ())):
            try:
                q.put_nowait(message)
            except asyncio.QueueFull:  # a stalled browser tab; it will resync on reconnect
                pass

    def publish(self, user_id: int, message: dict) -> None:
        """Thread-safe: sync FastAPI routes run in a worker thread, the queues live on the event loop."""
        if self._loop is None or self._loop.is_closed() or user_id not in self._subs:
            return
        self._loop.call_soon_threadsafe(self._deliver, user_id, message)


bus = EventBus()


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else v


def _collect(session, _ctx) -> None:
    pending = session.info.setdefault("_realtime", {})
    for state, objs in (("new", session.new), ("dirty", session.dirty), ("deleted", session.deleted)):
        for obj in objs:
            topic = TOPICS.get(type(obj).__name__)
            user_id = getattr(obj, "user_id", None)
            if not topic or not user_id:
                continue
            entry = pending.setdefault(user_id, {"topics": set(), "activity": [], "events": []})
            entry["topics"].add(topic)
            if state == "new" and topic == "activity":
                entry["activity"].append(
                    {"id": obj.id, "action": obj.action, "entity_type": obj.entity_type, "description": obj.description, "created_at": _iso(obj.created_at)}
                )
            if state == "new" and topic == "notifications":
                entry["events"].append(
                    {"id": obj.id, "kind": obj.kind, "title": obj.title, "detail": obj.detail, "severity": obj.severity,
                     "entity_type": obj.entity_type, "entity_id": obj.entity_id, "is_read": False, "created_at": _iso(obj.created_at)}
                )


def _flush_out(session) -> None:
    pending = session.info.pop("_realtime", None)
    for user_id, entry in (pending or {}).items():
        bus.publish(user_id, {"type": "change", "topics": sorted(entry["topics"]), "activity": entry["activity"], "events": entry["events"]})


def _discard(session) -> None:
    session.info.pop("_realtime", None)


def install(session_factory) -> None:
    event.listen(session_factory, "after_flush", _collect)
    event.listen(session_factory, "after_commit", _flush_out)
    event.listen(session_factory, "after_rollback", _discard)
