"""WHERE THE EXAMPLE LIBRARY'S CANDIDATES COME FROM, AND WHO WROTE EACH - BY CODE (the user, 2026-11-22, the
redesign's sections 12 and 18: "examples over generalized rules"; authorship "by code (git co-author lines, agent
edits in conversation logs, app work outputs)" - never by a model's say).

THE SOURCES, read every 12 hours (learning/examples.py `ExampleLibrary.update`):

  * DOCUMENTS in the directories the user's Work projects' tasks name (learning/places.py) - walked by the same rules
    as their writing on the same matter (learning/documents.py `documents`): never a privacy folder's or file, one
    named like a secret, one only in the cloud, a folder a walk leaves alone, the agent's own folders;
  * THE BEFORE/AFTER PAIRS the work stage kept when the user edited a deliverable the agent handed over
    (agent/work_stage/feedback.py `keep_pair`, in each project's folder's examples/);
  * WHAT THE USER SENT (their store, never copied): their own WeChat messages (the records' listener_wechat_messages,
    sender "self"), their words to a contact as the screen showed them (connection_writing), and what they sent on the
    Agents Society (society_messages, sent by the user);
  * THEIR OWN WORDS TO A CODING AGENT: a longer turn of prose of theirs in a Claude Code / Codex conversation that
    worked in those directories (learning/records.py; never one a program started).

THE AUTHOR'S TIER, by code alone - "user" (written by the user) > "edited" (an agent's draft the user edited) >
"approved" (an agent's draft the user approved); AN AGENT'S ALONE IS NEVER ONE (`""`):

  * a document: the lines an agent's edits put in it (its conversations' Write / Edit - learning/authorship.py) and,
    in a repository, each line's commit (one signed as made with an agent is the agent's); a Word or PowerPoint file a
    program made (python-docx, python-pptx ... in its own properties) and no person saved since is the agent's, one a
    person saved again in Office "edited"; an exact copy of a deliverable the agent handed over (its hash among the
    work stage's snapshots) "approved" - the user took it into their own folder as it was;
  * a pair: "edited";
  * a message: the user's own - "user"; on the Society, the agent's draft the user sent - "approved"; one the agent
    sent - never;
  * a conversation's turn of the user's: "user".
"""

from __future__ import annotations

import json
import logging
import os
import re
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

from . import authorship, records
from .scrub import clean

log = logging.getLogger(__name__)

TIERS = ("user", "edited", "approved")
#: How each tier is said - to the agent (the tool, the reviewer) and on the panel.
TIER_WORDS = {"user": "written by the user",
              "edited": "an agent's draft the user edited (before and after)",
              "approved": "an agent's draft the user approved as it was"}
#: Of what a candidate is, given to the small model to tag it: its first lines - and, when its name says nothing,
#: more of its beginning (the user, 2026-11-22: "names, first lines - no full content sent").
FIRST_CHARS, NAMELESS_CHARS = 300, 2000
#: A document shorter than this is no example of a piece of work.
LEAST_CHARS = 200
#: A message shorter than this says nothing of how the user writes a thing ("ok", "好的").
MESSAGE_LEAST = 60
#: A turn of the user's to a coding agent: at least this long, as prose; at most so many from one conversation.
TURN_LEAST, TURNS_A_CONVERSATION = 400, 2
#: Never read back further than this the first time (a piece of work changed in the last year).
FIRST_DAYS = 365
#: Rows of a store looked at, at most, an update.
ROWS_MOST = 600
#: AN AGENT'S SHARE OF A DOCUMENT'S LINES: at least this, it is the agent's (never an example); above EDITED_FROM,
#: "edited" - the user wrote around the agent's draft; below, the user's own.
AGENT_FROM, EDITED_FROM = 0.8, 0.3

#: What a program writes into a Word / PowerPoint file's own properties (docProps/core.xml, app.xml) when it made it.
PROGRAMS = re.compile(r"(?i)python-docx|python-pptx|openpyxl|xlsxwriter|docx4j|aspose|pandoc|pptxgenjs|officegen|"
                      r"phpword|phppresentation|un-named|docxtemplater")
#: The words of a file's name that say nothing of what it is.
NAMELESS = frozenset({"untitled", "draft", "drafts", "new", "document", "doc", "docx", "file", "notes", "note", "copy",
                      "final", "version", "temp", "tmp", "test", "index", "main", "output", "out", "text", "page",
                      "slides", "presentation", "deck", "readme", "misc", "stuff", "scratch", "todo", "file1",
                      "新建", "文档", "副本", "草稿", "未命名", "笔记", "演示", "文稿"})
