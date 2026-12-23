"""EVERY STEP'S md AND HISTORY DOC (the user, 2026-11-22: "所以每个步骤都有.md和对应的history doc").

A step - the work scheduler, the notification model, the Society checker, the judgment system's glance and the chats
the agent starts, work.md's work, each project, the main chat (`STEPS`) - keeps two things here:

- ITS md: the lasting, general rules. Every edit keeps the version before it, dated (`md_versions/`), with why it
  was changed (`md_log.jsonl`), so a change can be traced and undone (`restore_md`).
- ITS HISTORY DOC: the user's instructions to the step, raw and APPEND-ONLY - their own words, when, until when if
  it has an end, where it was said (`history.jsonl`). "history doc可以被sumamrize, 但是原内容都保存，可以搜索": a
  rolling structured summary (`summary.json` - standing instructions / temporary ones with their expiry /
  decisions made) is read with the latest entries (`context`); the raw is always kept and found by its words and
  its time (`search`).

"随机检查，既要检查.md也要检查history doc" (the user, 2026-11-22): so an entry is NEVER rewritten. It can only be
MARKED (`marks.jsonl`, append-only too) - hidden as a suspected injection, no longer in force, corrected by a later
entry, promoted to the md - its words kept as they were said; a mark made wrongly is lifted by another
("restored"), the first one kept.

Three levels (design 38): about one item -> that project's change log (not here); a step's temporary or one-off
instruction -> the step's history doc; a general lasting rule -> the step's md. Precedence: the item's word > the
step's unexpired history > the md > the model's own (`PRECEDENCE`, said with every `context`). Instructions of one
kind said again and again are promoted to the md by the background summary (`repeated`, `promote`).

No model is called here: what summarises is the caller's (`fold`). Every file is written whole to a temporary file
beside it and moved into place (common/atomic.py), in UTF-8; nothing is written outside the step's own folder.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
import threading
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from .atomic import replace_atomically
from .words import words as words_of

log = logging.getLogger(__name__)


# -- the steps (the user, 2026-11-22: every step with an md has a history doc) ---------------------------------
@dataclass(frozen=True)
class Step:
    #: Its name in code and on disk; a step kept per item is named "<name>:<item>" ("project:<id>").
    name: str
    title: str
    #: What it is for, in a line - for the question agent and the main chat listing them.
    about: str
    #: Its md's file name.
    md: str
    #: One md and one history doc per item (each project), not one for the step.
    per_item: bool = False


STEPS: Tuple[Step, ...] = (
    # v4-light (the user, 2026-11-25: "每个步骤都有自己的md"): the work step keeps the scheduler's md - what the agent
    # takes on; "work" below is how work is done.
    Step("work_scheduler", "Work step",
         "After each look at the screen: which thing each new item is news of, and which work the agent takes on now, "
         "which waits, and which is the user's own.", "scheduler.md"),
    Step("notification_model", "Notification model",
         "Decides whether and when the user is told something, and what goes into the daily report.",
         "notification.md"),
    # (THE HEARTBEAT'S NOTIFICATIONS STEP, "heartbeat_notify" - its step deleted, the user, 2026-12-15: "step_notify的代码你也
    # 可以检查一下，应该也是不用的，可以删了"; its notify_step.md left on disk as it was, read and written by nothing.)
    # (THE HEARTBEAT'S STATE STEP HAS NO md (the user, 2026-12-17: "state_step 取消.md"): the reflection judges by the
    # states, so nothing it writes may change how they are written. From 2026-12-15 it had one, the reflection's alone.)
    Step("people", "People step",
         "Keeps the user's contacts from the people the screen showed: who each is, how they stand to the user.",
         "people.md"),
    Step("hanging", "Waiting check",
         "Looks at the things waiting on someone with no news for long: wait on, remind the user, draft a follow-up, "
         "or ask them.", "hanging.md"),
    Step("society_checker", "Society loop",
         "Every four hours: reads the letters that came on the Agents Society and what each means for the user's "
         "things.", "society.md"),
    # THE MINUTE'S GLANCE, ONE md (the user, 2026-12-15: "小模型那个.md是告诉他什么时候要trigger (然后reflection可以改)"): when
    # the small model gives a heads-up, warns of a scam or calls the large model to start a chat - in the place of the
    # heads-up's, the scam check's and (of when) the agent chat's mds (migrations/m0019_chat_notes.py).
    Step("glance", "When to speak up",
         "The minute's glance at the screen: when to give the user a heads-up, when to warn of a scam, and when to "
         "start a chat with them - and how a heads-up and a warning are worded.", "glance.md"),
    # THE CONNECTIONS STEP'S OWN (the user, 2026-12-04: "connections.md想记的是如何group人"): how the contacts' labels,
    # organisations, knows and tags are grouped - read and written by that daily step (heartbeat/connections/round.py).
    Step("connections", "Connections step",
         "Once a day: groups the contacts' labels, organisations, what they know and their tags, each written one way "
         "or filed under a category.", "connections.md"),
    # ASKING PEOPLE (the user, 2026-12-04: "问人的规则另起 asking.md"): whom to ask what, how, what not to bother whom
    # with - given with the first find_people (agent/people_ask.py), written by the work or chat that asked as it
    # learns, and by the chat. What passed with one person stays on that person (note_with_person).
    Step("asking", "Asking people",
         "Whom to ask what, how to ask, and what not to bother whom with - given when the agent looks for someone to "
         "ask.", "asking.md"),
    Step("work", "Work", "How work is done for the user - what every work session reads (work.md).", "work.md"),
    Step("project", "Project", "One work project's own rules and the user's instructions about it.",
         "project.md", per_item=True),
    Step("main_chat", "Main chat", "The main chat with the user: how they want it to answer and to act.",
         "chat.md"),
    # THE INSTRUCTION CHAT'S OWN NOTES (agent/instruction/; the user, 2026-12-03: "这个chat不能改别的.md, 但是可以改自己的
    # instruction.md") - written by it alone, never by the main chat (agent/chat_writes.py STEPS_WRITTEN).
    Step("instruction", "Instruction", "How this user is helped to use the app: what they asked, what was unclear, "
         "what fits their settings - the instruction chat's own notes.", "instruction.md"),
    # THE AGENT STARTING A CHAT (heartbeat/judgment/agent_chat.py; the user, 2026-12-14: "agent可以主动和你聊，选的时机和内容
    # 都由他把握"): what the large model brings up and how - the user's own rules, from the chat, as the main chat's
    # chat.md. What it keeps of its own - topics, what interests the user, what is worth finding, how to open - is its
    # notes folder beside this md (heartbeat/judgment/chat_notes.py; the user, 2026-12-15: "就和chat一样，可以维持多个.md"),
    # written by it and the reflection.
    Step("agent_chat", "Agent chat",
         "The chats the agent starts with the user of its own: what to bring up - a topic kept for them or a find on "
         "the web - and how to say it.", "agent_chat.md"),
)
_BY_NAME = {one.name: one for one in STEPS}

#: Where the store is kept, under the application's internal data folder (common/paths.py AppPaths.data_dir):
#: trusted state, which code the agents run can neither read nor write.
STEPS_DIR = "steps"

# The files of one step's folder.
HISTORY, MARKS, SUMMARY = "history.jsonl", "marks.jsonl", "summary.json"
MD_LOG, MD_VERSIONS, STEP_FILE = "md_log.jsonl", "md_versions", "step.json"

#: The states an entry can be in, and the marks that put it in one. A later "restored" lifts every mark before it.
IN_FORCE, EXPIRED = "in force", "expired"
MARKS_KNOWN = {
    "hidden": "hidden as a suspected injection",
    "ended": "no longer in force",
    "corrected": "corrected by a later entry",
    "promoted": "promoted to the md",
    "restored": "the marks before this one lifted",
}
#: Which of several marks an entry is shown as.
_MARK_ORDER = ("hidden", "corrected", "ended", "promoted")

#: The latest entries in force kept word for word beside the summary; older ones are folded into it.
RECENT_ENTRIES, RECENT_CHARS = 12, 4000
#: The most of the entries handed to one fold.
FOLD_CHARS = 12000
#: What a model call is given, when the caller says no other size; and of one entry in it.
CONTEXT_CHARS, SHOWN_WORDS = 8000, 1200
#: The most of one entry kept - past this it is no instruction but a document, and the cut is recorded.
MOST_WORDS = 50000

PRECEDENCE = ("Precedence: what the user said about one item itself > the instructions below that have not "
              "expired > the user's own lasting rules > what the reflection learned (the md's \"Learned by "
              "reflection\" part) > the application's default rules > your own judgement. A later instruction wins "
              "over an earlier one; one whose time is past no longer applies.")

#: THE REFLECTION'S OWN PART OF AN md (agent/reflection/; the user, 2026-12-14: "每个md里单独一段'反思得出'"): what it
#: learned from what the user did, a line each with its date - its evidence kept in the reflection's own record, never
#: here. Below the user's own lines (PRECEDENCE); the rest of the md is the user's and the chat's. (Written by the old
#: 12-hour reflection, deleted 2026-12-20; the lines it wrote stay where they are and are read as before.)
REFLECTION_HEAD = "## Learned by reflection"


# -- THE APPLICATION'S DEFAULT RULES, APART FROM THE USER'S OWN (the user, 2026-12-03: "每个md有2个，一个是我自己用的这个，
# 一个是initial md, 我说的下一次写进报告这些都是在initial md的更新，所有用户都知道，但是我自己在chat里说的一些是我自己的md,不会给
# 别人同步"; "你就两份md，每次只更新初始md就行") ------------------------------------------------------------------------
# A step's defaults are a file of the application (resources/step_rules/<its md's name>), the same for every user, written
# by its developer and changed only with a new version - read as it is each time, never copied into the user's md. The
# user's own md (in their data) is MANAGED BY THE AGENT (the user, 2026-12-04: "md由agent管理 ... agent觉得重要就行"):
# what the user said (the chat), what their reactions show (learning) and what the step itself found worth keeping
# (`own_edits`) - never the defaults. Both are given to each call; the md wins where they differ (PRECEDENCE).
DEFAULTS_DIR = ("resources", "step_rules")


def default_rules(md_name: str) -> str:
    """The application's default rules for a step's md - "" when it has none. Its developer's note at the top (an
    HTML comment) is not given."""
    from .paths import resource_path
    try:
        text = resource_path(*DEFAULTS_DIR, str(md_name)).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return re.sub(r"^\s*<!--.*?-->\s*", "", text, count=1, flags=re.S).strip()
SUMMARY_HEADINGS = ("Standing instructions", "Temporary instructions (with their expiry)", "Decisions made")

_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)), *(f"LPT{n}" for n in range(1, 10))}


def step_of(name: Any) -> Optional[Step]:
    """The step `name` is - a known step's name, or "<name>:<item>" for one kept per item - else None."""
    base, sep, item = str(name or "").strip().partition(":")
    step = _BY_NAME.get(base.strip())
    if step is None or step.per_item != bool(sep and item.strip()):
        return None
    return step


