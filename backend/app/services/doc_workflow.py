"""Document -> Workflow: turn an uploaded document into requirements, deliverables, deadlines,
action items, dependencies and risks, check which of them are already represented by tasks, and
propose tasks for the rest (applied only after the user approves).

Runs automatically in the background after every upload, and again from the background monitor for
any document that has no insights yet (for example documents uploaded before this version).
With an LLM key the extraction is done by the model and grounded with quotes; without one, a
rule-based extractor (modal verbs, date patterns, risk words) is used and labelled as such.
"""
import json
import logging
import re
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Document, DocumentChunk, DocumentInsight, Task, User
from . import llm, proposals, textmine
from .notifier import notify

log = logging.getLogger(__name__)
MAX_LLM_CHARS = 9000
SECTIONS = ["requirements", "deliverables", "deadlines", "action_items", "dependencies", "risks"]

EXTRACT_PROMPT = (
    "You analyse a document for a personal project-management assistant. Extract ONLY what the text states. "
    "Return JSON only, in exactly this shape:\n"
    '{"summary": "2 sentences", "requirements": [{"text": "...", "quote": "short exact phrase"}], '
    '"deliverables": [{"text": "...", "due": "date or phrase or null"}], '
    '"deadlines": [{"text": "what is due", "date": "YYYY-MM-DD or null", "phrase": "as written"}], '
    '"action_items": [{"text": "verb-first task", "due": "date or phrase or null", "priority": "high|medium|low"}], '
    '"dependencies": [{"text": "X must happen before Y"}], "risks": [{"text": "...", "severity": "high|medium|low"}]}\n'
    "At most 10 items per list. Keep each text under 160 characters."
)

_REQ = re.compile(r"\b(must|shall|should|required|requires|need(?:s)? to|has to|have to|mandatory|at least|no more than|not exceed|maximum|minimum|limited to)\b", re.I)
_DELIV = re.compile(r"\b(deliverables?|submit|submission|report|slides?|presentation|demo|prototype|release|deploy|hand ?in|upload)\b", re.I)
_ACTION = re.compile(r"^(?:todo|to do|action(?: item)?)\s*[:\-]|\bfollow[- ]up\b", re.I)
_DEP = re.compile(r"\b(depends on|dependent on|prerequisite|before (?:the|you|we)|after (?:the|you|we)|once .{3,40} (?:is|are) (?:done|complete|approved)|blocked by|requires approval)\b", re.I)
_RISK = re.compile(r"\b(risk|delay|penalt\w*|lose|loses|zero marks|late|fail\w*|deduct\w*|reject\w*|not (?:permitted|allowed|accepted)|issue|concern|blocker)\b", re.I)


def _doc_text(db: Session, doc: Document) -> str:
    """Full text: re-read the stored upload (exact); fall back to the stored chunks if it is missing."""
    from ..config import get_settings
    from .document_processor import ExtractionError, extract_text

    path = get_settings().uploads_path / doc.stored_name
    if path.exists():
        try:
            return extract_text(path, doc.file_type)
        except ExtractionError:
            pass
    chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc.id).order_by(DocumentChunk.chunk_index)).all()
    return "\n".join(c.text for c in chunks)


def _rule_based(text: str, today: date) -> dict:
    out = {k: [] for k in SECTIONS}
    seen = set()
    for s in textmine.sentences(text):
        key = s.lower()[:80]
        if key in seen:
            continue
        seen.add(key)
        phrase = textmine.date_phrase(s)
        when = textmine.parse_date(s, today)
        if _REQ.search(s):
            out["requirements"].append({"text": s[:220], "quote": _REQ.search(s).group(0)})
        if _DELIV.search(s) and (_REQ.search(s) or phrase):
            out["deliverables"].append({"text": textmine.task_title(s, 140), "due": when.isoformat() if when else phrase})
        if phrase:
            out["deadlines"].append({"text": s[:200], "date": when.isoformat() if when else None, "phrase": phrase})
        first = textmine.WORD.findall(s.lower())[:1]
        if _ACTION.search(s) or (first and first[0] in textmine.VERBS):
            out["action_items"].append({"text": textmine.task_title(s, 140), "due": when.isoformat() if when else phrase, "priority": "high" if when and (when - today).days <= 7 else "medium"})
        if _DEP.search(s):
            out["dependencies"].append({"text": s[:220]})
        if _RISK.search(s):
            sev = "high" if re.search(r"zero marks|reject|fail|not (?:permitted|allowed)", s, re.I) else "medium"
            out["risks"].append({"text": s[:220], "severity": sev})
    for k in out:
        out[k] = out[k][:12]
    first_sents = textmine.sentences(text)[:2]
    out["summary"] = " ".join(first_sents)[:400]
    return out


