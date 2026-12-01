"""Decision engine: explainable priority scores, Monte Carlo deadline risk and the what-if simulator.

Everything here is computed from the user's own data (see workspace.py). Nothing is random-looking
decoration: a probability is the share of simulated futures in which the work does not finish in time.

Priority score (0-100) = sum of named factors, each shown to the user:
    deadline proximity, overdue, importance, tasks it blocks, being blocked, effort vs time left,
    goal relevance and momentum (already started).

Risk simulation:
    1. Open leaf tasks are put in work order (priority score, dependencies respected).
    2. For each of N simulated futures, every task's remaining hours are multiplied by a random factor
       drawn from the user's estimate-vs-actual history (log-normal, default spread 35%), and every
       day's available hours vary around the daily capacity (some days are lost entirely).
    3. Working through the queue gives a finish date per task in every future. P(late) is the share
       of futures where that date is after the deadline. The same random numbers are reused for the
       baseline and a what-if scenario, so differences come from the scenario, not from noise.
"""
import copy
import math
from dataclasses import replace
from datetime import date, datetime, timedelta

import numpy as np

from .workspace import TaskView, Workspace

RUNS = 400
LOST_DAY_P = 0.12  # chance a day produces no focused work (illness, events, low energy)
DAY_SPREAD = 0.25
LEVELS = [(65, "critical"), (40, "high"), (22, "medium"), (0, "low")]


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _due_text(days: int) -> str:
    if days < 0:
        return f"{_plural(-days, 'day')} overdue"
    if days == 0:
        return "due today"
    if days == 1:
        return "due tomorrow"
    return f"due in {days} days"


# ------------------------------------------------------------------------------------------------
# Priority
# ------------------------------------------------------------------------------------------------
def score_task(ws: Workspace, t: TaskView) -> dict:
    factors: list[tuple[str, float, str]] = []  # (key, points, sentence)
    dl = t.effective_deadline
    days = (dl - ws.today).days if dl else None
    if days is not None:
        if days < 0:
            factors.append(("overdue", 32 + min(-days, 6), _due_text(days)))
        else:
            factors.append(("deadline", round(30 * math.exp(-days / 5), 1), _due_text(days)))
    factors.append(("importance", {"high": 16, "medium": 9, "low": 3}.get(t.priority, 9), f"{t.priority} importance"))
    dependents = ws.open_dependents(t)
    if dependents:
        factors.append(("blocking", min(6 * len(dependents), 18), f"blocks {_plural(len(dependents), 'other task')}"))
    blockers = ws.open_blockers(t)
    if blockers:
        factors.append(("blocked", -20, f"waiting on \"{blockers[0].title}\"" + (f" and {len(blockers) - 1} more" if len(blockers) > 1 else "")))
    if days is not None and days >= 0 and t.remaining_hours:
        available = (days + 1) * ws.capacity_hours
        ratio = t.remaining_hours / available
        if ratio > 0.25:
            factors.append(("effort", round(min(14, 14 * ratio), 1), f"needs ~{t.remaining_hours:g} h of {available:g} h available before the deadline"))
    if t.child_ids and t.open:
        factors.append(("progress", 0, f"{round((1 - t.progress) * 100)}% incomplete"))
    g = ws.goal(t.goal_id)
    if g and g.status == "active":
        pts = 5.0
        if g.target_date and (g.target_date - ws.today).days <= 14:
            pts += 3
        factors.append(("goal", pts, f"part of goal \"{g.title}\""))
    if t.status == "in_progress":
        factors.append(("momentum", 5, "already in progress"))

    score = max(0.0, min(100.0, sum(f[1] for f in factors)))
    level = next(name for cut, name in LEVELS if score >= cut)
    cycle = ws.stats["cycle_by_priority"].get(t.priority) or ws.stats["avg_cycle_days"]
    shown = sorted([f for f in factors if f[1] != 0 or f[0] == "progress"], key=lambda f: -abs(f[1]))
    parts = [f[2] for f in shown[:4]]
    if cycle and t.open:
        parts.append(f"average completion time {cycle} days")
    why = f"{level.upper()} PRIORITY: " + ", ".join(parts) + "."
    confidence = 0.55 + (0.15 if dl else 0) + (0.1 if t.estimated_hours else 0) + (0.1 if ws.stats["completed_total"] >= 5 else 0) + (0.05 if ws.stats["ratio_samples"] >= 2 else 0)
    return {
        "task_id": t.id,
        "title": t.title,
        "score": round(score),
        "level": level,
        "why": why,
        "factors": [{"factor": k, "points": p, "detail": d} for k, p, d in factors],
        "confidence": round(min(confidence, 0.95), 2),
        "blocked": bool(blockers),
        "blocked_by": [{"id": b.id, "title": b.title} for b in blockers],
        "blocks": [{"id": d.id, "title": d.title} for d in dependents],
        "est_hours": t.est_hours,
        "remaining_hours": t.remaining_hours,
        "est_source": t.est_source,
        "deadline": dl,
        "days_left": days,
        "status": t.status,
        "priority": t.priority,
        "goal_title": t.goal_title,
        "parent_id": t.parent_id,
    }


