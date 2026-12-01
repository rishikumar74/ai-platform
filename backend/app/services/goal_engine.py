"""Goal -> Execution engine.

generate_plan(): break a goal into phases (milestones) and tasks with effort estimates, dependencies
and deadlines that fit the user's real capacity. The LLM proposes the structure (grounded in relevant
document excerpts and AI memory); the scheduler, not the LLM, assigns dates. Offline, a transparent
phase template plus requirements found in the user's documents is used instead.

adaptive_replan(): when a goal falls behind, propose revised deadlines (from the risk simulation),
priority bumps and, if needed, a new target date, showing the risk before and after.

Both only create proposals; nothing changes until the user approves (see proposals.py).
"""
import math
import re
from dataclasses import replace
from datetime import date, timedelta

from sqlalchemy.orm import Session

from ..models import Goal, User
from . import engine, llm, proposals, rag, textmine, workspace

PLAN_PROMPT = (
    "You are an execution planner. Break the user's goal into 2-5 sequential phases, each ending in a milestone, "
    "with 2-5 concrete tasks per phase. Task titles start with a verb and are under 80 characters. Give realistic "
    "estimated_hours per task (0.5-8). Use depends_on to list titles of earlier tasks that must finish first (only when "
    "truly required). Respect any requirements found in the document excerpts and the user's memory. Do not repeat "
    "tasks the user already has. Respond with JSON only:\n"
    '{"summary": "one sentence", "phases": [{"name": "...", "milestone": "what is true when the phase is done", '
    '"tasks": [{"title": "...", "description": "...", "priority": "high|medium|low", "estimated_hours": 2, "depends_on": []}]}]}'
)

TEMPLATE = [
    ("Plan", "Scope, requirements and schedule are clear", [
        ("Define the scope and success criteria for {g}", 1.5, "high"),
        ("Collect the material and requirements needed for {g}", 2, "high")]),
    ("Execute", "The main work is done", [
        ("Complete the core work for {g}", 6, "high"),
        ("Handle the remaining parts of {g}", 4, "medium")]),
    ("Review", "Work is checked and improved", [
        ("Review the result against the success criteria", 1.5, "medium"),
        ("Fix the issues found in review", 2, "medium")]),
    ("Deliver", "Goal achieved", [
        ("Finalise and deliver {g}", 1.5, "high")]),
]


def _llm_structure(goal: Goal, ws: workspace.Workspace, excerpts: list[dict], instructions: str) -> dict:
    existing = [t.title for t in ws.tasks.values() if t.goal_id == goal.id][:25]
    mem = [m.content for m in ws.memory if m.kind in ("preference", "decision", "requirement")][:10]
    msg = (f"Goal: {goal.title}\nDescription: {goal.description or '-'}\nToday: {ws.today.isoformat()}\n"
           f"Target date: {goal.target_date.isoformat() if goal.target_date else 'none'}\n"
           f"Focused hours per day available: {ws.capacity_hours:g}\n"
           f"Existing tasks for this goal: {existing or 'none'}\nUser memory: {mem or 'none'}\n")
    if instructions:
        msg += f"Extra instructions: {instructions[:800]}\n"
    if excerpts:
        msg += "\nRelevant document excerpts:\n" + rag.build_context(excerpts)[:3500]
    data = llm.chat_json([{"role": "system", "content": PLAN_PROMPT}, {"role": "user", "content": msg}], temperature=0.3, max_tokens=3000)
    phases = data.get("phases") if isinstance(data, dict) else None
    if not phases:
        raise llm.LLMError("The AI did not return any phases.")
    return {"summary": str(data.get("summary") or ""), "phases": phases}


def _template_structure(goal: Goal, excerpts: list[dict]) -> dict:
    short = f"\"{goal.title}\"" if goal.title else "the goal"
    phases = []
    for name, milestone, tasks in TEMPLATE:
        phases.append({"name": name, "milestone": milestone,
                       "tasks": [{"title": t.format(g=short)[:120], "estimated_hours": h, "priority": p, "description": ""} for t, h, p in tasks]})
    # ground the Execute phase in requirements from the user's documents
    reqs = []
    for s in excerpts:
        for sent in textmine.sentences(s["text"]):
            if re.search(r"\b(must|should|required|shall|at least)\b", sent, re.I):
                reqs.append((textmine.task_title(sent), s["filename"], sent))
    for title, fname, sent in reqs[:4]:
        phases[1]["tasks"].append({"title": title, "estimated_hours": 2, "priority": "medium", "description": f"Requirement from {fname}: {sent}"})
    return {"summary": f"Template plan in 4 phases{' with ' + str(len(reqs[:4])) + ' requirements from your documents' if reqs else ''} (offline mode).", "phases": phases}


