"""DATES NEAR DEADLINE WORDS, FOUND BY CODE IN WHERE AN ITEM WAS READ (the user, 2026-12-03: "代码先找候选日期 ... 这个
related context, 比如搜索到的 Submission deadline · 31 March 2027，要加上下文或者是哪一段什么的，方便模型做直接判断";
"都找不到就和现在一样没有截止日期").

A thing's deadline is often in its source and not in the words the item was read with: a call for papers' "Submission
deadline" at the top of its page, the screen's look keeping only what was new. Code finds no deadline itself - it
finds each DATE that stands near a deadline's word (deadline, due, closes, submission, 截止, 截稿, 之前 ...) in the
whole of what the item was read from, and gives it to the work step WITH THE WORDS AROUND IT AND THE SECTION IT IS IN;
the model judges which one, if any, is the thing's due. None found: nothing is said, and the thing has no due unless
the model finds one, as before.

Where an item was read from (its `evidence`, the raw events): each event's words, the whole window it was cut from
(`full`, common/long_text.py), the web page the browser kept for it (`record_id`, heartbeat/activity/web_records.py),
and the pages the user opened at an address those words link to (a mail's one link - the call it points at). Nothing
is fetched; no model is asked.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

log = logging.getLogger(__name__)

#: Of one item, at most; the words shown each side of a date; how far a deadline's word may be from it.
MOST_EACH, AROUND, CUE_BEFORE, CUE_AFTER = 4, 160, 100, 60
#: The words its item's own are looked for in: nearer than those shown (a dense list's neighbours are not of it).
NEAR = 90
#: A date written without its year, this many days before today, is past.
PAST_DAYS = 150
#: Of one item's sources, at most (events, then pages).
MOST_SOURCES, MOST_PAGES = 8, 3
#: OF THIS ITEM, NOT OF THE PAGE AROUND IT: a date is given only when the words around it share this many of the
#: item's own words (a mail list's other mails, an inbox's other lines, say nothing of it) - the dates' and deadlines'
#: own words not counted.
LEAST_SHARED = 2
_PLAIN = frozenset("deadline deadlines due date dates submission submissions submit closes closing close until january february march april may june july august september october november december jan feb mar apr jun jul aug sep sept oct nov dec 截止 日期 提交".split())

_MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8, "sep": 9, "oct": 10,
           "nov": 11, "dec": 12}
_MONTH = (r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
          r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
_FORMS: Tuple[Tuple[re.Pattern, Tuple[str, str, str]], ...] = (
    # 31 March 2027, 31 Mar, 1st of June 2026
    (re.compile(r"\b" + _DAY + r"\s+(?:of\s+)?" + _MONTH + r"\.?,?(?:\s+(\d{4}))?\b", re.I), ("d", "m", "y")),
    # March 31, 2027, Mar 31
    (re.compile(r"\b" + _MONTH + r"\.?\s+" + _DAY + r"(?:,?\s+(\d{4}))?\b", re.I), ("m", "d", "y")),
    # 2027-03-31, 2027/3/31, 2027.03.31
    (re.compile(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b"), ("y", "m", "d")),
    # 2027年3月31日, 3月31号
    (re.compile(r"(?:(\d{4})\s*年\s*)?(\d{1,2})\s*月\s*(\d{1,2})\s*[日号]"), ("y", "m", "d")),
)
_CUE = re.compile(r"deadline|\bdue\b|\bclos(?:e|es|ed|ing)\b|submi(?:t|ssions?)|\bexpir(?:e|es|y|ation)\b|"
                  r"no later than|\bapply\b|applications?\b|registration|\buntil\b|\bends?\b|截止|截稿|之前|以前|"
                  r"前提交|到期|报名|提交|结束", re.I)
_URL = re.compile(r"https?://[^\s<>\"')\]]+")


def _date_of(found: re.Match, order: Tuple[str, str, str]) -> Tuple[str, bool]:
    """(YYYY-MM-DD, or MM-DD when no year is written; whether it is a real date)."""
    parts = dict(zip(order, found.groups()))
    month = parts.get("m") or ""
    month_n = int(month) if month.isdigit() else _MONTHS.get(month[:3].lower(), 0)
    try:
        day_n = int(parts.get("d") or 0)
    except ValueError:
        return "", False
    year = parts.get("y") or ""
    try:
        date(int(year) if year else 2000, month_n, day_n)       # 2000: a leap year, so 29 February stands
    except ValueError:
        return "", False
    return (f"{int(year):04d}-" if year else "") + f"{month_n:02d}-{day_n:02d}", True


def _flat(text: str) -> str:
    return " / ".join(one.strip() for one in re.split(r"\s*\n\s*", text) if one.strip())


def _around(text: str, start: int, end: int) -> str:
    """The words around a date, cut where words end, its lines joined by " / "."""
    left, right = max(0, start - AROUND), min(len(text), end + AROUND)
    if left > 0:
        space = text.find(" ", left, start)
        left = space + 1 if space != -1 else left
    if right < len(text):
        space = text.rfind(" ", end, right)
        right = space if space != -1 else right
    return ("…" if left > 0 else "") + _flat(text[left:right]) + ("…" if right < len(text) else "")


def _section_at(sections: Sequence[Dict[str, Any]], offset: int) -> str:
    for one in sections or ():
        try:
            if int(one.get("start", 0)) <= offset < int(one.get("end", 0)):
                return "" if one.get("untitled") else str(one.get("title") or "")[:120]
        except (TypeError, ValueError):
            continue
    return ""


def _near(text: str, start: int, end: int) -> str:
    """Its own line and the one before it (a label above its date), at most NEAR characters each side - never the line
    after it (a list's next mail is not of it)."""
    line_start = text.rfind("\n", 0, start) + 1
    before = text.rfind("\n", 0, line_start - 1) + 1 if line_start > 0 else 0
    line_end = text.find("\n", end)
    line_end = len(text) if line_end == -1 else line_end
    return text[max(before, start - NEAR):min(line_end, end + NEAR)]


def in_text(text: str, sections: Optional[Sequence[Dict[str, Any]]] = None, where: str = "") -> List[Dict[str, Any]]:
    """Each date near a deadline's word in `text`: {"date", "said", "words", "section", "where"} - in its order."""
    text = str(text or "")
    if not text.strip():
        return []
    if sections is None:
        try:
            from ...common.long_text import sections_of
            sections = sections_of(text) if len(text) > 2 * AROUND else []
        except Exception:
            sections = []
    out: List[Dict[str, Any]] = []
    taken: List[Tuple[int, int]] = []
    for pattern, order in _FORMS:
        for found in pattern.finditer(text):
            start, end = found.span()
            if any(start < b and end > a for a, b in taken):
                continue                                   # a date read already in another form
            when, real = _date_of(found, order)
            if not real:
                continue
            if not _CUE.search(text[max(0, start - CUE_BEFORE):min(len(text), end + CUE_AFTER)]):
                continue
            taken.append((start, end))
            out.append({"date": when, "said": " ".join(found.group(0).split()), "at": start,
                        "words": _around(text, start, end),
                        "near": _near(text, start, end), "section": _section_at(sections, start),
                        "where": where})
    out.sort(key=lambda one: one["at"])
    return out


def _event_sources(db: Any, ids: Sequence[str]) -> List[Tuple[str, str, Optional[list]]]:
    """(where, its text, its sections or None) of each event - its window whole when it was kept, its page as the
    browser kept it - then the pages the user opened at the addresses its words name."""
    if not ids:
        return []
    holes = ", ".join("?" for _ in ids)
    try:
        rows = db.query(f"SELECT id, event_type, data FROM raw_events WHERE id IN ({holes})", tuple(ids))
    except Exception:
        log.debug("an item's events could not be read for its dates", exc_info=True)
        return []
    out: List[Tuple[str, str, Optional[list]]] = []
    urls: List[str] = []
    for row in rows:
        try:
            data = json.loads(row["data"] or "{}")
        except ValueError:
            data = {}
        if not isinstance(data, dict):
            continue
        place = str(data.get("window_title") or data.get("title") or data.get("application") or row["event_type"])
        whole = ""
        if data.get("full"):
            try:
                from ...common.long_text import kept
                said = kept(db, str(data["full"])) or {}
                whole = str(said.get("text") or "")
                if whole:
                    out.append((f"the window “{place[:80]}”, whole", whole, said.get("sections") or None))
            except Exception:
                log.debug("a window's whole text could not be read for its dates", exc_info=True)
        if data.get("record_id"):
            try:
                found = db.query_one("SELECT url, title, text FROM web_records WHERE id = ?", (str(data["record_id"]),))
                if found is not None and str(found["text"] or "").strip():
                    out.append((f"the page “{str(found['title'] or found['url'])[:80]}”", str(found["text"]), None))
                    whole = whole or str(found["text"])
            except Exception:
                log.debug("a page could not be read for its dates", exc_info=True)
        own = str(data.get("text") or data.get("content") or "")
        if own and own not in whole:
            out.append((f"“{place[:80]}”", own, None))
        urls += _URL.findall(own + "\n" + whole)
    if urls:
        try:
            from ...heartbeat.activity.web_records import at_addresses
            for page in at_addresses(db, list(dict.fromkeys(urls))[:20], most=MOST_PAGES):
                if str(page.get("text") or "").strip():
                    out.append((f"the page it links to, “{str(page.get('title') or page.get('url'))[:80]}”",
                                str(page["text"]), None))
        except Exception:
            log.debug("the pages an item links to could not be read for its dates", exc_info=True)
    return out[:MOST_SOURCES]


def _evidence(item: Dict[str, Any]) -> List[str]:
    said = item.get("evidence") or []
    if isinstance(said, str):
        try:
            said = json.loads(said or "[]")
        except ValueError:
            said = []
    return [str(one) for one in said if str(one).startswith("event_")][:MOST_SOURCES] if isinstance(said, list) else []


def _past(said: str, today: date) -> bool:
    """Before today - a date without its year when it falls in the PAST_DAYS before today this year."""
    if len(said) == 10:
        return said < today.isoformat()
    try:
        this_year = date(today.year, int(said[:2]), int(said[3:5]))
    except ValueError:
        return False
    return 0 < (today - this_year).days <= PAST_DAYS


def _terms(text: str) -> set:
    from ...common.keyword_rank import keywords, pieces
    out = set()
    for word in keywords(text):
        out.update(one.casefold() for one in pieces(word) if len(one) >= 3 or not one.isascii())
    return {one for one in out if one not in _PLAIN and not one.isdigit()}


def of_item(db: Any, item: Dict[str, Any], most: int = MOST_EACH, today: Optional[date] = None) -> List[Dict[str, Any]]:
    """The dates near deadline words where an item was read that are OF IT (`LEAST_SHARED`) and not past - each once,
    the first `most`."""
    out: List[Dict[str, Any]] = []
    seen: set = set()
    own = _terms(" ".join(str(item.get(key) or "") for key in ("text", "quote", "details", "type")))
    for where, text, sections in _event_sources(db, _evidence(item)):
        # A PAGE ALL OF IT (its title shares the item's words - an invitation, a call): each of its dates is of it.
        titled = len(own & _terms(" ".join(re.findall(r"“(.*?)”", where)))) >= LEAST_SHARED
        for one in in_text(text, sections, where):
            if _past(one["date"], today or date.today()):
                continue                                   # past already: no deadline to keep
            if not titled and len(own & _terms(one["near"])) < LEAST_SHARED:
                continue
            key = (one["date"], one["words"][:80])
            if key in seen or any(one["date"] == other["date"] and one["section"] == other["section"]
                                  for other in out):
                continue
            seen.add(key)
            out.append(one)
            if len(out) >= most:
                return out
    return out


def lines_of(found: Iterable[Dict[str, Any]]) -> List[str]:
    """As the work step is given them, under their item."""
    lines = []
    for one in found:
        line = f"{one['date']} (written “{one['said']}”)"
        if one.get("section"):
            line += f" · in its section “{one['section']}”"
        if one.get("where"):
            line += f" · from {one['where']}"
        lines.append(line + f" - {one['words']}")
    return lines
