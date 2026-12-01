"""A simple, reliable single-agent workflow: Ask -> Plan -> Approve -> Execute.

Pipeline for every user message:
  1. Understand   - interpret the goal using the session context (LLM planner, JSON output)
  1b. Ask         - if the goal is too ambiguous to act on, ask one clarifying question and stop
  2. Plan         - break the goal into ordered steps
  3. Decide       - choose which tools are needed (search_documents, review_tasks, plan_tasks, ...)
  4. Act          - run the read-only tools (search, review, plan)
  5. Propose      - anything that would change the workspace (create tasks, save a briefing note,
                    reschedule, remember) becomes an AIPlan proposal. Nothing is written until the
                    user presses Approve; approval executes it (services/proposals.py).
  6. Respond      - synthesise a final answer / action plan from the tool results
The session keeps working memory (current goal, last plan, created tasks, turn count) in
AgentSession.context_json, and recent messages are sent back to the LLM for continuity.
"""
import json
import re
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import AgentMessage, AgentSession, Document, Goal, Task, User
from . import engine, llm, predictions, proposals, rag, task_ai, textmine, workspace
from .activity import log_activity

TOOLS = {
    "search_documents": "Search the user's uploaded documents for relevant information (use for questions about their files, notes, policies, specs).",
    "review_tasks": "Look at the user's current tasks and goals: pending, overdue, high priority, deadlines, predicted risks.",
    "plan_tasks": "Generate a list of actionable subtasks for the goal (suggestions the user can add).",
    "create_tasks": "Propose adding the generated subtasks to the user's task list (the user approves before anything is created). Use when the user asks to create/add tasks or to prepare/plan something concrete.",
    "create_note": "Propose saving a briefing / summary note as a searchable document (approved by the user first). Use for 'prepare me', 'summarise', 'brief me' requests.",
    "reschedule": "Propose new deadlines for tasks that are at high risk or overdue (approved by the user first).",
    "remember": "Propose saving a preference, decision or requirement the user stated to AI memory (approved by the user first).",
}
WRITE_TOOLS = {"create_tasks", "create_note", "reschedule", "remember"}

PLANNER_PROMPT = """You are the planning module of a productivity assistant. Analyse the user's latest message together with the session context and decide what to do.

Available tools:
{tools}

The user has these documents: {docs}
Task snapshot: {task_stats}
Session context (working memory): {context}

Respond with JSON only, exactly in this shape:
{{"goal": "the user's goal restated in one sentence",
  "intent": "question | planning | task_review | general",
  "steps": ["short step 1", "short step 2", "..."],
  "actions": ["search_documents", "review_tasks", "plan_tasks", "create_tasks"],
  "search_query": "a focused search query for the documents, or empty string",
  "due": "YYYY-MM-DD if the goal has a date (e.g. tomorrow), else empty string",
  "clarify": "ONE short clarifying question if the goal is too ambiguous to act on, else empty string"}}
Rules: include only the tools that are really needed (can be an empty list). Use search_documents whenever the documents could contain useful information. steps has 2-6 items.
Write tools (create_tasks, create_note, reschedule, remember) never act directly: they produce a proposal the user approves.
Ask a clarifying question only when you genuinely cannot proceed (and never twice in a row). Today is {today}."""

RESPONDER_PROMPT = """You are a helpful productivity assistant inside a task and knowledge platform.
Write the final response to the user's goal using the tool results below. Be concrete and structured:
- Start with a one or two sentence direct answer.
- Then give a numbered action plan when the goal involves doing something.
- When document excerpts were used, cite them as [1], [2]. Never invent document content.
- Mention relevant existing tasks or deadlines when helpful.
Use markdown (headings are not needed; use short paragraphs, numbered lists and bold for key points)."""

_KEYWORDS = {
    "review_tasks": r"\b(task|tasks|todo|to-do|deadline|overdue|pending|priorit|progress|schedule|week|today|goal|goals|risk|focus)\b",
    "plan_tasks": r"\b(plan|break\s*down|steps|roadmap|prepare|organi[sz]e|how (do|should|can) i|subtask)\b",
    "create_tasks": r"\b(create|add|save|make)\b.*\b(task|tasks|subtasks)\b|\bprepare me\b|\bhelp me prepare\b|\bstudy plan\b",
    "create_note": r"\b(prepare me|brief|briefing|summari[sz]e|summary|notes? for|cheat ?sheet|study plan)\b",
    "reschedule": r"\b(reschedule|catch up|behind|move (?:my )?deadlines?|replan|re-plan)\b",
    "remember": r"\b(remember|from now on|always|i prefer|my preference)\b",
}


