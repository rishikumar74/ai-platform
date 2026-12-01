"""AI Command Center, proactive recommendations, "what changed" and cross-context questions.

All three read the same unified workspace context and the same engines, so the dashboard, the
Ask box, the agent and analytics never contradict each other. Cross-context answers cite their
evidence: [T#] tasks, [G#] goals, [D#] document excerpts, [E#] events.
"""
import json
import re
from datetime import timedelta

from sqlalchemy.orm import Session

from ..models import User, utcnow
from . import engine, llm, planning, rag, textmine, workspace


def _iso(v):
    return v.isoformat() if hasattr(v, "isoformat") else v


# lookups and questions are not "changes" to the workspace
QUIET_ACTIONS = {"semantic_search", "rag_query", "ai_ask", "what_if", "daily_plan_saved", "ai_breakdown", "agent_run", "login", "task_updated"}


def _changes(ws: workspace.Workspace, hours: int = 24) -> list[dict]:
    since = utcnow() - timedelta(hours=hours)
    items = []
    for e in ws.events:
        if e.created_at >= since:
            items.append({"source": "ai", "kind": e.kind, "title": e.title, "detail": e.detail, "severity": e.severity,
                          "entity_type": e.entity_type, "entity_id": e.entity_id, "created_at": e.created_at})
    for a in ws.activity:
        if a.created_at >= since and a.action not in QUIET_ACTIONS:
            sev = "success" if a.action in ("task_completed", "plan_applied") else "info"
            items.append({"source": "activity", "kind": a.action, "title": a.description, "detail": "", "severity": sev,
                          "entity_type": a.entity_type, "entity_id": None, "created_at": a.created_at})
    items.sort(key=lambda x: x["created_at"], reverse=True)
    return items