def _clean_phases(phases: list) -> list[dict]:
    out = []
    for p in phases[:5]:
        if not isinstance(p, dict):
            continue
        tasks = []
        for t in (p.get("tasks") or [])[:6]:
            if isinstance(t, str):
                t = {"title": t}
            if not isinstance(t, dict) or not str(t.get("title") or "").strip():
                continue
            try:
                hours = min(max(float(t.get("estimated_hours") or 2), 0.5), 12)
            except (TypeError, ValueError):
                hours = 2.0
            pr = str(t.get("priority") or "medium").lower()
            tasks.append({"title": str(t["title"]).strip()[:200], "description": str(t.get("description") or "")[:800],
                          "priority": pr if pr in ("high", "medium", "low") else "medium", "estimated_hours": round(hours, 1),
                          "depends_on": [str(d) for d in (t.get("depends_on") or []) if isinstance(d, str)]})
        if tasks:
            out.append({"name": str(p.get("name") or f"Phase {len(out) + 1}")[:80], "milestone": str(p.get("milestone") or "")[:200], "tasks": tasks})
    return out


def _schedule(phases: list[dict], ws: workspace.Workspace, goal: Goal) -> dict:
    """Assign deadlines by walking through the work at the share of daily capacity left for this goal."""
    total = sum(t["estimated_hours"] for p in phases for t in p["tasks"])
    other = sum(t.remaining_hours for t in ws.actionable() if t.goal_id != goal.id and t.effective_deadline
                and (not goal.target_date or t.effective_deadline <= goal.target_date))
    days_avail = (goal.target_date - ws.today).days if goal.target_date else None
    if days_avail and days_avail > 0:
        free = max(ws.capacity_hours * days_avail - other, ws.capacity_hours * days_avail * 0.25)
        rate = free / days_avail  # hours/day this goal can get
    else:
        rate = ws.capacity_hours * 0.6
    rate = max(rate, 0.5)
    needed_days = math.ceil(total / rate)
    fits = days_avail is None or needed_days <= max(days_avail, 0)
    # if it does not fit, compress into the window (the plan then shows the hours/day it really needs)
    scale = (days_avail / needed_days) if (not fits and days_avail and days_avail > 0) else 1.0
    cum = 0.0
    for p in phases:
        for t in p["tasks"]:
            cum += t["estimated_hours"]
            t["deadline"] = ws.today + timedelta(days=max(1, math.ceil(cum / rate * scale)))
        p["deadline"] = max(t["deadline"] for t in p["tasks"])
    return {"total_hours": round(total, 1), "hours_per_day_for_goal": round(rate, 1), "needed_days": needed_days,
            "days_available": days_avail, "fits": fits, "other_work_hours": round(other, 1),
            "needed_hours_per_day": round(total / days_avail, 1) if days_avail and days_avail > 0 else None,
            "finish_date": ws.today + timedelta(days=max(1, math.ceil(needed_days * scale)))}


def generate_plan(db: Session, user: User, goal: Goal, instructions: str = "") -> dict:
    ws = workspace.load(db, user)
    excerpts = rag.retrieve(db, user.id, f"{goal.title}. {goal.description or ''}", k=4, min_ratio=0.5) if ws.documents else []
    used_llm = False
    if llm.is_configured():
        try:
            structure = _llm_structure(goal, ws, excerpts, instructions)
            used_llm = True
        except llm.LLMError:
            structure = _template_structure(goal, excerpts)
    else:
        structure = _template_structure(goal, excerpts)
    phases = _clean_phases(structure["phases"])
    if not phases:
        phases = _clean_phases(_template_structure(goal, excerpts)["phases"])
    sched = _schedule(phases, ws, goal)

    items, title_key = [], {}
    prev_phase_key = None
    for pi, p in enumerate(phases):
        pkey = f"p{pi}"
        items.append({"key": pkey, "title": f"{p['name']}: {p['milestone']}"[:200] if p["milestone"] else p["name"],
                      "description": f"Milestone {pi + 1} of {len(phases)} for goal \"{goal.title}\".", "priority": "high",
                      "deadline": p["deadline"], "depends_on": [prev_phase_key] if prev_phase_key else [], "phase": p["name"], "is_milestone": True})
        for ti, t in enumerate(p["tasks"]):
            key = f"p{pi}t{ti}"
            title_key[t["title"].lower()] = key
            items.append({"key": key, "parent_key": pkey, "title": t["title"], "description": t["description"], "priority": t["priority"],
                          "estimated_hours": t["estimated_hours"], "deadline": t["deadline"], "phase": p["name"], "depends_on_titles": t["depends_on"]})
        prev_phase_key = pkey
    for it in items:
        deps = [title_key[d.lower()] for d in it.pop("depends_on_titles", []) if d.lower() in title_key and title_key[d.lower()] != it["key"]]
        if deps:
            it["depends_on"] = deps
    rationale = (f"{len(items) - len(phases)} tasks in {len(phases)} phases, about {sched['total_hours']:g} h of work. "
                 f"After your other deadlines, this goal can get about {sched['hours_per_day_for_goal']:g} h/day "
                 f"({ws.capacity_hours:g} h/day capacity, {ws.capacity_source}).")
    if not sched["fits"]:
        rationale += (f" It does not fit comfortably before the target date: it needs about {sched['needed_hours_per_day']:g} h/day. "
                      "Deadlines were compressed into the window; consider moving the target or reducing scope.")
    plan = proposals.create(db, user, "goal_execution", f"Execution plan: {goal.title}",
                            [{"type": "create_tasks", "items": items, "goal_id": goal.id}],
                            rationale=rationale, extra={"summary": structure.get("summary", ""), "schedule": sched,
                                                        "sources": [{"filename": s["filename"], "chunk_index": s["chunk_index"]} for s in excerpts]},
                            goal_id=goal.id, llm_used=used_llm)
    db.commit()
    return proposals.serialize(plan)


