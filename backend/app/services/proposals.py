"""Approval gate for everything the AI wants to change.

AI features never write to the workspace directly. They store an AIPlan (status "proposed") whose
payload lists actions; the user reviews it and approves (optionally excluding items) or rejects it.
Only approve() executes, and only these non-destructive action types exist:

    create_tasks     new tasks / milestones with deadlines, estimates and dependencies
    reschedule       move task deadlines (old values are kept in the plan result for undo by hand)
    set_priority     change task priorities
    update_goal      move a goal's target date
    create_note      save a text note as a searchable document (e.g. a briefing or summary)
    save_memory      remember a decision, requirement or preference

There is deliberately no delete action: removing work always stays a manual user decision.
"""
import json
from datetime import date

from fastapi import HTTPException
from sqlalchemy.orm import Session

from ..models import AIMemory, AIPlan, Goal, Task, TaskDependency, User, utcnow
from .activity import log_activity

ACTION_TYPES = {"create_tasks", "reschedule", "set_priority", "update_goal", "create_note", "save_memory"}


def _d(v) -> date | None:
    if not v:
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def jsonable(obj):
    if isinstance(obj, dict):
        return {k: jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [jsonable(v) for v in obj]
    if isinstance(obj, date):
        return obj.isoformat()
    return obj


def create(db: Session, user: User, kind: str, title: str, actions: list[dict], rationale: str = "", extra: dict | None = None,
           goal_id: int | None = None, document_id: int | None = None, llm_used: bool = False) -> AIPlan:
    for a in actions:
        if a.get("type") not in ACTION_TYPES:
            raise ValueError(f"Unsupported action {a.get('type')}")
    plan = AIPlan(user_id=user.id, kind=kind, title=title[:200], rationale=rationale, goal_id=goal_id, document_id=document_id,
                  payload_json=json.dumps(jsonable({**(extra or {}), "actions": actions})), llm_used=int(bool(llm_used)))
    db.add(plan)
    db.flush()
    return plan


def serialize(plan: AIPlan) -> dict:
    return {
        "id": plan.id, "kind": plan.kind, "title": plan.title, "status": plan.status, "rationale": plan.rationale,
        "goal_id": plan.goal_id, "document_id": plan.document_id, "payload": json.loads(plan.payload_json or "{}"),
        "result": json.loads(plan.result_json or "{}"), "llm_used": bool(plan.llm_used), "created_at": plan.created_at,
        "decided_at": plan.decided_at, "plan_date": plan.plan_date,
    }


def owned(db: Session, user: User, plan_id: int) -> AIPlan:
    plan = db.get(AIPlan, plan_id)
    if plan is None or plan.user_id != user.id:
        raise HTTPException(status_code=404, detail="Plan not found.")
    return plan


def _own_task(db: Session, user: User, task_id) -> Task | None:
    t = db.get(Task, int(task_id)) if task_id else None
    return t if t and t.user_id == user.id else None


def _create_tasks(db: Session, user: User, action: dict, exclude: set[str]) -> list[int]:
    items = [i for i in action.get("items", []) if i.get("key") not in exclude]
    keys = {i["key"] for i in items}
    created: dict[str, Task] = {}
    default_goal = action.get("goal_id")
    if default_goal:
        g = db.get(Goal, int(default_goal))
        if g is None or g.user_id != user.id:
            default_goal = None
    # parents first so subtasks can point at them
    for item in sorted(items, key=lambda i: bool(i.get("parent_key") or i.get("parent_id"))):
        parent = created.get(item.get("parent_key")) if item.get("parent_key") else _own_task(db, user, item.get("parent_id"))
        if item.get("parent_key") and item.get("parent_key") not in keys:
            parent = None  # its parent was excluded: keep the task as a top-level task
        if parent is not None and parent.parent_id is not None:
            parent = None
        priority = item.get("priority") if item.get("priority") in ("low", "medium", "high") else "medium"
        try:
            hours = round(float(item["estimated_hours"]), 1) if item.get("estimated_hours") else None
        except (TypeError, ValueError):
            hours = None
        t = Task(
            user_id=user.id, parent_id=parent.id if parent else None,
            goal_id=(parent.goal_id if parent else None) or item.get("goal_id") or default_goal,
            title=str(item.get("title") or "Untitled")[:200], description=str(item.get("description") or "")[:5000],
            priority=priority, status="todo", deadline=_d(item.get("deadline")), estimated_hours=hours, ai_generated=1,
        )
        db.add(t)
        db.flush()
        created[item["key"]] = t
    for item in items:
        t = created[item["key"]]
        deps = [created[k].id for k in item.get("depends_on", []) if k in created]
        deps += [int(i) for i in item.get("depends_on_ids", []) if _own_task(db, user, i)]
        for dep in dict.fromkeys(deps):
            if dep != t.id:
                db.add(TaskDependency(user_id=user.id, task_id=t.id, depends_on_id=dep))
    return [t.id for t in created.values()]


def approve(db: Session, user: User, plan: AIPlan, exclude: list[str] | None = None) -> dict:
    if plan.status != "proposed":
        raise HTTPException(status_code=409, detail=f"This plan is already {plan.status}.")
    exclude_set = set(exclude or [])
    payload = json.loads(plan.payload_json or "{}")
    result = {"created_task_ids": [], "rescheduled": [], "priorities": [], "notes": [], "memories": [], "goals": []}
    for action in payload.get("actions", []):
        kind = action.get("type")
        if kind == "create_tasks":
            result["created_task_ids"] += _create_tasks(db, user, action, exclude_set)
        elif kind == "reschedule":
            for ch in action.get("changes", []):
                t = _own_task(db, user, ch.get("task_id"))
                new = _d(ch.get("new_deadline"))
                if t and new and f"t:{t.id}" not in exclude_set and t.status != "completed":
                    result["rescheduled"].append({"task_id": t.id, "title": t.title, "old": t.deadline.isoformat() if t.deadline else None, "new": new.isoformat()})
                    t.deadline = new
        elif kind == "set_priority":
            for ch in action.get("changes", []):
                t = _own_task(db, user, ch.get("task_id"))
                if t and ch.get("priority") in ("low", "medium", "high") and f"p:{t.id}" not in exclude_set:
                    result["priorities"].append({"task_id": t.id, "old": t.priority, "new": ch["priority"]})
                    t.priority = ch["priority"]
        elif kind == "update_goal":
            g = db.get(Goal, int(action.get("goal_id") or 0))
            new = _d(action.get("target_date"))
            if g and g.user_id == user.id and new and "goal" not in exclude_set:
                result["goals"].append({"goal_id": g.id, "old": g.target_date.isoformat() if g.target_date else None, "new": new.isoformat()})
                g.target_date = new
        elif kind == "create_note":
            if f"note:{action.get('title')}" in exclude_set:
                continue
            from ..routers.documents import ingest_file  # late import: documents router imports services

            name = "".join(c if c.isalnum() or c in " -_" else "_" for c in action.get("title", "AI note"))[:80].strip() or "AI note"
            doc = ingest_file(db, user, f"{name}.txt", action.get("content", "").encode("utf-8"), commit=False)
            result["notes"].append({"document_id": doc.id, "filename": doc.filename})
        elif kind == "save_memory":
            if "memory" in exclude_set:
                continue
            m = AIMemory(user_id=user.id, kind=action.get("kind", "decision"), content=str(action.get("content", ""))[:2000], source=f"Approved plan: {plan.title}"[:200])
            db.add(m)
            db.flush()
            result["memories"].append(m.id)
    plan.status = "applied"
    plan.decided_at = utcnow()
    plan.result_json = json.dumps(result)
    parts = []
    if result["created_task_ids"]:
        parts.append(f"{len(result['created_task_ids'])} tasks created")
    if result["rescheduled"]:
        parts.append(f"{len(result['rescheduled'])} deadlines moved")
    if result["priorities"]:
        parts.append(f"{len(result['priorities'])} priorities changed")
    if result["goals"]:
        parts.append("goal date moved")
    if result["notes"]:
        parts.append(f"{len(result['notes'])} note saved")
    summary = ", ".join(parts) or "nothing to apply"
    log_activity(db, user.id, "plan_applied", "ai", f"Approved AI plan \"{plan.title}\": {summary}")
    # Approved decisions are remembered so later plans respect them (visible and deletable in AI Memory)
    if plan.kind in ("goal_execution", "adaptive", "document", "meeting", "agent"):
        db.add(AIMemory(user_id=user.id, kind="decision", content=f"Approved \"{plan.title}\" ({summary}).", source=f"plan #{plan.id}"))
    db.commit()
    result["summary"] = summary
    return result


def reject(db: Session, user: User, plan: AIPlan, reason: str = "") -> None:
    if plan.status != "proposed":
        raise HTTPException(status_code=409, detail=f"This plan is already {plan.status}.")
    plan.status = "rejected"
    plan.decided_at = utcnow()
    plan.result_json = json.dumps({"reason": reason[:500]})
    log_activity(db, user.id, "plan_rejected", "ai", f"Rejected AI plan \"{plan.title}\"")
    if reason.strip():
        db.add(AIMemory(user_id=user.id, kind="decision", content=f"Rejected \"{plan.title}\": {reason.strip()[:300]}", source=f"plan #{plan.id}"))
    db.commit()