def priorities(ws: Workspace, actionable_only: bool = False) -> list[dict]:
    pool = ws.actionable() if actionable_only else ws.open_tasks()
    rows = [score_task(ws, t) for t in pool]
    rows.sort(key=lambda r: (r["blocked"], -r["score"], r["deadline"] or date.max))
    return rows


# ------------------------------------------------------------------------------------------------
# Scheduling + Monte Carlo
# ------------------------------------------------------------------------------------------------
def work_order(ws: Workspace, tasks: list[TaskView], scores: dict[int, float]) -> list[TaskView]:
    """Highest priority first, but never before the tasks it depends on (list scheduling)."""
    ids = {t.id for t in tasks}
    remaining = sorted(tasks, key=lambda t: (-scores.get(t.id, 0), t.effective_deadline or date.max, t.id))
    done: set[int] = set()

    def finished(bid: int) -> bool:
        if bid in done or bid not in ws.tasks or not ws.tasks[bid].open:
            return True
        if bid in ids:
            return False
        kids = [c for c in ws.tasks[bid].child_ids if c in ids]
        return all(c in done for c in kids)  # a parent is done once its scheduled subtasks are

    order = []
    while remaining:
        pick = next((t for t in remaining if all(finished(b.id) for b in ws.open_blockers(t))), remaining[0])
        remaining.remove(pick)
        order.append(pick)
        done.add(pick.id)
    return order


def _day0_fraction() -> float:
    hour = datetime.now().hour + datetime.now().minute / 60
    return float(min(1.0, max(0.25, (21 - hour) / 12)))


def simulate(ws: Workspace, tasks: list[TaskView], capacity: float, seed: int, release: dict[int, int] | None = None, runs: int = RUNS) -> dict:
    """Return {task_id: array of finish-day indexes (0 = today)} over all runs, plus the order used."""
    scores = {t.id: score_task(ws, t)["score"] for t in tasks}
    order = work_order(ws, tasks, scores)
    release = release or {}
    if release:  # a delayed task moves behind the work that fits before its new start day
        for tid, day in release.items():
            t = next((x for x in order if x.id == tid), None)
            if t is None:
                continue
            order.remove(t)
            budget, pos = day * capacity, 0
            acc = 0.0
            for i, x in enumerate(order):
                acc += x.remaining_hours
                if acc > budget:
                    break
                pos = i + 1
            order.insert(pos, t)
    n = len(order)
    if n == 0:
        return {"order": [], "finish": {}}
    rng = np.random.default_rng(seed)
    hours = np.array([max(t.remaining_hours, 0.25) for t in order])
    sigma = ws.stats["estimate_sigma"]
    mult = np.exp(rng.normal(0.0, sigma, size=(runs, n)))
    durations = hours * mult
    horizon = int(min(400, max(14, durations.sum(axis=1).max() / max(capacity * 0.4, 0.25) + 10)))
    daily = capacity * np.clip(rng.normal(1.0, DAY_SPREAD, size=(runs, horizon)), 0.0, 1.6)
    daily[rng.random((runs, horizon)) < LOST_DAY_P] = 0.0
    daily[:, 0] *= _day0_fraction()
    cumcap = np.cumsum(daily, axis=1)
    rel_idx = [release.get(t.id) for t in order]
    finish = np.zeros((runs, n), dtype=int)
    for r in range(runs):
        cursor = 0.0
        cc = cumcap[r]
        for i in range(n):
            if rel_idx[i]:
                cursor = max(cursor, cc[min(rel_idx[i], horizon) - 1])
            cursor += durations[r, i]
            finish[r, i] = int(np.searchsorted(cc, cursor - 1e-9))
    return {"order": order, "finish": {t.id: finish[:, i] for i, t in enumerate(order)}, "mean_hours": durations.mean(axis=0), "horizon": horizon}