_CODEISH = re.compile(r"^\s{2,}\S|^\s*[{}\[\]<>#$|`]|^\s*(at |File \"|Traceback|Error|\d{1,2}:\d\d:\d\d|[A-Za-z]:\\|/usr/|"
                      r"import |from \S+ import|def |class |function |const |var |let |return |SELECT |\+\+\+|---)")


@dataclass
class Candidate:
    """One piece of the user's work that may go into the library."""
    key: str                    # its identity: "file:<path>", "pair:<folder>", "wechat:<id>", "turn:<file>#<at>" ...
    kind: str                   # document | pair | message | conversation
    where: str                  # where it is: a path; for a message, its store and its id there
    name: str                   # what it is called - its file's name, or what a message is
    first: str                  # its first lines (secrets taken out), for the tags
    tier: str                   # user | edited | approved
    why: str                    # how the code decided who wrote it
    at: str                     # its own time
    store: str = ""             # a message's: wechat | contacts | society; a turn's: conversation
    ident: str = ""             # its id in its store, or a turn's time
    project: str = ""
    project_title: str = ""
    sha: str = ""
    size: int = 0
    mtime: float = 0.0
    pinned: bool = False
    extra: Dict[str, Any] = field(default_factory=dict)


def _iso(value: Any) -> str:
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), timezone.utc).isoformat()
        except (OverflowError, OSError, ValueError):
            return ""
    return str(value or "")


def _since(days: int = FIRST_DAYS, now: Optional[datetime] = None) -> str:
    return ((now or datetime.now(timezone.utc)) - timedelta(days=days)).isoformat()


def norm(path: Any) -> str:
    try:
        return os.path.normcase(os.path.abspath(str(path)))
    except (TypeError, ValueError):
        return str(path or "")


def name_says_nothing(name: str) -> bool:
    """A file's name that tells nothing of what it is ("untitled.docx", "draft2.md", "新建文档.docx"): then more of
    its beginning is given to tag it."""
    stem = Path(str(name or "")).stem.lower()
    for word in sorted(NAMELESS, key=len, reverse=True):
        stem = stem.replace(word, " ")
    left = re.sub(r"[\W\d_]+", "", stem)
    return len(left) < 4


def first_lines(text: str, most: int = FIRST_CHARS) -> str:
    """The beginning of a text, its blank lines and runs of spaces closed up, secrets taken out."""
    lines = [" ".join(line.split()) for line in str(text or "").splitlines()]
    joined = "\n".join(line for line in lines if line)
    return clean(joined[:most * 2])[:most]


def looks_like_prose(text: str) -> bool:
    """Words a person wrote, not a pasted log, a listing or code: most of its lines not code-like, most of its
    characters letters."""
    lines = [line for line in str(text or "").splitlines() if line.strip()]
    if not lines:
        return False
    if sum(1 for line in lines if _CODEISH.match(line)) > 0.3 * len(lines):
        return False
    body = re.sub(r"\s+", "", text)
    return bool(body) and sum(ch.isalpha() for ch in body) >= 0.6 * len(body)


# -- who wrote a document -----------------------------------------------------------------------------------------
def program_made(path: Path) -> Tuple[str, str]:
    """A Word or PowerPoint file's own say of what made it: ("program", why) - a program made it and no person saved
    it since; ("resaved", why) - a program made it, a person saved it again; ("", "") - nothing says a program."""
    try:
        with zipfile.ZipFile(path) as archive:
            said = {}
            for part in ("docProps/core.xml", "docProps/app.xml"):
                try:
                    text = archive.read(part)[:20000].decode("utf-8", errors="ignore")
                except KeyError:
                    continue
                for match in re.finditer(r"<(dc:creator|cp:lastModifiedBy|Application)>([^<]*)</", text, re.I):
                    said[match.group(1).lower()] = match.group(2).strip()
    except (OSError, zipfile.BadZipFile, RuntimeError, ValueError):
        return "", ""
    creator, last, app = said.get("dc:creator", ""), said.get("cp:lastmodifiedby", ""), said.get("application", "")
    made = next((one for one in (creator, app, last) if one and PROGRAMS.search(one)), "")
    if not made:
        return "", ""
    if last and not PROGRAMS.search(last):
        return "resaved", f"made by a program ({made}), saved again by {last}"
    return "program", f"made by a program ({made}) and saved by no person since"