def recommendations(db: Session, ws: workspace.Workspace, risk: dict, prs: list[dict]) -> list[dict]:
    from . import doc_workflow

    recs = []
    soon = [t for t in ws.actionable() if t.effective_deadline and 0 <= (t.effective_deadline - ws.today).days <= 2]
    if len(soon) >= 2:
        hours = sum(t.remaining_hours for t in soon)
        recs.append({"id": "due48", "kind": "deadline", "title": f"{len(soon)} tasks are due within 48 hours",
                     "detail": f"{', '.join(t.title for t in soon[:3])}. About {hours:g} h of work vs {ws.capacity_hours * 2:g} h available.",
                     "evidence": [f"T{t.id}" for t in soon], "confidence": 0.9, "severity": "warning" if hours > ws.capacity_hours * 2 else "info",
                     "action": {"type": "daily_plan", "label": "Plan my day"}})
    for t in sorted(ws.open_tasks(), key=lambda t: -len(ws.open_dependents(t))):
        deps = ws.open_dependents(t)
        if len(deps) >= 2 or (deps and t.effective_deadline and t.effective_deadline < ws.today):
            recs.append({"id": f"blocking{t.id}", "kind": "blocker", "title": f"\"{t.title}\" is blocking {len(deps)} other task{'s' if len(deps) > 1 else ''}",
                         "detail": "Finishing it first unlocks: " + ", ".join(f"\"{d.title}\"" for d in deps[:3]) + ".",
                         "evidence": [f"T{t.id}"] + [f"T{d.id}" for d in deps], "confidence": 0.95, "severity": "warning",
                         "action": {"type": "start_task", "task_id": t.id, "label": "Start it"} if t.status == "todo" else {"type": "open_tasks", "label": "View tasks"}})
            break
    for g in risk["goals"]:
        if g["risk"] in ("high", "overdue") and g["probability"] is not None:
            recs.append({"id": f"goal{g['goal_id']}", "kind": "goal", "title": f"\"{g['title']}\" is behind plan",
                         "detail": f"{g['probability']:.0%} chance of missing {g['target_date'].strftime('%d %b')} (AI estimate). {g['reasons'][0]}.",
                         "evidence": [f"G{g['goal_id']}"], "confidence": risk["confidence"], "severity": "warning",
                         "action": {"type": "replan_goal", "goal_id": g["goal_id"], "label": "Review adaptive plan"}})
    for doc in ws.documents[:6]:
        data = ws.insights.get(doc.id)
        if not data:
            continue
        cov = doc_workflow.coverage(db, ws.user, data)
        reqs = [r for r in cov["sections"]["requirements"] if not r["match"]]
        other = cov["uncovered_count"] - len(reqs)
        if cov["uncovered_count"]:
            what = f"{len(reqs)} requirement{'s' if len(reqs) != 1 else ''}" if reqs else f"{other} action item{'s' if other != 1 else ''}"
            recs.append({"id": f"doc{doc.id}", "kind": "document", "title": f"\"{doc.filename}\" has {what} not represented as tasks",
                         "detail": "; ".join(r["text"][:80] for r in (reqs or [])[:2]) or "Open the document insights to review them.",
                         "evidence": [f"D:{doc.filename}"], "confidence": 0.75, "severity": "info",
                         "action": {"type": "doc_tasks", "document_id": doc.id, "label": "Create tasks from document"}})
    load = planning.workload(ws, 7)
    over = next((d for d in load if d["overloaded"]), None)
    if over:
        risky_goal = next((g for g in risk["goals"] if g["probability"] and g["probability"] >= 0.4), None)
        recs.append({"id": "workload", "kind": "workload", "title": "Current workload makes " + (f"\"{risky_goal['title']}\" risky" if risky_goal else "this week overloaded"),
                     "detail": f"By {over['date'].strftime('%a %d %b')} {over['cumulative_need']:g} h of work is due (overdue work included) but only {over['cumulative_capacity']:g} h are available at {ws.capacity_hours:g} h/day.",
                     "evidence": ["workload"], "confidence": risk["confidence"], "severity": "warning",
                     "action": {"type": "what_if", "label": "Try a what-if"}})
    no_est = [t for t in ws.actionable() if not t.estimated_hours]
    if len(no_est) >= 3:
        recs.append({"id": "estimates", "kind": "data", "title": f"Add effort estimates to {len(no_est)} tasks",
                     "detail": "Predictions currently use default hours for them; real estimates make risk and plans more accurate.",
                     "evidence": [f"T{t.id}" for t in no_est[:5]], "confidence": 1.0, "severity": "info",
                     "action": {"type": "open_tasks", "label": "Open tasks"}})
    big = [t for t in ws.actionable() if t.est_hours > 4 and t.status == "todo"]
    if big:
        recs.append({"id": f"split{big[0].id}", "kind": "split", "title": f"Split \"{big[0].title}\" into smaller steps",
                     "detail": f"About {big[0].est_hours:g} h in one task. Smaller steps are easier to start and to track.",
                     "evidence": [f"T{big[0].id}"], "confidence": 0.7, "severity": "info",
                     "action": {"type": "breakdown", "task_id": big[0].id, "title": big[0].title, "label": "AI breakdown"}})
    return recs[:7]


