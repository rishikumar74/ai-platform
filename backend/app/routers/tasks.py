import json
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import AIQuery, Goal, Task, TaskDependency, User, utcnow
from ..schemas import BreakdownIn, BreakdownOut, BreakdownSaveIn, TaskCreate, TaskOut, TaskUpdate
from ..security import get_current_user
from ..services import llm, task_ai
from ..services.activity import log_activity

router = APIRouter(prefix="/api/tasks", tags=["Tasks"])


def dependency_maps(db: Session, user_id: int) -> tuple[dict[int, list[int]], dict[int, list[int]], set[int]]:
    """(depends_on, blocks, open task ids) for every task of the user, loaded in two queries."""
    deps, blocks = {}, {}
    for d in db.scalars(select(TaskDependency).where(TaskDependency.user_id == user_id)).all():
        deps.setdefault(d.task_id, []).append(d.depends_on_id)
        blocks.setdefault(d.depends_on_id, []).append(d.task_id)
    open_ids = set(db.scalars(select(Task.id).where(Task.user_id == user_id, Task.status != "completed")).all())
    return deps, blocks, open_ids


def serialize(task: Task, with_subtasks: bool = True, maps=None) -> TaskOut:
    today = date.today()
    deps, blocks, open_ids = maps or ({}, {}, set())
    parent_deps = deps.get(task.parent_id, []) if task.parent_id else []
    return TaskOut(
        id=task.id,
        parent_id=task.parent_id,
        goal_id=task.goal_id,
        goal_title=task.goal.title if task.goal else None,
        title=task.title,
        description=task.description or "",
        priority=task.priority,
        status=task.status,
        deadline=task.deadline,
        ai_generated=bool(task.ai_generated),
        created_at=task.created_at,
        updated_at=task.updated_at,
        completed_at=task.completed_at,
        is_overdue=bool(task.deadline and task.deadline < today and task.status != "completed"),
        subtasks=[serialize(s, False, maps) for s in task.subtasks] if with_subtasks else [],
        estimated_hours=task.estimated_hours,
        actual_hours=task.actual_hours,
        started_at=task.started_at,
        depends_on=deps.get(task.id, []),
        blocks=blocks.get(task.id, []),
        is_blocked=task.status != "completed" and any(d in open_ids for d in deps.get(task.id, []) + parent_deps),
    )


def _out(db: Session, task: Task) -> TaskOut:
    return serialize(task, maps=dependency_maps(db, task.user_id))


def set_dependencies(db: Session, user: User, task: Task, depends_on: list[int]) -> None:
    """Replace the task's dependencies, rejecting unknown tasks and cycles (A needs B needs A)."""
    wanted = list(dict.fromkeys(int(i) for i in depends_on))
    if task.id in wanted:
        raise HTTPException(status_code=400, detail="A task cannot depend on itself.")
    owned = set(db.scalars(select(Task.id).where(Task.user_id == user.id, Task.id.in_(wanted))).all()) if wanted else set()
    if len(owned) != len(wanted):
        raise HTTPException(status_code=404, detail="One of the dependency tasks was not found.")
    graph: dict[int, set[int]] = {}
    for d in db.scalars(select(TaskDependency).where(TaskDependency.user_id == user.id, TaskDependency.task_id != task.id)).all():
        graph.setdefault(d.task_id, set()).add(d.depends_on_id)
    graph[task.id] = set(wanted)
    # parent/subtask links count as edges too: a subtask cannot wait on its own parent or vice versa
    family = {task.id, *(s.id for s in task.subtasks)} | ({task.parent_id} if task.parent_id else set())
    if family & set(wanted):
        raise HTTPException(status_code=400, detail="A task cannot depend on its own parent or subtasks.")
    stack, seen = list(wanted), set()
    while stack:
        n = stack.pop()
        if n == task.id:
            raise HTTPException(status_code=400, detail="That dependency would create a cycle (the tasks would wait on each other).")
        if n in seen:
            continue
        seen.add(n)
        stack.extend(graph.get(n, ()))
    for d in db.scalars(select(TaskDependency).where(TaskDependency.task_id == task.id)).all():
        db.delete(d)
    db.flush()
    for dep in wanted:
        db.add(TaskDependency(user_id=user.id, task_id=task.id, depends_on_id=dep))