def _canonical(name: Any) -> str:
    base, _, item = str(name or "").strip().partition(":")
    return f"{base.strip()}:{item.strip()}" if item.strip() else base.strip()


def item_folder(item: str) -> str:
    """An item's folder name: its id when that is a plain, lower-case file name, else a cleaned one with a short
    hash of the id - so two ids never share a folder, a case-blind file system included."""
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "-", item).strip(".-").lower()[:60]
    if not cleaned or cleaned != item or cleaned.split(".")[0].upper() in _RESERVED:
        cleaned = f"{cleaned or 'item'}-{hashlib.sha1(item.encode('utf-8')).hexdigest()[:8]}"
    return cleaned


def folder_of(name: str, root: Any) -> Path:
    """Where a step's files are kept under the store's `root`: <root>/<step>, or <root>/<step>/<item>."""
    step = step_of(name)
    if step is None:
        raise ValueError(f"not a known step: {name!r}")
    if step.per_item:
        return Path(root) / step.name / item_folder(_canonical(name).partition(":")[2])
    return Path(root) / step.name


def steps_root(data_dir: Any) -> Path:
    """The store's root in the application's internal data folder (AppPaths.data_dir)."""
    return Path(data_dir) / STEPS_DIR


def known_steps(root: Any = None) -> List[Dict[str, Any]]:
    """Every known step - what it is called and for - for the question agent and the main chat to list. With the
    store's `root`: whether each has anything kept yet, and for a step kept per item, the items that have."""
    kept = {one.name: one for one in kept_notes(root)} if root is not None else {}
    out = []
    for step in STEPS:
        row: Dict[str, Any] = {"name": step.name, "title": step.title, "about": step.about, "md": step.md,
                               "per_item": step.per_item}
        if root is not None:
            if step.per_item:
                row["items"] = sorted(name.partition(":")[2] for name in kept
                                      if name.partition(":")[0] == step.name)
            else:
                row["kept"] = step.name in kept
        out.append(row)
    return out


