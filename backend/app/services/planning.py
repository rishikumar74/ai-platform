"""AI daily plan, weekly review and progress coach.

Daily plan  : today's focused hours are filled with the highest-priority unblocked work, in blocks of
              at most 2 h with short breaks, starting at the user's day start (or now, if later).
              The plan is editable; a saved plan is kept per day so it can be compared with what
              actually got done (the coach uses that).
Weekly review: facts from the last 7 days plus detected patterns (postponed categories, estimate
              accuracy, missed deadlines, best weekday). An LLM, when configured, only writes the
              narrative on top of these computed facts.
Coach       : planned vs actual, pace vs what the deadlines need, and concrete adjustments
              (reschedule, reprioritise, split, rebalance) that can be applied through a proposal.
"""
import json
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ActivityLog, AIPlan, User, utcnow
from . import engine, llm, workspace

BLOCK_MAX = 2.0
BREAK_MIN = 15


def _t(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _m(hhmm: str) -> int:
    try:
        h, m = hhmm.split(":")
        return int(h) * 60 + int(m)
    except (ValueError, AttributeError):
        return 9 * 60


def build_daily(ws: workspace.Workspace, start_now: bool = True) -> dict:
    rows = [r for r in engine.priorities(ws, actionable_only=True) if not r["blocked"]]
    start = _m(ws.day_start)
    now = datetime.now()
    if start_now and ws.today == date.today():
        now_min = now.hour * 60 + now.minute
        start = max(start, ((now_min + 14) // 15) * 15)
    budget = ws.capacity_hours * 60
    end_of_day = 22 * 60
    blocks, cursor, used = [], start, 0
    planned_ids = []
    lunch_done = cursor >= 14 * 60
    LUNCH = 13 * 60
    for r in rows:
        if used >= budget - 20 or cursor >= end_of_day - 30:
            break
        remaining = max(r["remaining_hours"], 0.25) * 60
        part = 1
        while remaining > 0 and used < budget - 20 and cursor < end_of_day - 30:
            if not lunch_done and cursor >= LUNCH:
                blocks.append({"start": _t(cursor), "end": _t(cursor + 45), "kind": "break", "title": "Lunch break"})
                cursor += 45
                lunch_done = True
                continue
            length = int(min(remaining, BLOCK_MAX * 60, budget - used))
            if not lunch_done and cursor < LUNCH < cursor + length:
                if LUNCH - cursor >= 30:
                    length = LUNCH - cursor
                else:
                    blocks.append({"start": _t(cursor), "end": _t(LUNCH + 45), "kind": "break", "title": "Lunch break"})
                    cursor = LUNCH + 45
                    lunch_done = True
                    continue
            length = max(15, (length // 15) * 15)
            multi = remaining > length or part > 1
            blocks.append({"start": _t(cursor), "end": _t(cursor + length), "kind": "task", "task_id": r["task_id"],
                           "title": r["title"] + (f" (part {part})" if multi else ""), "hours": round(length / 60, 2),
                           "reason": r["why"], "score": r["score"], "deadline": r["deadline"]})
            planned_ids.append(r["task_id"])
            cursor += length
            used += length
            remaining -= length
            part += 1
            if used < budget - 20 and not (not lunch_done and cursor >= LUNCH):
                blocks.append({"start": _t(cursor), "end": _t(cursor + BREAK_MIN), "kind": "break", "title": "Short break"})
                cursor += BREAK_MIN
    while blocks and blocks[-1]["kind"] == "break":
        blocks.pop()
    planned = set(planned_ids)
    later = [{"task_id": r["task_id"], "title": r["title"], "score": r["score"], "deadline": r["deadline"]} for r in rows if r["task_id"] not in planned][:6]
    blocked = [{"task_id": r["task_id"], "title": r["title"], "blocked_by": r["blocked_by"]} for r in engine.priorities(ws, actionable_only=True) if r["blocked"]][:5]
    focus_h = round(used / 60, 1)
    rationale = (f"{focus_h:g} h of focused work planned ({ws.capacity_hours:g} h/day capacity, {ws.capacity_source}). "
                 "Tasks are ordered by AI priority; blocked tasks are left out until their blockers are done.")
    return {"date": ws.today, "blocks": blocks, "later": later, "blocked": blocked, "focus_hours": focus_h, "rationale": rationale,
            "capacity_hours": ws.capacity_hours, "day_start": ws.day_start}


def saved_daily(db: Session, user: User, day: date) -> AIPlan | None:
    return db.scalar(select(AIPlan).where(AIPlan.user_id == user.id, AIPlan.kind == "daily", AIPlan.plan_date == day).order_by(AIPlan.id.desc()))


def daily_view(db: Session, user: User, regenerate: bool = False) -> dict:
    ws = workspace.load(db, user, light=True)
    plan = None if regenerate else saved_daily(db, user, ws.today)
    if plan:
        data = json.loads(plan.payload_json)
        data.update({"saved": True, "plan_id": plan.id, "saved_at": plan.decided_at or plan.created_at})
    else:
        data = build_daily(ws)
        data["saved"] = False
    status = {t.id: t.status for t in ws.tasks.values()}
    for b in data["blocks"]:
        if b.get("task_id"):
            b["status"] = status.get(b["task_id"], "deleted")
    return engine_jsonable(data)


def engine_jsonable(d):
    from .proposals import jsonable

    return jsonable(d)


def save_daily(db: Session, user: User, blocks: list[dict], note: str = "") -> dict:
    today = date.today()
    clean = []
    for b in blocks[:40]:
        clean.append({"start": str(b.get("start", ""))[:5], "end": str(b.get("end", ""))[:5], "kind": "break" if b.get("kind") == "break" else "task",
                      "task_id": b.get("task_id"), "title": str(b.get("title", ""))[:200], "hours": b.get("hours"), "reason": str(b.get("reason") or "")[:400]})
    clean.sort(key=lambda b: b["start"])
    focus = 0.0
    for b in clean:
        if b["kind"] == "task":
            focus += max(_m(b["end"]) - _m(b["start"]), 0) / 60
    plan = saved_daily(db, user, today)
    payload = {"date": today.isoformat(), "blocks": clean, "focus_hours": round(focus, 1), "note": note[:500],
               "rationale": "Your edited plan.", "later": [], "blocked": []}
    if plan is None:
        plan = AIPlan(user_id=user.id, kind="daily", title=f"Daily plan {today.isoformat()}", status="saved", plan_date=today)
        db.add(plan)
    plan.payload_json = json.dumps(payload)
    plan.decided_at = utcnow()
    db.commit()
    return daily_view(db, user)


# ------------------------------------------------------------------------------------------------
def _patterns(ws: workspace.Workspace, db: Session) -> list[dict]:
    out = []
    now = utcnow()
    since30 = now - timedelta(days=30)
    reschedules = db.scalars(select(ActivityLog).where(ActivityLog.user_id == ws.user.id, ActivityLog.action == "task_rescheduled",
                                                       ActivityLog.created_at >= since30)).all()
    if reschedules:
        cats = Counter()
        for a in reschedules:
            # description: Moved deadline of "title" from X to Y [category]
            cat = a.description.rsplit("[", 1)[-1].rstrip("]") if "[" in a.description else "uncategorised"
            cats[cat] += 1
        cat, n = cats.most_common(1)[0]
        if n >= 2:
            out.append({"type": "postponing", "text": f"You postponed {n} tasks in \"{cat}\" in the last 30 days, more than any other category.", "evidence": f"{len(reschedules)} deadline moves recorded"})
    done = [t for t in ws.tasks.values() if t.completed_at and t.completed_at >= since30]
    late = [t for t in done if t.deadline and t.completed_at.date() > t.deadline]
    if done and late:
        by_p = Counter(t.priority for t in late)
        p, n = by_p.most_common(1)[0]
        out.append({"type": "late_finishes", "text": f"{len(late)} of {len(done)} tasks finished after their deadline in the last 30 days; most were {p} priority ({n}).", "evidence": "completed_at vs deadline"})
    if ws.stats["ratio_samples"] >= 2:
        r = ws.stats["estimate_ratio"]
        if r > 1.15:
            out.append({"type": "underestimate", "text": f"You underestimate effort: tasks take {r:.1f}x your estimate (median of {ws.stats['ratio_samples']} tasks).", "evidence": "actual_hours / estimated_hours"})
        elif r < 0.85:
            out.append({"type": "overestimate", "text": f"You overestimate effort: tasks take {r:.1f}x your estimate.", "evidence": "actual_hours / estimated_hours"})
    open_by_goal = defaultdict(int)
    overdue_by_cat = Counter()
    for t in ws.open_tasks():
        cat = t.goal_title or f"{t.priority} priority"
        open_by_goal[cat] += 1
        if t.effective_deadline and t.effective_deadline < ws.today:
            overdue_by_cat[cat] += 1
    if overdue_by_cat:
        cat, n = overdue_by_cat.most_common(1)[0]
        if n >= 2:
            out.append({"type": "overdue_cluster", "text": f"{n} overdue tasks are in \"{cat}\"; this area keeps slipping.", "evidence": "open tasks past deadline"})
    weekday = Counter(t.completed_at.strftime("%A") for t in done)
    if len(done) >= 5:
        day, n = weekday.most_common(1)[0]
        out.append({"type": "best_day", "text": f"You complete the most tasks on {day}s ({n} of {len(done)} in 30 days). Plan demanding work then.", "evidence": "completions by weekday"})
    stale = [t for t in ws.open_tasks() if t.status == "in_progress" and t.started_at and (now - t.started_at).days >= 5]
    if stale:
        out.append({"type": "stalled", "text": f"\"{stale[0].title}\" has been in progress for {(now - stale[0].started_at).days} days" + (f" (+{len(stale) - 1} more)" if len(stale) > 1 else "") + ".", "evidence": "started_at"})
    return out


def weekly_review(db: Session, user: User, narrative: bool = True) -> dict:
    ws = workspace.load(db, user)
    now = utcnow()
    since, prev = now - timedelta(days=7), now - timedelta(days=14)
    week_start = ws.today - timedelta(days=6)
    completed = [t for t in ws.tasks.values() if t.completed_at and t.completed_at >= since]
    prev_completed = [t for t in ws.tasks.values() if t.completed_at and prev <= t.completed_at < since]
    overdue = [t for t in ws.open_tasks() if t.effective_deadline and t.effective_deadline < ws.today]
    missed = [t for t in ws.tasks.values() if t.deadline and week_start <= t.deadline < ws.today and (t.open or (t.completed_at and t.completed_at.date() > t.deadline))]
    per_day = []
    for i in range(7):
        d = week_start + timedelta(days=i)
        per_day.append({"date": d, "completed": sum(1 for t in completed if t.completed_at.date() == d)})
    report = engine.risk_report(ws)
    goals = []
    for g in ws.goals:
        if g.status != "active":
            continue
        gt = [t for t in ws.tasks.values() if t.goal_id == g.id]
        done_ids = {t.id for t in completed}
        done_week = sum(1 for t in gt if t.id in done_ids)
        gr = next((x for x in report["goals"] if x["goal_id"] == g.id), None)
        goals.append({"goal_id": g.id, "title": g.title, "progress": round(sum(1 for t in gt if not t.open) / len(gt) * 100) if gt else 0,
                      "completed_this_week": done_week, "risk": gr["risk"] if gr else "no_data", "probability": gr["probability"] if gr else None})
    accomplishments = [t.title for t in sorted(completed, key=lambda t: ({"high": 0, "medium": 1, "low": 2}[t.priority], -len(t.child_ids)))][:6]
    bottlenecks = []
    for t in ws.open_tasks():
        deps = ws.open_dependents(t)
        if deps:
            bottlenecks.append({"task_id": t.id, "title": t.title, "detail": f"blocks {len(deps)} task{'s' if len(deps) > 1 else ''}", "overdue": bool(t.effective_deadline and t.effective_deadline < ws.today)})
    bottlenecks.sort(key=lambda b: (not b["overdue"],))
    patterns = _patterns(ws, db)
    recs = []
    if overdue:
        recs.append(f"Clear or reschedule the {len(overdue)} overdue tasks first; start with \"{overdue[0].title}\".")
    if bottlenecks:
        recs.append(f"Unblock \"{bottlenecks[0]['title']}\" early next week; it {bottlenecks[0]['detail']}.")
    for g in goals:
        if g["risk"] in ("high", "overdue"):
            recs.append(f"Goal \"{g['title']}\" is at {g['probability']:.0%} risk: open Goals and review the adaptive replan.")
    for p in patterns:
        if p["type"] == "underestimate":
            recs.append("Add a buffer to your estimates; the AI already scales estimates by your history.")
        if p["type"] == "best_day":
            recs.append(p["text"].split(". ")[-1])
    trend = "up" if len(completed) > len(prev_completed) else "down" if len(completed) < len(prev_completed) else "flat"
    hours_done = round(sum(t.actual_hours or t.est_hours for t in completed), 1)
    facts = {
        "period": f"{week_start.isoformat()} to {ws.today.isoformat()}",
        "completed": len(completed), "completed_previous_week": len(prev_completed), "trend": trend, "hours_completed_estimate": hours_done,
        "overdue_now": len(overdue), "missed_deadlines": len(missed), "goals": goals, "patterns": [p["text"] for p in patterns],
        "bottlenecks": [b["title"] for b in bottlenecks[:3]], "accomplishments": accomplishments,
    }
    text, used = None, False
    if narrative and llm.is_configured():
        try:
            text = llm.chat([
                {"role": "system", "content": "You are a supportive but honest productivity coach. Write a weekly review in 4-6 short sentences "
                 "based ONLY on the JSON facts. Mention numbers. End with the single most important focus for next week. No headings."},
                {"role": "user", "content": json.dumps(facts, default=str)}], temperature=0.4, max_tokens=900)
            used = True
        except llm.LLMError:
            text = None
    if not text:
        text = (f"You completed {len(completed)} tasks this week ({'up from' if trend == 'up' else 'down from' if trend == 'down' else 'same as'} "
                f"{len(prev_completed)} last week), about {hours_done:g} h of work. ")
        if missed:
            text += f"{len(missed)} deadlines were missed this week. "
        if overdue:
            text += f"{len(overdue)} tasks are overdue right now. "
        text += (recs[0] if recs else "Keep the same rhythm next week.")
    return engine_jsonable({
        "period_start": week_start, "period_end": ws.today, "narrative": text, "llm_used": used,
        "completed": [{"task_id": t.id, "title": t.title, "completed_at": t.completed_at, "late": bool(t.deadline and t.completed_at.date() > t.deadline)} for t in completed],
        "completed_previous_week": len(prev_completed), "trend": trend, "per_day": per_day, "hours_completed": hours_done,
        "overdue": [{"task_id": t.id, "title": t.title, "deadline": t.effective_deadline} for t in overdue],
        "missed_deadlines": [{"task_id": t.id, "title": t.title, "deadline": t.deadline, "status": t.status} for t in missed],
        "goals": goals, "accomplishments": accomplishments, "bottlenecks": bottlenecks[:5], "patterns": patterns, "recommendations": recs[:6],
        "estimate_ratio": ws.stats["estimate_ratio"], "ratio_samples": ws.stats["ratio_samples"],
    })


# ------------------------------------------------------------------------------------------------
def workload(ws: workspace.Workspace, days: int = 7) -> list[dict]:
    """Hours due per day for the next N days vs capacity, with the running balance."""
    acts = ws.actionable()
    out, cum_need, cum_cap = [], 0.0, 0.0
    overdue_h = sum(t.remaining_hours for t in acts if t.effective_deadline and t.effective_deadline < ws.today)
    cum_need = overdue_h
    for i in range(days):
        d = ws.today + timedelta(days=i)
        due = [t for t in acts if t.effective_deadline == d]
        need = sum(t.remaining_hours for t in due)
        cum_need += need
        cum_cap += ws.capacity_hours
        out.append({"date": d, "due_hours": round(need, 1), "tasks": [t.title for t in due][:5], "capacity": ws.capacity_hours,
                    "cumulative_need": round(cum_need, 1), "cumulative_capacity": round(cum_cap, 1), "overloaded": cum_need > cum_cap})
    return out


def coach(db: Session, user: User) -> dict:
    ws = workspace.load(db, user, light=True)
    report = engine.risk_report(ws)
    # planned vs actual: the most recent saved daily plan before today (or today's)
    plans = db.scalars(select(AIPlan).where(AIPlan.user_id == user.id, AIPlan.kind == "daily").order_by(AIPlan.plan_date.desc()).limit(2)).all()
    plan_check = None
    for p in plans:
        data = json.loads(p.payload_json)
        ids = [b["task_id"] for b in data.get("blocks", []) if b.get("task_id")]
        uniq = list(dict.fromkeys(ids))
        if not uniq:
            continue
        done = [i for i in uniq if i in ws.tasks and not ws.tasks[i].open]
        planned_h = data.get("focus_hours") or 0
        done_h = round(sum(ws.tasks[i].est_hours for i in done), 1)
        plan_check = {"date": p.plan_date, "planned_tasks": len(uniq), "done_tasks": len(done), "planned_hours": planned_h, "done_hours": done_h,
                      "adherence": round(len(done) / len(uniq), 2),
                      "not_done": [{"task_id": i, "title": ws.tasks[i].title} for i in uniq if i in ws.tasks and ws.tasks[i].open][:6]}
        break
    load = workload(ws, 7)
    overloaded = [d for d in load if d["overloaded"]]
    need_7 = load[-1]["cumulative_need"]
    pace = ws.stats["observed_hours_per_day"]
    suggestions = []
    high = [r for r in report["tasks"] if r["risk"] in ("high", "overdue")]
    if high:
        suggestions.append({"type": "reschedule", "title": f"Reschedule {len(high)} at-risk task{'s' if len(high) > 1 else ''}",
                            "detail": "; ".join(f"\"{r['title']}\" ({r['probability']:.0%})" for r in high[:3]),
                            "action": {"type": "propose_reschedule"}})
    prs = engine.priorities(ws, actionable_only=True)
    low_running = [r for r in prs if r["status"] == "in_progress" and r["level"] in ("low",)]
    top_todo = [r for r in prs if r["status"] == "todo" and r["level"] in ("critical", "high") and not r["blocked"]]
    if low_running and top_todo:
        suggestions.append({"type": "reprioritize", "title": "Reprioritise", "detail": f"You are working on \"{low_running[0]['title']}\" (low priority) while \"{top_todo[0]['title']}\" is {top_todo[0]['level']} priority.",
                            "action": {"type": "start_task", "task_id": top_todo[0]["task_id"]}})
    big = [t for t in ws.actionable() if t.est_hours > 4 and t.status == "todo"]
    if big:
        suggestions.append({"type": "split", "title": f"Split \"{big[0].title}\"", "detail": f"About {big[0].est_hours:g} h in one task; smaller steps are easier to start and track.",
                            "action": {"type": "breakdown", "task_id": big[0].id, "title": big[0].title}})
    if overloaded:
        d = overloaded[0]
        suggestions.append({"type": "balance", "title": "Balance your workload",
                            "detail": f"By {d['date'].strftime('%a %d %b')} you need {d['cumulative_need']:g} h but have {d['cumulative_capacity']:g} h. Move a low-priority deadline or add hours.",
                            "action": {"type": "what_if"}})
    if plan_check and plan_check["adherence"] < 0.6:
        suggestions.append({"type": "daily_plan", "title": "Revise today's plan", "detail": f"Only {plan_check['done_tasks']} of {plan_check['planned_tasks']} planned tasks were done on {plan_check['date'].strftime('%d %b')}. Plan fewer, smaller blocks.",
                            "action": {"type": "regenerate_daily"}})
    if not suggestions:
        suggestions.append({"type": "ok", "title": "You are on track", "detail": "No task is at high risk and your workload fits your capacity.", "action": None})
    status = "behind" if high or overloaded else "on_track"
    summary = (f"You need about {need_7:g} h for work due in the next 7 days and have {ws.capacity_hours * 7:g} h of capacity. "
               f"Your recent pace is {pace:g} h/day of completed work.")
    return engine_jsonable({"status": status, "summary": summary, "plan_check": plan_check, "workload": load, "suggestions": suggestions,
                            "pace_hours_per_day": pace, "capacity_hours": ws.capacity_hours, "label": "AI estimate", "confidence": report["confidence"]})


def propose_reschedule(db: Session, user: User) -> dict:
    """Coach action: proposal moving every high-risk / overdue task to a deadline it can realistically meet."""
    from . import proposals

    ws = workspace.load(db, user, light=True)
    report = engine.risk_report(ws)
    changes = []
    for r in report["tasks"]:
        if r["risk"] in ("high", "overdue"):
            new = max(r["p90_finish"], ws.today + timedelta(days=1))
            if new != r["deadline"]:
                changes.append({"task_id": r["task_id"], "title": r["title"], "old_deadline": r["deadline"], "new_deadline": new,
                                "reason": f"{r['probability']:.0%} risk; 90% of simulations finish by {new.strftime('%d %b')}"})
    if not changes:
        raise ValueError("No task needs a new deadline right now.")
    plan = proposals.create(db, user, "adaptive", "Reschedule at-risk tasks",
                            [{"type": "reschedule", "changes": [{"task_id": c["task_id"], "new_deadline": c["new_deadline"]} for c in changes]}],
                            rationale="New deadlines come from the risk simulation (the date 90% of simulated futures finish by). Untick any change you do not want.",
                            extra={"changes": changes})
    db.commit()
    return proposals.serialize(plan)
