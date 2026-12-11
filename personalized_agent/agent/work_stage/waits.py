"""WAITING TASKS (the user, 2026-11-22, the redesign's section 15 - agreed): a to-do whose next move is someone
else's, or a file's, or a day's - what it waits for, from whom or where, how its arrival is seen, until when.

- SET BY ITS SESSION: the work tool `set_waiting` (`SPEC`) - kept with the run, taken by the work stage when the
  run's report comes (stage.py), the wait begun in the project's change log ("wait begun").
- WHILE WAITING: the work scheduler's class aside, the to-do is not worked and not handed to the notification model
  (stage.py skips it).
- ITS ARRIVAL JUDGED BY THE MODEL, NEVER GUESSED IN CODE (the user, 2026-11-26: "除了agentssociety, 其它的代码触发判断是不是
  都不准" - a week's replay: 9 matches by name and word, every one wrong; a file missed for its "(1)"): the work step
  every 15 minutes puts what the screen showed to the waiting thing it is news of; the Society loop does so for the
  letters; the waiting check (agent/things/hanging.py) looks at everything new since it last looked, as often as the
  wait's nature asks (`check_every_hours`). In code only what cannot be mistaken: the day come (`arrival`), and a
  Society letter that answers the very letter the work sent (society/checker.py `for_work`). Its thing woken, the
  project's session is woken at once with it, the wait ended ("wait ended").
- TIMED OUT: the session follows it up as work.md and the project's md say (`FOLLOW_UP` words); nothing by
  FOLLOW_UP_HOURS after - the user asked ONCE when they are not busy; unanswered for ANSWER_DAYS, a WEAK NO: not
  done, unconfirmed, never asked again (the user, 2026-11-22: "no answer = weak no").

Kept in the work stage's folder (`waits.json`), every change of state with its time.
"""

from __future__ import annotations

import json
import logging
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from ...models.base import ToolSpec

log = logging.getLogger(__name__)

STATE_FILE = "waits.json"
#: How an arrival is seen.
HOW = ("person", "society", "file", "date", "other")
#: WHOM IT WAITS ON, SAID BY THE WORK ITSELF (the user, 2026-11-30: "这个难道不能都由agent决定吗 ... 把stage变成waiting的时候，
#: agent可以说是waiting for 谁" - "按这个改"): the user (Waiting for you), someone else, or a time or a thing (Waiting on
#: others) - the Work panel and a task's panel sort by it, never by words guessed.
ON = ("you", "someone else", "a time or a thing")
#: A WAIT IN PARTS, EACH SAID SHORT (the user, 2026-12-01: "waiting on others, 是不是应该就写waiting on 什么，而不是整个的描述";
#: "如果能多个的话 ... 同一个事情，两个task?" - one card, under Waiting for you while any part is the user's): each its
#: `label` (a few words, as the user reads them), whom it is on, what and from whom; at most so many; a label so long.
MOST_PARTS, LABEL_MOST = 4, 40
#: Waiting, timed out and followed up, asked, then over: arrived, answered, a weak no, or ended by the session.
WAITING, FOLLOWED_UP, ASKED = "waiting", "followed up", "asked"
ARRIVED, ANSWERED, WEAK_NO, ENDED = "arrived", "answered", "no answer - a weak no", "ended"
ACTIVE = (WAITING, FOLLOWED_UP, ASKED)
#: Until when, when the session gives no day; after a follow-up, how long more; an ask unanswered this long.
DEFAULT_DAYS, FOLLOW_UP_HOURS, ANSWER_DAYS = 3, 48, 3
#: How often the waiting check looks for it, by its nature, when its session says nothing (hours); the least and most.
CHECK_EVERY_HOURS, CHECK_LEAST_HOURS, CHECK_MOST_HOURS = 6.0, 0.1, 48.0

FOLLOW_UP = ("THE WAIT TIMED OUT: {what} has not come by {until}. Follow it up as work.md and the project's md say "
             "(a reminder to the one it waits on, through the channels you may use); where they say nothing of "
             "following up, do nothing outside - say so in your report. If it should wait longer, set_waiting again "
             "with a new day.")