def get_owned_task(db: Session, user: User, task_id: int) -> Task:
    task = db.get(Task, task_id)
    if task is None or task.user_id != user.id:
        raise HTTPException(status_code=404, detail="Task not found.")
    return task


def check_goal(db: Session, user: User, goal_id: int | None) -> None:
    if goal_id is None:
        return
    goal = db.get(Goal, goal_id)
    if goal is None or goal.user_id != user.id:
        raise HTTPException(status_code=404, detail="Goal not found.")


def _set_status(task: Task, status: str) -> None:
    task.status = status
    task.completed_at = utcnow() if status == "completed" else None
    if status == "in_progress" and task.started_at is None:
        task.started_at = utcnow()


@router.get("", response_model=list[TaskOut])
def list_tasks(
    status: str | None = Query(default=None, pattern="^(todo|in_progress|completed|overdue|pending)$"),
    priority: str | None = Query(default=None, pattern="^(low|medium|high)$"),
    search: str | None = Query(default=None, max_length=100),
    goal_id: int | None = Query(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Top-level tasks with their subtasks nested. Filters apply to the top-level task."""
    q = select(Task).where(Task.user_id == user.id, Task.parent_id.is_(None))
    if status == "overdue":
        q = q.where(Task.status != "completed", Task.deadline < date.today())
    elif status == "pending":
        q = q.where(Task.status != "completed")
    elif status:
        q = q.where(Task.status == status)
    if priority:
        q = q.where(Task.priority == priority)
    if goal_id is not None:
        q = q.where(Task.goal_id == goal_id)
    if search:
        like = f"%{search.strip()}%"
        q = q.where(or_(Task.title.ilike(like), Task.description.ilike(like)))
    tasks = db.scalars(q.order_by(Task.status == "completed", Task.deadline.is_(None), Task.deadline, Task.id.desc())).all()
    maps = dependency_maps(db, user.id)
    return [serialize(t, maps=maps) for t in tasks]


@router.post("", response_model=TaskOut, status_code=201)
def create_task(data: TaskCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if data.parent_id is not None:
        parent = get_owned_task(db, user, data.parent_id)
        if parent.parent_id is not None:
            raise HTTPException(status_code=400, detail="Subtasks cannot have their own subtasks.")
        if data.goal_id is None:
            data.goal_id = parent.goal_id
    check_goal(db, user, data.goal_id)
    task = Task(user_id=user.id, **data.model_dump(exclude={"status", "depends_on"}))
    _set_status(task, data.status)
    db.add(task)
    db.flush()
    if data.depends_on:
        set_dependencies(db, user, task, data.depends_on)
    log_activity(db, user.id, "task_created", "task", f"Created task \"{task.title}\"")
    db.commit()
    db.refresh(task)
    return _out(db, task)


@router.get("/{task_id}", response_model=TaskOut)
def get_task(task_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _out(db, get_owned_task(db, user, task_id))


@router.put("/{task_id}", response_model=TaskOut)
def update_task(task_id: int, data: TaskUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    task = get_owned_task(db, user, task_id)
    fields = data.model_dump(exclude_unset=True)
    if "title" in fields:
        fields["title"] = (fields["title"] or "").strip()
        if not fields["title"]:
            raise HTTPException(status_code=422, detail="Title cannot be empty.")
    if "goal_id" in fields:
        check_goal(db, user, fields["goal_id"])
        for sub_task in task.subtasks:  # subtasks follow their parent's goal
            sub_task.goal_id = fields["goal_id"]
    status = fields.pop("status", None)
    depends_on = fields.pop("depends_on", None)
    if depends_on is not None:
        set_dependencies(db, user, task, depends_on)
    if "deadline" in fields and fields["deadline"] != task.deadline and task.deadline and (fields["deadline"] is None or fields["deadline"] > task.deadline):
        # recorded so the weekly review can spot categories you keep postponing
        category = task.goal.title if task.goal else f"{task.priority} priority"
        log_activity(db, user.id, "task_rescheduled", "task",
                     f"Moved deadline of \"{task.title[:120]}\" from {task.deadline} to {fields['deadline'] or 'none'} [{category[:60]}]")
    for key, value in fields.items():
        setattr(task, key, value)
    if status and status != task.status:
        _set_status(task, status)
        if status == "completed":
            log_activity(db, user.id, "task_completed", "task", f"Completed task \"{task.title}\"")
    log_activity(db, user.id, "task_updated", "task", f"Updated task \"{task.title}\"")
    db.commit()
    db.refresh(task)
    return _out(db, task)


@router.patch("/{task_id}/toggle", response_model=TaskOut)
def toggle_complete(task_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    task = get_owned_task(db, user, task_id)
    if task.status == "completed":
        _set_status(task, "todo")
        log_activity(db, user.id, "task_reopened", "task", f"Reopened task \"{task.title}\"")
    else:
        _set_status(task, "completed")
        log_activity(db, user.id, "task_completed", "task", f"Completed task \"{task.title}\"")
    db.commit()
    db.refresh(task)
    return _out(db, task)


@router.post("/{task_id}/start", response_model=TaskOut)
def start_task(task_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Mark a task in progress (records started_at for cycle-time and estimate learning)."""
    task = get_owned_task(db, user, task_id)
    if task.status == "completed":
        raise HTTPException(status_code=400, detail="This task is already completed.")
    if task.status != "in_progress":
        _set_status(task, "in_progress")
        log_activity(db, user.id, "task_started", "task", f"Started task \"{task.title}\"")
        db.commit()
        db.refresh(task)
    return _out(db, task)


@router.delete("/{task_id}", status_code=204)
def delete_task(task_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    task = get_owned_task(db, user, task_id)
    log_activity(db, user.id, "task_deleted", "task", f"Deleted task \"{task.title}\"")
    db.delete(task)
    db.commit()
    return Response(status_code=204)


@router.post("/breakdown", response_model=BreakdownOut)
def ai_breakdown(data: BreakdownIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Ask the LLM to split a large goal into subtasks. Nothing is saved until /breakdown/save."""
    try:
        result = task_ai.breakdown_goal(data.goal.strip(), data.max_subtasks, data.deadline)
    except llm.LLMNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except llm.LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    db.add(
        AIQuery(
            user_id=user.id,
            query_type="breakdown",
            question=data.goal,
            answer=json.dumps(result),
        )
    )
    log_activity(db, user.id, "ai_breakdown", "ai", f"AI broke down \"{data.goal[:80]}\" into {len(result['subtasks'])} subtasks")
    db.commit()
    return BreakdownOut(goal=data.goal, **result)


@router.post("/breakdown/save", response_model=TaskOut, status_code=201)
def save_breakdown(data: BreakdownSaveIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Create a parent task plus its subtasks (used by the AI breakdown and the agent)."""
    check_goal(db, user, data.goal_id)
    parent = Task(
        goal_id=data.goal_id,
        user_id=user.id,
        title=data.goal.strip()[:200],
        description=data.description,
        priority=data.priority,
        deadline=data.deadline,
        ai_generated=1,
    )
    db.add(parent)
    db.flush()
    for s in data.subtasks:
        desc = s.description
        db.add(
            Task(
                estimated_hours=s.estimated_hours,
                user_id=user.id,
                parent_id=parent.id,
                goal_id=data.goal_id,
                title=s.title.strip()[:200] or "Untitled step",
                description=desc,
                priority=s.priority,
                deadline=data.deadline,
                ai_generated=1,
            )
        )
    log_activity(db, user.id, "task_created", "task", f"Saved AI plan \"{parent.title}\" with {len(data.subtasks)} subtasks")
    db.commit()
    db.refresh(parent)
    return _out(db, parent)