def _load_context(session: AgentSession) -> dict:
    try:
        return json.loads(session.context_json or "{}")
    except json.JSONDecodeError:
        return {}


def _task_snapshot(db: Session, user_id: int) -> dict:
    tasks = db.scalars(select(Task).where(Task.user_id == user_id)).all()
    today = date.today()
    pending = [t for t in tasks if t.status != "completed"]
    overdue = [t for t in pending if t.deadline and t.deadline < today]
    upcoming = sorted([t for t in pending if t.deadline and t.deadline >= today], key=lambda t: t.deadline)
    vel = predictions.velocity(tasks)
    risks = [r for r in predictions.task_risks(tasks, vel, today) if r["risk"] == "high"]
    goals = db.scalars(select(Goal).where(Goal.user_id == user_id, Goal.status == "active")).all()
    goal_lines = []
    for g in goals:
        f = predictions.goal_forecast(g, [t for t in tasks if t.goal_id == g.id], vel, today, tasks)
        due = f", target {g.target_date}" if g.target_date else ""
        goal_lines.append(f"{g.title} ({f['progress']:.0f}% done, {f['forecast'].replace('_', ' ')}{due})")
    try:  # v3: probabilities and priority reasons from the shared decision engine
        ws = workspace.load(db, db.get(User, user_id), light=True)
        report = engine.risk_report(ws)
        risks = [r for r in report["tasks"] if r["risk"] in ("high", "overdue")]
        at_risk = [f"{r['title']} (due {r['deadline']}, {r['probability']:.0%} risk of missing it, AI estimate)" for r in risks]
        top = [f"{p['title']}: {p['why']}" for p in engine.priorities(ws, actionable_only=True) if not p["blocked"]][:3]
        goal_lines = [f"{g['title']} ({g['probability']:.0%} risk of missing {g['target_date']}, AI estimate)" for g in report["goals"] if g["probability"] is not None] or goal_lines
    except Exception:  # never let analytics break the agent
        at_risk, top = [f"{r['title']} (due {r['deadline']})" for r in risks], []
    return {
        "top_priorities": top,
        "at_risk": at_risk[:6],
        "goals": goal_lines[:6],
        "velocity": vel,
        "total": len(tasks),
        "completed": len(tasks) - len(pending),
        "pending": len(pending),
        "overdue": [f"{t.title} (due {t.deadline})" for t in overdue][:8],
        "high_priority": [t.title for t in pending if t.priority == "high"][:8],
        "upcoming": [f"{t.title} (due {t.deadline})" for t in upcoming][:8],
    }


def _history(session: AgentSession, limit: int = 6) -> list[dict]:
    msgs = session.messages[-limit:]
    return [{"role": "user" if m.role == "user" else "assistant", "content": m.content[:1500]} for m in msgs]


def _fallback_plan(message: str, has_docs: bool) -> dict:
    """Keyword planner used when no LLM is configured, so the agent still works end to end."""
    text = message.lower()
    actions = []
    if has_docs:
        actions.append("search_documents")
    for tool in ("review_tasks", "plan_tasks", "create_tasks", "create_note", "reschedule", "remember"):
        if re.search(_KEYWORDS[tool], text):
            actions.append(tool)
    intent = "planning" if "plan_tasks" in actions else "task_review" if "review_tasks" in actions else "question"
    steps = ["Understand the request"]
    if "search_documents" in actions:
        steps.append("Search uploaded documents for relevant information")
    if "review_tasks" in actions:
        steps.append("Review current tasks and deadlines")
    if "plan_tasks" in actions:
        steps.append("Outline subtasks for the goal")
    if WRITE_TOOLS & set(actions):
        steps.append("Prepare a proposal for your approval")
    steps.append("Summarise the findings")
    due = textmine.parse_date(message)
    return {"goal": message.strip(), "intent": intent, "steps": steps, "actions": actions, "search_query": message, "due": due.isoformat() if due else ""}