# SAID AS IT IS, NEVER "IT HAS COME" WHEN IT HAS NOT (the user, 2026-12-01: "可以的" - a follow-up due was told "what you
# waited for has come"): why it is over - what came, what changed, or that it is time to chase.
#: (the user, 2026-12-05: "这可以做" - no wait set going again by itself any more: the session sets it again)
ARRIVED_WORDS = ("YOUR WAIT IS OVER: you waited for {what} - why: {seen}. Look at it, then go on with this to-do. If "
                 "what came is not what was waited for after all, set_waiting again before you end.")
#: A WAIT IN PARTS, ONE OF THEM COME (the user, 2026-12-01: "每次等到一个就trigger一下，让模型看看" - "说不定模型觉得等到一个就
#: 够了，这种模型是可以把等待状态消除的"): its session woken to look, the wait going on meanwhile.
PART_CAME_WORDS = ("SOMETHING THIS TO-DO WAITS ON MAY HAVE COME - seen as: {seen}. It waits on: {parts}. Look at it, and "
                   "go on with what it lets you do. Then say what came with waiting_done: the parts by their labels - "
                   "the rest keep waiting, looked for and followed up as before - or end the whole wait (`all`) when "
                   "what came is enough or the rest is no longer needed. What you do not mark keeps waiting; nothing "
                   "came after all - say so and end: it waits on as it is.")

SPEC = ToolSpec(
    "set_waiting",
    "SET ONE OF YOUR TO-DOS WAITING - its next move is someone else's (an answer, a time picked, a file sent), a "
    "file's or a day's, OR THE USER'S: a draft you handed over for them to send themselves (a message, an email, a "
    "post - not done till they send it), a step only they can take. SAY WHOM IT WAITS ON (`on`): \"you\" for the "
    "user, \"someone else\", or \"a time or a thing\" - their panels show it so. GIVE IT A LABEL (`label`): a few words "
    "in the language the user reads, what is awaited and no more - \"Google 审核 Chrome 0.0.12\" - the panels show "
    "that alone. WAITING ON MORE THAN ONE AT ONCE (Google's review AND the user's own step): the first as above, each "
    "other in `also` with its own label and whom it is on - never two in one sentence: a part on the user is shown as "
    "theirs to do. `from`: who, in plain words (a person, an organisation, \"you\") - never how it is looked for. "
    "While it waits it is not worked and this run ENDS - do not keep looking for it yourself: "
    "the agent's own checks look (what the user's screen and the Agents Society show, and a waiting check as often "
    "as you say); when it comes your session is woken with it at once. Say: the to-do's id; what it waits for; from "
    "whom or where; how its arrival would show - \"person\" (their message: give every name they go by in `names`), "
    "\"society\" (their agent's letter: `names` their agent's name or id), \"file\" (`path`), \"date\" (the day "
    "itself, `until`), \"other\"; until when (YYYY-MM-DD, or with a time YYYY-MM-DD HH:MM); how often to look for "
    "it, by its nature (`check_every_hours`: a professor's letter 6, a build's result 0.2); and how to follow up by "
    "then if nothing comes. Then end your turn with your report.",
    {"type": "object", "properties": {
        "todo": {"type": "string", "description": "the to-do's id, as given in your task"},
        "label": {"type": "string",
                  "description": "a few words, in the language the user reads: what is awaited - shown alone"},
        "waits_for": {"type": "string", "description": "what it waits for, in a line"},
        "from": {"type": "string", "description": "from whom or where"},
        "on": {"type": "string", "enum": list(ON),
               "description": "whom it waits on: \"you\" (the user), \"someone else\", or \"a time or a thing\""},
        "how": {"type": "string", "enum": list(HOW)},
        "names": {"type": "array", "items": {"type": "string"},
                  "description": "for person / society: every name, handle or agent id they go by"},
        "words": {"type": "array", "items": {"type": "string"},
                  "description": "optional: words its arrival would carry (the matter), to tell it apart"},
        "path": {"type": "string", "description": "for file: the file that appears or changes"},
        "check_every_hours": {"type": "number",
                              "description": "how often to look for it, in hours, by its nature (default 6)"},
        "until": {"type": "string", "description": "YYYY-MM-DD or YYYY-MM-DD HH:MM"},
        "follow_up": {"type": "string", "description": "how to follow it up if nothing comes by then"},
        "also": {"type": "array", "description": "what else it waits on at the same time, each a part of its own",
                 "items": {"type": "object", "properties": {
                     "label": {"type": "string", "description": "a few words, in the language the user reads"},
                     "on": {"type": "string", "enum": list(ON)},
                     "waits_for": {"type": "string", "description": "what, in a line"},
                     "from": {"type": "string", "description": "who, in plain words"}},
                     "required": ["label", "on"], "additionalProperties": False}}},
     "required": ["todo", "label", "waits_for", "how", "on"], "additionalProperties": False})