def command_center(db: Session, user: User) -> dict:
    ws = workspace.load(db, user)
    prs = engine.priorities(ws, actionable_only=True)
    risk = engine.risk_report(ws)
    attention, seen = [], set()
    for r in risk["tasks"]:
        if r["risk"] == "overdue" and r["task_id"] not in seen:
            attention.append({"task_id": r["task_id"], "title": r["title"], "severity": "critical", "detail": f"Overdue since {r['deadline'].strftime('%d %b')}", "kind": "overdue"})
            seen.add(r["task_id"])
    for r in risk["tasks"]:
        if r["risk"] == "high" and r["task_id"] not in seen:
            attention.append({"task_id": r["task_id"], "title": r["title"], "severity": "warning",
                              "detail": f"{r['probability']:.0%} risk of missing {r['deadline'].strftime('%d %b')}", "kind": "risk"})
            seen.add(r["task_id"])
    for p in prs:
        if p["blocked"] and p["days_left"] is not None and p["days_left"] <= 3 and p["task_id"] not in seen:
            attention.append({"task_id": p["task_id"], "title": p["title"], "severity": "warning", "detail": f"Blocked by \"{p['blocked_by'][0]['title']}\" and {engine._due_text(p['days_left'])}", "kind": "blocked"})
            seen.add(p["task_id"])
    nxt = next((p for p in prs if not p["blocked"]), None)
    recs = recommendations(db, ws, risk, prs)
    changes = [c for c in _changes(ws, 24) if c["severity"] != "info" or c["kind"] in ("task_completed", "document_uploaded", "plan_applied")][:6]
    headline = (f"{len(attention)} item{'s' if len(attention) != 1 else ''} need{'s' if len(attention) == 1 else ''} attention." if attention else "Nothing urgent right now.")
    if nxt:
        headline += f" Next best action: \"{nxt['title']}\"."
    return planning.engine_jsonable({
        "headline": headline, "attention": attention[:6], "next_action": nxt, "up_next": [p for p in prs if not p["blocked"]][1:4],
        "deadline_risk": {"tasks": [r for r in risk["tasks"] if r["risk"] != "low"][:5], "overall": risk["overall"], "goals": risk["goals"],
                          "confidence": risk["confidence"], "label": risk["label"], "method": risk["method"]},
        "changes": changes, "recommendations": recs, "capacity_hours": ws.capacity_hours, "capacity_source": ws.capacity_source,
        "generated_at": utcnow(),
    })


def what_changed(db: Session, user: User, hours: int = 24) -> list[dict]:
    ws = workspace.load(db, user)
    return planning.engine_jsonable(_changes(ws, hours))


# ------------------------------------------------------------------------------------------------
# Cross-context questions
# ------------------------------------------------------------------------------------------------
INTENTS = [
    ("next", r"what should i|work on|do (?:next|now|first|today)|focus|start with|most important|priorit"),
    ("on_track", r"on track|behind|ahead|progress|goal|deadline.*make|will i (?:finish|make)"),
    ("risks", r"risk|risky|danger|miss|worr|problem|threat"),
    ("blocking", r"block|stuck|waiting|depend|holding"),
    ("changes", r"chang|since yesterday|what happened|what's new|whats new|updates?\b|recent|lately"),
    ("where_doc", r"which document|what document|where (?:is|are|can)|source|contains?|requirement"),
    ("workload", r"how much|workload|capacity|enough time|hours|busy|overload"),
]

ASK_PROMPT = (
    "You are Nexus, an AI workspace assistant. Answer the user's question using ONLY the workspace facts and document "
    "excerpts provided. Lead with a direct one-sentence answer, then up to 4 short bullet points with the reasons, then "
    "one concrete next step. Cite evidence inline using the ids given, e.g. [T12], [G2], [D1], [E3]. Any probability or "
    "forecast is an AI estimate; say so. If the facts do not answer the question, say what is missing."
)


def _find_task(ws: workspace.Workspace, question: str) -> workspace.TaskView | None:
    q = textmine.keywords(question) - {"which", "document", "requirement", "requirements", "task", "contain", "contains", "where"}
    best, score = None, 0.0
    for t in ws.tasks.values():
        k = textmine.keywords(t.title)
        if not k:
            continue
        s = len(q & k) / len(k)
        if s > score:
            best, score = t, s
    return best if score >= 0.5 else None