def adaptive_replan(db: Session, user: User, goal: Goal) -> dict:
    ws = workspace.load(db, user, light=True)
    base = engine.risk_report(ws)
    g_before = next((g for g in base["goals"] if g["goal_id"] == goal.id), None)
    goal_rows = [r for r in base["tasks"] if r["goal_id"] == goal.id]
    if not goal_rows:
        raise ValueError("This goal has no open tasks with deadlines to replan.")
    changes, prio = [], []
    for r in goal_rows:
        if r["risk"] in ("overdue", "high", "medium") and r["probability"] >= 0.3:
            new = max(r["p90_finish"], ws.today + timedelta(days=1))
            if goal.target_date and new > goal.target_date and r["deadline"] <= goal.target_date:
                new = max(goal.target_date, ws.today + timedelta(days=1))
            if new != r["deadline"]:
                changes.append({"task_id": r["task_id"], "title": r["title"], "old_deadline": r["deadline"], "new_deadline": new,
                                "reason": f"{r['probability']:.0%} risk of missing {r['deadline'].strftime('%d %b')}; 90% of simulations finish by {new.strftime('%d %b')}"})
        t = ws.tasks[r["task_id"]]
        if t.priority == "low" and r["risk"] in ("high", "overdue"):
            prio.append({"task_id": t.id, "title": t.title, "priority": "high", "old": t.priority})
    # simulate the proposal
    moved = {c["task_id"]: c["new_deadline"] for c in changes}
    pool = []
    for t in ws.actionable():
        c = replace(t)
        if c.id in moved:
            c.effective_deadline = moved[c.id]
        pool.append(c)
    new_target = None
    after = engine.risk_report(ws, pool)
    g_after = next((g for g in after["goals"] if g["goal_id"] == goal.id), None)
    if g_after and g_after["probability"] is not None and g_after["probability"] >= 0.3 and g_after.get("p90_finish"):
        new_target = max(g_after["p90_finish"] + timedelta(days=1), goal.target_date or ws.today)
        after = engine.risk_report(ws, pool, goal_targets={goal.id: new_target})
        g_after = next((g for g in after["goals"] if g["goal_id"] == goal.id), None)
    actions = []
    if changes:
        actions.append({"type": "reschedule", "changes": [{"task_id": c["task_id"], "new_deadline": c["new_deadline"]} for c in changes]})
    if prio:
        actions.append({"type": "set_priority", "changes": [{"task_id": p["task_id"], "priority": "high"} for p in prio]})
    if new_target and new_target != goal.target_date:
        actions.append({"type": "update_goal", "goal_id": goal.id, "target_date": new_target})
    if not actions:
        raise ValueError("No changes needed: this goal's tasks are not at meaningful risk right now.")
    before_p = g_before["probability"] if g_before else None
    after_p = g_after["probability"] if g_after else None
    rationale = "Revised plan based on your current pace and estimate accuracy."
    if before_p is not None and after_p is not None:
        rationale = f"Goal risk {before_p:.0%} now; {after_p:.0%} with this revised plan (AI estimate). " + rationale
    advice = []
    big = [t for t in ws.actionable() if (t.goal_id == goal.id) and t.est_hours > 4 and t.status == "todo"]
    if big:
        advice.append(f"Split \"{big[0].title}\" ({big[0].est_hours:g} h) into smaller steps.")
    if base["capacity_hours"] < 5:
        advice.append(f"Each extra focused hour per day above {base['capacity_hours']:g} h reduces the risk; try it in the What-If simulator.")
    plan = proposals.create(db, user, "adaptive", f"Adaptive replan: {goal.title}", actions, rationale=rationale,
                            extra={"changes": changes, "priorities": prio, "new_target": new_target, "old_target": goal.target_date,
                                   "risk_before": before_p, "risk_after": after_p, "advice": advice}, goal_id=goal.id)
    db.commit()
    return proposals.serialize(plan)