DONE_SPEC = ToolSpec(
    "waiting_done",
    "SAY WHAT CAME OF A TO-DO'S WAIT, once you have looked: `came` - the labels of the parts that came (the rest keep "
    "waiting, looked for and followed up as before; every part come, the wait is over); or `all` - the whole wait over, "
    "what came being enough or the rest no longer needed. Say why.",
    {"type": "object", "properties": {
        "todo": {"type": "string", "description": "the to-do's id"},
        "came": {"type": "array", "items": {"type": "string"},
                 "description": "the labels of the parts that came, as they were set"},
        "all": {"type": "boolean", "description": "true: the whole wait is over"},
        "why": {"type": "string", "description": "what showed it, in a line"}},
     "required": ["todo", "why"], "additionalProperties": False})


def done_checked(args: Dict[str, Any], todos: List[str]) -> Tuple[Dict[str, Any], str]:
    """`waiting_done`'s arguments - (what came, "") or ({}, why not)."""
    todo = _words(args.get("todo"), 80)
    if not todo:
        return {}, "say which to-do's wait (its id)"
    if todos and todo not in todos:
        return {}, f"{todo} is not one of this work's to-dos ({', '.join(todos[:8])})"
    came = [_words(one, LABEL_MOST) for one in args.get("came") or [] if _words(one, LABEL_MOST)][:MOST_PARTS]
    everything = bool(args.get("all"))
    if not came and not everything:
        return {}, "say which parts came (`came`, their labels) or that the whole wait is over (`all`)"
    why = _words(args.get("why"), 300)
    if not why:
        return {}, "say why - what showed it"
    return {"todo": todo, "came": came, "all": everything, "why": why, "at": _now().isoformat()}, ""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _at(value: Any) -> Optional[datetime]:
    """A day ("YYYY-MM-DD" - its evening, on this computer's clock) or a moment (with a time; without a zone, this
    computer's) - in UTC; None when it is neither."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        if len(text) == 10:
            return datetime.strptime(text, "%Y-%m-%d").replace(hour=18).astimezone(timezone.utc)
        found = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return found.astimezone(timezone.utc)


def _words(value: Any, most: int = 300) -> str:
    return " ".join(str(value or "").split())[:most]


def checked(args: Dict[str, Any], todos: List[str], now: Optional[datetime] = None) -> Tuple[Dict[str, Any], str]:
    """THE TOOL'S ARGUMENTS MADE A WAIT - (the wait, "") or ({}, why not). `todos`: the run's own to-do ids (empty: any
    named one)."""
    now = now or _now()
    todo = _words(args.get("todo"), 80)
    if not todo:
        return {}, "say which to-do waits (its id)"
    if todos and todo not in todos:
        return {}, f"{todo} is not one of this work's to-dos ({', '.join(todos[:8])})"
    how = _words(args.get("how"), 20).lower()
    if how not in HOW:
        return {}, f"how its arrival is seen: one of {', '.join(HOW)}"
    what = _words(args.get("waits_for"), 300)
    if not what:
        return {}, "say what it waits for"
    label = _words(args.get("label"), LABEL_MOST)
    if not label:
        return {}, "give it a label: a few words, in the language the user reads, of what is awaited"
    parts = [{"label": label, "for": what, "from": _words(args.get("from"), 200), "on": on_of(args.get("on"), how)}]
    for one in (args.get("also") if isinstance(args.get("also"), list) else [])[:MOST_PARTS - 1]:
        if not isinstance(one, dict) or not _words(one.get("label"), LABEL_MOST):
            return {}, "each part in `also` needs its label"
        parts.append({"label": _words(one.get("label"), LABEL_MOST),
                      "for": _words(one.get("waits_for"), 300) or _words(one.get("label"), LABEL_MOST),
                      "from": _words(one.get("from"), 200), "on": on_of(one.get("on"), "")})
    names = [_words(one, 80) for one in args.get("names") or [] if _words(one, 80)][:10]
    if how in ("person", "society") and not names and _words(args.get("from"), 80):
        names = [_words(args.get("from"), 80)]
    if how in ("person", "society") and not names:
        return {}, "say the names they go by (names) - their arrival is seen by them"
    path = _words(args.get("path"), 500)
    if how == "file" and not path:
        return {}, "say which file (path)"
    until = _at(args.get("until"))
    if until is None:
        if how == "date":
            return {}, "say the day (until, YYYY-MM-DD)"
        until = now + timedelta(days=DEFAULT_DAYS)
    seen_before: Dict[str, Any] = {}
    if path:
        try:
            stat = Path(path).stat()
            seen_before = {"exists": True, "mtime": stat.st_mtime, "size": stat.st_size}
        except OSError:
            seen_before = {"exists": False}
    # What it waits for, whole, for whoever judges its arrival: every part.
    whole = what if len(parts) == 1 else "; ".join(f"{one['label']}: {one['for']}" for one in parts)
    return {"todo": todo, "for": whole, "from": _words(args.get("from"), 200), "how": how, "names": names,
            "label": label, "parts": parts, "on": on_overall(parts),
            "words": [_words(one, 60) for one in args.get("words") or [] if _words(one, 60)][:6], "path": path,
            "file_before": seen_before, "until": until.isoformat(), "check_every_hours": check_hours(
                args.get("check_every_hours")),
            "follow_up": _words(args.get("follow_up"), 600), "set_at": now.isoformat()}, ""


def on_of(said: Any, how: str = "", came_from: Any = "") -> str:
    """WHOM A WAIT IS ON (ON): as the work said it; one that said none (set before it was asked) - "you" where it was
    from the user, "a time or a thing" for a day or a file, else someone else."""
    said = _words(said, 20).lower()
    if said in ON:
        return said
    if _words(came_from, 40).lower() in ("you", "the user", "user"):
        return "you"
    return "a time or a thing" if how in ("date", "file") else "someone else"


def on_overall(parts: List[Dict[str, Any]]) -> str:
    """Whom a wait in parts is on, said once: the user while any part is theirs - else its first part's."""
    if any(one.get("on") == "you" for one in parts):
        return "you"
    return str((parts[0] if parts else {}).get("on") or "someone else")


