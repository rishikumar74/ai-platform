"""AI-assisted task breakdown: turn a large goal into small, actionable subtasks."""
from datetime import date

from . import llm

BREAKDOWN_SYSTEM_PROMPT = (
    "You are a practical project planner. Break the user's goal into concrete, actionable subtasks that a "
    "single person can complete, in the order they should be done. Each subtask title starts with a verb and is "
    "under 80 characters. Respond with JSON only, no markdown, in exactly this shape:\n"
    '{"summary": "one sentence describing the plan", "subtasks": [{"title": "...", "description": "one or two '
    'sentences", "priority": "high|medium|low", "estimated_hours": 2}]}'
)


def breakdown_goal(goal: str, max_subtasks: int = 6, deadline: date | None = None, extra_context: str = "") -> dict:
    user_msg = f"Goal: {goal}\nNumber of subtasks: between 3 and {max_subtasks}."
    if deadline:
        user_msg += f"\nDeadline: {deadline.isoformat()} (today is {date.today().isoformat()})."
    if extra_context:
        user_msg += f"\nRelevant context:\n{extra_context[:3000]}"
    data = llm.chat_json(
        [{"role": "system", "content": BREAKDOWN_SYSTEM_PROMPT}, {"role": "user", "content": user_msg}],
        temperature=0.3,
    )
    return normalize_breakdown(data, max_subtasks)


def normalize_breakdown(data, max_subtasks: int) -> dict:
    if isinstance(data, list):
        data = {"summary": "", "subtasks": data}
    if not isinstance(data, dict):
        raise llm.LLMError("The AI returned an unexpected format for the task breakdown.")
    raw = data.get("subtasks") or data.get("tasks") or data.get("steps") or []
    subtasks = []
    for item in raw:
        if isinstance(item, str):
            item = {"title": item}
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or item.get("name") or "").strip()
        if not title:
            continue
        priority = str(item.get("priority", "medium")).lower().strip()
        if priority not in {"low", "medium", "high"}:
            priority = "medium"
        hours = item.get("estimated_hours")
        try:
            hours = round(float(hours), 1) if hours is not None else None
        except (TypeError, ValueError):
            hours = None
        subtasks.append(
            {
                "title": title[:200],
                "description": str(item.get("description") or "").strip()[:1000],
                "priority": priority,
                "estimated_hours": hours,
            }
        )
        if len(subtasks) >= max_subtasks:
            break
    if not subtasks:
        raise llm.LLMError("The AI did not return any subtasks. Try rephrasing the goal with more detail.")
    return {"summary": str(data.get("summary") or "").strip(), "subtasks": subtasks}