def _seed(ws: Workspace) -> int:
    return ws.user.id * 1000 + ws.today.toordinal() % 1000


def _deadline_index(ws: Workspace, d: date) -> int:
    return (d - ws.today).days


def _level(p: float, days_left: int) -> str:
    if days_left < 0:
        return "overdue"
    return "high" if p >= 0.6 else "medium" if p >= 0.3 else "low"


def confidence(ws: Workspace) -> float:
    acts = ws.actionable()
    with_est = sum(1 for t in acts if t.estimated_hours) / len(acts) if acts else 0
    c = 0.45 + 0.15 * with_est + 0.025 * min(ws.stats["completed_total"], 10) + (0.1 if ws.stats["ratio_samples"] >= 3 else 0)
    return round(min(c, 0.9), 2)


def _goal_tasks(ws: Workspace, goal_id: int, pool: list[TaskView]) -> list[TaskView]:
    return [t for t in pool if t.goal_id == goal_id or (t.parent_id and ws.tasks.get(t.parent_id) and ws.tasks[t.parent_id].goal_id == goal_id)]


def risk_report(ws: Workspace, tasks: list[TaskView] | None = None, capacity: float | None = None, release: dict | None = None,
                goal_targets: dict[int, date] | None = None) -> dict:
    """Deadline risk for every open task with a deadline and every active goal with a target date."""
    capacity = capacity if capacity is not None else ws.capacity_hours
    pool = tasks if tasks is not None else ws.actionable()
    sim = simulate(ws, pool, capacity, _seed(ws), release)
    order, finish = sim["order"], sim["finish"]
    runs = next(iter(finish.values())).shape[0] if finish else RUNS
    position = {t.id: i for i, t in enumerate(order)}
    cum_mean = np.cumsum(sim["mean_hours"]) if order else []
    ratio = ws.stats["estimate_ratio"]
    conf = confidence(ws)
    rows = []
    for t in order:
        dl = t.effective_deadline
        if not dl:
            continue
        days_left = _deadline_index(ws, dl)
        f = finish[t.id]
        p = 1.0 if days_left < 0 else float((f > days_left).mean())
        p50 = ws.today + timedelta(days=int(np.percentile(f, 50)))
        p90 = ws.today + timedelta(days=int(np.percentile(f, 90)))
        need = float(cum_mean[position[t.id]])
        avail = max(0.0, (days_left + 1) * capacity - capacity * (1 - _day0_fraction())) if days_left >= 0 else 0.0
        ahead = order[: position[t.id]]
        reasons, actions = [], []
        blockers = ws.open_blockers(t)
        if days_left < 0:
            reasons.append(f"The deadline passed {_plural(-days_left, 'day')} ago")
            actions.append("Finish it today or agree a new deadline")
        else:
            reasons.append(
                f"Needs about {need:.0f} h of work (this task plus {_plural(len(ahead), 'task')} ahead of it in priority order) "
                f"and about {avail:.0f} h are available by {dl.strftime('%d %b')} at {capacity:g} h/day"
            )
        if blockers:
            reasons.append(f"Blocked until \"{blockers[0].title}\" is finished")
            actions.append(f"Finish \"{blockers[0].title}\" first")
        if ratio > 1.1:
            reasons.append(f"Your tasks have taken {ratio:.1f}x their estimates so far")
        if t.status == "todo" and 0 <= days_left <= 3:
            reasons.append("Not started yet")
            actions.append("Start it today")
        if days_left >= 0 and need > avail:
            later = [x for x in ahead if x.effective_deadline and x.effective_deadline > dl and not ws.open_dependents(x)]
            if later:
                x = max(later, key=lambda x: x.remaining_hours)
                actions.append(f"Postpone \"{x.title}\" (due {x.effective_deadline.strftime('%d %b')}) to free {x.remaining_hours:g} h")
            extra = (need - avail) / (days_left + 1)
            actions.append(f"Add about {extra:.1f} h/day of focused time until the deadline")
            if p >= 0.5:
                actions.append(f"Or move the deadline to {p90.strftime('%d %b')} (90% likely finish)")
        if t.est_hours > 4 and t.status == "todo":
            actions.append("Split it into smaller steps of 2-3 h")
        rows.append({
            "task_id": t.id, "title": t.title, "priority": t.priority, "status": t.status, "deadline": dl,
            "days_left": days_left, "probability": round(p, 2), "risk": _level(p, days_left),
            "expected_finish": p50, "p90_finish": p90, "hours_needed": round(need, 1), "hours_available": round(avail, 1),
            "remaining_hours": t.remaining_hours, "reasons": reasons, "actions": actions[:3], "confidence": conf,
            "goal_id": t.goal_id or (ws.tasks[t.parent_id].goal_id if t.parent_id in ws.tasks else None),
        })
    order_key = {"overdue": 0, "high": 1, "medium": 2, "low": 3}
    rows.sort(key=lambda r: (order_key[r["risk"]], -r["probability"], r["days_left"]))

    goals = []
    for g in ws.goals:
        if g.status != "active":
            continue
        target = (goal_targets or {}).get(g.id, g.target_date)
        gt = [t for t in _goal_tasks(ws, g.id, order)]
        remaining = round(sum(t.remaining_hours for t in gt), 1)
        if not target or not gt:
            goals.append({"goal_id": g.id, "title": g.title, "target_date": target, "probability": None, "risk": "no_data",
                          "remaining_hours": remaining, "open_tasks": len(gt), "expected_finish": None, "reasons": ["No open tasks with effort or no target date"]})
            continue
        days_left = _deadline_index(ws, target)
        last = np.max(np.stack([finish[t.id] for t in gt], axis=1), axis=1)
        p = 1.0 if days_left < 0 else float((last > days_left).mean())
        p50 = ws.today + timedelta(days=int(np.percentile(last, 50)))
        p90_goal = ws.today + timedelta(days=int(np.percentile(last, 90)))
        gt_ids = {t.id for t in gt}
        competing = [t for t in order if t.id not in gt_ids and position[t.id] < max(position[x.id] for x in gt)]
        reasons = [f"{remaining:g} h of work left in {_plural(len(gt), 'open task')}",
                   f"{sum(t.remaining_hours for t in competing):.0f} h of other work is scheduled before this goal's last task"]
        if days_left >= 0:
            reasons.append(f"{_plural(days_left, 'day')} left at {capacity:g} h/day")
        late_tasks = [r for r in rows if r["goal_id"] == g.id and r["risk"] in ("overdue", "high")]
        if late_tasks:
            reasons.append(f"{_plural(len(late_tasks), 'milestone')} already at high risk or overdue")
        goals.append({"goal_id": g.id, "title": g.title, "target_date": target, "probability": round(p, 2),
                      "risk": _level(p, days_left), "remaining_hours": remaining, "open_tasks": len(gt),
                      "expected_finish": p50, "p90_finish": p90_goal, "reasons": reasons, "confidence": conf})

    with_dl = [t for t in order if t.effective_deadline and _deadline_index(ws, t.effective_deadline) >= 0]
    if with_dl:
        late_any = np.zeros(runs, dtype=bool)
        missed = np.zeros(runs)
        for t in with_dl:
            late = finish[t.id] > _deadline_index(ws, t.effective_deadline)
            late_any |= late
            missed += late
        overall = {"p_any_late": round(float(late_any.mean()), 2), "expected_missed": round(float(missed.mean()), 1), "tasks_considered": len(with_dl)}
    else:
        overall = {"p_any_late": 0.0, "expected_missed": 0.0, "tasks_considered": 0}
    overall["already_overdue"] = sum(1 for r in rows if r["risk"] == "overdue")
    return {
        "tasks": rows, "goals": goals, "overall": overall, "capacity_hours": capacity, "capacity_source": ws.capacity_source,
        "confidence": conf, "runs": RUNS, "estimate_ratio": ratio, "estimate_sigma": ws.stats["estimate_sigma"],
        "label": "AI estimate",
        "method": (f"Monte Carlo simulation of {RUNS} possible futures: tasks are worked in priority order respecting dependencies, "
                   f"durations vary by your estimate accuracy (spread {ws.stats['estimate_sigma']:.0%}) and daily hours vary around "
                   f"{capacity:g} h/day with {LOST_DAY_P:.0%} lost days. Probability = share of futures that finish after the deadline."),
    }


