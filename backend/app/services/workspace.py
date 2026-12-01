"""Unified AI context layer.

One place that loads everything the AI knows about a user's workspace (tasks, dependencies, goals,
documents, memory, recent activity) and derives the shared facts every feature uses: effort
estimates, dependency graph, capacity and history statistics. The priority engine, risk prediction,
what-if simulator, planner, recommendations, cross-context Q&A and the agent all start from here, so
they always agree with each other.
"""
import math
import re
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ActivityLog, AIMemory, Document, DocumentInsight, Goal, Task, TaskDependency, User, WorkspaceEvent, utcnow

DEFAULT_HOURS = {"high": 3.0, "medium": 2.0, "low": 1.0}
DEFAULT_CAPACITY = 4.0  # focused hours per day when the user has not set a preference
_EFFORT_RE = re.compile(r"estimated effort:\s*([\d.]+)\s*h", re.I)


@dataclass
class TaskView:
    """A plain, detached snapshot of a task with everything the engines need."""

    id: int
    title: str
    description: str
    priority: str
    status: str
    deadline: date | None
    goal_id: int | None
    goal_title: str | None
    parent_id: int | None
    created_at: datetime
    completed_at: datetime | None
    started_at: datetime | None
    estimated_hours: float | None
    actual_hours: float | None
    ai_generated: bool
    child_ids: list[int] = field(default_factory=list)
    depends_on: list[int] = field(default_factory=list)
    blocks: list[int] = field(default_factory=list)
    # derived
    est_hours: float = 0.0  # calibrated estimate for the whole task
    est_source: str = ""
    remaining_hours: float = 0.0
    progress: float = 0.0  # 0..1
    effective_deadline: date | None = None  # own deadline, or the parent's when the subtask has none

    @property
    def open(self) -> bool:
        return self.status != "completed"


@dataclass
class Workspace:
    user: User
    today: date
    tasks: dict[int, TaskView]
    goals: list[Goal]
    documents: list[Document]
    insights: dict[int, dict]
    memory: list[AIMemory]
    activity: list[ActivityLog]
    events: list[WorkspaceEvent]
    capacity_hours: float
    capacity_source: str
    day_start: str
    stats: dict

    # ---- helpers ----
    def open_tasks(self) -> list[TaskView]:
        return [t for t in self.tasks.values() if t.open]

    def actionable(self) -> list[TaskView]:
        """Open leaf work: tasks without open subtasks (a parent's effort lives in its subtasks)."""
        out = []
        for t in self.tasks.values():
            if not t.open:
                continue
            if any(self.tasks[c].open for c in t.child_ids if c in self.tasks):
                continue
            out.append(t)
        return out

    def open_blockers(self, t: TaskView) -> list[TaskView]:
        ids = list(t.depends_on)
        if t.parent_id and t.parent_id in self.tasks:  # a subtask inherits its parent's dependencies
            ids += self.tasks[t.parent_id].depends_on
        return [self.tasks[i] for i in dict.fromkeys(ids) if i in self.tasks and self.tasks[i].open]

    def open_dependents(self, t: TaskView) -> list[TaskView]:
        return [self.tasks[i] for i in t.blocks if i in self.tasks and self.tasks[i].open]

    def goal(self, goal_id: int | None) -> Goal | None:
        return next((g for g in self.goals if g.id == goal_id), None)

    def pref(self, key: str) -> str | None:
        m = next((m for m in self.memory if m.kind == "preference" and m.key == key), None)
        return m.content if m else None


def _hist_stats(views: list[TaskView], now: datetime) -> dict:
    done = [t for t in views if t.completed_at]
    # How much longer than estimated things really take (only tasks that recorded both numbers)
    ratios = [t.actual_hours / t.estimated_hours for t in done if t.actual_hours and t.estimated_hours and t.estimated_hours > 0]
    ratios = [min(max(r, 0.2), 5.0) for r in ratios]
    if len(ratios) >= 2:
        ratio = statistics.median(ratios)
        logs = [math.log(r) for r in ratios]
        sigma = max(0.2, min(statistics.pstdev(logs), 0.9))
    else:
        ratio, sigma = 1.0, 0.35
    # Cycle time: days from start (or creation) to completion, last 60 days
    recent = [t for t in done if t.completed_at >= now - timedelta(days=60)]
    cycle = [max((t.completed_at - (t.started_at or t.created_at)).total_seconds() / 86400, 0.05) for t in recent]
    by_priority = {}
    for p in ("high", "medium", "low"):
        vals = [max((t.completed_at - (t.started_at or t.created_at)).total_seconds() / 86400, 0.05) for t in recent if t.priority == p]
        if vals:
            by_priority[p] = round(statistics.mean(vals), 1)
    since14 = now - timedelta(days=14)
    done14 = [t for t in done if t.completed_at >= since14]
    hours14 = sum((t.actual_hours or t.est_hours or DEFAULT_HOURS.get(t.priority, 2.0)) for t in done14)
    return {
        "estimate_ratio": round(ratio, 2),
        "estimate_sigma": round(sigma, 2),
        "ratio_samples": len(ratios),
        "avg_cycle_days": round(statistics.mean(cycle), 1) if cycle else None,
        "cycle_by_priority": by_priority,
        "completed_total": len(done),
        "completed_14d": len(done14),
        "observed_hours_per_day": round(hours14 / 14, 2),
    }


