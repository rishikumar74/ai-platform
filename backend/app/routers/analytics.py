from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import ActivityLog, AIQuery, Document, Goal, Task, User
from ..schemas import ActivityOut
from ..security import get_current_user
from ..services import predictions

router = APIRouter(prefix="/api/analytics", tags=["Analytics"])


@router.get("/summary")
def summary(days: int = Query(default=14, ge=7, le=90), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    today = date.today()
    tasks = db.scalars(select(Task).where(Task.user_id == user.id)).all()
    total = len(tasks)
    completed = sum(1 for t in tasks if t.status == "completed")
    pending = total - completed
    overdue = sum(1 for t in tasks if t.status != "completed" and t.deadline and t.deadline < today)
    in_progress = sum(1 for t in tasks if t.status == "in_progress")
    due_this_week = sum(1 for t in tasks if t.status != "completed" and t.deadline and today <= t.deadline <= today + timedelta(days=7))

    documents = db.scalar(select(func.count(Document.id)).where(Document.user_id == user.id)) or 0
    chunks = db.scalar(select(func.coalesce(func.sum(Document.num_chunks), 0)).where(Document.user_id == user.id)) or 0
    ai_rows = db.execute(
        select(AIQuery.query_type, func.count(AIQuery.id)).where(AIQuery.user_id == user.id).group_by(AIQuery.query_type)
    ).all()
    ai_by_type = {"rag": 0, "search": 0, "breakdown": 0, "agent": 0, "ask": 0}
    ai_by_type.update({k: v for k, v in ai_rows})

    # Daily timeline
    start = today - timedelta(days=days - 1)
    start_dt = datetime.combine(start, datetime.min.time())
    timeline = {(start + timedelta(days=i)).isoformat(): {"created": 0, "completed": 0, "ai_queries": 0} for i in range(days)}
    for t in tasks:
        if t.created_at and t.created_at >= start_dt:
            timeline[t.created_at.date().isoformat()]["created"] += 1
        if t.completed_at and t.completed_at >= start_dt:
            key = t.completed_at.date().isoformat()
            if key in timeline:
                timeline[key]["completed"] += 1
    for (created_at,) in db.execute(select(AIQuery.created_at).where(AIQuery.user_id == user.id, AIQuery.created_at >= start_dt)).all():
        key = created_at.date().isoformat()
        if key in timeline:
            timeline[key]["ai_queries"] += 1

    return {
        "tasks": {
            "total": total,
            "completed": completed,
            "pending": pending,
            "in_progress": in_progress,
            "overdue": overdue,
            "due_this_week": due_this_week,
            "completion_rate": round(completed / total * 100, 1) if total else 0.0,
        },
        "by_status": [
            {"name": "To do", "value": sum(1 for t in tasks if t.status == "todo")},
            {"name": "In progress", "value": in_progress},
            {"name": "Completed", "value": completed},
        ],
        "by_priority": [
            {
                "name": p.capitalize(),
                "pending": sum(1 for t in tasks if t.priority == p and t.status != "completed"),
                "completed": sum(1 for t in tasks if t.priority == p and t.status == "completed"),
            }
            for p in ("high", "medium", "low")
        ],
        "documents": {"total": documents, "chunks": int(chunks)},
        "ai": {"total": sum(ai_by_type.values()), "by_type": ai_by_type},
        "timeline": [{"date": d, **v} for d, v in timeline.items()],
    }


@router.get("/predictions")
def get_predictions(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Completion forecast, velocity trend, deadline risk per task and goal forecasts."""
    tasks = db.scalars(select(Task).where(Task.user_id == user.id)).all()
    goals = db.scalars(select(Goal).where(Goal.user_id == user.id, Goal.status == "active")).all()
    return predictions.summary(tasks, goals)


@router.get("/activity", response_model=list[ActivityOut])
def activity(limit: int = Query(default=15, ge=1, le=100), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(
        select(ActivityLog)
        .where(ActivityLog.user_id == user.id, ActivityLog.action != "login")
        .order_by(ActivityLog.id.desc())
        .limit(limit)
    ).all()