def _clean(data: dict, today: date) -> dict:
    out = {"summary": str(data.get("summary") or "")[:600]}
    for k in SECTIONS:
        items = []
        for it in data.get(k) or []:
            if isinstance(it, str):
                it = {"text": it}
            if not isinstance(it, dict) or not str(it.get("text") or "").strip():
                continue
            it = {kk: (str(v)[:300] if v is not None else None) for kk, v in it.items()}
            if k == "deadlines" and not it.get("date"):
                d = textmine.parse_date(it.get("phrase") or it["text"], today)
                it["date"] = d.isoformat() if d else None
            items.append(it)
        out[k] = items[:12]
    return out


def extract(db: Session, doc: Document, use_llm: bool = True) -> tuple[dict, bool]:
    today = date.today()
    text = _doc_text(db, doc)
    if use_llm and llm.is_configured():
        try:
            body = text[:MAX_LLM_CHARS]
            data = llm.chat_json(
                [{"role": "system", "content": EXTRACT_PROMPT},
                 {"role": "user", "content": f"Today is {today.isoformat()}. Document \"{doc.filename}\":\n\n{body}"}],
                temperature=0.1, max_tokens=2500,
            )
            if isinstance(data, dict):
                result = _clean(data, today)
                result["analysed_chars"] = len(body)
                result["total_chars"] = len(text)
                result["method"] = "LLM extraction"
                return result, True
        except llm.LLMError as exc:
            log.warning("LLM extraction failed for %s, using rules: %s", doc.filename, exc)
    result = _clean(_rule_based(text, today), today)
    result["analysed_chars"] = result["total_chars"] = len(text)
    result["method"] = "Rule-based extraction (no LLM): sentences with must/should/required, dates, deliverable and risk words"
    return result, False


def process_document(db: Session, user: User, doc: Document, use_llm: bool = True, quiet: bool = False) -> DocumentInsight:
    ins = db.scalar(select(DocumentInsight).where(DocumentInsight.document_id == doc.id))
    if ins is None:
        ins = DocumentInsight(user_id=user.id, document_id=doc.id, status="processing")
        db.add(ins)
        db.commit()
    data, used = extract(db, doc, use_llm)
    ins.data_json = json.dumps(data)
    ins.status = "ready"
    ins.llm_used = int(used)
    db.flush()
    cov = coverage(db, user, data)
    missing = cov["uncovered_count"]
    if not quiet:
        notify(
            db, user.id, "doc_insights",
            f"Analysed \"{doc.filename}\"",
            f"{len(data['requirements'])} requirements, {len(data['deadlines'])} deadlines, {len(data['risks'])} risks found. "
            + (f"{missing} items are not represented as tasks yet." if missing else "Everything found is already covered by your tasks."),
            severity="warning" if missing else "success", entity_type="document", entity_id=doc.id,
            dedupe_key=f"doc_insights:{doc.id}:{ins.updated_at or ''}",
        )
    db.commit()
    return ins


def process_document_background(doc_id: int, user_id: int) -> None:
    from ..database import SessionLocal

    db = SessionLocal()
    try:
        doc, user = db.get(Document, doc_id), db.get(User, user_id)
        if doc and user:
            process_document(db, user, doc)
    except Exception:
        log.exception("Document insight extraction failed for %s", doc_id)
        db.rollback()
        ins = db.scalar(select(DocumentInsight).where(DocumentInsight.document_id == doc_id))
        if ins:
            ins.status = "failed"
            db.commit()
    finally:
        db.close()