def parts_of(wait: Dict[str, Any]) -> List[Dict[str, str]]:
    """A WAIT'S PARTS STILL AWAITED, the user's first: as it was set (those come left out - `came_at`) - or, one set
    before it had parts, itself one part, its label the start of what it waits for."""
    kept = [one for one in wait.get("parts") or [] if isinstance(one, dict) and one.get("label")
            and not one.get("came_at")]
    if not kept:
        what = _words(wait.get("for"), 300)
        kept = [{"label": _words(wait.get("label"), LABEL_MOST) or _words(what, LABEL_MOST), "for": what,
                 "from": _words(wait.get("from"), 200),
                 "on": on_of(wait.get("on"), str(wait.get("how") or wait.get("seen_by") or ""), wait.get("from"))}]
    return sorted(({key: str(one.get(key) or "") for key in ("label", "for", "from", "on")} for one in kept),
                  key=lambda one: one["on"] != "you")


def on_now(wait: Dict[str, Any]) -> str:
    """Whom a wait is on now: its parts still awaited (one in parts on the user, the user's); else as it was set."""
    if wait.get("parts"):
        return on_overall(parts_of(wait))
    return on_of(wait.get("on"), str(wait.get("how") or wait.get("seen_by") or ""), wait.get("from"))


def check_hours(value: Any) -> float:
    """How often the waiting check looks for a wait, in hours - as given, within the least and most; else the default."""
    try:
        hours = float(value)
    except (TypeError, ValueError):
        return CHECK_EVERY_HOURS
    if hours != hours or hours <= 0:
        return CHECK_EVERY_HOURS
    return round(min(CHECK_MOST_HOURS, max(CHECK_LEAST_HOURS, hours)), 2)


