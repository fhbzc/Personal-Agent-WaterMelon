"""MAKING SOMETHING IS WORK - HANDED OVER FROM THE CHAT, FOLLOWED TO ITS END (the user, 2026-11-23: "另外这个工作agent也是要和
work一样有reference (相当于开始一个work agent)。所以这种情况，agent可以说明是去work了，做好之后会进行通知的。（起一个新的
conversation)这样"; "相对复杂的，或者需要context的task都要进work assigned").

  start      the chat's `assign_work`: a draft from the chat (source "chat": foreground - models/usage_budget.py), the
             user's instruction as theirs, and beside it what the chat found and the work's lessons for its kind (work.md
             and its history doc, the project's md when it is one of theirs - as a work session reads them); started
             the quick way, as a session's run, with THE SAME REFERENCE STEP (agent/work/runner.py `_reference_step`:
             judge_reference; the model searches the library itself when it makes a deliverable, nothing held for
             it - 2026-12-13). It runs in A NEW CONVERSATION OF ITS OWN, titled by the work: what was asked, its steps as they
             come, its result.
             ITS OWN RUN, NOT A PROJECT'S SESSION (the brief let it go to the project's session, as stage.society_message
             does): a session's run is shared by the project's to-dos and hands over through the work stage's batch, so
             one thing asked in the chat could neither be followed in its own conversation nor told done on its own -
             the project is named in it instead, its md read.
  look       every few seconds while any is open: each one's new steps into its conversation; WAITING for the user -
             said once, in the chat it was started from; DONE - once: a message there ("<title> is done", a line of what
             it made, a link to its panel) and ONE notification through the delivery (the notification model's outlet)
             with its context - project, what was asked - and an Open for its result (delivered) and its conversation.
  ongoing    the side panel's ONGOING WORK tab (api/web/notes.js): every piece of work started from a chat, newest
             first, with where it stands and, done, what it made; `one` - what was asked, its steps, its references
             judged, its deliverables. From the work's own records (its draft, its run, its conversation) - nothing made
             up.
  tasks      A TASK STARTED IN THE CHAT IS NOT WORK (the user, 2026-11-29: "这个如果是chat开始的任务，不要放到work里。而是在
             那个collapose button 下面，每有一个任务就有一个button ... 打开之后弹出一个panel (在左侧)， 是类似于CLI一样的任务
             运行progress ... 好了之后就自动删除，由agent说好了。所以这个panel只起到一个progress bar的作用"): one asked in a
             chat (not a routine's) is never in the Work drawer - neither it nor an activity of its run; while it goes, a
             button under the panel's collapse tab (`tasks`), opening its progress at the panel's left - its run's own
             lines, stage by stage, read only (`progress`); done or stopped, its button gone and that said in the chat it
             was asked in - nothing handed to the notification model. Its questions are asked at once, in the chat
             (app.ask_from_work), and answered there.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ...common.md_words import md_line
from ...data_manage.storage.database import CHILD_ENV

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS chat_works (
    id            TEXT PRIMARY KEY,
    draft_id      TEXT NOT NULL,
    from_chat     TEXT NOT NULL DEFAULT '',   -- the conversation it was asked in
    thread        TEXT NOT NULL DEFAULT '',   -- its own conversation
    title         TEXT NOT NULL DEFAULT '',
    project       TEXT NOT NULL DEFAULT '',
    project_title TEXT NOT NULL DEFAULT '',
    asked         TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL,
    steps_told    INTEGER NOT NULL DEFAULT 0,
    waiting_told  TEXT NOT NULL DEFAULT '',
    done_told     TEXT NOT NULL DEFAULT '',
    removed_at    TEXT NOT NULL DEFAULT '',
    routine       TEXT NOT NULL DEFAULT '',   -- the routine that started it (agent/routines.py), if one did
    label         TEXT NOT NULL DEFAULT '',   -- a few words for its button under the panel's collapse tab
    thing         TEXT NOT NULL DEFAULT '',   -- the thing it is (its one run the work stage's), asked in the chat
    panel_closed  TEXT NOT NULL DEFAULT ''    -- when the user closed its progress (the work goes on)
);
CREATE INDEX IF NOT EXISTS chat_works_at ON chat_works(created_at);
"""

#: How it stands, as the panel says it.
STARTING, RUNNING, WAITING, DONE, STOPPED = "starting", "running", "waiting", "done", "stopped"
#: WAITING ON OTHERS - a thing's wait for someone or something (agent/work_stage/waits.py), not the user.
OTHERS = "others"
#: A start waiting for room whose queue a restart took with it (`state`): started again (`look`).
LOST = "its start was lost to a restart - started again"
#: CUT OFF BY A RESTART, CARRIED ON BY ITSELF (the user, 2026-11-25: "自己续，另外如果有必须要我点resume的，要写在work里写
#: pending (现在我尽量不会进panel看)"): a work's run found interrupted goes on from its last save point, at most so many
#: times; one that cannot is WAITING in the Work tab - counted with what asks for the user - with its Resume.
RESUME_MOST = 3
RESUME_WORDS = ("The application restarted while you were working and your run was cut off. Carry on from where you "
                "were: look at what is in your folder already and go on - never begin again from nothing.")
NEEDS_RESUME = "cut off by a restart and could not go on by itself - press Resume"
#: How often it is looked at while any is open; listed at most so many (none leaves but by the user's remove).
LOOK_SECONDS, MOST_LISTED = 5.0, 500
#: Where it stands, as its explanation heads it.
SIDE_STATES = {STARTING: "Starting", RUNNING: "Running", WAITING: "Waiting for you", OTHERS: "Waiting on others",
               DONE: "Done", STOPPED: "Stopped"}
#: What it waits for that the user presses a button for: a click of action_requests, or its run's own request
#: (`_run_asks`) - a question alone, while its run goes on, is not waiting for them.
CLICK_KINDS = ("request", "run_request")
#: What `assign_work` says to the chat, for the user (the Overview going away - not named).
SAID = ("Started as a task: its progress is on its button under the side panel's collapse tab, and what it needs of the "
        "user and when it is done are said here in this chat - not in Work. Tell the user so, in one line.")
#: Said when what was asked is kept but its run cannot begin yet (the subscription's room, the computer full).
QUEUED_SAID = ("Kept for its work, but NOT BEGUN YET - it waits: {why}. Tell the user so plainly, in one line: it "
               "starts by itself then; never that it is going on now.")
#: Said when more was said of a task already going: it was given to that same work.
SAID_MORE = ("Given to the work already on it - its same run takes it up (while it goes, with its next step). Tell the "
             "user so, in one line.")
#: A task's progress: so many of its run's lines at most at a time; a line's words at most.
PROGRESS_LINES, PROGRESS_CHARS = 300, 400
#: ITS RESOURCES (`resources_add`): at most so many kept, a link's name and address so long.
RESOURCES_MOST, RESOURCE_NAME_MOST, RESOURCE_URL_MOST = 60, 120, 2000
#: The places they can be put at, counted from the foot up (`resources_place`): so many at most.
RESOURCE_SLOTS_MOST = 600
#: A program, or a shortcut, the user put in: started by their press, as on the desktop (`resource_place`; the user,
#: 2026-12-10: "点击gephi之后，不是弹出应用程序，而是那个应用程序的directory， 这是错误的").
STARTED_WHEN_OPENED = frozenset((".exe", ".lnk", ".url", ".appref-ms"))
#: A script, an installer: these would run too - its folder shown with it chosen instead.
RUNS_WHEN_OPENED = frozenset((".com", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf",
                              ".wsh", ".msi", ".msp", ".scr", ".pif", ".hta", ".cpl", ".jar", ".py",
                              ".pyw", ".sh", ".reg", ".application"))
#: What the user typed in a task's panel, as its work is told it - and asked to report it (tools.py report_to_chat).
PANEL_WORDS = ("THE USER SAID IN THIS WORK'S PANEL:\n{words}\n(Act on it. If it changes this work's course - its aim, "
               "its content, a stop - report_to_chat at once: what they said and what you did with it. The main chat "
               "agent knows this work only by your reports.)")
#: A line opened in a task's panel: its whole, up to so much.
PROGRESS_FULL = 20_000
#: Of what was found and the lessons, so much at most goes with it.
DETAILS_CHARS, LESSONS_CHARS = 8000, 4000


#: How long a task nudged on (`say`) shows as carrying on before its run takes it up; what it keeps of what was said.
NUDGE_SECONDS, SAID_HERE_MOST = 150, 200
#: A run standing still for the user's click or answer, what it waits for unchanged this long: all it could do done,
#: its list said (the user, 2026-12-04: "是的" - a run held for a click counts as done what it could).
WAITS_SETTLE_SECONDS = 60


def _when(value: Any) -> Optional[datetime]:
    try:
        found = datetime.fromisoformat(str(value)) if value else None
    except ValueError:
        return None
    if found is not None and found.tzinfo is None:
        found = found.replace(tzinfo=timezone.utc)
    return found


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


#: What a work handed, listed under its Open what it handed you - the newest so many (each in its panel all the same).
MADE_MOST = 40


