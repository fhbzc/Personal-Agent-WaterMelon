"""A LONG TEXT, GIVEN IN PARTS (the user, 2026-11-29: "如果字数超过上线，能不能用structural的读法 ... 超过上限自动变成
structured的输入"; "开头 + 结构"; "要告诉agent展开上限多少，他们现在已经用了多少次，防止浪费call").

Under its limit a text is given as it is. Over it:

- THE PART THAT MATTERS, AS IT IS - a document's or a page's opening; a thread's, a terminal's or a log's end; what
  the screen shows, where that is known (`focus`);
- THEN EVERY SECTION: its heading, its size and its start, the room left shared between them;
- the whole kept here (`long_texts`, KEEP_DAYS), so that a model with the tool reads a section whole
  (`SectionReader`, "read_section") - at most so many in one call, each answer saying how many it has used and how
  many are left.

SECTIONS ARE FOUND by what the source knows first (`hints`: a page's headings, a document's heading styles, a PDF's
bookmarks or larger type - each line with its level), then by what the text shows: markdown "#", the markers the
readers write ("--- page 3 ---", "--- sheet Budget ---"), numbered headings ("2.1 Method", "第三章"), and a short line
standing alone between blank lines without a sentence's end. Text with none of these is cut where its paragraphs
end, every so often, each part named by its first words.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

SCHEMA = """
CREATE TABLE IF NOT EXISTS long_texts (
    id          TEXT PRIMARY KEY,
    source      TEXT NOT NULL DEFAULT '',
    title       TEXT NOT NULL DEFAULT '',
    text        TEXT NOT NULL,
    sections    TEXT NOT NULL DEFAULT '[]',
    at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_long_texts_at ON long_texts(at);
"""
#: Kept this long from its last use - as long as the raw activity it came with (housekeeping's
#: raw_activity_keep_days, 30 by default; data_manage/storage/raw_store.py lets both go, never one of a record kept for
#: good - common/kept_for_good.py) - and the most of one text kept.
KEEP_DAYS = 30
MOST_KEPT = 400_000
#: The share of the room the part that matters takes; each section's start at most, and below this a section is
#: listed by its heading alone.
FOCUS_SHARE = 0.45
LEAD_MOST, LEAD_LEAST = 1200, 80
#: A section is no smaller than this (smaller ones join the one before), cut in parts when larger than that.
SECTION_LEAST, SECTION_MOST = 300, 12_000
#: With no headings, a part every so often - ended where a paragraph ends.
CHUNK = 4000
#: The most sections listed; past it, only the higher levels.
MOST_LISTED = 60
#: One read of a section gives at most this much; a longer one is read in pages.
PAGE = 8000
#: Sections one call may read whole, unless its caller says otherwise.
READS_MOST = 5

FOCUSES = ("start", "end", "visible")
_MARKER = re.compile(r"^-{2,}\s*(page|sheet|slide)\s+(.{1,80}?)\s*-{2,}\s*$", re.I)
_MARKDOWN = re.compile(r"^(#{1,6})\s+(\S.{0,150})$")
_NUMBERED = re.compile(
    r"^(?:(?P<num>\d{1,2}(?:\.\d{1,2}){0,3})\.?|(?P<roman>[IVX]{1,5})\.|(?P<word>chapter|section|part|appendix)\s+"
    r"[\dIVXA-Z]{1,4}[.:]?|(?P<cjk>第[一二三四五六七八九十百\d]{1,4}[章节部分篇条]))\s+\S", re.I)
_SENTENCE_END = re.compile(r"[.。!?！？,，;；:：、]\s*$")
_HEADING_MOST = 90


def ready(db: Any) -> None:
    with db.write() as conn:
        conn.executescript(SCHEMA)


# -- finding the sections ---------------------------------------------------------------------------------------------
def _heading_of(line: str, before_blank: bool, after: str) -> Optional[int]:
    """The level of a heading this line looks like, by the text alone - None when it is not one."""
    bare = line.strip()
    if not bare or len(bare) > _HEADING_MOST + 60:
        return None
    found = _MARKDOWN.match(bare)
    if found:
        return len(found.group(1))
    if _MARKER.match(bare):
        return 1
    if len(bare) > _HEADING_MOST or _SENTENCE_END.search(bare):
        return None
    numbered = _NUMBERED.match(bare)
    if numbered:
        if numbered.group("num"):
            return min(4, numbered.group("num").count(".") + 1)
        return 1
    # A short line alone, a paragraph after it: by its blank lines.
    if before_blank and len(bare) <= 60 and len(after.strip()) > max(80, 2 * len(bare)):
        return 2 if bare.isupper() or bare.istitle() else 3
    return None


def sections_of(text: str, hints: Optional[Sequence[Tuple[str, int]]] = None) -> List[Dict[str, Any]]:
    """Each section: {"n", "level", "title", "start", "end"} - offsets into `text`. `hints`: (a heading's line, its
    level) the source knows - a page's h1-h4, a document's heading styles, a PDF's larger type."""
    lines = text.split("\n")
    known = {}
    for line, level in hints or ():
        bare = re.sub(r"\s+", " ", str(line or "")).strip()
        if bare:
            known.setdefault(bare, max(1, min(6, int(level or 1))))
    heads: List[Tuple[int, int, str]] = []          # (offset, level, title)
    offset = 0
    for index, line in enumerate(lines):
        bare = re.sub(r"\s+", " ", line).strip()
        level = known.get(bare) if known else None
        if level is None and not known:
            before = index == 0 or not lines[index - 1].strip()
            after = next((one for one in lines[index + 1:index + 4] if one.strip()), "")
            level = _heading_of(line, before, after)
        elif level is None and known and (_MARKER.match(bare) or _MARKDOWN.match(bare)):
            level = 1 if _MARKER.match(bare) else len(_MARKDOWN.match(bare).group(1))
        if level is not None:
            title = _MARKDOWN.sub(r"\2", bare) if _MARKDOWN.match(bare) else bare
            heads.append((offset, level, title[:150]))
        offset += len(line) + 1
    sections: List[Dict[str, Any]] = []
    if heads and heads[0][0] > 0 and text[:heads[0][0]].strip():
        heads.insert(0, (0, 1, ""))                  # what comes before the first heading
    for index, (start, level, title) in enumerate(heads):
        end = heads[index + 1][0] if index + 1 < len(heads) else len(text)
        sections.append({"level": level, "title": title, "start": start, "end": end})
    if len(sections) < 2:
        sections = _chunks(text)
    sections = _evened(text, sections)
    for n, one in enumerate(sections, 1):
        one["n"] = n
        if not one["title"]:
            one["title"] = _first_words(text[one["start"]:one["end"]])
            one["untitled"] = True
    return sections


def _chunks(text: str, size: int = CHUNK) -> List[Dict[str, Any]]:
    """No headings: parts of about `size`, each ended where a paragraph (or else a line) ends."""
    out, start = [], 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            cut = text.rfind("\n\n", start + size // 2, end)
            if cut < 0:
                cut = text.rfind("\n", start + size // 2, end)
            end = cut + 1 if cut >= 0 else end
        out.append({"level": 1, "title": "", "start": start, "end": end})
        start = end
    return out


def _evened(text: str, sections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """A section too small joins the one before (a heading over nothing); one too large is cut in parts."""
    merged: List[Dict[str, Any]] = []
    for index, one in enumerate(sections):
        size = len(text[one["start"]:one["end"]].strip())
        after = sections[index + 1] if index + 1 < len(sections) else None
        parent = after is not None and after["level"] > one["level"]      # "2 Method" over "2.1 Data": kept
        if (merged and size < SECTION_LEAST and not parent and one["level"] >= merged[-1]["level"]
                and not _MARKER.match(one["title"])):
            merged[-1]["end"] = one["end"]
            continue
        merged.append(dict(one))
    out: List[Dict[str, Any]] = []
    for one in merged:
        if one["end"] - one["start"] <= SECTION_MOST:
            out.append(one)
            continue
        parts = _chunks(text[one["start"]:one["end"]], SECTION_MOST // 2)
        for index, part in enumerate(parts, 1):
            out.append({"level": one["level"], "start": one["start"] + part["start"], "end": one["start"] + part["end"],
                        "title": f"{one['title'] or _first_words(text[one['start']:one['end']])} ({index}/{len(parts)})"})
    return out


def _first_words(text: str, most: int = 80) -> str:
    bare = re.sub(r"\s+", " ", str(text or "")).strip()
    return bare if len(bare) <= most else bare[:most].rstrip() + "..."


# -- keeping it --------------------------------------------------------------------------------------------------------
def ident_of(text: str) -> str:
    return "lt_" + hashlib.sha1(str(text).encode("utf-8", "replace")).hexdigest()[:16]


def keep(db: Any, text: str, source: str = "", title: str = "",
         hints: Optional[Sequence[Tuple[str, int]]] = None, now: Optional[str] = None) -> str:
    """The whole text kept, with its sections - its id. The same text is kept once, its time made the latest."""
    ready(db)
    text = str(text or "")[:MOST_KEPT]
    ident, at = ident_of(text), now or datetime.now(timezone.utc).isoformat()
    row = db.query_one("SELECT id FROM long_texts WHERE id = ?", (ident,))
    if row is not None:
        db.execute("UPDATE long_texts SET at = ? WHERE id = ?", (at, ident))
        return ident
    sections = sections_of(text, hints)
    db.execute("INSERT INTO long_texts (id, source, title, text, sections, at) VALUES (?, ?, ?, ?, ?, ?)",
               (ident, str(source)[:80], str(title)[:300], text, json.dumps(sections, ensure_ascii=False), at))
    # (Let go by the raw activity's housekeeping alone - raw_store `prune_older_than`, which spares the pages of the
    # records kept for good; 2026-12-15.)
    return ident


def kept(db: Any, ident: str) -> Optional[Dict[str, Any]]:
    ready(db)
    row = db.query_one("SELECT id, source, title, text, sections, at FROM long_texts WHERE id = ?", (str(ident),))
    if row is None:
        return None
    said = dict(row)
    try:
        said["sections"] = json.loads(said["sections"] or "[]")
    except ValueError:
        said["sections"] = []
    return said


# -- giving it -------------------------------------------------------------------------------------------------------
def shown(text: str, limit: int, db: Any = None, *, focus: str = "start", visible: str = "", source: str = "",
          title: str = "", hints: Optional[Sequence[Tuple[str, int]]] = None, readable: bool = True,
          reads_most: int = READS_MOST) -> Dict[str, Any]:
    """`text` as a model is given it within `limit` characters: {"text", "id"?, "parted"}. Under the limit, as it is.
    Over it: the part that matters (`focus`: "start", "end", or "visible" - `visible` given), then each section's
    heading, size and start. `readable`: the model has read_section - said so, with the most it may read; without
    it, said that the rest is not given. `db`: where the whole is kept (no id without it)."""
    text = str(text or "")
    if len(text) <= limit:
        return {"text": text, "parted": False}
    ident = keep(db, text, source, title, hints) if db is not None else ident_of(text)
    sections = (kept(db, ident) or {}).get("sections") if db is not None else sections_of(text, hints)
    sections = sections or sections_of(text, hints)
    focus = focus if focus in FOCUSES else "start"
    room = max(400, int(limit))
    head_room = int(room * FOCUS_SHARE)
    if focus == "visible" and visible.strip():
        part, where = visible.strip()[:head_room], "WHAT THE SCREEN SHOWS NOW"
    elif focus == "end":
        part, where = text[-head_room:], "ITS END"
        cut = part.find("\n")
        part = part[cut + 1:] if 0 <= cut < 200 else part
    else:
        part, where = text[:head_room], "ITS OPENING"
        cut = part.rfind("\n")
        part = part[:cut] if cut > head_room // 2 else part
    if readable:
        how = (f"read_section(id=\"{ident}\", section=N) reads section N whole - at most {reads_most} sections in this "
               f"call; each answer says how many are left. Read one only when what you need is in it.")
    else:
        how = "Only this is given here: its other parts are not read in this call."
    lines = [f"[A LONG TEXT ({len(text):,} characters, {len(sections)} sections) - longer than can be given whole: "
             f"{where.lower()} as it is, then every section with its start. {how}]", "",
             f"=== {where} ===", part.strip(), "", "=== ITS SECTIONS ==="]
    listed = _listed(sections)
    left = room - sum(len(one) + 1 for one in lines) - sum(
        (12 if one.get("untitled") else len(one["title"])) + 40 for one in listed)
    lead = max(0, min(LEAD_MOST, left // max(1, len(listed))))
    for one in listed:
        body = text[one["start"]:one["end"]].lstrip()
        if not one.get("untitled"):                       # its heading's own line, not again in its start
            first, _sep, rest = body.partition("\n")
            if one["title"][:20].casefold() in first.casefold():
                body = rest
        size = f"{len(body.strip()):,} characters"
        indent = "  " * (max(1, int(one.get("level") or 1)) - 1)
        name = "(no heading)" if one.get("untitled") else one["title"]
        line = f"{indent}§{one['n']} {name} ({size})"
        if lead >= LEAD_LEAST:
            line += ": " + _first_words(body, lead)
        lines.append(line)
    if len(listed) < len(sections):
        lines.append(f"(only the higher levels are listed: {len(sections)} sections in all)")
    return {"text": "\n".join(lines), "id": ident, "parted": True, "sections": len(sections)}


def _listed(sections: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every section - or, past MOST_LISTED, the higher levels alone."""
    if len(sections) <= MOST_LISTED:
        return sections
    for level in range(1, 7):
        higher = [one for one in sections if int(one.get("level") or 1) <= level]
        deeper = [one for one in sections if int(one.get("level") or 1) <= level + 1]
        if len(deeper) > MOST_LISTED:
            return higher[:MOST_LISTED]
    return sections[:MOST_LISTED]


# -- reading a section, counted ---------------------------------------------------------------------------------------
READ_SECTION_DESCRIPTION = (
    "Read one section of a long text that was given in parts, whole: its id and the section's number (§N). A long "
    "section comes in pages - page 2 and on read the rest. Each call may read only so many sections; every answer "
    "says how many you have read and how many are left - read one only when what you need is in it.")
READ_SECTION_SCHEMA = {"type": "object", "properties": {
    "id": {"type": "string", "description": "The long text's id, as given (lt_...)."},
    "section": {"type": "integer", "description": "The section's number, §N."},
    "page": {"type": "integer", "description": "For a long section: its page, from 1."}},
    "required": ["id", "section"]}


class SectionReader:
    """read_section for one model call: at most `most` sections read whole, each answer saying how many are used."""

    def __init__(self, db: Any, most: int = READS_MOST) -> None:
        self.db, self.most = db, max(0, int(most))
        self.read: List[Tuple[str, int]] = []

    def left(self) -> int:
        return max(0, self.most - len(self.read))

    def __call__(self, args: Dict[str, Any]) -> Dict[str, Any]:
        ident, page = str(args.get("id") or ""), max(1, int(args.get("page") or 1))
        try:
            number = int(args.get("section"))
        except (TypeError, ValueError):
            return {"error": "section: the number of a section, as §N gave it"}
        doc = kept(self.db, ident)
        if doc is None:
            return {"error": f"no long text {ident!r} is kept (it is kept {KEEP_DAYS} days)"}
        sections = doc["sections"] or []
        one = next((s for s in sections if int(s.get("n") or 0) == number), None)
        if one is None:
            return {"error": f"it has sections 1 to {len(sections)}"}
        key = (ident, number)
        if key not in self.read:                       # another page of a section already read is not another read
            if not self.left():
                return {"error": f"the most sections this call may read ({self.most}) are read: "
                                 f"{self._used()} - answer with what you have",
                        "used": len(self.read), "most": self.most, "left": 0}
            self.read.append(key)
        body = doc["text"][one["start"]:one["end"]]
        pages = max(1, -(-len(body) // PAGE))
        page = min(page, pages)
        return {"id": ident, "section": number, "title": one.get("title", ""), "page": page, "pages": pages,
                "text": body[(page - 1) * PAGE:page * PAGE],
                "used": len(self.read), "most": self.most, "left": self.left(),
                "note": f"{len(self.read)} of the {self.most} sections this call may read are read; "
                        f"{self.left()} left" + (f"; page {page} of {pages} - page {page + 1} reads on"
                                                 if page < pages else "")}

    def _used(self) -> str:
        return ", ".join(f"§{n}" for _ident, n in self.read)


def hints_from_parts(parts: Iterable[Dict[str, Any]]) -> List[Tuple[str, int]]:
    """A page's headings, as the extension marks its parts ({"text", "h": level})."""
    return [(str(one.get("text") or ""), int(one.get("h") or 1)) for one in parts
            if isinstance(one, dict) and one.get("h")]


__all__ = ["shown", "keep", "kept", "sections_of", "SectionReader", "READ_SECTION_DESCRIPTION", "READ_SECTION_SCHEMA",
           "hints_from_parts", "ident_of", "READS_MOST", "FOCUSES"]
