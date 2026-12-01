"""AI intelligence endpoints: Command Center, priorities, deadline risk, what-if, cross-context ask,
daily plan, weekly review, progress coach and "what changed"."""
import json

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AIQuery, User
from ..security import get_current_user
from ..services import engine, insights, planning, workspace
from ..services.activity import log_activity
from ..services.proposals import jsonable

router = APIRouter(prefix="/api/intel", tags=["AI Intelligence"])


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=1000)


class WhatIfIn(BaseModel):
    type: str
    task_id: int | None = None
    goal_id: int | None = None
    days: int | None = Field(default=None, ge=-60, le=120)
    hours_per_day: float | None = None
    title: str | None = Field(default=None, max_length=200)
    hours: float | None = Field(default=None, ge=0.25, le=100)
    deadline_days: int | None = Field(default=None, ge=0, le=365)
    priority: str | None = None


class DailyBlock(BaseModel):
    start: str
    end: str
    kind: str = "task"
    task_id: int | None = None
    title: str = ""
    hours: float | None = None
    reason: str | None = ""


class DailySaveIn(BaseModel):
    blocks: list[DailyBlock] = Field(max_length=40)
    note: str = ""


@router.get("/command-center")
def command_center(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return insights.command_center(db, user)


@router.get("/priorities")
def priorities(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """AI priority score, level, reasons and confidence for every open task (used by the Tasks page)."""
    ws = workspace.load(db, user, light=True)
    return jsonable({"tasks": engine.priorities(ws), "capacity_hours": ws.capacity_hours, "stats": ws.stats})


@router.get("/risk")
def risk(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ws = workspace.load(db, user, light=True)
    return jsonable(engine.risk_report(ws))


@router.get("/what-if/options")
def what_if_options():
    return engine.SCENARIOS


@router.post("/what-if")
def what_if(data: WhatIfIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ws = workspace.load(db, user, light=True)
    try:
        result = engine.what_if(ws, data.model_dump(exclude_none=True))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    log_activity(db, user.id, "what_if", "ai", f"What-if: {result['description'][:200]}")
    db.commit()
    return jsonable(result)


@router.post("/ask")
def ask(data: AskIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Cross-context question over tasks, goals, deadlines, documents, memory and activity."""
    result = insights.ask(db, user, data.question.strip())
    db.add(AIQuery(user_id=user.id, query_type="ask", question=data.question.strip(), answer=result["answer"],
                   sources_json=json.dumps(result["sources"]), llm_used=int(result["llm_used"])))
    log_activity(db, user.id, "ai_ask", "ai", f"Asked Nexus: \"{data.question.strip()[:90]}\"")
    db.commit()
    return result


@router.get("/changes")
def changes(hours: int = Query(default=24, ge=1, le=24 * 14), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return insights.what_changed(db, user, hours)


@router.get("/daily-plan")
def daily_plan(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return planning.daily_view(db, user)


@router.post("/daily-plan/regenerate")
def regenerate_daily(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return planning.daily_view(db, user, regenerate=True)


@router.put("/daily-plan")
def save_daily(data: DailySaveIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    result = planning.save_daily(db, user, [b.model_dump() for b in data.blocks], data.note)
    log_activity(db, user.id, "daily_plan_saved", "ai", "Saved today's plan")
    db.commit()
    return result


@router.get("/weekly-review")
def weekly_review(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return planning.weekly_review(db, user)


@router.get("/coach")
def coach(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return planning.coach(db, user)


@router.post("/coach/reschedule")
def coach_reschedule(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return planning.propose_reschedule(db, user)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/workload")
def workload(days: int = Query(default=7, ge=1, le=30), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ws = workspace.load(db, user, light=True)
    return jsonable(planning.workload(ws, days))