# ------------------------------------------------------------------------------------------------
# What-if simulator
# ------------------------------------------------------------------------------------------------
SCENARIOS = {
    "delay_task": "Delay a task by N days",
    "change_hours": "Change daily focused hours",
    "skip_task": "Skip / drop a task",
    "move_deadline": "Move a task deadline by N days",
    "move_goal": "Move a goal target date by N days",
    "add_task": "Add a new task",
}


def what_if(ws: Workspace, scenario: dict) -> dict:
    kind = scenario.get("type")
    if kind not in SCENARIOS:
        raise ValueError(f"Unknown scenario type. Use one of: {', '.join(SCENARIOS)}")
    base = risk_report(ws)
    pool = [replace(t) for t in ws.actionable()]  # shallow copies so the real workspace is untouched
    capacity = ws.capacity_hours
    release: dict[int, int] = {}
    goal_targets: dict[int, date] = {}
    days = int(scenario.get("days") or 0)
    tid = scenario.get("task_id")
    target_task = ws.tasks.get(int(tid)) if tid else None
    if kind in ("delay_task", "skip_task", "move_deadline") and not target_task:
        raise ValueError("Choose a task for this scenario.")
    if target_task:
        affected = {target_task.id, *target_task.child_ids}
    if kind == "delay_task":
        if days < 1:
            raise ValueError("Delay must be at least 1 day.")
        for t in pool:
            if t.id in affected:
                release[t.id] = days
        desc = f"Start \"{target_task.title}\" {_plural(days, 'day')} later"
    elif kind == "skip_task":
        pool = [t for t in pool if t.id not in affected]
        desc = f"Drop \"{target_task.title}\""
    elif kind == "move_deadline":
        for t in pool:
            if t.id in affected:
                t.effective_deadline = (t.effective_deadline or ws.today) + timedelta(days=days)
        desc = f"Move the deadline of \"{target_task.title}\" by {days:+d} days"
    elif kind == "change_hours":
        capacity = float(scenario.get("hours_per_day") or 0)
        if not 0.5 <= capacity <= 16:
            raise ValueError("Daily hours must be between 0.5 and 16.")
        desc = f"Work {capacity:g} h/day instead of {ws.capacity_hours:g} h/day"
    elif kind == "move_goal":
        g = ws.goal(int(scenario.get("goal_id") or 0))
        if not g or not g.target_date:
            raise ValueError("Choose a goal that has a target date.")
        goal_targets[g.id] = g.target_date + timedelta(days=days)
        desc = f"Move goal \"{g.title}\" target by {days:+d} days"
    else:  # add_task
        hours = float(scenario.get("hours") or 2)
        due = ws.today + timedelta(days=int(scenario.get("deadline_days") or 3))
        new = TaskView(id=-1, title=(scenario.get("title") or "New task")[:120], description="", priority=scenario.get("priority") or "high",
                       status="todo", deadline=due, goal_id=None, goal_title=None, parent_id=None, created_at=datetime.now(),
                       completed_at=None, started_at=None, estimated_hours=hours, actual_hours=None, ai_generated=False)
        new.est_hours = new.remaining_hours = hours
        new.effective_deadline = due
        ws = copy.copy(ws)
        ws.tasks = {**ws.tasks, -1: new}
        pool.append(new)
        desc = f"Add \"{new.title}\" ({hours:g} h, due {due.strftime('%d %b')})"

    after = risk_report(ws, pool, capacity, release, goal_targets)
    before_t = {r["task_id"]: r for r in base["tasks"]}
    changes = []
    for r in after["tasks"]:
        b = before_t.get(r["task_id"])
        if b is None or abs(r["probability"] - b["probability"]) >= 0.05 or r["deadline"] != b["deadline"]:
            changes.append({"task_id": r["task_id"], "title": r["title"], "before": b["probability"] if b else None, "after": r["probability"],
                            "deadline_before": b["deadline"] if b else None, "deadline_after": r["deadline"]})
    for tid_, b in before_t.items():
        if tid_ not in {r["task_id"] for r in after["tasks"]}:
            changes.append({"task_id": tid_, "title": b["title"], "before": b["probability"], "after": None, "removed": True})
    changes.sort(key=lambda c: -abs((c["after"] or 0) - (c["before"] or 0)))

    focus_before = focus_after = None
    focus_label = "Any deadline missed"
    if target_task and kind != "skip_task":
        fb = before_t.get(target_task.id) or next((before_t[c] for c in target_task.child_ids if c in before_t), None)
        fa = next((r for r in after["tasks"] if r["task_id"] in affected), None)
        if fb and fa:
            focus_before, focus_after, focus_label = fb["probability"], fa["probability"], f"\"{target_task.title}\" late"
    if kind == "move_goal":
        gid = int(scenario["goal_id"])
        gb = next((g for g in base["goals"] if g["goal_id"] == gid), None)
        ga = next((g for g in after["goals"] if g["goal_id"] == gid), None)
        if gb and ga and gb["probability"] is not None:
            focus_before, focus_after, focus_label = gb["probability"], ga["probability"], f"Goal \"{gb['title']}\" late"
    if focus_before is None:
        focus_before, focus_after = base["overall"]["p_any_late"], after["overall"]["p_any_late"]

    delta = focus_after - focus_before
    worst = next((c for c in changes if c.get("after") is not None and c.get("before") is not None and c["after"] - c["before"] >= 0.1
                  and (not target_task or c["task_id"] not in affected)), None)
    best = next((c for c in changes if c.get("after") is not None and c.get("before") is not None and c["before"] - c["after"] >= 0.1), None)
    focus_txt = f"{focus_label.lower()} goes from {focus_before:.0%} to {focus_after:.0%}"
    if delta >= 0.15 or (worst and worst["after"] >= 0.5):
        reasons = []
        if delta >= 0.05:
            reasons.append(focus_txt)
        if worst:
            reasons.append(f"\"{worst['title']}\" rises from {worst['before']:.0%} to {worst['after']:.0%}")
        rec = "Not recommended: " + " and ".join(reasons) + ". If you need this change, add focused hours or postpone a lower-priority task to compensate."
        verdict = "not_recommended"
    elif delta <= -0.05 or (best and not worst):
        rec = "Recommended: " + (focus_txt if delta <= -0.05 else f"\"{best['title']}\" drops from {best['before']:.0%} to {best['after']:.0%}") + "."
        verdict = "recommended"
    else:
        rec = f"Low impact: {focus_label.lower()} stays around {focus_after:.0%} ({focus_before:.0%} now). Safe to do if it helps you."
        verdict = "neutral"
    return {
        "scenario": scenario, "description": desc, "focus_label": focus_label, "before": round(focus_before, 2), "after": round(focus_after, 2),
        "overall_before": base["overall"], "overall_after": after["overall"],
        "goals_before": base["goals"], "goals_after": after["goals"],
        "changes": changes[:10], "recommendation": rec, "verdict": verdict, "confidence": after["confidence"],
        "label": "AI estimate", "method": after["method"],
    }