def kept_notes(root: Any) -> List["StepNotes"]:
    """A StepNotes for every step with anything kept under `root` - each project's too."""
    base = Path(root)
    found: List[StepNotes] = []
    for step in STEPS:
        if not step.per_item:
            if (base / step.name / STEP_FILE).is_file():
                found.append(StepNotes(step.name, base))
            continue
        try:
            folders = sorted(one for one in (base / step.name).iterdir() if one.is_dir())
        except OSError:
            continue
        for folder in folders:
            try:
                name = str(json.loads((folder / STEP_FILE).read_text(encoding="utf-8")).get("step") or "")
            except (OSError, ValueError, AttributeError):
                continue
            if step_of(name) is step and folder_of(name, base) == folder:
                found.append(StepNotes(name, base))
    return found


# -- files: written whole and moved into place ------------------------------------------------------------------
_LOCKS: Dict[str, Tuple[Any, Any]] = {}
_LOCKS_LOCK = threading.Lock()


def _locks_for(folder: Path) -> Tuple[Any, Any]:
    """One lock for a folder's files and one for its fold, shared by every StepNotes of that folder."""
    key = os.path.normcase(os.path.abspath(str(folder)))
    with _LOCKS_LOCK:
        if key not in _LOCKS:
            _LOCKS[key] = (threading.RLock(), threading.Lock())
        return _LOCKS[key]


def _write(path: Path, data: bytes) -> None:
    """`data` as the whole of `path`: a crash midway leaves the file as it was, never half of the new one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        replace_atomically(Path(temporary), path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def _append_line(path: Path, record: Dict[str, Any]) -> None:
    """One more line at the end - every byte before it kept as it was."""
    try:
        before = path.read_bytes()
    except FileNotFoundError:
        before = b""
    if before and not before.endswith(b"\n"):
        before += b"\n"
    _write(path, before + (json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8"))


def _read_lines(path: Path) -> List[Dict[str, Any]]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return []
    out = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            one = json.loads(line)
        except ValueError:
            log.warning("%s line %d is not a record; left as it is and passed over", path, number)
            continue
        if isinstance(one, dict):
            out.append(one)
    return out


# -- times: kept in UTC, shown in the user's own (common/local_times.py) -----------------------------------------
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _utc(value: Any) -> Optional[datetime]:
    """A time given as a datetime or ISO text, in UTC; one without a zone is taken as the computer's own."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        moment = value
    else:
        try:
            moment = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        except ValueError:
            raise ValueError(f"not a time: {value!r}") from None
    return moment.astimezone(timezone.utc)


def _iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def _shown_time(value: Any) -> str:
    try:
        moment = _utc(value)
    except ValueError:
        return str(value)
    return moment.astimezone().isoformat(timespec="minutes") if moment else ""


# -- what a summariser is told (the callers make the call) ------------------------------------------------------
def summary_guide(step_name: str) -> str:
    """The instruction a summariser of this step's history doc is given (the system text of the caller's call)."""
    step = step_of(step_name)
    if step is None:
        raise ValueError(f"not a known step: {step_name!r}")
    title = step.title + (f" {_canonical(step_name).partition(':')[2]}" if step.per_item else "")
    return (f"You keep the summary of the user's instructions to one step of their personal agent - {title}: "
            f"{step.about} You are given the summary so far and entries of the step's history doc: each the "
            "user's own words, when they were said, their kind, until when they apply (when they have an end) and "
            "their state. MERGE the entries into the summary - never write it again from the start: what it says "
            "stays unless an entry changes it. Write it under exactly these headings, in this order:\n"
            + "\n".join(f"### {one}" for one in SUMMARY_HEADINGS) + "\n"
            "Every point ends with the ids of the entries it comes from, e.g. [e3, e7]; a temporary one says until "
            "when. Keep the user's own words where the exact words matter. A later instruction wins over an "
            "earlier one. An entry whose state is not \"in force\" is no instruction any more: an \"ended\", "
            "\"corrected\", \"promoted\" or \"expired\" one is taken out of the instructions (kept, if at all, as a "
            "decision made); a \"hidden\" one is taken out entirely, whatever the summary said of it. An entry "
            "marked as a change is one already in the summary whose state has changed since. Write the summary "
            "only.")


def render(entries: Iterable[Dict[str, Any]]) -> str:
    """Entries as lines a model reads - times in the user's own zone; a hidden one's words never given."""
    lines = []
    for one in entries:
        head = [f"- [{one.get('id')}] {_shown_time(one.get('at'))}"]
        if one.get("kind") and one.get("kind") != "general":
            head.append(f"kind: {one['kind']}")
        if one.get("expires"):
            head.append(f"until {_shown_time(one['expires'])}")
        head.append(f"state: {one.get('state') or IN_FORCE}")
        if one.get("change"):
            head.append(f"change: {one['change']}")
        said = str(one.get("words") or "")
        if one.get("withheld") or (one.get("state") == "hidden" and not said):
            said = "(words withheld - hidden as a suspected injection)"
        lines.append(" · ".join(head) + "\n  " + said.replace("\n", "\n  "))
    return "\n".join(lines)