def coverage(db: Session, user: User, data: dict) -> dict:
    """Which requirements / deliverables / action items already have a matching task."""
    tasks = db.scalars(select(Task).where(Task.user_id == user.id)).all()
    task_texts = [(t.id, f"{t.title}\n{t.description or ''}") for t in tasks]
    status = {t.id: t.status for t in tasks}
    result, uncovered = {}, 0
    for k in ("requirements", "deliverables", "action_items"):
        items = data.get(k) or []
        matches = textmine.match_tasks([i["text"] for i in items], task_texts)
        rows = []
        for i, (it, m) in enumerate(zip(items, matches)):
            if m:
                m["task_status"] = status.get(m["task_id"])
            rows.append({**it, "key": f"{k}:{i}", "match": m})
            uncovered += m is None
        result[k] = rows
    return {"sections": result, "uncovered_count": uncovered}


def insight_view(db: Session, user: User, doc: Document) -> dict:
    ins = db.scalar(select(DocumentInsight).where(DocumentInsight.document_id == doc.id))
    if ins is None:
        return {"document_id": doc.id, "filename": doc.filename, "status": "pending"}
    if ins.status != "ready":
        return {"document_id": doc.id, "filename": doc.filename, "status": ins.status}
    data = json.loads(ins.data_json or "{}")
    cov = coverage(db, user, data)
    return {"document_id": doc.id, "filename": doc.filename, "status": "ready", "llm_used": bool(ins.llm_used), "updated_at": ins.updated_at,
            "summary": data.get("summary", ""), "method": data.get("method", ""), "analysed_chars": data.get("analysed_chars"),
            "total_chars": data.get("total_chars"), "deadlines": data.get("deadlines", []), "dependencies": data.get("dependencies", []),
            "risks": data.get("risks", []), **cov["sections"], "uncovered_count": cov["uncovered_count"]}


def propose_tasks(db: Session, user: User, doc: Document, keys: list[str] | None = None, goal_id: int | None = None) -> dict:
    """Proposal with one task per uncovered (or selected) requirement / deliverable / action item."""
    view = insight_view(db, user, doc)
    if view["status"] != "ready":
        raise ValueError("This document has not been analysed yet.")
    today = date.today()
    deadlines = [date.fromisoformat(d["date"]) for d in view.get("deadlines", []) if d.get("date")]
    future = sorted(d for d in deadlines if d >= today)
    parent_key = f"doc{doc.id}"
    items = [{"key": parent_key, "title": f"Work from \"{doc.filename}\""[:200], "description": view.get("summary", "")[:1000],
              "priority": "medium", "deadline": future[-1].isoformat() if future else None}]
    for section in ("deliverables", "action_items", "requirements"):
        for it in view.get(section, []):
            if keys is not None and it["key"] not in keys:
                continue
            if keys is None and it.get("match"):
                continue
            title = textmine.task_title(it["text"])
            if any(textmine.keywords(title) == textmine.keywords(x["title"]) for x in items):
                continue
            due = textmine.parse_date(str(it.get("due") or it["text"]), today)
            priority = it.get("priority") if it.get("priority") in ("high", "medium", "low") else ("high" if section != "requirements" and due else "medium")
            items.append({"key": it["key"], "parent_key": parent_key, "title": title,
                          "description": f"From {doc.filename} ({section.replace('_', ' ')}): {it['text']}"[:1000],
                          "priority": priority, "deadline": due.isoformat() if due else None})
    if len(items) == 1:
        raise ValueError("Every requirement, deliverable and action item in this document already has a matching task.")
    plan = proposals.create(
        db, user, "document", f"Tasks from {doc.filename}",
        [{"type": "create_tasks", "items": items, "goal_id": goal_id}],
        rationale=f"{len(items) - 1} items in \"{doc.filename}\" are not represented by any task yet (matched by meaning against your existing tasks).",
        document_id=doc.id,
    )
    db.commit()
    return proposals.serialize(plan)
