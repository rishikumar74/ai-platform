"""Notifications and the background AI monitor.

notify() stores a WorkspaceEvent (the session hooks in realtime.py push it to the browser).
Every alert carries a dedupe key, so the same situation is reported once, and the monitor caps
alerts per user per day so notifications stay useful rather than noisy.

The monitor is a lightweight asyncio loop started by the app (no Celery/Redis needed for a single
process). Each tick it re-runs the risk model per user in a worker thread and only reports
*changes*: a task crossing into high risk, becoming overdue, due within 24 h without being started,
a goal falling behind, a blocked task close to its deadline, or a risk that recovered. It also
analyses documents that have no insights yet.
"""
import asyncio
import logging
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Document, DocumentInsight, Task, User, WorkspaceEvent, utcnow

log = logging.getLogger(__name__)
MONITOR_KINDS = ("risk_high", "overdue", "due_soon", "goal_risk", "blocked_soon", "risk_ok")


def notify(db: Session, user_id: int, kind: str, title: str, detail: str = "", severity: str = "info",
           entity_type: str = "", entity_id: int | None = None, dedupe_key: str = "") -> WorkspaceEvent | None:
    """Create a notification unless one with the same dedupe key exists. Caller commits."""
    if dedupe_key and db.scalar(select(WorkspaceEvent.id).where(WorkspaceEvent.user_id == user_id, WorkspaceEvent.dedupe_key == dedupe_key)):
        return None
    ev = WorkspaceEvent(user_id=user_id, kind=kind, title=title[:200], detail=detail[:2000], severity=severity,
                        entity_type=entity_type, entity_id=entity_id, dedupe_key=dedupe_key[:200])
    db.add(ev)
    db.flush()
    return ev


def _alerts_today(db: Session, user_id: int) -> int:
    since = utcnow() - timedelta(hours=24)
    return db.scalar(select(func.count(WorkspaceEvent.id)).where(
        WorkspaceEvent.user_id == user_id, WorkspaceEvent.kind.in_(MONITOR_KINDS), WorkspaceEvent.created_at >= since)) or 0


def scan_user(db: Session, user: User, max_new: int = 3) -> int:
    """Run the risk model for one user and raise alerts for meaningful changes. Returns alerts created."""
    from . import engine, workspace

    budget = min(max_new, get_settings().max_alerts_per_day - _alerts_today(db, user.id))
    if budget <= 0:
        return 0
    ws = workspace.load(db, user, light=True)
    if not ws.open_tasks():
        return 0
    report = engine.risk_report(ws)
    candidates = []  # (rank, kwargs)
    for r in report["tasks"]:
        tid, dl = r["task_id"], r["deadline"]
        t = ws.tasks[tid]
        if r["risk"] == "overdue":
            candidates.append((0, dict(kind="overdue", title=f"\"{r['title']}\" is overdue", severity="critical",
                                       detail=f"It was due {dl.strftime('%d %b')}. {r['actions'][0] if r['actions'] else ''}".strip(),
                                       entity_type="task", entity_id=tid, dedupe_key=f"overdue:{tid}:{dl}")))
        elif r["risk"] == "high":
            candidates.append((1, dict(kind="risk_high", title=f"\"{r['title']}\" is at high risk ({r['probability']:.0%})", severity="warning",
                                       detail=f"{r['reasons'][0]}. Suggested: {r['actions'][0] if r['actions'] else 'start it soon'}. (AI estimate)",
                                       entity_type="task", entity_id=tid, dedupe_key=f"risk_high:{tid}:{dl}")))
        elif r["risk"] == "low" and db.scalar(select(WorkspaceEvent.id).where(WorkspaceEvent.user_id == user.id, WorkspaceEvent.dedupe_key == f"risk_high:{tid}:{dl}")):
            candidates.append((4, dict(kind="risk_ok", title=f"\"{r['title']}\" is back on track", severity="success",
                                       detail=f"Risk dropped to {r['probability']:.0%}.", entity_type="task", entity_id=tid,
                                       dedupe_key=f"risk_ok:{tid}:{dl}")))
        if r["days_left"] in (0, 1) and t.status == "todo":
            candidates.append((2, dict(kind="due_soon", title=f"\"{r['title']}\" is due {'today' if r['days_left'] == 0 else 'tomorrow'} and not started",
                                       severity="warning", detail=f"About {r['remaining_hours']:g} h of work left.",
                                       entity_type="task", entity_id=tid, dedupe_key=f"due_soon:{tid}:{dl}")))
        blockers = ws.open_blockers(t)
        if blockers and 0 <= r["days_left"] <= 3:
            candidates.append((2, dict(kind="blocked_soon", title=f"\"{r['title']}\" is blocked and due in {r['days_left']} days",
                                       severity="warning", detail=f"It waits on \"{blockers[0].title}\". Finish that first.",
                                       entity_type="task", entity_id=tid, dedupe_key=f"blocked:{tid}:{dl}:{blockers[0].id}")))
    for g in report["goals"]:
        if g["risk"] in ("high", "overdue") and g["probability"] is not None:
            week = ws.today.isocalendar()[1]
            candidates.append((1, dict(kind="goal_risk", title=f"Goal \"{g['title']}\" is likely to miss its target ({g['probability']:.0%})",
                                       severity="warning", detail="; ".join(g["reasons"][:2]) + ". Open Goals to review an adaptive plan.",
                                       entity_type="goal", entity_id=g["goal_id"], dedupe_key=f"goal_risk:{g['goal_id']}:{g['target_date']}:{week}")))
    created = 0
    for _, kw in sorted(candidates, key=lambda c: c[0]):
        if created >= budget:
            break
        if notify(db, user.id, **kw):
            created += 1
    if created:
        db.commit()
    return created


def analyse_pending_documents(db: Session, user: User, limit: int = 1) -> int:
    from . import doc_workflow

    done_ids = select(DocumentInsight.document_id)
    docs = db.scalars(select(Document).where(Document.user_id == user.id, Document.id.not_in(done_ids)).limit(limit)).all()
    for d in docs:
        try:
            doc_workflow.process_document(db, user, d)
        except Exception:
            log.exception("Background analysis failed for document %s", d.id)
            db.rollback()
    return len(docs)


def run_once() -> None:
    from ..database import SessionLocal

    db = SessionLocal()
    try:
        active_ids = db.scalars(select(Task.user_id).where(Task.status != "completed").distinct()).all()
        doc_ids = db.scalars(select(Document.user_id).distinct()).all()
        for uid in sorted(set(active_ids) | set(doc_ids)):
            user = db.get(User, uid)
            if not user or not user.is_active:
                continue
            try:
                analyse_pending_documents(db, user)
                scan_user(db, user)
            except Exception:
                log.exception("Monitor failed for user %s", uid)
                db.rollback()
    finally:
        db.close()


async def monitor_loop() -> None:
    settings = get_settings()
    await asyncio.sleep(5)  # let the app finish starting
    while True:
        try:
            await asyncio.to_thread(run_once)
        except Exception:
            log.exception("Monitor tick failed")
        await asyncio.sleep(max(15, settings.monitor_interval_seconds))