def ask(db: Session, user: User, question: str) -> dict:
    ws = workspace.load(db, user)
    ql = question.lower()
    intents = [name for name, pat in INTENTS if re.search(pat, ql)] or ["general"]
    prs = engine.priorities(ws, actionable_only=True)
    risk = engine.risk_report(ws)
    facts, evidence, sources = [], [], []

    def ev(kind, eid, label, detail=""):
        evidence.append({"type": kind, "ref": eid, "label": label, "detail": detail})

    if "next" in intents or "general" in intents:
        for p in [p for p in prs if not p["blocked"]][:4]:
            facts.append(f"[T{p['task_id']}] priority {p['score']}/100 ({p['level']}): \"{p['title']}\". {p['why']}")
            ev("task", f"T{p['task_id']}", p["title"], p["why"])
    if "on_track" in intents or "risks" in intents or "general" in intents:
        for g in risk["goals"]:
            if g["probability"] is None:
                continue
            facts.append(f"[G{g['goal_id']}] goal \"{g['title']}\" target {_iso(g['target_date'])}: {g['probability']:.0%} chance of missing it (AI estimate), "
                         f"expected finish {_iso(g['expected_finish'])}; " + "; ".join(g["reasons"]))
            ev("goal", f"G{g['goal_id']}", g["title"], f"{g['probability']:.0%} risk, expected finish {_iso(g['expected_finish'])}")
        o = risk["overall"]
        facts.append(f"Overall: {o['already_overdue']} tasks overdue; {o['p_any_late']:.0%} chance at least one upcoming deadline is missed; "
                     f"about {o['expected_missed']} expected misses (AI estimate). Capacity {ws.capacity_hours:g} h/day.")
        for r in [r for r in risk["tasks"] if r["risk"] != "low"][:5]:
            facts.append(f"[T{r['task_id']}] \"{r['title']}\" due {_iso(r['deadline'])}: {r['risk']} risk ({r['probability']:.0%}). {r['reasons'][0]}. Suggested: {', '.join(r['actions'][:2])}")
            ev("task", f"T{r['task_id']}", r["title"], f"{r['risk']} risk {r['probability']:.0%}")
    if "blocking" in intents:
        found = False
        for t in ws.open_tasks():
            deps = ws.open_dependents(t)
            if deps:
                found = True
                facts.append(f"[T{t.id}] \"{t.title}\" ({t.status}) blocks: " + ", ".join(f"[T{d.id}] \"{d.title}\"" for d in deps))
                ev("task", f"T{t.id}", t.title, f"blocks {len(deps)}")
        for p in prs:
            if p["blocked"]:
                facts.append(f"[T{p['task_id']}] \"{p['title']}\" is waiting on " + ", ".join(f"\"{b['title']}\"" for b in p["blocked_by"]))
        overdue = [t for t in ws.open_tasks() if t.effective_deadline and t.effective_deadline < ws.today]
        for t in overdue[:3]:
            facts.append(f"[T{t.id}] \"{t.title}\" is overdue (due {_iso(t.effective_deadline)}).")
        if not found:
            facts.append("No dependencies between open tasks are recorded.")
    if "changes" in intents:
        for i, c in enumerate(_changes(ws, 30)[:12], 1):
            facts.append(f"[E{i}] {c['created_at'].strftime('%d %b %H:%M')} UTC: {c['title']} {c['detail']}".strip())
            ev("event", f"E{i}", c["title"], c["created_at"].strftime("%d %b %H:%M"))
    if "workload" in intents:
        for d in planning.workload(ws, 7):
            if d["due_hours"]:
                facts.append(f"{d['date'].isoformat()}: {d['due_hours']:g} h due; cumulative need {d['cumulative_need']:g} h vs capacity {d['cumulative_capacity']:g} h")
    task = _find_task(ws, question) if "where_doc" in intents else None
    query = question
    if task:
        query = f"{task.title}. {task.description}"
        facts.append(f"[T{task.id}] The question seems to be about task \"{task.title}\".")
        ev("task", f"T{task.id}", task.title, "matched from your question")
        from . import doc_workflow

        for doc in ws.documents:
            data = ws.insights.get(doc.id)
            if not data:
                continue
            cov = doc_workflow.coverage(db, user, data)
            for sec, rows in cov["sections"].items():
                for row in rows:
                    if row["match"] and row["match"]["task_id"] == task.id:
                        facts.append(f"Document \"{doc.filename}\" ({sec.replace('_', ' ')}) contains: \"{row['text']}\" which maps to this task.")
                        ev("document", f"D:{doc.filename}", doc.filename, row["text"][:120])
    if ws.documents and ("where_doc" in intents or "general" in intents or "on_track" in intents):
        sources = rag.retrieve(db, user.id, query, k=4, min_ratio=0.5)
        for i, s in enumerate(sources, 1):
            ev("document", f"D{i}", s["filename"], s["text"][:160])
    mem = [m for m in ws.memory if m.kind in ("preference", "decision", "requirement")][:8]
    mem_text = "\n".join(f"- ({m.kind}) {m.content}" for m in mem)

    used = False
    if llm.is_configured():
        ctx = "Workspace facts (today is " + ws.today.isoformat() + "):\n" + "\n".join(facts or ["(no workspace facts matched)"])
        if mem_text:
            ctx += "\n\nUser memory:\n" + mem_text
        if sources:
            ctx += "\n\nDocument excerpts:\n" + "\n\n".join(f"[D{i}] (from \"{s['filename']}\")\n{s['text']}" for i, s in enumerate(sources, 1))
        try:
            answer = llm.chat([{"role": "system", "content": ASK_PROMPT}, {"role": "user", "content": f"{ctx}\n\nQuestion: {question}"}], temperature=0.2, max_tokens=1600)
            used = True
        except llm.LLMError as exc:
            answer = _offline_answer(intents, ws, prs, risk, facts, sources) + f"\n\n_(LLM unavailable: {exc})_"
    else:
        answer = _offline_answer(intents, ws, prs, risk, facts, sources)
    return planning.engine_jsonable({"question": question, "intents": intents, "answer": answer, "evidence": evidence[:14],
                                     "sources": sources, "llm_used": used, "confidence": risk["confidence"],
                                     "memory_used": [m.content for m in mem]})


