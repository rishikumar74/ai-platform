"""Simple, explainable predictions computed from the user's own task history.

* Velocity  : tasks completed per day over the last 14 days.
* Forecast  : days needed to clear the pending backlog at that velocity.
* Task risk : for each open task with a deadline, how many open tasks are due before it (its
              queue position) divided by velocity gives the expected days until it gets done.
              Comparing that with the days left gives a risk level.
* Goal risk : the goal's remaining tasks plus every other open task due before the goal's target
              date, divided by velocity, versus the days left to the target date. A goal with an
              overdue or high-risk task is at least "at risk".
"""
import math
from datetime import date, datetime, timedelta

from ..models import Goal, Task, utcnow

WINDOW_DAYS = 14
PRIORITY_WEIGHT = {"high": 0, "medium": 1, "low": 2}


def velocity(tasks: list[Task], window: int = WINDOW_DAYS) -> float:
    since = utcnow() - timedelta(days=window)
    done = sum(1 for t in tasks if t.completed_at and t.completed_at >= since)
    return round(done / window, 3)


def _risk(expected_days: float, days_left: int, status: str) -> str:
    if days_left < 0:
        return "overdue"
    if expected_days > days_left + 1 or (days_left <= 1 and status == "todo"):
        return "high"
    if expected_days > days_left * 0.6:
        return "medium"
    return "low"


def task_risks(tasks: list[Task], vel: float, today: date | None = None) -> list[dict]:
    today = today or date.today()
    open_tasks = [t for t in tasks if t.status != "completed" and t.deadline]
    # Work order: earliest deadline first, then priority
    open_tasks.sort(key=lambda t: (t.deadline, PRIORITY_WEIGHT.get(t.priority, 1)))
    per_day = max(vel, 0.1)  # a new account with no history still gets a (pessimistic) estimate
    results = []
    for position, t in enumerate(open_tasks, start=1):
        days_left = (t.deadline - today).days
        progress_bonus = 0.5 if t.status == "in_progress" else 0.0
        expected = max(position - progress_bonus, 0.5) / per_day
        level = _risk(expected, days_left, t.status)
        if level == "overdue":
            reason = f"Deadline passed {-days_left} day{'s' if days_left != -1 else ''} ago"
        else:
            reason = (
                f"{position} open task{'s' if position > 1 else ''} due by then; at {vel:.1f}/day "
                f"that needs about {math.ceil(expected)} day{'s' if math.ceil(expected) != 1 else ''}, "
                f"{days_left} left"
            )
        results.append(
            {
                "task_id": t.id,
                "title": t.title,
                "priority": t.priority,
                "status": t.status,
                "deadline": t.deadline,
                "days_left": days_left,
                "expected_days": round(expected, 1),
                "risk": level,
                "reason": reason,
            }
        )
    order = {"overdue": 0, "high": 1, "medium": 2, "low": 3}
    results.sort(key=lambda r: (order[r["risk"]], r["days_left"]))
    return results


def goal_forecast(goal: Goal, goal_tasks: list[Task], vel: float, today: date | None = None, all_tasks: list[Task] | None = None) -> dict:
    today = today or date.today()
    total = len(goal_tasks)
    done = sum(1 for t in goal_tasks if t.status == "completed")
    overdue = sum(1 for t in goal_tasks if t.status != "completed" and t.deadline and t.deadline < today)
    remaining = total - done
    days_left = (goal.target_date - today).days if goal.target_date else None
    if goal.status == "completed" or (total and remaining == 0):
        forecast = "done"
    elif not total or days_left is None:
        forecast = "no_data"
    elif days_left < 0:
        forecast = "behind"
    else:
        # Other open work due before the target date competes for the same time
        competing = sum(
            1 for t in (all_tasks or [])
            if t.goal_id != goal.id and t.status != "completed" and t.deadline and t.deadline <= goal.target_date
        )
        needed = (remaining + competing) / max(vel, 0.1)
        forecast = "on_track" if needed <= days_left else "at_risk" if needed <= days_left * 1.5 else "behind"
        # A goal is only on track if its own milestones are too
        if forecast == "on_track" and all_tasks:
            ids = {t.id for t in goal_tasks}
            if any(r["task_id"] in ids and r["risk"] in ("overdue", "high") for r in task_risks(all_tasks, vel, today)):
                forecast = "at_risk"
    return {
        "total_tasks": total,
        "completed_tasks": done,
        "overdue_tasks": overdue,
        "progress": round(done / total * 100, 1) if total else 0.0,
        "days_left": days_left,
        "forecast": forecast,
    }


def summary(tasks: list[Task], goals: list[Goal]) -> dict:
    today = date.today()
    vel = velocity(tasks)
    since7, since14 = utcnow() - timedelta(days=7), utcnow() - timedelta(days=14)
    last7 = sum(1 for t in tasks if t.completed_at and t.completed_at >= since7)
    prev7 = sum(1 for t in tasks if t.completed_at and since14 <= t.completed_at < since7)
    pending = [t for t in tasks if t.status != "completed"]
    days_to_clear = math.ceil(len(pending) / vel) if vel > 0 and pending else (0 if not pending else None)
    risks = task_risks(tasks, vel, today)
    goal_rows = []
    for g in goals:
        gt = [t for t in tasks if t.goal_id == g.id]
        goal_rows.append({"goal_id": g.id, "title": g.title, "target_date": g.target_date, **goal_forecast(g, gt, vel, today, tasks)})
    return {
        "velocity_per_day": vel,
        "velocity_per_week": round(vel * 7, 1),
        "completed_last_7": last7,
        "completed_prev_7": prev7,
        "trend": "up" if last7 > prev7 else "down" if last7 < prev7 else "flat",
        "pending": len(pending),
        "days_to_clear": days_to_clear,
        "forecast_clear_date": (today + timedelta(days=days_to_clear)) if days_to_clear is not None else None,
        "risk_counts": {k: sum(1 for r in risks if r["risk"] == k) for k in ("overdue", "high", "medium", "low")},
        "task_risks": risks[:12],
        "goals": goal_rows,
        "method": "Velocity = tasks completed per day over the last 14 days. Forecasts divide remaining work by that velocity.",
    }
