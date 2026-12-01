"""Meeting / conversation processing: notes or a transcript in, decisions, action items (with owner and
deadline), open questions and follow-ups out. Action items become a task proposal the user approves.
Offline, a rule-based extractor reads "X will ...", "Action: ...", "decided/agreed", questions and dates.
"""
import re
from datetime import date

from sqlalchemy.orm import Session

from ..models import User
from . import llm, proposals, textmine

PROMPT = (
    "Extract structured information from meeting notes or a conversation transcript. Use only what is stated. "
    "Return JSON only:\n"
    '{"title": "short meeting title", "summary": "2-3 sentences", "decisions": ["..."], '
    '"action_items": [{"title": "verb-first task", "owner": "name or null", "due": "YYYY-MM-DD or phrase or null", "priority": "high|medium|low"}], '
    '"deadlines": [{"text": "...", "date": "YYYY-MM-DD or null"}], "open_questions": ["..."], "follow_ups": ["..."]}'
)
_DECISION = re.compile(r"\b(decided|agreed|decision|we will go with|finali[sz]ed|approved|resolved to|conclusion)\b", re.I)
_OWNER = re.compile(r"^(?:[-*•]\s*)?(?:@)?([A-Z][a-z]+(?:\s[A-Z][a-z]+)?)\s+(?:will|to|should|must|needs to|is going to)\s+(.+)$")
_ACTION = re.compile(r"^(?:[-*•]\s*)?(?:action(?: item)?s?|todo|to do|ai)\s*[:\-]\s*(.+)$", re.I)
_FOLLOW = re.compile(r"\b(follow[- ]?up|circle back|check in|revisit|next meeting|sync again)\b", re.I)


def _rules(text: str, today: date) -> dict:
    out = {"title": "", "summary": "", "decisions": [], "action_items": [], "deadlines": [], "open_questions": [], "follow_ups": []}
    lines = [l.strip() for l in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z@])", text) if l.strip()]
    for line in lines:
        clean = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line)
        clean = re.sub(r"^\[?\d{1,2}:\d{2}(?::\d{2})?\]?\s*", "", clean)  # transcript timestamps
        speaker = None
        m = re.match(r"^([A-Z][a-zA-Z]+(?:\s[A-Z][a-zA-Z]+)?):\s*(.+)$", clean)
        if m and not re.match(r"(?i)action|todo|decision|note", m.group(1)):
            speaker, clean = m.group(1), m.group(2)
        when = textmine.parse_date(clean, today)
        phrase = textmine.date_phrase(clean)
        if _DECISION.search(clean):
            out["decisions"].append(clean[:240])
        am = _ACTION.match(clean)
        om = _OWNER.match(clean)
        if am or om or re.match(r"(?i)^i(?:'ll| will)\s+", clean):
            body = am.group(1) if am else om.group(2) if om else re.sub(r"(?i)^i(?:'ll| will)\s+", "", clean)
            owner = om.group(1) if om else (speaker if re.match(r"(?i)^i(?:'ll| will)", clean) else None)
            if owner and owner.lower() in ("we", "it", "this", "that", "they"):
                owner = None
            title = textmine.task_title(body)
            out["action_items"].append({"title": title, "owner": owner, "due": when.isoformat() if when else phrase,
                                        "priority": "high" if when and (when - today).days <= 3 else "medium"})
        if phrase:
            out["deadlines"].append({"text": clean[:200], "date": when.isoformat() if when else None})
        if clean.endswith("?"):
            out["open_questions"].append(clean[:240])
        if _FOLLOW.search(clean):
            out["follow_ups"].append(clean[:240])
    first = next((l for l in lines if len(l) > 15), "Meeting")
    out["title"] = textmine.task_title(first, 60)
    out["summary"] = f"{len(out['decisions'])} decisions, {len(out['action_items'])} action items and {len(out['open_questions'])} open questions found (rule-based, no LLM)."
    return out


def _clean(data: dict, today: date) -> dict:
    out = {"title": str(data.get("title") or "Meeting")[:120], "summary": str(data.get("summary") or "")[:800]}
    for k in ("decisions", "open_questions", "follow_ups"):
        out[k] = [str(x if isinstance(x, str) else x.get("text", ""))[:300] for x in (data.get(k) or []) if x][:15]
    items = []
    for a in data.get("action_items") or []:
        if isinstance(a, str):
            a = {"title": a}
        if not isinstance(a, dict) or not str(a.get("title") or a.get("text") or "").strip():
            continue
        due = a.get("due")
        d = textmine.parse_date(str(due), today) if due else None
        pr = str(a.get("priority") or "medium").lower()
        items.append({"title": str(a.get("title") or a.get("text"))[:200], "owner": a.get("owner") or None,
                      "due": str(due) if due else None, "deadline": d.isoformat() if d else None,
                      "priority": pr if pr in ("high", "medium", "low") else "medium"})
    out["action_items"] = items[:20]
    dls = []
    for x in data.get("deadlines") or []:
        if isinstance(x, str):
            x = {"text": x}
        if isinstance(x, dict) and x.get("text"):
            d = x.get("date") or (textmine.parse_date(x["text"], today) or None)
            dls.append({"text": str(x["text"])[:200], "date": str(d) if d else None})
    out["deadlines"] = dls[:12]
    return out


def process(db: Session, user: User, text: str, title: str = "", my_name: str = "") -> dict:
    today = date.today()
    used = False
    data = None
    if llm.is_configured():
        try:
            raw = llm.chat_json([{"role": "system", "content": PROMPT},
                                 {"role": "user", "content": f"Today is {today.isoformat()}.\n\n{text[:9000]}"}], temperature=0.1, max_tokens=2500)
            if isinstance(raw, dict):
                data, used = _clean(raw, today), True
        except llm.LLMError:
            data = None
    if data is None:
        data = _clean(_rules(text, today), today)
    if title.strip():
        data["title"] = title.strip()[:120]
    items = []
    me = my_name.strip().lower()
    for i, a in enumerate(data["action_items"]):
        owner = (a.get("owner") or "").strip()
        mine = not owner or (me and me in owner.lower()) or owner.lower() in ("me", "i", user.full_name.lower(), user.full_name.split()[0].lower())
        desc = f"From meeting \"{data['title']}\"." + (f" Owner: {owner}." if owner else "") + (f" Due: {a['due']}." if a.get("due") else "")
        items.append({"key": f"a{i}", "title": a["title"] if mine else f"Follow up with {owner}: {a['title']}"[:200], "description": desc,
                      "priority": a["priority"], "deadline": a.get("deadline"), "owner": owner or None, "mine": bool(mine)})
    for j, f in enumerate(data["follow_ups"][:5]):
        items.append({"key": f"f{j}", "title": textmine.task_title(f), "description": f"Follow-up from meeting \"{data['title']}\".", "priority": "low", "deadline": None, "mine": True})
    actions = []
    if items:
        actions.append({"type": "create_tasks", "items": items})
    if data["decisions"]:
        actions.append({"type": "save_memory", "kind": "decision", "content": f"Meeting \"{data['title']}\" decisions: " + "; ".join(data["decisions"][:6])})
    plan = proposals.create(db, user, "meeting", data["title"] or "Meeting", actions or [{"type": "save_memory", "kind": "note", "content": data["summary"]}],
                            rationale=data["summary"], extra={"meeting": data, "source_chars": len(text)}, llm_used=used)
    db.commit()
    return proposals.serialize(plan)