def _clean_plan(plan: dict, message: str) -> dict:
    if not isinstance(plan, dict):
        plan = {}
    actions = [a for a in (plan.get("actions") or []) if a in TOOLS]
    # an explicit request ("prepare me", "summarise", "reschedule", "remember") always gets its proposal tool
    for tool in WRITE_TOOLS:
        if tool not in actions and re.search(_KEYWORDS[tool], message.lower()):
            actions.append(tool)
    # write tools need an explicit signal from the user (and still go through approval)
    for tool in ("create_tasks", "reschedule", "remember"):
        if tool in actions and not re.search(_KEYWORDS[tool], message.lower()):
            actions.remove(tool)
    if "create_tasks" in actions and "plan_tasks" not in actions:
        actions.insert(actions.index("create_tasks"), "plan_tasks")
    steps = [str(s).strip() for s in (plan.get("steps") or []) if str(s).strip()][:6]
    return {
        "goal": str(plan.get("goal") or message).strip()[:300],
        "intent": str(plan.get("intent") or "general").strip(),
        "steps": steps or ["Understand the request", "Respond"],
        "actions": list(dict.fromkeys(actions)),
        "search_query": str(plan.get("search_query") or message).strip()[:300],
        "due": str(plan.get("due") or "").strip()[:10],
        "clarify": str(plan.get("clarify") or "").strip()[:300],
    }


