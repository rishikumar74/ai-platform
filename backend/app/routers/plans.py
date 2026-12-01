"""Proposals (approve / reject), Goal -> Execution plans, Document -> Workflow and meeting processing."""
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AIPlan, Document, Goal, User
from ..security import get_current_user
from ..services import doc_workflow, goal_engine, llm, meetings, proposals
from ..services.activity import log_activity

router = APIRouter(prefix="/api", tags=["AI Plans & Workflows"])


class ApproveIn(BaseModel):
    exclude: list[str] = Field(default_factory=list, max_length=200)


class RejectIn(BaseModel):
    reason: str = Field(default="", max_length=500)


class GoalPlanIn(BaseModel):
    instructions: str = Field(default="", max_length=800)


class DocPlanIn(BaseModel):
    keys: list[str] | None = None
    goal_id: int | None = None


class MeetingIn(BaseModel):
    text: str = Field(min_length=20, max_length=30000)
    title: str = Field(default="", max_length=120)
    my_name: str = Field(default="", max_length=80)


def _goal(db: Session, user: User, goal_id: int) -> Goal:
    g = db.get(Goal, goal_id)
    if g is None or g.user_id != user.id:
        raise HTTPException(status_code=404, detail="Goal not found.")
    return g


def _doc(db: Session, user: User, doc_id: int) -> Document:
    d = db.get(Document, doc_id)
    if d is None or d.user_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found.")
    return d


# ---------- proposals ----------
@router.get("/plans")
def list_plans(kind: str | None = Query(default=None), status: str | None = Query(default=None), limit: int = Query(default=30, ge=1, le=100),
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = select(AIPlan).where(AIPlan.user_id == user.id, AIPlan.kind != "daily")
    if kind:
        q = q.where(AIPlan.kind == kind)
    if status:
        q = q.where(AIPlan.status == status)
    return [proposals.serialize(p) for p in db.scalars(q.order_by(AIPlan.id.desc()).limit(limit)).all()]


@router.get("/plans/{plan_id}")
def get_plan(plan_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return proposals.serialize(proposals.owned(db, user, plan_id))


@router.post("/plans/{plan_id}/approve")
def approve(plan_id: int, data: ApproveIn | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    plan = proposals.owned(db, user, plan_id)
    result = proposals.approve(db, user, plan, (data.exclude if data else []))
    return {"plan": proposals.serialize(plan), "result": result}


@router.post("/plans/{plan_id}/reject")
def reject(plan_id: int, data: RejectIn | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    plan = proposals.owned(db, user, plan_id)
    proposals.reject(db, user, plan, data.reason if data else "")
    return proposals.serialize(plan)


# ---------- goals ----------
@router.post("/goals/{goal_id}/execution-plan")
def goal_execution_plan(goal_id: int, data: GoalPlanIn | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    goal = _goal(db, user, goal_id)
    plan = goal_engine.generate_plan(db, user, goal, data.instructions if data else "")
    log_activity(db, user.id, "goal_plan", "ai", f"AI drafted an execution plan for \"{goal.title}\"")
    db.commit()
    return plan


@router.post("/goals/{goal_id}/replan")
def goal_replan(goal_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    goal = _goal(db, user, goal_id)
    try:
        plan = goal_engine.adaptive_replan(db, user, goal)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    log_activity(db, user.id, "goal_replan", "ai", f"AI proposed an adaptive replan for \"{goal.title}\"")
    db.commit()
    return plan


# ---------- documents ----------
@router.get("/documents/{doc_id}/insights")
def document_insights(doc_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return proposals.jsonable(doc_workflow.insight_view(db, user, _doc(db, user, doc_id)))


@router.get("/insights/documents")
def all_document_insights(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Status of document analysis for every document (for badges on the documents list)."""
    from ..models import DocumentInsight

    rows = {i.document_id: i for i in db.scalars(select(DocumentInsight).where(DocumentInsight.user_id == user.id)).all()}
    docs = db.scalars(select(Document).where(Document.user_id == user.id)).all()
    return [{"document_id": d.id, "status": rows[d.id].status if d.id in rows else "pending"} for d in docs]


@router.post("/documents/{doc_id}/analyze")
def analyze_document(doc_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = _doc(db, user, doc_id)
    doc_workflow.process_document(db, user, doc, quiet=True)
    log_activity(db, user.id, "doc_analyzed", "ai", f"Re-analysed \"{doc.filename}\"")
    db.commit()
    return proposals.jsonable(doc_workflow.insight_view(db, user, doc))


@router.post("/documents/{doc_id}/plan")
def document_plan(doc_id: int, data: DocPlanIn | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    doc = _doc(db, user, doc_id)
    try:
        return doc_workflow.propose_tasks(db, user, doc, data.keys if data else None, data.goal_id if data else None)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ---------- meetings ----------
@router.post("/meetings/process")
def process_meeting(data: MeetingIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    plan = meetings.process(db, user, data.text, data.title, data.my_name)
    log_activity(db, user.id, "meeting_processed", "ai", f"Processed meeting \"{plan['title']}\"")
    db.commit()
    return plan


@router.get("/meetings")
def list_meetings(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(AIPlan).where(AIPlan.user_id == user.id, AIPlan.kind == "meeting").order_by(AIPlan.id.desc()).limit(30)).all()
    return [proposals.serialize(p) for p in rows]
