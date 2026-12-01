"""Small, dependency-free text helpers shared by document and meeting processing.

They power the offline mode (no LLM key) and post-process LLM output: sentence splitting, date
parsing, turning a requirement sentence into a short task title, and fuzzy matching of text
against existing tasks.
"""
import re
from datetime import date, timedelta

import numpy as np

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DATE_PATTERNS = [
    re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"),
    re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+" + _MON + r"(?:,?\s+(\d{4}))?", re.I),
    re.compile(r"\b" + _MON + r"\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?", re.I),
    re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b"),
    re.compile(r"\b(?:by|on|before|until|this|next)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday|tomorrow|today)\b", re.I),
    re.compile(r"\bwithin\s+(\d+)\s+(day|week)s?\b", re.I),
]
WEEK_RE = re.compile(r"\bweek\s+(\d{1,2})\b", re.I)
STOP = set("a an the and or of to for in on at by with from is are be will shall must should this that it as all any each our your their".split())
WORD = re.compile(r"[a-z0-9]+")
VERBS = set(
    "add analyse analyze arrange ask assign attend book build check clean collect complete conduct confirm contact create decide define deploy "
    "design develop document draft email ensure evaluate finalise finalize finish fix follow gather implement include install integrate "
    "investigate learn meet migrate organise organize pay plan practice prepare present print publish read record register rehearse release "
    "remove research resolve review revise run schedule send set share sign study submit summarise summarize survey test train update upload "
    "validate verify write".split()
)


_ABBREV = re.compile(r"\b(Rs|Dr|Mr|Mrs|Ms|Prof|No|Nos|vs|etc|e\.g|i\.e|approx|Fig|Sec|Ch|Vol|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.", re.I)


def sentences(text: str) -> list[str]:
    protected = _ABBREV.sub(lambda m: m.group(0)[:-1] + "\u2024", text or "")  # one-dot leader keeps "Rs. 50" in one sentence
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"(])|\n+", protected)
    parts = [p.replace("\u2024", ".") for p in parts]
    out = []
    for p in parts:
        p = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", p).strip()
        if 12 <= len(p) <= 400:
            out.append(p)
    return out


def _year_for(month: int, day: int, today: date) -> date | None:
    try:
        d = date(today.year, month, day)
    except ValueError:
        return None
    return d if d >= today - timedelta(days=60) else date(today.year + 1, month, day)


def parse_date(text: str, today: date | None = None) -> date | None:
    """First concrete date mentioned in text, or None. Relative phrases resolve against today."""
    today = today or date.today()
    for i, pat in enumerate(DATE_PATTERNS):
        m = pat.search(text or "")
        if not m:
            continue
        try:
            if i == 0:
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if i == 1:
                d, mon, y = int(m.group(1)), MONTHS[m.group(2)[:3].lower()], m.group(3)
                return date(int(y), mon, d) if y else _year_for(mon, d, today)
            if i == 2:
                mon, d, y = MONTHS[m.group(1)[:3].lower()], int(m.group(2)), m.group(3)
                return date(int(y), mon, d) if y else _year_for(mon, d, today)
            if i == 3:
                a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
                y = y + 2000 if y < 100 else y
                return date(y, b, a) if a > 12 or b <= 12 else date(y, a, b)  # day/month first (India, UK)
            if i == 4:
                w = m.group(1).lower()
                if w == "today":
                    return today
                if w == "tomorrow":
                    return today + timedelta(days=1)
                delta = (WEEKDAYS.index(w) - today.weekday()) % 7 or 7
                return today + timedelta(days=delta)
            if i == 5:
                n = int(m.group(1)) * (7 if m.group(2).lower() == "week" else 1)
                return today + timedelta(days=n)
        except (ValueError, KeyError):
            continue
    return None


def date_phrase(text: str) -> str | None:
    """Human date phrase (also non-calendar ones like "Week 9") for display."""
    for pat in DATE_PATTERNS:
        m = pat.search(text or "")
        if m:
            return m.group(0).strip()
    m = WEEK_RE.search(text or "")
    return m.group(0) if m else None


def task_title(sentence: str, limit: int = 90) -> str:
    """Turn "Students must submit the final report by Monday" into "Submit the final report by Monday"."""
    s = sentence.strip().rstrip(".")
    m = re.search(r"\b(?:must|shall|should|will|needs? to|has to|have to|is required to|are required to|to)\s+(?:be\s+)?(\w.*)", s, re.I)
    if m and m.group(1).split()[0].lower() in VERBS:
        s = m.group(1)
    s = re.sub(r"^(?:action(?: item)?|todo|to do|task)\s*[:\-]\s*", "", s, flags=re.I)
    s = s[0].upper() + s[1:] if s else s
    if len(s) > limit:
        s = s[:limit].rsplit(" ", 1)[0] + "..."
    return s


def keywords(text: str) -> set[str]:
    words = [w for w in WORD.findall((text or "").lower()) if w not in STOP and len(w) > 2]
    return {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in words}


def match_tasks(items: list[str], task_texts: list[tuple[int, str]]) -> list[dict | None]:
    """For each item, the best matching existing task (or None) using embeddings plus keyword overlap."""
    if not items or not task_texts:
        return [None] * len(items)
    from .embeddings import embed_texts, embedder_info

    local = embedder_info()["provider"] == "local"
    a = embed_texts(items)
    b = embed_texts([t for _, t in task_texts])
    sims = np.asarray(a) @ np.asarray(b).T
    out = []
    for i, item in enumerate(items):
        kw = keywords(item)
        best, best_score, best_j = None, 0.0, 0.0
        for j, (tid, text) in enumerate(task_texts):
            tk = keywords(text)
            overlap = len(kw & tk)
            # share of the item's key words found in the task; one shared word ("report") is not enough
            jac = overlap / len(kw) if kw and overlap >= 2 else 0.0
            score = float(sims[i, j])
            combined = max(score, jac * 0.8)
            if combined > best_score:
                best, best_score, best_j = (tid, text), combined, jac
        threshold = 0.58 if local else 0.5
        if best and (best_score >= threshold or best_j >= 0.6):
            out.append({"task_id": best[0], "task_title": best[1].split("\n")[0][:120], "score": round(best_score, 2)})
        else:
            out.append(None)
    return out