def _raw_text(path: Path, most: int = 2 * 2 ** 20) -> str:
    """A text file as it is on disk - its lines as an edit or a commit put them there."""
    try:
        with open(path, "rb") as handle:
            return handle.read(most).decode("utf-8", errors="replace")
    except OSError:
        return ""


def document_tier(path: Path, text: str, sessions: Sequence[records.Session],
                  handed: Set[str], sha: str) -> Tuple[str, str]:
    """WHO WROTE A DOCUMENT, BY CODE: (tier, why) - tier "" when it is an agent's alone (never an example). `text` -
    its words as read (a zipped document's); a text file's lines are read as they are on disk."""
    if sha and sha in handed:
        return "approved", "an exact copy of a deliverable the agent handed over, in the user's own folder"
    suffix = path.suffix.lower()
    zipped = suffix in (".docx", ".pptx")
    if zipped:
        made, why = program_made(path)
        if made == "program":
            return "", why
        if made == "resaved":
            return "edited", why
    every = str(text or "").splitlines() if zipped else _raw_text(path).splitlines()
    lines = [line for line in every if line.strip()]
    if not lines:
        return "", "nothing in it to read"
    edits = [edit for session in sessions for edit in session.edits
             if authorship._same(edit.file, str(path)) and edit.added.strip()]
    flat = " ".join(" ".join(lines[:60]).split())
    from_top = any(flat.startswith(" ".join(edit.added.split())[:300]) for edit in edits
                   if len(edit.added.strip()) >= 80)
    if zipped:
        # A zipped document's words are not lines an edit or a commit can be told by: what an agent's edits say.
        if from_top:
            return "", "an agent's conversation wrote it"
        return "user", "no agent's edit of it in any conversation, and no program's mark in it"
    authors = [one for one, line in zip(authorship.line_authors(path, every, sessions), every) if line.strip()]
    known = [one for one in authors if one != "unknown"]
    agent = sum(1 for one in authors if one == "agent")
    share = agent / max(1, len(known)) if known else 0.0
    cut = any(len(edit.added) >= records.EDIT_CHARS for edit in edits)
    if from_top and (cut or share >= 1.0 - EDITED_FROM):
        # An agent wrote it from its first line - and what of it is known otherwise is mostly its own (a long write is
        # kept cut short, so what follows it cannot be told the user's).
        return "", f"an agent's conversation wrote it from its first line ({agent} of {len(known) or len(lines)} lines)"
    if share >= AGENT_FROM:
        return "", f"{agent} of {len(known)} of its lines an agent's"
    if share > EDITED_FROM or from_top:
        return "edited", f"{agent} of {len(known)} of its lines an agent's, the rest the user's"
    if agent:
        return "user", f"{len(known) - agent} of {len(known)} of its lines the user's"
    return "user", ("by the repository's history, every line the user's" if known else
                    "no agent's edit of it in any conversation")


# -- the sources --------------------------------------------------------------------------------------------------
def document_candidates(projects: Sequence[Dict[str, Any]], *, config: Any, never: Sequence[Any],
                        allowed: Optional[Callable[[Path], bool]] = None,
                        wanted: Callable[[str, float], bool]) -> List[Tuple[Dict[str, Any], Path, os.stat_result]]:
    """THE DOCUMENTS IN THE PROJECTS' FOLDERS that may be new to the library - `wanted(key, mtime)` says whether one
    is (not kept, not removed, not looked at as it is now) - newest first: (its project, its path, its stat)."""
    from .documents import documents
    since = datetime.now(timezone.utc).timestamp() - FIRST_DAYS * 86400
    out: List[Tuple[Dict[str, Any], Path, os.stat_result]] = []
    seen: Set[str] = set()
    for project in projects:
        for _order, path, info, _suffix in documents(project.get("folders") or [], allowed=allowed, config=config,
                                                     never=never):
            key = "file:" + norm(path)
            if key in seen or info.st_mtime < since or info.st_size < LEAST_CHARS // 2:
                continue
            seen.add(key)
            if wanted(key, info.st_mtime):
                out.append((project, path, info))
    out.sort(key=lambda one: -one[2].st_mtime)
    return out


