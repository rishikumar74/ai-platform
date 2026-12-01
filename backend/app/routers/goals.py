from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Goal, Task, User
from ..schemas import GoalIn, GoalOut, GoalUpdate
from ..security import get_current_user
from ..services import predictions
from ..services.activity import log_activity

router = APIRouter(prefix="/api/goals", tags=["Goals"])


def _out(goal: Goal, goal_tasks: list[Task], vel: float, all_tasks: list[Task] | None = None) -> GoalOut:
    return GoalOut(
        id=goal.id,
        title=goal.title,
        description=goal.description or "",
        target_date=goal.target_date,
        status=goal.status,
        created_at=goal.created_at,
        **predictions.goal_forecast(goal, goal_tasks, vel, all_tasks=all_tasks),
    )


def _owned(db: Session, user: User, goal_id: int) -> Goal:
    goal = db.get(Goal, goal_id)
    if goal is None or goal.user_id != user.id:
        raise HTTPException(status_code=404, detail="Goal not found.")
    return goal


def _context(db: Session, user: User):
    tasks = db.scalars(select(Task).where(Task.user_id == user.id)).all()
    return tasks, predictions.velocity(tasks)


@router.get("", response_model=list[GoalOut])
def list_goals(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    tasks, vel = _context(db, user)
    goals = db.scalars(select(Goal).where(Goal.user_id == user.id).order_by(Goal.status, Goal.target_date.is_(None), Goal.target_date, Goal.id)).all()
    return [_out(g, [t for t in tasks if t.goal_id == g.id], vel, tasks) for g in goals]


@router.post("", response_model=GoalOut, status_code=201)
def create_goal(data: GoalIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    goal = Goal(user_id=user.id, **data.model_dump())
    db.add(goal)
    log_activity(db, user.id, "goal_created", "goal", f"Created goal \"{goal.title}\"")
    db.commit()
    db.refresh(goal)
    tasks, vel = _context(db, user)
    return _out(goal, [], vel)


@router.put("/{goal_id}", response_model=GoalOut)
def update_goal(goal_id: int, data: GoalUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    goal = _owned(db, user, goal_id)
    fields = data.model_dump(exclude_unset=True)
    if "title" in fields and fields["title"]:
        fields["title"] = fields["title"].strip()
    for k, v in fields.items():
        setattr(goal, k, v)
    if fields.get("status") == "completed":
        log_activity(db, user.id, "goal_completed", "goal", f"Completed goal \"{goal.title}\"")
    else:
        log_activity(db, user.id, "goal_updated", "goal", f"Updated goal \"{goal.title}\"")
    db.commit()
    db.refresh(goal)
    tasks, vel = _context(db, user)
    return _out(goal, [t for t in tasks if t.goal_id == goal.id], vel, tasks)


@router.delete("/{goal_id}", status_code=204)
def delete_goal(goal_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    goal = _owned(db, user, goal_id)
    # Keep the tasks, just unlink them from the goal
    for t in db.scalars(select(Task).where(Task.goal_id == goal.id)).all():
        t.goal_id = None
    log_activity(db, user.id, "goal_deleted", "goal", f"Deleted goal \"{goal.title}\"")
    db.delete(goal)
    db.commit()
    return Response(status_code=204)