class Waits:
    """Every wait the sessions set, kept; their arrivals looked for."""

    def __init__(self, folder: Path, clock: Optional[Callable[[], datetime]] = None) -> None:
        self.folder = Path(folder)
        self.clock = clock or _now
        self._lock = threading.RLock()

    # -- kept ------------------------------------------------------------------------------------------------
    def _read(self) -> Dict[str, Dict[str, Any]]:
        try:
            said = json.loads((self.folder / STATE_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {str(k): v for k, v in said.items() if isinstance(v, dict)} if isinstance(said, dict) else {}

    def _write(self, waits: Dict[str, Dict[str, Any]]) -> None:
        from ...heartbeat.pictures.store import write_atomically
        write_atomically(self.folder / STATE_FILE, json.dumps(waits, ensure_ascii=False, indent=1, default=str))

    def all(self) -> List[Dict[str, Any]]:
        with self._lock:
            return sorted(self._read().values(), key=lambda one: str(one.get("begun") or ""))

    def get(self, ident: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self._read().get(str(ident))

    def active(self) -> List[Dict[str, Any]]:
        return [one for one in self.all() if one.get("state") in ACTIVE]

    def of_todo(self, todo: str) -> Optional[Dict[str, Any]]:
        """The to-do's wait going on now, if it has one."""
        return next((one for one in self.active() if one.get("todo") == todo), None)

    def add(self, project: str, title: str, run: str, wait: Dict[str, Any], text: str = "") -> Dict[str, Any]:
        """A WAIT BEGUN - one the same to-do had going ended by it (set again with a new day)."""
        now = self.clock()
        with self._lock:
            waits = self._read()
            for one in waits.values():
                if one.get("todo") == wait.get("todo") and one.get("state") in ACTIVE:
                    one.update(state=ENDED, ended_at=now.isoformat(), ended_why="set again")
            ident = "wt_" + uuid.uuid4().hex[:10]
            record = dict(wait, id=ident, project=project, project_title=title, run=run, text=text,
                          state=WAITING, begun=now.isoformat(), seen=[], history=[
                              {"at": now.isoformat(), "state": WAITING}])
            waits[ident] = record
            self._write(waits)
            return record

    def update(self, ident: str, state: str = "", **fields: Any) -> Optional[Dict[str, Any]]:
        with self._lock:
            waits = self._read()
            one = waits.get(str(ident))
            if one is None:
                return None
            one.update(fields)
            if state and state != one.get("state"):
                one["state"] = state
                one.setdefault("history", []).append({"at": self.clock().isoformat(), "state": state})
            self._write(waits)
            return one

    # -- arrival, seen in code -------------------------------------------------------------------------------
    def arrival(self, wait: Dict[str, Any], db: Any = None, now: Optional[datetime] = None) -> str:
        """WHAT HAS COME, SEEN IN CODE - the day alone ("" - not yet, or not code's to see): every other arrival is the
        model's (the module's note)."""
        now = now or self.clock()
        if wait.get("how") != "date":
            return ""
        until = _at(wait.get("until"))
        return f"the day came ({until.astimezone():%Y-%m-%d %H:%M})" if until and now >= until else ""

    def parts_came(self, ident: str, labels: List[str], why: str) -> Optional[Dict[str, Any]]:
        """THE PARTS OF A WAIT THAT CAME (`waiting_done`), by their labels - each marked with when and why; every part
        come, the wait is over (ARRIVED). The wait as it is now; None when it is not one."""
        now = self.clock().isoformat()
        wanted = {" ".join(str(one).split()).casefold() for one in labels}
        with self._lock:
            waits = self._read()
            one = waits.get(str(ident))
            if one is None:
                return None
            for part in one.get("parts") or []:
                if " ".join(str(part.get("label") or "").split()).casefold() in wanted and not part.get("came_at"):
                    part.update(came_at=now, came_why=why[:300])
            if one.get("parts") and all(part.get("came_at") for part in one["parts"]):
                one.update(state=ARRIVED, arrived=why[:300], ended_at=now)
                one.setdefault("history", []).append({"at": now, "state": ARRIVED})
            else:
                one.setdefault("history", []).append({"at": now, "state": one.get("state"), "came": sorted(wanted)})
            self._write(waits)
            return one

__all__ = ["Waits", "SPEC", "DONE_SPEC", "checked", "done_checked", "check_hours", "parts_of", "on_overall", "on_now",
           "PART_CAME_WORDS", "HOW", "WAITING", "FOLLOWED_UP", "ASKED", "ARRIVED", "ANSWERED", "WEAK_NO",
           "ENDED", "ACTIVE", "FOLLOW_UP", "ARRIVED_WORDS", "FOLLOW_UP_HOURS", "ANSWER_DAYS", "DEFAULT_DAYS"]