def document_candidate(project: Dict[str, Any], path: Path, info: os.stat_result,
                       sessions: Sequence[records.Session], handed: Set[str]) -> Tuple[Optional[Candidate], str]:
    """One document read and its author told: (the candidate, "") - or (None, why it is no example)."""
    from .documents import text_of
    from ..agent.work_stage.feedback import _sha
    text = text_of(path, path.suffix.lower())
    if len(text.strip()) < LEAST_CHARS:
        return None, "too little in it"
    try:
        sha = _sha(path)
    except OSError:
        return None, "it could not be read"
    tier, why = document_tier(path, text, sessions, handed, sha)
    if not tier:
        return None, why
    nameless = name_says_nothing(path.name)
    return Candidate(key="file:" + norm(path), kind="document", where=str(path), name=path.name,
                     first=first_lines(text, NAMELESS_CHARS if nameless else FIRST_CHARS), tier=tier, why=why,
                     at=_iso(info.st_mtime), project=str(project.get("id") or ""),
                     project_title=str(project.get("title") or ""), sha=sha, size=int(info.st_size),
                     mtime=float(info.st_mtime), extra={"nameless": nameless}), ""


def pair_candidates(root: Optional[Path], wanted: Callable[[str, float], bool]) -> List[Candidate]:
    """THE BEFORE/AFTER PAIRS of the user's edits of what the agent handed over (agent/work_stage/feedback.py
    `keep_pair`): each project folder's examples/<pair>/pair.json - "edited"."""
    from ..agent.work_stage.feedback import text_of
    out: List[Candidate] = []
    if root is None or not Path(root).is_dir():
        return out
    for pair in sorted(Path(root).glob("*/examples/*/pair.json")):
        folder = pair.parent
        key = "pair:" + norm(folder)
        try:
            said = json.loads(pair.read_text(encoding="utf-8"))
            mtime = pair.stat().st_mtime
        except (OSError, ValueError):
            continue
        if not isinstance(said, dict) or not wanted(key, mtime):
            continue
        after = folder / str(said.get("after") or "")
        text = text_of(after) if after.is_file() else ""
        name = Path(str(said.get("file") or after.name)).name
        out.append(Candidate(key=key, kind="pair", where=str(folder), name=name,
                             first=first_lines(text, NAMELESS_CHARS if name_says_nothing(name) else FIRST_CHARS),
                             tier="edited", why="the user edited what the agent handed over: the pair kept at the time",
                             at=str(said.get("edited_seen_at") or _iso(mtime)), project=str(said.get("project") or ""),
                             mtime=mtime, extra={"file": str(said.get("file") or ""),
                                                 "before": str(said.get("before") or ""),
                                                 "after": str(said.get("after") or "")}))
    out.sort(key=lambda one: one.at, reverse=True)
    return out


def _rows(db: Any, sql: str, params: Sequence[Any] = ()) -> List[Dict[str, Any]]:
    try:
        return [dict(row) for row in db.query(sql, tuple(params))]
    except Exception:                           # the store is not kept here
        return []


#: A SENT MESSAGE THAT IS AN AGENT'S DRAFT (the user, 2026-11-25: an agent draft the user sent is "approved", not
#: theirs): this much of it - in runs of DRAFT_RUN characters, spaces set aside - found in one draft the work stage
#: handed over.
DRAFT_SHARE, DRAFT_RUN = 0.6, 20