def run_agent(db: Session, user: User, message: str, session: AgentSession) -> dict:
    context = _load_context(session)
    history = _history(session)
    docs = db.scalars(select(Document.filename).where(Document.user_id == user.id, Document.status == "ready")).all()
    snapshot = _task_snapshot(db, user.id)
    use_llm = llm.is_configured()
    trace: list[dict] = []

    def add_step(action: str, title: str, detail: str = "", output: str = "", status: str = "done"):
        trace.append({"step": len(trace) + 1, "action": action, "title": title, "detail": detail, "output": output, "status": status})

    # 1-3. Understand, plan, decide
    if use_llm:
        planner_messages = [
            {
                "role": "system",
                "content": PLANNER_PROMPT.format(
                    tools="\n".join(f"- {k}: {v}" for k, v in TOOLS.items()),
                    docs=", ".join(docs) if docs else "none",
                    task_stats=json.dumps({k: snapshot[k] for k in ("total", "completed", "pending")}),
                    context=json.dumps({k: context.get(k) for k in ("goal", "last_plan", "created_task_ids", "asked_clarification", "proposal_ids") if context.get(k)}) or "{}",
                    today=date.today().isoformat(),
                ),
            },
            *history,
            {"role": "user", "content": message},
        ]
        plan = _clean_plan(llm.chat_json(planner_messages, temperature=0.1, max_tokens=1500), message)
    else:
        plan = _clean_plan(_fallback_plan(message, bool(docs)), message)

    add_step("understand", "Understood the goal", f"Intent: {plan['intent']}", plan["goal"])

    # 1b. Ask: one clarifying question when the goal cannot be acted on (never twice in a row)
    if plan["clarify"] and not context.get("asked_clarification"):
        add_step("ask", "Asked a clarifying question", "", plan["clarify"])
        context.update({"goal": plan["goal"], "last_intent": "clarify", "asked_clarification": True, "turns": int(context.get("turns", 0)) + 1, "llm_used": use_llm})
        session.context_json = json.dumps(context)
        if session.title == "New session":
            session.title = plan["goal"][:80]
        return {"answer": plan["clarify"], "trace": trace, "sources": [], "suggested_tasks": [], "llm_used": use_llm, "proposal": None}
    context.pop("asked_clarification", None)
    add_step("plan", "Broke the goal into steps", "", "\n".join(f"{i}. {s}" for i, s in enumerate(plan["steps"], 1)))
    add_step(
        "decide",
        "Decided which actions are needed",
        "",
        ", ".join(plan["actions"]) if plan["actions"] else "No tools needed, answering directly",
    )

    # 4. Act
    sources: list[dict] = []
    suggested: list[dict] = []
    created: list[Task] = []
    tool_results: list[str] = []
    review_lines: list[str] = []

    if "search_documents" in plan["actions"]:
        if not docs:
            add_step("search_documents", "Searched documents", "", "No documents uploaded yet", "skipped")
        else:
            sources = rag.retrieve(db, user.id, plan["search_query"] or message)
            add_step(
                "search_documents",
                "Retrieved information from documents",
                f"Query: {plan['search_query']}",
                "\n".join(f"[{i}] {s['filename']} (chunk {s['chunk_index'] + 1}, score {s['score']:.2f})" for i, s in enumerate(sources, 1))
                or "No relevant passages found",
            )
            if sources:
                tool_results.append("Document excerpts:\n" + rag.build_context(sources))

    if "review_tasks" in plan["actions"]:
        summary_lines = [
            f"{snapshot['pending']} pending of {snapshot['total']} tasks ({snapshot['completed']} completed)",
            "Overdue: " + ("; ".join(snapshot["overdue"]) or "none"),
            "High priority: " + ("; ".join(snapshot["high_priority"]) or "none"),
            "Upcoming deadlines: " + ("; ".join(snapshot["upcoming"][:5]) or "none"),
            "At risk of missing deadline (predicted): " + ("; ".join(snapshot["at_risk"]) or "none"),
            "Active goals: " + ("; ".join(snapshot["goals"]) or "none"),
        ]
        review_lines = summary_lines
        add_step("review_tasks", "Reviewed current tasks", "", "\n".join(summary_lines))
        tool_results.append("User's task snapshot:\n" + "\n".join(summary_lines))

    if "plan_tasks" in plan["actions"]:
        if use_llm:
            extra = rag.build_context(sources) if sources else ""
            breakdown = task_ai.breakdown_goal(plan["goal"], max_subtasks=6, extra_context=extra)
            suggested = breakdown["subtasks"]
            add_step("plan_tasks", "Generated actionable subtasks", breakdown["summary"], "\n".join(f"- {s['title']} ({s['priority']})" for s in suggested))
            tool_results.append("Generated subtasks:\n" + "\n".join(f"- {s['title']}: {s['description']}" for s in suggested))
        else:
            # offline: turn requirements found in the retrieved excerpts into steps
            for src in sources:
                for sent in textmine.sentences(src["text"]):
                    if re.search(r"\b(must|should|required|shall|at least|limited to|not exceed)\b", sent, re.I):
                        suggested.append({"title": textmine.task_title(sent), "description": f"From {src['filename']}: {sent}"[:500], "priority": "medium", "estimated_hours": None})
            suggested = suggested[:6]
            if suggested:
                add_step("plan_tasks", "Derived steps from document requirements", "Offline mode: rule-based", "\n".join(f"- {s['title']}" for s in suggested))
            else:
                add_step("plan_tasks", "Generate subtasks", "", "Subtask generation needs an LLM key or relevant documents.", "skipped")

    # 5. Propose: every write goes through the approval gate
    actions: list[dict] = []
    preview: list[str] = []
    due = textmine.parse_date(plan.get("due") or "") or textmine.parse_date(message)
    if "create_tasks" in plan["actions"] and suggested:
        items = [{"key": "root", "title": plan["goal"][:200], "description": "Planned by the AI agent", "priority": "high" if due and (due - date.today()).days <= 2 else "medium",
                  "deadline": due.isoformat() if due else None}]
        prev_key = None
        n = len(suggested)
        for i, sg in enumerate(suggested):
            step_due = None
            if due:
                span = max((due - date.today()).days, 0)
                step_due = date.fromordinal(date.today().toordinal() + round(span * (i + 1) / n)).isoformat()
            key = f"s{i}"
            items.append({"key": key, "parent_key": "root", "title": sg["title"], "description": sg.get("description", ""), "priority": sg["priority"],
                          "estimated_hours": sg.get("estimated_hours"), "deadline": step_due})
            prev_key = key
        actions.append({"type": "create_tasks", "items": items})
        preview.append(f"create \"{plan['goal'][:60]}\" with {len(suggested)} steps" + (f" due by {due.isoformat()}" if due else ""))
    if "reschedule" in plan["actions"]:
        try:
            ws = workspace.load(db, user, light=True)
            rep = engine.risk_report(ws)
            changes = [{"task_id": r["task_id"], "title": r["title"], "old_deadline": r["deadline"], "new_deadline": max(r["p90_finish"], date.fromordinal(date.today().toordinal() + 1))}
                       for r in rep["tasks"] if r["risk"] in ("high", "overdue")]
            changes = [c for c in changes if c["new_deadline"] != c["old_deadline"]]
            if changes:
                actions.append({"type": "reschedule", "changes": [{"task_id": c["task_id"], "new_deadline": c["new_deadline"]} for c in changes]})
                preview.append(f"move {len(changes)} at-risk deadlines")
                tool_results.append("Proposed new deadlines (AI estimate, 90% likely finish dates): " + "; ".join(f"{c['title']}: {c['old_deadline']} -> {c['new_deadline']}" for c in changes))
        except Exception:
            pass
    if "remember" in plan["actions"]:
        actions.append({"type": "save_memory", "kind": "preference", "content": message.strip()[:500]})
        preview.append("remember what you said")

    if preview:
        tool_results.append("Prepared for the user's approval (NOT applied yet): " + "; ".join(preview)
                            + ". Tell the user they can review and approve the proposal shown below your answer.")
    if "create_note" in plan["actions"]:
        tool_results.append("A briefing note with this answer will be offered for saving (needs approval).")

    # 6. Respond

    if use_llm:
        responder_messages = [
            {"role": "system", "content": RESPONDER_PROMPT},
            *history,
            {
                "role": "user",
                "content": f"Goal: {plan['goal']}\nOriginal message: {message}\nPlanned steps: {plan['steps']}\n\n"
                + ("\n\n".join(tool_results) if tool_results else "No tool results (answer from general knowledge)."),
            },
        ]
        final = llm.chat(responder_messages, temperature=0.3, max_tokens=2500)
    else:
        parts = ["**Offline mode:** no LLM key is configured, so this answer is assembled directly from your data."]
        if sources:
            parts.append(rag.extractive_answer(message, sources))
        if review_lines:
            parts.append("**Your tasks right now**\n" + "\n".join(f"- {line}" for line in review_lines))
        if not sources and not review_lines:
            parts.append("I could not find related information in your documents or tasks. Add LLM_API_KEY in backend/.env for full AI answers.")
        final = "\n\n".join(parts)

    if "create_note" in plan["actions"] and (sources or suggested or review_lines):
        note = f"# {plan['goal']}\n\n{final}\n"
        if sources:
            note += "\n## Sources\n" + "\n".join(f"[{i}] {s['filename']}, chunk {s['chunk_index'] + 1}: {s['text'][:400]}" for i, s in enumerate(sources, 1))
        actions.append({"type": "create_note", "title": f"Briefing - {plan['goal'][:60]}", "content": note})
        preview.append("save a briefing note to your documents")
    proposal = None
    if actions:
        plan_row = proposals.create(db, user, "agent", plan["goal"][:200], actions,
                                    rationale="Proposed by the AI agent. Review the items and approve to apply them; nothing has been changed yet.",
                                    extra={"session_id": session.id}, llm_used=use_llm)
        proposal = proposals.serialize(plan_row)
        add_step("propose", "Prepared a proposal for your approval", "Nothing is changed until you approve", "; ".join(preview))
        trace[-1]["proposal_id"] = plan_row.id
        context["proposal_ids"] = (context.get("proposal_ids") or []) + [plan_row.id]
        suggested = []  # shown inside the proposal instead
    add_step("respond", "Generated the final response", "", "")

    # Working memory for the rest of the session
    context.update(
        {
            "goal": plan["goal"],
            "last_intent": plan["intent"],
            "last_plan": plan["steps"],
            "turns": int(context.get("turns", 0)) + 1,
            "llm_used": use_llm,
        }
    )
    if created:
        context["created_task_ids"] = (context.get("created_task_ids") or []) + [t.id for t in created]
    if sources:
        context["documents_used"] = sorted(set((context.get("documents_used") or []) + [s["filename"] for s in sources]))
    session.context_json = json.dumps(context)
    if session.title == "New session":
        session.title = plan["goal"][:80]

    return {"answer": final, "trace": trace, "sources": sources, "suggested_tasks": suggested, "llm_used": use_llm, "proposal": proposal}