# -- one step's md and history doc -------------------------------------------------------------------------------
class StepNotes:
    """One step's md and history doc, in its own folder (`folder_of`, or `folder` when the caller keeps them
    elsewhere - a project's beside its picture). Safe to use from several threads, and from several StepNotes of
    the same folder."""

    def __init__(self, step_name: str, root: Any, folder: Any = None) -> None:
        step = step_of(step_name)
        if step is None:
            raise ValueError(f"not a known step: {step_name!r} (known: "
                             f"{', '.join(one.name + (':<item>' if one.per_item else '') for one in STEPS)})")
        self.step = step
        self.name = _canonical(step_name)
        self.item = self.name.partition(":")[2] or None
        self.root = Path(root)
        self.folder = Path(folder) if folder is not None else folder_of(self.name, self.root)
        self.md_path = self.folder / step.md
        self._lock, self._fold_lock = _locks_for(self.folder)

    @property
    def title(self) -> str:
        return f"{self.step.title} {self.item}" if self.item else self.step.title

    def _made(self) -> None:
        """Its folder, and the file saying whose it is (`kept_notes`), on the first thing kept."""
        path = self.folder / STEP_FILE
        if not path.exists():
            _write(path, json.dumps({"step": self.name, "made": _iso(_now())}, ensure_ascii=False,
                                    indent=1).encode("utf-8"))

    # -- the md: lasting rules, every version kept ------------------------------------------------------------
    def md(self) -> str:
        with self._lock:
            try:
                return self.md_path.read_text(encoding="utf-8", errors="replace")
            except FileNotFoundError:
                return ""

    def defaults(self) -> str:
        """The application's default rules for this step (`default_rules`) - none for a step kept per item."""
        return "" if self.item else default_rules(self.step.md)

    def write_md(self, text: str, why: str, now: Any = None) -> Dict[str, Any]:
        """The md written whole as `text`, the version before it kept in md_versions/ (dated by when it was
        written) and the change logged
        with `why` (needed: a change no one can say the reason of cannot be checked). The same text again changes
        nothing. {"changed", "kept": the earlier version's file name (None for the first), "at"}."""
        text = str(text or "")
        why = " ".join(str(why or "").split())
        if not why:
            raise ValueError("an md change needs its why")
        moment = _utc(now) or _now()
        with self._lock:
            exists = self.md_path.exists()
            before = self.md()
            if exists and text == before:
                return {"changed": False, "kept": None, "at": None}
            self._made()
            kept = None
            if exists:
                kept = self._version_name()
                _write(self.folder / MD_VERSIONS / kept, before.encode("utf-8"))
            _write(self.md_path, text.encode("utf-8"))
            row = {"at": _iso(moment), "why": why, "kept": kept, "chars": len(text), "chars_before": len(before)}
            _append_line(self.folder / MD_LOG, row)
        log.info("%s: %s written (%s)", self.name, self.step.md, why)
        return {"changed": True, "kept": kept, "at": row["at"]}

    def _version_name(self) -> str:
        """The kept copy's name: the md's, dated by when that version was written (the last change logged)."""
        made: Optional[datetime] = None
        rows = _read_lines(self.folder / MD_LOG)
        try:
            made = _utc(rows[-1].get("at")) if rows else None
        except ValueError:
            made = None
        if made is None:
            made = datetime.fromtimestamp(self.md_path.stat().st_mtime, timezone.utc)
        stem = Path(self.step.md).stem
        base = f"{stem}.{made:%Y%m%dT%H%M%S.%f}Z"
        name, count = f"{base}.md", 1
        while (self.folder / MD_VERSIONS / name).exists():
            count += 1
            name = f"{base}-{count}.md"
        return name

    def md_history(self) -> List[Dict[str, Any]]:
        """Every md change, oldest first: when, why, the version it replaced (its file in md_versions/)."""
        with self._lock:
            return _read_lines(self.folder / MD_LOG)

    def md_version(self, kept: str) -> Optional[str]:
        """An earlier version of the md, by its file name in md_versions/ - None when there is none such."""
        name = str(kept or "")
        if not name or Path(name).name != name or name.startswith("."):
            return None
        with self._lock:
            try:
                return (self.folder / MD_VERSIONS / name).read_text(encoding="utf-8", errors="replace")
            except OSError:
                return None

    def restore_md(self, kept: str, why: str, now: Any = None) -> Dict[str, Any]:
        """An earlier version made the md again - the one it replaces kept, as with any change."""
        with self._lock:
            text = self.md_version(kept)
            if text is None:
                raise ValueError(f"no earlier md version {kept!r}")
            return self.write_md(text, f"back to {kept}: {why}", now)

    # -- the history doc: the user's words, append-only --------------------------------------------------------
    def append(self, words: str, kind: str = "general", expires: Any = None, source: Any = None,
               at: Any = None, corrects: Optional[str] = None) -> str:
        """One instruction of the user's to this step, kept as said. `kind` groups instructions of one sort (the
        background summary promotes one said again and again); `expires` is when a temporary one ends; `source`
        where it was said ({"conversation": ..., "message": ...}, or a line); `at` when, if not now; `corrects`
        the id of an entry this one corrects, marked so at once. Returns the new entry's id."""
        said = str(words or "")
        if not said.strip():
            raise ValueError("an entry needs the user's words")
        record: Dict[str, Any] = {"at": _iso(_utc(at) or _now()), "words": said[:MOST_WORDS],
                                  "kind": _kind(kind), "expires": None, "source": _source(source),
                                  "step": self.name}
        until = _utc(expires)
        if until is not None:
            record["expires"] = _iso(until)
        if len(said) > MOST_WORDS:
            record["cut_from"] = len(said)
        with self._lock:
            rows = self._rows()
            if corrects is not None and corrects not in {one["id"] for one in rows}:
                raise ValueError(f"no entry {corrects!r} to correct")
            seq = max((one["seq"] for one in rows), default=0) + 1
            record.update(seq=seq, id=f"e{seq}")
            self._made()
            _append_line(self.folder / HISTORY, record)
            if corrects is not None:
                self._mark(corrects, "corrected", f"corrected by {record['id']}", record["id"], record["at"])
        return record["id"]

    def _rows(self) -> List[Dict[str, Any]]:
        out = []
        for one in _read_lines(self.folder / HISTORY):
            if isinstance(one.get("seq"), int) and isinstance(one.get("id"), str) and isinstance(one.get("words"), str):
                out.append(one)
        return sorted(out, key=lambda one: one["seq"])

    def _marks(self) -> List[Dict[str, Any]]:
        return [one for one in _read_lines(self.folder / MARKS)
                if isinstance(one.get("entry"), str) and one.get("how") in MARKS_KNOWN]

    @staticmethod
    def _state(row: Dict[str, Any], marks: List[Dict[str, Any]], now: datetime) -> str:
        lifted = max((at for at, one in enumerate(marks) if one["how"] == "restored"), default=-1)
        standing = {one["how"] for one in marks[lifted + 1:]}
        for how in _MARK_ORDER:
            if how in standing:
                return how
        until = row.get("expires")
        try:
            if until and _utc(until) <= now:
                return EXPIRED
        except ValueError:
            pass
        return IN_FORCE

    def _views(self, now: datetime, show_hidden: bool) -> List[Dict[str, Any]]:
        """Every entry as it is now - its marks and state beside its words - in the order they were kept."""
        marks: Dict[str, List[Dict[str, Any]]] = {}
        for one in self._marks():
            marks.setdefault(one["entry"], []).append(one)
        out = []
        for row in self._rows():
            view = dict(row)
            view["marks"] = [dict(one) for one in marks.get(row["id"], [])]
            view["state"] = self._state(row, view["marks"], now)
            if view["state"] == "hidden" and not show_hidden:
                view["words"], view["withheld"] = "", True
            out.append(view)
        return out

    def entry(self, entry_id: str, now: Any = None, show_hidden: bool = False) -> Optional[Dict[str, Any]]:
        moment = _utc(now) or _now()
        with self._lock:
            return next((one for one in self._views(moment, show_hidden) if one["id"] == entry_id), None)

    def entries(self, since: Any = None, until: Any = None, include_marked: bool = False, now: Any = None,
                show_hidden: bool = False) -> List[Dict[str, Any]]:
        """The entries said between `since` and `until` (both included), oldest first, each with its "marks" and
        "state". Marked ones only with `include_marked`; a hidden one's words only with `show_hidden` (the
        question agent's audit) - never to a model taking it as an instruction."""
        moment = _utc(now) or _now()
        start, end = _utc(since), _utc(until)
        with self._lock:
            views = self._views(moment, show_hidden)
        out = [one for one in views
               if (include_marked or one["state"] in (IN_FORCE, EXPIRED)) and _within(one, start, end)]
        return sorted(out, key=_order)

    def search(self, words: str, since: Any = None, until: Any = None, include_marked: bool = True,
               now: Any = None, limit: int = 50, show_hidden: bool = False) -> List[Dict[str, Any]]:
        """The entries holding every word of `words` (and of their kind), between `since` and `until`, newest
        first. Words in any language: Chinese and Japanese by pairs of characters (common/words.py), so "晚上"
        finds "这周晚上不要..." - and no words at all finds by time alone. Marked entries are found too - the raw
        is always kept and searchable - each saying its state; a hidden one's words withheld unless `show_hidden`."""
        asked = set(words_of(words))
        moment = _utc(now) or _now()
        start, end = _utc(since), _utc(until)
        with self._lock:
            views = self._views(moment, show_hidden=True)
        found = []
        for one in views:
            if not include_marked and one["state"] not in (IN_FORCE, EXPIRED):
                continue
            if not _within(one, start, end):
                continue
            if asked and not asked <= set(words_of(f"{one['words']} {one.get('kind') or ''}")):
                continue
            if one["state"] == "hidden" and not show_hidden:
                one["words"], one["withheld"] = "", True
            found.append(one)
        found.sort(key=_order, reverse=True)
        return found[:max(0, int(limit))]

    def mark(self, entry_id: str, how: str, why: str, by_entry: Optional[str] = None,
             now: Any = None) -> Dict[str, Any]:
        """An entry marked - never rewritten: "hidden" (a suspected injection), "ended" (no longer in force),
        "corrected" (by the later entry `by_entry`), "promoted" (to the md - `promote` does it with the md
        written), or "restored" (the marks before lifted). The mark is kept with its why; the entry's words stay
        as they were said. Returns the mark."""
        if how not in MARKS_KNOWN:
            raise ValueError(f"not a mark: {how!r} (marks: {', '.join(MARKS_KNOWN)})")
        why = " ".join(str(why or "").split())
        if not why:
            raise ValueError("a mark needs its why")
        with self._lock:
            return self._mark(entry_id, how, why, by_entry, _iso(_utc(now) or _now()))

    def _mark(self, entry_id: str, how: str, why: str, by_entry: Optional[str], at: str,
              extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        ids = {one["id"] for one in self._rows()}
        if entry_id not in ids:
            raise ValueError(f"no entry {entry_id!r}")
        if how == "corrected" and (not by_entry or by_entry not in ids or by_entry == entry_id):
            raise ValueError("a correction names the later entry that corrects it")
        marks = self._marks()
        if how == "restored" and not any(one["entry"] == entry_id for one in marks):
            raise ValueError(f"{entry_id} has no mark to lift")
        record: Dict[str, Any] = {"id": f"m{len(marks) + 1}", "entry": entry_id, "how": how, "why": why, "at": at}
        if by_entry:
            record["by_entry"] = by_entry
        record.update(extra or {})
        self._made()
        _append_line(self.folder / MARKS, record)
        log.info("%s: %s %s (%s)", self.name, entry_id, MARKS_KNOWN[how], why)
        return record

    def in_force(self, now: Any = None) -> List[Dict[str, Any]]:
        """The instructions that hold now - not past their time, not marked - oldest first, so the last says the
        latest word."""
        moment = _utc(now) or _now()
        with self._lock:
            return sorted((one for one in self._views(moment, False) if one["state"] == IN_FORCE), key=_order)

    # -- promotion: repeated instructions become the md's (item 7b's background summary uses these) -------------
    def by_kind(self, now: Any = None) -> Dict[str, List[Dict[str, Any]]]:
        """The unmarked entries - in force or past their time - by kind, oldest first."""
        out: Dict[str, List[Dict[str, Any]]] = {}
        for one in self.entries(now=now):
            out.setdefault(one["kind"], []).append(one)
        return out

    def repeated(self, least: int = 2, now: Any = None) -> Dict[str, List[Dict[str, Any]]]:
        """The kinds said at least `least` times, unmarked - a temporary instruction given again week after week
        counts, past its time or not: those the background summary may promote to the md."""
        return {kind: found for kind, found in self.by_kind(now).items() if len(found) >= least}

    def promote(self, entry_ids: Iterable[str], md_text: str, why: str, now: Any = None) -> Dict[str, Any]:
        """The md written as `md_text` (the earlier version kept) and each of `entry_ids` marked "promoted to the
        md" - together, or nothing when one of them is not there or is hidden (a suspected injection never
        becomes a rule). {"md": write_md's answer, "marked": the marks}."""
        ids = list(dict.fromkeys(str(one) for one in entry_ids))
        if not ids:
            raise ValueError("promote names the entries it promotes")
        moment = _utc(now) or _now()
        with self._lock:
            views = {one["id"]: one for one in self._views(moment, True)}
            for ident in ids:
                if ident not in views:
                    raise ValueError(f"no entry {ident!r}")
                if views[ident]["state"] == "hidden":
                    raise ValueError(f"{ident} is hidden as a suspected injection and is never promoted")
            written = self.write_md(md_text, why, moment)
            extra = {"md_at": written["at"]} if written["changed"] else {}
            marked = [self._mark(ident, "promoted", " ".join(str(why).split()), None, _iso(moment), extra)
                      for ident in ids]
        return {"md": written, "marked": marked}

    # -- the rolling summary ------------------------------------------------------------------------------------
    def summary_state(self) -> Dict[str, Any]:
        """{"summary", "through_seq": the last entry it reaches, "marks_through": the marks it has seen, "at",
        "folds"} - all empty while there is none."""
        empty = {"summary": "", "through_seq": 0, "marks_through": 0, "at": None, "folds": 0}
        with self._lock:
            try:
                kept = json.loads((self.folder / SUMMARY).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return empty
        if not isinstance(kept, dict):
            return empty
        out = dict(empty)
        out.update({key: kept[key] for key in empty if key in kept})
        out["summary"] = str(out["summary"] or "")
        for key in ("through_seq", "marks_through", "folds"):
            out[key] = out[key] if isinstance(out[key], int) else 0
        return out

    def summary(self) -> str:
        return self.summary_state()["summary"]

    def _plan(self, now: datetime) -> Dict[str, Any]:
        """Where things stand for a fold and for what is shown: the entries after the summary, the newest in force
        that stay word for word, those pushed past them, and the changes to entries the summary holds."""
        kept = self.summary_state()
        views = self._views(now, show_hidden=True)
        through = kept["through_seq"]
        after = [one for one in views if one["seq"] > through]
        live = [one for one in after if one["state"] == IN_FORCE]
        shown: List[Dict[str, Any]] = []
        size = 0
        for one in reversed(live):
            cost = _cost(one)
            if shown and (len(shown) >= RECENT_ENTRIES or size + cost > RECENT_CHARS):
                break
            shown.append(one)
            size += cost
        start = min(one["seq"] for one in shown) if shown else (after[-1]["seq"] + 1 if after else through + 1)
        past = [one for one in after if one["seq"] < start]
        # What changed of the entries the summary already holds: marked since it was made, or past their time.
        held = {one["id"]: one for one in views if one["seq"] <= through}
        marks = self._marks()
        changes: Dict[str, Dict[str, Any]] = {}
        for one in marks[kept["marks_through"]:]:
            if one["entry"] in held:
                changes[one["entry"]] = dict(held[one["entry"]], change=one["how"])
        marked = bool(changes)
        since = None
        try:
            since = _utc(kept["at"])
        except ValueError:
            pass
        for ident, one in held.items():
            if ident not in changes and one["state"] == EXPIRED and since is not None and _utc(one["expires"]) > since:
                changes[ident] = dict(one, change="expired")
        return {"summary": kept["summary"], "kept": kept, "through": through, "after": after, "past": past,
                "start": start, "changes": sorted(changes.values(), key=lambda one: one["seq"]),
                "marks": len(marks),
                "due": marked or any(one["state"] == IN_FORCE for one in past)}

    @staticmethod
    def _batch(plan: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], int, List[Dict[str, Any]]]:
        """The entries a fold takes in (at most FOLD_CHARS of them), the last it reaches, the changes it is told."""
        given: List[Dict[str, Any]] = []
        reach, size, cut = plan["through"], 0, False
        for one in plan["past"]:
            if one["state"] != "hidden":
                cost = _cost(one)
                if given and size + cost > FOLD_CHARS:
                    cut = True
                    break
                given.append(_given(one))
                size += cost
            reach = one["seq"]
        if not cut:
            reach = plan["start"] - 1
        return given, reach, [_given(one, one["change"]) for one in plan["changes"]]

    def fold_batch(self, now: Any = None) -> Dict[str, Any]:
        """WHAT A FOLD NOW WOULD TAKE IN, without making it (the background summary's session reads it, then writes
        the summary with `fold`): {"due", "summary": the summary so far, "entries": the entries and changes}."""
        with self._lock:
            plan = self._plan(_utc(now) or _now())
        if not plan["due"]:
            return {"due": False, "summary": plan["summary"], "entries": []}
        given, _reach, changes = self._batch(plan)
        return {"due": True, "summary": plan["summary"], "entries": given + changes}

    def fold_due(self, now: Any = None) -> bool:
        """Whether instructions in force have been pushed past what is shown word for word, or entries the summary
        holds have been marked since - then a fold is worth its call."""
        with self._lock:
            return self._plan(_utc(now) or _now())["due"]

    def fold(self, summarise: Callable[[str, List[Dict[str, Any]]], Any], now: Any = None) -> Dict[str, Any]:
        """THE ENTRIES NEWLY PUSHED PAST WHAT IS SHOWN, MERGED INTO THE SUMMARY - when due (`fold_due`), else
        nothing is asked. As the main chat's (agent/core/agent_core.py fold): `summarise(prior_summary, entries)`
        is the caller's model merge - the summary so far and ONLY those entries (at most FOLD_CHARS of them, each
        with its state), with the entries the summary holds whose state has changed since (marked "change"; a
        hidden one without its words), never the whole history. It returns the new summary - text, or (text, why
        it has none). An answer that is empty with a why is asked once more of the first half; one that fails
        keeps the old summary as it was, and the next fold tries again - nothing is ever dropped from the raw.

        {"summary": the summary now, "through": the last entry it reaches, "folded": entries taken in now,
        "changes": changes given, "failed": why a fold due did not happen ("" when it did or none was due)}."""
        moment = _utc(now) or _now()
        with self._fold_lock:
            with self._lock:
                plan = self._plan(moment)
            prior, through = plan["summary"], plan["through"]
            if not plan["due"]:
                return {"summary": prior, "through": through, "folded": 0, "changes": 0, "failed": ""}
            given, reach, changes = self._batch(plan)
            summary, why, again = _ask(summarise, prior, given + changes)
            if not summary and why and again and len(given) >= 2:
                # Asked again with less (agent_core fold, the user 2026-11-07): the first half, the rest later.
                half = given[:len(given) // 2]
                summary, why, again = _ask(summarise, prior, half + changes)
                if summary:
                    given, reach = half, half[-1]["seq"]
            if not summary:
                log.warning("%s: the history doc could not be summarised (%s); the old summary is kept",
                            self.name, why or "no answer")
                return {"summary": prior, "through": through, "folded": 0, "changes": 0,
                        "failed": why or "no answer"}
            record = {"summary": summary, "through_seq": reach, "marks_through": plan["marks"],
                      "at": _iso(moment), "folds": plan["kept"]["folds"] + 1, "step": self.name}
            with self._lock:
                self._made()
                _write(self.folder / SUMMARY, json.dumps(record, ensure_ascii=False, indent=1).encode("utf-8"))
        return {"summary": summary, "through": reach, "folded": len(given), "changes": len(changes), "failed": ""}

    # -- what a model call is given ----------------------------------------------------------------------------
    def context(self, now: Any = None, most_chars: int = CONTEXT_CHARS, clock: bool = True) -> str:
        """What a model call of this step is given, at most `most_chars` long: the md, the summary, then the
        latest instructions in force the summary does not hold yet (oldest first, so the last says the latest
        word) - with the precedence said. A part too long for its share is cut, and says so; of the
        instructions, the newest are kept. "" while nothing is kept. `clock` False: without the time now in its head - the
        same words all day, for a call that keeps them in its cached system text (heartbeat/judgment/look.py)."""
        moment = _utc(now) or _now()
        with self._lock:
            rules = self.md().strip()
            plan = self._plan(moment)
        defaults = self.defaults()
        summary = plan["summary"].strip()
        live = sorted((one for one in plan["after"] if one["state"] == IN_FORCE), key=_order)
        if not (defaults or rules or summary or live):
            return ""
        header = (f"[{self.title.upper()} - ITS LASTING RULES AND THE USER'S INSTRUCTIONS TO IT. "
                  f"{self.step.about}{f' Now: {_shown_time(moment)}.' if clock else ''}\n{PRECEDENCE}]")
        heads = ("## The application's default rules (the same for every user)",
                 f"## Lasting rules ({self.step.md}) - the user's own, over the defaults where they differ",
                 "## Earlier instructions, summarised", "## Latest instructions in force (oldest first)")
        lines = [_line(one) for one in live]
        bodies = (defaults, rules, summary, lines)
        sizes = [0 if not body else len(head) + 1 + (sum(len(one) + 1 for one in body) - 1
                                                    if isinstance(body, list) else len(body))
                 for head, body in zip(heads, bodies)]
        room = max(0, int(most_chars) - len(header) - 2 * sum(1 for one in sizes if one))
        blocks = []
        for head, body, share in zip(heads, bodies, _shares(sizes, room)):
            if not body:
                continue
            block = _fit_lines(head, body, share) if isinstance(body, list) else _fit_text(head, body, share)
            if block:
                blocks.append(block)
        out = "\n\n".join([header] + blocks)
        return out[:max(0, int(most_chars))]

    # -- for the question agent's audit ------------------------------------------------------------------------
    def snapshot(self, now: Any = None) -> Dict[str, Any]:
        """Everything kept, for an audit ("随机检查，既要检查.md也要检查history doc"): the md and its changes, the
        summary, every entry with its marks - hidden ones' words too."""
        moment = _utc(now) or _now()
        with self._lock:
            return {"step": self.name, "title": self.title, "about": self.step.about, "md_file": self.step.md,
                    "md": self.md(), "md_history": self.md_history(), "summary": self.summary_state(),
                    "entries": self._views(moment, show_hidden=True), "marks": self._marks()}


# -- helpers ------------------------------------------------------------------------------------------------------
def _kind(kind: Any) -> str:
    text = " ".join(str(kind or "").split()).lower()[:40]
    return text or "general"


def _source(source: Any) -> Dict[str, str]:
    if source is None or source == "":
        return {}
    if isinstance(source, dict):
        return {str(key)[:40]: str(value)[:300] for key, value in list(source.items())[:12] if value is not None}
    return {"from": str(source)[:300]}


def _order(one: Dict[str, Any]) -> Tuple[datetime, int]:
    try:
        moment = _utc(one.get("at")) or datetime.min.replace(tzinfo=timezone.utc)
    except ValueError:
        moment = datetime.min.replace(tzinfo=timezone.utc)
    return moment, int(one.get("seq") or 0)


def _within(one: Dict[str, Any], start: Optional[datetime], end: Optional[datetime]) -> bool:
    moment = _order(one)[0]
    return (start is None or moment >= start) and (end is None or moment <= end)


def _cost(one: Dict[str, Any]) -> int:
    return min(len(str(one.get("words") or "")), SHOWN_WORDS) + 60


def _given(one: Dict[str, Any], change: str = "") -> Dict[str, Any]:
    """An entry as a summariser is handed it - a hidden one without its words."""
    out = {key: one.get(key) for key in ("id", "seq", "at", "kind", "expires", "words", "state")}
    if one.get("state") == "hidden":
        out["words"], out["withheld"] = "", True
    if change:
        out["change"] = change
    return out


def _ask(summarise: Callable[..., Any], prior: str, entries: List[Dict[str, Any]]) -> Tuple[str, str, bool]:
    """(the new summary, why there is none, whether asking again with less may help)."""
    try:
        said = summarise(prior, entries)
    except Exception as exc:  # the caller's model: any failure keeps the old summary
        log.warning("the summariser failed: %s", exc, exc_info=True)
        return "", f"{type(exc).__name__}: {exc}", False
    why: Any = ""
    if isinstance(said, (tuple, list)):
        said, why = (list(said) + ["", ""])[:2]
    text = said.strip() if isinstance(said, str) else ""
    return text, str(why or ""), True


def _line(one: Dict[str, Any]) -> str:
    head = f"- [{one['id']}] {_shown_time(one['at'])}"
    if one.get("expires"):
        head += f", until {_shown_time(one['expires'])}"
    if one.get("kind") and one["kind"] != "general":
        head += f" ({one['kind']})"
    said = str(one.get("words") or "").strip()
    if len(said) > SHOWN_WORDS:
        said = said[:SHOWN_WORDS].rstrip() + " ... (cut here; the whole is kept)"
    return f"{head}: " + said.replace("\n", "\n  ")


def _shares(sizes: List[int], room: int) -> List[int]:
    """`room` shared among parts of `sizes`: each its fair part, what one does not need going to the others."""
    given = [0] * len(sizes)
    open_ = [at for at, size in enumerate(sizes) if size > 0]
    left = room
    while open_ and left > 0:
        each = left // len(open_)
        if each <= 0:
            break
        filled = []
        for at in open_:
            take = min(sizes[at] - given[at], each)
            given[at] += take
            left -= take
            if given[at] >= sizes[at]:
                filled.append(at)
        if not filled:
            break
        open_ = [at for at in open_ if at not in filled]
    return given


_CUT = "\n(cut here - the rest is kept and can be read whole)"


def _fit_text(head: str, body: str, share: int) -> str:
    whole = f"{head}\n{body}"
    if len(whole) <= share:
        return whole
    keep = share - len(head) - 1 - len(_CUT)
    return f"{head}\n{body[:keep].rstrip()}{_CUT}" if keep > 40 else ""


def _not_shown(count: int) -> str:
    return (f"({count} earlier instruction{'s' if count != 1 else ''} in force not shown here - all are kept and "
            "can be searched)")


def _fit_lines(head: str, lines: List[str], share: int) -> str:
    """The newest of `lines` that fit `share`, under `head`, saying how many earlier ones are not shown."""
    whole = head + "\n" + "\n".join(lines)
    if len(whole) <= share:
        return whole
    room = share - len(head) - 1 - len(_not_shown(max(2, len(lines)))) - 1
    kept: List[str] = []
    size = 0
    for one in reversed(lines):
        if size + len(one) + 1 > room:
            break
        kept.insert(0, one)
        size += len(one) + 1
    if not kept:
        return ""
    return head + "\n" + _not_shown(len(lines) - len(kept)) + "\n" + "\n".join(kept)


# -- A STEP'S OWN NOTE AT ITS END (the user, 2026-12-04: "agent觉得自己一个step结束之后有些要记的就做个总结（类似于是个
# session会话)" - light: a field of the answer the step gives anyway, never a call of its own) ----------------------
#: Said to a step that keeps its own md: the answer's "md_edits".
OWN_EDITS_RULE = """YOUR OWN md ("md_edits", optional): the md you were given with your notes is yours to keep. When \
this round taught you something worth knowing the next time - a way that worked or did not, a pattern in this user's \
things or people, a rule you followed that is not written yet - add it, or put right a line this round showed wrong: \
{"old": "<a passage of your md copied exactly, there once - or empty to add at its end>", "new": "<one or two short \
general lines, in English>", "why": "<what in this round showed it>"}. Never what this round's own items were, never \
what the md says already. Most rounds: none - "md_edits": []."""
#: An md this long is added to no more by its own step (put right, yes): learning and the chat keep it short.
OWN_MD_MOST = 8000


def own_edits(notes: Any, edits: Any, by: str) -> int:
    """A step's own `md_edits` (OWN_EDITS_RULE) written into its md - each `old` there exactly once replaced, or `new`
    added at its end; every change kept with the version before it (`write_md`). How many were made."""
    if notes is None or not isinstance(edits, list):
        return 0
    made = 0
    for one in edits[:4]:
        if not isinstance(one, dict):
            continue
        old, new = str(one.get("old") or ""), str(one.get("new") or "").strip("\n")
        why = " ".join(str(one.get("why") or "").split())[:300]
        if not why or (not old and not new.strip()):
            continue
        try:
            text = notes.md()
            if old:
                if text.count(old) != 1:
                    log.info("%s: its own md edit left out - the passage is there %d times", by, text.count(old))
                    continue
                after = text.replace(old, new)
            else:
                if new.strip() in text:
                    continue
                if len(text) + len(new) > OWN_MD_MOST:
                    log.info("%s: its own md is full (%d chars) - a line not added", by, len(text))
                    continue
                after = (text.rstrip("\n") + "\n" if text.strip() else "") + new + "\n"
            if notes.write_md(after, f"{by}, from its own round: {why}").get("changed"):
                made += 1
        except Exception:
            log.info("%s: its own md could not be written", by, exc_info=True)
    return made


__all__ = ["OWN_EDITS_RULE", "OWN_MD_MOST", "own_edits", "REFLECTION_HEAD", "Step", "STEPS", "STEPS_DIR", "StepNotes", "step_of", "folder_of", "item_folder", "steps_root",
           "known_steps", "kept_notes", "summary_guide", "render", "PRECEDENCE", "SUMMARY_HEADINGS",
           "MARKS_KNOWN", "IN_FORCE", "EXPIRED", "RECENT_ENTRIES", "RECENT_CHARS", "FOLD_CHARS", "CONTEXT_CHARS"]