def from_a_draft(text: str, drafts: Sequence[str]) -> bool:
    """Whether a message the user sent is (most of) a draft the agent handed over - sent as it was, or nearly."""
    said = re.sub(r"\s+", "", str(text or "")).casefold()
    if len(said) < DRAFT_RUN or not drafts:
        return False
    runs = {said[at:at + DRAFT_RUN] for at in range(0, len(said) - DRAFT_RUN + 1, max(1, DRAFT_RUN // 2))}
    for draft in drafts:
        whole = re.sub(r"\s+", "", str(draft or "")).casefold()
        if whole and sum(1 for one in runs if one in whole) >= DRAFT_SHARE * len(runs):
            return True
    return False


def message_candidates(db: Any, wanted: Callable[[str, float], bool],
                       drafts: Sequence[str] = ()) -> List[Candidate]:
    """WHAT THE USER SENT, as their stores keep it - their WeChat messages, their words to contacts, what they sent
    on the Agents Society - newest first, each long enough to show how they write a thing. One that is an agent's
    draft the work stage handed over (`drafts`, their texts), sent as it was or nearly, is the agent's approved -
    not the user's own (the user, 2026-11-25)."""
    if db is None:
        return []
    since = _since()
    out: List[Candidate] = []

    def add(key: str, store: str, ident: str, name: str, text: str, at: str, tier: str, why: str) -> None:
        if len(" ".join(str(text or "").split())) < MESSAGE_LEAST or not wanted(key, 0.0):
            return
        if tier == "user" and from_a_draft(text, drafts):
            tier, why = "approved", "an agent's draft the user sent, as it was or nearly"
        out.append(Candidate(key=key, kind="message", where=f"{store} {ident}", name=name,
                             first=first_lines(text, FIRST_CHARS), tier=tier, why=why, at=str(at or ""), store=store,
                             ident=ident))

    for row in _rows(db, "SELECT m.id, m.text, COALESCE(m.message_time, m.first_seen_at) AS at, c.peer_name, c.kind "
                         "FROM listener_wechat_messages m JOIN listener_wechat_conversations c ON c.id = "
                         "m.conversation_id WHERE m.sender_role = 'self' AND length(m.text) >= ? AND "
                         "m.first_seen_at >= ? ORDER BY m.first_seen_at DESC LIMIT ?",
                     (MESSAGE_LEAST, since, ROWS_MOST)):
        where = "a WeChat group" if str(row.get("kind") or "") == "group" else "WeChat"
        add("wechat:" + str(row["id"]), "wechat", str(row["id"]),
            f"the user's message in {where}: {row.get('peer_name') or '?'}", str(row.get("text") or ""),
            str(row.get("at") or ""), "user", "sent by the user (WeChat, their own side of the chat)")
    for row in _rows(db, "SELECT w.id, w.at, w.channel, w.text, p.name FROM connection_writing w LEFT JOIN "
                         "connection_people p ON p.id = w.person_id WHERE w.created_at >= ? OR w.at >= ? "
                         "ORDER BY w.at DESC LIMIT ?", (since, since, ROWS_MOST)):
        add("writing:" + str(row["id"]), "contacts", str(row["id"]),
            f"the user's words to {row.get('name') or 'a contact'} ({row.get('channel') or 'a message'})",
            str(row.get("text") or ""), str(row.get("at") or ""), "user",
            "the user's own words to a contact, as their screen showed them")
    for row in _rows(db, "SELECT id, peer_name, subject, text, written_by, sent_at FROM society_messages WHERE "
                         "direction = 'out' AND status = 'sent' AND sent_by = 'user' AND sent_at >= ? "
                         "ORDER BY sent_at DESC LIMIT ?", (since, ROWS_MOST)):
        by_agent = str(row.get("written_by") or "") == "agent"
        add("society:" + str(row["id"]), "society", str(row["id"]),
            f"the user's message on the Agents Society to {row.get('peer_name') or 'another agent'}"
            + (f" - {row['subject']}" if row.get("subject") else ""), str(row.get("text") or ""),
            str(row.get("sent_at") or ""), "approved" if by_agent else "user",
            "the agent's draft, sent by the user as it was" if by_agent else "written and sent by the user")
    out.sort(key=lambda one: one.at, reverse=True)
    return out


def turn_candidates(projects: Sequence[Dict[str, Any]], sessions_in: Callable[[str], Sequence[records.Session]],
                    wanted: Callable[[str, float], bool], private: Callable[[str], bool]) -> List[Candidate]:
    """THE USER'S OWN WORDS TO A CODING AGENT in the projects' folders: a longer turn of prose of theirs - at most
    TURNS_A_CONVERSATION of a conversation, its longest - newest conversations first."""
    since = _since()
    out: List[Candidate] = []
    seen: Set[str] = set()
    for project in projects:
        for folder in project.get("folders") or []:
            for session in sessions_in(folder):
                if session.path in seen or session.by_program or (session.ended or "") < since \
                        or (session.cwd and private(session.cwd)):
                    continue
                seen.add(session.path)
                turns = [turn for turn in session.turns if turn.role == "user" and len(turn.text) >= TURN_LEAST
                         and looks_like_prose(turn.text)]
                turns.sort(key=lambda turn: len(turn.text), reverse=True)
                for turn in turns[:TURNS_A_CONVERSATION]:
                    key = f"turn:{norm(session.path)}#{turn.at}"
                    if not wanted(key, 0.0):
                        continue
                    agent = "Claude Code" if session.tool == "claude" else "Codex"
                    out.append(Candidate(key=key, kind="conversation", where=f"{session.path}#{turn.at}",
                                         name=f"the user's words to {agent} in {Path(session.cwd or folder).name}",
                                         first=first_lines(turn.text, FIRST_CHARS), tier="user",
                                         why=f"the user's own turn in a conversation with {agent}", at=turn.at,
                                         store="conversation", ident=turn.at, project=str(project.get("id") or ""),
                                         project_title=str(project.get("title") or ""),
                                         extra={"session": session.path}))
    out.sort(key=lambda one: one.at, reverse=True)
    return out


# -- what a store keeps, read back --------------------------------------------------------------------------------
def message_text(db: Any, store: str, ident: str) -> Optional[Dict[str, Any]]:
    """A message as its store keeps it now: {"text", "at", "to"} - None when it is gone."""
    if db is None:
        return None
    if store == "wechat":
        rows = _rows(db, "SELECT m.text, COALESCE(m.message_time, m.first_seen_at) AS at, c.peer_name AS too FROM "
                         "listener_wechat_messages m JOIN listener_wechat_conversations c ON c.id = m.conversation_id "
                         "WHERE m.id = ? AND m.sender_role = 'self'", (ident,))
    elif store == "contacts":
        rows = _rows(db, "SELECT w.text, w.at, COALESCE(p.name, '') AS too FROM connection_writing w LEFT JOIN "
                         "connection_people p ON p.id = w.person_id WHERE w.id = ?", (ident,))
    elif store == "society":
        rows = _rows(db, "SELECT text, sent_at AS at, peer_name AS too, subject FROM society_messages WHERE id = ? "
                         "AND direction = 'out' AND status = 'sent'", (ident,))
    else:
        return None
    if not rows:
        return None
    row = rows[0]
    return {"text": str(row.get("text") or ""), "at": str(row.get("at") or ""), "to": str(row.get("too") or ""),
            "subject": str(row.get("subject") or "")}


def turn_text(session_path: str, at: str) -> Optional[str]:
    """A conversation's turn of the user's, as its record keeps it now - None when it is gone."""
    session = records.read_session(session_path)
    if session is None:
        return None
    return next((turn.text for turn in session.turns if turn.role == "user" and turn.at == at), None)


def pointed_files(turns: Iterable[Dict[str, Any]]) -> List[Tuple[str, str]]:
    """FILES THE USER POINTED TO AS AN EXAMPLE in the main chat (the user, 2026-11-22, the redesign's section 13: the
    chat's summary adds examples to the library): (the path, the user's words) of each turn of theirs that names an
    example ("example", "like this", "范例", "参考" ...) and an absolute path that is a file on this computer."""
    words = re.compile(r"(?i)\bexamples?\b|\blike this\b|\bas a model\b|\btemplate\b|\breference\b|范例|例子|样例|"
                       r"参考|模板|照着|像这个")
    # A Mac's or Linux's other roots too - an external disk (/Volumes, /media, /mnt), the temporary folders (/var/folders,
    # /private, /tmp): the full run on a Mac (2026-11-24) pointed to a file under /var/folders and nothing was found.
    paths = re.compile(r"(?:[A-Za-z]:[\\/]|~[\\/]|/(?:Users|home|Volumes|media|mnt|private|var|tmp|opt|srv)/)"
                       r"[^\s\"'<>|*?，。；：]+")
    out: List[Tuple[str, str]] = []
    for turn in turns or []:
        if str(turn.get("role") or "") != "user":
            continue
        text = str(turn.get("content") or turn.get("text") or "")
        if not words.search(text):
            continue
        for found in paths.findall(text):
            try:
                candidate = Path(os.path.expanduser(found.rstrip(".,;:)]}"))).resolve()
                if candidate.is_file():
                    out.append((str(candidate), text[:400]))
            except (OSError, ValueError, RuntimeError):
                continue
    return out


__all__ = ["Candidate", "TIERS", "TIER_WORDS", "document_tier", "program_made", "document_candidates",
           "document_candidate", "pair_candidates", "message_candidates", "turn_candidates", "message_text",
           "turn_text", "pointed_files", "name_says_nothing", "first_lines", "looks_like_prose", "norm"]