def _offline_answer(intents, ws, prs, risk, facts, sources) -> str:
    lines = []
    if "next" in intents or "general" in intents:
        nxt = next((p for p in prs if not p["blocked"]), None)
        lines.append(f"**Work on \"{nxt['title']}\" now** [T{nxt['task_id']}]. {nxt['why']}" if nxt else "**Nothing is pending.** Add a task or a goal.")
    if "on_track" in intents or "risks" in intents:
        gl = [g for g in risk["goals"] if g["probability"] is not None]
        for g in gl:
            verdict = "on track" if g["probability"] < 0.3 else "at risk" if g["probability"] < 0.6 else "behind"
            lines.append(f"- Goal \"{g['title']}\" is **{verdict}**: {g['probability']:.0%} chance of missing {_iso(g['target_date'])} (AI estimate) [G{g['goal_id']}].")
        top = [r for r in risk["tasks"] if r["risk"] != "low"][:4]
        for r in top:
            lines.append(f"- \"{r['title']}\": {r['risk']} risk ({r['probability']:.0%}). {r['actions'][0] if r['actions'] else ''} [T{r['task_id']}]")
        if not gl and not top:
            lines.append("- No goal or task is at meaningful risk right now.")
    if "blocking" in intents or "changes" in intents or "workload" in intents:
        lines += [f"- {f}" for f in facts if not f.startswith("[T") or "blocks" in f or "waiting" in f][:8]
    if "where_doc" in intents and sources:
        lines.append(f"- Best match: **{sources[0]['filename']}** (chunk {sources[0]['chunk_index'] + 1}): \"{sources[0]['text'][:200]}...\" [D1]")
    if not lines:
        lines = [f"- {f}" for f in facts[:6]] or ["I could not find anything in your workspace about that."]
    return "\n".join(lines) + "\n\n_Computed from your workspace data (offline mode, no LLM key)._"