def _estimate(t: TaskView, ratio: float, samples: int) -> None:
    if t.estimated_hours:
        base, src = t.estimated_hours, "your estimate"
    else:
        m = _EFFORT_RE.search(t.description or "")
        if m:
            base, src = float(m.group(1)), "AI plan estimate"
        else:
            base, src = DEFAULT_HOURS.get(t.priority, 2.0), f"default for {t.priority} priority"
    if samples >= 2 and abs(ratio - 1) >= 0.05:
        t.est_hours = round(base * ratio, 1)
        t.est_source = f"{src}, x{ratio:.2f} calibrated from {samples} finished tasks"
    else:
        t.est_hours = round(base, 1)
        t.est_source = src


def load(db: Session, user: User, today: date | None = None, light: bool = False) -> Workspace:
    today = today or date.today()
    now = utcnow()
    rows = db.scalars(select(Task).where(Task.user_id == user.id)).all()
    views: dict[int, TaskView] = {}
    for r in rows:
        views[r.id] = TaskView(
            id=r.id, title=r.title, description=r.description or "", priority=r.priority, status=r.status,
            deadline=r.deadline, goal_id=r.goal_id, goal_title=r.goal.title if r.goal else None, parent_id=r.parent_id,
            created_at=r.created_at, completed_at=r.completed_at, started_at=r.started_at,
            estimated_hours=r.estimated_hours, actual_hours=r.actual_hours, ai_generated=bool(r.ai_generated),
        )
    for v in views.values():
        if v.parent_id in views:
            views[v.parent_id].child_ids.append(v.id)
    for d in db.scalars(select(TaskDependency).where(TaskDependency.user_id == user.id)).all():
        if d.task_id in views and d.depends_on_id in views:
            views[d.task_id].depends_on.append(d.depends_on_id)
            views[d.depends_on_id].blocks.append(d.task_id)

    memory = db.scalars(select(AIMemory).where(AIMemory.user_id == user.id).order_by(AIMemory.pinned.desc(), AIMemory.updated_at.desc())).all()
    # first pass of estimates without calibration, needed for the history stats
    for v in views.values():
        _estimate(v, 1.0, 0)
    stats = _hist_stats(list(views.values()), now)
    for v in views.values():
        _estimate(v, stats["estimate_ratio"], stats["ratio_samples"])
    # parents: effort and progress come from their subtasks
    for v in views.values():
        kids = [views[c] for c in v.child_ids]
        if kids:
            v.est_hours = round(sum(k.est_hours for k in kids), 1)
            v.est_source = f"sum of {len(kids)} subtasks"
            v.progress = sum(1 for k in kids if not k.open) / len(kids)
            v.remaining_hours = round(sum(k.est_hours for k in kids if k.open), 1)
        else:
            if not v.open:
                v.progress = 1.0
            elif v.actual_hours and v.est_hours:  # hours already logged on a running task
                v.progress = min(v.actual_hours / v.est_hours, 0.9)
            v.remaining_hours = 0.0 if not v.open else round(v.est_hours * (1 - v.progress), 1)
    for v in views.values():
        parent = views.get(v.parent_id) if v.parent_id else None
        v.effective_deadline = v.deadline or (parent.deadline if parent else None)

    m = next((m for m in memory if m.kind == "preference" and m.key == "capacity_hours"), None)
    try:
        pref_capacity = float(m.content) if m else None
    except ValueError:
        pref_capacity = None
    if pref_capacity:
        capacity, cap_src = pref_capacity, "your setting"
    else:
        capacity, cap_src = DEFAULT_CAPACITY, "default (set it in AI Memory)"
    if stats["completed_14d"] >= 5 and not pref_capacity:
        # Blend the default with what the user actually got through in the last two weeks
        capacity = round(max(1.0, 0.5 * DEFAULT_CAPACITY + 0.5 * stats["observed_hours_per_day"]), 1)
        cap_src = f"blend of default {DEFAULT_CAPACITY:g} h and your last-14-day pace {stats['observed_hours_per_day']} h"
    day_start = next((m.content for m in memory if m.kind == "preference" and m.key == "day_start"), None) or "09:00"

    goals = db.scalars(select(Goal).where(Goal.user_id == user.id).order_by(Goal.id)).all()
    docs, insights, activity, events = [], {}, [], []
    if not light:
        import json

        docs = db.scalars(select(Document).where(Document.user_id == user.id).order_by(Document.id.desc())).all()
        for ins in db.scalars(select(DocumentInsight).where(DocumentInsight.user_id == user.id, DocumentInsight.status == "ready")).all():
            try:
                insights[ins.document_id] = json.loads(ins.data_json)
            except ValueError:
                pass
        activity = db.scalars(
            select(ActivityLog).where(ActivityLog.user_id == user.id).order_by(ActivityLog.created_at.desc()).limit(60)
        ).all()
        events = db.scalars(
            select(WorkspaceEvent).where(WorkspaceEvent.user_id == user.id).order_by(WorkspaceEvent.created_at.desc()).limit(40)
        ).all()
    return Workspace(
        user=user, today=today, tasks=views, goals=list(goals), documents=list(docs), insights=insights,
        memory=list(memory), activity=list(activity), events=list(events), capacity_hours=capacity,
        capacity_source=cap_src, day_start=day_start, stats=stats,
    )