def _opens(said: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """ITS INSTRUCTIONS PANEL A PRESS AWAY, under its word in the chat (the user, 2026-11-30: "每个有交付物的东西都应该有个
    open instruction panel, 里面是所有交付物"): its run, the first thing it handed - every one of them listed there."""
    made = said.get("deliverables") or []
    if not made or not said.get("run"):
        return None
    # A THING'S ONE LINK (agent/work_stage/work_record.py; 2026-12-01): the newest of what still matters, in its own run
    last = made[-1] if said.get("thing") else made[0]
    return {"run": str(last.get("run") or said["run"]), "n": int(last.get("n") or 0),
            **({"thing": str(said["thing"])} if said.get("thing") else {})}


def _clip(text: Any, most: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= most else text[:most - 1] + "…"


#: A WORK'S REPORT SAID WHEN IT IS DONE (the user, 2026-12-16: its table one long line of "| To | Result | ... |---|", cut
#: at 300 characters - "按行截取 ... 表格要么整张带上，要么一行都不带" - "好"): its first lines, as written, at most so many
#: characters - cut only between whole lines, a table whole or not at all (the chat draws it as Markdown, notes.js).
DONE_REPORT_CHARS = 600
_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")


def _report_lines(text: Any, most: int = DONE_REPORT_CHARS) -> str:
    """The report's first lines that fit in `most` characters, each line whole and a table whole, "…" under them when
    more was left; one first line longer than that, cut."""
    text = str(text or "").replace("\r\n", "\n").strip()
    if len(text) <= most:
        return text
    pieces: List[List[str]] = []
    for line in text.split("\n"):
        if _TABLE_ROW.match(line) and pieces and pieces[-1] and _TABLE_ROW.match(pieces[-1][-1]):
            pieces[-1].append(line)
        else:
            pieces.append([line])
    taken: List[str] = []
    for piece in pieces:
        if len("\n".join(taken + piece)) > most:
            break
        taken.extend(piece)
    kept = "\n".join(taken).strip()
    if not kept:
        return text[:most - 1].rstrip() + "…"
    return kept + "\n…"


def _short(row: Dict[str, Any]) -> str:
    """A TASK'S SHORT NAME in what is said of it in the chat (the user, 2026-11-29: "标题用短的" - its whole asking,
    300 characters, opened each line): the model's label, else the start of its title."""
    label = " ".join(str(row.get("label") or "").split())
    title = " ".join(str(row.get("title") or "").split())
    # No label of the model's - the button's own cut of the title (`_clip(named, 12)`): the title's start, longer.
    if not label or (label.endswith("…") and title.startswith(label[:-1])):
        return _clip(title, 40)
    return label


def _said_plain(one: Dict[str, Any]) -> str:
    """What an ask says, for a line of words: a question's without its markdown's marks; a command as it is."""
    return md_line(one.get("what")) if one.get("kind") == "question" else str(one.get("what") or "")


def _waiting_list(app: Any, row: Dict[str, Any], said: Dict[str, Any]) -> str:
    """WHAT IT WAITS FOR, ONE A LINE (the user, 2026-12-04: "你的输出不够structured, 清单看起来很累"): its name, then each
    click or answer numbered, what kind first; with none listed, why in a line."""
    asks = [one for one in said.get("asks") or [] if str(one.get("what") or "").strip()]
    if not asks:
        return _words(app, "{0} is waiting for you - {1}", _short(row), said.get("why") or "")
    lines = [_words(app, "{0} is waiting for you:", _short(row))]
    for n, one in enumerate(asks, 1):
        kind = "To answer: {0}" if one.get("kind") == "question" else "To click: {0}"
        lines.append(f"{n}. " + _words(app, kind, _clip(_said_plain(one), 200)))
    return "\n".join(lines)


def _file_name(target: str, whole: bool = False) -> str:
    """A file's name as the desktop shows it: a shortcut's without its ".lnk" or ".url" - unless `whole`."""
    from pathlib import Path
    path = Path(target)
    return path.stem if not whole and path.suffix.lower() in (".lnk", ".url") and path.stem else path.name


def _run_asks(run_id: str, plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """WHAT A RUN ITSELF WAITS FOR THE USER ON (2026-12-09): each request still pending in its plan - a command to run
    outside the sandbox, packages to install, its model to try again - as its session shows it (runner.py), with what
    its two buttons say. Answered with POST /api/work/approve {run, request, allow}."""
    from .runner import PENDING, _approval_as_permission, _as_permission, _model_as_permission, plan_waits
    found: List[Dict[str, Any]] = []
    for one in list((plan.get("packages") or {}).get("requests") or []):
        if isinstance(one, dict) and one.get("id") and one.get("status") == PENDING:
            found.append(_as_permission(one))
    for one in list(plan.get("approvals") or []):
        # (one on a card of its own is among the clicks asked - common/action_requests.py "outside")
        if isinstance(one, dict) and one.get("id") and one.get("status") == PENDING and not one.get("card"):
            found.append(_approval_as_permission(one))
    for one in plan_waits(plan):
        if one.get("status") == PENDING:
            found.append(_model_as_permission(one))
    out = []
    for said in found:
        model = said["kind"] == "model"
        out.append({"kind": "run_request", "id": str(said["id"]), "run": run_id, "request_kind": said["kind"],
                    "asked_at": str(said.get("asked_at") or ""), "title": str(said.get("title") or ""),
                    "what": str(said.get("what") or "")[:4000], "why": _clip(said.get("why"), 600),
                    "tried": [_clip(one, 300) for one in said.get("tried") or []][:6],
                    "cwd": str(said.get("cwd") or ""), "note": str(said.get("note") or ""),
                    "yes": "Try again now" if model else "Approve",
                    "no": "End the run" if model else "Decline"})
    return out


def is_task(one: Dict[str, Any]) -> bool:
    """A TASK: asked in a chat, not a routine's run - never in the Work drawer, its button under the collapse tab."""
    return bool(str(one.get("from_chat") or "").strip()) and not str(one.get("routine") or "").strip()


def _ended_key(run: Dict[str, Any]) -> str:
    """What a run said at its end, as a short key: the same end told once, a new end (carried on and ended again) told."""
    import hashlib
    final = run.get("final") if isinstance(run.get("final"), dict) else {}
    said = f"{run.get('status')}|{final.get('ended') or ''}|{final.get('answer') or final.get('reason') or ''}"
    return hashlib.sha1(said.encode("utf-8")).hexdigest()[:16]


def _words(app: Any, template: str, *values: Any) -> str:
    try:
        from ..approvals import display_words
        return display_words(template, app.config, *values)
    except Exception:
        out = template
        for n, value in enumerate(values):
            out = out.replace("{" + str(n) + "}", str(value))
        return out


#: A QUESTION NO LONGER OPEN, ITS CARD SAYING HOW IT ENDED (the user, 2026-12-03: "为什么这个的状态是answered" - "可以的"):
#: "Answered" only for the user's own answer; left unanswered past its time (a weak no, not asked again), said no to,
#: found done, its time passed - each said as it is. Any other end: closed.
QUESTION_ENDED = {"approved": "answered", "unconfirmed": "unanswered", "declined": "declined",
                  "done_already": "done", "done_by_agent": "done", "past": "expired", "failed": "stopped",
                  "with_its_thing": "closed",
                  # TAKEN BACK BY ITS OWN WORK (approvals.WITHDRAWN; the user, 2026-12-12: "我觉得这个比较好")
                  "withdrawn": "withdrawn"}


class ChatWork:
    def __init__(self, app: Any) -> None:
        #: Its words held while the agent has the screen (`_in_chat`).
        self._held_said: List[Tuple[Dict[str, Any], str, str]] = []
        self.app = app
        self.db = app.db
        with self.db.write() as conn:
            conn.executescript(SCHEMA)
            # REMOVED ONLY BY THE USER (the user, 2026-11-26): the column an older table lacks.
            had = [one[1] for one in conn.execute("PRAGMA table_info(chat_works)").fetchall()]
            if "removed_at" not in had:
                conn.execute("ALTER TABLE chat_works ADD COLUMN removed_at TEXT NOT NULL DEFAULT ''")
            if "routine" not in had:
                conn.execute("ALTER TABLE chat_works ADD COLUMN routine TEXT NOT NULL DEFAULT ''")
            if "label" not in had:
                conn.execute("ALTER TABLE chat_works ADD COLUMN label TEXT NOT NULL DEFAULT ''")
            for column in ("thing", "panel_closed"):
                if column not in had:
                    conn.execute(f"ALTER TABLE chat_works ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
            # WHAT WAS SAID TO IT IN ITS PANEL, AND WHEN IT WAS LAST NUDGED ON (`say`; the user, 2026-11-30).
            if "said_here" not in had:
                conn.execute("ALTER TABLE chat_works ADD COLUMN said_here TEXT NOT NULL DEFAULT '[]'")
            if "nudged_at" not in had:
                conn.execute("ALTER TABLE chat_works ADD COLUMN nudged_at TEXT NOT NULL DEFAULT ''")
            # ITS RESOURCES, PUT IN BY THE USER (`resources_add`; the user, 2026-12-09).
            if "resources" not in had:
                conn.execute("ALTER TABLE chat_works ADD COLUMN resources TEXT NOT NULL DEFAULT '[]'")
            if "workdir_name" not in had:                  # its work directory as the user named it ("" - its default)
                conn.execute("ALTER TABLE chat_works ADD COLUMN workdir_name TEXT NOT NULL DEFAULT ''")
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        #: The works started again this run of the application (`look`, LOST) - once each.
        self._started_again: set = set()
        #: Runs cut off by a restart carried on by themselves, how often each (`_resume`), and those that could not.
        self._resumed: Dict[str, int] = {}
        self._resume_failed: set = set()
        #: A task whose run stands waiting for the user's click or answer: what it waits for, since when (monotonic) -
        #: its list said once that has stood WAITS_SETTLE_SECONDS (`_thing_look`).
        self._waits_settling: Dict[str, Tuple[str, float]] = {}

    # -- start -----------------------------------------------------------------------------------------------------
    def _project(self, asked: str) -> Dict[str, str]:
        """The user's project it is for, by its id or its title (heartbeat/pictures) - {} when none is named or found."""
        asked = str(asked or "").strip()
        pictures = getattr(self.app, "project_pictures", None)
        if not asked or pictures is None:
            return {}
        try:
            for one in pictures.projects():
                if asked in (one.get("id"), one.get("title")) or (
                        asked.casefold() == str(one.get("title") or "").casefold()):
                    return {"id": str(one["id"]), "title": str(one.get("title") or "")}
        except Exception:
            log.debug("the projects could not be read for the work from the chat", exc_info=True)
        return {"id": "", "title": asked[:120]}

    def _thing_for(self, found: Optional[Dict[str, Any]], args: Dict[str, Any], about: str,
                   from_chat: str) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        """THE THING A WORK FROM THE CHAT IS FOR, and another matter's it stands in for: the one named and `found`
        (`_thing_found`), else one made for it (`_thing_made`), so every work hangs on a thing - None where there are
        no things. Its TYPE AND ITS PEOPLE as the chat said them (`_typed`).
        ANOTHER MATTER'S THING - A BACKGROUND WORK'S - IS NEVER ADDED TO (the user, 2026-11-30: "新的work和后台work是不合并的"
        - "非常好"): named from the chat, where the work stage takes it, a thing of the chat's own is made instead and
        the named one given back second, for its works to be given to the new one. ONLY A THING THERE BEFORE IS ASKED
        SO (the user, 2026-12-07, go2: one just made, no chat's row yet, was taken for another matter's - a second
        made, the first left open, and the work stage ran it as a work of its own)."""
        other = found if (found is not None and bool(from_chat) and self._stage_takes()
                          and not self.owns(str(found["id"]))) else None
        thing = self._thing_made(about) if found is None or other is not None else found
        if thing is not None:
            thing = self._typed(thing, args) or thing
        return thing, other

    def _typed(self, thing: Dict[str, Any], args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """WHAT KIND OF MATTER IT IS, AND WHO IS IN IT, FROM THE CHAT (the user, 2026-12-01: a thing begun in the chat had
        no type and no people - no item could find it - "要做"): its type kept under the labels in use (an existing one
        when it is one), its people each by their contact when there is one - only where it has none yet."""
        things = getattr(self.app, "things", None)
        if things is None:
            return None
        fields: Dict[str, Any] = {}
        kind = " ".join(str(args.get("type") or "").split())[:60]
        items = getattr(self.app, "items", None)
        if kind and not str(thing.get("type") or "").strip():
            try:
                fields["type"] = items.use_type(kind, "said by the chat, handing it over") if items is not None \
                    else kind
            except Exception:
                fields["type"] = kind
        if not thing.get("who"):
            people = getattr(self.app, "connections", None)
            who = []
            for one in [str(name).strip() for name in args.get("people") or [] if str(name).strip()][:8]:
                if one.startswith("person_"):
                    who.append({"id": one, "name": ""})
                    continue
                person = None
                try:
                    person = people.find(one, include_deleted=False) if people is not None else None
                except Exception:
                    person = None
                who.append({"id": str(person["id"]), "name": str(person.get("name") or one)} if person
                           else {"id": "", "name": one[:80]})
            if who:
                fields["who"] = who
        if not fields:
            return None
        try:
            return things.update(thing["id"], by="the chat, handing it over", **fields)
        except Exception:
            log.debug("a thing's type and people from the chat could not be kept", exc_info=True)
            return None

    def _thing_found(self, asked: str) -> Optional[Dict[str, Any]]:
        """The thing named: by its id, or its title exactly; None for none."""
        things = getattr(self.app, "things", None)
        asked = str(asked or "").strip()
        if things is None or not asked:
            return None
        found = things.get(asked)
        if found is None:
            found = next((one for one in things.search(most=400)
                          if str(one.get("title") or "").strip().casefold() == asked.casefold()), None)
        return found

    def _thing_made(self, about: str) -> Optional[Dict[str, Any]]:
        """A thing made for a work from the chat (open, for a session, said to be from the chat); None where there are
        no things."""
        things = getattr(self.app, "things", None)
        if things is None:
            return None
        made = things.add(_clip(about, 300) or "(a work from the chat)", source="chat")
        things.update(made["id"], by="the chat, handing it over", **{"class": "session"},
                      why="handed over as work from the chat")
        board = getattr(self.app, "things_board", None)
        if board is not None:
            try:
                board.append(made["id"], "work", "A new thing: handed over as work from the chat",
                             data={"made_by": "chat"})
            except Exception:
                log.debug("a thing made for a work from the chat could not be logged", exc_info=True)
        return things.get(made["id"])

    def _none_named(self, asked: str, from_chat: str) -> Dict[str, Any]:
        """What the chat is told of a thing it named that is none (`start`): nothing begun, and its works to choose
        from by their things' ids."""
        try:
            works = list(self.app.works_of_this_chat(from_chat) or [])
        except Exception:
            log.debug("the chat's works could not be listed for it", exc_info=True)
            works = []
        return {"error": f"nothing handed over: no thing is “{_clip(asked, 80)}” - a work is named by its "
                         "thing's id, not its button's name. More for one of the works you gave from this chat: "
                         "assign_work again with its thing id below. Another of the user's things: its id from "
                         "search_context (kinds [\"thing\"]). A new work of its own: assign_work again with no thing.",
                "your_works": works or ["(none from this chat lately)"]}

    def lessons(self, project: Dict[str, str]) -> str:
        """THE WORK'S LESSONS FOR ITS KIND, as a work session reads them (agent/work_stage/stage.py `_opening`): work.md
        and its history doc, and the project's md when it is one of the user's."""
        parts: List[str] = []
        stage = getattr(self.app, "work_stage", None)
        notes = getattr(stage, "notes", None)
        try:
            common = str(notes("work").context() or "") if callable(notes) else ""
        except Exception:
            common = ""
        if common.strip():
            parts.append("WORK.MD - THE USER'S RULES FOR THE AGENT'S WORK, AND ITS HISTORY DOC:\n" + common[:LESSONS_CHARS])
        pictures = getattr(self.app, "project_pictures", None)
        # A NEW WORK'S COLD START (agent/work/cold_start.py; the user, 2026-12-14): its thing's md, when empty, given
        # what of the earlier works may help it - before it is read.
        cold = getattr(self.app, "cold_start", None)
        if project.get("id") and cold is not None:
            try:
                cold.ensure(str(project["id"]))
            except Exception:
                log.info("a work's cold start could not be had", exc_info=True)
        if project.get("id") and pictures is not None:
            try:
                mine = str(pictures.notes(project["id"]).context(most_chars=LESSONS_CHARS) or "")
            except Exception:
                mine = ""
            if mine.strip():
                parts.append(f"THE PROJECT'S MD ({project.get('title')}) - THE USER'S RULES FOR IT:\n" + mine)
        return "\n\n".join(parts)

    def start(self, args: Dict[str, Any], from_chat: str = "") -> Dict[str, Any]:
        words = str(args.get("instruction") or "").strip()
        if not words:
            return {"error": "say what is to be done, in full"}
        title = " ".join(str(args.get("title") or "").split())[:120]
        folders = [str(one) for one in (args.get("folders") or []) if str(one).strip()][:12]
        # ITS THING (the user, 2026-11-27: "work 挂 thing ... 可以的"): the one named, or one made for it - and not handed
        # over again while a work is on it (a letter was drafted twice, from the chat and by its thing's session).
        # (A routine's runs are its own: no thing made for each.)
        thing = None
        if not args.get("routine"):
            asked = str(args.get("thing") or args.get("project") or "").strip()
            found = self._thing_found(asked)
            # A THING NAMED THAT IS NONE (the user, 2026-12-07, go2: "Go2 巡航搭建", its button's name, found no thing and a
            # work was begun beside it - "报错是继续让模型判断吗" ... "好的"): nothing begun - the chat told so, with its
            # works by their things' ids, to hand it over again to one of them or, naming none, as a new one. Never
            # guessed by likeness: more given to an unrelated work is worse than one begun beside it.
            if asked and found is None and from_chat:
                return self._none_named(asked, str(from_chat))
            # ANOTHER MATTER'S THING (`_thing_for`): its works and what they made given to the new one to use. Only a
            # thing begun from the chat goes on in its own one session.
            thing, other = self._thing_for(found, args, title or words, str(from_chat or ""))
            if other is not None:
                references = self._references(other)
                if references:
                    args = dict(args, details="\n\n".join(filter(None, [str(args.get("details") or "").strip(),
                                                                         references])))
                if thing is None:
                    return {"error": "no thing could be made for it"}
        # A TASK IS ITS THING'S ONE RUN (the user, 2026-11-29: "活变成事 ... 可以的"; a thing like a Claude CLI session):
        # asked - or more said of it - in the chat, given to the work stage's run of that thing, never a run of its own.
        if thing is not None and from_chat and self._stage_takes():
            return self._to_its_thing(thing, args, words, title, folders, str(from_chat))
        if thing is not None:
            from ..things.works import going_on
            on = going_on(self.app, thing["id"])
            if on is not None:
                return {"already": True, "thing": thing["id"], "work": on,
                        "said": "A work is on this already - nothing handed over again. Tell the user where it stands; "
                                "its instructions open from its link once it has made something."}
        project = ({"id": thing["id"], "title": thing["title"]} if thing is not None
                   else self._project(str(args.get("project") or "")))
        details = str(args.get("details") or "").strip()[:DETAILS_CHARS]
        handed = "\n\n".join(filter(None, [
            ("WHAT THE CHAT ALREADY FOUND FOR IT (from the user's records - use it, look up what is still missing, never "
             "a placeholder):\n" + details) if details else "",
            f"IT IS FOR THE USER'S PROJECT: {project['title']}" if project.get("title") else "",
            self.lessons(project)]))
        drafts = self.app.drafts
        try:
            draft = drafts.create(text=handed or words, folders=folders, source="chat", write_first=True)
            drafts.compose(draft["id"], words, title)
            # THE QUICK WAY, AS A WORK SESSION'S RUN - its reference step (agent/work/runner.py `_reference_step`).
            # handed over in the chat itself: without the sandbox; a routine's, never (the user, 2026-12-08)
            said = drafts.start_apart(draft["id"], plan={"way": "quick"},
                                      options={"sound": False, "see_tries": True,
                                               "unconfined": bool(from_chat) and not args.get("routine"),
                                               # A ROUTINE'S RUN: reviewed as a work session's is (runner.py
                                               # `_final_checks`; the user, 2026-12-22).
                                               **({"routine": str(args["routine"])} if args.get("routine") else {})})
        except Exception as exc:
            return {"error": f"it could not be assigned: {exc}"[:300]}
        if said.get("error"):
            return {"error": said["error"]}
        ident = "cw_" + uuid.uuid4().hex[:12]
        named = title or _clip(words, 60)
        thread = ""
        try:
            # ITS OWN CONVERSATION, TITLED BY THE WORK: what was asked, then its steps and its result as they come.
            thread = self.app.conversations.create(title=named)
            self.app.conversations.add_message(thread, "user", words, metadata={"origin": "chat_work", "chat_work": ident})
            self.app.conversations.add_message(
                thread, "assistant", _words(self.app, "Handed to work - you will be told when it is done."),
                metadata={"kind": "work_step", "chat_work": ident})
        except Exception:
            log.info("the work's own conversation could not be made", exc_info=True)
        # ITS BUTTON'S FEW WORDS (`tasks`): the model's short label, else the start of its title.
        label = " ".join(str(args.get("label") or "").split())[:24] or _clip(named, 12)
        self.db.execute("INSERT INTO chat_works (id, draft_id, from_chat, thread, title, project, project_title, asked, "
                        "created_at, routine, label) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (ident, draft["id"], str(from_chat or ""), thread, named, project.get("id", ""),
                         project.get("title", ""), words[:20000], _now(), str(args.get("routine") or ""), label))
        self._tell(ident)
        self.begin()
        return {"assigned": draft["id"], "work": ident, "conversation": thread, "said": SAID,
                **({"thing": project["id"]} if project.get("id") else {})}

    def _renamed(self, ident: str, thing_id: str, args: Dict[str, Any]) -> None:
        """A task given more under a new name - ONLY ITS `new_label`, given on purpose (a side agent, 2026-12-01: the
        label a chat fills by habit would rename it at every small addition): its button, its panel and its thing
        named so; `label` and `title` are not read here."""
        name = " ".join(str(args.get("new_label") or "").split())[:40]
        if not name:
            return
        self.db.execute("UPDATE chat_works SET label = ?, title = ?, project_title = ? WHERE id = ?",
                        (name[:24], name, name, ident))
        things = getattr(self.app, "things", None)
        if things is not None:
            try:
                things.update(thing_id, by="the chat, more asked of it", title=name)
            except Exception:
                log.debug("a thing could not be named anew", exc_info=True)

    def thing_renamed(self, thing_id: str, title: str, label: str = "") -> int:
        """ITS THING NAMED ANEW ELSEWHERE - by the work step (agent/things/work_step.py; the user, 2026-12-01: "Publish
        ... 0.0.12" there, the button still "扩展 0.0.11 上架和更新" - "1 就行了"): ONE NAME - the task takes the new title
        and its short name; none given, the old short name let go, the button the start of the new title (`_short`).
        How many tasks were named so."""
        title = " ".join(str(title or "").split())[:300]
        if not thing_id or not title:
            return 0
        label = " ".join(str(label or "").split())[:24]
        rows = self.db.query("SELECT id FROM chat_works WHERE thing = ?", (str(thing_id),))
        for row in rows:
            self.db.execute("UPDATE chat_works SET label = ?, title = ?, project_title = ? WHERE id = ?",
                            (label, title, title, row["id"]))
        return len(rows)

    def _references(self, thing: Dict[str, Any]) -> str:
        """ANOTHER MATTER'S WORKS, FOR A NEW WORK TO USE (`start`): each with where it stands, its folder and what it
        made - read there, nothing of theirs changed."""
        from ..things.works import works_of
        lines = []
        try:
            works = works_of(self.app, str(thing.get("id") or ""))
        except Exception:
            log.debug("a thing's works could not be read for a new work", exc_info=True)
            works = []
        for one in works:
            folder = ""
            try:
                folder = str((self.app.work.run(str(one.get("run") or "")) or {}).get("folder") or "")
            except Exception:
                folder = ""
            made = ", ".join(str(title) for title in one.get("made") or [])
            lines.append(f"- {one.get('title')} ({one.get('state')})" + (f" - its folder: {folder}" if folder else "")
                         + (f" - it made: {made}" if made else ""))
        if not lines:
            return ""
        return (f"EARLIER WORK ON A RELATED MATTER - {_clip(thing.get('title'), 200)} - ANOTHER WORK'S, NOT THIS ONE "
                "(read what helps from its folder and use it; change nothing of it):\n" + "\n".join(lines[:6]))

    def _stage_takes(self) -> bool:
        stage = getattr(self.app, "work_stage", None)
        try:
            return stage is not None and callable(getattr(stage, "from_chat", None)) and bool(stage.enabled())
        except Exception:
            return False

    def _to_its_thing(self, thing: Dict[str, Any], args: Dict[str, Any], words: str, title: str, folders: List[str],
                      from_chat: str) -> Dict[str, Any]:
        """THE THING'S ONE RUN, TOLD: one row a thing, its progress panel shown again; what was asked and found, said to
        that run (agent/work_stage/stage.py `from_chat`) - going, with its next step; stopped, carried on now."""
        named = title or str(thing.get("title") or "") or _clip(words, 60)
        details = str(args.get("details") or "").strip()[:DETAILS_CHARS]
        said_words = "\n\n".join(filter(None, [
            "THE USER ASKED IN THE CHAT:\n" + words,
            ("WHAT THE CHAT ALREADY FOUND FOR IT (from the user's records - use it, look up what is still missing, never "
             "a placeholder):\n" + details) if details else "",
            ("THE FOLDERS THEY NAMED FOR IT: " + ", ".join(folders)) if folders else ""]))
        row = self.db.query_one("SELECT * FROM chat_works WHERE thing = ? AND from_chat != '' AND routine = '' AND "
                                "removed_at = '' ORDER BY created_at DESC LIMIT 1", (thing["id"],))
        more = row is not None
        if more:
            ident = str(row["id"])
            self.db.execute("UPDATE chat_works SET asked = ?, panel_closed = '', done_told = '', waiting_told = '', "
                            "from_chat = ? WHERE id = ?",
                            ((str(row["asked"] or "") + "\n\n" + words)[-20000:], from_chat, ident))
            # NAMED ANEW WHEN WHAT IT DOES HAS CHANGED (the user, 2026-12-01: 0.0.12 given to "扩展 0.0.11 上架和更新" kept
            # its name - "好的"): the label and title the chat gave now - its button, its panel, its thing.
            self._renamed(ident, thing["id"], args)
        else:
            ident = "cw_" + uuid.uuid4().hex[:12]
            label = " ".join(str(args.get("label") or "").split())[:24] or _clip(named, 12)
            self.db.execute("INSERT INTO chat_works (id, draft_id, from_chat, thread, title, project, project_title, "
                            "asked, created_at, routine, label, thing) VALUES (?, '', ?, '', ?, ?, ?, ?, ?, '', ?, ?)",
                            (ident, from_chat, named, thing["id"], str(thing.get("title") or ""), words[:20000],
                             _now(), label, thing["id"]))
        # A THING DONE OR CLOSED, OPEN AGAIN (the user, 2026-12-23: 0.0.17 given to "上传插件 0.0.16", done since 12-21 - it
        # stayed done while its run went on, and a chat begun anew took it for another matter and made a second; "是的"):
        # more asked of it in the chat is as a change asked in the Work panel (`_changes`) - open, the chat's words why.
        things = getattr(self.app, "things", None)
        if things is not None and str(thing.get("status") or "") in ("done", "closed"):
            try:
                from .activity import _clip as clip
                things.update(thing["id"], by="the chat, more asked of it", status="open",
                              why=clip(f"more asked of it in the chat: {words}", 400))
            except Exception:
                log.warning("a thing given more in the chat could not be opened again", exc_info=True)
        said = self.app.work_stage.from_chat(thing["id"], named, said_words)
        if said.get("error"):
            return {"error": str(said["error"])[:300]}
        # SAID IN ITS PANEL AS THE USER'S, MARKED THE AGENT'S (the user, 2026-11-30: "可以在主chat里加instruction之类的（这个在
        # cli的display看起来和用户说了个话一样，只是显示是agent加的)") - the first asking is its title already.
        if more:
            self._said_here(ident, "chat", words)
            self._nudged(ident)
        self._tell(ident)
        self.begin()
        # KEPT BUT NOT BEGUN, SAID SO (the user, 2026-12-01: it said "not waiting any more" while the word sat queued for
        # hours - "指示交给工作时，如果要排队，聊天要如实告诉你"): why it waits, and when the room comes back if that is it
        queued = str(said.get("waiting") or "")
        return {"assigned": thing["id"], "work": ident, "thing": thing["id"],
                "said": QUEUED_SAID.format(why=self._why_waits(queued)) if queued else (SAID_MORE if more else SAID),
                **({"its_run": "told while it goes"} if said.get("told") else {})}

    def _why_waits(self, why: str) -> str:
        """Why a thing's run waits, in a line - the subscription's room with when it comes back."""
        why = " ".join(str(why or "").split())[:200] or "for room on the computer"
        budget = getattr(self.app, "usage_budget", None)
        if "subscription" in why and budget is not None:
            try:
                back = budget.standing().get("back")
            except Exception:
                back = None
            if back is not None:
                why += f" - it comes back about {back.astimezone().strftime('%m-%d %H:%M')}"
        return why

    def owns(self, thing: str) -> bool:
        """A THING BEGUN IN THE CHAT AND FOLLOWED THERE (agent/work_stage/stage.py `chat_owned`): its reports said in
        its chat, not handed to the notification model."""
        return bool(thing) and self.db.query_one(
            "SELECT 1 FROM chat_works WHERE thing = ? AND from_chat != '' AND routine = '' AND removed_at = '' LIMIT 1",
            (str(thing),)) is not None

    def close_panel(self, ident: str) -> bool:
        """ITS PROGRESS CLOSED BY THE USER - only by them (the user, 2026-11-29: "只能用户自己关掉"; "只是不看progress, 不是
        删掉work"): its button gone, its work going on as ever."""
        done = self.db.execute("UPDATE chat_works SET panel_closed = ? WHERE id = ? AND panel_closed = ''",
                               (_now(), str(ident or "")))
        return getattr(done, "rowcount", 0) == 1

    def show_panel(self, ident: str = "", thing: str = "") -> str:
        """ITS PROGRESS SHOWN AGAIN (the user, 2026-11-29: "用户可以让chat里再把progress panel显示出来") - by its id or its
        thing; its id, "" when there is none."""
        row = self.db.query_one("SELECT id FROM chat_works WHERE (id = ? OR (? != '' AND (thing = ? OR project = ?))) "
                                "AND from_chat != '' AND routine = '' AND removed_at = '' ORDER BY created_at DESC "
                                "LIMIT 1", (str(ident or ""), str(thing or ""), str(thing or ""), str(thing or "")))
        if row is None:
            return ""
        self.db.execute("UPDATE chat_works SET panel_closed = '' WHERE id = ?", (row["id"],))
        self._tell(str(row["id"]))
        return str(row["id"])

    # -- where each stands ----------------------------------------------------------------------------------------
    def _rows(self, most: int = MOST_LISTED) -> List[Dict[str, Any]]:
        return [dict(one) for one in self.db.query("SELECT * FROM chat_works WHERE removed_at = '' ORDER BY created_at "
                                                   "DESC LIMIT ?", (int(most),))]

    def _person(self, said: Any) -> str:
        """A person's name for one given by their id (person_...); anything else as it is."""
        said = str(said or "")
        if not said.startswith("person_"):
            return said
        try:
            row = self.db.query_one("SELECT name FROM connection_people WHERE id = ?", (said,))
        except Exception:
            row = None
        return str(row["name"]) if row and row["name"] else said

    def waiting_list(self) -> List[Dict[str, Any]]:
        """EVERY TASK WAITING ON SOMEONE OR SOMETHING (the user, 2026-11-26: "现在你所有waiting task, 要显示在work 里（这个不
        能手动关掉，只能让agent关掉)"): each waiting thing, and a wait a work session set with no thing of its own - what
        for, from whom, until when, when the waiting check looks next. It leaves only when the agent ends the wait (what
        came, done, closed)."""
        out: List[Dict[str, Any]] = []
        things = getattr(self.app, "things", None)
        check = getattr(self.app, "waiting_check", None)
        shown = set()
        try:
            rows = things.active(("waiting",)) if things is not None else []
        except Exception:
            rows = []
        for thing in rows:
            said = thing.get("waiting") or {}
            try:
                next_at = check.next_at(thing) if check is not None else None
            except Exception:
                next_at = None
            from ..work_stage.waits import on_now, parts_of
            out.append({"id": thing["id"], "waiting": True, "work": str(thing.get("title") or ""),
                        "at": str(thing.get("updated_at") or ""), "waiting_on": {
                            "on": on_now(said),
                            "parts": parts_of(said),
                            "for": str(said.get("for") or ""), "from": self._person(said.get("from")),
                            "until": str(said.get("until") or ""),
                            "next_check": next_at.isoformat() if next_at else ""}})
            shown.add(thing["id"])
        from ..work_stage.waits import on_now, parts_of
        waits = getattr(getattr(self.app, "work_stage", None), "waits", None)
        try:
            active = waits.active() if waits is not None else []
        except Exception:
            active = []
        thing_of = getattr(getattr(self.app, "work_stage", None), "thing_of", None)
        for wait in active:
            if {str(wait.get("todo") or ""), str(wait.get("project") or "")} & shown:
                continue
            try:
                thing = thing_of(str(wait.get("todo") or "")) if thing_of is not None else None
            except Exception:
                thing = None
            if thing is not None and (thing["id"] in shown or thing.get("status") in ("done", "closed")):
                continue                                   # its thing's card, or ended at the work stage's next look
            out.append({"id": str(wait.get("todo") or wait["id"]), "waiting": True,
                        "work": str(wait.get("text") or wait.get("for") or ""),
                        "project_title": str(wait.get("project_title") or ""), "at": str(wait.get("begun") or ""),
                        "waiting_on": {"on": on_now(wait),
                                       "parts": parts_of(wait),
                                       "for": str(wait.get("for") or ""), "from": self._person(wait.get("from")),
                                       "until": str(wait.get("until") or ""), "next_check": ""}})
        out.sort(key=lambda one: one["at"], reverse=True)
        return out

    def held(self, ident: str) -> bool:
        """An activity of a task that waits - the agent's to end, not the user's to remove."""
        return any(one.get("held") and one["id"] == ident for one in self.activities())

    def remove(self, ident: str) -> bool:
        """THE USER REMOVED IT FROM THE WORK PANEL - the one way it leaves (the user, 2026-11-26). Its work goes on; it
        waits in the trash TRASH_DAYS to be put back (`restore`)."""
        row = self._row(ident)
        if row is None or row.get("removed_at"):
            return False
        self.db.execute("UPDATE chat_works SET removed_at = ? WHERE id = ?", (_now(), ident))
        return True

    def _trash_from(self) -> str:
        from datetime import timedelta
        from .activity import TRASH_DAYS
        return (datetime.now(timezone.utc) - timedelta(days=TRASH_DAYS)).isoformat()

    def trash(self) -> List[Dict[str, Any]]:
        """THE TRASH (the user, 2026-11-26: "清掉的东西保存3天，这样可以误删了resume"): works removed in the last days."""
        return [dict(one) for one in self.db.query(
            "SELECT id, title, project_title, removed_at FROM chat_works WHERE removed_at != '' AND removed_at >= ? "
            "ORDER BY removed_at DESC", (self._trash_from(),))]

    def restore(self, ident: str) -> bool:
        """Put back from the trash - in the Work panel again."""
        row = self._row(ident)
        if row is None or not row.get("removed_at") or str(row["removed_at"]) < self._trash_from():
            return False
        self.db.execute("UPDATE chat_works SET removed_at = '' WHERE id = ?", (ident,))
        return True

    def _row(self, ident: str) -> Optional[Dict[str, Any]]:
        row = self.db.query_one("SELECT * FROM chat_works WHERE id = ?", (str(ident or ""),))
        return dict(row) if row else None

    def _waiting_for(self, run_id: str) -> str:
        """What the run waits for the user on - a click asked (action_requests), a question held (approvals) - "" if
        nothing."""
        if not run_id:
            return ""
        try:
            row = self.db.query_one("SELECT what FROM action_requests WHERE run = ? AND status = 'pending' "
                                    "ORDER BY created_at LIMIT 1", (run_id,))
            if row:
                return f"your click: {row['what']}"
        except Exception:
            pass
        try:
            for row in self.db.query("SELECT title, payload FROM approvals_held WHERE status = 'open' AND kind = "
                                     "'work_question' ORDER BY at"):
                try:
                    payload = json.loads(row["payload"] or "{}")
                except ValueError:
                    payload = {}
                if str(payload.get("run") or "") == run_id:
                    return f"your answer: {row['title']}"
        except Exception:
            pass
        return ""

    def _thing_state(self, row: Dict[str, Any]) -> Dict[str, Any]:
        """WHERE A TASK THAT IS A THING STANDS (the user, 2026-11-29: "waiting 状态或者是assumed done要怎么样变色 ... 要显示
        waiting什么，超链接去按钮"): from its thing's one run and its waits - starting, running, waiting for the user (each
        click or answer it waits on, by id), waiting on others (what, from whom, until when), done as its run says
        (what it made), stopped (why)."""
        from .runner import DONE as RUN_DONE, INTERRUPTED, WAITING as RUN_WAITING, WAITING_ANSWER
        stage = getattr(self.app, "work_stage", None)
        thing_id = str(row.get("thing") or "")
        session = (stage.sessions.get(thing_id) if stage is not None else None) or {}
        run_id = str(session.get("run") or "")
        out: Dict[str, Any] = {"id": row["id"], "title": row["title"], "project": row.get("project_title") or "",
                               "project_id": thing_id, "thing": thing_id, "began": row["created_at"],
                               "conversation": row.get("thread") or "", "from_chat": row.get("from_chat") or "",
                               "asked": row.get("asked") or "", "run": run_id, "deliverables": [], "step": "",
                               "label": row.get("label") or "", "asks": [], "waiting_on": {}}
        things = getattr(self.app, "things", None)
        thing = things.get(thing_id) if things is not None and thing_id else None
        # ITS NEW WORD QUEUED, SAID IN ITS PANEL (the user, 2026-12-01): kept for its run, which has not begun yet - why
        state_now = stage._state() if stage is not None else {}
        if thing_id and thing_id in (state_now.get("waiting") or {}):
            out["queued"] = self._why_waits(str((state_now.get("waiting_why") or {}).get(thing_id) or ""))
        if not run_id:
            waiting = ((stage._state().get("waiting") or {}).get(thing_id) if stage is not None else None)
            return dict(out, state=STARTING, step="waiting for room on the computer" if waiting else "")
        run = self.app.work.run(run_id) or {}
        # ITS RECORD READ ONCE, ITS STAND AND "SAID ALREADY?" FROM THE SAME (the user, 2026-12-04: "stopped" said twice
        # word for word - its words from the record before its run was carried on, its key from the one after)
        out["ended_key"] = _ended_key(run)
        plan = run.get("plan") or {}
        rounds = [one for one in plan.get("rounds") or [] if isinstance(one, dict)]
        out["step"] = _clip(rounds[-1].get("objective"), 300) if rounds else ""
        out["steps"] = len(rounds)
        status = str(run.get("status") or "")
        going = bool(self.app.work.run_going(run_id))
        out["going"] = going                # its run still working: what it waits for said once it has stopped
        out["run_status"] = status           # ... or stands still for the user's click or answer (`_thing_look`)
        # WHAT IT WAITS FOR FROM THE USER: each click asked (action_requests) and each question open of its run.
        asks: List[Dict[str, Any]] = []
        store = getattr(self.app, "action_requests", None)
        try:
            for one in (store.of_run(run_id) if store is not None else []):
                if one.get("status") == "pending":
                    # (when it was asked - again, the same card: a new wait, said and heard anew)
                    asked_at = ([*list((one.get("asks") or {}).get("asked_again") or [])] or [one.get("created_at")])[-1]
                    asks.append({"kind": "request", "id": one["id"], "asked_at": str(asked_at or ""),
                                 "first_at": str(one.get("created_at") or ""),
                                 "what": str(one.get("what") or ""),
                                 "request_kind": str(one.get("kind") or ""),
                                 "shows": str((one.get("asks") or {}).get("shows") or "")})
        except Exception:
            log.debug("a task's requests could not be read", exc_info=True)
        try:
            for one in self.app.work_questions(run_id, str(run.get("unit_id") or "")):
                if one.get("status") == "open":
                    # ITS ANSWERS IN ITS PANEL (the user, 2026-11-29: "聊天派出的任务：问题只在它的进度面板里显示").
                    asks.append({"kind": "question", "id": one["id"], "what": str(one.get("question") or ""),
                                 "why": str(one.get("why") or ""), "choices": list(one.get("choices") or []),
                                 "key": f"held:{one['id']}",
                                 # when it was asked, and said again last (the user, 2026-12-12)
                                 "asked_at": str(one.get("at") or ""), "updated_at": str(one.get("updated_at") or "")})
        except Exception:
            log.debug("a task's questions could not be read", exc_info=True)
        # WHAT ITS RUN ITSELF HOLDS FOR THE USER (the user, 2026-12-09: "work ask me to approve, 但是没有改状态"): a command
        # outside the sandbox, packages to install, its model to try again - kept in the run's own plan, in neither table
        # above; the run stands still till it is answered. Answered here (POST /api/work/approve), as in its session.
        if going:
            asks.extend(_run_asks(run_id, plan))
        out["asks"] = asks
        # WHAT IT HANDED SO FAR, WHATEVER ITS STATE (the user, 2026-11-30: "每个有交付物的东西都应该有个open instruction
        # panel, 里面是所有交付物" - waiting on you to send a draft, it is there too)
        # READ ONCE (the user, 2026-12-08: the Work list 1.1-1.4 s, each thing's every run read two or three times over
        # for the same answer - "3个都改"): what it handed, how many obsolete, its report - one reading for all of them.
        made = self._made_of(run, thing_id)
        out["deliverables"] = made["deliverables"]
        out["obsolete"] = made.get("obsolete", 0)
        if thing is not None and thing.get("status") in ("done", "closed") and not going:
            return dict(out, state=DONE if thing["status"] == "done" else STOPPED,
                        why="" if thing["status"] == "done" else str(thing.get("closed_why") or "closed"),
                        **made)
        clicks = any(one["kind"] in CLICK_KINDS for one in asks)
        if asks and not (going and not clicks):
            # FOR A CLICK OR FOR AN ANSWER, SAID APART (the user, 2026-11-29: "不是只有要approve什么的才waiting for me 吗").
            return dict(out, state=WAITING, why="; ".join(_clip(_said_plain(one), 120) for one in asks),
                        waiting_for="approval" if clicks else "answer")
        # ITS RUN SAYS IT WAITS FOR THE USER (2026-12-09): so it does, though its process is still there - a run held for
        # an answer is going; "going" read first, it was said Running all the while.
        if status in (RUN_WAITING, WAITING_ANSWER):
            return dict(out, state=WAITING, why="your answer to what it asked", waiting_for="answer")
        # WOKEN, ABOUT TO GO ON (the user, 2026-12-04: both cards pressed, its run not carried on yet - "stopped" said
        # while the work step judged and it waited its turn): queued by a wake - the user's decision, what came, the
        # chat - it is begun at the next look whatever the room, never dropped (stage.py `_allocate`)
        order = (state_now.get("waiting") or {}).get(thing_id) if thing_id and not going else None
        if isinstance(order, dict) and any(one.get("woken_by") for one in order.get("items") or []):
            return dict(out, state=RUNNING, step="carrying on with what came")
        if going or (session.get("state") == "working" and status not in (RUN_DONE,)):
            return dict(out, state=RUNNING)
        if status in (RUN_WAITING, WAITING_ANSWER):
            return dict(out, state=WAITING, why="your answer to what it asked", waiting_for="answer")
        waits = [one for one in (stage.waits.active() if stage is not None else [])
                 if str(one.get("project") or "") == thing_id]
        if waits:
            wait = waits[0]
            from ..work_stage.waits import on_now, parts_of
            on = on_now(wait)
            parts = parts_of(wait)
            out["waiting_on"] = {"on": on, "for": str(wait.get("for") or ""), "from": self._person(wait.get("from")),
                                 "until": str(wait.get("until") or ""), "parts": parts}
            # SAID SHORT (2026-12-01): its parts' labels, the user's first
            short = "; ".join(one["label"] for one in parts) or str(wait.get("for") or "")
            # ON THE USER (the work said so - a draft they send themselves): Waiting for you, never on others
            if on == "you":
                return dict(out, state=WAITING, why=short, waiting_for="you")
            return dict(out, state=OTHERS, why=short)
        # ITS THING WAITING, NO WAIT OF ITS SESSION'S KEPT (the user, 2026-12-04: one given a new wait by the work step
        # had its old one ended and none in its place - "stopped" while it waited on Google): the thing's own wait
        held = (thing or {}).get("waiting") if (thing or {}).get("status") == "waiting" else None
        # ITS THING WAITING, THOUGH WHAT FOR WAS NOT WRITTEN (the user, 2026-12-23: "为什么这个是stopped 的状态" - its
        # session's wait ended while its thing still said done, then the waiting check set it waiting again with only
        # how often to look): waiting all the same, said by what its run said last at its end.
        if isinstance(held, dict):
            from ..work_stage.waits import on_now, parts_of
            # EACH PART ITS OWN, AS ABOVE (the user, 2026-12-21, the extension's upload: "为什么等审核是waiting for
            # you" - its three parts were said as one, the label of Google's review under Waiting for you): whom the
            # whole is on stays as it was - the user's while any part is theirs.
            on = on_now(held)
            short = _clip("; ".join(one["label"] for one in parts_of(held)) or held.get("label") or held.get("for")
                          or (run.get("final") or {}).get("reason") or (thing or {}).get("why") or "", 120)
            out["waiting_on"] = {"on": on, "for": str(held.get("for") or ""), "from": self._person(held.get("from")),
                                 "until": str(held.get("until") or ""), "parts": parts_of(held)}
            if on == "you":
                return dict(out, state=WAITING, why=short, waiting_for="you")
            return dict(out, state=OTHERS, why=short)
        if status == RUN_DONE:
            return dict(out, state=DONE, **made)
        if status == INTERRUPTED:
            return dict(out, state=RUNNING, step="cut off by a restart - carrying on")
        return dict(out, state=STOPPED, why=_clip((run.get("final") or {}).get("reason") or status, 300))

    def _made_of(self, run: Dict[str, Any], thing: str = "") -> Dict[str, Any]:
        plan = run.get("plan") or {}
        record = getattr(self.app, "work_record", None)
        if thing and record is not None:
            # A THING'S: WHAT STILL MATTERS OF ALL ITS RUNS HANDED (agent/work_stage/work_record.py; the user, 2026-12-01:
            # "每个 task 的 deliverable instruction 永远是一个链接，但是东西是会变的") - each with its own run; how many are
            # obsolete, folded in its panel.
            try:
                said = record.handed(thing)
            except Exception:
                log.debug("a thing's work record could not be read", exc_info=True)
            else:
                return {"deliverables": [{"run": one["run"], "n": one["n"], "title": one["title"][:160],
                                          "kind": one["kind"]} for one in said["current"]][-MADE_MOST:],
                        "obsolete": len(said["obsolete"]),
                        "report": _clip((run.get("final") or {}).get("answer") or plan.get("last_report"), 1200),
                        "report_lines": _report_lines((run.get("final") or {}).get("answer") or plan.get("last_report"))}
        items = [one for one in plan.get("handed") or [] if isinstance(one, dict)]
        # THE NEWEST KEPT (2026-12-01: its row says how many and the newest): the last of them, each with its own n
        return {"deliverables": [{"n": n, "title": str(one.get("title") or one.get("kind") or "")[:160],
                                  "kind": str(one.get("kind") or "")} for n, one in enumerate(items)][-MADE_MOST:],
                "report": _clip((run.get("final") or {}).get("answer") or plan.get("last_report"), 1200),
                "report_lines": _report_lines((run.get("final") or {}).get("answer") or plan.get("last_report"))}

    def state(self, row: Dict[str, Any]) -> Dict[str, Any]:
        """WHERE IT STANDS, from its draft and its run: starting, running (its latest step), waiting (what for), done
        (what it made), stopped (why). A task that is a thing: from its thing's one run (`_thing_state`)."""
        if row.get("thing") and not row.get("draft_id"):
            said = self._thing_state(row)
            # NUDGED ON JUST NOW (`say` - an answer, words, an instruction): carrying on, not still waiting, till its run
            # takes it up (the user, 2026-11-30: answered, it still said "waiting for your answer" a minute).
            nudged = _when(row.get("nudged_at"))
            if said.get("state") == WAITING and nudged is not None and \
                    (datetime.now(timezone.utc) - nudged).total_seconds() < NUDGE_SECONDS and \
                    not any(one.get("kind") in CLICK_KINDS for one in said.get("asks") or []):
                said = dict(said, state=RUNNING, step="carrying on with what you said", why="", asks=[],
                            waiting_for="")
            return said
        from .runner import DONE as RUN_DONE, WAITING as RUN_WAITING
        drafts = self.app.drafts
        draft = drafts.get(row["draft_id"]) or {}
        run_id = str(draft.get("run_id") or "")
        out: Dict[str, Any] = {"id": row["id"], "title": row["title"], "project": row.get("project_title") or "",
                               "project_id": row.get("project") or "", "began": row["created_at"],
                               "conversation": row.get("thread") or "", "from_chat": row.get("from_chat") or "",
                               "asked": row.get("asked") or "", "run": run_id, "deliverables": [], "step": "",
                               "label": row.get("label") or "",
                               **({"routine": row["routine"]} if row.get("routine") else {})}
        failed = (draft.get("options") or {}).get("start_failed") or {}
        if not draft:
            return dict(out, state=STOPPED, why="its work is no longer there")
        if not run_id:
            if failed or draft.get("error"):
                return dict(out, state=STOPPED, why=str(failed.get("error") or draft.get("error") or ""))
            if str(draft.get("status") or "") != "started":
                return dict(out, state=STARTING, step=str(draft.get("status") or ""))
            # STARTED, WAITING FOR ROOM (the user, 2026-11-25: "这个为什么work starting了这么久还没好"): a start with no
            # room on the computer waits in the work's queue and its run's id never came back to the draft - its run,
            # once begun, found by its work and kept; still waiting, why; the queue lost to a restart, started again
            # (`look`, LOST).
            found = self._run_after(draft)
            if not found:
                waiting = getattr(self.app.work, "waiting_of", lambda _unit: None)(str(draft.get("unit_id") or ""))
                if waiting:
                    return dict(out, state=STARTING, step=f"waiting for room on the computer: {waiting.get('why') or ''}")
                return dict(out, state=STARTING, step=LOST)
            run_id = found
            out["run"] = found
            try:
                drafts._set(row["draft_id"], run_id=found)
            except Exception:
                log.debug("a work's run could not be kept with its draft", exc_info=True)
        run = self.app.work.run(run_id) or {}
        plan = run.get("plan") or {}
        rounds = [one for one in plan.get("rounds") or [] if isinstance(one, dict)]
        out["step"] = _clip(rounds[-1].get("objective"), 300) if rounds else ""
        out["steps"] = len(rounds)
        out["deliverables"] = self._made_of(run)["deliverables"]          # what it handed so far, whatever its state
        going = bool(self.app.work.run_going(run_id))
        status = str(run.get("status") or "")
        from .runner import INTERRUPTED as RUN_INTERRUPTED
        if status == RUN_INTERRUPTED and not going:
            if self._resumed.get(run_id, 0) >= RESUME_MOST or run_id in self._resume_failed:
                return dict(out, state=WAITING, why=NEEDS_RESUME, resume=True)
            return dict(out, state=RUNNING, step="cut off by a restart - carrying on")
        waiting = self._waiting_for(run_id) or ("your answer to its request" if status == RUN_WAITING else "")
        if waiting and status != RUN_DONE:
            return dict(out, state=WAITING, why=waiting)
        if going or status in ("running", "paused"):
            return dict(out, state=RUNNING)
        if status == RUN_DONE:
            items = [one for one in plan.get("handed") or [] if isinstance(one, dict)]
            out["deliverables"] = [{"n": n, "title": str(one.get("title") or one.get("kind") or "")[:160],
                                    "kind": str(one.get("kind") or "")} for n, one in enumerate(items)][-MADE_MOST:]
            out["report"] = _clip((run.get("final") or {}).get("answer") or plan.get("last_report"), 1200)
            out["report_lines"] = _report_lines((run.get("final") or {}).get("answer") or plan.get("last_report"))
            return dict(out, state=DONE)
        return dict(out, state=STOPPED, why=_clip((run.get("final") or {}).get("reason") or status, 300))

    def ongoing(self) -> Dict[str, Any]:
        """THE ONGOING WORK TAB: every piece of work started from a chat, newest first, where it stands; and how many
        are going (its count)."""
        # HOW LONG EACH PART TOOK (the user, 2026-12-08: "为什么这个panel点击，加载个work 这么慢" - "先量"): as "_timing",
        # taken off by the route - said in the log and to the page in a Debugger build only (api/routes.py).
        began = [time.perf_counter()]
        timing: Dict[str, Any] = {}

        def _took(part: str) -> None:                  # the ms since the part before
            now = time.perf_counter()
            timing[f"{part}_ms"] = round((now - began[0]) * 1000, 1)
            began[0] = now

        works = []
        for row in self._rows():
            try:
                works.append(self.state(row))
            except Exception:
                log.debug("a work from the chat could not be read", exc_info=True)
        timing["works"] = len(works)
        _took("works")
        # A TASK STARTED IN THE CHAT IS NOT HERE (`tasks`; the user, 2026-11-29: "chat开始的任务，不要放到work里") - nor any
        # activity of its run.
        tasks = [one for one in works if is_task(one)]
        task_ids = {str(one["id"]) for one in tasks}
        task_runs = {str(one["run"]) for one in tasks if one.get("run")}
        works = [one for one in works if not is_task(one)]
        # ITS ONE-CLICK ITEMS BESIDE THEM (agent/work/waiting_items.py; the user, 2026-11-24: "这里你应该把这个放到ongong
        # work里，然后变成一个one click checker, 让我点"): what waits for the user's press, counted while it waits.
        # NO ONE-CLICK ITEMS ANY MORE (the user, 2026-11-30: "ongoing 一键项 ... 整个去掉"): none listed, those left open
        # included - a chat task's waits in its own panel, the rest in Questions for you and Approvals.
        items: List[Dict[str, Any]] = []
        # EACH TIME A WORK NEEDED THE USER, AS THE NOTIFICATION MODEL TOLD IT (agent/work/activity.py; the user,
        # 2026-11-26): a work from the chat carries its newest on its own card; every other one is listed.
        activities = [one for one in self.activities() if str(one.get("chat_work") or "") not in task_ids
                      and str(one.get("run") or "") not in task_runs]
        timing["cards"] = len(activities)
        _took("cards")
        going_routines ={str(one["routine"]) for one in works
                          if one.get("routine") and one["state"] in (STARTING, RUNNING, WAITING)}
        works = [one for one in works if not one.get("routine")]          # under their routine's one card
        told = {one["chat_work"]: one for one in activities if one.get("chat_work") and not one.get("routine")}
        for one in works:
            if str(one["id"]) in told:
                one["told"] = told[str(one["id"])]
        listed = self._one_card_a_routine([one for one in activities if one.get("routine") or not one.get("chat_work")])
        for one in listed:
            if one.get("routine") and str(one["routine"]) in going_routines:
                one["routine_going"] = True
        # THE ROUTINES, A PART OF THEIR OWN (the user, 2026-11-26: "你的routinue task 单独有一个subsection (在work之下吧)"):
        # each going or paused - its card of results, or, none yet, the routine as it stands - and one removed whose
        # results are still kept.
        routines = self._routines([one for one in listed if one.get("routine")], going_routines)
        listed = [one for one in listed if not one.get("routine")]
        _took("routines")
        # ITS COUNT, WHAT IS DONE AND NOT SEEN YET (the user, 2026-11-25: "这个ongoing work 有做好了的再显示那个红的"):
        # seen once the tab is opened (`seen`) - each activity not seen, and a work done that has none.
        seen = set(self._seen())
        # THE TRASH: what was removed in the last days, each to put back (the user, 2026-11-26).
        trash = [{"id": one["id"], "title": one.get("title") or "", "project": one.get("project_title") or "",
                  "removed_at": one["removed_at"]} for one in self.trash()]
        store = getattr(self.app, "work_activity", None)
        if store is not None:
            gone_routines: set = set()
            for one in store.trash():                    # a routine's card once, as it was removed whole
                if one.get("routine"):
                    if (one["routine"], one["removed_at"]) in gone_routines:
                        continue
                    gone_routines.add((one["routine"], one["removed_at"]))
                trash.append({"id": one["id"], "title": one.get("work") or one.get("title") or "",
                              "project": one.get("title") if one.get("title") != one.get("work") else "",
                              "removed_at": one["removed_at"]})
        trash.sort(key=lambda one: str(one["removed_at"]), reverse=True)
        _took("trash")
        # EVERY WAITING TASK (`waiting_list`) - once: one with an activity of its own is that card.
        held = {str(one.get("held")) for one in listed if one.get("held")}
        waiting = [one for one in self.waiting_list() if one["id"] not in held]
        timing["waiting"] = len(waiting)
        _took("waiting")
        # EACH ONE NEW, NOT SEEN YET (the user, 2026-11-27: "我展开之后你的side panel也要有红点notification (告诉我在哪里有
        # new addition)"): the drawer marks where they are - as the panel's button counts them.
        for one in works:
            mine = told.get(str(one["id"]))
            one["new"] = (not mine.get("seen")) if mine else (one["state"] == DONE and str(one["id"]) not in seen)
        _took("rest")
        return {"_timing": timing, "works": works, "items": items, "activity": listed, "routines": routines, "trash": trash,
                "waiting": waiting,
                "running": sum(1 for one in works if one["state"] in (STARTING, RUNNING, WAITING))
                + sum(1 for one in items if one.get("state") == "waiting"),
                "finished": sum(1 for one in works if one["state"] == DONE and str(one["id"]) not in seen
                                and str(one["id"]) not in told)
                + sum(1 for one in listed + routines + list(told.values()) if not one.get("seen")),
                # AND WHAT WAITS FOR THE USER (the user, 2026-11-25: "也记录着"): a work stopped for their answer, an item
                # waiting for their press - counted till answered.
                "asking": sum(1 for one in works if one["state"] == WAITING)
                + sum(1 for one in items if one.get("state") == "waiting")}

    def activities(self) -> List[Dict[str, Any]]:
        """THE WORK PANEL'S ACTIVITIES (agent/work/activity.py), each with what it needs now: its deliverables to open
        (from its run), its Resume while its run is still cut off, and its thing DONE OR CLOSED - two different things
        (the user, 2026-11-26: "关闭"和"完成"分开显示)."""
        store = getattr(self.app, "work_activity", None)
        if store is None:
            return []
        out = []
        things = getattr(self.app, "things", None)
        # AS ITS THING STANDS NOW, ONE RECORD (the user, 2026-11-26: "为什么当时没有放在waiting呢"; 2026-11-30: "那个override
        # rule存在的意义是什么呢" - "按这个改"): its thing waiting - on whom (the work said it), from whom, until when -
        # whatever its run ended as; never over what needs the user's own step (an answer, a review, a Resume).
        from .activity import FOR_THE_USER
        waiting = {one["id"]: one for one in self.waiting_list()}
        for one in store.listed():
            one = dict(one)
            wait = waiting.get(str(one.get("project") or "")) or waiting.get(str(one.get("todo") or ""))
            if wait and one.get("needs") not in FOR_THE_USER:
                one["needs"] = "yours" if (wait.get("waiting_on") or {}).get("on") == "you" else "others"
                one["waiting_on"] = wait["waiting_on"]
                one["held"] = wait["id"]
            run = self.app.work.run(one["run"]) if one.get("run") else None
            if run:
                handed = [item for item in (run.get("plan") or {}).get("handed") or [] if isinstance(item, dict)]
                one["deliverables"] = [{"n": n, "title": str(item.get("title") or item.get("kind") or "")[:160],
                                        "kind": str(item.get("kind") or "")} for n, item in enumerate(handed)][:8]
                one["resume"] = one.get("needs") in ("resume", "stopped") and self._resumable(run)
            thing = None
            if things is not None and one.get("project"):
                try:
                    thing = things.get(str(one["project"]))
                except Exception:
                    thing = None
            if thing:
                one["thing"] = {"title": thing.get("title") or "", "status": thing.get("status") or ""}
            if self.replied_now(one) and one.get("needs") in ("answer", "review", "resume", "stopped", "yours"):
                one["replied_ask"] = self.ask_of(one)
                one["needs"] = "replied"           # with the agent now (REPLIED)
            one["actions"] = self.actions_of(one)
            if one.get("needs") in ("answer", "review", "resume") and not one["actions"]:
                # NOTHING TO PRESS IS NOT WAITING FOR THEM (the user, 2026-11-26: "不然waiting for me 干什么呢").
                one["needs"] = "stopped"
            out.append(one)
        return out

    # -- each card follows its work, and has its buttons (the user, 2026-11-26) ------------------------------------
    def _resumable(self, run: Dict[str, Any]) -> bool:
        from .runner import INTERRUPTED, NOT_FINISHED, STALLED, STOPPED_AT_ONCE
        return str(run.get("status") or "") in (INTERRUPTED, NOT_FINISHED, STALLED, STOPPED_AT_ONCE, "failed") \
            and not self.app.work.run_going(str(run.get("id") or ""))

    def _question(self, ident: str) -> Dict[str, Any]:
        """A work's question held for the user: its status and its choices."""
        try:
            row = self.db.query_one("SELECT status, payload FROM approvals_held WHERE id = ?", (ident,))
        except Exception:
            row = None
        if not row:
            return {}
        try:
            payload = json.loads(row["payload"] or "{}") or {}
        except ValueError:
            payload = {}
        return {"status": str(row["status"] or ""),
                "choices": [str(one)[:80] for one in payload.get("choices") or [] if str(one).strip()][:4]}

    def _thing_of(self, one: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """The thing a card is of: its project or to-do - ELSE THE ONE ITS RUN IS FOR (the user, 2026-12-08: a work's
        question named its work "work_..." and stayed waiting once its thing was closed - "记事情就可以了")."""
        things = getattr(self.app, "things", None)
        if things is None:
            return None
        idents = [str(one.get(key) or "") for key in ("project", "todo")]
        if not any(ident.startswith("th_") for ident in idents) and one.get("run"):
            try:
                idents.append(self.app._thing_of_ask(self.app.work.run(str(one["run"])) or {}))
            except Exception:
                log.debug("a card's run could not be read for its thing", exc_info=True)
        for ident in idents:
            if ident.startswith("th_"):
                try:
                    found = things.get(ident)
                except Exception:
                    found = None
                if found:
                    return found
        return None

    def live_needs(self, one: Dict[str, Any], newer_of_run: bool = False) -> str:
        """WHAT THE CARD NEEDS NOW, from its work as it stands: its thing done or closed; what the user pressed stands;
        its question answered; its thing waiting; its run going, cut off, asking, waiting, done or stopped."""
        # ITS THING ENDED, FIRST - A CARD PRESSED TOO (the user, 2026-12-08: "为什么这个明明done了，还是waiting for
        # others" - "改"): "I did it" pressed, its thing done after, the card had stayed as it stood before the press.
        thing = self._thing_of(one)
        if thing is not None and thing.get("status") in ("done", "closed"):
            return "done" if thing["status"] == "done" else "closed"
        if one.get("acted"):
            return str(one.get("needs") or "done")
        if one.get("question"):
            asked = self._question(str(one["question"]))
            if asked and asked["status"] != "open":
                return QUESTION_ENDED.get(asked["status"], "closed")
            if asked:
                return "answer"
        if thing is not None and thing.get("status") == "waiting":
            return "others"
        run = self.app.work.run(one["run"]) if one.get("run") else None
        if not run:
            return str(one.get("needs") or "done")
        from .runner import DONE as RUN_DONE, INTERRUPTED, NOT_FINISHED, WAITING_ANSWER, WAITING_OTHERS
        status = str(run.get("status") or "")
        if self.app.work.run_going(str(run["id"])):
            return "running"
        if status in (INTERRUPTED, NOT_FINISHED):
            return "resume"
        if status == WAITING_ANSWER:
            return "answer" if one.get("question") else str(one.get("needs") or "answer")
        if status == WAITING_OTHERS:
            return "others"
        if status == RUN_DONE:
            if newer_of_run:
                return "done"                              # its newer card tells what came of it
            handed = (run.get("plan") or {}).get("handed") or []
            was = str(one.get("needs") or "")
            return was if was in ("review", "done") else ("review" if handed else "done")
        return "stopped"

    def card_made(self, row: Dict[str, Any]) -> Dict[str, Any]:
        """A CARD JUST MADE, AS ITS WORK STANDS NOW (the user, 2026-12-03: "所属事情关了为什么卡片还没关"): what it needs was
        read off its report, which came some time before - its thing closed or done meanwhile, its run gone on, it
        says so at once (`live_needs`), the change kept with why. The card as it is after."""
        store = getattr(self.app, "work_activity", None)
        if store is None or not row or not row.get("id"):
            return row
        try:
            now = self.live_needs(row)
        except Exception:
            log.debug("a new Work card could not follow its work", exc_info=True)
            return row
        if now == row.get("needs"):
            return row
        return store.update(row["id"], why="as its work stood when the card was made", needs=now) or row

    def refresh(self, run: str = "", thing: str = "", question: str = "", chose: str = "") -> int:
        """THE CARDS OF A WORK THAT CHANGED, MADE TO FOLLOW IT (the user, 2026-11-26: "你这件事情变了之后你应该去更新卡片
        状态") - told by the run, the thing or the question as it changes (runner `on_status`, things `on_status`,
        approvals.decide); nothing named: every card (the application started, its runs cut off). Their number."""
        store = getattr(self.app, "work_activity", None)
        if store is None:
            return 0
        rows = store.listed()
        newest_of_run: Dict[str, str] = {}
        for one in rows:                                    # newest first
            if one.get("run") and one["run"] not in newest_of_run:
                newest_of_run[one["run"]] = one["id"]
        changed = 0
        for one in rows:
            if run and one.get("run") != run:
                continue
            if thing and thing not in (str(one.get("project") or ""), str(one.get("todo") or "")) \
                    and str((self._thing_of(one) or {}).get("id") or "") != thing:
                continue
            if question and str(one.get("question") or "") != question:
                continue
            try:
                now = self.live_needs(one, newer_of_run=bool(one.get("run"))
                                      and newest_of_run.get(one["run"]) != one["id"])
            except Exception:
                log.debug("a Work card could not follow its work", exc_info=True)
                continue
            fields: Dict[str, Any] = {}
            if now != one.get("needs"):
                fields["needs"] = now
            if question and now == "answered" and chose and not one.get("chose"):
                fields["chose"] = chose[:300]
            if fields:
                why = (f"its run is {run and (self.app.work.run(run) or {}).get('status')}" if run
                       else f"its thing is {thing and (self._thing_of(one) or {}).get('status')}" if thing
                       else "its question was answered" if question else "looked at again")
                store.update(one["id"], why=why, **fields)
                changed += 1
        return changed

    def actions_of(self, one: Dict[str, Any]) -> List[Dict[str, Any]]:
        """EACH CARD THAT WAITS FOR THE USER, ITS BUTTONS (the user, 2026-11-26: "这些waiting for you, 我应该都有选项让我
        怎么操作吧"): an answer - its choices, words, not needed; a result to look at - looks good (or "I did it" for one
        that is theirs to do), what to change, not needed; cut off - Resume, not needed."""
        needs = str(one.get("needs") or "")
        if self.replied_now(one):
            return []                                  # replied: its chat alone, till it asks anew
        if needs == "answer" and one.get("question"):
            asked = self._question(str(one["question"]))
            if not asked or asked["status"] != "open":
                return []
            return [{"do": "answer", "choices": asked["choices"], "words": True}, {"do": "not_needed"}]
        if needs == "review":
            theirs = "needs the user" in str(one.get("status") or "").lower() or "for you to" in str(
                one.get("title") or "").lower()
            return [{"do": "accept", "label": "I did it" if theirs else "Looks good"},
                    {"do": "changes", "words": True}, {"do": "not_needed"}]
        if needs in ("resume", "stopped"):
            out = [{"do": "resume"}] if one.get("resume") else []
            return out + [{"do": "not_needed"}] if (out or needs == "resume") else out
        # A WAIT ON THEM, OR ON SOMEONE ELSE (the user, 2026-12-03: "一起改" - such a card had no button at all, not even
        # its chat): their part done - "I did it", the thing waiting on what is left; or not needed - the thing closed.
        if needs == "yours" and one.get("held") and one.get("thing"):
            return [{"do": "did_mine", "label": "I did it"}, {"do": "not_needed"}]
        if needs == "others" and one.get("held") and one.get("thing"):
            return [{"do": "not_needed"}]
        return []

    @staticmethod
    def ask_of(one: Dict[str, Any]) -> str:
        """WHAT A CARD ASKS OF THE USER NOW, as one key - what it needs, its question, its run, and of a wait the parts
        on the user: a reply is to this ask; a new one (a new question, a new result, a new part theirs) is asked anew."""
        wait = one.get("waiting_on") or {}
        mine = sorted(str(part.get("label") or "") for part in wait.get("parts") or [] if part.get("on") == "you")
        needs = str(one.get("needs") or "")
        needs = "replied-to" if needs == "replied" else needs
        return "|".join([needs, str(one.get("question") or ""), str(one.get("run") or ""), *mine])

    def replied_now(self, one: Dict[str, Any]) -> bool:
        """THE USER REPLIED TO WHAT THE CARD ASKS NOW (the user, 2026-12-03: "我回复了某个按钮之后，agent可以之后慢慢处理
        ... 剩下的只有chat about this"): its buttons gone, what they replied shown."""
        replied = one.get("replied") or {}
        return bool(replied) and replied.get("ask") == self.ask_of(one)

    def act(self, ident: str, action: str, text: str = "") -> Dict[str, Any]:
        """WHAT THE USER PRESSED ON A CARD - A REPLY HANDED TO THE AGENT (the user, 2026-12-03: "我回复了某个按钮之后，
        agent可以之后慢慢处理，你那个按钮卡片上要标出我已经回复了什么 ... 后面agent把卡慢慢关什么的无所谓"): their words given
        to its thing and the work step woken - it judges what comes of them, closing it or not; an answer to its question
        and a Resume carried out as before. The card keeps what they replied, its buttons gone till it asks anew; kept as
        a lesson (2026-11-26)."""
        store = getattr(self.app, "work_activity", None)
        one = store.get(ident) if store is not None else None
        if one is None:
            return {"done": False, "said": "no such card"}
        text = " ".join(str(text or "").split())[:2000]
        shown = next((card for card in self.activities() if card.get("id") == ident), dict(one))
        if self.replied_now(shown) or shown.get("replied_ask"):
            return {"done": False, "said": f"Already replied on this card: {(one.get('replied') or {}).get('words')}. "
                                           "Anything more is said in the chat about it (update_thing with its thing)."}
        thing = self._thing_of(one)
        said: Dict[str, Any] = {"done": True}
        needs = str(one.get("needs") or "")
        # HANDED FIRST, THE REPLY KEPT AFTER (the user, 2026-12-05, "B"): the card shows the reply the moment it is pressed
        # by the page alone (notes.js SIDE_ACT_PENDING), so the press is carried out here, in the request - a question
        # answered, a run carried on or let go, its thing woken, all quick - and only once it is done is the reply kept.
        # Never "replied" kept with nothing handed: the application closed midway, nothing is kept and the card is as it
        # was; not done, the card keeps its buttons and says why (`handed_failed`), and the page is told.
        carry: Optional[Any] = None
        if action == "answer":
            if not one.get("question") or not text:
                return {"done": False, "said": "Say your answer - a choice, or in words."}
            settled = self._question_settled(str(one["question"]))
            if settled:
                return {"done": False, "said": settled}
            question = str(one["question"])
            carry = lambda: self.app.approvals.decide(f"held:{question}", True, text)   # noqa: E731
            needs, chose = "answered", text
        elif action == "not_needed":
            chose = "Not needed"
            carry = lambda: self._not_needed(one, thing, chose)                         # noqa: E731
            if thing is None and not one.get("question"):
                needs = "closed"                       # nothing to hand it to: its run let go is all
        elif action in ("accept", "did_mine"):
            if thing is None:
                return {"done": False, "said": "No thing of its own to tell."}
            label = next((act.get("label") for act in self.actions_of(shown) if act.get("do") == action), "")
            chose = text or label or ("I did it" if action == "did_mine" else "Looks good")
            if action == "did_mine":
                from ..work_stage.waits import parts_of
                mine = [part["label"] for part in parts_of(thing.get("waiting") or {}) if part.get("on") == "you"]
                words = f"{chose} - my part is done ({'; '.join(mine)})" if mine else chose
            else:
                words = f"{chose} (on what was made)"
            carry = lambda: self._hand(thing, words)                                    # noqa: E731
        elif action == "changes":
            if not text:
                return {"done": False, "said": "Say what to change."}
            said = self._changes(one, thing, text)
            if not said.get("done"):
                return said
            needs, chose = "running", f"Changes: {text}"
        elif action == "resume":
            run = self.app.work.run(one["run"]) if one.get("run") else None
            if not run or not self._resumable(run):
                return {"done": False, "said": "Its run cannot be carried on now."}
            unit = self.app.experience.unit(run["unit_id"])
            if unit is None:
                return {"done": False, "said": "Its project is gone."}
            run_id = str(run["id"])
            carry = lambda: self.app.work.continue_run(run_id, unit)                    # noqa: E731
            needs, chose = "running", "Resume"
        else:
            return {"done": False, "said": f"no such action: {action}"}
        ask = self.ask_of(shown)
        failed = self._carried(carry)
        if failed:
            log.warning("a press on Work card %s (%s) was not carried out: %s", ident, chose, failed[:300])
            store.update(ident, why=f"the user's press not carried out: {failed[:200]}",
                         handed_failed={"at": datetime.now(timezone.utc).isoformat(), "chose": chose[:300],
                                        "said": failed[:300]})
            return {"done": False, "said": failed}
        at = datetime.now(timezone.utc).isoformat()
        store.update(ident, why=f"the user: {chose}", needs=needs, chose=chose[:300],
                     replied={"do": action, "words": chose[:300], "at": at, "ask": ask},
                     acted={"do": action, "text": text, "at": at}
                     if action not in ("changes", "resume") else one.get("acted") or None,
                     handed_failed=None)
        lessons = getattr(self.app, "lessons", None)
        if lessons is not None:
            try:
                lessons.the_user_did("work_card", f"On the Work card \"{one.get('work') or one.get('title')}\" "
                                                  f"({one.get('needs')}), the user chose: {chose}.", ident)
            except Exception:
                log.debug("the user's press could not be kept as a lesson", exc_info=True)
        return said

    def _question_settled(self, question: str) -> str:
        """A WORK'S QUESTION NO LONGER WAITING - answered or let go already: said how (approvals `_settled`); "" while it
        waits."""
        try:
            row = self.db.query_one("SELECT status FROM approvals_held WHERE id = ?", (question,))
        except Exception:
            return ""
        if row is None or row["status"] == "open":
            return ""
        settled = getattr(self.app.approvals, "_settled", None)
        return (settled("held", question) if callable(settled) else "") or "It no longer waits for an answer."

    def _not_needed(self, one: Dict[str, Any], thing: Optional[Dict[str, Any]], chose: str) -> Dict[str, Any]:
        if one.get("question"):
            self.app.approvals.decide(f"held:{one['question']}", False)    # its thing told by the declining
        elif thing is not None:
            self._hand(thing, chose)
        # ITS RUN, PAUSED FOR THE USER, ENDED TOO (the user, 2026-11-29: "拒绝或者不拒绝应该都会wake") - not left
        # "waiting for you" for good.
        let_go = getattr(self.app.work, "let_go", None)
        if one.get("run") and callable(let_go):
            try:
                let_go(str(one["run"]), "the user said it is not needed")
            except Exception:
                log.debug("a run said not needed could not be let go", exc_info=True)
        return {"done": True}

    @staticmethod
    def _carried(carry: Any) -> str:
        """THE PRESS CARRIED OUT (`act`): "" when done, else why not."""
        try:
            done = carry() if carry is not None else None
        except Exception as exc:
            log.warning("a press on a Work card could not be carried out", exc_info=True)
            return str(exc) or type(exc).__name__
        if isinstance(done, dict) and (done.get("done") is False or done.get("error")):
            return str(done.get("said") or done.get("error") or "it could not be done")
        return ""

    def _hand(self, thing: Dict[str, Any], words: str) -> None:
        """THE USER'S REPLY ON A CARD, GIVEN TO ITS THING as their word in the chat is (things/chat_tools.py update_thing):
        on its board, and the work step woken to take it up."""
        board = getattr(self.app, "things_board", None)
        if board is not None:
            board.append(thing["id"], "user's word", "The user replied on its Work card", words=words)
        stage = getattr(self.app, "work_stage", None)
        # A THING OF THE CHAT: its work carried on with the reply at once, the work step not woken; ONE IN THE BACKGROUND:
        # only marked, the work step judges (the user, 2026-12-08: "所有聊天work，可以直接接着跑。所有后台work, 都先交给
        # 工作步骤").
        if self.owns(str(thing["id"])) and self._stage_takes():
            said = stage.from_chat(str(thing["id"]), str(thing.get("title") or ""),
                                   f"THE USER REPLIED ON ITS WORK CARD: {words}")
            if not said.get("error"):
                return
        woken = getattr(stage, "on_woken", None)
        why = f"the user replied on its Work card: {words[:600]}"
        if callable(woken):
            woken(thing["id"], why)
        elif getattr(self.app, "things", None) is not None:
            self.app.things.wake(thing["id"], why, by="the user, in the Work panel", open_it=False)

    def _changes(self, one: Dict[str, Any], thing: Optional[Dict[str, Any]], text: str) -> Dict[str, Any]:
        """WHAT TO CHANGE, SAID ON A RESULT: its thing open again for its work session with the user's words - or, a
        work with no thing, its run carried on with them."""
        things = getattr(self.app, "things", None)
        if thing is not None and things is not None:
            from .activity import _clip as clip
            things.update(thing["id"], by="the user, in the Work panel", status="open", **{"class": "session"}, urgent=True,
                          why=clip(f"the user looked at what was made and wants changes: {text}", 400),
                          instruction=clip(f"The user looked at what was made for this and wants changes: \"{text}\". "
                                           "Make them, from what was made.", 1500),
                          word_at=datetime.now(timezone.utc).isoformat())
            stage = getattr(self.app, "work_stage", None)
            try:
                if stage is not None:
                    stage.after_pictures_round({"changes": thing["id"]})
            except Exception:
                log.debug("the work stage could not be set going for the changes", exc_info=True)
            return {"done": True}
        run = self.app.work.run(one["run"]) if one.get("run") else None
        if not run:
            return {"done": False, "said": "Nothing to carry on with these changes."}
        unit = self.app.experience.unit(run["unit_id"])
        if unit is None:
            return {"done": False, "said": "Its project is gone."}
        started = self.app.work.continue_run(run["id"], unit, instruction=text)
        if started.get("error"):
            return {"done": False, "said": str(started["error"])[:300]}
        return {"done": True}

    #: Of a routine's earlier results, so many shown under its card at most.
    ROUTINE_RUNS_SHOWN = 50

    def _routines(self, cards: List[Dict[str, Any]], going: set) -> List[Dict[str, Any]]:
        """Every routine going or paused (agent/routines.py `listed`), each its card of results or, none yet, the routine
        itself ("seen": nothing new); then those removed whose results are kept. In the routines' order."""
        by_routine = {str(one["routine"]): one for one in cards}
        out: List[Dict[str, Any]] = []
        routines = getattr(self.app, "routines", None)
        for one in (routines.listed() if routines is not None else []):
            card = by_routine.pop(str(one["id"]), None)
            if card is None:
                card = {"id": "", "routine": one["id"], "work": one["title"], "seen": True, "runs": [],
                        "needs": "", "routine_waiting": True, "at": "",
                        **({"routine_going": True} if str(one["id"]) in going else {})}
            card.update(routine_repeats=one.get("repeats") or card.get("routine_repeats") or "",
                        routine_state="paused" if one.get("paused") else card.get("routine_state") or "",
                        routine_next=one.get("next") or "", routine_how=one.get("how") or "")
            out.append(card)
        return out + list(by_routine.values())

    def _one_card_a_routine(self, activities: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """A ROUTINE'S RESULTS ON ONE CARD (the user, 2026-11-26: "定期任务所有的汇报collapose在一个work下，只是不同时间有不同的
        结果"): its newest result the card - how often it runs, paused or removed - its earlier ones under it ("runs"),
        newest first; seen only when all of them are."""
        out: List[Dict[str, Any]] = []
        cards: Dict[str, Dict[str, Any]] = {}
        for one in activities:                           # the newest first
            routine = str(one.get("routine") or "")
            if not routine:
                out.append(one)
                continue
            card = cards.get(routine)
            if card is None:
                card = cards[routine] = dict(one, runs=[])
                try:
                    from ...scheduler.core.recurrence import describe
                    task = self.app.scheduler.store.get(routine)
                    if task is not None:
                        card["routine_repeats"] = describe(task.recurrence or {})
                        card["routine_state"] = {"disabled": "paused", "cancelled": "removed"}.get(task.status, "")
                        card["work"] = task.title
                except Exception:
                    log.debug("a routine could not be read for its card", exc_info=True)
                out.append(card)
                continue
            card["seen"] = bool(card.get("seen")) and bool(one.get("seen"))
            if len(card["runs"]) < self.ROUTINE_RUNS_SHOWN:
                card["runs"].append({key: one.get(key) for key in ("id", "at", "title", "say", "status", "told",
                                                                  "report_at", "needs")})
        return out

    #: The works done that the user has seen in the tab (internal setting), the newest kept.
    SEEN_KEY, SEEN_MOST = "work_done_seen", 300

    def _seen(self) -> List[str]:
        try:
            said = self.app.config.get(self.SEEN_KEY, None) or []
        except Exception:
            return []
        return [str(one) for one in said] if isinstance(said, list) else []

    def seen(self) -> int:
        """The Work tab opened: every work done now counted as seen - its count goes. How many were new."""
        done = [str(one["id"]) for one in self.ongoing()["works"] if one["state"] == DONE]
        before = self._seen()
        new = [one for one in done if one not in before]
        if new:
            self.app.config.set(self.SEEN_KEY, (before + new)[-self.SEEN_MOST:], internal=True)
        store = getattr(self.app, "work_activity", None)
        return len(new) + (store.seen_all() if store is not None else 0)

    def explained(self, said: Dict[str, Any]) -> Dict[str, Any]:
        """ITS STRUCTURED EXPLANATION (the user, 2026-11-24: "ongoing work 要解释清楚context和前因后果，并且我这步的目的和影响
        （structured explanation)"): background, where it stands now, what you do, its purpose, its effect - from its own
        records (what was asked, its project, its steps, where it stands, what it made), in the display language."""
        w = lambda template, *values: _words(self.app, template, *values)     # noqa: E731
        point = lambda head, text: {"head": w(head), "text": _clip(text, 300)}  # noqa: E731
        state = str(said.get("state") or "")
        background = [point("Asked in the chat", said.get("asked"))] if said.get("asked") else []
        if said.get("project"):
            background.insert(0, point("Project", said["project"]))
        background += [point("Earlier step", one.get("what")) for one in (said.get("rounds") or [])[-3:-1]
                       if one.get("what")]
        now = [point(SIDE_STATES.get(state, state or "Starting"),
                     said.get("step") if state == RUNNING else said.get("why") or "")]
        if said.get("steps"):
            now.append(point("Steps so far", str(said["steps"])))
        you_do = {WAITING: [point("Your part", said.get("why") or ""),
                            point("Where to answer", w("Press it in Ongoing work, or answer in this panel's chat"))],
                  DONE: [point("Your part", w("Open what it made and check it"))],
                  STOPPED: [point("Your part", w("Nothing - ask again in the chat if it is still wanted"))]}.get(
            state, [point("Your part", w("Nothing now - you are told when it is done"))])
        made = ", ".join(one.get("title") or "" for one in said.get("deliverables") or [] if one.get("title"))
        effect = [point("It made", made)] if made else [point("When it ends", w(
            "what it made comes back to you to check - nothing is sent or published by it"))]
        parts = [("Background", background), ("Where it stands now", now), ("What you do", you_do),
                 ("Its purpose", [point("What it is for", said.get("asked"))] if said.get("asked") else []),
                 ("Its effect", effect)]
        return {"headline": str(said.get("title") or ""), "asked": you_do[0]["text"] if you_do else "",
                "parts": [{"label": w(label), "points": [one for one in points if one["text"] or one["head"]][:6]}
                          for label, points in parts if points]}

    def one(self, ident: str) -> Optional[Dict[str, Any]]:
        """ONE OF THEM, OPENED: what was asked, its steps (its own conversation, and the run's turns), its references
        judged, its deliverables."""
        row = self._row(ident)
        if row is None:
            return None
        said = self.state(row)
        run = self.app.work.run(said["run"]) if said.get("run") else None
        plan = (run or {}).get("plan") or {}
        said["rounds"] = [{"n": one.get("n"), "what": _clip(one.get("objective"), 600), "progress": one.get("progress"),
                           "at": one.get("at")} for one in plan.get("rounds") or [] if isinstance(one, dict)][-40:]
        try:
            from ..work_stage.references import summary
            said["references"] = summary(plan.get("references"))
        except Exception:
            said["references"] = {}
        messages = []
        if row.get("thread"):
            try:
                messages = [{"role": one["role"], "text": str(one.get("content") or ""), "at": one.get("created_at")}
                            for one in self.app.conversations.messages(row["thread"], limit=None)
                            if one.get("role") in ("user", "assistant")][-60:]
            except Exception:
                messages = []
        said["messages"] = messages
        said["explained"] = self.explained(said)
        # ITS OWN CHAT, KEPT (agent/work/waiting_items.py; the user, 2026-11-24): shown again when its panel opens.
        items_of = getattr(self.app, "ongoing_items", None)
        said["chat"] = items_of.chat_messages(ident) if items_of is not None else []
        return said

    # -- a task asked in the chat: its button and its progress ---------------------------------------------------------
    def tasks(self) -> List[Dict[str, Any]]:
        """THE BUTTONS UNDER THE PANEL'S COLLAPSE TAB, oldest first - its few words, its title, where it stands (each
        state its colour), what it waits for. A task that is a thing: shown till the user closes it (the user,
        2026-11-29: "只能用户自己关掉"), whatever it stands at; one from before: while it goes."""
        out = []
        for row in self.db.query("SELECT * FROM chat_works WHERE removed_at = '' AND panel_closed = '' AND "
                                 "from_chat != '' AND routine = '' ORDER BY created_at"):
            row = dict(row)
            if not row.get("thing") and row.get("done_told"):
                continue
            try:
                said = self.state(row)
            except Exception:
                log.debug("a task's state could not be read", exc_info=True)
                continue
            if not row.get("thing") and said["state"] not in (STARTING, RUNNING, WAITING):
                continue
            out.append({"id": said["id"], "label": said.get("label") or _clip(said["title"], 12),
                        "title": said["title"], "state": said["state"],
                        "now": str(said.get("why") or said.get("step") or ""), "began": said["began"],
                        "closable": bool(row.get("thing"))})
        return out

    def task_of_run(self, run_id: str) -> str:
        """The task still going whose run this is - its id, "" when it is none's (a session's, a routine's)."""
        run_id = str(run_id or "")
        if not run_id:
            return ""
        stage = getattr(self.app, "work_stage", None)
        from ..work_stage.sessions import from_chat
        for row in self.db.query("SELECT * FROM chat_works WHERE done_told = '' AND from_chat != '' AND routine = ''"):
            if row["thing"] and not row["draft_id"]:
                session = (stage.sessions.get(row["thing"]) if stage is not None else None) or {}
                if run_id == str(session.get("run") or "") or run_id in (session.get("runs") or []):
                    # THE CHAT'S STRETCH OF IT ALONE (the user, 2026-12-04: "chat发起的work放在work session里，这个是后台
                    # 工作吧" - "做1"): a thing asked in the chat once, woken since by the background (a wait, the
                    # state step, a card's answer), is the background's - its clicks in Approvals, counted there.
                    return str(row["id"]) if from_chat(session) else ""
                continue
            draft = self.app.drafts.get(row["draft_id"]) or {}
            if str(draft.get("run_id") or "") == run_id or (
                    not draft.get("run_id") and self._run_after(draft) == run_id):
                return str(row["id"])
        return ""

    def progress(self, ident: str, since: int = 0) -> Optional[Dict[str, Any]]:
        """ITS PROGRESS, AS A COMMAND LINE SHOWS IT (the user, 2026-11-29: "类似于CLI一样的任务运行progress,（每个stage都有
        step的记录）"): where it stands, and its run's own lines after `since` - each a step, or the start of a stage (the
        contract, a turn, a round, the final review) under which the steps after it go. Read only: nothing here is said
        to it. None for no such work."""
        row = self._row(ident)
        if row is None:
            return None
        said = self.state(row)
        out = {key: said.get(key) for key in ("id", "title", "label", "asked", "state", "why", "step", "run",
                                              "began", "deliverables", "report", "resume", "asks", "waiting_on",
                                              "thing", "waiting_for")}
        out["closable"] = bool(row.get("thing"))
        out["said_here"] = self._said_list(row)
        out["resources"] = self.resources(row)
        out["workdir"] = self._workdir(said.get("run"))         # its folder, shown on hovering its icon - "" none yet
        out["workdir_name"] = str(row.get("workdir_name") or "")
        out["lines"], out["last"] = [], int(since or 0)
        if said.get("run"):
            try:
                live = self.app.work.live(said["run"], since=int(since or 0)) or {}
            except Exception:
                log.debug("a task's run could not be read", exc_info=True)
                live = {}
            lines = []
            for one in (live.get("events") or [])[-PROGRESS_LINES:]:
                detail = one.get("detail") or {}
                lines.append({"seq": int(one.get("seq") or 0), "at": str(one.get("at") or ""),
                              "who": str(one.get("who") or ""), "kind": str(one.get("kind") or ""),
                              "text": _clip(one.get("text"), PROGRESS_CHARS),
                              "stage": bool(one.get("kind") == "milestone" and detail.get("stage")),
                              # ITS WHOLE, for the line opened - the instruction given to the agent among them
                              **({"full": str(detail["full"])[:PROGRESS_FULL]} if detail.get("full") else {}),
                              # A TOOL AS THE CLI SHOWS IT (runner._cli_view; the user, 2026-12-12: "做第一步和第二部")
                              **({"cli": detail["cli"]} if isinstance(detail.get("cli"), dict) else {})})
            out["lines"] = lines
            # ITS TO-DO LIST, SHOWN AS ITS STATUS (runner.todos_view; the user, 2026-12-12: "能不能维持一个状态栏")
            out["todos"] = live.get("todos") if isinstance(live.get("todos"), dict) else None
            out["last"] = max([int(since or 0), int(live.get("last") or 0), *[one["seq"] for one in lines]])
        return out

    # -- said in its panel (the user, 2026-11-30: "展开之后是类似claude cli的机制，用户可以直接回复打字，可以随时中断，有什么
    # waiting的用户直接在内部chat里回") -----------------------------------------------------------------------------------
    def say(self, ident: str, words: str) -> Dict[str, Any]:
        """WORDS TYPED IN A TASK'S PANEL, as into a Claude CLI session: going - its run hears them with its next step;
        waiting for an answer - they ARE the answer (its newest open question answered with them, as the user's own
        press would, and the run carried on); anything else - its thing's run carried on with them. Approving is never
        done by words: a click asked waits for its button. {"how": told | answered | carried on} or {"error": ...}."""
        row = self._row(ident)
        words = " ".join(str(words or "").split()) if "\n" not in str(words or "") else str(words or "").strip()
        if row is None or not row.get("thing"):
            return {"error": "no such task"}
        if not words:
            return {"error": "say something"}
        self._said_here(row["id"], "you", words)
        said = self._thing_state(row)
        run = str(said.get("run") or "")
        how = ""
        work = getattr(self.app, "work", None)
        telling = getattr(self.app, "tell_running_work", None)
        # THE MAIN AGENT KNOWS IT BY ITS REPORTS ALONE (the user, 2026-11-30 - "可以的"): what they said reported.
        told = PANEL_WORDS.format(words=words)
        if run and work is not None and work.run_going(run) and (
                telling(run, told, row.get("title") or "") if callable(telling) else work.tell(run, told)):
            how = "told"
        else:
            questions = [one for one in said.get("asks") or [] if one.get("kind") == "question" and one.get("key")]
            approvals = getattr(self.app, "approvals", None)
            if questions and approvals is not None:
                try:
                    done = approvals.decide(questions[-1]["key"], True, text=words)
                    how = "answered" if done.get("done") else ""
                except Exception:
                    log.info("a task's question could not be answered with the words said in its panel", exc_info=True)
            if not how:
                stage = getattr(self.app, "work_stage", None)
                carried = stage.from_chat(row["thing"], row["title"], PANEL_WORDS.format(words=words)) \
                    if stage is not None else {"error": "no work stage"}
                if carried.get("error"):
                    return {"error": str(carried["error"])[:300]}
                how = "told" if carried.get("told") else "carried on"
        self._nudged(row["id"])
        self.begin()
        return {"how": how, "task": row["id"]}

    def interrupt(self, ident: str) -> Dict[str, Any]:
        """ITS RUN STOPPED NOW, AS Esc IN A CLAUDE CLI SESSION (the user, 2026-11-30: "可以随时中断"): where it stands kept
        (its save point); words said after carry it on from there."""
        row = self._row(ident)
        if row is None or not row.get("thing"):
            return {"error": "no such task"}
        run = str(self._thing_state(row).get("run") or "")
        work = getattr(self.app, "work", None)
        if not run or work is None or not work.run_going(run):
            return {"error": "it is not running now"}
        # STOPPED NOW (WorkRuns.interrupt): carried on, in place - nothing undone.
        stopping = getattr(work, "interrupt", None)
        if callable(stopping):
            stopping(run)
        else:
            work.stop(run, now=True)
        self._said_here(row["id"], "you", "(interrupted)")
        return {"interrupted": run, "task": row["id"]}

    # -- its resources (the user, 2026-12-09: "在交流框左边，有一个resource panel, 里面是通往这个project相关位置的超链接。固定最
    # 下面一个是通往这个project的work directory的链接" - "除了固定的工作目录，剩下可以用户自己添加。比如用户选择一个图标，拉进去，
    # 就代表加上了这个item的链接"): links the user put in its panel, for the user to open - never told to its work ----------
    def resources(self, row: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Its resources as the user put them in: {"kind": "folder" | "file" | "url", "target", "name"} each."""
        try:
            listed = json.loads(row.get("resources") or "[]")
        except ValueError:
            return []
        listed = [one for one in listed if isinstance(one, dict) and one.get("target")] if isinstance(listed, list) else []
        for one in listed:                           # put in before a shortcut's name was said as the desktop says it
            if one.get("kind") == "file" and one.get("name") == _file_name(str(one["target"]), whole=True):
                one["name"] = _file_name(str(one["target"]))
        # EACH AT A PLACE OF ITS OWN, AS ON A DESKTOP (the user, 2026-12-10: "每个slot都有一个位置，可以拖动到中间的slot放下"):
        # its "slot", counted from the foot up; one with none yet at the lowest free ("default是从下往上堆叠").
        taken: set = set()
        for one in listed:
            slot = one.get("slot")
            if isinstance(slot, int) and 0 <= slot < RESOURCE_SLOTS_MOST and slot not in taken:
                taken.add(slot)
            else:
                one["slot"] = None
        for one in listed:
            if one["slot"] is None:
                one["slot"] = next(n for n in range(RESOURCE_SLOTS_MOST) if n not in taken)
                taken.add(one["slot"])
        return listed

    def resource_icon(self, ident: str, n: int) -> Optional[bytes]:
        """The nth of its resources' own icon, as the desktop shows it (the user, 2026-12-10: "显示的不是和桌面图标一样的
        东西") - or, `n` -1, its work directory's - as a PNG; None for a page, one no longer there, or none to be had."""
        from ...platform_layer.file_icons import icon_png
        if int(n) == -1:
            folder = self.workdir(ident)
            return icon_png(folder) if folder else None
        row = self._row(ident)
        listed = self.resources(row) if row is not None else []
        if not 0 <= int(n) < len(listed) or listed[int(n)].get("kind") == "url":
            return None
        return icon_png(str(listed[int(n)]["target"]))

    def resources_add(self, ident: str, items: Any) -> Dict[str, Any]:
        """Each item dropped in its panel put among its resources, once: {"path"} - a file or folder on this computer,
        as it is now - or {"url"} - a web address. {"resources": all of them, "added": how many} or {"error"}."""
        from pathlib import Path
        from urllib.parse import urlparse
        row = self._row(ident)
        if row is None:
            return {"error": "no such task"}
        listed = self.resources(row)
        have = {str(one["target"]).lower() for one in listed}
        added = 0
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict):
                continue
            entry: Optional[Dict[str, Any]] = None
            if item.get("path"):
                path = Path(str(item["path"]))
                if path.is_absolute() and path.exists():
                    entry = {"kind": "folder" if path.is_dir() else "file", "target": str(path),
                             "name": _file_name(str(path)) if path.is_file() else path.name or str(path)}
            elif item.get("url"):
                url = str(item["url"]).strip()
                parsed = urlparse(url)
                if parsed.scheme in ("http", "https") and parsed.netloc:
                    name = " ".join(str(item.get("name") or "").split())[:RESOURCE_NAME_MOST]
                    entry = {"kind": "url", "target": url[:RESOURCE_URL_MOST], "name": name or parsed.netloc}
            if entry is None or entry["target"].lower() in have:
                continue
            have.add(entry["target"].lower())
            taken = {one["slot"] for one in listed}
            listed.append(dict(entry, slot=next(n for n in range(RESOURCE_SLOTS_MOST) if n not in taken)))
            added += 1
        listed = listed[-RESOURCES_MOST:]
        self.db.execute("UPDATE chat_works SET resources = ? WHERE id = ?",
                        (json.dumps(listed, ensure_ascii=False), str(row["id"])))
        return {"resources": listed, "added": added}

    def resources_remove(self, ident: str, n: int) -> Dict[str, Any]:
        """The nth of its resources taken out (the link only - the file, the folder, the page left as they are)."""
        row = self._row(ident)
        if row is None:
            return {"error": "no such task"}
        listed = self.resources(row)
        if not 0 <= int(n) < len(listed):
            return {"error": "no such resource"}
        listed.pop(int(n))
        self.db.execute("UPDATE chat_works SET resources = ? WHERE id = ?",
                        (json.dumps(listed, ensure_ascii=False), str(row["id"])))
        return {"resources": listed}

    def resources_place(self, ident: str, slots: Any) -> Dict[str, Any]:
        """PUT WHERE THE USER DRAGGED THEM (the user, 2026-12-10): `slots` - the place of each of its resources, in their
        order, as they are seen now; a free place between them stays free."""
        row = self._row(ident)
        if row is None:
            return {"error": "no such task"}
        listed = self.resources(row)
        slots = slots if isinstance(slots, list) else []
        if len(slots) != len(listed) or len(set(map(str, slots))) != len(slots) or not all(
                type(one) is int and 0 <= one < RESOURCE_SLOTS_MOST for one in slots):
            return {"error": "its resources are not the ones you saw - look again"}
        for one, slot in zip(listed, slots):
            one["slot"] = slot
        self.db.execute("UPDATE chat_works SET resources = ? WHERE id = ?",
                        (json.dumps(listed, ensure_ascii=False), str(row["id"])))
        return {"resources": listed}

    def resources_rename(self, ident: str, n: int, name: str) -> Dict[str, Any]:
        """RENAMED BY THE USER (the user, 2026-12-09: "所有文件都允许用户单击或者ctrl F2重命名"): the nth of its resources - or,
        `n` -1, its work directory - named so in its panel; the file, the folder, the page left as they are. No name: its
        own again (the file's, the page's address, "Work directory")."""
        from urllib.parse import urlparse
        row = self._row(ident)
        if row is None:
            return {"error": "no such task"}
        name = " ".join(str(name or "").split())[:RESOURCE_NAME_MOST]
        if int(n) == -1:
            self.db.execute("UPDATE chat_works SET workdir_name = ? WHERE id = ?", (name, str(row["id"])))
            return {"workdir_name": name}
        listed = self.resources(row)
        if not 0 <= int(n) < len(listed):
            return {"error": "no such resource"}
        one = listed[int(n)]
        if not name:
            name = urlparse(str(one["target"])).netloc if one.get("kind") == "url" else \
                (_file_name(str(one["target"]), whole=one.get("kind") == "folder") or str(one["target"]))
        one["name"] = name
        self.db.execute("UPDATE chat_works SET resources = ? WHERE id = ?",
                        (json.dumps(listed, ensure_ascii=False), str(row["id"])))
        return {"resources": listed}

    def resource_place(self, ident: str, n: int) -> Dict[str, Any]:
        """Where the nth of its resources is, to be opened: {"kind", "target", "select", "program"} - a program or a
        shortcut started (`program`); a script or an installer never run by a press: its folder shown with it chosen
        (`select`). {"error"} when it is not there any more."""
        from pathlib import Path
        row = self._row(ident)
        if row is None:
            return {"error": "no such task"}
        listed = self.resources(row)
        if not 0 <= int(n) < len(listed):
            return {"error": "no such resource"}
        one = listed[int(n)]
        if one.get("kind") == "url":
            return {"kind": "url", "target": str(one["target"])}
        path = Path(str(one["target"]))
        if not path.exists():
            return {"error": "it is not there any more"}
        return {"kind": "folder" if path.is_dir() else "file", "target": str(path),
                "select": path.is_file() and path.suffix.lower() in RUNS_WHEN_OPENED,
                "program": path.is_file() and path.suffix.lower() in STARTED_WHEN_OPENED}

    def _workdir(self, run: Any) -> str:
        """Its work's folder (its run's), when it is there."""
        from pathlib import Path
        if not run:
            return ""
        try:
            rows = self.db.query("SELECT folder FROM work_runs WHERE id = ?", (str(run),))
        except Exception:
            return ""
        folder = str(rows[0]["folder"] or "") if rows else ""
        return folder if folder and Path(folder).is_dir() else ""

    def workdir(self, ident: str) -> str:
        """ITS WORK DIRECTORY, the fixed last of its resources: its run's folder - "" when it has none yet."""
        row = self._row(ident)
        if row is None:
            return ""
        return self._workdir(self._thing_state(row).get("run"))

    def decided_here(self, ident: str, how: str, words: str) -> None:
        """THE USER'S ANSWER OR CLICK, A LINE IN ITS PANEL AT ONCE (the user, 2026-11-30: "这里我已经回复了，你要迅速写一个
        user 回复了什么什么"): "answered: ...", "approved: ...", "declined: ..." - and the task carrying on meanwhile.
        Not twice: words typed in the panel are its line already."""
        row = self._row(ident)
        if row is None:
            return
        words = " ".join(str(words or "").split())
        listed = self._said_list(row)
        last = listed[-1] if listed else {}
        if how == "answered" and last.get("who") == "you" and " ".join(str(last.get("text") or "").split()) == words:
            self._nudged(row["id"])
            return
        self._said_here(row["id"], "you", f"{how}: {words}")
        if how != "declined":
            self._nudged(row["id"])

    def _said_list(self, row: Dict[str, Any]) -> List[Dict[str, Any]]:
        try:
            listed = json.loads(row.get("said_here") or "[]")
        except ValueError:
            return []
        return [one for one in listed if isinstance(one, dict)] if isinstance(listed, list) else []

    def _said_here(self, ident: str, who: str, words: str) -> None:
        """A line said in its panel: the user's ("you"), or an instruction the chat added for them ("chat")."""
        row = self._row(ident)
        if row is None:
            return
        listed = self._said_list(row) + [{"at": _now(), "who": who, "text": str(words or "")[:4000]}]
        self.db.execute("UPDATE chat_works SET said_here = ? WHERE id = ?",
                        (json.dumps(listed[-SAID_HERE_MOST:], ensure_ascii=False), str(row["id"])))

    def _nudged(self, ident: str) -> None:
        self.db.execute("UPDATE chat_works SET nudged_at = ? WHERE id = ?", (_now(), str(ident)))

    # -- the look --------------------------------------------------------------------------------------------------
    def begin(self) -> None:
        # ONLY THE APPLICATION ITSELF LOOKS (the user, 2026-12-01: "这些panel waiting, finished的时候，怎么没有音效"): a run's
        # own process (runner.CHILD_ENV) took each new stand first - told it, and played its sound where no one hears it
        if os.environ.get(CHILD_ENV):
            return
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="chat-work-look", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(LOOK_SECONDS):
            try:
                if not self.look():
                    return                                 # none open: begun again by the next one
            except Exception:
                log.warning("the work handed over from the chat could not be looked at", exc_info=True)

    def _run_after(self, draft: Dict[str, Any]) -> str:
        """The run its work began once it was started - the first of its work's runs since."""
        unit = str(draft.get("unit_id") or "")
        if not unit:
            return ""
        row = self.db.query_one("SELECT id FROM work_runs WHERE unit_id = ? AND started_at >= ? ORDER BY started_at "
                                "LIMIT 1", (unit, str(draft.get("updated_at") or "")))
        return str(row["id"]) if row else ""

    def _start_again(self, row: Dict[str, Any]) -> None:
        """A start a restart lost (LOST): its draft ready again, and started with the plan it had."""
        drafts = self.app.drafts
        draft = drafts.get(row["draft_id"]) or {}
        if not draft:
            return
        try:
            drafts._set(row["draft_id"], status="ready")
            said = drafts.start(row["draft_id"], plan=draft.get("plan") or None)
            log.info("a work from the chat started again after its start was lost: %s", said.get("run") or said)
        except Exception:
            log.warning("a work from the chat could not be started again", exc_info=True)

    def look(self) -> int:
        """Each one not told done yet: its new steps into its conversation, a wait said once, its end told once. How
        many are still open."""
        open_ = 0
        for row in self.db.query("SELECT * FROM chat_works WHERE done_told = '' ORDER BY created_at"):
            row = dict(row)
            if row.get("thing") and not row.get("draft_id"):
                if self._thing_look(row):
                    open_ += 1
                continue
            said = self.state(row)
            if said.get("state") == STARTING and said.get("step") == LOST and row["id"] not in self._started_again:
                self._started_again.add(row["id"])
                self._start_again(row)
                said = self.state(row)
            if said.get("state") == RUNNING and said.get("run") and str((self.app.work.run(said["run"]) or {}).get(
                    "status") or "") == "interrupted" and not self.app.work.run_going(said["run"]):
                self._resume(said["run"])
                said = self.state(row)
            self._steps(row, said)
            if said["state"] == WAITING and row.get("waiting_told") != said.get("why"):
                self._said_waiting(row, said)
            if said["state"] in (DONE, STOPPED):
                self._said_done(row, said)
            else:
                open_ += 1
        return open_

    # (NO TASK SOUND - the user, 2026-12-20: "这个功能现在好像没什么用，直接删了": a task waiting for them or done is told in
    # the chat and by its button, heard no more.)

    def _thing_look(self, row: Dict[str, Any]) -> bool:
        """A TASK THAT IS A THING, LOOKED AT: each new stand said once in the chat it was asked in - what it waits for
        from the user, what it waits on from others, done as its run says, stopped - with a link to its progress; its
        thing done or closed, followed no more. Whether it is still followed."""
        said = self.state(row)
        state = said["state"]
        if state in (STARTING, RUNNING):
            return True
        # MORE GIVEN, ITS RUN NOT BEGUN YET (the user, 2026-12-23: "上传插件 0.0.16 is done" said again at once, twice -
        # the new word queued for room, the run read still the one that ended days before): nothing new to say till the
        # run takes the word up; its end told then.
        if said.get("queued"):
            return True
        # ALL IT COULD DO DONE FIRST, THEN ONE LIST (the user, 2026-12-04, its waits said three times in thirty seconds, a
        # list each time one more came: "不需要每多一件就给我发清单。他把自己能做好的所有东西都弄好之后给我发清单就行。因为前两张
        # 清单发给我的时候我都不能open what it handed you"): while its run still works, what it waits for is not said - each
        # click its card asks meanwhile; said once, whole, with what it handed, when the run has stopped - or stands still
        # for the user's click or answer, what it waits for unchanged WAITS_SETTLE_SECONDS (the user, 2026-12-04: "是的",
        # to: held for a click it has done what it could, else its list would never come).
        key = f"{state}:{said.get('run')}:" + (",".join(one["id"] + (f"@{one['asked_at']}" if one.get("asked_at") else "")
                                                         for one in said.get("asks") or []) if state == WAITING
                                                else str((said.get("waiting_on") or {}).get("for") or "") if state == OTHERS
                                                # DONE OR STOPPED: by what it said at its end - never by the run's
                                                # record touched after it (the user, 2026-11-30: "is done" said twice,
                                                # a minute apart) - from the record its stand was read from, once
                                                # (2026-12-04)
                                                else str(said.get("ended_key") or "")
                                                if said.get("run") else "")
        if state == WAITING and said.get("going") and row.get("waiting_told") != key:
            from .runner import WAITING as RUN_WAITING, WAITING_ANSWER
            if said.get("run_status") not in (RUN_WAITING, WAITING_ANSWER):
                self._waits_settling.pop(row["id"], None)
                return True                                  # still working
            seen = self._waits_settling.get(row["id"])
            if seen is None or seen[0] != key:
                self._waits_settling[row["id"]] = (key, time.monotonic())
                return True                                  # held for the user just now: more may come
            if time.monotonic() - seen[1] < WAITS_SETTLE_SECONDS:
                return True
        self._waits_settling.pop(row["id"], None)
        if row.get("waiting_told") != key:
            self.db.execute("UPDATE chat_works SET waiting_told = ? WHERE id = ?", (key, row["id"]))
            opens = _opens(said)                    # its instructions under its word, once it handed something
            if state == WAITING:
                words = _waiting_list(self.app, row, said)
                kind = "chat_work_waiting"
            elif state == OTHERS:
                on = said.get("waiting_on") or {}
                labels = "; ".join(one.get("label") or "" for one in on.get("parts") or []) or on.get("for")
                words = _words(self.app, "{0} is waiting on {1}", _short(row), " - ".join(
                    filter(None, [labels, on.get("until") and f"until {on['until'][:10]}"])))
                kind = "chat_work_others"
            elif state == DONE:
                words = _words(self.app, "{0} is done", _short(row)) + "\n" + self._made_line(said, "")
                kind = "chat_work_done"
            else:
                words = _words(self.app, "{0} stopped", _short(row)) + "\n" + _clip(said.get("why"), 300)
                kind = "chat_work_done"
            message = self._in_chat(row, words, kind, opens=opens)
            self._tell(row["id"], said=words, message=message, opens=opens)
        things = getattr(self.app, "things", None)
        thing = things.get(str(row.get("thing"))) if things is not None else None
        if thing is None or thing.get("status") in ("done", "closed"):
            self.db.execute("UPDATE chat_works SET done_told = ? WHERE id = ?", (_now(), row["id"]))
            return False
        return True

    def _resume(self, run_id: str) -> bool:
        """A RUN CUT OFF BY A RESTART, CARRIED ON BY ITSELF (RESUME_WORDS) from its last save point. Whether it was."""
        self._resumed[run_id] = self._resumed.get(run_id, 0) + 1
        run = self.app.work.run(run_id) or {}
        unit = None
        try:
            unit = self.app.experience.unit(str(run.get("unit_id") or ""))
        except Exception:
            log.debug("a cut-off work's project could not be read", exc_info=True)
        if unit is None:
            self._resume_failed.add(run_id)
            return False
        plan = run.get("plan") or {}
        try:
            # TOLD AGAIN WHAT THE STRETCH CUT OFF WAS GIVEN (the user, 2026-12-12: "为什么重启后的继续没带上我的要求").
            from .runner import restart_words
            said = self.app.work.continue_run(run_id, unit, instruction=restart_words(
                RESUME_WORDS, run, getattr(self.app.work, "db", None)),
                                              packages="auto", sound=False,
                                              call_task=str(plan.get("call_task") or ""))
        except Exception as exc:
            said = {"error": str(exc)}
        if said.get("error"):
            log.info("a work cut off by a restart could not go on: %s", said["error"])
            self._resume_failed.add(run_id)
            return False
        log.info("a work cut off by a restart carried on: %s", run_id)
        return True

    def _steps(self, row: Dict[str, Any], said: Dict[str, Any]) -> None:
        thread = row.get("thread")
        if not thread or not said.get("run"):
            return
        run = self.app.work.run(said["run"]) or {}
        rounds = [one for one in (run.get("plan") or {}).get("rounds") or [] if isinstance(one, dict)]
        for one in rounds[int(row.get("steps_told") or 0):]:
            try:
                self.app.conversations.add_message(
                    thread, "assistant", _words(self.app, "Turn {0}: {1}", one.get("n"), _clip(one.get("objective"), 1500)),
                    metadata={"kind": "work_step", "chat_work": row["id"]})
            except Exception:
                log.debug("a step could not be kept in the work's conversation", exc_info=True)
        if len(rounds) != int(row.get("steps_told") or 0):
            self.db.execute("UPDATE chat_works SET steps_told = ? WHERE id = ?", (len(rounds), row["id"]))
            self._tell(row["id"])

    def _in_chat(self, row: Dict[str, Any], words: str, kind: str,
                 opens: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """A MESSAGE IN THE CHAT IT WAS STARTED FROM, with a link to its panel (metadata chat_work). NONE WHILE THE AGENT
        HAS THE SCREEN (the user, 2026-11-30: "屏幕操控过程中主agent的其它消息都先别发，包括其它session返回了之类"): held,
        said once it is given back (`said_held`)."""
        control = getattr(self.app, "screen_control", None)
        if control is not None and getattr(control, "on", False) is True:
            self._held_said.append((dict(row), words, kind))
            return {}
        # A ROUTINE'S, IN THE NOTIFICATIONS (the user, 2026-12-18: "例行任务真做了事的时候，那条消息发到通知里，不进主
        # chat"): asked in no chat, it is the agent's own word - the notifications' conversation (app.notes_conversation).
        routine = bool(str(row.get("routine") or "").strip())
        where = "" if routine else str(row.get("from_chat") or "")
        if not where:
            try:
                where = self.app.notes_conversation() if routine else self.app.side_conversation()
            except Exception:
                return {}
        try:
            return self.app.conversations.add_message(where, "assistant", words,
                                                      metadata={"origin": "chat_work", "kind": kind,
                                                                "chat_work": row["id"],
                                                                **({"opens": opens} if opens else {})})
        except Exception:
            log.info("the work's word could not be said in its chat", exc_info=True)
            return {}

    def said_held(self) -> int:
        """What was held while the agent had the screen, said now - in order. How many."""
        control = getattr(self.app, "screen_control", None)
        if control is not None and getattr(control, "on", False) is True:
            return 0
        held, self._held_said = list(self._held_said), []
        for row, words, kind in held:
            self._in_chat(row, words, kind)
        return len(held)

    def _said_waiting(self, row: Dict[str, Any], said: Dict[str, Any]) -> None:
        words = _words(self.app, "{0} is waiting for you - {1}", _short(row), said.get("why") or "")
        message = self._in_chat(row, words, "chat_work_waiting")
        self.db.execute("UPDATE chat_works SET waiting_told = ? WHERE id = ?", (str(said.get("why") or ""), row["id"]))
        # ITS RESUME, TOLD AS ITS RESULT IS (the user, 2026-11-26): through the notification model. A question or a click
        # it waits on is a card of its own already (app.ask_from_work, the approvals) - not told twice.
        if said.get("resume"):
            self._notify(row, said, words, status="cut off by a restart - press Resume")
        self._tell(row["id"], said=words, message=message)

    def _said_done(self, row: Dict[str, Any], said: Dict[str, Any]) -> None:
        with self._lock:
            fresh = self._row(row["id"]) or {}
            if fresh.get("done_told"):
                return
            self.db.execute("UPDATE chat_works SET done_told = ? WHERE id = ?", (_now(), row["id"]))
        if said["state"] == DONE:
            words = _words(self.app, "{0} is done", _short(row)) + "\n" + self._made_line(
                said, _words(self.app, "Its report is in its panel."))
        else:
            words = _words(self.app, "{0} stopped", _short(row)) + "\n" + _clip(said.get("why"), 300)
        # A ROUTINE'S RUN THAT DID NOTHING (the user, 2026-12-16: "例行任务跑完如果什么都没做，就不弹窗，只在记录里留一行" -
        # "可以的"): not said in the chat, no sound, the side panel told without words - kept in its own conversation
        # below, and handed to the notification model as any run is (it decides whether that is worth telling).
        quiet = self._did_nothing(row, said)
        message = {} if quiet else self._in_chat(row, words, "chat_work_done", opens=_opens(said))
        if row.get("thread"):
            try:
                self.app.conversations.add_message(row["thread"], "assistant", words + (
                    "\n\n" + str(said.get("report") or "") if said.get("report") else ""),
                    metadata={"kind": "work_step", "chat_work": row["id"]})
            except Exception:
                log.debug("the work's end could not be kept in its conversation", exc_info=True)
        self._notify(row, said, words, status="done" if said["state"] == DONE else f"stopped: {said.get('why') or ''}")
        if quiet:
            self._tell(row["id"])
        else:
            self._tell(row["id"], said=words, message=message)

    def _made_line(self, said: Dict[str, Any], none: str) -> str:
        """"IT MADE": what its run handed - never its own report, handed as an answer (the user, 2026-12-16: '"It made" 只列
        真正做出来的文件或消息；只有它自己的报告时就不写这一行' - "可以的"); nothing else handed - its report's first lines
        (`none` with no report)."""
        made = [one for one in said.get("deliverables") or [] if one.get("title") and one.get("kind") != "answer"]
        if made:
            return _words(self.app, "It made: {0}", ", ".join(one["title"] for one in made)[:300])
        return said.get("report_lines") or _report_lines(said.get("report") or none)

    def _did_nothing(self, row: Dict[str, Any], said: Dict[str, Any]) -> bool:
        """Whether a ROUTINE's run, done, did nothing: it handed nothing but its own report, changed no file but its
        report.md in its own folder, and no card of it was approved - by its run's own record. ITS REPORT.MD IS NO
        CHANGE (the user, 2026-12-18: "判断时不算它自己的 report.md" - a routine that keeps its report there was said in
        the chat every run, having done nothing)."""
        if said.get("state") != DONE or not str(row.get("routine") or "").strip() or not said.get("run"):
            return False
        try:
            run = self.app.work.run(said["run"]) or {}
        except Exception:
            return False
        plan = run.get("plan") if isinstance(run.get("plan"), dict) else {}
        own = str(Path(str(run.get("folder") or "")) / "report.md").casefold() if run.get("folder") else ""
        changed = [one for one in plan.get("changed_files") or []
                   if str(Path(str(one))).casefold() != own]
        if not run or changed or any(
                isinstance(one, dict) and one.get("kind") != "answer" for one in plan.get("handed") or []):
            return False
        try:
            used = self.db.query_one("SELECT COUNT(*) AS n FROM action_requests WHERE run = ? AND status IN "
                                     "('approved', 'used')", (said["run"],))
        except Exception:
            return False
        return not (used and used["n"])

    def _notify(self, row: Dict[str, Any], said: Dict[str, Any], words: str, status: str = "done") -> None:
        """THE NOTIFICATION MODEL DECIDES (the user, 2026-11-26: "每个work 不管当前是什么情况，遇到用户一定要参与的时候 ... 都要
        交给notification model"): handed over as a work session's report is - its status, what it made, what was asked,
        its run - told now or kept for the next report, and an activity in the Work panel either way. Where there is no
        notification model running: one notification straight through the delivery, as before.
        A TASK ASKED IN THE CHAT: none of this - said in that chat, where it was asked (`tasks`; the user, 2026-11-29:
        "好了之后就自动删除，由agent说好了")."""
        if is_task(row):
            return
        model = getattr(self.app, "notify_model", None)
        handoff = getattr(getattr(self.app, "work_stage", None), "handoff", None)
        if model is not None and handoff is not None and getattr(model, "taking", False):
            try:
                entry = handoff.add("deliverable", {
                    "source": "chat", "project": row.get("project") or "", "project_title": row.get("project_title") or "",
                    "work_title": row.get("title") or "", "status": status, "run": said.get("run") or "",
                    "summary": _clip(said.get("report") or words, 1500),
                    "items": [{"todo": "", "text": _clip(row.get("asked"), 400)}],
                    "deliverable": [{"title": one.get("title") or "", "kind": one.get("kind") or ""}
                                    for one in said.get("deliverables") or []][:8],
                    "hints": {"waits_for_user": status != "done"},
                    "chat_work": {"id": row["id"], "conversation": row.get("thread") or ""},
                    **({"routine": row["routine"]} if row.get("routine") else {})})
                if entry is not None:
                    model.handed(entry)
                    return
            except Exception:
                log.warning("a work from the chat could not be handed to the notification model - told directly",
                            exc_info=True)
        delivery = getattr(self.app, "delivery", None)
        if delivery is None:
            return
        context: Dict[str, Any] = {"source": "chat", "source_words": _words(self.app, "Asked in the chat"),
                                   "when": row["created_at"], "todo_text": _clip(row.get("asked"), 200),
                                   "opens": [{"kind": "work", "ref": row["id"], "label": _words(self.app, "Its work")},
                                             {"kind": "draft", "ref": row["draft_id"],
                                              "label": _words(self.app, "What was asked")}]}
        if row.get("project_title"):
            context["project_title"] = row["project_title"]
        if row.get("project"):
            context["project"] = row["project"]
        metadata: Dict[str, Any] = {"context": context, "chat_work": {"id": row["id"], "conversation": row.get("thread")},
                                    "work_kind": "done" if status == "done" else "needs_you",
                                    "reason": _words(self.app, "Your agent finished what you asked in the chat.")}
        if said.get("run") and said.get("deliverables"):
            metadata["delivered"] = {"run": said["run"], "items": said["deliverables"][:6]}
        title, _, rest = words.partition("\n")
        try:
            delivery.send("agent_work", title[:200], rest, kind="info", dedupe_key=f"chat-work:{row['id']}",
                          metadata=metadata)
        except Exception:
            log.info("the work's end could not be told", exc_info=True)

    def _tell(self, ident: str, **more: Any) -> None:
        side = getattr(self.app, "side_events", None)
        if side is None:
            return
        try:
            row = self._row(ident) or {}
            # where its word was said (a routine's: the notifications', _in_chat) - else the chat it was asked in
            side.tell("ongoing", work=ident, conversation=str((more.get("message") or {}).get("conversation_id")
                                                              or row.get("from_chat") or ""),
                      **({"said": more["said"]} if more.get("said") else {}),
                      **({"opens": more["opens"]} if more.get("opens") else {}),
                      **({"message": str((more.get("message") or {}).get("id") or "")} if more.get("message") else {}))
        except Exception:
            log.debug("the side panel could not be told of the work", exc_info=True)


__all__ = ["ChatWork", "is_task", "SAID", "STARTING", "RUNNING", "WAITING", "DONE", "STOPPED", "SCHEMA"]
