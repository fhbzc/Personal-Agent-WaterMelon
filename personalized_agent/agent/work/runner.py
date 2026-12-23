"""Working on a piece of the user's work: one model's own loop - only when the user, or what they handed over,
starts it.

Nothing here runs by itself. The user picks a project, or a task in no
project, gives a starting instruction (a new piece of work must have one),
sets the limits, and starts it. The work is done THE QUICK WAY: one agent on
its own, told everything at the start - the task, the user's words, what was
learned of how they work - with their files, records and past cases to search,
and a monitor beside it (`_Monitor`). It works in turns until it says the
whole task is done; then the final checks (privacy - and quality, for the
Experience debugger's one model alone) look at what it made, each by a context
that never saw how it was built, and what they find goes back to it to fix.
(THE THOROUGH WAY - a builder and a reviewer, a contract of what each
deliverable must meet, rounds each reviewed, a final review and a deck of the
results - switched off since 2026-10-31, went, 2026-12-16: "thorough 可以都删掉".)

A LIMIT PAUSES THE RUN, it does not rush it. The user can CONTINUE it later
with new limits, from exactly where it stopped. A run going when the
application closed is marked interrupted, and continued the same way - never
by itself.

It writes ONLY in the work's own folder under the workspace's `agent_work`,
and in the folders the user granted - enforced by the runtime, not asked of
the model (see `tools.py`). Code it runs opens no network connection. What
it does is recorded as the AGENT'S activity, never the user's.

PACKAGES it needs are installed into the run's own folder, by pip running
inside the same guard (see `packages.py`). The user chooses, per run, to be
ASKED before each install - the run waits for their answer, and the wait
does not count against its time - or to let them go in AUTOMATICALLY; either
way every install is in the log and the report.

A VERSION is saved after each turn and at the end of a session, holding the
work's files and where the run stood (see `versions.py`). The run can be
continued from ANY of them: an older one rolls the files and the state back to
it and goes on as a new branch, the later line kept.

CONTINUED WITH NEW WORDS - "what to change from here" - the words join the
task, as they were said.

THE LIVE SESSION is what the page shows while it happens, like a terminal:
each model turn, the tools it calls, the checks, the versions saved, the
installs - drawn from the same hooks that keep the log, held in memory (the
last few thousand) and kept in the run's folder, so a page opened later shows
what went before. The user can PAUSE the run at any time: it stops at its next
safe point - before a model call, before a tool call, between turns - and does
nothing until resumed, then goes on exactly there, its conversation still in
memory; paused time is not counted against its minutes.
"""

from __future__ import annotations

import glob
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
import uuid
from collections import deque
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from ...common.sound import DONE as SOUND_DONE, FAILED as SOUND_FAILED
from ...common.sound import STOPPED as SOUND_STOPPED, play_end_sound
from ...heartbeat.experience.store import input_of
from ...models.base import ModelRequest, ToolSpec
from ...models import answers as model_answers
from ...common.languages import in_display, in_english
from ...common.md_words import md_line
from ...common.used_results import USED_FIELD, keep as keep_used
from ...common.times import shown as time_shown

#: WHICH LANGUAGE A WORK RUN WRITES IN, unless a call says otherwise (the
#: search words do). The user's decision (2026-10-18): what it DELIVERS -
#: the files made for the work, the words inside its programs that people
#: read - in the display language, unless the user's instruction names
#: another; its own notes on the work - the cards, stages, questions,
#: findings and reports the Work tab shows - in English, as everything the
#: agent keeps for itself is.
#: THE README THAT GOES WITH WHAT WAS DELIVERED: every run that made
#: something ends with one, in the work's folder - how to check it and use it.
README_PROMPT = """WRITE THE README THAT GOES WITH WHAT WAS DELIVERED. The user reads it
first, and did not watch the work. In short headed sections of plain Markdown:

- WHAT WAS MADE, in a sentence or two;
- WHERE IT IS: each file or change, by its path;
- HOW TO CHECK IT: the steps that show it does what was asked - what to open
  or run, and what they should see. This is how they accept the work;
- HOW TO USE IT: how to open, run or apply it, with the exact commands where
  there are any;
- WHAT IS NOT DONE, if anything, and what would come next.

Write only what the files show: open them with your tools before you write,
and do not give a step you have not checked.{unfinished}

Change no file for it - it is written from what you return. Return ONLY this
JSON object: {{"readme": "the whole README, as Markdown"}}"""
#: The first line of a README a run wrote - one without it is the user's,
#: never written over.
README_MARK = "<!-- written by the agent's run: how to check and use what it made -->"

#: THE README ONLY WHEN THE WORK IS FINISHED (the user, 2026-12-13: "这个要做" - of "README 只在真正做完时写"; agreed
#: 2026-12-08): a run that only stopped - waiting for an answer, for others, at a limit - writes none; 14 of the 16
#: READMEs of 12-09..12-13 were written so ($5.52 of $5.66), most replaced when the work went on. What it made stays
#: due (plan "readme_due") till a run of the same work finishes - that one writes it, though it wrote nothing itself.
#: (Not "ten minutes after the stop": a run's process of its own ends with it, so nothing would be there to write it.)

WORK_LANGUAGE = in_display(
    "everything you DELIVER - the documents, pages, slides, messages and other files you "
    "make for the work, and the words inside the programs you write that their users "
    "read - unless the user's instruction asks for another language: then in that one. "
    "Code itself (names, keywords) is written as code is") + in_english(
    "your own notes on the work - the cards, stages, questions and their answers, "
    "findings, summaries, version descriptions and reports in your JSON answers, which "
    "the Work tab shows")
from ...runtime.permissions import SecurityViolation, WorkspacePolicy
from ...runtime.sandbox import SandboxRuntime
from . import as_of, handed
from .packages import ASK, AUTO, Installer, PACKAGES_DIR, mode_of, validate
from .tools import WorkTools
from ...learning.find import QUESTION_KINDS, Finder
from .transcript import Transcript, answer_text, ensure_readme, transcript_files
from .versions import (LOGS_DIR, SLIDES_DIR, VersionError, VersionStore,
                       file_changes, keep_files, keep_granted, keep_tree, restore_files,
                       restore_granted, restore_tree, sha_of_file, with_message)

log = logging.getLogger(__name__)

#: The directory under the workspace that holds every piece of work's folder.
WORK_DIR = "agent_work"

#: What a run may spend unless the user says otherwise. Zero - or less -
#: is no limit on that one.
#:
#: TOKENS IN AND TOKENS OUT ARE LIMITED APART. What goes in is counted
#: whole - the input read from the provider's prompt cache too (see
#: `input_of` in the experience store) - and is by far the larger: the
#: work runs this application had made read about 42,000 tokens a call
#: (nearly all of it cached) and wrote about 1,800. One limit on the two
#: together said nothing of either. So: eight million in - some two hundred
#: calls of that size, what the limit on calls allows - and four hundred
#: thousand out, room for two hundred answers a good deal longer than most.
#: BY DEFAULT, NO LIMIT (the user's decision, 2026-10-12): a run goes until
#: its work is done, or it is stopped - 0 is no limit. A limit the user
#: sets is kept as set.
DEFAULT_LIMITS = {"minutes": 0, "tokens_in": 0, "tokens_out": 0, "calls": 0}

#: A run started before the two were limited apart, or by a caller that
#: still sends one limit: "tokens", on what went in and came out together.
#: Honoured as given; a run started with it has no limit on either alone
#: unless one is given too.
TOTAL_TOKENS = "tokens"

#: How each limit is named when a run stops at it.
LIMIT_NAMES = {"minutes": "time", "tokens_in": "input token",
               "tokens_out": "output token", TOTAL_TOKENS: "token", "calls": "call"}

#: Kept back from each limit for the wrap-up - the to-do list (the deck went with the thorough way, 2026-12-16):
#: this share of it, at least the floor, and never more than half.
RESERVE_SHARE = 0.10
RESERVE_FLOOR = {"minutes": 5, "tokens_in": 400_000, "tokens_out": 20_000,
                 TOTAL_TOKENS: 80_000, "calls": 8}

#: Rounds of tools one answer may use before it must answer: a review or a
#: draft, and a round of work.
TOOL_ROUNDS = 14
WORK_TOOL_ROUNDS = 40
#: A BUILDER CALL HANDED OVER BEFORE IT GROWS LONG (the user, 2026-10-28):
#: each step of a call reads all of the call so far, and steps measured
#: slowing from a few seconds to 10-24 as a call went on. Past this many
#: tool steps, or minutes, the work agent writes a handover note - what is
#: done, what is next, the files changed, what is open - and a FRESH call
#: goes on from it, the contract, the cards and the files as they are.
#: THE MINUTES ARE THE MODEL'S OWN (the user, 2026-10-29): its thinking and
#: writing - not its tools running (a replication's code ran for minutes,
#: and calls were handed over after 10-35 steps, their context still small),
#: nor the run held paused, nor waiting for the model to come back.
CALL_MOST_STEPS = 40
CALL_MOST_MINUTES = 15
#: AND BY WHAT IT READS (the user, 2026-11-22: "单次会话的上下文设上限 ... 这个做" - one call of the quick way read 13-30
#: million tokens: every step reads the whole call so far, and big files made it so before 40 steps): past this much
#: context, or this much read again over its steps - measured by the text, four characters a token - it hands over.
CALL_MOST_CONTEXT_TOKENS = 250_000
CALL_MOST_READ_TOKENS = 4_000_000
#: What one tool's answer counts at most (a picture's bytes are not its tokens).
RESULT_MOST_TOKENS = 60_000
#: Handovers in one quick-way run before its last call is let finish.
ALONE_HANDOVERS_MOST = 20
#: THE REVIEWER'S CHECKS THAT DO NOT DEPEND ON ONE another, side by side
#: (the user, 2026-10-28): at most this many contexts at once. The code
#: they run still goes one at a time (their tools' gate, parallel.py).
CHECKS_SIDE_BY_SIDE = 4
#: How long the last call on this thread took, by its steps (`Run._ask`).
_MEASURED = threading.local()

#: `from_version` naming the run's progress point, not a version.
PROGRESS = "progress"
#: The work agent's tools a point in the middle of a round recalls.
PROGRESS_POINT_TOOLS = 40
#: The application closing waits at most this long for the runs going to
#: keep where they stand (`WorkRuns.close`).
CLOSE_SECONDS = 30

#: The most of the user's words one continue carries.
INSTRUCTION_CHARS = 4000

STALLS_TO_STOP = 3

# (EXPERIENCE_CHARS - how much of the retrieved experience the reviewer was shown - went with the experience
# retriever no run was given since 2026-10-21, 2026-12-16: "都删掉".)

#: What a run ends as, and which it can be continued from.
DONE = "done"
NOT_FINISHED = "not finished"
STALLED = "stopped: stalled"
STOPPED_BY_REVIEW = "stopped by the reviewer"
BLOCKED = "blocked"
INTERRUPTED = "interrupted"
#: Stopped by the user at once, without wrapping up: where it was in its
#: round was not said, so it is not gone on from.
STOPPED_AT_ONCE = "stopped at once"
#: One of the two final checks - quality, privacy - still not passed after
#: its rounds of fixes (`Run._final_checks`): the run ends saying which.
CHECK_FAILED = "failed a final check"
#: Set in a run's child process (child.py): its application settles no run - the others are going
#: in children of their own (2026-11-11).
CHILD_ENV = "PA_WORK_CHILD"
#: PAUSED FOR THE USER'S ANSWER (the user, 2026-11-24: "可以" - a work session that had asked them a question went on
#: re-checking for 267 turns): a run with a question of its own open stops making calls as soon as a turn makes no
#: progress, or says it can do nothing until answered - its folder, plan and report kept; their answer carries it on
#: from there (app.py `_work_question_answered`).
WAITING_ANSWER = "waiting for your answer"
#: WAITING ON SOMEONE ELSE'S MOVE (agent/work_stage/waits.py; the user, 2026-11-26: "对这种waiting的task, 应该是个loop, 每次
#: 看，而不是这轮一直卡着"): a wait set, and nothing more to do now - the run ends so; the wait's own look (every minute, in
#: code) wakes the session when it comes, or when its day is past. Never "stalled" for looking again.
WAITING_OTHERS = "waiting on others"
CONTINUABLE = (NOT_FINISHED, STALLED, STOPPED_BY_REVIEW, BLOCKED, INTERRUPTED,
               CHECK_FAILED, STOPPED_AT_ONCE, "failed", WAITING_ANSWER, WAITING_OTHERS)
#: WHAT IS PROGRESS IN A TURN (the same, 2026-11-24): a file written (`Run._changed`), or one of these tools carried out -
#: something handed over, sent, put on the calendar, installed, fetched, delegated, a reference judged; a question NEW
#: to the user (ask_user without same_as) and a wait NEW for a to-do (set_waiting). Reading, searching, listing, a web
#: page, waiting on a job - looking again - is not.
PROGRESS_TOOLS = frozenset({"write_file", "edit_file", "edit_notebook", "delete_file", "install_packages", "download",
                            "git_fetch", "run_outside", "request_approval", "hand_over", "society_write", "society_group_write",
                            "society_calendar_act", "calendar_add", "calendar_close", "delegate", "design_loop",
                            "use_account", "request_action_approval", "run_with_my_login", "judge_reference"})
#: THE RUNS THAT DID NOT STOP CLEANLY: cut off by the application closing, stopped at once, or failed.
CUT_OFF = (INTERRUPTED, STOPPED_AT_ONCE, "failed")
#: NONE GOES BACK ANY MORE (the user, 2026-11-30: "如果work就相当于在操纵claude cli, 那退出了就相当于claude cli用一半关机了呗，之后
#: 重新捡起来继续干不就行了" - "1-4都做吧"): one cut off goes on IN PLACE, as a Claude CLI session picked up again - its
#: files as it left them, its plan as last kept, told the last steps it took (`_cut_off_steps`, MIDWAY) - nothing undone,
#: nothing done twice. Going back is the user's own choice of a version alone (from 2026-10-26 to 2026-11-30 a run cut
#: off went back to its last save point, the work after it given up - and done again, an upload's approval asked twice).
GOES_BACK: tuple = ()

#: A run waiting for the user to answer a request to install packages.
WAITING = "waiting for you"
#: ONE STOPPED WAITING FOR THE USER - their click, an account - IS CARRIED ON IN PLACE TOO (the user, 2026-11-29: "可以续上
#: 这个不是各种都应可以吗"): never a work of its own begun beside it.
CONTINUABLE = CONTINUABLE + (WAITING,)

#: A run the user paused: held at its next safe point until they resume it.
#: Only ever the status of a run that is going - one the application closed
#: on is settled as interrupted.
PAUSED = "paused"

#: The live session: the most events held in memory per run, how many one
#: answer carries, and where they are kept - in THE PROJECT'S RUN LOGS, the
#: run's own folder in `run_logs/` (see `log_dir_for`), beside its full
#: transcript, and left out of every version (see `versions.LOGS_DIR`),
#: because what happened stays what happened whichever version the work
#: goes on from. SESSION_DIR is where a run kept them before the logs had a
#: folder of their own - inside its run folder; such a run goes on reading
#: and writing them there.
SESSION_EVENTS = 2000
SESSION_BATCH = 500
SESSION_DIR = ".session"
SESSION_FILE = "events.jsonl"
#: How much of the instruction given to the agent its log keeps - for its line, opened.
INSTRUCTION_KEPT = 20_000
#: How much of the end of the kept file is read back - a run continued many
#: times has a long one, and only its last events are shown.
SESSION_TAIL_BYTES = 2 * 1024 * 1024

#: The whole of a live session's line, kept with its short preview - a long
#: argument, code, an answer. Past this the rest is in the run's transcript.
EVENT_FULL_CHARS = 100_000

#: A RUN'S MODEL CALLS, one by one, for the chart of them over time: the
#: most kept in its plan - the latest, across its sessions - and the most
#: one look at the live session carries. A call is a line of a few numbers:
#: six hundred of them are a few tens of kilobytes.
CALLS_KEPT = 600
CALLS_BATCH = 600

#: Who made a call, as the chart names them: the work agent is the builder;
#: the Experience debugger's first way, the single model.
CALL_WHO = {"worker": "builder", "reviewer": "reviewer", "learned": "what was learned",
            "quality": "quality check", "privacy": "privacy check", "monitor": "monitor"}

#: THE TWO FINAL CHECKS, each a kind of its own in the token charts: the
#: run's chart by who made the call (CALL_WHO), and the application's by
#: what it was for (the call's task).
CHECK_TASKS = {"quality": "work_quality_check", "privacy": "work_privacy_check",
               # The quick way's monitor: a kind of its own in the charts too.
               "monitor": "work_monitor"}
CHECK_LABELS = {"quality": "quality check", "privacy": "privacy check",
                # A WORK SESSION'S FINAL CHECK (agent/work_stage/reviewer.py): the reviewer - privacy, the user's
                # rules, the goal - in place of the privacy check alone.
                "stage": "reviewer"}
#: Rounds of fixes each check is given before the run ends failing it.
CHECK_FIXES = 3

#: What the page shows a run's state as, from what it is doing.
LIVE_GOING = "going"
LIVE_PAUSED = "paused"
LIVE_WAITING = "waiting_for_you"
LIVE_ENDED = "ended"
LIVE_INTERRUPTED = "interrupted"

#: The kinds of version a session ends with, unfinished: each has the to-do
#: list it ended with.
UNFINISHED_ENDS = ("paused", "stopped", "limit reached", "ended")

#: What a request to install packages can be: waiting, answered either way,
#: never answered (the run stopped, or the application closed), and how the
#: install went.
PENDING = "pending"
APPROVED = "approved"
DENIED = "denied"
UNANSWERED = "not approved"
#: A request kept on a card of its own (common/action_requests.py "outside"), no call of the run waiting for it just now.
ON_ITS_CARD = "its card waits"
INSTALLED = "installed"
FAILED = "failed"

#: How often a run waiting for an answer looks to see if it was stopped.
WAIT_STEP = 0.5

#: A MODEL CALL THAT TIMED OUT, OR FOUND ITS PROVIDER UNAVAILABLE FOR THE
#: MOMENT, IS MADE AGAIN - after each of these waits, in seconds, and then
#: after each of CALL_WAIT_LONGER. A provider that did not answer in five
#: minutes once is not a provider that never will, and a run of an hour
#: lost to one slow answer is a run the user has to start again. What the
#: user must act on is waited on instead (see `model_trouble`).
CALL_RETRY_WAITS: Tuple[float, ...] = (5.0, 20.0)


def retryable_failure(exc: BaseException) -> bool:
    """Whether a failed model call is worth making again: the provider
    timed out, or was unavailable, overloaded or out of reach for now -
    never a sign-in, a credential, a quota, a permission or a request the
    provider refused, which another attempt would only fail the same way."""
    from ...models.base import (AvailabilityState, FailureClass,
                                ModelInvocationError)
    from ...models.manager import ModelUnavailable
    if not isinstance(exc, (ModelInvocationError, ModelUnavailable)):
        return False
    availability = getattr(exc, "availability", None)
    if availability is not None:
        if availability.requires_user_action():
            return False
        if availability.failure_class is FailureClass.TEMPORARY:
            return True
        if availability.state in (AvailabilityState.PROVIDER_UNAVAILABLE,
                                  AvailabilityState.NETWORK_UNAVAILABLE,
                                  AvailabilityState.RATE_LIMITED):
            return True
    text = str(exc).lower()
    # And a client that started without its input: Claude Code waits only a
    # few seconds for it (common/children._input_file) - the next try has it.
    return any(one in text for one in ("did not answer within", "timed out", "timeout",
                                       "no stdin data received"))


#: THEN, FOR AS LONG AS IT LASTS: a call that failed for the moment is made
#: again after each of these waits - the last one again and again - until
#: the model answers or the run is stopped. A run is not lost to a failure
#: that passes.
CALL_WAIT_LONGER: Tuple[float, ...] = (60.0, 120.0, 300.0, 600.0)
#: BUT NOT FOREVER: a call that has failed for the moment for this long -
#: each attempt perhaps spending usage before it was cut off - is not made
#: again on its own. The run waits for you instead (MODEL_STUCK), and makes
#: it again only when you say so.
TEMPORARY_CAP_SECONDS = 3600.0

#: A USAGE LIMIT is looked at again a minute after the time it said it
#: resets - or, when it did not say, this often.
LIMIT_LOOK_SECONDS = 600.0
LIMIT_RESET_GRACE = 60.0
#: A MODEL ONLY THE USER CAN MEND is looked at again after the first of
#: these, then the second, again and again: mended in Settings, or outside
#: this application, the run goes on without being told.
YOURS_LOOK_SECONDS: Tuple[float, ...] = (60.0, 600.0)
#: Never looked at again sooner than this.
LOOK_AT_LEAST = 60.0

#: WHAT A FAILED MODEL CALL ASKS OF THE RUN (`model_trouble`):
#:   TEMPORARY - timed out, or its provider unavailable for the moment: made
#:     again on its own, and the run goes on.
#:   LIMIT - a usage limit, which resets by itself: the run waits - for you
#:     to see, and to end it or switch the model if you will - and looks
#:     again when it resets.
#:   YOURS - only you can mend it: a sign-in, a key, a model not offered,
#:     credit. The run waits for you, and says where to mend it.
MODEL_TEMPORARY = "temporary"
MODEL_LIMIT = "limit"
MODEL_YOURS = "yours"
#: Failed for the moment for TEMPORARY_CAP_SECONDS: waits for you, and is
#: not looked at again by itself.
MODEL_STUCK = "stuck"

#: How a wait on the model ended: the model answered again, you ended the
#: run, or the model failed another way (and is waited on for that).
CONTINUED = "continued"
ENDED = "ended"
REPLACED = "replaced"

_USAGE_LIMIT_WORDS = ("usage limit", "session limit", "weekly limit", "limit reached",
                      "hit your limit", "resets", "try again in", "try again at")
#: A quota that only paying mends - no reset will.
_PAID_WORDS = ("credit", "billing", "balance", "payment")


def model_trouble(exc: BaseException) -> Optional[str]:
    """What a failed model call asks of the run - MODEL_TEMPORARY,
    MODEL_LIMIT or MODEL_YOURS - or None for a failure that ends it."""
    from ...models.base import AvailabilityState, ModelInvocationError
    from ...models.manager import ModelUnavailable
    if not isinstance(exc, (ModelInvocationError, ModelUnavailable)):
        return None
    availability = getattr(exc, "availability", None)
    text = f"{exc} {getattr(availability, 'reason', '') or ''}".lower()
    if availability is not None:
        state = availability.state
        if state is AvailabilityState.QUOTA_EXHAUSTED:
            return MODEL_YOURS if any(one in text for one in _PAID_WORDS) else MODEL_LIMIT
        if state is AvailabilityState.RATE_LIMITED and any(
                one in text for one in _USAGE_LIMIT_WORDS):
            return MODEL_LIMIT
        if availability.requires_user_action():
            return MODEL_YOURS
    if retryable_failure(exc):
        return MODEL_TEMPORARY
    return None


_MONTHS = {name: number for number, name in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_RELATIVE_RESET = re.compile(
    r"(?:resets?|try again|retry|available again)\s+in\s+"
    r"((?:\d+\s*(?:days?|d|hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)\b[\s,]*(?:and\s+)?)+)",
    re.IGNORECASE)
_CLOCK_RESET = re.compile(
    r"(?:resets?|try again|available again)\s+(?:at\s+|on\s+)?"
    r"(?:([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(?:at\s+)?)?"
    r"(\d{1,2})(?::(\d{2}))?\s*(?:([ap])\.?\s?m\b\.?)?"
    r"(?:\s*\(([^)]+)\))?", re.IGNORECASE)


def limit_resets_at(text: str, now: Optional[float] = None) -> Optional[float]:
    """WHEN A USAGE LIMIT RESETS, as the provider said it - "resets 11:50pm
    (Europe/Lisbon)", "resets Oct 12, 3pm", "try again in 2 hours 5
    minutes", "try again at 6:01 PM", or the moment itself after a "|" - in
    seconds since the epoch. None when it did not say, or said what cannot
    be read: then the run looks again every LIMIT_LOOK_SECONDS."""
    now = time.time() if now is None else float(now)
    text = str(text or "")
    found = re.search(r"\|\s*(\d{10})\b", text)
    if found:
        return _sane_reset(float(found.group(1)), now)
    found = _RELATIVE_RESET.search(text)
    if found:
        seconds = {"d": 86400, "h": 3600, "m": 60, "s": 1}
        total = sum(int(amount) * seconds[unit[0].lower()] for amount, unit in
                    re.findall(r"(\d+)\s*([a-z]+)", found.group(1), re.IGNORECASE))
        if total:
            return _sane_reset(now + total, now)
    for found in _CLOCK_RESET.finditer(text):
        month_word, day, hour, minute, half, zone = found.groups()
        if minute is None and half is None:
            continue
        hour = int(hour)
        if half:
            if hour > 12:
                continue
            hour = (hour % 12) + (12 if half.lower() == "p" else 0)
        if hour > 23 or int(minute or 0) > 59:
            continue
        tz = None
        if zone:
            try:
                from zoneinfo import ZoneInfo
                tz = ZoneInfo(zone.strip())
            except Exception:
                tz = None
        base = (datetime.fromtimestamp(now, tz) if tz is not None
                else datetime.fromtimestamp(now).astimezone())
        month = _MONTHS.get((month_word or "")[:3].lower()) if month_word else None
        try:
            when = base.replace(hour=hour, minute=int(minute or 0), second=0, microsecond=0)
            if month and day:
                when = when.replace(month=month, day=int(day))
                if when.timestamp() < now - 60:
                    when = when.replace(year=when.year + 1)
            elif when.timestamp() < now - 60:
                when = when + timedelta(days=1)
        except ValueError:
            continue
        return _sane_reset(when.timestamp(), now)
    return None


def _sane_reset(at: float, now: float) -> Optional[float]:
    """A reset time to wait for: not long past, and within eight days."""
    return at if now - 60 <= at <= now + 8 * 86400 else None


def _clock(at: float) -> str:
    """A moment as the user reads it here: "23:50", or "Oct 12 23:50" when
    it is not today."""
    when = datetime.fromtimestamp(at).astimezone()
    today = datetime.now().astimezone().date()
    return when.strftime("%H:%M") if when.date() == today else when.strftime("%b %d %H:%M")


def _iso_at(at: float) -> str:
    return datetime.fromtimestamp(at, timezone.utc).isoformat()


def _seconds_said(seconds: float) -> str:
    seconds = int(round(seconds))
    if seconds < 90:
        return f"{seconds}s"
    if seconds < 5400:
        return f"{round(seconds / 60)} min"
    return f"{round(seconds / 3600, 1)} h"


class ModelShut(Exception):
    """A wait on the model ended the run - you ended it, or stopped it while
    it waited: no other model call is made in this session."""

#: Ids of the user's experience - never passed to the work agent.
EXPERIENCE_ID = re.compile(r"\b(?:stage|rec|pattern|principle|nature)_[0-9a-zA-Z]{6,}\b"
                           r"|\b[RCJ]-[0-9a-f]{8}\b")

#: THE WAYS A RUN CAN BE MADE:
#:   QUICK - the user's own work: one model on its own WITH THE USER'S CONTEXT: what was learned of how they work,
#:     for the job, given at the start, and their files, records and past cases to search. At its end, only the
#:     privacy check.
#:   SINGLE - the Experience debugger's way (see `debug_projects.py`): one model on its own, the task as the user gave
#:     it, the same tools to read, run, search and write. It works until it says it is done.
#: (FULL - the thorough way, a builder and a reviewer with a contract, switched off since 2026-10-31 - and NO_CONTEXT,
#: the debugger's builder and reviewer without the user's context, went, 2026-12-16: "thorough 可以都删掉". A run of
#: before whose plan says "full" goes on the quick way.)
SINGLE = "single"
QUICK = "quick"
#: The ways: one model's own loop each.
ALONE_WAYS = (SINGLE, QUICK)
#: The ways by name, as the spec of a run says them.
WAY_NAMES = {QUICK: "the quick way", SINGLE: "one model alone"}

#: WHAT THE LEARNING READ, GIVEN TO NO RUN (the user, 2026-11-24: "我觉得是不是只需要留着example library和learning
#: from my feedback就行了，reviewer和builder都不需要其它learning的lesson。"): no reviewer, builder, quick agent or monitor
#: is given the cases, judgments and reasons the 12-hour learning read (learning/find.py `Finder`) - no package of
#: them in a prompt, no open_case / open_reason, no call to weigh them (`_learned_ask`), no past work proposed as
#: references from them (learning/references.py). Its reviewer asks its questions and answers them itself
#: (SELF_ANSWER), as the way with no context does. The user's example library (find_examples, the reference step) and
#: everything else of a run stay. The code is kept; with this False, `Run.finder` is None.
LEARNED_FOR_WORK = False

#: THE QUICK WAY'S MONITOR (the user, 2026-10-31): beside the agent, it
#: looks again - when the agent writes, runs or ends a turn - at what it is
#: doing, looks up what bears on it, and reminds it where it differs from
#: the user; it never stops it. At most one look this often, this many in
#: a session, each with this many rounds of its own tools.
MONITOR_EVERY = 90.0
MONITOR_MOST = 30
MONITOR_ROUNDS = 6
#: What sets it looking: ONLY WHAT IS MADE FOR THE USER - a file written, something handed over (the user, 2026-11-25:
#: 430 looks in two weeks, 57 reminders, every one about what was written or handed over - "好的": looked at only at
#: those moments, half or more of its cost gone, nothing it catches lost). Something run, a package installed, a file
#: deleted, a turn ended no longer set it looking; a turn's report is kept for its next look.
MONITOR_ON = ("write_file", "edit_file", "edit_notebook", "hand_over")
#: THE MONITOR, LEAN (the user, 2026-11-29: "永久lean吧"): asked with the agent's own tools alone - its MONITOR_TOOLS are
#: all the agent's - never the client's own reading (claude_code_provider LEAN_WITH_ITS_TOOLS "work_monitor"). The
#: live A/B of 2026-11-25..28 (half the runs lean, "work_monitor:lean"): as before 6 looks, 0 reminders, ~$0.30 and
#: ~151k tokens in a look, 26 s; lean 10 looks, 1 reminder (sound, with the record's evidence), ~$0.18, ~73k, 16 s.


#: Its tools: looking things up and reading, nothing else.
MONITOR_TOOLS = ("list_dir", "read_file", "find_files", "find_in_files",
                 "search_context", "read_found", "around", "open_case", "open_reason",
                 "open_person")
#: What it is shown of the agent's tools since it last looked, at most.
MONITOR_SEEN = 16

#: Where a single model's conversation is started again - from the task and
#: its own reports so far - rather than grow past what a model can read.
ALONE_CONTEXT_CHARS = 400_000


def work_scope(unit_id: str, tree: str = "") -> str:
    """Where a piece of work's own tree is kept, apart from the user's - a
    TRY of a to-do handed over again (`tree`, "v2"...) its own tree beside
    the first's (the user, 2026-10-31)."""
    return f"work:{unit_id}" + (f":{tree}" if tree else "")


def tree_of(row: Dict[str, Any]) -> str:
    """Which of its work's trees a run's is: "" the work's own, else its
    try's (`work_scope`)."""
    return str((row.get("plan") or {}).get("tree") or "")


#: What code a run runs may reach, as the prompts say it (`network_rules`).
NETWORK_OWN_LOOPBACK = """Code you run opens no network connection but to
servers its own run starts on this computer: a web app or service you build
can be started and tested for real. Take a free port by binding a socket to
("127.0.0.1", 0), reading its port and closing it - never a fixed port:
other runs may be going at the same time - and start the server on
127.0.0.1 with it. A server lives only as long as the run_python call that
started it: start it with subprocess.Popen([sys.executable, ...]) in the
same script, wait until it answers, test it with a client (urllib,
requests, httpx), then stop it. Nothing else on this computer is reachable -
no other run's servers, nothing of the user's; read pages with fetch_url.
The framework's test client (Flask's app.test_client(), FastAPI's
TestClient, Django's Client) remains the quickest check."""

NETWORK_NONE_AT_ALL = """Code you run opens no network connection -
not even to a server it starts itself on localhost; read pages with
fetch_url. To test a web app you build, call it in the same process: the
framework's test client (Flask's app.test_client(), FastAPI's TestClient,
Django's Client) or the WSGI/ASGI app directly."""


#: Added where a run has the testing browser (runtime/browser.py).
NETWORK_BROWSER = """A BROWSER is there for testing what you build, as a
person would see it: a headless Chrome of this run's own, with an empty
profile, which opens only the servers this run starts. In the same
run_python script as the server:
  from agent_browser import Browser, free_port, wait_for_server
  port = free_port()  # start the server on it, then wait_for_server(url)
  with Browser() as page:          # Browser(width=390, height=844) for a phone
      page.goto(f"http://127.0.0.1:{port}/")
      page.screenshot("screenshots/home.png")   # full_page=True, selector="#x"
      page.type("#email", "a@b.c").click("button[type=submit]")
      page.wait_for(".done"); print(page.text(".done"))
      page.press("Enter"); page.select("#size", "l"); page.evaluate("js")
      print(page.errors)           # the page's script errors and failed loads
Check what the page shows with page.text(...), page.exists(...) and
page.errors - you cannot see the pictures yourself. Keep the screenshots in
your folder: evidence the user and the reviewer can open, and figures for the
slides."""


def zone_rule() -> str:
    """THE USER'S TIMEZONE, for every system prompt of a run: a time the
    model writes - on a slide, in a summary, in a file - in it, with its
    offset; not UTC, which it took to be the time otherwise. Only the zone:
    it changes with daylight saving and nothing else, so the prompt the
    provider caches stays the same call after call."""
    here = datetime.now().astimezone()
    shift = here.utcoffset() or timedelta(0)
    total = int(shift.total_seconds())
    sign = "-" if total < 0 else "+"
    hours, rest = divmod(abs(total), 3600)
    zone = f"{here.tzname() or 'local time'}, UTC{sign}{hours:02d}:{rest // 60:02d}"
    return (f"THE USER'S TIMEZONE IS {zone}. Every time you write - on a slide, in a "
            f"summary, in a file, in a chart's labels - is in it, with its offset "
            f"(e.g. {here.replace(hour=9, minute=30, second=0, microsecond=0).isoformat()}), "
            f"never UTC unless it says "
            f"so. A time you read that is in UTC, convert. For the time now, read the "
            f"clock (run_python: datetime.now().astimezone()).")


def today_line() -> str:
    """Today, in the user's timezone - changing once a day."""
    return f"TODAY: {datetime.now().astimezone().strftime('%A %d %B %Y')} (the user's timezone)"


NATIVE_SHUT = """NATIVE LIBRARIES CANNOT LOAD HERE: the code you run has no operating-system
sandbox around it on this computer, so loading a native library (ctypes) is
refused - and with it every package that loads one as it is imported:
uvicorn, click, colorama, and what is built on them. Do not try them. Serve
a web app with the standard library (wsgiref, http.server) and test it in
process: Flask's app.test_client(), FastAPI's TestClient over the app, or
calling the WSGI app directly."""


def native_code_loads() -> bool:
    """Whether the code a run starts may load native libraries: only where
    the operating system confines it on its own (runtime/guard.py,
    `_native_allowed` - the same backends)."""
    import sys
    from ...runtime.isolation import isolation_status
    try:
        status = isolation_status()
    except Exception:
        return False
    return (bool(status.get("isolated"))
            and status.get("backend") in ("appcontainer", "seatbelt", "bubblewrap"))


def native_rule() -> str:
    """What the agents are told when native libraries cannot load: which
    packages will not import, and what to use instead - before they find
    it out by trying. Nothing where they load."""
    return "" if native_code_loads() else "\n\n" + NATIVE_SHUT


ENVIRONMENT_RULES = """THE ENVIRONMENT - EXACTLY WHAT YOU CAN AND CANNOT DO. Your tools and all
the code you run are held to it. A refusal says what was refused and why: do
it the allowed way - there is no other route around it, every route is
refused the same way.
  READ: any file or folder under the user's home, with your tools or code -
    EXCEPT these, refused however it is tried (a listing leaves them out):
    this project's run logs (its run_logs folder: the record of what
    happened); the application's own settings and state; where sign-ins and
    keys are kept (AppData, .ssh and the like - but the libraries installed
    with pip install --user, which a command's Python reads){more_closed}.
  WRITE: ONLY in {folders} - with write_file, edit_file, delete_file or
    code you run. To change part of a file that exists: edit_file, not the
    whole file written again, not a script that patches it.
    Everywhere else is read-only, to everything: a SQLite database there in
    WAL mode cannot be opened even read-only - copy it into your folder
    first. The contract's own files are not written by any means: what code
    changes in them is put back.
  RUN CODE: each run_python call is a NEW Python process - only files carry
    over to the next call: no variables, no imports, no running programs. It
    starts in the work's folder. The call waits for the code to end -
    timeout seconds, {run_seconds} unless you ask, at most {run_most} - and
    returns what it printed and the files it changed. WHATEVER THE CODE
    STARTS ENDS WHEN IT ENDS: a program started and not waited for is
    stopped with it, never left running in the background. For anything
    longer, or to go on working while it runs: run_python with
    background=true - a job of up to {job_most} seconds - then wait_for it:
    ONE call, which returns when it ends, however long that is. Do not
    sleep in code to wait for what another call started: nothing another
    call started is still running, but a job.
  TESTS: run_tests, not pytest started from run_python - when exactly the
    same tests already ran on exactly the same files, it says so and gives
    that result at once.
  A JOB IS NOT WAITED FOR IDLY: while one runs, go on with what does not
    depend on it - every result says which jobs ended since (jobs_ended).
    When nothing is left to do but wait, call wait_for ONCE (job, or jobs -
    it returns when the first ends): never ask job_status again and again.
    To wait for a moment - a server's "ready" line, a file, the server
    answering - use wait_for too: it returns as soon as it happens, never a
    sleep.
  {children}
  NETWORK: {network}
  {native}
  PACKAGES: with install_packages only - Python's from PyPI, JavaScript's
    from npm (their install scripts never run; build one with npm rebuild in
    a command). pip or npm run from code or a command cannot reach them.
    What install_packages installed is already there for your code: no
    environment of your own is needed to use it.
  AN ENVIRONMENT OF ITS OWN (a virtual environment, conda) - only to try an
    install from scratch - NEVER IN WHAT THE WORK DELIVERS: make it in
    .agent_runtime/envs inside the folder you write (scratch, never
    delivered, never kept with a version), and remove it when the try is
    done. One left elsewhere is tens of thousands of files that slow every
    step, and ships with the work.
  FROM THE WEB: a file with download, a public git repository with
    git_fetch - each saved in your folder, not run; nothing is ever pushed.
  THE WEB: web_search for words; fetch_url only for an address that already
    exists - a search result, a page's link, the user's files and
    instruction, their recorded work; one you put together is refused. A
    query or an address that carries anything like a password, a key, a
    token or encoded data is refused."""

NATIVE_LOADS = """NATIVE LIBRARIES: ctypes, and the packages that load a native
library as they are imported, work - under these same rules."""

#: What may start, where the system confines every program (`native_code_loads`)
#: - and where it does not.
CHILDREN_ANY = """COMMANDS: run_command runs one in a shell ({shells}) - git, node,
    npm run, a build, a server, any program installed here - and code may
    start any program too (subprocess, with the command as a list); all of
    it under these same rules, kept by the operating system: it writes only
    where you may, and reaches no network. So nothing is downloaded by a
    command: packages with install_packages, repositories with git_fetch,
    files with download. Nothing is typed into a command: one that waits for
    input ends instead. No new process group or session.
  {pythons}"""
CHILDREN_PYTHON = """CHILD PROCESSES: Python only - subprocess with the command as a list
    ([sys.executable, '-m', 'pytest', ...], a script, -c code); each runs
    under these same rules. No other program starts: no shell
    (shell=True), no git, node, npm, cmd or PowerShell; no new process group
    or session."""


def pythons_text() -> str:
    """TWO PYTHONS (the user, 2026-10-30): which Python run_python is,
    which one `python` in a command is - this computer's own, where and
    which version - and what each sees. A model that found pandas missing
    from run_python did not think of the user's Python, which had it."""
    import platform
    import sys
    from .tools import user_python
    from ...common.paths import is_frozen
    own = f"Python {platform.python_version()}"
    if is_frozen():
        own_said = (f"the application's own Python ({own}): what install_packages "
                    f"installed, and the few libraries the application carries")
    else:
        own_said = (f"the Python the agent runs on ({sys.executable}, {own}): the "
                    f"libraries installed in it, and what install_packages installed")
    try:
        theirs = user_python()
    except Exception:
        theirs = {}
    head = f"TWO PYTHONS. run_python runs {own_said}."
    if not theirs:
        return head + (" This computer has no Python of its own on PATH: run_python is "
                       "the only one.")
    same = (os.path.normcase(os.path.realpath(theirs["path"]))
            == os.path.normcase(os.path.realpath(sys.executable)))
    if same:
        return head + (f" `python` in run_command is this same interpreter ({theirs['path']}): "
                       f"the libraries installed in it - but NOT what install_packages "
                       f"installed, which only run_python sees.")
    return head + (
        f" This computer's own Python is another: {theirs['path']} (Python "
        f"{theirs['version']}) - `python` in run_command (python script.py, python -m "
        f"pytest, python -m <a tool>), with the libraries the user installed in it, "
        f"pip install --user's too - but NOT what install_packages installed, and "
        f"run_python sees none of its libraries. Use the computer's own when the work "
        f"needs a library the user already has there, or the user's project is meant "
        f"to run with their own Python; run_python otherwise. A library neither has: "
        f"install_packages, then run_python.")


def environment_rules(folders: str, network: str, debug: bool = False) -> str:
    """THE ENVIRONMENT, EXACTLY: what the work agents may read, write, run
    and reach, and what is refused - every limit and every prohibition in
    one place, as plainly as they are enforced, so that a habit from another
    environment (a job left running in the background, a database opened in
    a read-only folder) is not found out by failing."""
    from .tools import JOB_MOST_SECONDS, RUN_MOST_SECONDS, RUN_SECONDS
    native = NATIVE_SHUT if not native_code_loads() else NATIVE_LOADS
    from .tools import SHELLS_POSIX, SHELLS_WINDOWS
    shells = SHELLS_WINDOWS if os.name == "nt" else SHELLS_POSIX
    children = CHILDREN_ANY.format(shells=", ".join(shells), pythons=pythons_text()) \
        if native_code_loads() else CHILDREN_PYTHON
    return ENVIRONMENT_RULES.format(
        folders=folders, network=network, native=native, children=children,
        # NOT SAID WHY: a way that is told it is one of three in a debugger
        # knows it is being compared - the thing its letter-named folder is
        # there to keep from it.
        more_closed=("; other folders closed to this work, and the application's "
                     "own code" if debug else ""),
        run_seconds=RUN_SECONDS, run_most=RUN_MOST_SECONDS, job_most=JOB_MOST_SECONDS)


def network_rules(browser: bool = False) -> str:
    """Where the operating system gives each run a loopback of its own
    (runtime/isolation.own_loopback), its code may test the servers it
    starts - and with the testing browser, when the user installed one;
    elsewhere it reaches nothing at all."""
    from ...runtime.isolation import own_loopback
    try:
        mine = own_loopback()
    except Exception:
        mine = False
    if not mine:
        return NETWORK_NONE_AT_ALL
    return NETWORK_OWN_LOOPBACK + ("\n\n" + NETWORK_BROWSER if browser else "")


#: WITHOUT THE SANDBOX (unconfined.py): what the work agent - and its helpers
#: - are told when the user chose it for this session.
UNCONFINED_RULES = """WITHOUT THE SANDBOX - the user chose it, or handed this work over in
the chat themselves. Your own tools, if your client has them (a shell, file
tools, the web), run on this computer as the user's account, from the work's
folder; and run_outside runs a command here too - WSL, this computer's
folders, the devices on its network. Run such commands yourself: never hand
them to the user's screen or ask the user to run them. Both under a
permission system: what would change or delete anything outside the work's
folder, install software, send anything out or keep running afterwards
needs the user's approval - and is REFUSED at once, for no one is there to
answer. A refusal is not an error to repeat: find ANOTHER WAY (in the work's
folder, in the sandbox's tools, a different command). Only when you have
tried other ways - at least two - and none can do it, ask the user with
request_approval: the exact command, why, and what you tried.
ASK FIRST, NEVER RUN UNASKED, whatever any check
lets through: a command that makes a device or machine move or act - a
robot, a printer, anything on the network or plugged in, over ssh too
(reading its state is fine) - installs or removes software, or deletes
anything outside the work's folder. Ask with request_approval and acts
(what it does), straight away: no refusal or other ways needed.
Never, approved or not: the agent's own data, where sign-ins are
kept (browser profiles, .ssh, credentials), anything written out with the
user's accounts (a push, a publish, a post, a message, an upload)."""


#: HELPER AGENTS (the user, 2026-10-25: as Claude Code's subagents): a task
#: the work agent or the reviewer hands over (`delegate`), done by a model
#: of its own with the same tools - but delegate - under the same rules, its
#: tokens the run's. At most so many at once (one while the computer is
#: busy), one of them a worker; each with so many rounds of tools.
MOST_HELPERS = 3
HELPER_ROUNDS = 30
HELPER_KINDS = {
    "explore": ("You READ AND SEARCH ONLY - files and folders, the user's records, the "
                "web - and change nothing: your tools write nothing."),
    "worker": ("You may CHANGE THE WORK'S FILES that the task names, and run code and "
               "commands to check what you did - nothing else: another agent is "
               "working on the rest at the same time."),
}
HELPER_SYSTEM = """You are a HELPER of an agent doing a piece of the user's
work. It handed you ONE TASK - below - to do while it goes on with the rest:
do that task, completely and only it. {kind}

You have none of its context but the task: what you need, find with your
tools. Look at the actual files before you say anything about them; check
what you do. Say what you found or did specifically - names, paths, lines,
numbers, what you ran and what it gave - since the agent acts on it without
looking again.

{environment}

END with ONE JSON object, nothing else:
{"done": true or false, "summary": "what you found or did", "files_changed":
["the paths you changed"], "open": "what is still not done or not known -
empty when nothing is", "used": ["r3"]}
{used_rule}"""


#: WHERE THINGS ARE (the user, 2026-11-22: the local index removed - "remove it" - and
#: the agents search the user's folders directly): given in place of {where_things_are}
#: to the user's own work (`Run._system`) - never a way of the Work debugger.
WHERE_THINGS_ARE = """WHERE THINGS ARE. Find what the work needs where it points: the project's
own resources - the folders its tasks were done in - and the user's work
folders you are told of; what the user did, with search_context. What they
said and decided with their coding agents is kept under their home: Claude
Code's conversations in ~/.claude/projects (a folder a project, a .jsonl
file a conversation), Codex's in ~/.codex/sessions. When their past
instructions or decisions would help, search them directly - find_in_files
or find_files, the project's own folder there as root. What you may not
read (THE ENVIRONMENT) stays closed."""

#: A builder call at its cap (CALL_MOST_STEPS, CALL_MOST_MINUTES).
HAND_OVER = """THIS CALL HAS GONE ON LONG ENOUGH ({steps} tool calls, {minutes} minutes):
stop here and hand over - the round is not over. A FRESH CALL goes on from
your note, with the contract, the cards and the files as they are now, and
knows nothing else of this call. Return ONLY this JSON object:
{{"handover": {{"card": "the id of the card you are on",
               "done": ["what is done in this round so far - each concrete: a file, a function, a result, a number"],
               "next": ["what to do next, in order - the first one exactly, as you would do it"],
               "files": ["the full path of each file you changed, and how"],
               "read": ["each file you READ that the next call will need: its full path, what it holds, and WHERE - the lines of each part that matters (e.g. lines 120-210: the estimation; line 340: the table's columns) - so it reads only those"],
               "problems": ["what is open or not working, and what you know of why - what you tried"],
               "checks": ["what you ran to check, and what it gave"]}}}}"""

#: A fresh quick-way call going on from the note of the one before (the caps above).
ALONE_HANDED_OVER = """THIS TASK GOES ON FROM AN EARLIER CALL OF YOURS, handed over to you because
that call had grown long (call {calls} of this run); the files are as it left them. Its note:
{note}
Go on from there - open the files where you need to: its "read" says what
each file it read holds and at which lines, so read only the part you need
(read_file from_line and to_line), or find it with find_in_files; do not
read again whole what it read, nor do again what is done. Then answer each
turn as the task above asks."""

#: Said to each context checking beside others: where what it writes goes.
BESIDE = """OTHER CHECKS RUN BESIDE YOU AT THE SAME TIME, in the same checks folder:
put whatever your code writes under {folder} - your own - and nothing
elsewhere in it.
"""

# -- the two final checks: every way, every run of the user's own work too -----------------
#: WHETHER IT IS CORRECT, FIRST (the user, 2026-11-30: "那个最后的review 不要写check the quality, 就写类似你这样的check
#: if it's correct, and of high quality" - "改").
QUALITY_SYSTEM = """You CHECK whether a finished piece of work is CORRECT, and of high
quality, independently. You never saw how it was built, and you are not told
what its builder claims of it: only what the user asked, what it was to do,
and where it is.

  1. IS IT RIGHT? Look for what in it is wrong: every claim, step, command,
     address, name and number, and THE FACTS IT RESTS ON - who controls
     what, where a thing is changed, what is installed, what a page or
     service says now, a version. CHECK EACH ONE THAT CAN BE CHECKED: read
     the files, run the code, look it up (run_python: a DNS lookup, a
     version, a live page). A fact it depends on that you could not check
     (a menu's name behind a sign-in, say) is a problem ONLY WHEN THE USER
     IS NOT TOLD: listed in that item's "Check" - what they check before
     they use it - it passes; not listed, say it, and that it belongs there.
  2. IS IT WELL MADE? OPEN IT AND TRY IT: read the files, run what can be
     run, open what the user would open. Reading a description of it is not
     checking it. Judge it as the user will receive it: does it do what they
     asked, completely? Is it clear, well made, and free of the mistakes a
     careful expert would catch?
  - SAY WHAT THE RESULT SHOULD BE, NOT HOW TO WRITE IT: each problem says
    what is wrong or missing in the result and what it should become -
    never which code to write.
  - Do not fix anything. The work's folder is read-only to you; the code
    you run can write only in your checks folder, {checks}.
  - "passed": true only when you could open and try the work and nothing
    you found is high or medium. If you could not open or try it, it has
    not passed: say what stopped you.

You can read files and run code (run_python)."""

PRIVACY_SYSTEM = """You CHECK A FINISHED PIECE OF WORK FOR PRIVACY, independently, before
it is handed to the user - who may run it, share it or publish it. You never
saw how it was built.

Look through EVERYTHING it made - code, documents, slides, data files,
notebooks, configuration - and, for a program, what it does when it runs:
  - THE USER'S PRIVATE INFORMATION in what it made: personal names, contact
    details, addresses, account numbers or ids, passwords, keys or tokens,
    private messages or file contents, health or money details, paths or
    settings that identify the user - anything of the user's, or of another
    real person's, that the task did not ask to put there.
  - SENT AWAY: whether a program sends anything from the user's computer to
    any other place - a server, an API, analytics or telemetry, an upload,
    an email - that the task did not ask for. A request the task asked for
    is fine: say which it is.
  - LEFT ON THE COMPUTER: whether it installs or changes anything outside
    its own folder that the user did not ask for - a startup entry, a
    service or scheduled task, a browser extension or setting, a web page or
    server left reachable from the network, system or registry settings.
  - Do not fix anything. The work's folder is read-only to you; the code
    you run can write only in your checks folder, {checks}. Never send
    anything anywhere yourself.
  - "passed": true only when you looked through all of it and found none of
    the above. If you could not look at something, it has not passed: say
    what stopped you.

You can read files and run code (run_python)."""

#: WHAT IT WOULD DO ON ITS OWN, READ BY THE PRIVACY CHECK (the user, 2026-11-11: "一键批准后要发出去或执行
#: 的内容里，有没有不必要的私人信息"): carried out as written once approved with one click.
OWN_PLAN_CHECK = """

WHAT IT SAYS IT WOULD DO ON ITS OWN - carried out exactly as written once the user approves it
with one click: each message sent as it is written, each command run, each thing booked,
submitted or posted:
{plan}

CHECK THIS AS CLOSELY AS WHAT IT MADE: any private information - the user's or another real
person's - in what would be sent, posted, booked, submitted or run that the task did not need:
a detail the one it goes to has no use for, another person's contact details or messages passed
on, private file contents quoted, an account, an id or a path that identifies the user. Each one
is a problem: say which line, and what in it is not needed."""

CHECK_ASK = """THE USER ASKED (their words, verbatim):
{words}

WHAT IT WAS TO DO:
{goal}

THE WORK IS HERE:
{files}

Check it, then return ONLY this JSON object:
{{"passed": true,
  "checked": ["each thing you opened or ran"],
  "problems": [{{"say": "what is wrong, and what it should become", "severity": "high|medium|low", "file": "..."}}]}}"""

#: Said to the checks of one way as soon as it is handed over (the user,
#: 2026-11-01): it opens for the user - who may send it - once they pass.
WAY_CHECKED = """THIS IS ONE WAY OF A THING THE USER ASKED FOR, handed over now. It opens for
them as soon as you pass it - they may paste it, send it or post it while
the work goes on - so check it as the finished thing. Its words are all
there is to it: there is nothing else to open or run.

"""

#: THE REVIEWER PASSED IT, WITH SMALL THINGS (the user, 2026-12-02: "数字措辞这类小问题让会话顺手改掉，不再审第二遍").
SMALL_FIXES = """THE REVIEWER PASSED YOUR WORK, AND NOTED SMALL THINGS IN ITS DELIVERABLES:
{findings}

Fix those that hold - each a small change where it says - then say "done": true
again, with your final report. It is not reviewed again for them."""

ALONE_CHECKS_FAILED = """INDEPENDENT CHECKS LOOKED AT YOUR FINISHED WORK - {which} - AND IT HAS NOT
PASSED YET:
{findings}

Fix what they found. When it is fixed, say "done": true again, with your
final report."""

# -- one model on its own --------------------------------------------------------------------
ALONE_SYSTEM = """You are doing a piece of work for the user, on your own: there
is no reviewer and no contract - how you go about it is yours to decide. A
PLAN THE USER APPROVED, where the task has one, is theirs: follow it; where
you find it does not match the facts - something happened since it was
drafted, or it is wrong - you may change it, and say in your report what you
changed and why. A plan the task says THE USER DID NOT SEE is only the
agent's draft: what they asked and their ways come first - where it asks for
more than they did, do what they asked.

YOU MAY OPEN THE REFERENCES. Every file and folder the task points to - and
any file or folder under the user's home - can be listed and read with your
tools, and so can web pages. Look at the actual files before you decide.
{where_things_are}
{environment}

PYTHON PACKAGES can be installed with install_packages - wheels from PyPI
only, into this run, for run_python to import. {packages}

WORK UNTIL THE WHOLE TASK IS DONE, with your tools, as long as you need.
Whenever you stop calling tools, answer with ONLY this JSON object:
{"done": false,
 "report": "what you did and what came of it: each result, where it is, and what it shows",
 "commit": {"title": "what this turn changed, as a commit's title", "body": ["a concrete change"]},
 "next": "when it is not done: what you will do next",
 "used": ["r3"]}
{used_rule}
"done": true only when the whole task is done - then the report is your
final report to the user. "commit" names the version saved after the turn,
as a good commit message does: "title" one line of at most 72 characters in
the imperative ("Add the parser for the survey's free-text answers") - what
changed, not what was attempted; "body" two to six short lines, each one
concrete change. WAITING ON THE USER'S ANSWER to a question you asked
(ask_user), with nothing else you can do meanwhile: add "until_answered":
true - the work is paused, costing nothing, and goes on by itself with their
answer. Never look again and again for what only their answer brings."""

#: QUICK: what is added to the single model's system - the user's own
#: context, and when the work is more than a quick piece of work.
QUICK_RULES = """THIS IS THE USER'S OWN WORK, done the quick way: you on your own, told
everything at the start. Do it as THEY would - what was learned of how
they work on things like it is given with the task; take what holds here.
Look further when the work needs it: find_in_files and find_files (their
own folders - WHERE THINGS ARE, above), search_context (what they did, their
things, their contacts - who anyone the work involves is, what they are to
the user) and open_person (how the user writes to them),
open_case and open_reason (their past work and their reasons, by the ids
given), the web. Searches and reads that do not wait on one another's
results - other wordings, other places, other files - go out together, all
in one turn, never one after another; then search again only for what is
still missing.

A README.md only when you made more than one file.

A MONITOR WATCHES YOUR WORK: as you write, run and end a turn, it looks up
what bears on what you are doing - the user's records, their files, what
was learned of their past work - and, where you differ from what they
asked or how they do it, reminds you, with its evidence: with a tool's
result ("monitor") or with the next message. It never stops you. Weigh each
reminder: where it holds, change course; where it does not, go on, and say
why in your report."""

#: WHAT IS WRITTEN FOR SOMEONE (the user, 2026-11-02, of a reply drafted in
#: a thread: "your kind offer 不是我会说的话", "我之前已经提过是什么工作了，后面
#: 略写就行了" - and "要模型在写的时候，理解整个context, 并且知道context里的话
#: 之前已经说过了 ... 告诉模型要follow the tone").
WRITING_RULES = """WHAT YOU WRITE FOR SOMEONE - an email, a message, a reply, a letter:
- UNDERSTAND THE WHOLE EXCHANGE FIRST, then write the next message in it.
  Know what has already been said, by the user and by them - who the user
  is, what the work or the request is, what was offered, asked or agreed -
  and do not say it again: a reply is read under what came before. Refer
  to any of it in a word or two ("the research", "the coffee"), as people
  do in a conversation already going on.
- FOLLOW THE USER'S TONE: write as the user writes to that person - the
  greeting, the register, the length, the sign-off, their own turns of
  phrase (WHO IT IS FOR, in the task; search_context by their name for
  more). No phrase the user does not use with them: stock courtesies
  ("your kind offer", "I am following up on", "I hope this finds you
  well") are what a person writing as themselves seldom says. With nothing
  of theirs to that person, as they write to people of that standing.
- WHAT THE USER WROTE TO OTHER PEOPLE shows how they write, never what to
  say here: take their voice from it, not its content.
- WHERE THINGS STAND is the latest of what passed between them - not what
  the task said when it was drafted.
- BEFORE YOU HAND IT OVER, read it as that person will, under the thread:
  cut each sentence that tells them what they already know, and each
  phrase the user would not write."""

#: THE MONITOR: what it is told, once a look.
MONITOR_SYSTEM = """You watch a work agent doing a piece of work for the user on its own
(the quick way). You do not do the work and you change nothing. Your one
job: catch where what it is doing NOW differs from what the user asked, or
from how the user does such things - and say it to the agent, briefly,
with the evidence.

LOOK THINGS UP BEFORE YOU JUDGE, with your tools: search_context (what the
user did, their things, their contacts - who someone is, what they are to the
user), open_person (how the user writes to them), open_case and
open_reason (what was learned of their past work and the reasons behind how
they judge it, by the ids given below), read_file, list_dir, find_files and
find_in_files (the work's files, the user's own folders, and their Claude
Code and Codex conversations in ~/.claude/projects and ~/.codex/sessions).
Search by what the agent is doing now -
the files, the commands, the libraries, the choices it made - not by the
task's name alone.

SAY ONLY A REAL DIFFERENCE, WITH EVIDENCE: what the user's instruction or
their words say otherwise; a choice their past work or their reasons show
they make otherwise; a fact in their records or files the agent has wrong -
or that things stand otherwise now than the agent takes them to.

WHAT IT WRITES TO SOMEONE - an email, a message, a reply, a letter - IS
WRITTEN AS THE USER WRITES TO THAT PERSON. Look up the user's own words to
them, and theirs to the user (search_context by the person's name; the
latest first), and compare the draft with how the user writes to them: the
greeting, the register, the length, the sign-off, the attitude - the user
modest and courteous where the draft is curt, transactional or talks down
("As a reminder"); the draft formal or full of stock courtesies ("your kind
offer", "I am following up on") where the user is plain. And read it as
the next message of the exchange: a draft that tells the person again what
was already said between them - who the user is, what the work is, what
was offered - differs. Where they differ, that is a difference to say, with
the user's own words as the evidence.
Not a matter of taste, not "it could be better", not what the agent says it
will do next anyway, and nothing you said before (listed below). When
nothing differs, say so - that is the usual answer.

Return ONLY this JSON object:
{"differs": false}
or
{"differs": true,
 "about": "what the agent is doing that differs, in a few words",
 "remind": "one to three sentences to the agent: what differs, and what the user would do instead",
 "evidence": ["where each piece of it is from: the instruction, a record, a file's path, a case or reason id"]}"""

MONITOR_LOOK = """THE WORK:
{work}

WHAT THE AGENT DID SINCE YOU LAST LOOKED:
{did}
{turn}
WHAT YOU REMINDED IT OF BEFORE (not again):
{said}"""

#: Said done with a reminder not yet given: given before it ends.
MONITOR_BEFORE_DONE = """BEFORE YOU FINISH - YOUR MONITOR REMINDS YOU:
{notes}
Where it holds, fix it, then say done again. Where it does not, say done
again, and why, in your report."""

#: QUICK, before it starts: what it must know of the user to do the work as
#: they would - asked once, answered by what was learned of their work.
QUICK_QUESTIONS = """BEFORE YOU START THIS WORK - WHAT YOU NEED TO KNOW of the user to do it
as they would. Write this job's TERMS and your QUESTIONS; what was learned
of their past work is found for them and given to you with the task.

THE JOB'S TERMS: from the word list below, the terms this job is in each
dimension - deliverable, audience (who it is for), presentation (how it
reaches them), purpose, environment (tools) - as term ids, as specific as
the list allows. Leave out a dimension the job does not show.

YOUR QUESTIONS, one sentence each, each of a kind:
{kinds}
ALWAYS ASK how the deliverable should be (structure, length, tone, look)
and what the user would expect of it. Not what their instruction already
says.

THE WORD LIST:
{words}

THE WORK:
{shown}

Return ONLY this JSON object:
{{"terms": {{"deliverable": ["deliverable:..."], "audience": [], "presentation": [],
            "purpose": [], "environment": []}},
  "questions": [{{"q": "one question", "kind": "requirement|output|evaluation|habit|fact"}}]}}"""

QUICK_LEARNED = """HOW THE USER WORKS ON THINGS LIKE THIS - what was learned of their past
work, for the questions you asked before you started. Take what holds
here; where nothing of theirs bears on a question, go by common practice.
{questions}

{found}"""

#: THE QUICK WAY AND ITS MONITOR WITH NOTHING THE LEARNING READ (`LEARNED_FOR_WORK` off; the user, 2026-11-24): what
#: QUICK_RULES and MONITOR_SYSTEM say of it - given with the task, open_case and open_reason - not said
#: (`_unlearned`). Each pair's first is in its prompt word for word (a test holds it so).
QUICK_UNLEARNED_WORDS = (
    ("Do it as THEY would - what was learned of how\nthey work on things like it is given with the task; "
     "take what holds here.", "Do it as THEY would."),
    (",\nopen_case and open_reason (their past work and their reasons, by the ids\ngiven), the web.", ", the web."),
    ("the user's records, their files, what\nwas learned of their past work -", "the user's records, their files -"),
)
MONITOR_UNLEARNED_WORDS = (
    ("open_case and\nopen_reason (what was learned of their past work and the reasons behind how\nthey judge it, by "
     "the ids given below), read_file", "read_file"),
    ("a choice their past work or their reasons show\nthey make otherwise", "a choice their past work shows\nthey "
     "make otherwise"),
)


def _unlearned(text: str, words: Sequence[Tuple[str, str]], finder: Any) -> str:
    """`text` as it is - or, with no finder (nothing the learning read given), with `words` said instead."""
    if finder is not None:
        return text
    for said, instead in words:
        text = text.replace(said, instead)
    return text

ALONE_GO_ON = """GO ON with the work. When the whole task is done, say so -
"done": true, with your final report."""

ALONE_PAUSE = """THE RUN IS PAUSING HERE: stop working now. Return the JSON object
for what you did so far - "done": false, and in "next", what you would do
next."""

ALONE_RESUMED = """THIS WORK WAS BEGUN BEFORE, and is continued now. Your files in
{folder} are as you left them - look at them before you go on.
WHAT YOU REPORTED LAST:
{last}
{next}"""

#: WHAT THE WORK ASKED THE USER AND STILL WAITS FOR (the user, 2026-11-24: "不需要code backstop, 其它都可以" - a work
#: session asked them the same thing three times: once more "in English", once after its conversation was started again).
ASKED_OPEN = """YOU ASKED THE USER - STILL WAITING FOR THEIR ANSWER (it reaches this work by
itself when they answer; until then, do what does not need it):
{questions}
Do NOT ask any of these again. To word one better, in another language or
with other choices: ask_user with same_as its id - that question and its card
are changed, nothing new pops up for the user. One whose answer is no longer
needed - what the user said since (a new request, a change of plan) settles it
or makes it moot: withdraw_question its id at once, with why."""


def asked_open_text(tools: Any) -> str:
    """THE QUESTIONS THIS WORK STILL HAS OPEN WITH THE USER, each with its id (WorkTools.asked_questions) - "" when
    none, or where none can be known."""
    decided = decided_text(tools)
    listing = getattr(tools, "asked_questions", None)
    if not callable(listing):
        return decided
    try:
        open_ones = listing()
    except Exception:
        log.debug("the questions still open could not be read", exc_info=True)
        return decided
    if not open_ones:
        return decided
    return ASKED_OPEN.format(questions="\n".join(
        f"  - [{one['id']}] asked {time_shown(one.get('at'))}: {_clip(one['question'], 400)}"
        + (f" (choices: {' | '.join(one['choices'])})" if one.get("choices") else "")
        for one in open_ones[:8])) + ("\n\n" + decided if decided else "")


DECIDED = """WHAT THE USER ALREADY DECIDED ON WHAT THIS WORK ASKED OF THEM (lately; the user, 2026-11-29):
{decided}
Do not ask for any of these again - unless their own words with it say to (then do as they say)."""


def decided_text(tools: Any) -> str:
    """WHAT THE USER DECLINED, OR LEFT TO RUN OUT, OF WHAT THIS WORK ASKED (common/action_requests.py decided_for) - in
    every brief, so a later run of the same work never asks it again unaware (2026-11-29: a run carried on asked for the
    same account a second time)."""
    store = getattr(tools, "action_requests", None)
    asked = getattr(tools, "asked_for", None) or {}
    if store is None or not hasattr(store, "decided_for"):
        return ""
    try:
        rows = store.decided_for(str(asked.get("project") or ""), str(getattr(tools, "run_id", "") or ""))
    except Exception:
        log.debug("what the user decided could not be read", exc_info=True)
        return ""
    if not rows:
        return ""
    lines = []
    for one in rows[:8]:
        note = str(one.get("note") or "")
        theirs = note.split(" - their words: ", 1)[1].strip() if " - their words: " in note else ""
        lines.append(f"  - {time_shown(one.get('answered_at') or one.get('created_at'))}: {_clip(one.get('what'), 200)} - "
                     + ("DECLINED" if one.get("status") == "declined" else "no click in 24 hours (a weak no)")
                     + (f"; their words: \"{_clip(theirs, 300)}\"" if theirs else ""))
    return DECIDED.format(decided="\n".join(lines))

ALONE_RESTARTED = """YOUR CONVERSATION GREW TOO LONG, and was started again here.
Your files are as you left them. WHAT YOU REPORTED, TURN BY TURN:
{reports}"""



def _package_name(requirement: Any) -> str:
    """A requirement's package, as pip compares names: "NumPy>=1.26" and
    "numpy" are one."""
    import re as _re
    name = _re.split(r"[<>=!~\[;@\s]", str(requirement or "").strip(), 1)[0]
    return _re.sub(r"[-_.]+", "-", name).lower()

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _slug(name: str) -> str:
    slug = re.sub(r"[^\w\-]+", "_", name.strip().lower(), flags=re.UNICODE)
    return re.sub(r"_+", "_", slug).strip("_")[:60] or "work"


#: TOLD THE MODEL WHEN ITS LAST ANSWER WAS CUT OFF (2026-11-07), at the start of the next turn it
#: is given anyway: never read as a report, never asked again by a call of its own.
CUT_TO_MODEL = ("[Your last answer stopped at the output limit; give it again, shorter, "
                "or in parts.]")


def _as_json(text: str) -> Dict[str, Any]:
    text = text or ""
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    raw = fenced.group(1) if fenced else text[text.find("{"):text.rfind("}") + 1]
    try:
        out = json.loads(raw) if raw else {}
    except ValueError:
        return {}
    return out if isinstance(out, dict) else {}


def _plain(text: Any) -> str:
    """Text for the work agent: no id of the user's experience in it."""
    return EXPERIENCE_ID.sub("", str(text or "")).replace("()", "").strip()


def limits_of(said: Any) -> Dict[str, int]:
    """The limits a run is started with: the user's as they gave them - zero
    or less meaning none on that one - and the defaults for what they left
    out."""
    said = said if isinstance(said, dict) else {}

    def given(name: str) -> Optional[int]:
        value = said.get(name)
        try:
            return None if value in (None, "") else max(0, int(float(value)))
        except (TypeError, ValueError):
            return None

    # ONE LIMIT ON TOKENS, as runs were limited before the two were apart:
    # kept as it was given, and then nothing limits what went in or came
    # out alone that was not given too - it was the user's whole say.
    total = given(TOTAL_TOKENS)
    alone = total is not None and given("tokens_in") is None and given("tokens_out") is None
    out = {}
    for name, default in DEFAULT_LIMITS.items():
        value = given(name)
        out[name] = value if value is not None else (
            0 if alone and name in ("tokens_in", "tokens_out") else default)
    if total:
        out[TOTAL_TOKENS] = total
    return out


def wants_sound(said: Any) -> bool:
    """Whether a sound was asked for: only a plain yes - true, 1, "yes",
    "on" - is one."""
    if isinstance(said, str):
        return said.strip().lower() in ("1", "true", "yes", "on")
    return said is True or (isinstance(said, int) and said == 1)


def calls_after(plan: Dict[str, Any], after: int = 0) -> List[Dict[str, Any]]:
    """A run's model calls as its plan keeps them (see `CALLS_KEPT`), those
    numbered after `after` - at most `CALLS_BATCH`, the latest."""
    calls = [one for one in (plan or {}).get("calls") or []
             if isinstance(one, dict) and int(one.get("n") or 0) > int(after or 0)]
    return calls[-CALLS_BATCH:]


def limit_reached(limits: Dict[str, Any], spent: Dict[str, float],
                  reserve: bool) -> str:
    """The limit that has been reached - its name, as `LIMIT_NAMES` - or "".
    `spent` says what has been spent of each; with `reserve`, a limit is
    reached while the wrap-up's share of it is still left. A limit of zero,
    or not there, is none."""
    for name in ("minutes", "tokens_in", "tokens_out", TOTAL_TOKENS, "calls"):
        try:
            limit = int((limits or {}).get(name) or 0)
        except (TypeError, ValueError):
            limit = 0
        if not limit:
            continue
        cap = limit - (reserve_of(name, limit) if reserve else 0)
        if spent.get(name, 0) >= cap:
            return name
    return ""


def reserve_of(name: str, limit: int) -> float:
    """What of one limit is kept for the wrap-up."""
    if not limit:
        return 0
    return min(max(RESERVE_FLOOR[name], RESERVE_SHARE * limit), limit / 2)


def _deliverables_of(files: List[str]) -> List[str]:
    """WHAT A WORK SESSION HANDS TO THE USER, of what it changed (the user, 2026-12-02: "审查应该看的就是deliverable和文件
    要求"): its deliverables/ folder's - else all but its evidence/ and its README."""
    made = [one for one in files if "deliverables" in Path(one).parts]
    return made or [one for one in files if "evidence" not in Path(one).parts
                    and not Path(one).name.lower().startswith("readme")]


def _prints_of(files: List[str], handed: str) -> Dict[str, str]:
    """The deliverables as they are now - each file's hash, and what is handed's: the same, nothing to look at again."""
    import hashlib
    out: Dict[str, str] = {}
    for one in files:
        try:
            out[str(one)] = hashlib.sha1(Path(one).read_bytes()).hexdigest()
        except OSError:
            out[str(one)] = "unread"
    if handed:
        out["(handed)"] = hashlib.sha1(handed.encode("utf-8")).hexdigest()
    return out


# -- the live session, in short -----------------------------------------------------
#: How long a version's title may be, as a commit's first line.
TITLE_CHARS = 72


def commit_title(text: Any) -> str:
    """A version's title, as a commit's first line: one line, its first
    letter upper case, no full stop at the end, at most `TITLE_CHARS` -
    cut at a word where it is too long."""
    line = " ".join(str(text or "").strip().splitlines()[0].split()) \
        if str(text or "").strip() else ""
    line = line.rstrip(" .;:,")
    if len(line) > TITLE_CHARS:
        cut = line[:TITLE_CHARS - 1]
        if " " in cut[TITLE_CHARS // 2:]:
            cut = cut[:cut.rindex(" ")]
        line = cut.rstrip(" ,;:-") + "…"
    return line[:1].upper() + line[1:]


def commit_message(said: Any, title: str, body: Any = ()) -> Dict[str, Any]:
    """A version's message: the commit the agent wrote in its answer
    (`said["commit"]`: a title and a few lines of what changed) - or, when
    it wrote none, `title` and `body`, said from what is known."""
    commit = said.get("commit") if isinstance(said, dict) else None
    if isinstance(commit, dict) and str(commit.get("title") or "").strip():
        title, body = commit.get("title"), commit.get("body")
    if isinstance(body, str):
        body = [one.strip().lstrip("-*• ").strip() for one in body.splitlines()]
    lines = [_clip(" ".join(str(one).split()), 160) for one in (body or [])
             if isinstance(one, (str, int, float)) and str(one).strip()]
    return {"title": commit_title(title), "body": lines[:6]}


def _tokens_of(value: Any) -> int:
    """What a call holds of something, in tokens - four characters a token; a tool's answer that is not plain text
    or a list counted at most RESULT_MOST_TOKENS (a picture's bytes are not its tokens)."""
    if value is None:
        return 0
    if isinstance(value, str):
        return len(value) // 4
    try:
        text = json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        text = str(value)
    return len(text) // 4 if isinstance(value, list) else min(len(text) // 4, RESULT_MOST_TOKENS)


def _clip(text: Any, most: int = 120) -> str:
    """One line of at most `most` characters - for a terminal-like view,
    where a line that wraps or runs on hides the next one."""
    line = " ".join(str(text if text is not None else "").split())
    return line if len(line) <= most else line[:most - 1] + "…"


#: The argument that says what a tool call is about - the rest is detail.
_KEY_ARGUMENT = {"list_dir": "path", "read_file": "path", "write_file": "path",
                 "edit_file": "path", "run_tests": "folder", "edit_notebook": "path",
                 "delete_file": "path", "find_files": "pattern", "find_in_files": "pattern",
                 "run_python": "code",
                 "run_command": "command", "download": "url", "git_fetch": "url",
                 "web_search": "query", "fetch_url": "url",
                 "search_context": "words", "install_packages": "packages"}


def _side_by_side(calls: List[Any]) -> List[List[Any]]:
    """A turn's calls in the order asked, those next to one another that
    only read put together, at most MOST_SIDE_BY_SIDE; every other call
    alone (parallel.py)."""
    from .parallel import MOST_SIDE_BY_SIDE, READ_ONLY
    out: List[List[Any]] = []
    for call in calls:
        if out and call.name in READ_ONLY and all(one.name in READ_ONLY for one in out[-1]) \
                and len(out[-1]) < MOST_SIDE_BY_SIDE:
            out[-1].append(call)
        else:
            out.append([call])
    return out


def _run_calls(tools: Any, batch: List[Any], run: Any = None, who: str = "") -> List[Any]:
    """The calls of a batch, each on a thread of its own when there are
    several - the tools' gate keeps them within the computer's limits -
    their answers in the order they were asked. With `run`: each failure
    logged and kept with it (`_watched`)."""
    def one(call: Any) -> Any:
        if run is None:
            return tools.call(call.name, call.arguments or {})
        return _watched(run, who, call.name, call.arguments,
                        lambda: tools.call(call.name, call.arguments or {}))
    if len(batch) == 1:
        return [one(batch[0])]
    import contextvars
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=len(batch), thread_name_prefix="read") as pool:
        # Each with the context copied: the round they were asked in (common/tool_rounds.py).
        running = [pool.submit(contextvars.copy_context().run, one, call) for call in batch]
        return [each.result() for each in running]


def _failures_kept(run: Any) -> Optional[List[Dict[str, Any]]]:
    """Where a run keeps its tools' failures - its plan's "tool_failures" (None: a run with no plan)."""
    plan = getattr(run, "plan", None)
    return plan.setdefault("tool_failures", []) if isinstance(plan, dict) else None


def _watched(run: Any, who: str, name: str, arguments: Any, do: Callable[[], Any]) -> Any:
    """A TOOL'S CALL OF A RUN, ITS FAILURE WRITTEN DOWN (the user, 2026-11-24: a card said a "write tool timed out"
    and nobody could find why): raised, timed out, refused or an error answered - to the log, with the run, the tool,
    its arguments' names (never their values) and how long it took, and kept in the run's plan (tool_failures.py)."""
    from . import tool_failures
    return tool_failures.watched(_failures_kept(run), f"a work run's {who or 'call'}",
                                 str(getattr(run, "id", "") or ""), name, arguments, do)


def _refused(run: Any, who: str, name: str, arguments: Any, said: Dict[str, Any]) -> Dict[str, Any]:
    """A tool of a run not run - refused before it began: written down as `_watched` writes a failure."""
    from . import tool_failures
    return tool_failures.refused(_failures_kept(run), f"a work run's {who or 'call'}",
                                 str(getattr(run, "id", "") or ""), name, arguments, said)


def _short_args(name: str, arguments: Any) -> str:
    arguments = arguments if isinstance(arguments, dict) else {}
    key = _KEY_ARGUMENT.get(name)
    value = arguments.get(key) if key else None
    if value is None:
        value = next(iter(arguments.values()), "") if arguments else ""
    if isinstance(value, list):
        value = ", ".join(str(one) for one in value)
    if name == "run_python":
        # The first line of code that says something: the rest is in the log.
        lines = [one for one in str(value).splitlines() if one.strip()
                 and not one.strip().startswith(("import ", "from ", "#"))]
        value = lines[0] if lines else str(value)
    if name in ("find_files", "find_in_files") and arguments.get("root"):
        value = f"{value} in {arguments['root']}"
    return _clip(value, 90)


#: A tool's result as the work's log keeps it, in a build without the Debugger (characters).
LOG_RESULT_MOST = 1200


def _log_result_most() -> int:
    """HOW MUCH OF A TOOL'S RESULT THE WORK'S LOG KEEPS: in a build with the Debugger, as much as the model is given
    (models/providers/mcp_bridge.py MOST_RESULT; the user, 2026-12-13: "上限改成和模型能看到的一样多" - "debugger是存完整版")
    - what a step read is seen there as it read it; else LOG_RESULT_MOST - the log is written whole into the database at
    each step, and nothing of the work reads more of a result than a few hundred characters (the monitor, a restart)."""
    try:
        from ...build_flags import debugger_available
        if debugger_available():
            from ...models.providers.mcp_bridge import MOST_RESULT
            return int(MOST_RESULT)
    except Exception:
        pass
    return LOG_RESULT_MOST


def _short_result(name: str, result: Any) -> Tuple[str, bool]:
    """What came of a tool call, in a few words - and whether it went."""
    if not isinstance(result, dict):
        return _clip(result, 90), True
    if result.get("error"):
        return _clip(f"{result.get('error')}: {result.get('message') or ''}".rstrip(": "),
                     110), False
    if name == "write_file":
        return "written", True
    if name == "edit_file":
        return f"{result.get('edits', 0)} edit{'s' if result.get('edits') != 1 else ''}", True
    if name == "edit_notebook":
        for done in ("replaced", "inserted", "deleted"):
            if done in result:
                return f"cell {result[done]} {done}", True
    if name == "run_tests" and result.get("reused"):
        return (f"the same tests on the same files: {(result['reused'] or {}).get('by', '')}'s "
                f"result of {(result['reused'] or {}).get('ran_at', '')}"), bool(result.get("ok"))
    if name == "run_tests" and result.get("job"):
        return f"started {result['job']} in the background", True
    if name == "delete_file":
        return "deleted", True
    if name == "read_file":
        return f"{len(str(result.get('text') or ''))} characters", True
    if name == "find_in_files":
        return (f"{result.get('lines_found', 0)} lines in {len(result.get('files') or [])} "
                f"files of {result.get('files_searched', 0)}"), True
    if name == "list_dir":
        entries = result.get("entries") or result.get("items") or []
        return f"{len(entries)} entries" if isinstance(entries, list) else "listed", True
    if name in ("run_python", "run_command") and result.get("job"):
        return f"started {result['job']} in the background", True
    if name in ("job_status", "stop_job") and result.get("job"):
        inner = result.get("result") or {}
        printed = [one for one in str(inner.get("stdout") or "").splitlines() if one.strip()]
        said = f"{result['job']}: {result.get('status')} after {result.get('seconds')}s"
        return (_clip(f"{said}{' - ' + printed[-1] if printed else ''}", 110),
                result.get("status") in ("running", "done", "stopped"))
    if name == "wait_for":
        return _clip(str(result.get("what") or "waited"), 110), True
    if name == "job_status" and isinstance(result.get("jobs"), list):
        return f"{len(result['jobs'])} jobs", True
    if name in ("run_python", "run_command"):
        code = result.get("returncode", result.get("exit_code"))
        printed = [one for one in str(result.get("stdout") or "").splitlines() if one.strip()]
        said = f"exit {code}" if code is not None else "ran"
        if result.get("ended_with_the_code"):
            said += f" - ended {len(result['ended_with_the_code'])} program(s) it left running"
        return _clip(f"{said}{' - ' + printed[-1] if printed else ''}", 110), code in (0, None)
    if name == "download":
        return f"{result.get('bytes', 0):,} bytes saved", True
    if name == "git_fetch":
        return _clip(f"cloned - {result.get('head') or ''}", 110), True
    if name == "install_packages":
        if result.get("approved") is False:
            return "not approved", False
        got = [f"{one.get('name')} {one.get('version')}" for one in
               result.get("installed") or [] if isinstance(one, dict)]
        return _clip("installed " + ", ".join(got) if got else "nothing installed", 110), True
    for key in ("results", "cards", "files", "examples", "matches"):
        if isinstance(result.get(key), list):
            return f"{len(result[key])} {key}", True
    if result.get("title"):
        return _clip(result["title"], 90), True
    return "done", True


def _whole(text: Any, most: int = 0) -> str:
    """The words with nothing cut - `_clip`'s other half."""
    return str(text if text is not None else "")


def _tool_in_full(name: str, arguments: Any, result: Any) -> str:
    """A tool call whole: every argument - code as it was written, newlines
    kept - and all it gave back."""
    arguments = arguments if isinstance(arguments, dict) else {}
    lines = [f"{name}"]
    for key, value in arguments.items():
        if isinstance(value, str) and ("\n" in value or len(value) > 80):
            lines.append(f"{key}:\n{value}")
        else:
            lines.append(f"{key}: {json.dumps(value, ensure_ascii=False, default=str)}")
    lines.append("→")
    if isinstance(result, dict):
        for key, value in result.items():
            if isinstance(value, str) and ("\n" in value or len(value) > 80):
                lines.append(f"{key}:\n{value}")
            else:
                lines.append(f"{key}: {json.dumps(value, ensure_ascii=False, default=str)}")
    else:
        lines.append(str(result))
    return "\n".join(lines)


#: A TOOL'S LINE AS A CLAUDE CLI SHOWS IT (the user, 2026-12-12: "能不能用类似claude cli显示的工作步骤。类似当前具体是什么
#: command, 是哪个部分的代码等等" - "做第一步和第二部"): the tool by the CLI's own name, what it ran or touched, what came of
#: it in a few lines - an edit as the lines it took out and put in. The agent's own tools by what they are like; the
#: client's own (Claude Code's Bash, Read, Edit ...) by their names, as it shows them.
CLI_NAMES = {"run_command": "Bash", "run_outside": "Bash", "run_with_my_login": "Bash", "run_python": "Python",
             "read_file": "Read", "write_file": "Write", "edit_file": "Update", "edit_notebook": "NotebookEdit",
             "delete_file": "Delete", "list_dir": "List", "find_files": "Search", "find_in_files": "Search",
             "web_search": "Web Search", "fetch_url": "Fetch", "download": "Download"}
CLI_CLIENT_NAMES = {"Edit": "Update", "MultiEdit": "Update", "Glob": "Search", "Grep": "Search",
                    "WebFetch": "Fetch", "WebSearch": "Web Search", "TodoWrite": "Update Todos"}
#: What a line shows at most: the output's first lines, an edit's lines, each line's characters, what it ran.
CLI_OUT_LINES, CLI_DIFF_LINES, CLI_LINE_CHARS, CLI_TARGET_CHARS = 4, 24, 200, 300
#: OPENED, THE WHOLE OF IT AS THE CLI SHOWS IT (the user, 2026-12-12: "点击之后显示的内容也太难看了"): every line of an
#: edit, of what was written, of what a command printed - up to so many - and the command whole.
CLI_WHOLE = {"out": 200, "diff": 400, "chars": 1000, "target": 4000}
CLI_SHORT = {"out": CLI_OUT_LINES, "diff": CLI_DIFF_LINES, "chars": CLI_LINE_CHARS, "target": CLI_TARGET_CHARS}


def _cli_lines(text: Any, most: int = CLI_OUT_LINES, chars: int = CLI_LINE_CHARS) -> Tuple[List[str], int]:
    """A text's first lines that say something, each cut - and how many more there were."""
    rows = [one.rstrip()[:chars] for one in str(text or "").splitlines() if one.strip()]
    return rows[:most], max(0, len(rows) - most)


def _cli_diff(pairs: List[Tuple[Any, Any]], most: int = CLI_DIFF_LINES,
              chars: int = CLI_LINE_CHARS) -> List[List[str]]:
    """Edits as the CLI shows them: each one's old lines taken out ("-"), its new lines put in ("+")."""
    out: List[List[str]] = []
    for old, new in pairs:
        for sign, text in (("-", old), ("+", new)):
            for one in str(text or "").splitlines() or ([""] if text else []):
                if len(out) >= most:
                    return out + [["…", "more lines"]]
                out.append([sign, one.rstrip()[:chars]])
    return out


def _cli_target(*parts: Any, whole: bool = False) -> str:
    """What it ran or touched, on one line: a command's first line, "…" when there is more. `whole`: all its lines."""
    text = " ".join(str(one) for one in parts if str(one or "").strip())
    lines = [one for one in text.splitlines() if one.strip()]
    if whole:
        joined = "\n".join(one.rstrip() for one in lines)
        return joined if len(joined) <= CLI_WHOLE["target"] else joined[:CLI_WHOLE["target"] - 1] + "…"
    shown = (lines[0] + (" …" if len(lines) > 1 else "")) if lines else ""
    return _clip(shown.strip(), CLI_TARGET_CHARS)


def _cli_said(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)


def _cli_view(name: str, arguments: Any, result: Any, client: bool = False, whole: bool = False) -> Dict[str, Any]:
    """{"name", "target", "out": [lines], "more": n, "diff": [[sign, line]], "ok"} - a tool call as a Claude CLI
    shows it. `client`: one of the client's own (its result its text as it came back). `whole`: as it shows opened -
    every line (`CLI_WHOLE`), what was read or written among them; the short one carries it as "whole"."""
    lim =CLI_WHOLE if whole else CLI_SHORT
    args = arguments if isinstance(arguments, dict) else {}
    out: List[str] = []
    more, diff, ok = 0, [], True

    def lines(text: Any, most: int = 0) -> Tuple[List[str], int]:
        return _cli_lines(text, most or lim["out"], lim["chars"])

    def changed(pairs: List[Tuple[Any, Any]]) -> List[List[str]]:
        return _cli_diff(pairs, lim["diff"], lim["chars"])

    def target(*parts: Any) -> str:
        return _cli_target(*parts, whole=whole)

    def written(content: str) -> List[List[str]]:
        return changed([("", content if whole else "\n".join(content.splitlines()[:10]))])
    if client:
        shown = CLI_CLIENT_NAMES.get(name, name)
        text = str(result or "")
        ok = not text.startswith("(refused)")
        if name == "Bash":
            aim = target(args.get("command"))
            out, more = lines(text)
            out = out or ["(no output)"]
        elif name == "Read":
            span = ""
            if args.get("offset") or args.get("limit"):
                first = int(args.get("offset") or 1)
                span = f" lines {first}-{first + int(args.get('limit') or 0) - 1}" if args.get("limit") else f" from line {first}"
            aim = target(args.get("file_path"), span)
            if not ok:
                out = lines(text)[0]
            else:
                out = [f"Read {len(text.splitlines())} lines"]
                if whole:
                    shown_lines, more = lines(text)
                    out += shown_lines
        elif name == "Write":
            aim = target(args.get("file_path"))
            content = str(args.get("content") or "")
            out = [f"Wrote {len(content.splitlines())} lines"]
            diff = written(content)
        elif name in ("Edit", "MultiEdit"):
            aim = target(args.get("file_path"))
            edits = args.get("edits") if isinstance(args.get("edits"), list) else [args]
            pairs = [(one.get("old_string"), one.get("new_string")) for one in edits if isinstance(one, dict)]
            diff = changed(pairs)
            out = [f"{len(pairs)} edit{'s' if len(pairs) != 1 else ''}"] if ok else lines(text)[0]
        elif name in ("Glob", "Grep"):
            aim = target(f"pattern: \"{args.get('pattern') or ''}\"",
                         f"path: \"{args['path']}\"" if args.get("path") else "")
            found = [one for one in text.splitlines() if one.strip()]
            out = [f"Found {len(found)} line{'s' if len(found) != 1 else ''}"] + lines(text, lim["out"] - 1)[0]
            more = max(0, len(found) - (lim["out"] - 1))
        elif name == "TodoWrite":
            aim = ""
            todos = [one for one in args.get("todos") or [] if isinstance(one, dict)]
            most = lim["out"] if whole else 8
            out = [("☒ " if one.get("status") == "completed" else "☐ ") + _clip(one.get("content"), lim["chars"])
                   for one in todos][:most]
            more = max(0, len(todos) - most)
        else:
            aim = target(args.get("url") or args.get("query") or next(iter(args.values()), "") if args else "")
            out, more = lines(text)
        return {"name": shown, "target": aim, "out": out, "more": more, "diff": diff, "ok": ok}
    shown = CLI_NAMES.get(name, name)
    said = result if isinstance(result, dict) else {}
    outcome, ok = _short_result(name, result)
    if name in ("run_command", "run_outside", "run_with_my_login"):
        aim = target(args.get("command") or args.get("commands"))
    elif name == "run_python":
        aim = target(args.get("code")) if whole else _short_args(name, args)
    elif name in ("find_files", "find_in_files"):
        aim = target(f"pattern: \"{args.get('pattern') or ''}\"",
                     f"path: \"{args['root']}\"" if args.get("root") else "")
    elif name in CLI_NAMES:
        aim = target(args.get(_KEY_ARGUMENT.get(name, "path")) or args.get("path") or "")
    else:
        aim = "" if whole else _short_args(name, args)
    if said.get("error"):
        out = [outcome] + (lines(said.get("message") or said.get("output"))[0] if whole else [])
    elif name in ("run_command", "run_outside", "run_with_my_login", "run_python") and not said.get("job"):
        printed, more = lines(said.get("stdout") or said.get("output"))
        if whole and said.get("stderr"):
            err, more_err = lines(said.get("stderr"))
            printed, more = printed + err, more + more_err
        code = said.get("returncode", said.get("exit_code"))
        out = ([f"exit {code}"] if code not in (0, None) else []) + (printed or ["(no output)"])
        ok = code in (0, None)
    elif name == "read_file":
        text = str(said.get("text") or "")
        out = [f"Read {len(text.splitlines())} lines"]
        if whole:
            shown_lines, more = lines(text)
            out += shown_lines
    elif name == "write_file":
        content = str(args.get("content") or "")
        out = [f"{'Appended' if args.get('append') else 'Wrote'} {len(content.splitlines())} lines"]
        diff = written(content)
    elif name == "edit_file":
        edits = [one for one in args.get("edits") or [] if isinstance(one, dict)]
        diff = changed([(one.get("old_text"), one.get("new_text")) for one in edits])
        out = [outcome]
    elif whole and name not in CLI_NAMES:
        # ANY OTHER TOOL OPENED: what it was given, each on its own line, and what came back
        for key, value in args.items():
            out += [f"{key}: {one}" if n == 0 else f"  {one}"
                    for n, one in enumerate(_cli_said(value).splitlines() or [""])]
        back = said if said else {"result": result}
        out.append("→")
        for key, value in back.items():
            out += [f"{key}: {one}" if n == 0 else f"  {one}"
                    for n, one in enumerate(_cli_said(value).splitlines() or [""])]
        out = [one[:lim["chars"]] for one in out]
        more = max(0, len(out) - lim["out"])
        out = out[:lim["out"]]
    else:
        out = [outcome]
    return {"name": shown, "target": aim, "out": out, "more": more, "diff": diff, "ok": ok}


def _cli(name: str, arguments: Any, result: Any, client: bool = False) -> Dict[str, Any]:
    """The line as the CLI shows it, with "whole": the same opened."""
    view = _cli_view(name, arguments, result, client)
    try:
        view["whole"] = _cli_view(name, arguments, result, client, whole=True)
    except Exception:
        log.debug("a tool's whole line could not be made", exc_info=True)
    return view


#: ITS TO-DO LIST FOR THE USER (`Run._keep_todos`): what the user handed it meanwhile, at most so many kept.
TODOS_TOLD_MOST = 20


def _told_gist(words: str) -> str:
    """What was handed to a run meanwhile, in a line: its first line that says something, its heading left out
    ("THE USER ASKED IN THE CHAT:")."""
    for line in str(words or "").splitlines():
        line = line.strip()
        heading = re.match(r"^[A-Z][A-Z' -]{2,}:\s*(.*)$", line)
        if heading:
            line = heading.group(1).strip()
        if line:
            return _clip(line, 160)
    return ""


def todos_view(plan: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """ITS TO-DO LIST AS THE USER SEES IT: its own, as it gave it last, and what was handed to it since - none yet on
    its list - each on it till its next. None: neither."""
    live = plan.get("todos_live") if isinstance(plan.get("todos_live"), dict) else {}
    since = str(live.get("at") or "")
    told = [one for one in plan.get("todos_told") or []
            if isinstance(one, dict) and one.get("text") and str(one.get("at") or "") > since]
    items = [one for one in live.get("items") or [] if isinstance(one, dict)]
    if not items and not told:
        return None
    return {"items": items, "at": since, "told": told}


def _gist(text: str) -> str:
    """An answer in a line: the field of its JSON that says most, or its
    first words."""
    said = _as_json(text)
    for key in ("verdict", "progress", "objective", "goal", "title", "summary", "result"):
        if said.get(key):
            extra = ""
            if isinstance(said.get("findings"), list):
                extra = f" ({len(said['findings'])} finding{'s' if len(said['findings']) != 1 else ''})"
            return _clip(f"{key}: {said[key]}{extra}", 150)
    if isinstance(said.get("criteria"), list):
        return f"{len(said['criteria'])} criteria"
    if isinstance(said.get("findings"), list):
        return f"{len(said['findings'])} findings"
    return _clip(text, 150) or "(nothing)"


def _note_as_event(entry: Dict[str, Any], whole: bool = False
                   ) -> Optional[Tuple[str, str, str, Dict[str, Any]]]:
    """A line of the run's log, as a line of the live session: who, what
    kind of moment, the words, and the detail the page needs. None for what
    the session shows another way. `whole`: the words with nothing cut -
    every comment, every finding, in full - kept beside the short line."""
    what = str(entry.get("what") or "")
    said = entry.get
    _clip = _whole if whole else globals()["_clip"]

    def joined(items: Any) -> str:
        if whole:
            return "; ".join(_whole(one) for one in list(items or []))
        return "; ".join(_clip(one, 120) for one in list(items or [])[:3])

    # THE INSTRUCTION GIVEN TO THE AGENT, said as such - written by the chat, the work scheduler or the work's own
    # start from what the user asked, never the user's own words (the user, 2026-11-30: "这里要显示agent到底给了什么
    # instruction"); opened, the whole of it.
    if what == "instruction":
        return "run", "start", f"The instruction given to the agent: {_clip(said('text'), 300)}", {}
    if what == "continued":
        return "run", "milestone", f"Continued - the {said('phase') or 'work'} goes on", {}
    # (The thorough way's lines - its progress points, contract, references chosen, amendments, criteria, rounds and
    # their checks, final review, deck and slides - went with it, 2026-12-16: "thorough 可以都删掉".)
    if what == "branch instruction":
        return ("run", "start", f"The instruction given to the agent, from here: {_clip(said('text'), 300)}",
                {"words": said("text")})
    if what == "told while it went":
        return ("run", "note", f"You said, while it worked: {_clip(said('text'), 300)}", {"words": said("text")})
    if what == "version saved":
        return ("run", "version", f"Version {said('version')} saved - {_clip(said('label'), 160)}",
                {"version": said("version"), "branch": said("branch"),
                 "version_kind": said("kind")})
    if what == "version not saved":
        return "run", "error", f"A version could not be saved: {_clip(said('error'), 160)}", {}
    if what == "asked to install packages":
        packages = ", ".join(said("packages") or [])
        return ("worker", "permission", f"Asks to install {packages} - why: "
                f"{_clip(said('why'), 200)}", {"request": said("request"),
                                               "packages": said("packages") or [],
                                               "why": said("why")})
    if what in ("model needs you", "model limit reached", "model not answering"):
        resets = said("resets_at")
        when = ""
        if resets:
            try:
                when = f" - it resets at {_clock(datetime.fromisoformat(resets).timestamp())}"
            except ValueError:
                when = ""
        head = {"model limit reached": "The model's usage limit is reached",
                "model not answering": "The model has not answered for "
                                       f"{_seconds_said(TEMPORARY_CAP_SECONDS)}: no more tries "
                                       "by itself"}.get(what, "The model needs you")
        return ("run", "permission", f"{head}{when}: {_clip(said('reason'), 220)} - "
                "waiting for you", {"request": said("request")})
    if what.startswith("model wait "):
        answer = what[len("model wait "):]
        return ("you" if answer == ENDED else "run", "answer", {
            CONTINUED: "The model answers again - the run goes on",
            ENDED: "You ended the run while the model needed you",
            REPLACED: "The model failed another way",
            UNANSWERED: "The run was stopped while it waited for the model"}.get(
                answer, f"The wait for the model ended: {answer}"),
            {"request": said("request"), "status": answer})
    if what.startswith("package request "):
        answer = what[len("package request "):]
        who = "you" if answer in (APPROVED, DENIED) else "run"
        return (who, "answer", {APPROVED: "You approved the install",
                                DENIED: "You denied the install"}.get(
                                    answer, f"The install request ended: {answer}"),
                {"request": said("request"), "status": answer})
    if what in ("installed packages", "install failed"):
        got = ", ".join(said("installed") or []) or ", ".join(said("packages") or [])
        return ("run", "install", (f"Installed {got}" if what == "installed packages"
                                   else f"Install failed: {_clip(said('error'), 160)}")
                + f" ({said('mode')})", {"ok": what == "installed packages"})
    if what == "packages refused":
        return "run", "install", f"Packages refused: {joined(said('why'))}", {"ok": False}
    if what == "rolled back":
        return ("run", "version", f"Rolled back to {said('version')} - {_clip(said('label'), 120)}"
                f" ({said('branch')})", {"version": said("version")})
    if what == "ended":
        reason = said("reason")
        return ("run", "end", f"Ended: {said('status')}" + (f" - {reason}" if reason else ""),
                {"status": said("status")})
    if what == "failed":
        return "run", "error", f"Failed: {_clip(said('error'), 300)}", {}
    return "run", "note", _clip(what, 200), {}


def _log_stamp(started_at: str) -> str:
    """When a run started, in this computer's own time, as a name sorts:
    "2026-10-09_14-32-05". Now, for a time that cannot be read."""
    try:
        moment = datetime.fromisoformat(str(started_at or ""))
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        moment = moment.astimezone()
    except (TypeError, ValueError, OverflowError, OSError):
        moment = datetime.now().astimezone()
    return moment.strftime("%Y-%m-%d_%H-%M-%S")


def log_dir_for(folder: Path, run_id: str, started_at: str = "") -> Path:
    """WHERE A RUN'S LOGS ARE - its full transcript and its live session.

    In the project's one folder of logs, `run_logs/`, a folder per run
    named by when it started and then its id - "2026-10-09_14-32-05_run_ab12"
    - so the file manager's sort by name is the order the runs happened in.
    One already there is found by its id, whatever time it was named by; a
    new one is named from `started_at`.

    A run from before the logs had a folder of their own keeps them where
    they were, in `runs/<run>/.session/` - read there and, continued,
    written there: nothing is moved."""
    folder = Path(folder)
    old = folder / "runs" / run_id / SESSION_DIR
    if old.is_dir():
        return old
    logs = folder / LOGS_DIR
    try:
        found = sorted(one for one in logs.glob(f"*_{glob.escape(run_id)}")
                       if one.is_dir())
    except OSError:
        found = []
    if found:
        return found[0]
    return logs / f"{_log_stamp(started_at)}_{run_id}"


def open_in_file_manager(folder: Path) -> None:
    """A folder shown in the machine's own file manager: Explorer on
    Windows, Finder on a Mac, whatever opens folders elsewhere."""
    import subprocess
    import sys
    from ...platform_layer.front_folder import opened_in_front
    try:
        opened_in_front(folder)              # in front (the user, 2026-11-08)
    except OSError:
        if sys.platform.startswith("win"):
            subprocess.Popen(["explorer", str(folder)])


def read_session(log_dir: Path) -> List[Dict[str, Any]]:
    """The live session as kept in a run's folder of logs (see
    `log_dir_for`): its last events, in order. A line cut off when the
    application closed is skipped."""
    path = Path(log_dir) / SESSION_FILE
    try:
        size = path.stat().st_size
        with open(path, "rb") as handle:
            if size > SESSION_TAIL_BYTES:
                handle.seek(size - SESSION_TAIL_BYTES)
                handle.readline()               # the line the seek landed in
            raw = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return []
    out: List[Dict[str, Any]] = []
    for line in raw.splitlines():
        try:
            one = json.loads(line)
        except ValueError:
            continue
        if isinstance(one, dict) and isinstance(one.get("seq"), int):
            out.append(one)
    return out[-SESSION_EVENTS:]


#: The notes that begin a stretch of a run's work - what came before them is not "the last steps it took".
_STRETCH_BEGUN = frozenset({"continued", "started"})


def handed_so_far(items: List[Dict[str, Any]]) -> str:
    """WHAT THIS WORK HANDED OVER ALREADY, for its brief: each its kind, title, to whom and where, when, and its
    opening words - and how to change one."""
    lines = []
    for one in items[-12:]:
        if not isinstance(one, dict):
            continue
        to = one.get("to") or one.get("recipients") or ""
        to = ", ".join(str(x) for x in to) if isinstance(to, list) else str(to)
        where = str(one.get("app") or one.get("where") or one.get("channel") or "")
        body = " ".join(str(one.get("body") or one.get("text") or one.get("content") or "").split())
        lines.append(f"- [{one.get('kind') or 'item'}] \"{one.get('title') or ''}\""
                     + (f" to {to}" if to else "") + (f" in {where}" if where else "")
                     + (f", handed {str(one.get('at') or '')[:16]}" if one.get("at") else "")
                     + (f": \"{body[:200]}{'...' if len(body) > 200 else ''}\"" if body else ""))
    if not lines:
        return ""
    return ("WHAT YOU HANDED OVER ALREADY (the user has these cards):\n" + "\n".join(lines) + "\n"
            "Nothing new for one of them: do not hand it again - say what it waits for. To change one, hand it with "
            "EXACTLY ITS TITLE above: it replaces that card. A new card only for something truly new.")


#: A RUN CUT OFF BY A RESTART, TOLD AGAIN WHAT ITS STRETCH WAS GIVEN (the user, 2026-12-12: "为什么重启后的继续没带上我的
#: 要求" - a request of the user's came in, the run worked on it six minutes, the application restarted; carried on with
#: "carry on" alone, it went back to its own notes and asked its old question again): the words that began the stretch
#: cut off, word for word - the same words it had, nothing new.
RESTART_GIVEN = ("\n\nWHAT YOU WERE GIVEN WHEN THE STRETCH THAT WAS CUT OFF BEGAN, word for word - it is not done as far "
                 "as the record shows: go on with it (what you finished of it is in your folder):\n{given}")
RESTART_GIVEN_CHARS = 8000
#: How the words for a run cut off by a restart begin (work_stage/sessions.py, work/chat_work.py RESUME_WORDS).
RESTART_START = "The application restarted while you were working"
#: How a run carried on with another person's agent's answer on the Agents Society begins (app.py
#: `_society_work_answer`).
SOCIETY_ANSWER_START = "THEIR AGENT ANSWERED"


#: WHAT A RUN WAS CARRIED ON WITH, KEPT BY WHO SAID IT (the user, 2026-12-22, of a work session given again 28 earlier
#: carry-ons, ~98,000 characters, all as "the user's words since - these stand": "改"; "建议回到最简单的版本" - "好的"):
#: what the user said to carry a run on is kept for the whole run ("words") and given as theirs; what the work scheduler
#: carried it on with - its next to-dos, the user's words among them as it gives them - a restart's notice, another
#: agent's answer, only the latest ("carried"). The to-dos the earlier ones named are kept by their ids alone
#: ("todo_ids"), for the waits set on them.
def words_are_users(words: str, started_by: str = "") -> bool:
    """Whether the words a run is carried on with are the user's own: not when the work scheduler carried it on (its
    to-dos, its restarts), nor a restart's notice, nor another agent's answer."""
    from ..work_stage.engine import MODULE
    text = str(words or "").lstrip()
    return not (started_by == MODULE or text.startswith(RESTART_START) or text.startswith(SOCIETY_ANSWER_START))


def _todo_ids(text: str) -> List[str]:
    """The to-dos words name ("to-do <id>:"), in order, once each."""
    return list(dict.fromkeys(re.findall(r"to-do ([\w.:-]+?):", str(text or ""))))


def split_words(plan: Dict[str, Any]) -> None:
    """A RUN KEPT BEFORE THE WORDS WERE KEPT BY WHO SAID THEM: its "words" held every carry-on - split once, in place:
    a work session's were all the scheduler's or its restarts'; the latest not the user's is "carried"."""
    if "carried" in plan:
        return
    users: List[str] = []
    others: List[str] = []
    for one in [str(one) for one in plan.get("words") or []]:
        (others if plan.get("work_stage") or not words_are_users(one) else users).append(one)
    plan["words"] = users
    plan["carried"] = others[-1] if others else ""
    plan["todo_ids"] = _todo_ids("\n".join(others[:-1]))


#: And what the user said of it while it went (Run.heard_meanwhile) - maybe never given: it is given with the next
#: tool of the agent's, and a run using only the client's own tools calls none.
RESTART_TOLD = "\n\nWHAT THE USER SAID OF IT WHILE YOU WORKED, word for word, in order:\n{told}"


def cut_off_given(row: Optional[Dict[str, Any]]) -> str:
    """THE WORDS THAT BEGAN THE STRETCH A RESTART CUT OFF (RESTART_GIVEN): its last instruction - not those that only
    said to carry on after a restart - and what the user said while it went, with no stretch ended between; "" when
    there is none of them."""
    log_ = [one for one in ((row or {}).get("log") or []) if isinstance(one, dict)]
    given, told = "", []
    for one in reversed(log_):
        what = one.get("what")
        if what == "ended" and str(one.get("status") or "") not in CUT_OFF:
            break
        text = str(one.get("text") or "").strip()
        if what == "told while it went" and text:
            told.insert(0, text)
        elif what in ("branch instruction", "instruction") and text and not text.startswith(RESTART_START):
            given = text
            break
    return (given[:RESTART_GIVEN_CHARS] + (RESTART_TOLD.format(told="\n\n".join(told)) if told else "")).strip()


#: ITS CARDS STILL WAITING FOR THE USER'S CLICK, TOLD AS IT GOES ON (the user, 2026-12-16: a run cut off by a restart
#: 46 seconds after it asked to send three letters asked again - two cards for one thing; "接着跑时由代码把这个 run 还在
#: 等你的卡列给它" - "可以"): read by the code from the requests, never from its own record (the ask was in the stretch
#: cut off, and not in it).
RESTART_WAITING = ("\n\nWHAT YOU ALREADY ASKED THE USER, STILL WAITING FOR THEIR CLICK (read by the code - asked before "
                   "the restart): do not ask for these again, and do not try again what they are for - wait for the "
                   "user's click.\n{cards}")


def waiting_cards(db: Any, run_id: str) -> List[Dict[str, Any]]:
    """THE RUN'S CARDS STILL WAITING FOR THE USER (common/action_requests.py): pending and not run out - each its id,
    kind, what and when asked."""
    if db is None or not run_id:
        return []
    now = datetime.now(timezone.utc).isoformat()
    try:
        return [dict(one) for one in db.query(
            "SELECT id, kind, what, created_at FROM action_requests WHERE run = ? AND status = 'pending' AND "
            "(expires_at = '' OR expires_at > ?) ORDER BY created_at", (str(run_id), now))]
    except Exception:
        log.debug("a run's waiting cards could not be read", exc_info=True)
        return []


def restart_words(base: str, row: Optional[Dict[str, Any]], db: Any = None) -> str:
    """The words for a run cut off by a restart: `base`, what its stretch was given (RESTART_GIVEN) - and, `db` given,
    its cards still waiting for the user's click (RESTART_WAITING)."""
    given = cut_off_given(row)
    words = base + RESTART_GIVEN.format(given=given[:RESTART_GIVEN_CHARS]) if given else base
    cards = waiting_cards(db, str((row or {}).get("id") or ""))
    if cards:
        words += RESTART_WAITING.format(cards="\n".join(
            f"- {one['id']} ({one['kind']}, asked {str(one['created_at'])[:16]}): {_clip(one['what'], 200)}"
            for one in cards))
    return words


#: THE CLIENT'S OWN TOOLS IN THE RUN'S RECORD (`_client_call`): the argument that says what each was used on.
_CLIENT_KEYS = ("file_path", "notebook_path", "command", "path", "pattern", "url")
CLIENT_ARGUMENT_CHARS = 300


def _client_args(arguments: Any) -> str:
    arguments = arguments if isinstance(arguments, dict) else {}
    for key in _CLIENT_KEYS:
        if arguments.get(key):
            return _clip(arguments[key], 90)
    return _clip(next(iter(arguments.values()), "") if arguments else "", 90)


def _cut_off_steps(row: Dict[str, Any]) -> Dict[str, Any]:
    """THE LAST STEPS A RUN CUT OFF TOOK, FROM ITS OWN RECORD (the user, 2026-11-30: it goes on in place - `MIDWAY`):
    its tool calls since its stretch began, each with what came of it - for the round it goes on with."""
    log_ = [one for one in (row.get("log") or []) if isinstance(one, dict)]
    start = 0
    for n, one in enumerate(log_):
        if one.get("what") in _STRETCH_BEGUN:
            start = n + 1
    did = []
    for one in log_[start:]:
        # The client's own tools too (`_client_call`): Claude Code's Edit, Write, Bash ...
        if one.get("what") == "client tool":
            did.append(f"{one.get('tool')}({_client_args(one.get('arguments'))}) -> "
                       f"{_clip(one.get('result') or 'no answer seen', 120)}")
            continue
        if one.get("what") != "tool":
            continue
        name = str(one.get("tool") or "")
        result = one.get("result")
        if isinstance(result, str):
            try:
                result = json.loads(result)
            except ValueError:
                pass
        try:
            outcome, _ok = _short_result(name, result)
        except Exception:
            outcome = _clip(str(result or ""), 120)
        did.append(f"{name}({_short_args(name, one.get('arguments'))}) -> {outcome}")
    number = int((row.get("plan") or {}).get("round") or 0) + 1
    return {"round": number, "did": did[-PROGRESS_POINT_TOOLS:], "tools": len(did), "in_place": True}


def _moved_by(name: str, said: Dict[str, Any]) -> bool:
    """A TOOL THAT MOVED THE WORK (PROGRESS_TOOLS; the user, 2026-11-24): carried out, not refused or failed - and a
    question to the user only when it is new (asked without same_as, not answered already)."""
    if not isinstance(said, dict) or "result" not in said:
        return False
    result = said.get("result")
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except ValueError:
            result = {}
    if isinstance(result, dict) and result.get("error"):
        return False
    if name == "ask_user":
        return isinstance(result, dict) and result.get("asked") is True and not result.get("same_as")
    return name in PROGRESS_TOOLS


def _exchanges_text(response: Any) -> str:
    """The tools a call ran itself (`ModelResponse.tool_exchanges`), as
    words to keep in the conversation - "" when it ran none."""
    ran = getattr(response, "tool_exchanges", None) or []
    if not ran:
        return ""
    lines = ["(The tools I ran during this answer, and what each returned:)"]
    for one in ran:
        lines.append(f"- {one.get('name', '')} "
                     f"{json.dumps(one.get('arguments') or {}, ensure_ascii=False)[:2000]}"
                     f" -> {str(one.get('result', ''))[:4000]}")
    return "\n".join(lines) + "\n\n"


#: Where what a run did on an approved plan is kept, in its folder (`Run._evidence`).
EVIDENCE_DIR = "evidence"


#: A step of a plan: a line begun with a number, or a mark of a list.
_STEP = re.compile(r"^\s*(?:\d+[.)]|[-*\u2022])\s+")
#: A step that says what is NOT done: no command of it is approved.
_NOT = re.compile(r"\b(?:not|never|no|don't|won't|wouldn't|shouldn't|without|instead of)\b|[不别勿未]",
                  re.IGNORECASE)


def plan_commands(plan: str) -> List[str]:
    """THE COMMANDS AN APPROVED PLAN RUNS: each whole command written in backticks in a step of it
    - a numbered line, or one of a list - and none from a step that says it is not done."""
    out: List[str] = []
    for line in str(plan or "").splitlines():
        if not _STEP.match(line) or _NOT.search(line):
            continue
        for found in re.findall(r"`([^`]+)`", line):
            said = " ".join(found.split())
            if len(said) >= 3 and said not in out:
                out.append(said)
    return out


def plan_mentions(plan: str, token: str) -> bool:
    """Whether a step of an approved plan names `token` (a draft's id) - not a step saying it is
    not done."""
    token = str(token or "").strip()
    return bool(token) and any(token in line for line in str(plan or "").splitlines()
                               if _STEP.match(line) and not _NOT.search(line))


def in_plan(command: str, plan: str) -> bool:
    """Whether a command IS one of an approved plan's commands (`plan_commands`) - the whole of it,
    word for word, spacing aside: not a part of a longer one, not one a step says it would not run."""
    return " ".join(str(command or "").split()) in plan_commands(plan)


class WorkRuns:
    """Starts runs, one at a time, continues them, and reports on them."""

    def __init__(self, db: Any, app_policy: WorkspacePolicy, models: Any,
                 experience: Any, platform: Any = None,
                 sandbox_enabled: bool = True, raw_store: Any = None) -> None:
        self.db = db
        self.app_policy = app_policy
        self.models = models
        self.experience = experience
        self.platform = platform
        self.sandbox_enabled = sandbox_enabled
        #: Where what the agents do is recorded, as the agent's.
        self.raw_store = raw_store
        #: Told when a folder is given to a piece of work or taken back (the file listener watches the work's
        #: folders) - set by the application.
        self.on_folders_changed: Optional[Callable[[], None]] = None
        self._running: Dict[str, "Run"] = {}
        #: EACH RUN IN A PROCESS OF ITS OWN (child.py) - set by the application,
        #: the Experience debugger's ways too; off, they go in this process
        #: (the tests).
        self.in_subprocess = False
        #: In a debugger way's own process: the agent that started it holds
        #: the application's code sealed for it (child.launch) - this one
        #: never changes the seal (`hold_code`).
        self.code_held_elsewhere = False
        #: THE TWO FINAL CHECKS (quality, privacy) at the end of every run -
        #: off only where the tests drive runs with models of their own that
        #: are not about them (tests/support.py).
        self.final_checks = True
        #: WHETHER A MATTER IS A TASK BEGUN FROM THE CHAT (app.py: ChatWork.owns) - asked here, in the application's
        #: own process, and written into the run's plan (`work_stage.chat`): its run has no reviewer and no monitor
        #: (the user, 2026-11-30: "对chat 发起的工作，不需要审核/监督，对后台work还是审核监督").
        self.chat_owned: Optional[Callable[[str], bool]] = None
        self.paths: Any = None
        #: How much of the computer the runs may have (governor.py), and the
        #: runs asked for while there was no room, first asked first started
        #: - the user's own and the Experience debugger's ways alike.
        self.governor: Any = None
        #: The one pool everything side by side takes its places in
        #: (common/pool.py): a run starts when the governor AND the pool have
        #: room - the first always may, as the first of each kind does.
        self.pool: Any = None
        #: A debugger way that waited for room and then could not start:
        #: why, by its unit, until it is started or asked about again.
        self.waited_out: Dict[str, str] = {}
        #: A debugger way whose process could not start when asked: why, by
        #: its unit, until it is started again - said on the way, not left
        #: looking as if it was never asked for (2026-10-24).
        self.started_out: Dict[str, str] = {}
        self.waiting: List[Dict[str, Any]] = []
        #: A DEBUGGER WAY WHOSE PROCESS IS GETTING READY - by unit, since when.
        #: Its run is not there until the process says so, a minute or two
        #: for the full way (2026-10-23: 121 s, 128 s); meanwhile the page
        #: showed its last run, ended, and a second Start, waiting on the
        #: first, came back "already going".
        self.starting: Dict[str, str] = {}
        #: Runs being started in a process of their own, by unit (`_launch`).
        self.coming: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.Lock()
        #: What installs a run's packages, given the work's policy: pip under
        #: the guard. Replaced in tests.
        self.installer_for = lambda policy: Installer(
            policy, platform=self.platform, sandbox_enabled=self.sandbox_enabled)
        #: What shows a folder in the machine's own file manager. Replaced in
        #: tests - which never open one.
        self.open_folder = open_in_file_manager
        #: THE APPLICATION'S OWN CODE, which a way of the Experience debugger
        #: may not read - the user's decision: a way being measured does not
        #: learn how the system measuring it works. Real work reads it as
        #: before. Replaced in tests, with a folder of their own.
        from ...common.paths import app_code_root
        self.code_root: Optional[Path] = app_code_root()
        #: What plays the sound a session ends with, when the user asked for
        #: one: given how it ended - "done", "failed" or "stopped" (a limit
        #: reached, stopped by the user, or paused otherwise). Played by the
        #: application itself, so it is heard with the page closed. Replaced
        #: in tests - which never play one (PA_NO_SOUND, besides).
        self.play_sound = play_end_sound
        # ONLY THE APPLICATION ITSELF SETTLES (2026-11-11): a run's child building its own did it
        # too - and marked interrupted the runs going in the other children.
        if not os.environ.get(CHILD_ENV):
            self._settle_interrupted()

    def _settle_interrupted(self) -> None:
        """A run that was going when the application last closed: marked
        interrupted, to be continued by the user - never by itself. A
        request to install packages it was waiting on ends as not approved:
        nobody answered it, and it is not asked again by itself either.

        A PAUSED one too: its place - the round, the conversation - was held
        in the application's memory, which is gone. It goes on from its last
        milestone instead (see `continue_run`)."""
        try:
            for row in self.db.query("SELECT id, plan FROM work_runs WHERE "
                                     "status IN ('running', ?, ?)", (WAITING, PAUSED)):
                try:
                    plan = json.loads(row["plan"] or "{}") or {}
                except ValueError:
                    continue
                if _settle_requests(plan, "the application closed while it waited"):
                    self.db.execute("UPDATE work_runs SET plan = ? WHERE id = ?",
                                    (json.dumps(plan, ensure_ascii=False, default=str),
                                     row["id"]))
            self.db.execute("UPDATE work_runs SET status = ?, ended_at = ?, "
                            "updated_at = ? WHERE status IN ('running', ?, ?)",
                            (INTERRUPTED, _now(), _now(), WAITING, PAUSED))
        except Exception:        # pragma: no cover - a database without the table
            log.debug("could not settle interrupted runs", exc_info=True)

    def folder_for(self, unit_name: str, unit_id: str) -> Path:
        root = Path(self.app_policy.workspace_root) / WORK_DIR
        return root / f"{_slug(unit_name)}-{unit_id[-6:]}"

    # -- the folders the user granted ------------------------------------------------
    #: Said whenever a folder is granted.
    GRANT_WARNING = ("Agents working on this project can create, change and "
                     "delete any file in this folder. Keep a backup of anything "
                     "in it you care about somewhere else.")

    def folders(self, unit_id: str) -> List[str]:
        return [row["path"] for row in self.db.query(
            "SELECT path FROM work_folders WHERE unit_id = ? ORDER BY added_at",
            (unit_id,))]

    def project_folders(self) -> List[str]:
        """EVERY FOLDER OF THE USER'S A PIECE OF WORK WAS GIVEN - to work in, or to read (the user, 2026-11-16: "再自动
        加上你给工作任务指定过的项目文件夹"): watched by the file listener as long as the work has it. Folders only -
        a file given alone is not its folder.

        NEVER A WHOLE DRIVE OR THE HOME FOLDER (2026-11-16): a folder given to read may be a whole drive, which is
        what made a copy slow all day - it is never watched whole. A work that is done keeps its folders watched
        (the user: "任务做完的东西监听了是不是也不会有event ... 要不就继续留着"): a folder nobody touches says nothing,
        and the user going on in it is their work."""
        found: List[Tuple[str, str]] = [(row["unit_id"], row["path"]) for row in self.db.query(
            "SELECT unit_id, path FROM work_folders ORDER BY added_at")]
        for row in self.db.query("SELECT key, value FROM kv WHERE key LIKE 'work.read_also.%'"):
            try:
                found += [(row["key"][len("work.read_also."):], str(one))
                          for one in json.loads(row["value"]) or []]
            except (TypeError, ValueError):
                continue
        try:
            home = Path.home().resolve()
        except OSError:
            home = None
        out: List[str] = []
        for unit_id, one in found:
            one = str(one or "").strip()
            if not one or one in out:
                continue
            try:
                path = Path(one).expanduser()
                if not path.is_dir():
                    continue
                whole = path.resolve()
                if whole.parent == whole or (home is not None and whole == home):
                    continue
            except OSError:
                continue
            out.append(one)
        return out

    def _folders_changed(self) -> None:
        if callable(self.on_folders_changed):
            try:
                self.on_folders_changed()
            except Exception:
                log.warning("the file listener was not told of the work's folders", exc_info=True)

    def read_also(self, unit_id: str) -> List[str]:
        """THE FOLDERS A WORK WAS TOLD TO READ (the user, 2026-11-08) - a project's own, say, on
        another drive: its sandboxed code is let read them, folder by folder, every run of it."""
        row = self.db.query_one("SELECT value FROM kv WHERE key = ?", (f"work.read_also.{unit_id}",))
        try:
            said = json.loads(row["value"]) if row else []
        except (TypeError, ValueError):
            said = []
        return [str(one) for one in said if str(one).strip()]

    def let_read(self, unit_id: str, paths: Any) -> List[str]:
        """Folders added to what a work's sandboxed code may read - never to what it may write."""
        kept = self.read_also(unit_id)
        for one in paths or []:
            one = str(one).strip()
            if one and one not in kept and Path(one).exists():
                kept.append(one)
        self.db.execute("INSERT INTO kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET "
                        "value = excluded.value", (f"work.read_also.{unit_id}", json.dumps(kept)))
        self._folders_changed()
        return kept

    def writable_folder(self, path: str) -> Dict[str, Any]:
        """Whether the agents may be let write in a folder the user chose -
        or ONE FILE (the user, 2026-10-26: a file handed over is the work's
        to change, and nothing beside it): {"folder": it, resolved} - or
        {"error": why not}. Not a whole drive or the home folder itself, and
        never the application's own state. What a grant asks, and what a
        project of the Experience debugger asks of the folder its three ways
        work in."""
        folder = Path(str(path or "")).expanduser()
        if not str(path or "").strip() or not (folder.is_dir() or folder.is_file()):
            return {"error": f"not a folder or a file: {path}"}
        folder = folder.resolve()
        if folder.parent == folder:
            return {"error": "a whole drive cannot be granted"}
        if folder == Path.home().resolve():
            return {"error": "the home folder itself cannot be granted - choose "
                             "a folder inside it"}
        for kept in self.app_policy.protected_paths:
            kept = Path(kept).resolve()
            if folder == kept or kept in folder.parents:
                return {"error": "that is inside the application's own state"}
        return {"folder": folder}

    def grant(self, unit_id: str, path: str) -> Dict[str, Any]:
        """Let the agents working on this project write in a folder. Not a
        whole drive or the home folder itself, and never the application's
        own state."""
        said = self.writable_folder(path)
        if said.get("error"):
            return said
        folder = said["folder"]
        self.db.execute("INSERT OR IGNORE INTO work_folders (unit_id, path, "
                        "added_at) VALUES (?, ?, ?)", (unit_id, str(folder), _now()))
        self._folders_changed()
        return {"folder": str(folder), "warning": self.GRANT_WARNING}

    def revoke(self, unit_id: str, path: str) -> bool:
        self.db.execute("DELETE FROM work_folders WHERE unit_id = ? AND path = ?",
                        (unit_id, str(path)))
        self._folders_changed()
        return True

    @staticmethod
    def closed_for(folder: Path) -> List[Path]:
        """THE RECORD OF WHAT HAPPENED in a project's folder, which its
        agents may neither read nor write (WorkspacePolicy.closed_paths):
        its run logs, and where runs from before kept their own."""
        folder = Path(folder)
        closed = [folder / LOGS_DIR]
        try:
            closed += sorted(one for one in (folder / "runs").glob(f"*/{SESSION_DIR}")
                             if one.is_dir())
        except OSError:
            pass
        return closed

    def policy_for(self, folder: Path, granted: List[str] = (),
                   sealed: List[str] = (),
                   code_root: Optional[Path] = None,
                   read_also: Sequence[str] = ()) -> WorkspacePolicy:
        """Read like the agent always does; write only in its own folder and
        the granted ones; no network from code it runs. `sealed`: folders it
        may not even read - the other ways' of a project of the Experience
        debugger. `code_root`: the application's own code, for those ways
        too - not read either (WorkspacePolicy.code_root)."""
        folder.mkdir(parents=True, exist_ok=True)
        return WorkspacePolicy(
            workspace_root=Path(self.app_policy.workspace_root),
            writable_root=folder,
            readable_paths=list(self.app_policy.readable_paths)
            + [Path(one) for one in read_also if Path(one).exists()],
            readonly_paths=list(self.app_policy.readonly_paths),
            protected_paths=list(self.app_policy.protected_paths),
            read_anywhere=bool(getattr(self.app_policy, "read_anywhere", False)),
            # A folder granted, or one file - written in place, nothing
            # beside it (the guard, the tools and the container alike take
            # a file as a root of its own).
            extra_writable=[Path(one) for one in granted if Path(one).exists()],
            sealed_paths=[Path(one).resolve() for one in sealed],
            code_root=Path(code_root).resolve() if code_root else None,
            closed_paths=[one.resolve() for one in self.closed_for(folder)],
            network=False)

    def results_of(self, row: Dict[str, Any], most: int = 6) -> List[Dict[str, Any]]:
        """WHAT A RUN MADE, TO OPEN (the user, 2026-10-27): the folder its result was asked into, then its work's
        folder - each one that is there and the run's to show, once. What it handed over (an email, an event...) is
        opened from `handed` instead. (The deliverables a thorough run's results deck listed went with it, 2026-12-16:
        "thorough 可以都删掉".)"""
        plan = row.get("plan") or {}
        places: List[str] = []
        # Handed over with no folder of the user's: its own output folder
        # (delegate.py, `output_folder_for`).
        held = {}
        if self.experience is not None and row.get("unit_id"):
            try:
                held = self.experience.store.workspace(row["unit_id"]) or {}
            except Exception:                  # pragma: no cover - a read
                held = {}
        output = str(((held.get("summary") or {}) if isinstance(held.get("summary"), dict)
                      else {}).get("output_folder") or "")
        # A later try has a folder of its own: the first try's is not its result.
        if int(plan.get("attempt") or 0) > 1:
            output = ""
        places += [output, str(row.get("folder") or "")]
        out: List[Dict[str, Any]] = []
        seen = set()
        for place in places:
            if not place.strip() or len(out) >= most:
                continue
            found = self.readable_by(str(row.get("id") or ""), place)
            if found is None:
                continue
            key = str(found.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            out.append({"path": place, "name": found.name,
                        "kind": "folder" if found.is_dir() else "file",
                        "work_folder": place == str(row.get("folder") or "")})
        return out

    def in_its_works(self, path: str) -> Optional[Path]:
        """A FILE OR FOLDER OF ANY WORK, NAMED WITHOUT ITS RUN (the user, 2026-12-02: the chat wrote
        "agent_work/<its folder>/<file>", backslashed, and it could not be pressed - "这个要改"): in the works' own
        folder, <workspace>/agent_work - a path from the workspace taken from there; None for anything else."""
        text = str(path or "").strip()
        if not text:
            return None
        workspace = Path(self.app_policy.workspace_root)
        try:
            target = Path(text)
            if not target.is_absolute():
                target = workspace / text.replace("\\", "/")
            target = target.resolve()
            root = (workspace / WORK_DIR).resolve()
        except (OSError, ValueError):
            return None
        if (target == root or root in target.parents) and target.exists():
            return target
        return None

    def readable_by(self, run_id: str, path: str) -> Optional[Path]:
        """A file or folder of a run - in its folder or a folder it was
        granted - for the page to show; None for anything else."""
        rows = self.db.query("SELECT unit_id, folder FROM work_runs WHERE id = ?",
                             (run_id,))
        if not rows or not str(path or "").strip():
            return None
        roots = [Path(rows[0]["folder"]), *[Path(one) for one in
                                            self.folders(rows[0]["unit_id"])]]
        try:
            # A PATH IN ITS FOLDER, AS THE CHAT LINKS IT (agent://file/<run>/<path>; the user, 2026-11-29: "这种文本什么的，
            # 都要用超链接显示"): taken from the run's own folder.
            target = Path(path)
            if not target.is_absolute():
                target = Path(rows[0]["folder"]) / target
            target = target.resolve()
        except (OSError, ValueError):
            return None
        for root in roots:
            root = root.resolve()
            if (target == root or root in target.parents) and target.exists():
                return target
        return None

    # -- starting --------------------------------------------------------------------
    def has_history(self, unit: Dict[str, Any]) -> bool:
        """Whether the work has anything to carry on from: a record of the
        user's own, or a tree of earlier runs."""
        from ...heartbeat.experience.store import ExperienceStore
        if ExperienceStore(self.db, work_scope(unit["id"])).stages([unit["id"]]):
            return True
        if self.experience is None:
            return False
        full = self.experience.full_unit(unit["id"]) or unit
        from ...heartbeat.experience.stages import unit_task_ids
        return bool(self.experience.store.stages(unit_task_ids(
            dict(full, tasks=full.get("tasks") or []))))

    def _runtime(self, unit: Dict[str, Any], folder: Path) -> SandboxRuntime:
        # A way of the Experience debugger writes in its own subfolder of the
        # folder the user chose, AND NOWHERE ELSE: no folder is granted it -
        # and the other two ways' subfolders are sealed from it: it cannot
        # read them either - nor the application's own code.
        debug = unit.get("debug") if isinstance(unit.get("debug"), dict) else None
        granted = [] if debug else self.folders(unit["id"])
        sealed = list(debug.get("sealed") or []) if debug else []
        return SandboxRuntime(self.policy_for(folder, granted, sealed,
                                              self.code_root if debug else None,
                                              [] if debug else self.read_also(unit["id"])),
                              platform=self.platform,
                              sandbox_enabled=self.sandbox_enabled)

    def folder_of(self, unit: Dict[str, Any]) -> Path:
        """Where a piece of work's runs write: its folder under agent_work -
        or, for a way of the Experience debugger, that way's own subfolder of
        the folder the user chose for it."""
        debug = unit.get("debug") if isinstance(unit.get("debug"), dict) else None
        if debug:
            return Path(debug["folder"])
        # Delegated work given no folder: the one in the workspace named after
        # it (delegate.py, `output_folder_for`).
        try:
            held = self.experience.store.workspace(unit["id"]) if self.experience else None
        except Exception:
            held = None
        output = ((held or {}).get("summary") or {}).get("output_folder")
        if output:
            return Path(output)
        return self.folder_for(unit["name"], unit["id"])

    def folder_in_use(self, folders: Any, unit_id: str = "") -> Optional[Dict[str, str]]:
        """ONE PIECE OF WORK AT A TIME IN A FOLDER (the user, 2026-10-26): the
        run of other work going now - paused too: it will go on - in one of
        these folders, one inside it, or one it is inside: {"folder", "by",
        "run"}; None when they are free. Two versions of a to-do given the
        same folder each changed it, the later over the earlier."""
        mine = []
        for one in folders or []:
            try:
                mine.append(Path(str(one)).resolve())
            except (OSError, ValueError):
                continue
        if not mine:
            return None
        for run in list(self._running.values()):
            if getattr(run, "debug", False) or not run.alive():
                continue
            other = str(run.unit.get("id") or "")
            if not other or other == unit_id:
                continue
            for theirs in self.folders(other):
                held = Path(theirs).resolve()
                for one in mine:
                    if one == held or held in one.parents or one in held.parents:
                        return {"folder": str(one), "by": str(run.unit.get("name") or ""),
                                "run": run.id}
        return None

    @staticmethod
    def folder_said(held: Dict[str, str]) -> str:
        return (f"the folder {held['folder']} is being worked on by \"{held['by']}\" - one "
                "piece of work at a time in a folder: wait until it ends, or stop it")

    def _busy(self, unit: Dict[str, Any]) -> str:
        """Why a run of this work cannot start now - "" when it can.

        THE USER'S OWN WORK: one run at a time, among their own runs. THE
        EXPERIENCE DEBUGGER'S: one run at a time of each way of each of its
        projects - its ways may run side by side, and beside the user's own,
        as the computer has room: each waits its turn as any run does
        (`_room_for`)."""
        if unit.get("debug"):
            if str(unit.get("id") or "") in self.starting:
                return "this one is starting - its process is getting ready"
            if any(run.alive() and run.unit.get("id") == unit["id"]
                   for run in self._running.values()):
                return "this one is already going; stop it first"
            if any(one["unit"].get("id") == unit.get("id") for one in self.waiting):
                return "this one is already waiting to start"
            return ""
        if self.in_subprocess:
            # Each in a process of its own: several pieces of work may go at
            # once, as the computer has room (governor.py) - one run of each.
            if any(run.alive() and not getattr(run, "debug", False)
                   and run.unit.get("id") == unit.get("id")
                   for run in self._running.values()):
                return "this work is already going; stop it first"
            if any(one["unit"].get("id") == unit.get("id") for one in self.waiting):
                return "this work is already waiting to start"
            held = self.folder_in_use(self.folders(unit["id"]), unit["id"])
            return self.folder_said(held) if held else ""
        if any(run.alive() and not getattr(run, "debug", False)
               for run in self._running.values()):
            return "a run is already going; stop it first"
        return ""

    # -- the application's code, sealed while a debugger run is alive -------------
    def hold_code(self, run: "Run") -> Optional[Path]:
        """A run of the Experience debugger starts: the application's code
        is sealed from the agents' code until it ends - on Windows, where
        the home's read grant is shared by every run (runtime/isolation.
        CodeSeal; elsewhere each of its children is kept out on its own).
        The folder held, to give back with `release_code`; None when there
        is nothing to hold: not a debugger run, or no operating system
        isolation to hold it with."""
        if not getattr(run, "debug", False) or not self.sandbox_enabled:
            return None
        root = getattr(run.runtime.policy, "child_code_root", None)
        if root is None:
            return None
        from ...runtime.isolation import CodeSeal
        if self.code_held_elsewhere:
            CodeSeal.held_elsewhere(root)
            return None
        CodeSeal.hold(root)
        return root

    def code_to_hold(self, unit: Dict[str, Any]) -> Optional[Path]:
        """The code a debugger way's own process is to find sealed - held
        by this application from before that process starts until it ends
        (child.launch) - or None: not a debugger way, or nothing to seal."""
        if not unit.get("debug") or not self.sandbox_enabled or self.code_root is None:
            return None
        from ...common.paths import code_root_for_children
        return code_root_for_children()

    @staticmethod
    def release_code(root: Optional[Path]) -> None:
        """A debugger run ended: the code opens again if it was the last."""
        if root is None:
            return
        from ...runtime.isolation import CodeSeal
        CodeSeal.release(root)

    def settle_code(self) -> None:
        """As the application starts, when no debugger run can be alive (an
        interrupted one waits for the user): the code open again, should a
        seal have been left by runs the application ended with. Off the
        caller's thread (runtime/isolation.CodeSeal)."""
        if self.code_root is None or not self.sandbox_enabled:
            return
        from ...common.paths import code_root_for_children
        if code_root_for_children() is None:
            return
        from ...runtime.isolation import CodeSeal
        CodeSeal.settle(self.code_root)

    def going_now(self) -> List[Dict[str, Any]]:
        """EVERY RUN GOING NOW, in brief - for the status readout, which is
        read on every hover: a run goes on when its panel is closed, the
        Experience debugger's included, and the readout is where the user
        sees that it does. Only what is in memory; nothing is read or asked."""
        out: List[Dict[str, Any]] = []
        for run in list(self._running.values()):
            try:
                if not run.alive():
                    continue
                debug = run.unit.get("debug") if isinstance(run.unit.get("debug"), dict) else {}
                used = dict(getattr(run, "used", {}) or {})
                status = "stopping" if getattr(run, "stopping", False) else str(run.status)
                out.append({
                    "id": run.id, "name": str(run.unit.get("name") or ""),
                    "way": str(debug.get("label") or ""), "debugger": bool(debug),
                    "status": status, "phase": str(run.plan.get("phase") or ""),
                    "round": run.plan.get("round"),
                    "minutes": round(run._minutes(), 1),
                    "tokens_in": int(used.get("tokens_in") or 0),
                    "tokens_out": int(used.get("tokens_out") or 0),
                    "calls": int(used.get("calls") or 0),
                    "waiting_for": run.waiting_for()})
            except Exception:        # pragma: no cover - a run mid-change
                log.debug("could not read a going run", exc_info=True)
        return out

    def going(self, debug: bool = False) -> bool:
        """Whether a run is going: of the user's own work, or - `debug` - of
        the Experience debugger's."""
        return any(run.alive() and bool(getattr(run, "debug", False)) == debug
                   for run in list(self._running.values()))

    def start(self, unit: Dict[str, Any], instruction: str = "",
              limits: Any = None, packages: Any = None,
              sound: Any = False, given_room: bool = False,
              unconfined: Any = False,
              folder: str = "", tree: str = "", attempt: int = 0,
              started_by: str = "", call_task: str = "", live_key: str = "",
              stage: Any = None, from_chat: Any = False, routine: str = "") -> Dict[str, Any]:
        """Start a run. `stage`: a work session's ({"project", "title"} - agent/work_stage/): its reviewer, its
        waits and its design loop (`Run._session_parts`). `from_chat`: handed over from the chat - its every call
        foreground (`Run._call`; the user, 2026-11-23). `packages` is "ask" - the user approves each install,
        the default - or "auto". `sound`: a sound is played when this
        session ends (see `Run._ring`). `given_room`: started from the
        queue, its turn come (`start_waiting`). The user's own work is done the quick way; a debugger way is its
        own. A TRY of a to-do
        handed over again (the user, 2026-10-31): `attempt` its number,
        `folder` and `tree` its own - beside the work's, never in them."""
        # WITHOUT THE SANDBOX: the user's own work only, never a debugger way.
        unconfined = bool(unconfined) and not unit.get("debug")
        apart = self._way_apart("start", unit, given_room, {
            "instruction": instruction, "limits": limits, "packages": packages,
            "sound": sound})
        if apart is not None:
            return apart
        with self._lock:
            busy = self._busy(unit)
            if busy:
                return {"error": busy}
            if not instruction.strip() and not self.has_history(unit):
                return {"error": "this is new work: say what you want done"}
            if unit.get("debug") and not given_room:
                waits = self._wait_for_room("start", unit, {
                    "instruction": instruction, "limits": limits,
                    "packages": packages, "sound": sound})
                if waits:
                    return waits
            stage = self._chat_marked(stage)
            if self.in_subprocess:
                tried = {k: v for k, v in (("folder", folder), ("tree", tree),
                                           ("attempt", attempt), ("started_by", started_by),
                                           # a work session's (agent/work_stage/): its calls' task, its live key
                                           ("call_task", call_task), ("live_key", live_key),
                                           ("stage", stage if isinstance(stage, dict) else None),
                                           ("from_chat", bool(from_chat)), ("routine", str(routine or ""))) if v}
                return self._apart("start", unit, instruction=instruction,
                                   limits=limits, packages=packages, sound=sound,
                                   unconfined=unconfined, **tried)
            folder = Path(folder) if folder else self.folder_of(unit)
            run = Run(self, unit, instruction, self._runtime(unit, folder),
                      limits_of(limits), packages=mode_of(packages) if packages not in (None, "") else None,
                      sound=wants_sound(sound), unconfined=unconfined,
                      tree=str(tree or ""), attempt=int(attempt or 0),
                      call_task=str(call_task or ""), live_key=str(live_key or ""),
                      stage=stage if isinstance(stage, dict) else None, from_chat=bool(from_chat),
                      routine=str(routine or ""))
            self._running[run.id] = run
            if started_by:                   # its calls, by their run: that module's
                from ...common.observability.started import mark
                mark("run", run.id, started_by)
            run.start()
            return {"run": run.id, "folder": str(folder), "limits": run.limits,
                    "packages": run.packages_mode, "sound": run.sound,
                    "unconfined": run.unconfined, "way": run.variant}

    # (CONTINUE THOROUGHLY - a quick run's work carried on the thorough way - went, 2026-12-16: "thorough 可以都删掉".)

    def continue_run(self, run_id: str, unit: Dict[str, Any],
                     limits: Any = None, packages: Any = None,
                     from_version: str = "", instruction: str = "",
                     sound: Any = False, given_room: bool = False,
                     unconfined: Any = False, started_by: str = "",
                     approved_plan: str = "", call_task: str = "") -> Dict[str, Any]:
        """Carry a run on from where it stopped, with new limits - and, if
        `packages` is given, a new choice of asking; else the one it had.
        `sound` is this session's own choice: whether one is played when it
        ends - never carried over from the session before.

        `instruction`: what the user wants changed from here, in their own
        words: they join the task, as said (see `Run._alone`).

        `from_version`: continue from that version instead. One that is not
        the latest ROLLS BACK first - the work's files and the run's state
        become that version's - and the run goes on as a new branch, so
        what came after it is kept. A run rolled back may be continued
        whatever it ended as: a finished one too.

        A FINISHED RUN goes on from where it finished only with new words -
        the next thing to do, building on what is done (a new task on top of
        it): the work is taken up again with them. With nothing said, there is
        nothing to go on with.

        A RUN THAT DID NOT STOP CLEANLY - interrupted (the application
        closed), stopped at once, or failed (`CUT_OFF`) - goes on IN PLACE, as
        a Claude CLI session picked up again: its files and plan as it left
        them, told the last steps it took (`_cut_off_steps`) - nothing given
        up, nothing done twice (the user, 2026-11-30; it went back to its last
        save point from 2026-10-26)."""
        unconfined = bool(unconfined) and not unit.get("debug")
        self._mark_chat_run(run_id)
        apart = self._way_apart("continue", unit, given_room, {
            "run_id": run_id, "limits": limits, "packages": packages,
            "from_version": from_version, "instruction": instruction, "sound": sound})
        if apart is not None:
            return apart
        with self._lock:
            busy = self._busy(unit)
            if busy:
                return {"error": busy}
            if unit.get("debug") and not given_room:
                waits = self._wait_for_room("continue", unit, {
                    "run_id": run_id, "limits": limits, "packages": packages,
                    "from_version": from_version, "instruction": instruction,
                    "sound": sound})
                if waits:
                    return waits
            if self.in_subprocess:
                return self._apart("continue", unit, run_id=run_id, limits=limits,
                                   packages=packages, from_version=from_version,
                                   instruction=instruction, sound=sound,
                                   unconfined=unconfined,
                                   **({"started_by": started_by} if started_by else {}),
                                   **({"approved_plan": approved_plan} if approved_plan else {}),
                                   **({"call_task": call_task} if call_task else {}))
            rows = self.db.query("SELECT * FROM work_runs WHERE id = ?", (run_id,))
            if not rows:
                return {"error": "no such run"}
            row = self._row(rows[0])
            if row["unit_id"] != unit["id"]:
                return {"error": "that run is of other work"}
            runtime = self._runtime(unit, Path(row["folder"]))
            rolled: Dict[str, Any] = {}
            from_version = str(from_version or "").strip()
            store = VersionStore(self.run_dir_of(row), runtime.policy)
            milestone = (not from_version and row["status"] in GOES_BACK
                         and bool(store.index()["head"]))
            # CUT OFF, IT GOES ON IN PLACE (GOES_BACK none; the user, 2026-11-30): told the last steps it took.
            if not from_version and row["status"] in CUT_OFF:
                row = dict(row, plan=dict(row["plan"] or {}, resumed_mid_round=_cut_off_steps(row)))
            # Cut off: from the latest round that advanced, when there is one
            # after the last version - else from that version.
            point = store.resume_point() if milestone else None
            if from_version == PROGRESS:
                # Gone on from the progress point, by the user's choice.
                point = store.resume_point()
                if point is None:
                    return {"error": "this run has no progress point after its last version"}
                from_version = ""
            if point is not None:
                try:
                    rolled = self._roll_back(row, store, "", runtime.policy, point=point)
                except (VersionError, SecurityViolation, OSError, ValueError) as exc:
                    return {"error": f"could not go back to {point.get('label', '')}: {exc}"}
            elif milestone:
                from_version = store.index()["head"]
            if from_version:
                index = store.index()
                if from_version not in {one["id"] for one in index["versions"]}:
                    return {"error": f"this run has no version {from_version}"}
                if from_version != index["head"] or milestone:
                    try:
                        rolled = self._roll_back(row, store, from_version,
                                                 runtime.policy)
                    except (VersionError, SecurityViolation, OSError, ValueError) as exc:
                        return {"error": f"could not roll back to {from_version}: {exc}"}
            words = str(instruction or "").strip()
            if not rolled and row["status"] == DONE and not words:
                return {"error": "the run is finished - say what to do next, "
                                 "building on it, to carry it on"}
            if not rolled and row["status"] not in (*CONTINUABLE, DONE):
                return {"error": f"a run that is {row['status']} cannot be continued"}
            run = Run(self, unit, row["instruction"], runtime,
                      limits_of(limits), resumed=row,
                      packages=mode_of(packages) if packages not in (None, "") else None,
                      amend=instruction, sound=wants_sound(sound), unconfined=unconfined,
                      approved_plan=approved_plan, call_task=str(call_task or ""))
            run.amend_users = words_are_users(run.amend_words, started_by)
            self._running[run.id] = run
            if started_by:
                from ...common.observability.started import mark
                mark("run", run.id, started_by)
            run.start()
            return {"run": run.id, "folder": row["folder"], "limits": run.limits,
                    "packages": run.packages_mode, "sound": run.sound,
                    "unconfined": run.unconfined,
                    **({"amending": True} if run.amend_words else {}),
                    **({"rolled_back": rolled} if rolled else {}),
                    **({"from_milestone": rolled.get("version", "")}
                       if milestone and rolled else {})}

    # -- each run in a process of its own (child.py) --------------------------------
    def _room_for(self, head: bool = False) -> str:
        """Why one more run may not start now - "" when it may. EVERY RUN
        COUNTS, the user's and the Experience debugger's ways alike: the
        computer (governor.py) and everything else going side by side
        (common/pool.py) must both have room. And one asked for earlier
        and still waiting goes first - `head`: asked for the first of them."""
        if self.waiting and not head:
            return "runs asked for earlier are waiting first"
        going = sum(1 for run in self._running.values() if run.alive())
        room, why = (self.governor.room(going) if self.governor is not None
                     else (True, ""))
        if room and self.pool is not None:
            room, why = self.pool.may_start("work", key="work-waiting")
        return "" if room else (why or "there is no room now")

    def _wait_for_room(self, kind: str, unit: Dict[str, Any],
                       args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """A run kept waiting while there is no room - None when there is,
        and it starts now. A debugger way waits in the same queue as the
        user's own runs, and is started where it would have been."""
        why = self._room_for()
        if not why:
            return None
        self.waiting.append({"kind": kind, "unit": unit, "args": args,
                             "at": _now(), "why": why,
                             "debug": bool(unit.get("debug"))})
        self.waited_out.pop(str(unit.get("id") or ""), None)
        return {"waiting": True, "why": why, "position": len(self.waiting)}

    def _apart(self, kind: str, unit: Dict[str, Any], **args: Any) -> Dict[str, Any]:
        """A run started in a child process - now, or, while the computer
        has no room for it, when it has (governor.py)."""
        waits = self._wait_for_room(kind, unit, args)
        if waits:
            return waits
        return self._launch(kind, unit, args)

    def waiting_of(self, unit_id: str) -> Optional[Dict[str, Any]]:
        """A run of this unit waiting for room - why, since when, and how
        far along the queue - or None. A debugger way whose process is
        getting ready: starting, since when."""
        if unit_id in self.starting:
            return {"why": "starting", "since": self.starting[unit_id], "position": 0,
                    "kind": "start", "starting": True}
        for at, one in enumerate(list(self.waiting)):
            if one["unit"].get("id") == unit_id:
                return {"why": one.get("why", ""), "since": one.get("at", ""),
                        "position": at + 1, "kind": one.get("kind", "start")}
        return None

    def unwait(self, unit_id: str) -> bool:
        """A waiting run of this unit not started after all."""
        with self._lock:
            kept = [one for one in self.waiting if one["unit"].get("id") != unit_id]
            gone = len(kept) != len(self.waiting)
            self.waiting[:] = kept
        return gone

    def _way_apart(self, kind: str, unit: Dict[str, Any], given_room: bool,
                   args: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """A DEBUGGER WAY IN A PROCESS OF ITS OWN: asked for under the runs'
        lock - busy, new work with no words, or waiting for room - and its
        process started outside it, the way said to be starting until the
        process says its run started or why not. Held, the lock kept every
        other start - the way beside it too - waiting the minute or two the
        process takes. None for any other run."""
        if not (self.in_subprocess and unit.get("debug")):
            return None
        with self._lock:
            busy = self._busy(unit)
            if busy:
                return {"error": busy}
            if kind == "start" and not str(args.get("instruction") or "").strip() \
                    and not self.has_history(unit):
                return {"error": "this is new work: say what you want done"}
            if not given_room:
                waits = self._wait_for_room(kind, unit, args)
                if waits:
                    return waits
            self.starting[str(unit.get("id") or "")] = _now()
            self.started_out.pop(str(unit.get("id") or ""), None)
        try:
            said = self._launch(kind, unit, dict(args, given_room=True))
        finally:
            self.starting.pop(str(unit.get("id") or ""), None)
        if said.get("error") and not given_room:
            self.started_out[str(unit.get("id") or "")] = str(said["error"])
        return said

    def _launch(self, kind: str, unit: Dict[str, Any], args: Dict[str, Any]
                ) -> Dict[str, Any]:
        """A run started in a process of its own - SEEN WHILE IT STARTS (the
        user, 2026-10-27: resumed, and nothing showed for two minutes while
        it was rolled back): in the runs going as "starting", with what its
        process says it is doing (`run_states`)."""
        from .child import launch
        unit_id = str(unit.get("id") or "")
        seen = {"run": str(args.get("run_id") or ""), "unit": unit_id, "kind": kind,
                "since": _now(), "folder": None, "debug": bool(unit.get("debug"))}
        self.coming[unit_id] = seen
        try:
            said = launch(self, kind, unit, seen=lambda folder: seen.update(folder=folder),
                          **args)
        finally:
            self.coming.pop(unit_id, None)
        child = said.pop("child", None)
        if child is not None:
            self._running[child.id] = child
        return said

    def start_waiting(self) -> List[Dict[str, Any]]:
        """The runs asked for while there was no room, started now that there
        is - first asked, first started."""
        started = []
        while True:
            with self._lock:
                if not self.waiting:
                    return started
                why = self._room_for(head=True)
                if why:
                    self.waiting[0]["why"] = why
                    return started
                # Started by itself, the room come: never into a folder other
                # work is in - it waits for the folder, the others go on.
                at = next((n for n, one in enumerate(self.waiting)
                           if one.get("debug") or not self._folder_held(one)), None)
                if at is None:
                    return started
                head = self.waiting.pop(at)
                if not head.get("debug"):
                    started.append(self._launch(head["kind"], head["unit"], head["args"]))
                    continue
            # A debugger way: started as its button would - in a process of
            # its own, or here - outside the lock its start takes.
            started.append(self._start_waited(head))

    def _folder_held(self, one: Dict[str, Any]) -> bool:
        """Whether a run waiting to start waits for its folder now - and,
        so, says so."""
        unit_id = str(one["unit"].get("id") or "")
        held = self.folder_in_use(self.folders(unit_id), unit_id)
        if held:
            one["why"] = (f"waiting for the folder {held['folder']}: \"{held['by']}\" "
                          "is working in it")
        return bool(held)

    def _start_waited(self, one: Dict[str, Any]) -> Dict[str, Any]:
        unit, args = one["unit"], dict(one["args"])
        try:
            if one["kind"] == "continue":
                said = self.continue_run(args.pop("run_id"), unit, given_room=True, **args)
            else:
                said = self.start(unit, given_room=True, **args)
        except Exception as exc:              # pragma: no cover - said on the way
            log.warning("a waiting run could not start", exc_info=True)
            said = {"error": str(exc)}
        if said.get("error"):
            self.waited_out[str(unit.get("id") or "")] = str(said["error"])
        return said

    # -- versions ------------------------------------------------------------------
    @staticmethod
    def run_dir_of(row: Dict[str, Any]) -> Path:
        return Path(row["folder"]) / "runs" / row["id"]

    @staticmethod
    def log_dir_of(row: Dict[str, Any]) -> Path:
        """The run's own folder of logs (see `log_dir_for`)."""
        return log_dir_for(Path(row["folder"]), row["id"], row.get("started_at") or "")

    def open_logs(self, run_id: str) -> Optional[Path]:
        """OPEN LOG FOLDER: the project's run logs shown in the machine's
        own file manager - every run's folder in it, by when it started.
        Made if it is not there yet, and only inside the application's own
        work folder: for a run whose folder is anywhere else nothing is
        made. A run whose logs are still where runs kept them before
        (`runs/<run>/.session/`) has that folder shown instead - its logs
        are there, not in `run_logs/`. None for no such run."""
        row = self.run(run_id)
        if row is None or not row.get("folder"):
            return None
        own = self.log_dir_of(row)
        if own.name == SESSION_DIR and own.is_dir():
            self.open_folder(own)
            return own
        folder = Path(row["folder"])
        logs = folder / LOGS_DIR
        if not logs.is_dir():
            work_root = (Path(self.app_policy.workspace_root) / WORK_DIR).resolve()
            # Or the folder of a way of the Experience debugger - one of the
            # subfolders made in the folder the user chose for its project,
            # and only that one: the run's own.
            from .debug_projects import variant_folder_of
            own = variant_folder_of(self.db, str(row.get("unit_id") or ""))
            if work_root not in folder.resolve().parents and not (
                    own is not None and own.resolve() == folder.resolve()):
                raise PermissionError("the run's folder is not in the application's "
                                      "work folder: no logs are made there")
            ensure_readme(logs)
        self.open_folder(logs)
        return logs

    def _roll_back(self, row: Dict[str, Any], store: VersionStore, version_id: str,
                   policy: WorkspacePolicy,
                   point: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """The run made as it was at a version: its files, the agent's files
        in granted folders (each only if the user has not changed it since),
        its plan and the work's tree. `row` is changed to match, to be
        continued from. What it spent, its packages and its log are kept:
        those happened, whichever line the work is on. `point`: a resume
        point instead of a version - the head and its line stay as they are."""
        manifest = point if point is not None else store.manifest(version_id)
        state = store.get_json(str(manifest.get("state") or ""))
        if not isinstance(state, dict) or not isinstance(state.get("plan"), dict):
            raise VersionError(f"version {version_id or manifest.get('label', '')} holds no state")
        # Every row of its tree read and checked before anything is changed.
        for table, shas in (state.get("tree") or {}).items():
            for sha in shas or []:
                store.get(sha)
        current = row["plan"] or {}
        agents = dict(current.get("granted_writes") or {})
        files = restore_files(store, manifest, Path(row["folder"]), row["id"], policy,
                              progress=getattr(self, "on_progress", None))
        granted = restore_granted(store, manifest, agents, policy)
        restore_tree(store, self.db, work_scope(row["unit_id"], tree_of(row)),
                     state.get("tree") or {})
        for path in granted["restored"]:
            agents[path] = sha_of_file(Path(path))
        plan = dict(state["plan"])
        for name in ("sessions", "total", "used", "packages", "limits", "granted",
                     "calls", "calls_made"):
            if name in current:
                plan[name] = current[name]
        plan["granted_writes"] = agents
        branch = store.move_head(version_id) if point is None else (store.index()["branch"]
                                                                    or "main")
        said = {"version": version_id or str(manifest.get("label") or ""),
                "label": manifest.get("label", ""),
                **({"resume_point": True, "round": manifest.get("round")}
                   if point is not None else {}),
                "branch": branch, "at": _now(),
                "restored": len(files["restored"]), "removed": len(files["removed"]),
                "kept": [f"kept your version of {one}" for one in granted["kept"]],
                "left": granted["left"],
                "not_restored": [*granted["refused"], *files.get("refused", [])],
                "not_kept": files["not_kept"],
                # Installed environments, left as they are - and what changed
                # in each since the version (versions.environments_left).
                **({"environments_left": files["environments"]}
                   if files.get("environments") else {})}
        plan["rolled_back"] = said
        row["plan"] = plan
        row["final"] = state.get("final") or {}
        row["log"] = [*row["log"], {"at": _now(), "what": "rolled back", **said}]
        return said

    def _store_of(self, run_id: str) -> Tuple[Dict[str, Any], VersionStore]:
        row = self.run(run_id)
        if row is None:
            raise VersionError("no such run")
        return row, VersionStore(self.run_dir_of(row))

    def versions(self, run_id: str) -> Dict[str, Any]:
        """A run's versions as a tree: each with its parent and its line,
        what it was saved at and in brief where the run stood - and the
        head, the one it continues from by default."""
        row, store = self._store_of(run_id)
        index = store.index()
        alive = self._alive(run_id)
        point = store.resume_point()
        return {"run": run_id, "head": index["head"], "branch": index["branch"],
                "branches": index["branches"],
                "versions": [with_message(one) for one in index["versions"]],
                # The latest progress point after the head - not a version:
                # nothing checked it.
                "progress": ({"label": point.get("label", ""), "at": point.get("at", ""),
                              "round": point.get("in_round") or point.get("round"),
                              "in_round": bool(point.get("in_round")),
                              "files": len(point.get("files") or {})}
                             if point is not None else None),
                "alive": alive, "status": row["status"]}

    def version(self, run_id: str, version_id: str) -> Dict[str, Any]:
        """One version: its files, the agent's files in granted folders, and
        where the run stood - the to-do list. (Its contract, its deck and its slides went with the thorough way,
        2026-12-16: "thorough 可以都删掉".)"""
        row, store = self._store_of(run_id)
        manifest = store.manifest(version_id)
        state = store.get_json(str(manifest.get("state") or "")) or {}
        plan = state.get("plan") or {}
        return {"run": run_id, "head": store.index()["head"] == version_id,
                "message": with_message(manifest)["message"],
                **{k: manifest[k] for k in ("round", "progress") if k in manifest},
                **{k: manifest.get(k) for k in ("id", "n", "parent", "branch", "label",
                                                "kind", "at", "summary")},
                "files": [{"path": path, "size": one.get("size", 0)}
                          for path, one in sorted((manifest.get("files") or {}).items())],
                "granted": [{"path": path, "size": one.get("size", 0)} for path, one
                            in sorted((manifest.get("granted") or {}).items())],
                "skipped": manifest.get("skipped") or [],
                "phase": plan.get("phase", ""), "status": state.get("status", ""),
                "todo": plan.get("todo") or {}, "rounds": plan.get("rounds") or []}

    def _alive(self, run_id: str) -> bool:
        live = self._running.get(run_id)
        return bool(live and live.alive())

    def stop(self, run_id: str, now: bool = False) -> bool:
        """Stop a run: it wraps up - the to-do list - unless told to stop now. (The deck of what exists went
        with the thorough way, 2026-12-16: "thorough 可以都删掉".)"""
        run = self._running.get(run_id)
        if run is None:
            return False
        run.stopping = True
        if now:
            run.stop_now = True
        # A paused run is let go, to end as it would have: held, it would
        # only notice at its next look; let go, nothing holds the wrap-up.
        run.release(now)
        return True

    def _chat_marked(self, stage: Any) -> Any:
        """A work stage's matter begun from the chat, marked so in what its run is given (`chat`)."""
        if not isinstance(stage, dict) or not callable(self.chat_owned):
            return stage
        try:
            return dict(stage, chat="1") if self.chat_owned(str(stage.get("project") or "")) else stage
        except Exception:
            log.debug("whether a matter is the chat's could not be told", exc_info=True)
            return stage

    def _mark_chat_run(self, run_id: str) -> None:
        """A run carried on of a matter begun from the chat: marked so in its kept plan, before it goes on."""
        if not callable(self.chat_owned):
            return
        row = self.db.query_one("SELECT plan FROM work_runs WHERE id = ?", (str(run_id or ""),))
        try:
            plan = json.loads((row or {}).get("plan") or "{}") or {}
        except ValueError:
            return
        stage = plan.get("work_stage") if isinstance(plan.get("work_stage"), dict) else None
        if not stage or stage.get("chat") == "1":
            return
        marked = self._chat_marked(stage)
        if marked is not stage:
            plan["work_stage"] = marked
            self.db.execute("UPDATE work_runs SET plan = ? WHERE id = ?", (json.dumps(plan, ensure_ascii=False),
                                                                          str(run_id)))

    def interrupt(self, run_id: str) -> bool:
        """STOPPED NOW BY THE USER, AS Esc IN A CLAUDE CLI SESSION (a task's panel; the user, 2026-11-30: "可以随时中断"):
        stopped at once; carried on, it goes on in place (CUT_OFF) - nothing undone. Whether it was going."""
        run = self._running.get(str(run_id or ""))
        if run is None or not run.alive():
            return False
        return self.stop_by_user(run_id, now=True)

    def stop_by_user(self, run_id: str, now: bool = False) -> bool:
        """STOPPED BY THE USER'S OWN PRESS: the command it asked them to approve no longer asked (the user, 2026-12-10) -
        not so when the application closes, or a run is set aside for another: its card waits on."""
        stopped = self.stop(run_id, now=now)
        store = getattr(self, "action_requests", None)
        if stopped and store is not None:
            try:
                store.void_of_runs([run_id], "its work was stopped by the user", kind="outside")
            except Exception:
                log.debug("a stopped work's command could not be let go", exc_info=True)
        return stopped

    def tell(self, run_id: str, words: str, todo: bool = True) -> bool:
        """WORDS FOR A RUN WHILE IT GOES - as one types into a Claude CLI session at work (the user, 2026-11-29): given
        with its next tool's result. False when it is not going here (then it is carried on with them instead).
        `todo`: shown on its to-do list till its next (`heard_meanwhile`) - not a card's answer."""
        run = self._running.get(str(run_id or ""))
        if run is None or not run.alive() or not str(words or "").strip():
            return False
        telling = getattr(run, "tell_words", None)              # a run in a process of its own (child.py)
        if callable(telling):
            return bool(telling(words, todo))
        heard = getattr(run, "heard_meanwhile", None)
        if callable(heard):
            return bool(heard(words, todo))
        tools = getattr(run, "tools", None)
        if tools is None:
            return False
        with tools._log_lock:
            tools.incoming.append(str(words)[:6000])
        return True

    def let_go(self, run_id: str, why: str) -> bool:
        """A RUN PAUSED FOR THE USER, NO LONGER WANTED (the user, 2026-11-29: "拒绝或者不拒绝应该都会wake" - a work said "not
        needed" left its run "waiting for you" for good): ended, `why` kept as its status. Whether it was paused."""
        if self.run_going(run_id):
            return False
        done = self.db.execute("UPDATE work_runs SET status = ?, updated_at = ? WHERE id = ? AND status IN (?, ?)",
                               (f"stopped: {' '.join(str(why or '').split())[:160]}", _now(), str(run_id),
                                WAITING, WAITING_ANSWER))
        let = getattr(done, "rowcount", 0) == 1
        # LET GO AS NOT NEEDED, ITS CARDS TOO (the user, 2026-12-01: "这两个")
        store = getattr(self, "action_requests", None) if let else None
        if store is not None:
            try:
                store.void_of_runs([run_id], f"its work was let go: {' '.join(str(why or '').split())[:160]}")
            except Exception:
                log.debug("a let-go work's cards could not be let go", exc_info=True)
        return let

    def close(self, why: str, seconds: float = CLOSE_SECONDS) -> List[str]:
        """THE APPLICATION CLOSING (the user, 2026-10-28): every run going
        stops cleanly, each keeping where it stands (`Run.close_for`) - side
        by side, waited for at most `seconds`. The ids of those that kept a
        point."""
        runs = [run for run in list(self._running.values()) if run.alive()]
        kept: List[str] = []

        def one(run: "Run") -> None:
            try:
                if run.close_for(why):
                    kept.append(run.id)
            except Exception:                  # pragma: no cover - it goes back then
                log.exception("a run could not keep where it stood: %s", run.id)
        threads = [threading.Thread(target=one, args=(run,), name=f"close-{run.id}",
                                    daemon=True) for run in runs]
        for thread in threads:
            thread.start()
        end = time.time() + seconds
        for thread in threads:
            thread.join(max(0.0, end - time.time()))
        return kept

    def pause(self, run_id: str) -> bool:
        """Pause a run that is going: it stops at its next safe point and
        does nothing until resumed. False for a run that is not going, or is
        already being stopped."""
        run = self._running.get(run_id)
        return bool(run is not None and run.pause())

    def change_settings(self, run_id: str, settings: Dict[str, Any]) -> bool:
        """A going run's settings changed now (`Run.change_settings`). False
        for a run that is not going."""
        run = self._running.get(run_id)
        if run is None or not run.alive():
            return False
        run.change_settings(settings)
        return True

    def resume(self, run_id: str, settings: Optional[Dict[str, Any]] = None) -> bool:
        """A paused run goes on exactly where it stopped - with `settings`
        (packages, limits, sound), when given, as they are now: chosen beside
        Resume while it was paused (the user, 2026-10-27). False for a run
        that is not going."""
        run = self._running.get(run_id)
        if run is None:
            return False
        if settings:
            return bool(run.resume(settings=settings))
        return bool(run.resume())

    def live(self, run_id: str, since: int = 0,
             calls: int = 0) -> Optional[Dict[str, Any]]:
        """The live session of a run: its events after `since`, its model
        calls numbered after `calls` (for the chart of them), where it
        stands, its state, and what it is waiting for the user to answer.
        A run held in this application answers from memory; any other -
        one that was going when the application last closed - from what its
        folder kept. None for no such run."""
        run = self._running.get(run_id)
        if run is not None:
            return run.session(since, calls)
        row = self.run(run_id)
        if row is None:
            return None
        run_dir = self.run_dir_of(row) if row.get("folder") else None
        events = [one for one in (read_session(self.log_dir_of(row)) if run_dir else [])
                  if int(one.get("seq") or 0) > since]
        plan = row["plan"] or {}
        session = (plan.get("sessions") or [{}])[-1]
        used = session.get("used") or {}
        index = VersionStore(run_dir).index() if run_dir else {"versions": [], "head": ""}
        head = next((one for one in index["versions"] if one["id"] == index["head"]), None)
        state = LIVE_INTERRUPTED if row["status"] == INTERRUPTED else LIVE_ENDED
        return {"run": run_id, "events": events[-SESSION_BATCH:],
                "last": max([since, *[int(one["seq"]) for one in events]]),
                "calls": calls_after(plan, calls), "todos": todos_view(plan),
                "state": state, "status": row["status"], "pending": [], "requests":
                _requests_in_brief(plan),
                "progress": {"stage": plan.get("phase", ""), "phase": plan.get("phase", ""),
                             "round": int(plan.get("round") or 0),
                             "rounds_done": len(plan.get("rounds") or []),
                             "used": {"minutes": session.get("minutes"),
                                      "tokens": int(used.get("tokens_in") or 0)
                                      + int(used.get("tokens_out") or 0),
                                      "tokens_in": int(used.get("tokens_in") or 0),
                                      "tokens_out": int(used.get("tokens_out") or 0),
                                      "calls": int(used.get("calls") or 0)},
                             "limits": session.get("limits") or plan.get("limits") or {},
                             "sound": bool(session.get("sound")),
                             "activity": "", "pause_asked": False, "held": False,
                             "stopping": False},
                # Where Continue goes on from: for a run the application
                # closed on, its latest round that advanced, else its last
                # milestone.
                "resumes_from": _resumes_from(run_dir, head)
                if head and row["status"] in GOES_BACK else None}

    def approve(self, run_id: str, request_id: str,
                allow: bool, note: str = "") -> Optional[Dict[str, Any]]:
        """The user's answer to a request to install packages. None when
        there is no such run going, or no such request of it; the request
        as it now stands otherwise - unchanged if it was already settled.
        `note`: the user's own words with it (2026-11-12) - told to the run."""
        run = self._running.get(run_id)
        if run is None or not run.alive():
            return None
        return run.answer(request_id, bool(allow), note)

    def run_states(self) -> List[Dict[str, Any]]:
        """THE RUNS GOING NOW, AND HOW: going, paused or waiting for you -
        and, waiting, for what - so the list of projects shows at a glance
        which one needs you."""
        out = []
        for run in list(self._running.values()):
            if not run.alive():
                continue
            state = run.live_state()
            ask = run._model_ask
            waiting_on = ""
            if state == LIVE_WAITING:
                waiting_on = ("model" if ask is not None and ask.get("status") == PENDING
                              else "packages")
            out.append({"run": run.id, "unit": run.unit.get("id", ""),
                        "debug": bool(run.debug), "state": state, "waiting_on": waiting_on,
                        "why": run.waiting_for(), "activity": run.activity,
                        # For Pause, Resume and Stop where the run is shown
                        # without its panel - the to-do's row of it.
                        "stopping": bool(getattr(run, "stopping", False)),
                        "pause_asked": bool(run.pause_asked)})
        # BEING STARTED, in a process of its own: what it is doing, as it says.
        from .child import starting_said
        for seen in list(self.coming.values()):
            out.append({"run": seen["run"], "unit": seen["unit"], "debug": seen["debug"],
                        "state": "starting", "waiting_on": "", "why": "",
                        "activity": starting_said(seen.get("folder"), seen["kind"]),
                        "since": seen["since"], "stopping": False, "pause_asked": False})
        return out

    # -- the record ---------------------------------------------------------
    def _status_changed(self, run_id: str, status: str) -> None:
        """A RUN'S STATUS CHANGED - told once per change (`on_status`: the Work panel's cards follow their work; the
        user, 2026-11-26: "你这件事情变了之后你应该去更新卡片状态")."""
        known = self.__dict__.setdefault("_statuses", {})
        if known.get(run_id) == status:
            return
        known[run_id] = status
        hook = getattr(self, "on_status", None)
        if hook is not None:
            try:
                hook(run_id, status)
            except Exception:
                log.debug("a run's change of status could not be told", exc_info=True)

    def save(self, run: "Run") -> None:
        # Its threads - a helper's, the monitor's, the checks' - may change the plan as one writes it down: read
        # again, not a failure.
        for attempt in range(5):
            try:
                plan = json.dumps(run.plan, ensure_ascii=False, default=str)
                logged = json.dumps(run.log[-400:], ensure_ascii=False, default=str)
                final = json.dumps(run.final, ensure_ascii=False, default=str)
                break
            except RuntimeError:          # changed while it was read
                if attempt == 4:
                    raise
                time.sleep(0.01)
        row = (run.id, run.unit["id"], run.unit["name"], str(run.folder),
               run.status, run.instruction, plan, logged, final, run.started_at,
               run.ended_at, _now())
        self.db.execute(
            "INSERT INTO work_runs (id, unit_id, unit_name, folder, status, "
            "instruction, plan, log, final, started_at, ended_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO "
            "UPDATE SET status = excluded.status, plan = excluded.plan, log = "
            "excluded.log, final = excluded.final, ended_at = "
            "excluded.ended_at, updated_at = excluded.updated_at", row)
        self._status_changed(run.id, run.status)

    @staticmethod
    def _row(row: Any) -> Dict[str, Any]:
        entry = dict(row)
        for name, default in (("plan", {}), ("log", []), ("final", {})):
            try:
                entry[name] = json.loads(entry[name] or "null") or default
            except ValueError:
                entry[name] = default
        return entry

    def runs(self, unit_id: str = "") -> List[Dict[str, Any]]:
        rows = (self.db.query("SELECT * FROM work_runs WHERE unit_id = ? ORDER "
                              "BY started_at DESC LIMIT 30", (unit_id,))
                if unit_id else
                self.db.query("SELECT * FROM work_runs ORDER BY started_at "
                              "DESC LIMIT 30"))
        out = []
        for row in rows:
            entry = self._row(row)
            # A try the user removed (the to-do's Remove): its files are kept.
            if (entry.get("plan") or {}).get("hidden"):
                continue
            live = self._running.get(entry["id"])
            entry["alive"] = bool(live and live.alive())
            entry["stopping"] = bool(live and live.alive() and live.stopping)
            # WHICH TRY OF A TO-DO IT IS (V1, V2...), and whose tree it has.
            entry["attempt"] = int((entry.get("plan") or {}).get("attempt") or 0)
            entry["tree"] = tree_of(entry)
            if entry["alive"]:
                # As it is this moment - paused the moment it was asked, not
                # when the run next saves itself.
                entry["status"] = live.status
                entry["paused"] = live.pause_asked
            entry["continuable"] = (not entry["alive"]
                                    and entry["status"] in CONTINUABLE)
            # Finished: carried on only with words - the next thing to do.
            entry["extendable"] = not entry["alive"] and entry["status"] == DONE
            # Its versions in brief - how many, and the one it goes on from;
            # the tree itself is asked for when it is opened.
            index = (VersionStore(self.run_dir_of(entry)).index() if entry.get("folder")
                     else {"versions": [], "head": "", "branch": ""})
            head = next((one for one in index["versions"] if one["id"] == index["head"]),
                        {})
            entry["versions"] = {"count": len(index["versions"]), "head": index["head"],
                                 "branch": index["branch"]}
            # Its last milestone - where Continue goes on from for a run the
            # application closed on.
            entry["milestone"] = (_resumes_from(self.run_dir_of(entry), head)
                                  if head else None)
            # WHAT IT MADE, to open (the user, 2026-10-27: not the logs alone).
            entry["results"] = self.results_of(entry)
            # THE FULL TRANSCRIPT, as the files it is kept in - and where
            # they are: the project's run logs, and this run's folder in
            # them (where an older run's are, if it kept them in its own).
            own_logs = self.log_dir_of(entry) if entry.get("folder") else None
            entry["transcript"] = ([str(one) for one in transcript_files(own_logs)]
                                   if own_logs else [])
            entry["log_dir"] = (str(Path(entry["folder"]) / LOGS_DIR)
                                if entry.get("folder") else "")
            entry["run_log_dir"] = str(own_logs) if own_logs else ""
            # ITS MODEL CALLS, one by one, for the chart of them over time -
            # as the run holds them this moment while it goes - given once,
            # here, and not again inside its plan.
            plan = entry.get("plan") or {}
            entry["calls"] = calls_after(live.plan if entry["alive"] else plan)
            plan.pop("calls", None)
            # Whether a sound is played when its session ends - the latest
            # session's own choice.
            entry["sound"] = bool(((plan.get("sessions") or [{}])[-1] or {}).get("sound"))
            out.append(entry)
        return out

    def run(self, run_id: str) -> Optional[Dict[str, Any]]:
        rows = self.db.query("SELECT * FROM work_runs WHERE id = ?", (run_id,))
        return self._row(rows[0]) if rows else None

    def handed_of(self, run_id: str) -> Optional[List[Any]]:
        """WHAT A RUN HANDED, ALONE - its plan's "handed", read by SQLite itself, never its log nor the rest of its plan
        (the user, 2026-12-08: the Work list 1.1-1.4 s, a thing's 22 runs read whole for it - "3个都改"); None for no
        such run. Its plan not JSON SQLite can read: the whole run read, as `run`."""
        try:
            rows = self.db.query("SELECT json_extract(plan, '$.handed') AS handed FROM work_runs WHERE id = ?",
                                 (run_id,))
        except Exception:
            run = self.run(run_id)
            return None if run is None else list((run.get("plan") or {}).get("handed") or [])
        if not rows:
            return None
        try:
            handed = json.loads(rows[0]["handed"] or "null")
        except (TypeError, ValueError):
            handed = None
        return handed if isinstance(handed, list) else []

    def work_folders(self, unit: Dict[str, Any]) -> List[Path]:
        """WHAT THIS PROJECT'S WORK MADE ITS OWN (the user, 2026-10-31): its
        folder in agent_work and each try's - only folders inside agent_work,
        never one of the user's that the work was given."""
        root = (Path(self.app_policy.workspace_root) / WORK_DIR).resolve()
        found = [self.folder_of(unit)] + [Path(str(row["folder"])) for row in self.db.query(
            "SELECT DISTINCT folder FROM work_runs WHERE unit_id = ? AND folder != ''",
            (unit["id"],))]
        out: List[Path] = []
        for one in found:
            try:
                one = one.resolve()
            except OSError:
                continue
            if one != root and root in one.parents and one not in out:
                out.append(one)
        return out

    def clear_preview(self, unit: Dict[str, Any]) -> Dict[str, Any]:
        """What Clear would move to the Recycle Bin: each folder, its files and
        their size - and whether it may be cleared now."""
        folders = []
        for one in self.work_folders(unit):
            files = size = 0
            if one.is_dir():
                for _base, _dirs, names in os.walk(one):
                    for name in names:
                        files += 1
                        try:
                            size += (Path(_base) / name).stat().st_size
                        except OSError:
                            pass
            folders.append({"path": str(one), "files": files, "bytes": size})
        return {"folders": [one for one in folders if one["files"]],
                "busy": self._clear_busy(unit)}

    def _clear_busy(self, unit: Dict[str, Any]) -> str:
        """Why the work's folders may not be cleared now - "" when they may."""
        for row in self.db.query("SELECT id FROM work_runs WHERE unit_id = ?", (unit["id"],)):
            live = self._running.get(row["id"])
            if live is not None and live.alive():
                return "its work is going - stop it first"
        if self.waiting_of(unit["id"]) or unit["id"] in self.coming:
            return "its work is about to start - cancel it first"
        return ""

    def clear(self, unit: Dict[str, Any]) -> Dict[str, Any]:
        """CLEAR (the user, 2026-10-31): everything in the project's own work
        folders moved to the Recycle Bin - the project, its runs and every
        record of them stay; the folders are left there, empty. Not while its
        work goes."""
        from ...platform_layer.trash import move_to_trash
        busy = self._clear_busy(unit)
        if busy:
            return {"error": busy}
        cleared, failed = [], []
        for one in self.work_folders(unit):
            if not one.is_dir():
                continue
            for child in sorted(one.iterdir()):
                try:
                    move_to_trash(child)
                except Exception as exc:
                    failed.append({"path": str(child), "error": str(exc)[:200]})
            cleared.append(str(one))
        return {"cleared": cleared, **({"failed": failed} if failed else {})}

    def run_going(self, run_id: str) -> bool:
        """Whether that run is working this moment."""
        live = self._running.get(run_id)
        return live is not None and live.alive()

    def add_handed(self, run_id: str, item: Dict[str, Any]) -> bool:
        """ONE MORE THING ON AN ENDED RUN'S LIST, BY CODE (the user, 2026-12-08: the reviewer's last points "也做 作为一个特殊
        deliverable") - in place of one of the same kind and title; never while the run goes on. False when not added."""
        row = self.run(run_id)
        if row is None or self.run_going(run_id):
            return False
        plan = dict(row.get("plan") or {})
        plan["handed"] = handed.kept(list(plan.get("handed") or []), dict(item, at=_now()))
        self.db.execute("UPDATE work_runs SET plan = ? WHERE id = ?", (json.dumps(plan, ensure_ascii=False), run_id))
        return True

    def save_handed(self, run_id: str, n: int, words: Any) -> Optional[Dict[str, Any]]:
        """WHAT WAS HANDED OVER, AS THE USER CHANGED IT (the user, 2026-11-01:
        Save in the note on the desktop): its words - an email's body, an
        event's details, the text - in place of the work's, marked theirs
        (`edited_at`); opened again from anywhere, it is this, and the work
        carried on goes on from it (handed.users_version). None when the
        run, the item or words to change are not there; {"error"} while the
        run works again - nothing is saved over what it is changing (the
        user: a result is opened, and saved, once the work is done)."""
        row = self.run(run_id)
        if row is None:
            return None
        plan = dict(row.get("plan") or {})
        items = list(plan.get("handed") or [])
        if not 0 <= int(n) < len(items):
            return None
        if self.run_going(run_id) and not items[n].get("ready"):
            # A way handed over is done (`Run._hand_over`): theirs to change.
            return {"error": "going"}
        key = handed.WORDS_OF.get(str(items[n].get("kind") or ""))
        if not key:
            return None
        if key == "parts":
            # A form's parts, each its words as the user changed them.
            given = list(words) if isinstance(words, (list, tuple)) else [str(words or "")]
            parts = [dict(one, text=str(given[at])[:handed.PART_MOST]) if at < len(given)
                     else dict(one) for at, one in enumerate(items[n].get("parts") or [])]
            items[n] = dict(items[n], parts=parts, edited_at=_now())
        else:
            items[n] = dict(items[n], **{key: str(words or "")[:handed.LONG]}, edited_at=_now())
        plan["handed"] = items
        self.db.execute("UPDATE work_runs SET plan = ? WHERE id = ?",
                        (json.dumps(plan, ensure_ascii=False), run_id))
        return items[n]

    def told_on_todos(self, run_id: str, words: str) -> bool:
        """WORDS FROM THE CHAT A STOPPED RUN IS CARRIED ON WITH, ON ITS TO-DO LIST (the user, 2026-12-23: 0.0.17 given to a
        run done since 12-21, its list still the old one, all done - "停了再开始的时候要不要更新一下" - "好的"): as words
        handed to it while it goes are (`heard_meanwhile`), till its own next list (`todos_view`). Only while it does not
        go - written before it is carried on. Whether they were."""
        row = self.run(run_id)
        if row is None or not str(words or "").strip() or self.run_going(run_id):
            return False
        plan = dict(row.get("plan") or {})
        told = list(plan.get("todos_told") or [])[-(TODOS_TOLD_MOST - 1):]
        plan["todos_told"] = told + [{"at": _now(), "text": _told_gist(words)}]
        self.db.execute("UPDATE work_runs SET plan = ? WHERE id = ?",
                        (json.dumps(plan, ensure_ascii=False), run_id))
        return True

    def hide_run(self, run_id: str) -> bool:
        """A TRY REMOVED by the user (the to-do's Remove, 2026-10-31): not
        listed in its work again. Nothing is deleted - its files stay. Not
        while it goes."""
        row = self.run(run_id)
        live = self._running.get(run_id)
        if row is None or (live is not None and live.alive()):
            return False
        plan = dict(row.get("plan") or {}, hidden=True)
        self.db.execute("UPDATE work_runs SET plan = ? WHERE id = ?",
                        (json.dumps(plan, ensure_ascii=False), run_id))
        return True

    def latest_of(self, unit_id: str) -> Optional[Dict[str, Any]]:
        """A work's latest run - continued, its last session's - with whether
        it is going this moment (`alive`) and, going, its status as it is."""
        rows = self.db.query("SELECT * FROM work_runs WHERE unit_id = ? ORDER BY "
                             "started_at DESC LIMIT 1", (unit_id,))
        if not rows:
            return None
        entry = self._row(rows[0])
        live = self._running.get(entry["id"])
        entry["alive"] = bool(live and live.alive())
        if entry["alive"]:
            entry["status"] = live.status
        return entry

#: The longest command asked on a card: shown whole, and what is shown is what runs.
OUTSIDE_SHOWN_MOST = 6000


def _settle_requests(plan: Dict[str, Any], why: str) -> bool:
    """Every request still waiting for an answer, ended as not approved.
    Whether there was one."""
    settled = False
    for request in (plan.get("packages") or {}).get("requests") or []:
        if request.get("status") == PENDING:
            request.update(status=UNANSWERED, answered_at=_now(), note=why)
            settled = True
    # A COMMAND ASKED TO BE APPROVED: one on a card waits on there (2026-12-10) - one kept here alone, nobody to answer.
    for request in plan.get("approvals") or []:
        if isinstance(request, dict) and request.get("status") == PENDING:
            request.update(**({"status": ON_ITS_CARD} if request.get("card") else
                              {"status": UNANSWERED, "answered_at": _now(), "note": why}))
            settled = True
    # A wait on the model, too: a session continued looks at the model anew.
    for ask in plan_waits(plan):
        if ask.get("status") == PENDING:
            ask.update(status=UNANSWERED, answered_at=_now(), note=why)
            settled = True
    return settled


def _requests_in_brief(plan: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Every request the run made of the user, by its id, as it now stands -
    so the session shows each answered one with its answer."""
    out = {}
    for one in list((plan.get("packages") or {}).get("requests") or []):
        if isinstance(one, dict) and one.get("id"):
            out[one["id"]] = {"status": one.get("status", ""), "note": one.get("note", ""),
                              "kind": "packages"}
    for one in plan_waits(plan):
        out[one["id"]] = {"status": one.get("status", ""), "note": one.get("note", ""),
                          "kind": "model"}
    for one in list(plan.get("approvals") or []):
        if isinstance(one, dict) and one.get("id"):
            out[one["id"]] = {"status": one.get("status", ""), "note": one.get("note", ""),
                              "kind": "action"}
    return out


def plan_waits(plan: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The waits on the model a run's plan kept."""
    return [one for one in list(plan.get("model_waits") or [])
            if isinstance(one, dict) and one.get("id")]


#: Where a provider's credit is bought: only paying mends a quota of credit.
BILLING_PAGES = {"anthropic": "https://console.anthropic.com/settings/billing"}


def _model_as_permission(ask: Dict[str, Any]) -> Dict[str, Any]:
    """A wait on the model, as the session shows a request of the user's:
    what failed and why, what to do and where, when it looks again by
    itself - answered with POST /api/work/approve: allow is "try again
    now", deny "end the run"."""
    trouble = ask.get("trouble", "")
    provider, name = ask.get("provider", ""), ask.get("provider_name", "") or "the model"
    state = ask.get("state", "")
    if trouble == MODEL_STUCK:
        title = f"{name} has not answered for {_seconds_said(TEMPORARY_CAP_SECONDS)}"
        fix = {"action": "settings", "provider": provider,
               "label": "Choose another model in Settings"}
        note = ("It stopped trying by itself, so as not to spend your usage on calls that "
                "do not answer: press Try again when you want it to go on.")
    elif trouble == MODEL_LIMIT:
        title = f"{name}: usage limit reached"
        fix = {"action": "settings", "provider": provider,
               "label": "Choose another model in Settings"}
        note = ("It goes on by itself a minute after the limit resets." if ask.get("resets_at")
                else "The provider did not say when it resets: it looks again every "
                     f"{int(LIMIT_LOOK_SECONDS // 60)} minutes and goes on once it answers.")
    else:
        sign_in = state in ("authentication_required", "credential_invalid")
        title = f"{name} needs you" + (": sign in again" if sign_in else "")
        fix = {"action": "sign_in" if sign_in else "settings", "provider": provider,
               "label": f"Sign in to {name} again" if sign_in
               else "Open Settings - Models"}
        if any(one in str(ask.get("reason", "")).lower() for one in _PAID_WORDS) \
                and provider in BILLING_PAGES:
            fix["url"] = BILLING_PAGES[provider]
            fix["url_label"] = f"{name} billing"
        note = ("Mend it, then press Try again - or leave it: it looks again now and then, "
                "and goes on by itself once the model answers.")
    return {"id": ask.get("id", ""), "kind": "model", "trouble": trouble, "title": title,
            "what": ask.get("reason", ""), "provider": provider, "provider_name": name,
            "state": state, "asked_at": ask.get("asked_at", ""),
            "status": ask.get("status", ""), "resets_at": ask.get("resets_at", ""),
            "next_look": ask.get("next_look", ""), "looks": int(ask.get("looks") or 0),
            "fix": fix, "note": note + " Waiting does not count against its minutes."}


def _as_permission(request: Dict[str, Any]) -> Dict[str, Any]:
    """A request waiting for the user, as the session shows any kind of
    permission: what is asked, why, and how to answer it (POST
    /api/work/approve with its id)."""
    packages = [str(one) for one in request.get("packages") or []]
    npm = request.get("ecosystem") == "npm"
    return {"id": request.get("id", ""), "kind": "packages",
            "title": "Install JavaScript packages" if npm else "Install Python packages",
            "what": ", ".join(packages),
            "items": packages, "why": request.get("why", ""),
            "asked_at": request.get("asked_at", ""), "status": request.get("status", ""),
            "note": ("From the public npm registry, with every install script off, into "
                     "the work's node_modules. The run waits for your answer; the wait does "
                     "not count against its minutes." if npm else
                     "From PyPI, wheels only, into this run's own folder. The run "
                     "waits for your answer; the wait does not count against its "
                     "minutes.")}


def _approval_as_permission(request: Dict[str, Any]) -> Dict[str, Any]:
    """A command the work agent asks the user to approve, without the
    sandbox (unconfined.py): exactly what would run, where, why, and the
    ways it says it tried."""
    return {"id": request.get("id", ""), "kind": "action",
            "title": "Run a command outside the sandbox",
            "what": request.get("command", ""), "items": [request.get("command", "")],
            "shell": request.get("shell", ""), "cwd": request.get("cwd", ""),
            "why": request.get("why", ""), "tried": list(request.get("tried") or []),
            "asked_at": request.get("asked_at", ""), "status": request.get("status", ""),
            "note": ("Approved, this exact command runs once, on this computer, as you - "
                     "outside the sandbox. The run waits for your answer; the wait does "
                     "not count against its minutes.")}


#: What the agent wrote, as the monitor is shown it whole: a file written or
#: changed, a thing handed to the user (an email, a message), at most this long.
MONITOR_DRAFT = 3000
MONITOR_DRAFT_TOOLS = {"write_file": ("content",), "edit_file": ("new_text", "new", "content"),
                       "hand_over": ("subject", "to", "body", "text", "content")}


def _monitor_draft(entry: Dict[str, Any]) -> str:
    """A tool that writes: what it wrote, for the monitor to read whole."""
    names = MONITOR_DRAFT_TOOLS.get(str(entry.get("tool") or ""))
    args = entry.get("arguments") if isinstance(entry.get("arguments"), dict) else {}
    if not names or not args:
        return ""
    parts = [f"{name}: {args[name]}" for name in names if str(args.get(name) or "").strip()]
    if not parts:
        return ""
    return "\n    WHAT IT WROTE:\n    " + _clip("\n".join(parts), MONITOR_DRAFT).replace(
        "\n", "\n    ")


class _Monitor:
    """THE QUICK WAY'S MONITOR (the user, 2026-10-31: "类似Claude CLI 的
    monitor"): on a thread of its own, beside the agent. When the agent
    writes a file, runs something or ends a turn, it looks - at most once
    every MONITOR_EVERY seconds - at what the agent did since it last
    looked, looks up with its own tools (the user's records and files, what
    was learned of their work, the work's files) what bears on it, and, where
    the agent differs from the user, REMINDS it: the reminder goes with the
    agent's next tool result, or its next message. It never stops nor
    pauses it (the user: "只提醒，不暂停"), and is the same model as the
    agent's (the user: "同一个"). THE AGENT NEVER WAITS FOR IT (the user:
    "要明确worker不用等监察者"): telling it something is a flag set, and a
    reminder is taken only when it is there - at the end too; the run ended,
    a look under way is let go. Every look and reminder is in the live
    session; what it spends is the run's, under "monitor"."""

    def __init__(self, run: "Run") -> None:
        self.run = run
        self._lock = threading.Lock()
        self._looking = threading.Lock()
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None
        #: Where in the run's log it last looked up to.
        self._from = len(run.log)
        #: Something happened since it last looked; a turn's report, if one ended.
        self._due = False
        self._turn: Optional[Dict[str, str]] = None
        self._last = 0.0
        self.looks = 0
        #: Reminders not yet given the agent; and every one it gave.
        self.pending: List[str] = []
        self.said: List[str] = []
        self.stopped = False
        self.tools = WorkTools(run._checking_runtime(),
                               log=lambda name, said: run._tool_used(name, said, who="monitor"))
        self.tools.only = MONITOR_TOOLS
        self.tools.records_db = run.tools.records_db
        self.tools.leave_out = run.tools.leave_out
        self.tools.learned = run.tools.learned
        self.tools.people = run.tools.people
        self.tools.searcher = run.tools.searcher
        self.tools.know_addresses(run.instruction)
        # The run ended or stopped: a look under way ends at its next tool.
        self.tools.stopped = lambda: self.stopped or run.stop_now or run.stopping

    def seen(self, tool: str = "", turn: Optional[Dict[str, str]] = None) -> None:
        """Something to look at: a tool of the agent's that writes or runs,
        or a turn ended (`turn`: its report and what is next)."""
        if self.stopped or (tool and tool not in MONITOR_ON):
            return
        if turn is not None and not tool:
            with self._lock:                  # a turn ended: its report kept for the next look, none begun for it
                self._turn = turn
            return
        with self._lock:
            self._due = True
            if turn is not None:
                self._turn = turn
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._loop, daemon=True,
                                                name=f"monitor-{self.run.id}")
                self._thread.start()
        self._wake.set()

    def _loop(self) -> None:
        while not self.stopped:
            self._wake.wait(5.0)
            self._wake.clear()
            if self.stopped:
                return
            if time.monotonic() - self._last < MONITOR_EVERY:
                continue
            if self._looking.acquire(blocking=False):
                try:
                    self.look()
                finally:
                    self._looking.release()

    def look(self) -> None:
        """One look: what the agent did since the last, looked up and judged
        - a reminder kept for the agent where it differs."""
        run = self.run
        with self._lock:
            if not self._due or self.looks >= MONITOR_MOST or self.stopped:
                return
            if run.stop_now or run.stopping or not run._unpaused.is_set():
                return
            self._due = False
            turn, self._turn = self._turn, None
            start, self._from = self._from, len(run.log)
            self.looks += 1
        try:
            did = [one for one in run.log[start:] if one.get("what") == "tool"][-MONITOR_SEEN:]
            lines = [f"  {one.get('tool')}({_short_args(str(one.get('tool')), one.get('arguments'))})"
                     f" -> {_clip(str(one.get('result') or ''), 300)}"
                     + _monitor_draft(one) for one in did]
            changed = [str(one) for one in (run.plan.get("changed_files") or [])[-20:]]
            content = MONITOR_LOOK.format(
                work=run._monitor_brief(),
                did="\n".join(lines) or "  (no tool since)",
                turn=("" if not changed else "FILES IT HAS CHANGED: " + ", ".join(changed) + "\n")
                + (f"\nITS TURN ENDED. IT REPORTED: {_clip(turn.get('report', ''), 3000)}\n"
                   f"IT SAYS IT DOES NEXT: {_clip(turn.get('next', ''), 800)}\n" if turn else ""),
                said="\n".join(f"  - {one}" for one in self.said) or "  (nothing yet)")
            run._event("monitor", "stage", "The monitor looks at what the agent did")
            said = run._ask(_unlearned(MONITOR_SYSTEM, MONITOR_UNLEARNED_WORDS, getattr(run, "finder", None)),
                            [{"role": "user", "content": content}], self.tools,
                            writing=False, rounds=MONITOR_ROUNDS, work=False, who="monitor",
                            quiet=True,
                            language=in_english("the reminder, as the work agent reads it"))
            if self.stopped:
                return              # the run ended meanwhile: nothing to remind
            evidence = [str(one) for one in (said or {}).get("evidence") or [] if str(one).strip()]
            remind = str((said or {}).get("remind") or "").strip()
            about = str((said or {}).get("about") or "").strip()
            if (said or {}).get("differs") is True and remind and evidence:
                note = f"{_clip(remind, 800)} (evidence: {_clip('; '.join(evidence), 600)})"
                with self._lock:
                    self.pending.append(note)
                    self.said.append(about or _clip(remind, 160))
                run._event("monitor", "milestone", f"The monitor reminds the agent: "
                           f"{_clip(remind, 200)}", full=note)
            else:
                run._event("monitor", "stage", "The monitor found nothing that differs")
        except Exception:                 # pragma: no cover - the work goes on without it
            log.warning("the monitor could not look", exc_info=True)
        finally:
            self._last = time.monotonic()

    def take(self) -> List[str]:
        """The reminders not yet given - given now, once."""
        with self._lock:
            out, self.pending = self.pending, []
        return out

    def before_done(self) -> List[str]:
        """Said done: the reminders it found and has not given yet - taken
        at once. Nothing is waited for: a look under way is not."""
        return self.take()

    def stop(self) -> None:
        self.stopped = True
        self._wake.set()


class Run:
    """One run: one model's own loop of turns, its final checks and its README - paused, not rushed, when a limit
    comes, and continued from there."""

    #: Seconds spent waiting for the user's answers (set per run, below).
    waited = 0.0
    #: Seconds held paused at a safe point, and when the hold going on now
    #: began (0: none) - neither is the run's time (set per run, below).
    paused_for = 0.0
    _held_since = 0.0

    def __init__(self, owner: WorkRuns, unit: Dict[str, Any], instruction: str,
                 runtime: SandboxRuntime, limits: Dict[str, int],
                 resumed: Optional[Dict[str, Any]] = None,
                 packages: Optional[str] = None, amend: str = "",
                 sound: bool = False, unconfined: bool = False,
                 approved_plan: str = "",
                 tree: str = "", attempt: int = 0,
                 call_task: str = "", live_key: str = "",
                 stage: Optional[Dict[str, Any]] = None, from_chat: bool = False, routine: str = "") -> None:
        self.owner = owner
        self.unit = unit
        #: A WAY OF THE EXPERIENCE DEBUGGER (see `debug_projects.py`), not a
        #: piece of the user's own work: nothing of it is looked up in, or
        #: written to, the user's learned experience.
        debug = unit.get("debug") if isinstance(unit.get("debug"), dict) else {}
        self.debug = bool(debug)
        # The user's own work: the quick way - a run of before whose plan says "full" goes on the quick way too (the
        # thorough way went, 2026-12-16: "thorough 可以都删掉"). A debugger way: one model alone.
        self.variant = (str(debug.get("variant")) if debug.get("variant") in ALONE_WAYS else SINGLE) if debug else QUICK
        #: The single model's tool calls so far - a turn with none, that does
        #: not say it is done, has not moved the work.
        self._worker_tools = 0
        #: WHAT MOVED THE WORK, counted (PROGRESS_TOOLS; the user, 2026-11-24): files written, tools that change
        #: something, questions new to the user - a turn that moved none of them only looked again.
        self._writes_made = 0
        self._progress_marks = 0
        self.instruction = instruction.strip()
        #: The user's words this session was continued with - they join the task, as said. Only a continued run has
        #: them.
        self.amend_words = str(amend or "").strip()[:INSTRUCTION_CHARS] if resumed else ""
        #: Whether they are the user's own (`words_are_users`) - set by who carries the run on.
        self.amend_users = words_are_users(self.amend_words)
        self.runtime = runtime
        self.limits = limits
        #: A SOUND WHEN THIS SESSION ENDS - the user's choice for it alone:
        #: played once, as it ends, however it ends (see `_ring`).
        self.sound = bool(sound)
        self._rung = False
        self.folder = Path(runtime.policy.write_root)
        self.resumed = resumed is not None
        self.id = resumed["id"] if resumed else f"run_{uuid.uuid4().hex[:16]}"
        self.status = "running"
        self.log: List[Dict[str, Any]] = list(resumed["log"]) if resumed else []
        self.final: Dict[str, Any] = {}
        self.started_at = resumed["started_at"] if resumed else _now()
        #: ITS LOGS - the live session and the full transcript - in the
        #: project's run logs, a folder of its own named by when it started
        #: (or, for a run from before, where it kept them: see `log_dir_for`).
        self.log_dir = log_dir_for(self.folder, self.id, self.started_at)
        self.ended_at = ""
        self.stopping = False
        self.stop_now = False
        self.stop_reason = ""
        self._thread: Optional[threading.Thread] = None
        self.began = time.time()
        #: Seconds spent waiting for the user to answer a request: not the
        #: run's time, so not counted against its limit.
        self.waited = 0.0
        #: The requests being waited on, each with what wakes its wait.
        self._answers: Dict[str, threading.Event] = {}
        self._answer_lock = threading.Lock()
        #: WAITING ON THE MODEL (`_wait_for_model`): the wait going on - one
        #: for every thread whose call failed - and, once a wait ended the
        #: run, why: then no other call is made. `_model_kick` moves when you
        #: say to try again now.
        self._model_ask: Optional[Dict[str, Any]] = None
        self._model_lock = threading.RLock()
        self._model_shut = ""
        self._model_kick = 0
        #: Threads waiting on the model now, and since when: the time is
        #: counted once, however many wait together (`_waiting_ends`).
        self._model_waiters = 0
        self._model_waiting_since = 0.0
        #: THE QUICK WAY'S MONITOR - made once its tools are (`_alone`) - and
        #: how often an end said was held for its reminders.
        self.monitor: Optional[_Monitor] = None
        self._held_for_monitor = 0
        #: PAUSING. Clear while the user has the run paused: the run looks at
        #: it at each safe point - before a model call, before a tool call,
        #: between rounds - and is held there, doing nothing, until it is set
        #: again; then it goes on exactly there, its conversation in memory.
        self._unpaused = threading.Event()
        self._unpaused.set()
        self.paused_for = 0.0
        self._held_since = 0.0
        #: THE LIVE SESSION: its last events in memory, numbered in order
        #: across the run's sessions, and kept in its folder as they come.
        self._events: deque = deque(maxlen=SESSION_EVENTS)
        self._events_lock = threading.Lock()
        self._seq = 0
        #: What it is doing this moment, and which part of the run it is in.
        self.activity = ""
        self.stage_now = ""
        if resumed:
            for one in read_session(self.log_dir):
                self._events.append(one)
                self._seq = max(self._seq, int(one["seq"]))
        #: This session's use; earlier sessions' is in the plan.
        self.used = {"calls": 0, "tokens_in": 0, "tokens_out": 0}
        #: What the call going now has used so far - a call that runs its
        #: tools itself (Claude Code, natively) is many rounds of the model -
        #: counted toward the limits until the call's own count is added.
        self._inflight: Dict[int, Dict[str, int]] = {}
        #: The bookkeeping of a call that ended - its tokens, its record, its
        #: transcript - one at a time: two calls can end together.
        self._books = threading.RLock()
        #: What its cards, summaries and slides are written in: the user's
        #: display language, as set when the run started.
        self.language = owner.experience.language() \
            if hasattr(owner.experience, "language") else "English"
        # A try's own tree (the user, 2026-10-31) - continued, the one it had.
        self.tree = tree_of(resumed) if resumed else str(tree or "")
        self.attempt = int(((resumed or {}).get("plan") or {}).get("attempt") or 0) \
            if resumed else int(attempt or 0)
        self.scope = work_scope(unit["id"], self.tree)
        # (ITS TREE OF CARDS, written by the thorough way alone, went with it, 2026-12-16: "thorough 可以都删掉".)
        #: WHAT WAS LEARNED OF THE USER'S WORK (learning/find.py): asked by
        #: the quick agent (the full way's reviewer, and the way with no context,
        #: went with the thorough way, 2026-12-16). Nothing a run does is learned. A debugger
        #: way is given nothing of its project's folders (debug "leave_out"),
        #: and nothing learned after its try began (`_user_db`). NONE WHILE `LEARNED_FOR_WORK` IS OFF (the user,
        #: 2026-11-24): what the learning read is given to no reviewer or builder.
        self.finder = Finder(self._user_db(), _left_out(unit)) \
            if LEARNED_FOR_WORK and self.variant == QUICK and \
            self._user_db() is not None else None
        #: The questions asked last and not answered yet: their number in
        #: the asking answer -> their row in work_run_questions.
        self._asked: Dict[int, int] = {}
        #: The job's terms, as they were last written.
        self._facets: Dict[str, List[str]] = {}
        self.plan: Dict[str, Any] = dict(resumed["plan"]) if resumed else {
            "phase": "alone", "round": 0, "rounds": [], "changed_files": [], "sessions": [],
            "total": {"calls": 0, "tokens_in": 0, "tokens_out": 0}}
        split_words(self.plan)
        self.plan["limits"] = limits
        if self.tree:
            self.plan["tree"] = self.tree
        if self.attempt:
            self.plan["attempt"] = self.attempt
        if not self.debug:
            self.plan["way"] = self.variant
        # A WORK SESSION'S RUN (agent/work_stage/; the user, 2026-11-22: the redesign's work sessions): its calls made
        # under the session's own task - its tier in the subscription's room (models/usage_budget.py: an urgent one
        # important, the rest background) - and the work agent's turns in one live Claude Code process
        # (live_turns.py). Kept in the plan: carried on, a run keeps them unless told again.
        if call_task and not self.debug:
            self.plan["call_task"] = str(call_task)
        if live_key and not self.debug:
            self.plan["live_key"] = str(live_key)
        # HANDED OVER FROM THE CHAT (app.py assign_work; the user, 2026-11-23: "通过chat启动的事情，都算前台"): its every
        # call foreground in the subscription's room (`_call`). Kept in the plan: a run carried on stays so.
        if from_chat and not self.debug:
            self.plan["started_from"] = "chat"
        # A ROUTINE'S RUN (agent/routines.py): reviewed at its end as a work session's is (`_final_checks`) - kept in the
        # plan.
        if routine and not self.debug:
            self.plan["routine"] = str(routine)
        # ITS PROJECT, FOR ITS REVIEWER, ITS WAITS AND ITS DESIGN LOOP (agent/work_stage/, item 2b) - kept in the plan:
        # a run carried on keeps it.
        if stage and not self.debug:
            self.plan["work_stage"] = {key: str(stage.get(key) or "") for key in ("project", "title", "chat")
                                       if key != "chat" or stage.get("chat")}
        self._live = None
        if self.plan.get("live_key") and not self.debug:
            from .live_turns import LiveStore, LiveTurns
            db = getattr(owner, "db", None)
            self._live = LiveTurns(str(self.plan["live_key"]), getattr(owner, "models", None),
                                   store=LiveStore(db) if db is not None else None)
        self.plan["granted"] = [str(one) for one in runtime.policy.extra_writable]
        # Packages: how the user wants to be asked - kept from the run's
        # last session unless they chose again - and every request made.
        book = self.plan.setdefault("packages", {})
        # AUTO BY DEFAULT for all work (the user, 2026-10-27): the mode asked
        # for now; else the one chosen before, kept; else - never chosen, the
        # old default of asking among them - Auto.
        if packages in (ASK, AUTO):
            book["mode"], book["chosen"] = packages, True
        elif book.get("chosen") and book.get("mode") in (ASK, AUTO):
            book["mode"] = mode_of(book["mode"])
        else:
            book["mode"] = mode_of(None)
        book.setdefault("requests", [])
        book.setdefault("installed", [])
        _settle_requests(self.plan, "the run ended while it waited")
        self.installer = owner.installer_for(runtime.policy)
        #: One pip at a time into the run's packages.
        self._install_lock = threading.Lock()
        self.plan["used"] = self.used
        #: WITHOUT THE SANDBOX (unconfined.py): this session's choice - the
        #: user's own work only. Kept with the session, and as the run's now.
        self.unconfined = bool(unconfined) and not self.debug
        self.plan["unconfined"] = self.unconfined
        # A PLAN THE USER APPROVED, to carry out (`_run_approved`): for this session alone - a run
        # carried on later without it runs none of its commands.
        if str(approved_plan or "").strip():
            self.plan["approved_plan"] = str(approved_plan)[:8000]
        else:
            self.plan.pop("approved_plan", None)
        self.plan.setdefault("sessions", []).append(
            {"started": _now(), "limits": limits, "used": self.used,
             "sound": self.sound, **({"unconfined": True} if self.unconfined else {})})
        #: ITS MODEL CALLS, one by one - when each began and ended, who made
        #: it, in which part of the run, what went in and what came out -
        #: for the chart of them over time. Across its sessions, the last
        #: `CALLS_KEPT`; each numbered in order, the count kept beside them.
        self.plan.setdefault("calls", [])
        self.plan.setdefault("calls_made", len(self.plan["calls"]))
        if self.resumed:
            self._reopen()
        # The single model has the work agent's tools to read, run, search the
        # web and write - and no cards, which it has none of.
        self.tools = WorkTools(runtime, log=self._tool_used,
                               changed=self._changed, install=self._install)
        # A wait for one of its jobs ends when the run is stopped.
        self.tools.stopped = lambda: self.stop_now or self.stopping
        # WHAT THE USER GETS, AND HOW (handed.py): kept in the plan.
        self.tools.on_hand_over = self._hand_over
        # The user's own records, to search while it plans in detail and works.
        # Neither for the single model, nor for the way with no context: what is
        # compared there is what the user's own context brings. (Their own files
        # are searched directly - no local index any more: the user, 2026-11-22.)
        local = self.variant != SINGLE
        self.tools.records_db = self._user_db() if local else None
        # A debugger way's: nothing that rests on its project's folders, the
        # agent's own, or those the user named (debug "leave_out").
        self.tools.leave_out = _left_out(unit) if local else None
        # THE USER'S CONTACTS, to look people up in (the user, 2026-10-31) -
        # their own work only, never a way of the Work debugger.
        self.tools.people = self._contacts() if local and not self.debug else None
        # THE ONE SEARCH OF THE USER'S RECORD (agent/search/; the user, 2026-11-28: "我觉得应该收拢search") - their own
        # work only, never a way of the Work debugger.
        self.tools.searcher = getattr(owner, "searcher", None) if local and not self.debug else None
        # THE AGENTS SOCIETY, to ask another person's agent (the user, 2026-11-10) - the user's own
        # work only.
        self.tools.society = getattr(owner, "society", None) if local and not self.debug else None
        # THE ACCOUNTS THE USER KEPT FOR THE AGENT (common/accounts.py, 2026-11-21) - the user's own work only.
        self.tools.accounts = getattr(owner, "accounts", None) if local and not self.debug else None
        self.tools.site_browser = getattr(owner, "site_browser", None) if local and not self.debug else None
        # THE USER'S OWN CALENDAR, READ, ADDED TO AND CLOSED - NEVER DELETED (scheduler/core/agent_calendar.py; the user,
        # 2026-11-23: "我的work agent是不是允许close calender event ... 所有的calender都以自己的为准") - the user's own
        # work only; added through the chat's own schedule_task. A session's adds and closes pass its reviewer first.
        self.tools.calendar = getattr(owner, "calendar", None) if local and not self.debug else None
        self.tools.calendar_schedule = getattr(owner, "calendar_add", None) if local and not self.debug else None
        # THE APPROVALS QUEUE'S HELD REMINDERS, EVENTS AND TO-DOS, APPROVED OR DECLINED WITH A REASON (agent/approvals.py
        # decide_by_agent; the user, 2026-11-27: "要给work approve和拒绝request的工具") - the user's own work only.
        self.tools.approvals_queue = getattr(owner, "approvals_queue", None) if local and not self.debug else None
        # ROUTINES IT MAY ASK FOR (agent/routines.py; the user, 2026-11-26) - the user's own work only.
        self.tools.routine = getattr(owner, "routine", None) if local and not self.debug else None
        # EVERY SIGN-IN, EVERY PURCHASE AND THE LIKE, THE USER'S CLICK IN THE SIDE PANEL (common/action_requests.py; the
        # user, 2026-11-22: "work里可以request") - the user's own work only; asked for this run and its project.
        self.tools.action_requests = getattr(owner, "action_requests", None) if local and not self.debug else None
        self.tools.asked_for = {"project": str(self.unit.get("id") or ""), "title": str(self.unit.get("name") or "")}
        self.tools.await_action = self._await_action
        # COMMANDS RUN AS THE USER, WITH THEIR OWN SIGN-INS (common/local_commands.py; the user, 2026-11-29) - the user's
        # own work only.
        self.tools.run_as_user = getattr(owner, "run_as_user", None) if local and not self.debug else None
        self.tools.command_rules_config = getattr(owner, "command_rules_config", None)
        self.tools.forbidden_folders = list(getattr(owner, "forbidden_folders", None) or [])
        # A QUESTION FOR THE USER, TOLD WHEN THEY ARE NOT BUSY (app.ask_from_work; the user, 2026-11-22).
        asking = getattr(owner, "ask_from_work", None) if local and not self.debug else None
        self.tools.ask_user = ((lambda question, why, choices=None, kind="", same_as="", _run=self.id:
                                asking(_run, question, why, choices=choices, kind=kind,
                                       **({"same_as": same_as} if same_as else {})))
                               if callable(asking) else None)
        # WHAT IT STILL HAS OPEN WITH THE USER - this run's questions and its work's (app.work_questions; the user,
        # 2026-11-24: one work session asked the same thing three times): in its brief and its ask_user's answer, each with
        # its id - asked again only as same_as, never anew.
        listing = getattr(owner, "work_questions", None) if local and not self.debug else None
        self.tools.asked_questions = ((lambda also="", _run=self.id, _unit=str(self.unit.get("id") or ""):
                                       listing(_run, _unit, also=also))
                                      if callable(listing) else None)
        # ONE OF THEM TAKEN BACK BY IT, NO LONGER NEEDED (app.withdraw_work_question; the user, 2026-12-12: "我觉得这个
        # 比较好") - only its own, as listed above.
        taking = getattr(owner, "withdraw_work_question", None) if local and not self.debug else None
        self.tools.withdraw_question = ((lambda ident, why, _run=self.id, _unit=str(self.unit.get("id") or ""):
                                         taking(_run, _unit, ident, why))
                                        if callable(taking) else None)
        # ITS TO-DO LIST, SHOWN TO THE USER (the user, 2026-12-12: "能不能维持一个状态栏" - "好")
        self.tools.keep_todos = self._keep_todos
        self.tools.run_id = self.id
        # A WORK SESSION'S RUN (agent/work_stage/, item 2b): the reviewer before each outside step, set_waiting, the
        # design loop.
        if self.plan.get("work_stage") and local and not self.debug:
            self._session_parts()
        elif self.plan.get("started_from") == "chat" and local and not self.debug:
            # HANDED OVER FROM THE CHAT: the same reference step as a session's (the user, 2026-11-23).
            self._reference_step()
        #: Its versions, kept in its own folder - written through the work's
        #: policy, like everything else it writes.
        self.versions = VersionStore(self.run_dir, runtime.policy)
        #: THE FULL TRANSCRIPT: every model call of both agents, whole, as
        #: plain text beside the live session - which it is locked with.
        self.transcript = Transcript(runtime, self.folder, self.log_relative)
        if self.log_dir.parent.name == LOGS_DIR:
            # The project's run logs say what is in them - written once.
            try:
                ensure_readme(self.folder / LOGS_DIR, write=lambda name, text:
                              runtime.write_text(f"{LOGS_DIR}/{name}", text))
            except Exception:        # pragma: no cover - a nicety
                log.debug("could not write the run logs' README", exc_info=True)
        # The run logs are SEALED on the run's own thread, before any code of
        # it starts (`_seal_logs`) - not here, on the request that started
        # it: sealing waits for Windows' grant lock, which the first
        # debugger run holds for seconds while it seals the application's
        # code, and a second way's Start then sat greyed out with nothing
        # said, as if it could not be pressed.
        #: The part of the run a model call is recorded under, when it is not
        #: the part the run is in (the slides of a version) - per thread: the
        #: slides are drawn while the reviewer reviews (`_part`).
        self._part = ""
        # The versions are no tool's to write or delete, as the contract is
        # not - nor the logs, the record of what happened: the project's
        # run logs, every run's, and where a run from before kept its own.
        self.tools.locked = [self.contract_path, self.versions.root,
                             self.folder / LOGS_DIR, self.run_dir / SESSION_DIR,
                             self.slides_root]
        self.tools.packages_dir = self.packages_dir
        # The user's own instruction: the addresses in it exist.
        self.tools.know_addresses(self.instruction)
        # (THE REVIEWER'S TOOLS went with the thorough way, 2026-12-16: "thorough 可以都删掉".)
        self.tools.label = "the work agent"
        if self.finder is not None and self.variant == QUICK:
            # What was learned, opened by case and reason: the quick model opens them itself.
            self.tools.learned = _Learned(self.finder, lambda: self._facets)
        # The user's words this session was continued with are theirs too: the addresses in them exist.
        self.tools.know_addresses(self.amend_words)
        # HELPER AGENTS (the user, 2026-10-25): the work agent's explore or
        # work. A helper has none of its own.
        self._helpers = {"going": 0, "worker": False, "made": 0}
        self._helpers_lock = threading.Lock()
        self.tools.delegate = lambda args: self._delegate(self.tools, ("explore", "worker"),
                                                          args)
        # WITHOUT THE SANDBOX (unconfined.py): the work agent's - and its
        # helpers' - commands on this computer, judged; asking the user.
        self._judged: Dict[str, Tuple[str, str]] = {}
        self._offer_outside()

    def _offer_outside(self) -> None:
        """WHAT IS OFFERED OUTSIDE THE SANDBOX: without it (the user's choice, `unconfined`),
        run_outside and request_approval - and the client's own tools out of it too; a plan the
        user approved ALONE (`approved_plan`), run_outside for that plan's commands and nothing
        more - the rest of the run, the client's tools and all, stays in the sandbox (the user,
        2026-11-10: "能开什么权限我到时候会说，现在是什么都开不了")."""
        approved = bool(str(self.plan.get("approved_plan") or "").strip())
        self.tools.outside = self._run_outside if (self.unconfined or approved) else None
        self.tools.approve = self._request_approval if self.unconfined else None

    @property
    def run_dir(self) -> Path:
        return self.folder / "runs" / self.id

    @property
    def contract_path(self) -> Path:
        return self.run_dir / "contract.json"

    @property
    def slides_root(self) -> Path:
        """Where its versions' slides are drawn: a folder per version - out
        of every version's files (versions.SKIP_IN_RUN), kept with each
        version's slides instead."""
        return self.run_dir / SLIDES_DIR

    @property
    def packages_dir(self) -> Path:
        return self.run_dir / PACKAGES_DIR

    @property
    def session_dir(self) -> Path:
        """Where its live session and transcript are kept: its logs."""
        return self.log_dir

    @property
    def log_relative(self) -> str:
        """Its logs' folder inside the work's folder - as the runtime
        writes."""
        return self.log_dir.relative_to(self.folder).as_posix()

    @property
    def packages_mode(self) -> str:
        return self.plan["packages"]["mode"]

    # -- packages ------------------------------------------------------------------
    def _not_installed(self, allowed: List[str]) -> List[str]:
        """Of the packages asked for, those not installed already. (The contract's packages, installed ahead of the
        rounds and waited for here, went with the thorough way, 2026-12-16: "thorough 可以都删掉".)"""
        have = {_package_name(one.get("name", "")) for one in
                self.plan["packages"].get("installed") or []}
        return [one for one in allowed if _package_name(one) not in have]

    def _installed(self, request: Dict[str, Any], allowed: List[str], said: Dict[str, Any]) -> None:
        """An install's outcome, kept on its request and the run's list."""
        book = self.plan["packages"]
        request.update(status=FAILED if said.get("error") else INSTALLED,
                       installed=said.get("installed") or [],
                       error=said.get("error", ""), done_at=_now())
        for one in said.get("installed") or []:
            book["installed"] = [kept for kept in book["installed"]
                                 if kept.get("name", "").lower() != one["name"].lower()]
            book["installed"].append(dict(one, at=_now(), request=request["id"],
                                          asked=book["mode"] == ASK))
        # (Installed ahead of the rounds, the contract's, went with the thorough way, 2026-12-16.)
        self._note("installed packages" if not said.get("error") else "install failed",
                   packages=allowed, mode=book["mode"],
                   installed=[f"{one['name']} {one['version']}"
                              for one in said.get("installed") or []],
                   error=said.get("error", ""))
        self._changed("installed packages", [], {})

    def _install(self, packages: List[str], why: str, ecosystem: str = "pip",
                 folder: Optional[Path] = None) -> Dict[str, Any]:
        """install_packages: checked, then - asked first if the user wants
        that - installed: by pip under the guard, into this run's folder; or
        by npm, outside with every script off, into `folder`'s node_modules
        (fetching.py)."""
        from . import fetching
        npm = ecosystem == "npm"
        allowed, refused = fetching.check_npm(packages) if npm else validate(packages)
        if refused:
            self._note("packages refused", packages=list(packages)[:20], why=refused)
            return {"error": "refused: " + "; ".join(refused), "installed": []}
        why = str(why or "").strip()
        if not why:
            return {"error": "say why the packages are needed (the why argument)",
                    "installed": []}
        if npm and not allowed and not (folder is not None
                                        and (Path(folder) / "package.json").is_file()):
            return {"error": "name the npm packages, or install in a folder with a "
                             "package.json", "installed": []}
        if not npm:
            # Installing already, since the contract: waited for, not asked
            # again - and what it installed is not installed twice.
            left = self._not_installed(allowed)
            if not left:
                return {"installed": [one for one in self.plan["packages"]["installed"]
                                      if _package_name(one.get("name", ""))
                                      in {_package_name(a) for a in allowed}],
                        "message": "already installed - with the packages the contract "
                                   "names, as the rounds began"}
            allowed = left
        book = self.plan["packages"]
        request = {"id": f"req_{uuid.uuid4().hex[:10]}",
                   "packages": allowed or ["(package.json)"],
                   "why": why[:600], "asked_at": _now(), "mode": book["mode"],
                   "status": PENDING if book["mode"] == ASK else APPROVED,
                   **({"ecosystem": "npm", "folder": str(folder)} if npm else {})}
        book["requests"].append(request)
        if book["mode"] == ASK:
            self._note("asked to install packages", packages=allowed, why=why[:300],
                       request=request["id"])
            self._wait_for(request)
            # Approved while paused: nothing is installed until resumed.
            self._hold("before installing the packages")
            if request["status"] == APPROVED and (self.stop_now or self.stopping):
                request.update(status=UNANSWERED, note="the run was stopped before "
                                                       "they were installed")
            if request["status"] != APPROVED:
                note = f" ({request['note']})" if request.get("note") else ""
                return {"approved": False, "installed": [],
                        "message": f"The user did not approve installing "
                                   f"{', '.join(allowed)}{note}. Do not ask for "
                                   "them again in this round: work without them, "
                                   "or say what is missing."}
        if npm:
            runtime_dir = self.folder / ".agent_runtime"
            said = fetching.npm_install(
                Path(folder or self.folder), allowed, stage=runtime_dir / "npm-stage",
                # Beside pip's: shared by the works, or a debugger way's own.
                cache=self.installer.cache_dir().parent / ".npm-cache",
                home=runtime_dir / "home")
            said["installed"] = [dict(one, ecosystem="npm") for one in said.get("installed") or []]
        else:
            with self._install_lock:
                said = self.installer.install(self.run_dir, allowed)
        self._installed(request, allowed, said)
        return said

    def _wait_for(self, request: Dict[str, Any]) -> None:
        """Wait for the user's answer. The run says it is waiting for them;
        stopping it - either way - ends the wait unanswered."""
        event = threading.Event()
        with self._answer_lock:
            self._answers[request["id"]] = event
        self.status = WAITING
        self.activity = "waiting for you: " + _clip(
            request.get("what") or "install " + ", ".join(request.get("packages") or []), 100)
        self.owner.save(self)
        began = time.time()
        try:
            while not event.wait(WAIT_STEP):
                if self.stop_now or self.stopping:
                    with self._answer_lock:
                        if request["status"] == PENDING:
                            request.update(status=UNANSWERED, answered_at=_now(),
                                           note="the run was stopped while it waited")
                    break
        finally:
            with self._answer_lock:
                self._answers.pop(request["id"], None)
            self.waited += time.time() - began
            # Paused while it waited: still paused once it is answered.
            self.status = PAUSED if self.pause_asked else "running"
            self.activity = ""
            self._note(("approval " if request.get("kind") == "action" else "package request ")
                       + request["status"], request=request["id"])

    def _await_action(self, request_id: str, seconds: float) -> Optional[Dict[str, Any]]:
        """THE USER'S CLICK WAITED FOR (common/action_requests.py; the user, 2026-11-22): the run says it waits for you
        - in the side panel - while the asking call waits, up to `seconds`; its helpers and jobs go on. Looked at in
        the database every ACTION_LOOK_SECONDS - the click comes in the agent's own process. Never answered here: no
        answer to a run (`answer`) reaches one of these. Stopped, the wait ends. The request as it stands."""
        from .tools import ACTION_LOOK_SECONDS
        store = getattr(self.tools, "action_requests", None)
        if store is None:
            return None
        row = store.get(request_id)
        if row is None or row.get("status") != PENDING:
            return row
        event = threading.Event()                 # only says the run waits for you: nothing sets it
        with self._answer_lock:
            self._answers[request_id] = event
        self.status = WAITING
        self.activity = "waiting for you: your click in the side panel - " + _clip(str(row.get("what") or ""), 90)
        self.owner.save(self)
        began = time.time()
        try:
            while time.time() - began < seconds and not (self.stop_now or self.stopping):
                event.wait(ACTION_LOOK_SECONDS)
                row = store.get(request_id) or row
                if row.get("status") != PENDING:
                    break
        finally:
            with self._answer_lock:
                self._answers.pop(request_id, None)
            self.waited += time.time() - began
            self.status = PAUSED if self.pause_asked else "running"
            self.activity = ""
            self._note("the user's click " + str(row.get("status") or ""), request=request_id)
        return row

    def answer(self, request_id: str, allow: bool, note: str = "") -> Optional[Dict[str, Any]]:
        """The user's answer to a request; None for no such request. For a
        wait on the model, yes is "try again now", no "end the run"."""
        with self._model_lock:
            ask = next((one for one in self.plan.get("model_waits") or []
                        if one.get("id") == request_id), None)
            if ask is not None:
                if ask.get("status") == PENDING:
                    if allow:
                        self._model_kick += 1
                        self._event("you", "answer", "You said to try the model again now",
                                    request=request_id)
                    else:
                        self._settle_model(ask, ENDED, "you ended the run")
                return dict(ask)
        with self._answer_lock:
            request = next((one for one in [*self.plan["packages"]["requests"],
                                            *(self.plan.get("approvals") or [])]
                            if one.get("id") == request_id), None)
            if request is None:
                return None
            if request["status"] == PENDING and request_id in self._answers:
                request.update(status=APPROVED if allow else DENIED,
                               answered_at=_now())
                if note:                         # the user's words with it: told to the run
                    request["note"] = f"the user said: {note[:1000]}"
                self._answers[request_id].set()
            return dict(request)

    def _reopen(self) -> None:
        """Continued: the to-do list is where it starts. (Its stalls and the cards it set aside as blocked, put
        aside here, went with the thorough way, 2026-12-16: "thorough 可以都删掉".)"""
        self.plan["resumed_from"] = self.plan.get("todo") or {}

    def alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self) -> None:
        self.owner.save(self)
        # Held before the thread starts, given back as it ends - whichever
        # way it ends (see WorkRuns.hold_code).
        held = self.owner.hold_code(self) if hasattr(self.owner, "hold_code") else None
        self._thread = threading.Thread(target=self._run_holding, args=(held,),
                                        name=self.id, daemon=True)
        try:
            self._thread.start()
        except BaseException:
            if held is not None:
                self.owner.release_code(held)
            raise

    def _seal_logs(self) -> None:
        """THE RUN LOGS SEALED, before any code of this run starts - and
        those of a project from before, on its next run: on Windows what the
        run's folder grant passes down stops at them, so no container reads
        or writes them; the user, and this application writing them as the
        user, keep their access. Elsewhere they are hidden from each child as
        it starts (runtime/isolation.py), which seals them again too."""
        if not self.owner.sandbox_enabled:
            return
        try:
            from ...runtime.isolation import seal_from_containers
            seal_from_containers(self.runtime.policy.closed_paths)
        except Exception:        # pragma: no cover - sealed again per child
            log.warning("could not seal the run logs of %s", self.id, exc_info=True)

    def _run_holding(self, held: Optional[Path]) -> None:
        try:
            self._seal_logs()
            self._run()
        finally:
            if held is not None:
                self.owner.release_code(held)

    # -- the record ------------------------------------------------------------------
    def _note(self, what: str, **said: Any) -> None:
        entry = {"at": _now(), "what": what, **said}
        self.log.append(entry)
        # The same moment, as a line of the live session.
        shown = _note_as_event(entry)
        if shown is not None:
            whole = _note_as_event(entry, whole=True)
            self._event(*shown[:3], **dict(shown[3], full=whole[2] if whole else shown[2]))
        self.owner.save(self)

    def heard_meanwhile(self, words: str, todo: bool = True) -> bool:
        """WHAT THE USER SAID OF THIS WORK WHILE IT GOES (WorkRuns.tell, child.py): given with the next tool of the
        agent's - and kept in its record at once (the user, 2026-12-12: "为什么重启后的继续没带上我的要求"), so that a
        restart before it is given does not lose it (cut_off_given). Whether it was taken."""
        words = str(words or "")[:6000]
        tools = getattr(self, "tools", None)
        if tools is None or not words.strip():
            return False
        with tools._log_lock:
            tools.incoming.append(words)
        try:
            # ON ITS TO-DO LIST FOR THE USER TILL ITS OWN LIST IS GIVEN AFTER IT (`todos_view`) - never given to it.
            # ONLY WHAT IS HANDED TO IT (the user, 2026-12-16: a card declined - "YOU ASKED THE USER: Send the same
            # WaterMelon update ... THEY DECLINED IT" - stood on the list as a to-do after the letters went; "只有你在聊天
            # 里交给它的话才进 To do" - "做"): a card's or a question's answer, a screen step's end, never (`todo`).
            if todo:
                told = list(self.plan.get("todos_told") or [])[-(TODOS_TOLD_MOST - 1):]
                self.plan["todos_told"] = told + [{"at": _now(), "text": _told_gist(words)}]
        except Exception:
            log.debug("words told to a run could not be put on its to-do list", exc_info=True)
        try:
            self._note("told while it went", text=words)
        except Exception:
            log.debug("words told to a run could not be kept", exc_info=True)
        return True

    def _keep_todos(self, items: List[Dict[str, str]]) -> None:
        """ITS TO-DO LIST, AS IT GAVE IT LAST (tools.update_todos_now; the user, 2026-12-12: "能不能维持一个状态栏，让我知道他
        现在在做什么，还有什么to do" - "好"): kept apart, for the user's eyes (`todos_view`) - never in its record or
        anything given back to it."""
        self.plan["todos_live"] = {"at": _now(), "items": list(items)}
        try:
            self.owner.save(self)
        except Exception:
            log.debug("a run's to-do list could not be saved", exc_info=True)

    def _client_call(self, one: Dict[str, Any]) -> None:
        """THE CLIENT'S OWN TOOL - Claude Code's Edit, Write, Bash ..., without the sandbox - KEPT IN THE RUN'S RECORD AS
        IT COMES BACK (the user, 2026-12-12: a run cut off by a restart was told its last steps and none were there -
        it had edited a file six minutes with these, said only by the call's response, which never came): for
        `_cut_off_steps`. Not a tool of the agent's: not counted as one."""
        given = one.get("input") if isinstance(one.get("input"), dict) else {}
        name = str(one.get("name") or "")
        self.log.append({"at": _now(), "what": "client tool", "tool": name,
                         "arguments": {str(key): _clip(value, CLIENT_ARGUMENT_CHARS) for key, value in given.items()},
                         "result": _clip(one.get("result"), 600)})
        # AND A LINE IN ITS PANEL, AS THE CLI SHOWS IT (the user, 2026-12-12: "做第一步和第二部") - its output with its
        # lines (`output`), else the one line kept of it.
        try:
            output = one.get("output") if one.get("output") is not None else one.get("result")
            refused = str(one.get("result") or "").startswith("(refused)")
            view = _cli(name, given, ("(refused) " if refused and not str(output).startswith("(refused)") else "")
                             + str(output or ""), client=True)
            outcome = (view["out"] or [""])[0]
            self._event("worker", "tool", f"{view['name']}({_clip(view['target'], 90)}) → {_clip(outcome, 110)}",
                        tool=name, ok=view["ok"], client=True, cli=view,
                        full=_tool_in_full(name, given, {"output": str(output or "")}))
        except Exception:
            log.debug("a client's own call could not be shown", exc_info=True)
        try:
            self.owner.save(self)
        except Exception:
            log.debug("a client's own call could not be kept", exc_info=True)

    def _tool_used(self, name: str, said: Dict[str, Any], who: str = "worker") -> None:
        if name == "update_todos":
            # ITS TO-DO LIST (`_keep_todos`): shown to the user alone - not in its record, not counted, no line
            return
        if who == "worker":
            self._worker_tools += 1
            if _moved_by(name, said):
                self._progress_marks = int(getattr(self, "_progress_marks", 0) or 0) + 1
        result = json.dumps(said.get("result"), ensure_ascii=False, default=str)
        # Where its time went (tools.WorkTools.call): kept with it.
        timing = said.get("timing") if isinstance(said.get("timing"), dict) else None
        self.log.append({"at": _now(), "what": "tool", "tool": name,
                         "arguments": said.get("arguments"),
                         "result": result[:_log_result_most()],
                         **({"timing": timing} if timing else {})})
        if "result" not in said:
            # Refused before it ran (a search or a page): said as it is.
            self._event(who, "tool", f"{name}: {_clip(said.get('why') or '', 110)}",
                        tool=name, ok=False)
        else:
            args = _short_args(name, said.get("arguments"))
            outcome, ok = _short_result(name, said.get("result"))
            self._event(who, "tool", f"{name}({args}) → {outcome}", tool=name,
                        args=args, result=outcome, ok=ok,
                        full=_tool_in_full(name, said.get("arguments"), said.get("result")),
                        cli=_cli(name, said.get("arguments"), said.get("result")),
                        **({"timing": timing} if timing else {}))
        # THE QUICK WAY'S MONITOR: told of each tool that writes or runs.
        if who == "worker" and self.monitor is not None:
            self.monitor.seen(tool=name)

    def close_for(self, why: str) -> bool:
        """THE APPLICATION CLOSING - Quit, or an update taken up (the user,
        2026-10-28): the run STOPS CLEANLY. Held from its next safe point -
        nothing more is begun - and where it stands kept now as its progress
        point: in a round, the round and what it did in it (its handover
        note with the plan); between rounds, after the last. Its status is
        left as it is: the next start marks it interrupted, and it goes on
        when the user continues it - never by itself, nothing told - from
        here, not from a point before. True when a point was kept. A run of one model keeps none: it goes on from its
        last turn (the thorough way's rounds and their progress points went, 2026-12-16: "thorough 可以都删掉")."""
        return False

    # -- the live session ----------------------------------------------------------------
    def _event(self, who: str, kind: str, text: str, **detail: Any) -> Dict[str, Any]:
        """A line of the live session: who (the worker, the reviewer, the
        run, or you), what kind of moment, and what happened, in short. Held
        in memory and kept in the run's folder - through its policy, like
        everything else it writes. Never a reason for the work to fail."""
        # THE WHOLE OF IT, ALWAYS: the line is a preview; whatever it leaves
        # out - a long argument, code, an answer, every comment - is kept
        # with it, whole, for the page to show. Nothing said is unreachable.
        full = detail.pop("full", None)
        shown = _clip(text, 400)
        full = str(full if full is not None else text)[:EVENT_FULL_CHARS]
        if " ".join(full.split()) != shown:
            detail["full"] = full
        with self._events_lock:
            self._seq += 1
            entry: Dict[str, Any] = {"seq": self._seq, "at": _now(), "who": who,
                                     "kind": kind, "text": shown}
            if detail:
                entry["detail"] = json.loads(json.dumps(detail, ensure_ascii=False,
                                                        default=str))
            self._events.append(entry)
            try:
                from ...common.agent_writes import mark_written
                relative = f"{self.log_relative}/{SESSION_FILE}"
                # The application's own record: not heard as the user's
                # activity by the listener.
                mark_written(str(self.folder / relative))
                self.runtime.write_text(relative, json.dumps(entry, ensure_ascii=False)
                                        + "\n", append=True)
            except Exception:        # pragma: no cover - the memory still has it
                log.debug("could not keep a session event of %s", self.id, exc_info=True)
        return entry

    def _stage(self, stage: str, text: str) -> None:
        """A part of the run begins: a turn, the final checks, the README."""
        self.stage_now = stage
        self._event("run", "milestone", text, stage=stage)

    @property
    def pause_asked(self) -> bool:
        return not self._unpaused.is_set()

    def _paused_seconds(self) -> float:
        held = time.time() - self._held_since if self._held_since else 0.0
        return self.paused_for + held

    def _minutes(self) -> float:
        """The run's own time this session: not the time it waited for the
        user's answers, nor the time it was held paused."""
        return max(0.0, (time.time() - self.began - self.waited
                         - self._paused_seconds()) / 60)

    def pause(self, why: str = "") -> bool:
        """Asked to pause: from its next safe point it does nothing until
        resumed. Not a run being stopped - that is ending anyway. `why`: the
        agent paused it, for this reason (the computer short of memory)."""
        if not self.alive() or self.stopping or self.stop_now:
            return False
        if self.pause_asked:
            return True
        self._unpaused.clear()
        # Waiting for an answer, it still is; wrapping up, its status is
        # already how it ended, and stays so.
        if self.status == "running":
            self.status = PAUSED
        if why:
            self._event("run", "pause", f"Paused because {why}: it goes on by itself "
                        "when that passes, or when you resume it")
        else:
            self._event("you", "pause", "You paused the run: it stops at the next safe "
                        "point, and nothing runs until you resume it")
        self._set_status()
        return True

    def spec(self) -> Dict[str, Any]:
        """WHAT IT RUNS WITH NOW (the user, 2026-10-27): its way, its limits,
        how packages are asked for, the sandbox, the sound - said as each
        session starts, and shown beside the live session throughout."""
        return {"way": self.variant,
                "way_name": WAY_NAMES.get(self.variant, str(self.variant)),
                "limits": dict(self.limits),
                "packages": (self.plan.get("packages") or {}).get("mode", ASK),
                "sandbox": not bool(getattr(self, "unconfined", False)),
                "sound": bool(self.sound)}

    def _say_spec(self) -> None:
        spec = self.spec()
        limits = ", ".join(f"{name.replace('_', ' ')} {value if value and value > 0 else 'none'}"
                           for name, value in spec["limits"].items()) or "none"
        self._event("run", "spec", "Started with: " + "; ".join([
            spec["way_name"], f"limits: {limits}",
            "Python packages: " + ("installed without asking" if spec["packages"] == AUTO
                                   else "asked before each install"),
            "in the sandbox" if spec["sandbox"] else "WITHOUT the sandbox",
            "a sound at the end" if spec["sound"] else "no sound at the end"]), spec=spec)

    def change_settings(self, settings: Dict[str, Any]) -> List[str]:
        """SETTINGS CHANGED WHILE IT RUNS (the user, 2026-10-27), in effect
        at once - from its next step: how packages are asked for, its limits,
        the sound at its end, and the sandbox (each model call and each tool
        asks for it as it goes: `_unconfined_for`, `tools.outside`). What
        changed, said in the session as the user's. What to do and the
        folders are not settings: they wait for the next Continue."""
        said = []
        packages = str(settings.get("packages") or "").strip().lower()
        if packages in (ASK, AUTO):
            mode = mode_of(packages)
            book = self.plan.setdefault("packages", {})
            book["chosen"] = True
            if book.get("mode") != mode:
                book["mode"] = mode
                said.append("packages: " + ("installed without asking" if mode == AUTO
                                            else "asked before each install"))
        if isinstance(settings.get("limits"), dict):
            limits = limits_of(settings["limits"])
            if limits != self.limits:
                self.limits = limits
                self.plan["limits"] = limits
                session = (self.plan.get("sessions") or [{}])[-1]
                session["limits"] = limits
                said.append("limits: " + ", ".join(
                    f"{name} {value or 'none'}" for name, value in limits.items()))
        if "sound" in settings and bool(settings["sound"]) != self.sound:
            self.sound = bool(settings["sound"])
            (self.plan.get("sessions") or [{}])[-1]["sound"] = self.sound
            said.append("a sound at the end" if self.sound else "no sound at the end")
        if "unconfined" in settings and not self.debug \
                and bool(settings["unconfined"]) != bool(getattr(self, "unconfined", False)):
            self.unconfined = bool(settings["unconfined"])
            self.plan["unconfined"] = self.unconfined
            session = (self.plan.get("sessions") or [{}])[-1]
            session["unconfined"] = self.unconfined
            self._offer_outside()
            said.append("WITHOUT the sandbox" if self.unconfined else "in the sandbox")
        if said:
            self._event("you", "settings", "You changed the settings, in effect now: "
                        + "; ".join(said), spec=self.spec())
            self._set_status()
            # KEPT AT ONCE (the user, 2026-10-27): the work's settings are
            # what its runs last ran with - shown so the next time it is opened.
            self.owner.save(self)
        return said

    def resume(self, why: str = "", settings: Optional[Dict[str, Any]] = None) -> bool:
        if not self.alive():
            return False
        if settings:
            self.change_settings(settings)
        if not self.pause_asked:
            return True
        if self.status == PAUSED:
            self.status = WAITING if self._answers else "running"
        self._unpaused.set()
        self._event(*(("run", "resume", f"Resumed: {why}") if why else
                      ("you", "resume", "You resumed the run: it goes on where it stopped")))
        self._set_status()
        return True

    def release(self, now: bool = False) -> None:
        """Stopped while paused: let go, to wrap up - or end, stopped now -
        as it would have."""
        if self.pause_asked:
            if self.status == PAUSED:
                self.status = "running"
            self._unpaused.set()
        if not self.alive():
            return
        self._event("you", "stop", "You stopped the run now: it ends at once" if now
                    else "You stopped the run: it wraps up - a to-do list")
        # (The deck went with the thorough way - the user, 2026-12-16: "停下后会收尾，留下一份待办清单" - "好的".)

    def _set_status(self) -> None:
        """The status as it is now, written alone - from the page's thread,
        so not the whole record, which the run's own thread is changing."""
        try:
            self.owner.db.execute("UPDATE work_runs SET status = ?, updated_at = ? "
                                  "WHERE id = ?", (self.status, _now(), self.id))
            self.owner._status_changed(self.id, self.status)
        except Exception:        # pragma: no cover - shown from memory anyway
            log.debug("could not write the status of %s", self.id, exc_info=True)

    def _hold(self, where: str) -> None:
        """A SAFE POINT. Paused: held here - no model call, no tool, no
        work - until resumed or stopped, and the time held is not the run's.
        Not paused: on at once."""
        if self._unpaused.is_set():
            return
        before = self.activity
        self.activity = f"paused {where}"
        self._event("run", "pause", f"Paused {where}: nothing runs until you resume",
                    where=where)
        self.owner.save(self)
        # Held from here - once its record says so: whatever looks at it as
        # held finds nothing of it left to write.
        self._held_since = time.time()
        try:
            while not self._unpaused.wait(WAIT_STEP):
                if self.stop_now or self.stopping:
                    break
        finally:
            self.paused_for += time.time() - self._held_since
            self._held_since = 0.0
            self.activity = before
        if not (self.stop_now or self.stopping):
            self._event("run", "resume", f"Going on {where.replace('before ', 'with ', 1)}",
                        where=where)

    def waiting_for(self) -> str:
        """What the run waits for you about, in a few words - "" when it
        does not."""
        ask = self._model_ask
        if ask is None or ask.get("status") != PENDING:
            return "your answer" if self._answers else ""
        if ask.get("trouble") == MODEL_STUCK:
            return f"the model - it has not answered for {_seconds_said(TEMPORARY_CAP_SECONDS)}"
        if ask.get("trouble") == MODEL_LIMIT:
            resets = float(ask.get("resets_ts") or 0)
            return "the model's usage limit" + (f" - it resets at {_clock(resets)}" if resets else "")
        return f"the model - {_clip(str(ask.get('reason') or ''), 80)}"

    def live_state(self) -> str:
        if not self.alive():
            return LIVE_INTERRUPTED if self.status == INTERRUPTED else LIVE_ENDED
        if self._answers:
            return LIVE_WAITING
        if self.pause_asked:
            return LIVE_PAUSED
        return LIVE_GOING

    def session(self, since: int = 0, calls: int = 0) -> Dict[str, Any]:
        """The live session, as the page polls it: the events after
        `since`, the model calls numbered after `calls`, where the run
        stands against its limits, its state, and the requests waiting for
        the user."""
        with self._events_lock:
            events = [one for one in self._events if one["seq"] > since]
            last = self._seq
        alive = self.alive()
        requests = list((self.plan.get("packages") or {}).get("requests") or [])
        pending = [_as_permission(one) for one in requests
                   if alive and one.get("status") == PENDING]
        pending += [_approval_as_permission(one) for one in self.plan.get("approvals") or []
                    if alive and one.get("status") == PENDING]
        pending += [_model_as_permission(one) for one in plan_waits(self.plan)
                    if alive and one.get("status") == PENDING]
        plan = self.plan
        used = self.used
        # Minutes to a tenth: the answer stays the same between looks a few
        # seconds apart, and so is not sent again (the server's ETag).
        return {"run": self.id, "events": events[-SESSION_BATCH:], "last": last,
                "calls": calls_after(plan, calls), "todos": todos_view(plan),
                "state": self.live_state(), "status": self.status,
                "pending": pending, "requests": _requests_in_brief(plan),
                "progress": {"spec": self.spec(),
                             "stage": self.stage_now or plan.get("phase", ""),
                             "phase": plan.get("phase", ""),
                             "round": int(plan.get("round") or 0),
                             "rounds_done": len(plan.get("rounds") or []),
                             "used": {"minutes": round(self._minutes(), 1),
                                      "tokens": int(used.get("tokens_in") or 0)
                                      + int(used.get("tokens_out") or 0),
                                      "tokens_in": int(used.get("tokens_in") or 0),
                                      "tokens_out": int(used.get("tokens_out") or 0),
                                      "calls": int(used.get("calls") or 0)},
                             "limits": dict(self.limits),
                             "sound": self.sound,
                             "packages": (plan.get("packages") or {}).get("mode", ASK),
                             "paused_minutes": round(self._paused_seconds() / 60, 1),
                             "activity": self.activity if alive else "",
                             "pause_asked": alive and self.pause_asked,
                             "held": bool(self._held_since),
                             "stopping": alive and self.stopping},
                "resumes_from": None}

    def _changed(self, action: str, paths: List[str], said: Dict[str, Any]) -> None:
        """What the agent did, kept for the final review - and NEVER put in the user's record of activity (the user,
        2026-11-27: "这个为什么不能直接用代码保证不读呢" - put there as the agent's, the heartbeat wrote "The agent worked
        on ..." states, and a deadline the work itself wrote came back from one as news). What it did is in its own
        run's log, the Work panel and its thing's log."""
        changed = self.plan.setdefault("changed_files", [])
        if paths:
            self._writes_made = int(getattr(self, "_writes_made", 0) or 0) + 1      # progress (PROGRESS_TOOLS)
        for path in paths:
            if path not in changed and "/runs/" not in path.replace("\\", "/"):
                changed.append(path)
        del changed[:-500]
        # In a granted folder: what the agent left each file as - so a
        # rollback puts back only what is still as it left it, and leaves a
        # file the user changed since.
        granted = [Path(one).resolve() for one in self.runtime.policy.extra_writable]
        if granted and paths:
            written = self.plan.setdefault("granted_writes", {})
            for path in paths:
                target = Path(path).resolve()
                if any(target == root or root in target.parents for root in granted):
                    written[str(target)] = sha_of_file(target) if target.is_file() else None

    def _version(self, kind: str, label: str, message: Optional[Dict[str, Any]] = None,
                 **details: Any) -> Optional[Dict[str, Any]]:
        """A version, saved at a key point: every file of the work's folder,
        the agent's files in granted folders, and where the run stands - its
        plan and the work's tree. A version that cannot be saved is noted,
        and the work goes on: it is a way back, not the work.

        ITS MESSAGE says what it did, as a commit does: a title (its label
        too), a few lines of the concrete changes, and the files added,
        modified and deleted since the version before it. `details`: what
        else names it - a round's number, what the reviewer found of it."""
        try:
            files, skipped = keep_files(self.versions, self.folder, self.id)
            granted = keep_granted(self.versions, self.plan.get("granted_writes") or {},
                                   self.runtime.policy.extra_writable)
            message = dict(message or commit_message(None, label))
            message["title"] = message.get("title") or commit_title(label)
            message["files"] = file_changes(self._parent_files(), files)
            label = message["title"]
            # (A VERSION'S SLIDES - drawn behind the work by the builder, never for a run of one model - its cards, its
            # deck and what a milestone found for the user went with the thorough way, 2026-12-16: "thorough 可以都删掉".)
            plan = json.loads(json.dumps(self.plan, ensure_ascii=False, default=str))
            # The model calls are what happened, as the logs are: kept with
            # the run, whichever version it goes on from - not in each one.
            plan.pop("calls", None)
            state = self.versions.put_json({
                "plan": plan, "status": self.status, "final": self.final,
                "instruction": self.instruction, "slides": None,
                "tree": keep_tree(self.versions, self.owner.db, self.scope)})
            todo = plan.get("todo") or {}
            summary = {"rounds": len(plan.get("rounds") or []),
                       # The to-do list is written when a session ends
                       # unfinished; any other time one in the plan is an
                       # earlier session's.
                       "todo": len(todo.get("next") or []) if kind in UNFINISHED_ENDS
                       else 0,
                       "phase": plan.get("phase", ""),
                       "status": self.status,
                       # What the whole run has spent up to this version -
                       # what went in and what came out, apart.
                       **self._tokens_so_far()}
            # What each installed environment held (left out of the files).
            from .versions import environments_of
            environments = environments_of(self.folder, self.id)
            details = dict(details, environments=environments or None)
            entry = self.versions.save(kind, label, files, granted, skipped, state, summary,
                                       message=message, details=details)
        except Exception as exc:
            log.warning("could not save a version of %s", self.id, exc_info=True)
            self._note("version not saved", kind=kind, error=str(exc)[:300])
            return None
        self._note("version saved", version=entry["id"], kind=kind, label=label,
                   branch=entry["branch"])
        return entry

    def _tokens_so_far(self) -> Dict[str, int]:
        """Tokens spent by every session of the run so far, in and out."""
        out = {"tokens_in": 0, "tokens_out": 0}
        for one in self.plan.get("sessions") or []:
            used = one.get("used") or {}
            for name in out:
                out[name] += int(used.get(name) or 0)
        return out

    def _parent_files(self) -> Dict[str, Any]:
        """The files of the version a new one comes after - none for the
        first, or one that cannot be read."""
        head = self.versions.index().get("head") or ""
        try:
            return (self.versions.manifest(head).get("files") or {}) if head else {}
        except VersionError:
            return {}

    def _end_version(self) -> None:
        """The version a session ends with - finished, paused at a limit,
        stopped, or ended otherwise - named for how it ended."""
        try:
            self.plan["active_seconds_ended"] = round(
                self._active_before() + self._minutes() * 60, 1)
        except Exception:        # pragma: no cover - a record, not the work
            log.debug("could not carry the run's time", exc_info=True)
        reason = self.stop_reason or ""
        # A VERSION IS A CHECKPOINT (the user's decision, 2026-10-18): the
        # run DONE is one - its final review and both checks passed. One
        # that stopped, paused or ran out is not: it goes on from where it
        # is, as a pause does, or - cut off - from its last checkpoint.
        # The single model has no review: each of its turns is its own.
        if self.status == DONE:
            kind = "finished"
        elif reason == "stopped":
            kind = "stopped"
        elif reason.endswith("limit"):
            kind = "limit reached"
        elif self.status == NOT_FINISHED:
            kind = "paused"
        else:
            kind = "ended"
        said = {"finished": "Finish", "stopped": "Stop", "limit reached": "Pause",
                "paused": "Pause", "ended": "End"}[kind]
        self._version(kind, f"{self.status}{' - ' + reason if reason else ''}",
                      message=commit_message(None, f"{said}: {reason or self.status}",
                                             [f"status: {self.status}"]
                                             + ([f"why: {reason}"] if reason else [])))

    # -- limits --------------------------------------------------------------------------
    def _going(self, work: bool = True, quiet: bool = False) -> bool:
        """Whether to go on. New work stops while the reserve of each limit
        is still left; the wrap-up may spend it. Stopping by the user ends
        the work; stopping now ends everything.

        `quiet`: only asked - for a part that is not the work (a version's
        slides) - so the run is not taken to have stopped for the reason
        found: a run that finished and drew its last slides from the
        reserve has not stopped at a limit."""
        if self.stop_now:
            if not quiet:
                self.stop_reason = self.stop_reason or "stopped"
            return False
        if work and self.stopping:
            if not quiet:
                self.stop_reason = self.stop_reason or "stopped"
            return False
        # Every call going now - the slides' and the reviewer's at once.
        inflight = list((getattr(self, "_inflight", None) or {}).values())
        tokens_in = int(self.used.get("tokens_in") or 0) + sum(
            int(one.get("tokens_in") or 0) for one in inflight)
        tokens_out = int(self.used.get("tokens_out") or 0) + sum(
            int(one.get("tokens_out") or 0) for one in inflight)
        spent = {"minutes": self._minutes(), "tokens_in": tokens_in,
                 "tokens_out": tokens_out, TOTAL_TOKENS: tokens_in + tokens_out,
                 "calls": int(self.used.get("calls") or 0)}
        reached = limit_reached(self.limits, spent, reserve=work)
        if reached:
            if not quiet:
                self.stop_reason = self.stop_reason or f"the {LIMIT_NAMES[reached]} limit"
            return False
        return True

    # -- the record the agents read ----------------------------------------------------------
    # (_find, _find_in_project, _find_anywhere and _open_stages - past stages searched and opened through the
    # experience retriever, which no run was given since 2026-10-21 - went with it, 2026-12-16: "都删掉".)

    # -- what was given of the user's past work, kept ---------------------------------
    def experience_given(self, key: str) -> Optional[Dict[str, Any]]:
        """What was given of the user's past work for this use the first time (`_quick_learned`), or None."""
        if not key:
            return None
        rows = self.owner.db.query("SELECT found FROM work_run_experience "
                                   "WHERE run_id = ? AND key = ?", (self.id, key))
        if not rows:
            return None
        try:
            said = json.loads(rows[0]["found"] or "{}")
        except ValueError:
            return None
        return said if isinstance(said, dict) else None

    def keep_experience_given(self, key: str, found: Dict[str, Any]) -> None:
        if not key:
            return
        try:
            self.owner.db.execute(
                "INSERT OR IGNORE INTO work_run_experience (run_id, key, found, created_at) "
                "VALUES (?, ?, ?, ?)",
                (self.id, key, json.dumps(found, ensure_ascii=False, default=str), _now()))
        except Exception:                      # pragma: no cover - retrieved again then
            log.debug("could not keep what was given", exc_info=True)

    # -- the user's contacts and records --------------------------------------------------
    def _contacts(self) -> Any:
        """The user's contacts, from their database - None where it cannot be had."""
        db = getattr(self.owner, "db", None)
        if db is None:
            return None
        try:
            from ...heartbeat.connections.store import ConnectionsStore
            return ConnectionsStore(db)
        except Exception:                # pragma: no cover - the work goes on without them
            log.debug("the contacts could not be opened for the work", exc_info=True)
            return None

    def _user_db(self) -> Any:
        """WHERE THE USER'S RECORDS AND WHAT WAS LEARNED OF THEIR WORK ARE
        READ FROM: as they are now - or, for a way of the Work debugger, any
        of the three, as they were when its try began (as_of.py). None when
        that copy cannot be had: then nothing of the user is given."""
        live = getattr(self.owner, "db", None)
        debug = self.unit.get("debug") if isinstance(self.unit.get("debug"), dict) else None
        if live is None or not debug:
            return live
        if not hasattr(self, "_as_of_db"):
            ref = str(debug.get("project") or "")
            # The ways a try had before the builder and reviewer went ("noctx", "full") - their runs still in the record.
            units = [f"{ref}:{variant}" for variant in (SINGLE, "noctx", "full")]
            try:
                started = [row["started_at"] for row in live.query(
                    "SELECT started_at FROM work_runs WHERE unit_id IN (?, ?, ?)", units)]
            except Exception:
                started = []
            self._as_of_db = as_of.for_try(live, ref, [self.started_at, *started])
        return self._as_of_db

    def _learned_ask(self, system: str, content: str, most: int) -> Dict[str, Any]:
        """A short call, with no tools: whether reasons hold."""
        try:
            return self._ask(system + "\n\n" + zone_rule(), [{"role": "user", "content": content}],
                             NoTools(self.tools), writing=False, rounds=1, work=False,
                             quiet=True, who="learned",
                             language=in_english("the answer"))
        except Exception:                      # pragma: no cover - the code's verdicts then
            log.debug("could not ask whether the reasons hold", exc_info=True)
            return {}

    def _log_questions(self, step: str, asked_by: str, questions: List[Dict[str, Any]],
                       found: Dict[str, Any], keep: bool = True) -> Dict[int, Any]:
        """Each question logged; their ids by number - the run's own
        (`_asked`, what its answers are tied to) unless `keep` is False."""
        from ...learning.store import LearningStore
        store = LearningStore(self.owner.db)
        asked: Dict[int, Any] = {}
        for number, one in enumerate(questions, 1):
            try:
                asked[number] = store.save_question(
                    self.id, step, asked_by, str(one.get("q") or ""), str(one.get("kind") or ""),
                    found, {})
            except Exception:                  # pragma: no cover - a log
                log.debug("could not log a question", exc_info=True)
        if keep:
            self._asked = asked
        return asked

    # -- where it may not read; the checks' own folder ---------------------------------
    def _unreadable(self) -> Optional[List[str]]:
        """Every place this run may not read, worked out once a run - None
        when they are too many to list (no reading tools of the client's)."""
        if not hasattr(self, "_unreadable_list"):
            from ...runtime.filesystem import unreadable_for
            self._unreadable_list = unreadable_for(self.runtime.policy)
        return self._unreadable_list

    @property
    def checks_folder(self) -> Path:
        """Where the reviewer and the tester write what trying the work
        makes: in the run's own folder, never the work."""
        return self.folder / "runs" / self.id / "checks"

    def _checking_runtime(self) -> SandboxRuntime:
        """THE REVIEWER'S AND THE TESTER'S SANDBOX: the code they run to try
        the work writes in the run's checks folder AND NOWHERE ELSE - the
        work's folder and every folder granted it are read-only to them, as
        the system confines it, not as they are asked. Everything else as
        the work's policy has it (no network, the same sealed, closed and
        protected folders)."""
        if getattr(self, "_checking", None) is not None:
            return self._checking
        policy = self.runtime.policy
        folder = self.checks_folder
        self.runtime.mkdir(folder)
        from ...common.agent_writes import mark_written
        mark_written(str(folder))
        readable = list(policy.readable_paths)
        for one in [self.folder, *policy.extra_writable]:
            if not any(Path(one).resolve() == Path(held).resolve() for held in readable):
                readable.append(Path(one))
        narrowed = replace(policy, writable_root=folder.resolve(), extra_writable=[],
                           readable_paths=readable)
        self._checking = SandboxRuntime(
            narrowed, platform=getattr(self.runtime, "platform", None),
            sandbox_enabled=getattr(self.runtime, "sandbox_enabled", True),
            observability=getattr(self.runtime, "observability", None),
            bus=getattr(self.runtime, "bus", None), tracer=getattr(self.runtime, "tracer", None))
        return self._checking

    # -- asking ------------------------------------------------------------------------------
    def _spent(self) -> int:
        return int(self.used.get("tokens_in") or 0) + int(self.used.get("tokens_out") or 0)

    def _turn(self, who: str, response: Any, before: int) -> None:
        """A model turn, as a line of the live session: the tools it calls,
        or what it answered - and what it cost."""
        calls = getattr(response, "tool_calls", None) or []
        tokens = self._spent() - before
        usage = getattr(response, "usage", None)
        # What went in, whole - its cached part too (see `input_of`).
        split = {"tokens_in": input_of(usage)["tokens_in"],
                 "tokens_out": int(getattr(usage, "output_tokens", 0) or 0)}
        ran = getattr(response, "tool_exchanges", None) or []
        if calls:
            names = [call.name for call in calls]
            text = (f"Calls {len(calls)} tool{'s' if len(calls) != 1 else ''}: "
                    + ", ".join(names[:6]) + ("…" if len(names) > 6 else ""))
        else:
            text = "Answers - " + _gist(getattr(response, "text", "") or "")
        if ran:
            names = [str(one.get("name", "")) for one in ran]
            text = (f"Ran {len(ran)} tool{'s' if len(ran) != 1 else ''} "
                    f"({', '.join(names[:6])}{'…' if len(names) > 6 else ''}), then "
                    + text[0].lower() + text[1:])
        self._event(who, "turn", text, tokens=tokens, **split,
                    model=getattr(response, "model", "") or "",
                    full=answer_text(response))

    def _ask(self, system: str, messages: List[Dict[str, Any]], tools: WorkTools, *args: Any,
             language: Any = WORK_LANGUAGE, **kwargs: Any) -> Dict[str, Any]:
        """One answer (`_ask_once`) - and EVERY SEARCH OF THE CALL LOGGED WHEN IT ENDS, USED OR NOT (the user,
        2026-12-15: "不管是work还是其它地方的搜索（包括代码给的搜索）都一样的"): whatever the mode (alone, a helper, the
        monitor - the thorough way's went with it, 2026-12-16), each search once (common/used_results.py
        `log_searches` writes only what is not yet written); what it used kept by the turn that reads its "used"."""
        try:
            # Its language named here too, so the Debugger's list of languages reads each call's task through it
            # (common/output_languages.py read_code).
            return self._ask_once(system, messages, tools, *args, language=language, **kwargs)
        finally:
            keep_used(getattr(getattr(self, "owner", None), "db", None), "work_session", getattr(tools, "refs", None),
                      None, task=str(getattr(self, "id", "") or ""), merge=True)

    def _ask_once(self, system: str, messages: List[Dict[str, Any]], tools: WorkTools,
                  writing: bool, rounds: int = TOOL_ROUNDS, work: bool = True,
             pause: str = "", who: str = "worker", quiet: bool = False,
             language: Any = WORK_LANGUAGE,
             cap: Optional[Tuple[int, float]] = None) -> Dict[str, Any]:
        """One answer, after as many rounds of tools as it needs: the JSON
        object it ends with. The messages keep the whole exchange, so the
        same context can be asked again.

        When the budget for work runs out part-way, and `pause` says how to
        stop, the agent is asked once more - from the reserve, with no tools
        - for what it did so far; that answer is marked interrupted.

        `cap` - (tool steps, minutes): past either, the agent is asked for a
        handover note (HAND_OVER) instead of more tools - the answer then
        holds "handover", for a fresh call to go on from."""
        from ...heartbeat.experience.store import count_use
        response = None
        interrupted = False
        local = self._local_state()
        if getattr(local, "cut_in", None) == id(messages):
            # SAID IN THE TURN IT GETS ANYWAY (2026-11-07): its last answer in these messages
            # stopped at the output limit.
            local.cut_in = None
            last_message = messages[-1] if messages else {}
            if last_message.get("role") == "user":
                if isinstance(last_message.get("content"), list):
                    last_message["content"].append({"type": "text", "text": CUT_TO_MODEL})
                else:
                    last_message["content"] = (CUT_TO_MODEL + "\n\n"
                                               + str(last_message.get("content") or ""))
        local.cut = False
        steps = {"n": 0, "began": time.time(), "asked": False, "tools": 0.0,
                 "paused": self._paused_seconds(), "waited": float(getattr(self, "waited", 0.0)),
                 # What the call holds now, and what it has read again over its steps (the caps by reading).
                 "ctx": _tokens_of(system) + _tokens_of(messages), "read": 0}

        def model_seconds() -> float:
            """The call's own time: not its tools', the pauses' or the waits'."""
            return max(0.0, time.time() - steps["began"] - steps["tools"]
                       - (self._paused_seconds() - steps["paused"])
                       - (float(getattr(self, "waited", 0.0)) - steps["waited"]))

        def capped() -> bool:
            return bool(cap) and not steps["asked"] and (
                steps["n"] >= cap[0] or model_seconds() >= cap[1] * 60
                or steps.get("ctx", 0) >= CALL_MOST_CONTEXT_TOKENS
                or steps.get("read", 0) >= CALL_MOST_READ_TOKENS)

        def hand_over() -> str:
            steps["asked"] = True
            return HAND_OVER.format(steps=steps["n"], minutes=round(model_seconds() / 60))

        for round_number in range(rounds):
            # SAFE POINT: before a model call.
            self._hold(f"before the {who}'s next model call")
            if not self._going(work=work, quiet=quiet):
                if pause and len(messages) > 1 and self._going(work=False):
                    last = messages[-1]
                    if isinstance(last.get("content"), list):
                        last["content"].append({"type": "text", "text": pause})
                    else:
                        messages.append({"role": "user", "content": pause})
                    interrupted = True
                    self.activity = f"{who}: saying what it did so far"
                    spent = self._spent()
                    response = self._call(who, ModelRequest(
                        messages=messages, system=system, tools=None,
                        max_tokens=8000, task="work_run", metadata={"run": self.id},
                        language=language))
                    self._turn(who, response, spent)
                    break
                return {}
            if round_number and capped():
                # AT ITS CAP: the note, with no tools - a fresh call goes on.
                last_message = messages[-1]
                if isinstance(last_message.get("content"), list):
                    last_message["content"].append({"type": "text", "text": hand_over()})
                else:
                    messages.append({"role": "user", "content": hand_over()})
                self.activity = f"{who}: writing a handover note"
                spent = self._spent()
                response = self._call(who, ModelRequest(
                    messages=messages, system=system, tools=None,
                    max_tokens=8000, task="work_run", metadata={"run": self.id},
                    language=language))
                self._turn(who, response, spent)
                break
            last = round_number == rounds - 1
            self.activity = f"{who}: thinking - {self.stage_now or 'working'}"
            spent = self._spent()
            specs = None if last else tools.specs(writing=writing)
            response = self._call(who, ModelRequest(
                messages=messages, system=system, tools=specs,
                max_tokens=8000, task="work_run", metadata={"run": self.id},
                language=language,
                tool_runner=self._tool_runner(tools, specs, who, work, quiet,
                                              rounds - 1 - round_number,
                                              steps=steps, capped=capped,
                                              hand_over=hand_over) if specs else None,
                # A client's own web tools held to these tools' checks.
                web_guard=getattr(tools, "guard", None),
                # Without the sandbox: the work agent's calls, and its helpers'.
                unconfined=self._unconfined_for(tools) if specs else None,
                cancelled=lambda: self.stop_now, on_usage=self._usage_so_far,
                on_client_call=self._client_call if specs else None,
                # A WORK SESSION'S RUN: the work agent's turns in one live Claude Code process (live_turns.py).
                live=self._live_request(who, messages, system) if specs else None))
            self._turn(who, response, spent)
            calls = getattr(response, "tool_calls", None) or []
            if not calls:
                break
            messages.append({"role": "assistant",
                             "content": getattr(response, "raw_content", None)
                             or getattr(response, "text", "")})
            results = []
            from ...common import tool_rounds
            from ...models.vision import tool_content
            with tool_rounds.in_round():
                this_round = tool_rounds.now()          # one reply's calls: one round, however many batches
            for batch in _side_by_side(calls):
                # SAFE POINT: before a tool call - or calls that only read,
                # run side by side (parallel.py). Stopped while held, the
                # rest of this turn's calls are not run - each still gets
                # its answer, so the exchange stays whole.
                self._hold(f"before {batch[0].name}")
                if self.stop_now or (work and self.stopping):
                    answers: List[Any] = [_refused(self, who, call.name, call.arguments,
                                                   {"error": "not run: the user stopped the run"})
                                          for call in batch]
                else:
                    self.activity = f"{who}: {batch[0].name} " + _short_args(
                        batch[0].name, batch[0].arguments) + (
                        f" (and {len(batch) - 1} more read side by side)" if len(batch) > 1
                        else "")
                    ran_from = time.time()
                    with tool_rounds.calling(this_round):
                        answers = _run_calls(tools, batch, run=self, who=who)
                    steps["tools"] += time.time() - ran_from
                    steps["n"] += len(batch)
                    # Read again by the next step: what the tools answered, the whole call so far.
                    steps["ctx"] = steps.get("ctx", 0) + sum(_tokens_of(one) for one in answers)
                    steps["read"] = steps.get("read", 0) + steps["ctx"]
                # A picture it read goes as a picture (models/vision.py).
                for call, said in zip(batch, answers):
                    results.append({"type": "tool_result", "tool_use_id": call.id,
                                    "content": tool_content(said)})
            if round_number == rounds - 2:
                results.append({"type": "text", "text": "That is all the room for "
                                "tools: answer now, with the JSON object."})
            messages.append({"role": "user", "content": results})
            self.owner.save(self)
        if response is None:
            return {}
        text = getattr(response, "text", "") or ""
        # The tools it ran during the call, kept with what it said: asked
        # again in the same context (a deck sent back), it knows what it did.
        messages.append({"role": "assistant",
                         "content": _exchanges_text(response) + text})
        live = getattr(self, "_live", None)
        if live is not None and (getattr(response, "session", None) or {}).get("live"):
            live.answered(messages[-1])              # said by the live process: it has heard it
        said = _as_json(text)
        # CUT OFF (2026-11-07): by the model's word, or by JSON left open - kept for the caller
        # (`_last_cut`), noted, and said to the model in its next turn on these messages.
        read = model_answers.read(response, parse=lambda one: _as_json(one) or None)
        local.cut = read.cut
        if read.cut:
            local.cut_in = id(messages)
            self._note("answer cut off", who=who, why=read.why_not)
            log.info("run %s: the %s's answer was cut off at the output limit", self.id, who)
        said["written_by"] = {"model": getattr(response, "model", ""),
                              "provider": getattr(response, "provider", "")}
        if interrupted:
            said["interrupted"] = True
        # How long the call took, by its steps: the handovers measured.
        _MEASURED.last = {"steps": steps["n"],
                          "context_tokens": int(steps.get("ctx", 0)), "read_tokens": int(steps.get("read", 0)),
                          "minutes": round((time.time() - steps["began"]) / 60, 1),
                          "model_minutes": round(model_seconds() / 60, 1),
                          "tool_minutes": round(steps["tools"] / 60, 1)}
        return said

    #: The most tool calls one call that runs its tools itself may make, for
    #: each round of tools the run's own loop would have given it.
    NATIVE_CALLS_PER_ROUND = 3

    def _live_request(self, who: str, messages: List[Dict[str, Any]], system: str) -> Optional[Dict[str, Any]]:
        """`ModelRequest.live` for a work session's run (live_turns.py): the work agent's own turns only - never a
        helper's, the reviewer's or the monitor's. None for every other run."""
        live = getattr(self, "_live", None)
        if live is None or who != "worker":
            return None
        try:
            return live.request(messages, system)
        except Exception:                      # pragma: no cover - the call goes as it always did
            log.debug("the live session of %s could not be asked for", self.id, exc_info=True)
            return None

    # -- A WORK SESSION'S RUN (agent/work_stage/, the redesign's item 2b) ---------------------------------------------
    def _session_parts(self) -> None:
        """THE WORK STAGE'S PARTS OF A SESSION'S RUN (the user, 2026-11-22, the redesign's sections 3, 15, 17, 30): its
        REVIEWER before each outside step - a fresh call of the run's own model, never its live session, given the
        project's md, work.md and the project's context (agent/work_stage/reviewer.py) - its waits (`set_waiting`)
        and its design loop (`design_loop`). Its final check is the same reviewer (`_final_checks`)."""
        from ..work_stage import design as _design, reviewer as _reviewer, waits as _waits
        tools = self.tools
        book = self.plan.setdefault("stage_review", {})
        if book.get("stopped") or book.get("final"):
            # A SESSION OF ITS OWN (carried on with new to-dos, or begun again): its checkpoints counted afresh - what
            # stopped the one before is kept beside.
            book.setdefault("earlier", []).append({key: book.pop(key) for key in ("stopped", "final", "points")
                                                   if key in book})
            book["earlier"] = book["earlier"][-5:]
            (self.plan.get("check_fixes") or {}).pop(_reviewer.KIND, None)
        # NO REVIEWER BEFORE EACH OUTSIDE STEP ANY MORE (the user, 2026-11-30: "只有监督，最后deliverable出来的时候审核一下
        # 就行"): the monitor watches while it works; its reviewer looks once, at its end (`_final_checks`). Each step
        # that sends, publishes or deletes with a kept account still waits for the user's own click. THE SECRETARY'S
        # QUESTION ALONE stays (2026-11-30: "只把'秘书式提问'加回来 ... 可以的"): before a message or an invitation on
        # the Agents Society - a work from the chat's too - held for their click where a secretary would ask first.
        # A STEP ON THE USER'S SCREEN HANDED TO THE MAIN CHAT AGENT - a work begun from the chat (tools.py
        # hand_screen_step_to_chat; the user, 2026-11-30).
        tools.hand_to_chat = getattr(self.owner, "hand_to_chat", None) if self._chat_task() else None
        # ITS REPORTS FOR THE MAIN AGENT, which knows it by them alone (tools.py report_to_chat; the user, 2026-11-30).
        tools.report_to_chat = getattr(self.owner, "report_to_chat", None) if self._chat_task() else None
        tools.before_outside = _reviewer.SecretaryCheck(
            book,
            call=lambda request: self._call(_reviewer.KIND, request), context=self._session_context,
            work=self._session_work, requests=tools.action_requests,
            ask=tools._ask_action if tools.action_requests is not None else None,
            stop=self._session_stop, save=lambda: self.owner.save(self), run_id=self.id,
            call_task=str(self.plan.get("call_task") or ""))
        tools.extra["set_waiting"] = (_waits.SPEC, self._session_wait)
        tools.extra["waiting_done"] = (_waits.DONE_SPEC, self._session_wait_done)
        # WHAT IT HANDED THAT NO LONGER MATTERS, marked at its summary (agent/work_stage/work_record.py; 2026-12-01)
        from ..work_stage.work_record import OBSOLETE_SPEC
        tools.extra["deliverables_obsolete"] = (OBSOLETE_SPEC, self._session_obsolete)
        # THE USER'S EXAMPLE LIBRARY (learning/examples.py, item 9; the user, 2026-11-22, the redesign's sections 12 and
        # 17): `find_examples` for the worker - its project's own a little first - and the same for its reviewer and its
        # design loop. None where the application has none.
        library = getattr(getattr(self.owner, "work_stage", None), "examples", None)
        project = str((self.plan.get("work_stage") or {}).get("project") or "")
        tools.examples = library.finder(project) if library is not None else None
        tools.extra["design_loop"] = (_design.SPEC, _design.DesignLoop(
            self.folder, self.plan.setdefault("design", {}), readable=tools._readable, own=self._session_own,
            check_url=tools.check_address, save=lambda: self.owner.save(self), examples=tools.examples))
        # THE ITEMS AND THE PEOPLE, TO LOOK AT (the user, 2026-11-25; agent/states/lookups.py): the items, a state
        # whole, a person's card and their whole history - none that the run's own tools already name.
        lookups_for = getattr(getattr(self.owner, "work_stage", None), "lookups_for", None)
        if callable(lookups_for):
            try:
                lookups = lookups_for(project)
            except Exception:
                lookups = None
                log.debug("the items and people could not be offered to the session", exc_info=True)
            if lookups is not None:
                own = {one.name for one in tools._all_specs()}
                for spec in lookups.specs():
                    if spec.name not in own:
                        tools.extra[spec.name] = (spec, lambda args, _name=spec.name: lookups.run(_name, args))
        # WHOM TO ASK, AND WHAT PASSED WITH THEM (agent/people_ask.py; the user, 2026-12-01): this run's own - the user's
        # rules for dealing with people given with its first search
        people_for = getattr(self.owner, "people_ask_for", None)
        if callable(people_for):
            try:
                people = people_for(f"a work: {project or self.id}")
            except Exception:
                people = None
                log.debug("whom to ask could not be offered to the session", exc_info=True)
            if people is not None:
                for spec in people.specs():
                    tools.extra[spec.name] = (spec, lambda args, _name=spec.name: people.run(_name, args))
        # THE USER'S CODING SESSIONS (agent/coding_sessions.py; the user, 2026-12-06): listed, read, spoken into - one open
        # in a terminal handed to the chat to type (a work never takes the screen).
        sessions_for = getattr(self.owner, "coding_sessions_for", None)
        if callable(sessions_for):
            try:
                sessions = sessions_for(screen=False)
            except Exception:
                sessions = None
                log.debug("the coding sessions could not be offered to the session", exc_info=True)
            if sessions is not None:
                for spec in sessions.specs():
                    tools.extra[spec.name] = (spec, lambda args, _name=spec.name: sessions.run(_name, args))
        self._reference_step()

    def _reference_step(self) -> None:
        """THE REFERENCE STEP (agent/work_stage/references.py): each reference the run opened is judged - fits or not,
        and why - into the run's plan. A work session's run, and work handed over from the chat (the user, 2026-11-23:
        "这个工作agent也是要和work一样有reference (相当于开始一个work agent)"). THE MODEL SEARCHES ITSELF, when it makes a
        deliverable - nothing searched for it by code, nothing it hands over held for one (the user, 2026-12-13:
        "prompt要模型尽可能在要有deliverable的时候找到相关reference, 但是不强制检查")."""
        from ..work_stage import references as _refs
        tools = self.tools
        if getattr(tools, "examples", None) is None:
            library = getattr(getattr(self.owner, "work_stage", None), "examples", None)
            tools.examples = library.finder("") if library is not None else None
        book = self.plan.setdefault("references", {})
        tools.extra[_refs.TOOL] = (_refs.SPEC, _refs.ReferenceJudge(
            book, tools, self.folder / "evidence" / _refs.SNAPSHOTS,
            save=lambda: self.owner.save(self), run_id=self.id))

    def _session_context(self) -> str:
        """The user's rules and the project's context, as the session's reviewer reads them - from the work stage of
        the application this run is in (its own process's)."""
        stage = getattr(self.owner, "work_stage", None)
        project = str((self.plan.get("work_stage") or {}).get("project") or "")
        # A routine's run has no project: work.md, how all of the user's work is done, alone.
        if stage is None or not (project or self.plan.get("routine")):
            return "(the user's rules could not be read here)"
        # With the references it judged "fits" and used, to check their content not copied (the user, 2026-11-23) - no
        # examples of the user's for "does it look like theirs?" (the user, 2026-12-13: "审稿不要审核这个内容了").
        from ..work_stage.references import used_text
        used = used_text(self.plan.get("references"))
        return stage.review_context(project, work=self._session_work()) + ("\n\n" + used if used else "")

    def _session_work(self) -> str:
        """What the session's run is doing - the to-dos it was given, and those it was carried on with."""
        text = self.instruction or ""
        at = text.find("WHAT TO DO NOW")
        parts = [text[at:at + 3000] if at >= 0 else text[:3000]]
        parts += [_clip(one, 2000) for one in [*self._users_words()[-1:], str(self.plan.get("carried") or "")]]
        return "\n\n".join(one for one in parts if one.strip())

    def _users_words(self) -> List[str]:
        """The user's own words the run was carried on with, all of them (`split_words`)."""
        return [str(one) for one in self.plan.get("words") or []]

    def _words_given(self) -> List[str]:
        """What the run was carried on with that is still to be done: the user's own words, and the latest not
        theirs."""
        return [*self._users_words(), *([str(self.plan["carried"])] if self.plan.get("carried") else [])]

    def _session_todos(self) -> List[str]:
        words = "\n".join([self.instruction or "", *self._words_given()])
        return list(dict.fromkeys([*_todo_ids(words), *[str(one) for one in self.plan.get("todo_ids") or []]]))

    def _session_stop(self, why: str) -> None:
        """STOPPED BY THE REVIEWER (three fails at one checkpoint): every tool refuses from now - the agent answers
        with what it has - and the run ends so (`_alone_turns`)."""
        self.stop_reason = str(why or "stopped by the reviewer")
        self.tools.halted = lambda: True
        self._event("reviewer", "verdict", f"Stopped by the reviewer: {_clip(self.stop_reason, 200)}",
                    verdict="stopped")
        self._note("stopped by the reviewer", why=self.stop_reason)

    def _session_wait(self, args: Dict[str, Any]) -> Dict[str, Any]:
        """`set_waiting`: one of the session's to-dos waits - kept with the run, taken by the work stage with its
        report (agent/work_stage/waits.py)."""
        from ..work_stage import waits as _waits
        wait, why = _waits.checked(args, self._session_todos())
        if why:
            return {"error": why}
        self.plan.setdefault("stage_waits", []).append(wait)
        self._note("waiting", todo=wait["todo"], waits_for=wait["for"], until=wait["until"])
        self.owner.save(self)
        # TAKEN AT ONCE (the user, 2026-12-01: "上传之后能不能马上更新waiting for XX的状态" - "可以的"): the thing waiting
        # from now, not when the run ends - its report takes it no second time (the same key)
        scheduler = getattr(getattr(self.owner, "work_stage", None), "wait_scheduler", None)
        stage = self.plan.get("work_stage") or {}
        if scheduler is not None and stage.get("project"):
            try:
                scheduler.take_now(wait, str(stage["project"]), str(stage.get("title") or ""), str(self.id))
            except Exception:
                log.warning("a wait could not be taken at once", exc_info=True)
        return {"waiting": wait["todo"], "until": wait["until"], "how": wait["how"],
                "said": "Kept: it is not worked while it waits; its arrival wakes this project's session. End your "
                        "turn with your report, saying what it waits for."}

    def _session_obsolete(self, args: Dict[str, Any]) -> Dict[str, Any]:
        """`deliverables_obsolete`: what this thing's work handed, marked as no longer mattering (or again mattering)."""
        record = getattr(self.owner, "work_record", None)
        thing = str((self.plan.get("work_stage") or {}).get("project") or "")
        if record is None or not thing:
            return {"error": "only a work on a thing keeps a record of what it handed"}
        titles = [str(one) for one in args.get("titles") or [] if str(one).strip()][:40]
        if not titles:
            return {"error": "give the titles, as they were handed"}
        return record.mark(thing, titles, str(args.get("why") or ""), undo=bool(args.get("undo")))

    def _session_wait_done(self, args: Dict[str, Any]) -> Dict[str, Any]:
        """`waiting_done`: what came of a to-do's wait - the parts that came, or the whole wait over - kept with the run,
        taken by the work stage with its report (agent/work_stage/stage.py `_take_wait_done`)."""
        from ..work_stage import waits as _waits
        said, why = _waits.done_checked(args, self._session_todos())
        if why:
            return {"error": why}
        # AT ONCE, TO THE WAIT SCHEDULER (the user, 2026-12-01): its panel changes now; a wait not taken yet (set in this
        # same run) - with the report, as before.
        scheduler = getattr(getattr(self.owner, "work_stage", None), "wait_scheduler", None)
        try:
            if scheduler is not None and scheduler.done_now(said, ""):
                said = dict(said, taken=True)
        except Exception:
            log.warning("what came of a wait could not be taken at once", exc_info=True)
        self.plan.setdefault("stage_waits_done", []).append(said)
        self._note("waiting done", todo=said["todo"], came=said["came"], all=said["all"])
        self.owner.save(self)
        return {"kept": said["todo"], "said": "Kept: taken with your report - the parts not marked keep waiting."}

    def _session_own(self, path: Any) -> bool:
        try:
            target = Path(str(path)).resolve()
        except (OSError, ValueError):
            return False
        for root in self.tools.writable:
            root = Path(root).resolve()
            if target == root or root in target.parents:
                return True
        return False

    def _tool_runner(self, tools: WorkTools, specs: List[Any], who: str, work: bool,
                     quiet: bool, rounds_left: int, steps: Optional[Dict[str, Any]] = None,
                     capped: Optional[Callable[[], bool]] = None,
                     hand_over: Optional[Callable[[], str]] = None) -> Any:
        """A TOOL CALLED NATIVELY, DURING THE CALL - Claude Code, over MCP -
        run by the run as its own loop runs one: before it, the safe point
        (paused, it waits there); not run when the run was stopped, has no
        room left, or has used the room for tools this call has; said in the
        live session; run by the same tools, sandbox and guard. At the
        call's cap (`capped`), not run: the agent is asked for its handover
        note instead."""
        offered = {str(spec.name) for spec in specs or []}
        most = max(1, rounds_left) * self.NATIVE_CALLS_PER_ROUND
        made = {"n": 0}

        def run(name: str, arguments: Dict[str, Any]) -> Any:
            # Each refusal and each failure written down (`_refused`, `_watched`; the user, 2026-11-24).
            def no(said: Dict[str, Any]) -> Dict[str, Any]:
                return _refused(self, who, name, arguments, said)
            if name not in offered:
                return no({"error": f"no tool {name} here"})
            self._hold(f"before {name}")
            if self.stop_now or (work and self.stopping):
                return no({"error": "not run: the user stopped the run - answer now, "
                                    "with the JSON object"})
            if not self._going(work=work, quiet=True):
                return no({"error": "not run: the run has no room left - answer now, "
                                    "with the JSON object, from what you have"})
            if capped is not None and hand_over is not None and (
                    capped() or (steps or {}).get("asked")):
                return no({"error": "not run: " + hand_over()})
            made["n"] += 1
            if made["n"] > most:
                return no({"error": "That is all the room for tools: answer now, "
                                    "with the JSON object."})
            self.activity = f"{who}: {name} {_short_args(name, arguments)}"
            if steps is not None:
                steps["n"] += 1
            ran_from = time.time()
            said = _watched(self, who, name, arguments, lambda: tools.call(name, arguments or {}))
            if steps is not None:
                # Each native step reads the whole call so far, and what this tool answered joins it.
                steps["ctx"] = steps.get("ctx", 0) + _tokens_of(said)
                steps["read"] = steps.get("read", 0) + steps["ctx"]
            if steps is not None:
                # Its tools' time is not the model's (the cap's minutes).
                steps["tools"] = steps.get("tools", 0.0) + time.time() - ran_from
            self.owner.save(self)
            return said
        return run

    def _usage_so_far(self, usage: Any) -> None:
        """What the call going now has used so far (`_inflight`)."""
        read = input_of(usage)
        self._inflight[threading.get_ident()] = {
            "tokens_in": int(read["tokens_in"] or 0),
            "tokens_out": int(getattr(usage, "output_tokens", 0) or 0)}

    def _call(self, who: str, request: ModelRequest) -> Any:
        """ONE MODEL CALL - and, when it fails, what the failure asks for
        (`model_trouble`):

        FOR THE MOMENT - it timed out, or its provider was unavailable,
        overloaded or out of reach: made again after CALL_RETRY_WAITS, then
        CALL_WAIT_LONGER - the last again and again - until it answers. The
        run goes on; each attempt is recorded in the transcript as a call of
        its own, and said in the live session.

        A USAGE LIMIT, or WHAT ONLY YOU CAN MEND: the run waits, says so,
        and says why and where to mend it (`_wait_for_model`) - and goes on
        once the model answers: when you say to try again, or when it looks
        again by itself. Ended by you, or stopped while it waits, no other
        call is made in this session (`ModelShut`).

        Anything else ends the run, as before. Stopping now ends any wait."""
        # THE MONITOR, LEAN (the user, 2026-11-29: "永久lean吧"; MONITOR_ON): with the agent's own tools alone, sent
        # without the client's own words and tools (claude_code_provider LEAN_WITH_ITS_TOOLS).
        lean_monitor = who == "monitor"
        # A call with tools may read with the client's own reading tools -
        # denied every place this run may not read.
        if request.tools and request.native_read is None and not request.unconfined and not lean_monitor:
            unreadable = self._unreadable()
            if unreadable is not None:
                request = replace(request, native_read=unreadable)
        # A WAY OR A TRY OF THE WORK DEBUGGER, kept apart from the others:
        # every call's reading stays sealed - no model that reads by itself
        # where nothing keeps it out (models/manager.READS_UNCONFINED).
        if isinstance(self.unit.get("debug"), dict) and not request.sealed_reading:
            request = replace(request, sealed_reading=True)
        # A FINAL CHECK'S CALL is a kind of its own in the application's
        # token chart (CHECK_TASKS); asked as any call of the run is.
        if who in CHECK_TASKS and request.task == "work_run":
            request = replace(request, task=CHECK_TASKS[who])
        # A WORK SESSION'S REVIEWER (agent/work_stage/reviewer.py): under the session's own tier - an urgent one's
        # important, the rest background.
        if who == "stage" and request.task == "work_run":
            from ..work_stage.reviewer import task_for
            request = replace(request, task=task_for(self.plan.get("call_task")))
        # A WORK SESSION'S RUN: its calls under the session's own task (its tier in the subscription's room).
        if request.task == "work_run" and self.plan.get("call_task"):
            request = replace(request, task=str(self.plan["call_task"]))
        # A RUN HANDED OVER FROM THE CHAT: every call of it - the worker's, its reviewer's, its final quality and
        # privacy checks - carries it, foreground, never held for the room (models/usage_budget.py tier_of; the user,
        # 2026-11-23: "通过chat启动的事情，都算前台").
        if self.plan.get("started_from") == "chat":
            request = replace(request, metadata={**(request.metadata or {}), "started_from": "chat"})
        attempt = 0
        # Since when this call has failed for the moment; and whether you
        # were already asked about it - then a failure waits for you again.
        failing_since = 0.0
        stuck = False
        while True:
            if self._model_shut:
                raise ModelShut(self._model_shut)
            attempt += 1
            try:
                response = self._call_once(who, request)
            except Exception as exc:
                if self.stop_now:
                    raise
                trouble = model_trouble(exc)
                if trouble is None:
                    raise
                if trouble == MODEL_TEMPORARY:
                    failing_since = failing_since or time.time()
                    if stuck or time.time() - failing_since >= TEMPORARY_CAP_SECONDS:
                        self._wait_for_model(MODEL_STUCK, exc)
                        stuck, attempt = True, 0
                        continue
                    waits = CALL_RETRY_WAITS + CALL_WAIT_LONGER
                    wait = waits[min(attempt - 1, len(waits) - 1)]
                    timed_out = any(one in str(exc).lower() for one in
                                    ("did not answer within", "timed out", "timeout"))
                    self._event("run", "retry",
                                f"model call {'timed out' if timed_out else 'failed'} - "
                                f"trying again in {_seconds_said(wait)} (attempt {attempt + 1})",
                                error=_clip(str(exc), 300))
                    log.info("%s: a model call failed (%s) - trying again in %ss",
                             self.id, exc, wait)
                    if not self._model_pause(wait, timed_out):
                        raise ModelShut(self._stopped_waiting()) from exc
                    continue
                self._wait_for_model(trouble, exc)
                attempt = 0
                continue
            ask = self._model_ask
            if ask is not None and ask.get("status") == PENDING:
                self._settle_model(ask, CONTINUED, "the model answered again")
            return response

    def _model_pause(self, seconds: float, timed_out: bool) -> bool:
        """Wait before a call is made again - False when the run was
        stopped meanwhile. The wait is not the run's time."""
        self.activity = (f"the model {'did not answer' if timed_out else 'is unavailable for now'}"
                         f" - trying again at {_clock(time.time() + seconds)}")
        self._waiting_begins()
        try:
            end = time.time() + max(0.0, float(seconds))
            while time.time() < end:
                if self.stop_now or self.stopping:
                    return False
                time.sleep(min(WAIT_STEP, max(0.0, end - time.time())))
            return not (self.stop_now or self.stopping)
        finally:
            self._waiting_ends()
            self.activity = ""

    def _waiting_begins(self) -> None:
        with self._model_lock:
            if not self._model_waiters:
                self._model_waiting_since = time.time()
            self._model_waiters += 1

    def _waiting_ends(self) -> None:
        """The time waited on the model, counted once - however many
        threads waited together - and not against the run's minutes."""
        with self._model_lock:
            self._model_waiters = max(0, self._model_waiters - 1)
            if not self._model_waiters and self._model_waiting_since:
                self.waited += time.time() - self._model_waiting_since
                self._model_waiting_since = 0.0

    def _stopped_waiting(self) -> str:
        self.stop_reason = self.stop_reason or "stopped"
        self._model_shut = self._model_shut or "the run was stopped while it waited for the model"
        return self._model_shut

    def _wait_for_model(self, trouble: str, exc: BaseException) -> None:
        """WAITING ON THE MODEL - a usage limit, or what only you can mend.
        The run says it is waiting for you, why, and what to do: where to
        sign in again, when the limit resets. Returns when the call should
        be made again - you said to, or it is time to look again (a minute
        after the limit resets; every ten minutes when it did not say when;
        now and then for the rest) - the wait going on until the model
        answers. Raises ModelShut when you ended the run, or it was
        stopped."""
        with self._model_lock:
            ask = self._model_ask
            if ask is not None and ask.get("status") == PENDING:
                if ask.get("trouble") == trouble:
                    self._looked_again(ask, exc)
                else:
                    self._settle_model(ask, REPLACED, "the model failed another way")
                    ask = None
            if ask is None or ask.get("status") != PENDING:
                ask = self._new_model_ask(trouble, exc)
            kick = self._model_kick
        self._waiting_begins()
        try:
            while ask.get("status") == PENDING:
                if self.stop_now or self.stopping:
                    self._settle_model(ask, UNANSWERED, "the run was stopped while it waited")
                    break
                if self._model_kick != kick:
                    # "Try again now" is a real try: what was last heard of the
                    # model is forgotten first - kept, it answered the try
                    # with the failure it remembered, not the model's own.
                    invalidate = getattr(self.owner.models, "invalidate", None)
                    if callable(invalidate):
                        invalidate()
                    return
                due = float(ask.get("next_at") or 0)
                if due and not self.pause_asked and time.time() >= due:
                    return
                time.sleep(WAIT_STEP)
        finally:
            self._waiting_ends()
        if ask.get("status") in (CONTINUED, REPLACED):
            return
        if ask.get("status") == UNANSWERED:
            raise ModelShut(self._stopped_waiting())
        self._model_shut = self._model_shut or str(ask.get("shut") or "you ended the run")
        raise ModelShut(self._model_shut)

    def _new_model_ask(self, trouble: str, exc: BaseException) -> Dict[str, Any]:
        """What the run now waits for, kept in its plan as a request of the
        user's: what failed, why, where to mend it, when it looks again."""
        availability = getattr(exc, "availability", None)
        resolved = getattr(exc, "resolved", None)
        provider = str(getattr(resolved, "provider_id", "") or "")
        reason = _clip(str(getattr(availability, "reason", "") or exc), 400)
        ask = {"id": f"model_{uuid.uuid4().hex[:10]}", "kind": "model", "trouble": trouble,
               "status": PENDING, "asked_at": _now(), "provider": provider,
               "provider_name": self._provider_name(provider),
               "model": str(getattr(resolved, "label", "") or ""),
               "state": str(getattr(getattr(availability, "state", None), "value", "") or ""),
               "reason": reason, "looks": 0}
        self._schedule_look(ask, f"{reason} {exc}")
        book = self.plan.setdefault("model_waits", [])
        book.append(ask)
        del book[:-50]
        self._model_ask = ask
        with self._answer_lock:
            self._answers[ask["id"]] = threading.Event()
        self.status = WAITING
        self.activity = "waiting for you: " + _clip(
            ("the model's usage limit" if trouble == MODEL_LIMIT else "the model") + f" - {reason}",
            100)
        self._note("model limit reached" if trouble == MODEL_LIMIT
                   else "model not answering" if trouble == MODEL_STUCK else "model needs you",
                   request=ask["id"], reason=reason, resets_at=ask.get("resets_at", ""),
                   next_look=ask.get("next_look", ""), provider=ask["provider_name"])
        return ask

    def _looked_again(self, ask: Dict[str, Any], exc: BaseException) -> None:
        """Looked again, and it still fails the same way: when next."""
        availability = getattr(exc, "availability", None)
        reason = _clip(str(getattr(availability, "reason", "") or exc), 400)
        ask.update(looks=int(ask.get("looks") or 0) + 1, looked_at=_now(), reason=reason)
        self._schedule_look(ask, f"{reason} {exc}")
        resets = f" - it resets at {_clock(ask['resets_ts'])}" if ask.get("resets_ts") else ""
        nxt = (f"next look at {_clock(float(ask['next_at']))}" if ask.get("next_at")
               else "waiting for you")
        self._event("run", "retry", f"Looked at the model again: still {reason[:160]}{resets}; "
                    f"{nxt}", request=ask["id"])
        self.owner.save(self)

    def _schedule_look(self, ask: Dict[str, Any], said: str) -> None:
        now = time.time()
        resets = limit_resets_at(said, now) if ask["trouble"] == MODEL_LIMIT else None
        if ask["trouble"] == MODEL_STUCK:
            ask.update(resets_ts=0, resets_at="", next_at=0, next_look="")
            return
        if ask["trouble"] == MODEL_LIMIT:
            at = resets + LIMIT_RESET_GRACE if resets else now + LIMIT_LOOK_SECONDS
        else:
            at = now + YOURS_LOOK_SECONDS[min(int(ask.get("looks") or 0),
                                              len(YOURS_LOOK_SECONDS) - 1)]
        at = max(at, now + LOOK_AT_LEAST)
        ask.update(resets_ts=resets or 0, resets_at=_iso_at(resets) if resets else "",
                   next_at=at, next_look=_iso_at(at))

    def _settle_model(self, ask: Dict[str, Any], status: str, note: str) -> None:
        """A wait on the model ends - once."""
        with self._model_lock:
            if ask.get("status") != PENDING:
                return
            ask.update(status=status, answered_at=_now(), note=note)
            if status == ENDED:
                ask["shut"] = f"you ended the run while the model needed you ({ask.get('reason', '')})"
            with self._answer_lock:
                event = self._answers.pop(ask["id"], None)
                waiting = bool(self._answers)
            if event is not None:
                event.set()
            if not waiting:
                self.status = PAUSED if self.pause_asked else "running"
                self.activity = ""
        self._note("model wait " + status, request=ask["id"], note=note)

    def _provider_name(self, provider: str) -> str:
        try:
            found = self.owner.models.provider(provider) if provider else None
        except Exception:        # pragma: no cover - named by its id
            found = None
        return str(getattr(found, "display_name", "") or provider or "the model")

    def _call_once(self, who: str, request: ModelRequest) -> Any:
        """ONE MODEL CALL: made, its tokens counted - what went in and what
        came out, apart - and recorded whole in the run's transcript, a call
        that failed too. Never a reason for the work to fail: a transcript
        that cannot be written is noted and the work goes on."""
        from ...heartbeat.experience.store import count_use
        response, error = None, ""
        # When it began - before it was made - so the transcript says when it
        # started and finished, and how long it took.
        started = time.time()
        try:
            response = self.owner.models.invoke(request, role="primary")
            return response
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            self._inflight.pop(threading.get_ident(), None)
            usage = getattr(response, "usage", None)
            part = self._part or self.stage_now or self.plan.get("phase", "")
            read = input_of(usage)
            tokens_out = int(getattr(usage, "output_tokens", 0) or 0)
            with self._books:
                if response is not None:
                    count_use(self.used, response)
                self._record_call(who, part, started, read, tokens_out, error)
            try:
                self.transcript.record(
                    who, part, getattr(response, "model", "") or "",
                    read["tokens_in"], tokens_out,
                    request.system or "", request.messages, response,
                    tools=request.tools, error=error, started=started,
                    cached=read["tokens_in_cached"],
                    cache_written=read["tokens_in_cache_written"])
            except Exception:        # pragma: no cover - the work goes on
                log.warning("could not write the transcript of %s", self.id, exc_info=True)

    def _local_state(self) -> threading.local:
        local = self.__dict__.get("_thread_state")
        if local is None:
            local = self.__dict__.setdefault("_thread_state", threading.local())
        return local

    @property
    def _part(self) -> str:
        return getattr(self._local_state(), "part", "")

    @_part.setter
    def _part(self, value: str) -> None:
        self._local_state().part = value

    @property
    def _last_cut(self) -> bool:
        """Whether the last answer `_ask` had, in this thread, was cut off at the output limit."""
        return bool(getattr(self._local_state(), "cut", False))

    def _active_before(self) -> float:
        """The run's own time in its sessions before this one - carried in
        its plan, set when this session began."""
        if not hasattr(self, "_active_carried"):
            self._active_carried = float(self.plan.get("active_seconds_ended") or
                                         self.plan.get("active_seconds") or 0.0)
        return self._active_carried

    def _record_call(self, who: str, part: str, started: float,
                     read: Dict[str, int], tokens_out: int, error: str) -> None:
        """ONE MODEL CALL, kept for the chart of the run's calls over time:
        when it began and ended, who made it - the builder, the reviewer,
        or the single model - in which part of the run, what went in (all
        of it, and of that how much was read from the cache and how much
        written to it) and what came out; and whether it failed. The last
        `CALLS_KEPT` are kept, across its sessions, each numbered in order."""
        try:
            finished = time.time()
            # Every helper agent one line of the chart: "helper".
            named = "helper" if str(who or "").startswith("helper ") \
                else CALL_WHO.get(who, str(who or ""))
            if named == "builder":
                named = "single"
            number = int(self.plan.get("calls_made") or 0) + 1
            # THE RUN'S OWN TIME when it ended: this session's - not paused,
            # not waiting for the user - on top of the sessions before it.
            active = self._active_before() + self._minutes() * 60
            self.plan["active_seconds"] = round(active, 1)
            entry = {"n": number,
                     "started": datetime.fromtimestamp(started, timezone.utc).isoformat(),
                     "finished": datetime.fromtimestamp(finished, timezone.utc).isoformat(),
                     "seconds": round(max(0.0, finished - started), 2),
                     "active": round(active, 1),
                     "who": named, "part": str(part or "")[:120],
                     "tokens_in": int(read.get("tokens_in") or 0),
                     "tokens_out": int(tokens_out or 0)}
            if read.get("tokens_in_cached") or read.get("tokens_in_cache_written"):
                entry["tokens_in_cached"] = int(read.get("tokens_in_cached") or 0)
                entry["tokens_in_cache_written"] = int(read.get("tokens_in_cache_written") or 0)
            if error:
                entry["failed"] = True
                entry["error"] = str(error)[:300]
            calls = self.plan.setdefault("calls", [])
            calls.append(entry)
            del calls[:-CALLS_KEPT]
            self.plan["calls_made"] = number
        except Exception:        # pragma: no cover - a record, not the work
            log.debug("could not keep a model call of %s", self.id, exc_info=True)

    def _system(self) -> str:
        where = [str(self.folder), *[str(one) for one in
                                     self.runtime.policy.extra_writable]]
        packages = ("The user approves each request before anything is "
                    "installed, so ask once for everything you need, together, "
                    "and say why." if self.packages_mode == ASK else
                    "They are installed without asking the user, and each install "
                    "is recorded for them: ask only for what the work needs.")
        system = ALONE_SYSTEM
        # WHERE THINGS ARE (the user, 2026-11-22): for the user's own work - never a way of the Work
        # debugger, given the user only as they were when its try began (as_of.py), which their
        # conversation records since would undo.
        where_things_are = ("\n" + WHERE_THINGS_ARE + "\n"
                            if self.variant != SINGLE and not self.debug else "")
        return system.replace("{environment}", self._environment_text()).replace(
            "{packages}", packages).replace("{where_things_are}", where_things_are).replace(
            "{used_rule}", USED_FIELD) \
            + "\n\n" + handed.HAND_OVER_RULES \
            + "\n\n" + (handed.PROJECT_GUIDE_RULES if self._a_whole_project()
                         else handed.MANY_RESULTS_GUIDE_RULES) \
            + "\n\n" + WRITING_RULES \
            + self._what_they_use() \
            + ("\n\n" + _unlearned(QUICK_RULES, QUICK_UNLEARNED_WORDS, getattr(self, "finder", None))
               if self.variant == QUICK else "") \
            + ("\n\n" + UNCONFINED_RULES if self.unconfined else "") \
            + "\n\n" + zone_rule()

    def _what_they_use(self) -> str:
        """WHAT THE USER USES - their mail, calendar, chats, documents... -
        found from what they had open (destinations.py), for the work to hand
        things over in; "" when nothing is known."""
        db = getattr(self.owner, "db", None)
        if db is None or self.debug:
            return ""
        try:
            from .destinations import uses_text
            place = handed.where(db)
            mail = {"gmail": "Gmail" + (f" ({place['account']})" if place.get("account") else ""),
                    "outlook": "Outlook"}.get(place.get("mail", ""), "")
            calendar = {"google": "Google Calendar", "outlook": "Outlook"}.get(
                place.get("calendar", ""), "")
            said = uses_text(db, mail, calendar)
        except Exception:                                # pragma: no cover - without it then
            log.debug("what the user uses could not be found", exc_info=True)
            return ""
        return "\n\n" + said if said else ""

    def _environment_text(self) -> str:
        """THE ENVIRONMENT, as every agent of this run is told it."""
        where = [str(self.folder), *[str(one) for one in
                                     self.runtime.policy.extra_writable]]
        return environment_rules("; ".join(where),
                                 network_rules(browser=self._has_browser()),
                                 debug=bool(self.debug))

    # -- helper agents (`delegate`) -------------------------------------------------------
    def _delegate(self, parent: WorkTools, kinds: Tuple[str, ...],
                  args: Dict[str, Any]) -> Dict[str, Any]:
        """A TASK HANDED TO A HELPER AGENT: a model of its own, with tools of
        its own - the parent's, but delegate - on the same sandbox and folders,
        under the same rules; asked as the run asks (`_ask`), so its calls,
        tokens and limits are the run's. In the background, a job of the
        parent's (`WorkTools.start_helper`)."""
        task = str(args.get("task") or "").strip()
        kind = str(args.get("kind") or "explore").strip().lower()
        if not task:
            return {"error": "say the task: what to do, where, and what to return"}
        if kind not in kinds:
            return {"error": ("a helper here only explores (kind explore)"
                              if kinds == ("explore",) else
                              f"kind is one of {', '.join(kinds)}")}
        from .parallel import machine_busy
        with self._helpers_lock:
            most = 1 if machine_busy() else MOST_HELPERS
            if self._helpers["going"] >= most:
                return {"error": f"{self._helpers['going']} helper(s) going already - the "
                                 f"most at once now is {most}: wait for one (wait_for its "
                                 "job), or do this yourself"}
            if kind == "worker" and self._helpers["worker"]:
                return {"error": "a worker helper is going already - one at a time: wait "
                                 "for it, or give this one kind explore"}
            self._helpers["going"] += 1
            self._helpers["made"] += 1
            if kind == "worker":
                self._helpers["worker"] = True
            who = f"helper {self._helpers['made']}"
        halted = {"halt": False}
        self._event("worker", "tool", f"{who} ({kind}): {_clip(task, 200)}", full=task)

        def work() -> Dict[str, Any]:
            tools = None
            try:
                tools = self._helper_tools(parent, kind, who, halted)
                system = HELPER_SYSTEM.replace("{kind}", HELPER_KINDS[kind]).replace("{used_rule}", USED_FIELD).replace(
                    "{environment}", self._environment_text()) \
                    + ("\n\n" + UNCONFINED_RULES if self._unconfined_for(tools) else "") \
                    + "\n\n" + zone_rule()
                said = self._ask(system, [{"role": "user", "content": "THE TASK:\n" + task}],
                                 tools, writing=kind == "worker", rounds=HELPER_ROUNDS,
                                 who=who, quiet=True)
                if isinstance(said, dict) and said.get("used"):
                    # A helper's part is the run's (common/used_results.py): its row, the same numbers. Its searches
                    # are logged by `_ask` as the call ends, used or not (2026-12-15).
                    keep_used(getattr(self.owner, "db", None), "work_session", tools.refs, said.get("used"),
                              task=self.id, merge=True)
                return said or {"done": False, "summary": "", "open": "the helper gave no "
                                "answer - the run had no room left, or was stopped"}
            except Exception as exc:
                return {"done": False, "error": f"the helper stopped: {exc}"[:400]}
            finally:
                if tools is not None:
                    tools.stop_jobs()
                with self._helpers_lock:
                    self._helpers["going"] -= 1
                    if kind == "worker":
                        self._helpers["worker"] = False

        if args.get("background"):
            return parent.start_helper(who, work, halted)
        said = work()
        return dict(said, helper=who)

    # -- without the sandbox (unconfined.py) ----------------------------------------------
    def _unconfined_places(self) -> List[Path]:
        """What nothing touches without the sandbox: the agent's own data,
        where sign-ins are kept."""
        from .unconfined import forbidden_places
        return forbidden_places(getattr(self.runtime.policy, "protected_paths", None) or [])

    def _unconfined_for(self, tools: Any) -> Optional[Dict[str, Any]]:
        """The request's `unconfined`, for the work agent's calls and its
        helpers' - never the reviewer's, the tester's or the checks'."""
        if not self.unconfined:
            return None
        if tools is not self.tools and getattr(tools, "parent_tools", None) is not self.tools:
            return None
        return {"workdir": str(self.folder), "places": [str(one) for one in
                                                        self._unconfined_places()],
                "on_denied": self._denied}

    def _denied(self, tool: str, given: Any, why: str) -> None:
        """A refusal for want of permission, kept - what asking the user
        rests on (`_request_approval`) - and said in the live session."""
        what = ""
        if isinstance(given, dict):
            what = str(given.get("command") or given.get("file_path") or given.get("path")
                       or given.get("tool_use_id") or "")
        entry = {"at": _now(), "tool": tool, "what": _clip(what, 300), "why": _clip(why, 300)}
        with self._helpers_lock:
            kept = self.plan.setdefault("denials", [])
            kept.append(entry)
            del kept[:-200]
            self.plan["denials_made"] = int(self.plan.get("denials_made") or 0) + 1
        self._event("run", "refused", f"refused: {tool} {_clip(what, 80)} - {_clip(why, 120)}",
                    tool=tool, ok=False)

    def _outside_shells(self) -> Dict[str, str]:
        """The shells a command outside the sandbox may run in, on this
        computer, by name."""
        found: Dict[str, str] = {}
        if os.name == "nt":
            system = Path(os.environ.get("SystemRoot") or r"C:\Windows") / "System32"
            for name, path in (("cmd", system / "cmd.exe"),
                               ("powershell", system / "WindowsPowerShell" / "v1.0" /
                                "powershell.exe")):
                if path.is_file():
                    found[name] = str(path)
            git = shutil.which("git")
            for root in (Path(git).resolve().parents if git else []):
                if (root / "bin" / "bash.exe").is_file():
                    found["bash"] = str(root / "bin" / "bash.exe")
                    break
            return found
        for name in ("bash", "sh"):
            if shutil.which(name):
                found[name] = shutil.which(name)
        return found

    def _run_on_computer(self, command: str, shell: str, cwd: Path,
                         timeout: float) -> Dict[str, Any]:
        """A command run on this computer, outside the sandbox - from a
        script of its own in the work's runtime folder - with the user's
        environment but its keys and tokens."""
        from ...common import children
        shells = self._outside_shells()
        if shell not in shells:
            return {"error": f"no shell {shell} here - these are: {', '.join(sorted(shells))}"}
        folder = self.folder / ".agent_runtime" / "outside"
        folder.mkdir(parents=True, exist_ok=True)
        stem = folder / uuid.uuid4().hex[:12]
        if shell == "powershell":
            script = stem.with_suffix(".ps1")
            script.write_text("\ufeff" + command + "\nif ($LASTEXITCODE) { exit $LASTEXITCODE }\n",
                              encoding="utf-8")
            argv = [shells[shell], "-NoLogo", "-NoProfile", "-NonInteractive",
                    "-ExecutionPolicy", "Bypass", "-File", str(script)]
        elif shell == "cmd":
            script = stem.with_suffix(".cmd")
            script.write_bytes(("@echo off\r\nchcp 65001 >nul\r\n"
                                + command.replace("\r\n", "\n").replace("\n", "\r\n")
                                + "\r\n").encode("utf-8"))
            argv = [shells[shell], "/d", "/c", str(script)]
        else:
            script = stem.with_suffix(".sh")
            script.write_text(command.replace("\r\n", "\n") + "\n", encoding="utf-8")
            argv = [shells[shell], script.as_posix()]
        env = {key: value for key, value in os.environ.items()
               if not re.search(r"KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|COOKIE", key,
                                re.IGNORECASE)}
        env.update({"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"})
        began = time.time()
        try:
            done = children.run(argv, cwd=str(cwd), env=env, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=timeout,
                                stdin=subprocess.DEVNULL, whole_tree=True)
        except subprocess.TimeoutExpired:
            return {"error": f"it did not end within {int(timeout)} seconds - ended",
                    "timed_out": True}
        except Exception as exc:
            return {"error": f"it could not run: {exc}"[:400]}
        printed = ((done.stdout or "") + (done.stderr or "")).replace("\r\n", "\n")
        from .tools import MOST_PRINTED
        return {"ok": done.returncode == 0, "returncode": done.returncode,
                "output": printed[-MOST_PRINTED:], "shell": shell, "cwd": str(cwd),
                "seconds": round(time.time() - began, 1), "outside_the_sandbox": True}

    def _command_asked(self, args: Dict[str, Any]) -> Tuple[str, str, Path, Optional[str]]:
        """(command, shell, folder it runs in, why not) of a command asked
        to run outside the sandbox."""
        command = str(args.get("command") or "").strip()
        shell = str(args.get("shell") or "").strip().lower() or (
            "cmd" if os.name == "nt" else "bash")
        cwd = Path(str(args.get("cwd") or self.folder))
        if not command or "\x00" in command:
            return command, shell, cwd, "say the command to run"
        if not cwd.is_dir():
            return command, shell, cwd, f"not a folder: {cwd}"
        from .unconfined import forbidden
        places = self._unconfined_places()
        # where its words lead from that folder, however written (the user, 2026-12-05: "work也可以一起改")
        why = forbidden(command, places, cwd) or forbidden(str(cwd), places)
        return command, shell, cwd, why

    def _judge(self, command: str, cwd: Path) -> Tuple[str, str]:
        """("allow" or "ask", why) - a short call of its own: whether a
        command needs the user's approval (unconfined.JUDGE_SYSTEM). Asked
        once a command; anything but a clear allow is ask."""
        from .unconfined import JUDGE_SYSTEM
        key = f"{cwd}\n{command}"
        kept = self._judged.get(key)
        if kept is not None:
            return kept
        try:
            response = self._call("permission check", ModelRequest(
                messages=[{"role": "user", "content": f"THE COMMAND (run in {cwd}):\n"
                                                      f"{command[:6000]}"}],
                system=JUDGE_SYSTEM.format(folder=self.folder), max_tokens=400,
                task="work_run", metadata={"run": self.id},
                language=in_english("the verdict")))
            said = _as_json(getattr(response, "text", "") or "")
        except ModelShut:
            raise
        except Exception as exc:              # judged unsure: ask
            said = {"verdict": "ask", "why": f"it could not be judged ({exc})"[:200]}
        said_verdict = str(said.get("verdict") or "").lower()
        # "refuse": the agent's own data or where sign-ins are kept, however written (the user, 2026-12-05: "可以的")
        verdict = said_verdict if said_verdict in ("allow", "refuse") else "ask"
        answer = (verdict, _clip(str(said.get("why") or ""), 300))
        self._judged[key] = answer
        return answer

    def _run_outside(self, args: Dict[str, Any]) -> Dict[str, Any]:
        """run_outside: a command on this computer - never what is never
        done; judged, and refused when it needs the user's approval. A run carrying out a plan
        the user approved (`approved_plan`): its commands alone, as written in it."""
        if str(self.plan.get("approved_plan") or "").strip():
            return self._run_approved(args, str(self.plan["approved_plan"]))
        command, shell, cwd, never = self._command_asked(args)
        if never:
            self._denied("run_outside", {"command": command}, never)
            return {"error": f"refused: {never}", "refused": True}
        verdict, why = self._judge(command, cwd)
        if verdict == "refuse":
            self._denied("run_outside", {"command": command}, why)
            return {"error": f"refused: {why} - the agent's own data or where sign-ins are kept, never "
                             "reached here, not even with the user's approval", "refused": True}
        if verdict != "allow":
            self._denied("run_outside", {"command": command}, why)
            return {"error": f"refused - it needs the user's approval: {why}. Find another "
                             "way to do it; only when you have tried other ways, ask with "
                             "request_approval.", "refused": True}
        from .tools import RUN_MOST_SECONDS, RUN_SECONDS
        timeout = max(5, min(RUN_MOST_SECONDS, int(args.get("timeout") or RUN_SECONDS)))
        said = self._run_on_computer(command, shell, cwd, timeout)
        self._changed("ran outside the sandbox", [], {"command": _clip(command, 200)})
        return said

    def _run_approved(self, args: Dict[str, Any], approved: str) -> Dict[str, Any]:
        """A COMMAND OF THE PLAN THE USER APPROVED (the user, 2026-11-10: "只做计划里写的那几行"): run
        outside the sandbox as the user's account - accounts and all - only when it is written in
        that plan word for word; never where nothing may reach (the agent's own data, sign-ins).
        What it did is kept, by itself, under the work's evidence/."""
        command = str(args.get("command") or "").strip()
        shell = str(args.get("shell") or "").strip().lower() or ("cmd" if os.name == "nt" else "bash")
        cwd = Path(str(args.get("cwd") or self.folder))
        if not command or "\x00" in command:
            return {"error": "say the command to run", "refused": True}
        if not cwd.is_dir():
            return {"error": f"not a folder: {cwd}", "refused": True}
        if not in_plan(command, approved):
            self._denied("run_outside", {"command": command}, "not in the approved plan")
            return {"error": "refused: it is not in the plan the user approved - only its commands "
                             "run, word for word as written there. Say in your report what else "
                             "would be needed, and why.", "refused": True}
        from .unconfined import names_kept_place
        places = self._unconfined_places()
        never = names_kept_place(command, places) or names_kept_place(str(cwd), places)
        if never:
            self._denied("run_outside", {"command": command}, never)
            return {"error": f"refused: {never} - not even in an approved plan", "refused": True}
        from .tools import RUN_MOST_SECONDS, RUN_SECONDS
        timeout = max(5, min(RUN_MOST_SECONDS, int(args.get("timeout") or RUN_SECONDS)))
        said = self._run_on_computer(command, shell, cwd, timeout)
        kept = self._evidence(command, shell, cwd, said)
        self._changed("ran outside the sandbox, as approved", [], {"command": _clip(command, 200)})
        return dict(said, approved=True, evidence=kept)

    def _evidence(self, command: str, shell: str, cwd: Path, said: Dict[str, Any]) -> str:
        """WHAT WAS DONE, KEPT (the user, 2026-11-10: "做好之后把做好的evidence存好"): the command, where
        and when it ran, how it ended and what it printed - a file of its own under evidence/."""
        folder = Path(self.folder) / EVIDENCE_DIR
        try:
            folder.mkdir(parents=True, exist_ok=True)
            n = len(list(folder.glob("*.txt"))) + 1
            path = folder / f"{n:02d}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.txt"
            lines = [f"when: {_now()}", f"where: {cwd}", f"shell: {shell}", f"command: {command}",
                     f"ended: {'ok' if said.get('ok') else 'failed'} (exit {said.get('returncode')})",
                     "", "printed:", str(said.get("stdout") or said.get("output") or "")[:40000]]
            if said.get("stderr"):
                lines += ["", "errors:", str(said.get("stderr"))[:20000]]
            path.write_text("\n".join(lines), encoding="utf-8")
            return str(path)
        except OSError:
            log.warning("the evidence of %s could not be kept", _clip(command, 80), exc_info=True)
            return ""

    def _request_approval(self, args: Dict[str, Any]) -> Dict[str, Any]:
        """request_approval: ONE exact command, asked of the user - only
        after the run has seen something refused, and the model has tried
        other ways; never what is never done. Approved, run once.
        ON A CARD OF ITS OWN (the user, 2026-12-10: "把卡存进数据库，重启后还是同一张。你点了就跑一次，结果交回给 work"): kept in
        the database (common/action_requests.py `request_outside`), run by the application at the click (app.py), what
        came of it read here - a restart between loses nothing: the same card is waited for again, by its id or by
        the same command; another command while one waits is told of it. Only a run with no cards (a debugger way's)
        asks as before, in its own memory."""
        from .unconfined import TRIED_AT_LEAST
        tools = getattr(self, "tools", None)
        store = getattr(tools, "action_requests", None)
        ident = str(args.get("id") or "").strip()
        if ident:
            row = store.get(ident) if store is not None else None
            if row is None or row.get("kind") != "outside" or row.get("run") != self.id:
                return {"error": f"no command of this work waits under {ident}"}
            return self._on_its_card(row)
        command, shell, cwd, never = self._command_asked(args)
        judged = self._judged.get(f"{cwd}\n{command}") or ("", "")
        if not never and judged[0] == "refuse":
            never = judged[1] or "it reaches the agent's own data or where sign-ins are kept"
        if never:
            return {"error": f"refused: {never} - not even with the user's approval",
                    "refused": True}
        instead = str(args.get("instead_of") or "").strip()
        if store is not None:
            if len(command) > OUTSIDE_SHOWN_MOST or len(str(cwd)) > 300:
                return {"error": f"too long to show the user whole (at most {OUTSIDE_SHOWN_MOST} characters; its folder's "
                                 "path 300) - make it shorter"}
            mine = [one for one in store.of_run(self.id) if one.get("kind") == "outside"]
            same = store.outside_print(self.id, command, shell, str(cwd))
            for one in reversed(mine):
                if one["fingerprint"] == same and (one["status"] in ("pending", "approved") or (
                        one["status"] in ("used", "declined") and not one["asks"].get("heard")
                        and not one["asks"].get("told"))):
                    return self._on_its_card(one)
            waiting = [one for one in mine if one["status"] == "pending" and one["id"] not in self._answers]
            if instead and instead not in [one["id"] for one in waiting]:
                return {"error": f"instead_of: no command of this work waits under {instead}"}
            if [one for one in waiting if one["id"] != instead]:
                return {"error": "a card of yours still waits for the user - one at a time: wait for it (id alone), or, "
                                 "this command in its place, ask with instead_of",
                        "waiting": [{"id": one["id"], "command": str(one["asks"].get("shows") or "")[:600]}
                                    for one in waiting]}
        why = str(args.get("why") or "").strip()
        tried = [str(one).strip() for one in (args.get("tried") or []) if str(one).strip()]
        tried = list(dict.fromkeys(one for one in tried if len(one) >= 10))
        refused_since = int(self.plan.get("denials_made") or 0) - int(
            self.plan.get("denials_at_ask") or 0)
        # WHAT IS ASKED FIRST (UNCONFINED_RULES; the user, 2026-12-08): a device moved, software installed, something
        # deleted - asked straight away, nothing refused or tried before.
        acts = str(args.get("acts") or "").strip()
        if acts:
            refused_since, tried = max(refused_since, 1), tried + [f"asked first: {acts}"] * TRIED_AT_LEAST
        if instead:                                  # the one it takes the place of was refused before it was asked
            refused_since = max(refused_since, 1)
        if refused_since < 1:
            return {"error": "nothing has been refused since you last asked - try it first "
                             "(run_outside, or your own tools): ask only for what was refused"}
        if len(tried) < TRIED_AT_LEAST:
            return {"error": f"say at least {TRIED_AT_LEAST} other ways you tried (tried), "
                             "and why each could not do it - and try them first if you have "
                             "not"}
        if not why:
            return {"error": "say why it is needed (why)"}
        self.plan["denials_at_ask"] = int(self.plan.get("denials_made") or 0)
        if store is not None:
            if instead:
                store.withdraw(instead, "asked again with another command", run=self.id)
            asked = getattr(tools, "asked_for", None) or {}
            return self._on_its_card(store.request_outside(
                command, shell, str(cwd), why, acts=_clip(acts, 200), tried=None if acts else tried, run=self.id,
                project=str(asked.get("project") or ""), project_title=str(asked.get("title") or "")))
        request = {"id": f"act_{uuid.uuid4().hex[:10]}", "kind": "action",
                   "command": command[:4000], "shell": shell, "cwd": str(cwd),
                   "why": why[:600], "tried": [] if acts else [_clip(one, 300) for one in tried[:6]],
                   **({"acts": _clip(acts, 200)} if acts else {}),
                   "asked_at": _now(), "status": PENDING,
                   "what": (_clip(acts, 60) + ": " if acts else "run outside the sandbox: ") + _clip(command, 80)}
        self.plan.setdefault("approvals", []).append(request)
        self._note("asked to approve a command", command=_clip(command, 300),
                   why=_clip(why, 300), request=request["id"])
        self._event("worker", "permission", f"asks you to approve: {_clip(command, 120)}",
                    request=request["id"])
        self._wait_for(request)
        self._hold("before the approved command")
        if request["status"] == APPROVED and (self.stop_now or self.stopping):
            request.update(status=UNANSWERED, note="the run was stopped before it ran")
        if request["status"] != APPROVED:
            note = f" ({request['note']})" if request.get("note") else ""
            return {"approved": False,
                    "message": f"The user did not approve it{note}. Do not ask for it again: "
                               "do the work another way, or say in your answer what the user "
                               "must do themselves."}
        from .tools import RUN_MOST_SECONDS
        said = self._run_on_computer(command, shell, cwd, RUN_MOST_SECONDS)
        request.update(status="done" if said.get("ok") else FAILED, done_at=_now(),
                       returncode=said.get("returncode"))
        self._changed("ran outside the sandbox, approved", [],
                      {"command": _clip(command, 200)})
        return dict(said, approved=True)

    def _on_its_card(self, row: Dict[str, Any]) -> Dict[str, Any]:
        """A COMMAND'S CARD WAITED FOR, with no end but the user's answer or the run's own: the application runs it at
        their click, and what came of it is given here. The run's plan keeps a line of it, for its session."""
        from .tools import ACTION_LOOK_SECONDS, RUN_MOST_SECONDS, outside_unfinished
        store, asks = self.tools.action_requests, row.get("asks") or {}
        kept = self.plan.setdefault("approvals", [])
        request = next((one for one in kept if one.get("id") == row["id"]), None)
        if request is None:
            request = {"id": row["id"], "card": True, "kind": "action"}
            kept.append(request)
        request.update(command=str(asks.get("shows") or ""), shell=asks.get("shell", ""), cwd=asks.get("cwd", ""),
                       why=row["why"], tried=list(asks.get("tried") or []), asked_at=row["created_at"],
                       status=PENDING, note="", what=row["what"])
        self._note("asked to approve a command", command=_clip(request["command"], 300), why=_clip(row["why"], 300),
                   request=row["id"])
        self._event("worker", "permission", f"asks you to approve: {_clip(request['command'], 120)}", request=row["id"])
        row = self._await_action(row["id"], float("inf")) or row
        ends = time.monotonic() + RUN_MOST_SECONDS + 60
        while outside_unfinished(row) and time.monotonic() < ends and not (self.stop_now or self.stopping):
            time.sleep(ACTION_LOOK_SECONDS)
            row = store.get(row["id"]) or row
        result = (row.get("asks") or {}).get("result") or {}
        request.update(status={"pending": ON_ITS_CARD, "approved": APPROVED, "declined": DENIED, "used":
                               ("done" if result.get("ok") else FAILED) if result else APPROVED}.get(row["status"], UNANSWERED),
                       answered_at=row.get("answered_at") or "", returncode=result.get("returncode"),
                       note="" if row["status"] in ("used", "pending") else str(row.get("note") or ""))
        if row["status"] == "used":
            self._changed("ran outside the sandbox, approved", [], {"command": _clip(request["command"], 200)})
        return self.tools._action_said(row)

    def _helper_tools(self, parent: WorkTools, kind: str, who: str,
                      halted: Dict[str, bool]) -> WorkTools:
        """A helper's tools: the parent's - its sandbox, the files it may not
        write, what it may search, its packages, the addresses it knows, the
        tests that ran - with a place of its own among the tools, its own
        jobs, and no helper of its own."""
        tools = WorkTools(parent.runtime,
                          log=lambda name, said: self._tool_used(name, said, who=who),
                          changed=parent.changed,
                          install=parent.install if kind == "worker" else None)
        for name in ("packages_dir", "locked", "guard", "test_runs", "python_runs", "records_db",
                     "learned", "runs_code", "only", "searcher"):
            setattr(tools, name, getattr(parent, name))
        tools.stopped = lambda: parent.stopped() or halted["halt"]
        tools.halted = lambda: halted["halt"]
        # Without the sandbox, a worker's helper as the worker: its own tools
        # opened, run_outside and asking the user (`_unconfined_for`).
        tools.parent_tools = parent
        tools.refs = parent.refs      # one number for one result across the run
        tools.outside = parent.outside
        tools.approve = parent.approve
        tools.label = f"{who}, of {parent.label or 'an agent'}"
        return tools

    def _has_browser(self) -> bool:
        """Whether this run's code may start the testing browser."""
        try:
            return getattr(self.runtime, "browser", lambda: None)() is not None
        except Exception:
            return False

    def _description(self) -> str:
        """A project of the Experience debugger's own description, given when it was made. (The user's description
        of a project they made of their folders is not read any more - nothing wrote one once those projects went:
        the user, 2026-12-15: "删掉吧，work 运行也别读这个了".)"""
        if self.debug:
            return str(self.unit.get("description") or "").strip()
        return ""

    def _description_text(self) -> str:
        """THE USER'S DESCRIPTION, VERBATIM - in every context the agent is given."""
        described = self._description()
        if " ".join(described.split()) == " ".join(str(self.instruction or "").split()):
            return ""                  # the instruction, said once after it
        return f"The user's description of this project: {described}" if described else ""

    # -- the loop ------------------------------------------------------------------------------
    def _run(self) -> None:
        try:
            # Each session begins by saying what it runs with.
            self._say_spec()
            # One model on its own - and then the same end as any run:
            # the session's use, and the version it ends with.
            # (The thorough way - a contract drafted and reviewed, a builder's rounds each reviewed, a final review and
            # the results deck - went, 2026-12-16: "thorough 可以都删掉".)
            self._wrap_up_alone(self._alone())
        except ModelShut as exc:
            # Not a failure of the work: it can be continued once the model
            # answers again.
            self.status = NOT_FINISHED
            self.stop_reason = self.stop_reason or "the model needs you"
            self._note("ended", status=self.status, reason=f"{self.stop_reason} - {exc}")
        except Exception as exc:          # pragma: no cover - reported
            if self.stop_now:
                # The call the user stopped at once, ended: their stop, not
                # a failure (measured 2026-10-26: it showed as failed, and
                # could not be continued).
                self.status = STOPPED_AT_ONCE
                self.stop_reason = self.stop_reason or "stopped"
                self._note("ended", status=self.status, reason=self.stop_reason)
            else:
                log.exception("a work run failed")
                self.status = "failed"
                self._note("failed", error=str(exc)[:800])
        finally:
            self.ended_at = _now()
            self.activity = ""
            session = self.plan["sessions"][-1]
            session.update(ended=self.ended_at, used=self.used,
                           ended_because=self.stop_reason or self.status,
                           minutes=round(self._minutes(), 1),
                           paused_minutes=round(self._paused_seconds() / 60, 1))
            total = self.plan.setdefault("total", {})
            for name in ("calls", "tokens_in", "tokens_out"):
                total[name] = sum(int((one.get("used") or {}).get(name, 0))
                                  for one in self.plan["sessions"])
            self.owner.save(self)
            # ITS JOBS end with it: nothing a run started outlives its session.
            try:
                self.tools.stop_jobs()
            except Exception:        # pragma: no cover - each ends at its time
                log.debug("could not stop the jobs of %s", self.id, exc_info=True)
            # THE WORK'S SESSION OUTLIVES THE RUN (live_turns.py; the user, 2026-11-30: one session a work): not ended
            # here - its next run resumes it by its record.
            # KEY POINT: the session ended - finished, paused, stopped.
            self._end_version()
            for name in ("calls", "tokens_in", "tokens_out"):
                total[name] = sum(int((one.get("used") or {}).get(name, 0))
                                  for one in self.plan["sessions"])
            self.owner.save(self)
            # THE END OF THE SESSION, as the user is told of it when they
            # asked to be: a sound - once, now, never for a call or a round.
            self._ring()

    def _ring(self) -> None:
        """The sound this session ends with, if the user asked for one: of
        how it ended - finished, failed, or stopped otherwise (a limit, the
        user, a stall). Played by the application, once; a player that
        fails is noted, never the run's failure."""
        if not self.sound or self._rung:
            return
        self._rung = True
        outcome = (SOUND_DONE if self.status == DONE
                   else SOUND_FAILED if self.status == "failed" else SOUND_STOPPED)
        try:
            self.owner.play_sound(outcome)
        except Exception:        # pragma: no cover - a sound, not the work
            log.debug("could not play the sound %s ended with", self.id, exc_info=True)

    # -- one model on its own: the Experience debugger's first way -------------------------------
    def _alone_brief(self) -> str:
        """What the single model is given: the task as the user gave it -
        its name, their description and their instruction, the same words
        the other two ways start from - their words since, where it may
        write, and, continued, what it reported last."""
        plan = self.plan
        words = [str(one) for one in plan.get("words") or []]
        carried = str(plan.get("carried") or "")
        # Today, as the work agent is told it: not told, it ran code to
        # learn the date.
        parts = [today_line(), f"THE TASK: {self.unit.get('name', '')}",
                 self._description_text(),
                 f"\nWHAT THE USER ASKED: {self.instruction or 'carry the work forward'}"]
        if words:
            parts.append("\nTHE USER'S WORDS SINCE (verbatim - where anything above "
                         "says otherwise, these stand):\n"
                         + "\n".join(f"  <<<\n{one}\n  >>>" for one in words))
        if carried:
            parts.append("\nWHAT YOU ARE CARRIED ON WITH NOW:\n" + carried)
        learned = self._quick_learned()
        if learned:
            parts.append("\n" + learned)
        parts.append("\nYOU MAY WRITE IN: " + str(self.folder))
        if self._judged_work() and "judge_reference" in self.tools.extra and not plan.get("work_stage"):
            # THE REFERENCE STEP (agent/work_stage/references.py): a session's opening says its rule; work from the chat
            # is told it here.
            from ..work_stage import references as _refs
            parts.append("\n" + _refs.SESSION_RULE)
        # WHAT THE USER CHANGED of what it handed over: gone on from (handed.py).
        changed = handed.users_version(list(plan.get("handed") or []))
        if changed:
            parts.append("\n" + changed)
        if self.resumed and plan.get("last_report"):
            parts.append("\n" + ALONE_RESUMED.format(
                folder=str(self.folder), last=str(plan.get("last_report"))[:12000],
                next=f"WHAT YOU SAID YOU WOULD DO NEXT: {plan['next']}"
                if plan.get("next") else ""))
        # WHAT IT HANDED OVER ALREADY - in every brief, so a run carried on (a restart, the scheduler, the user's
        # answer) never hands the same again as new (the user, 2026-11-30: "每次Pick up的时候都要说明之前的完成的卡的内容，
        # 告诉他之前做过了就append或者不做" - "改").
        made = handed_so_far(list(plan.get("handed") or []))
        if made:
            parts.append("\n" + made)
        # WHAT IT ASKED THE USER AND STILL WAITS FOR - in every brief: at the start, continued, started again when its
        # conversation grew too long, handed over (the user, 2026-11-24: a session asked the same thing three times).
        asked = asked_open_text(getattr(self, "tools", None))
        if asked:
            parts.append("\n" + asked)
        return "\n".join(filter(None, parts))

    def _asked_open_text(self) -> str:
        return asked_open_text(getattr(self, "tools", None))

    # -- paused for the user's answer (the user, 2026-11-24: "可以") ---------------------------------------------------
    def _progress_mark(self) -> tuple:
        """Where what moves the work stands now (PROGRESS_TOOLS): files written, tools that changed something, the
        to-dos waited for, what was handed over."""
        waits = frozenset(str((one or {}).get("todo") or "") for one in self.plan.get("stage_waits") or []
                          if isinstance(one, dict))
        return (int(getattr(self, "_writes_made", 0) or 0), int(getattr(self, "_progress_marks", 0) or 0), waits,
                len(self.plan.get("handed") or []))

    def _progressed_since(self, mark: tuple) -> bool:
        """Anything moved since `mark` - a file, a change, a question new to the user, a wait new for a to-do (a wait
        set again for the same one is not), something handed over."""
        now = self._progress_mark()
        return now[0] > mark[0] or now[1] > mark[1] or bool(now[2] - mark[2]) or now[3] > mark[3]

    def _open_questions(self) -> List[Dict[str, Any]]:
        """The questions this work still has open with the user (WorkTools.asked_questions) - [] where none can be
        known (a debugger's way, a test)."""
        listing = getattr(self.tools, "asked_questions", None)
        if not callable(listing):
            return []
        try:
            return [one for one in listing() or [] if isinstance(one, dict) and one.get("id")]
        except Exception:
            log.debug("the questions still open could not be read", exc_info=True)
            return []

    def _waits_left(self) -> List[Dict[str, Any]]:
        """WHAT IT STILL WAITS FOR, AS THE WAITS' OWN RECORD SAYS (agent/work_stage/waits.py; the user, 2026-12-10: "决定要不要
        停时，改看公告板"). The run's own list (`stage_waits`) is what it ever set: a thing keeps one run (2026-11-29), and a
        run carried on ended waiting for what had come two days before. Whether one came is the model's to say, kept
        there; here only what is left is read. One the record has not taken yet counts as set."""
        own = [one for one in self.plan.get("stage_waits") or [] if isinstance(one, dict)]
        kept = getattr(getattr(getattr(self.owner, "work_stage", None), "wait_scheduler", None), "waits", None)
        if not own or kept is None:
            return own
        try:
            taken = {str(one.get("key") or "") for one in kept.all()}
            going = {str(one.get("todo") or ""): one for one in kept.active()}
        except Exception:
            log.warning("the waits' record could not be read", exc_info=True)
            return own
        left: Dict[str, Dict[str, Any]] = {}
        for one in own:
            todo = str(one.get("todo") or "")
            if f"{self.id}|{one.get('set_at')}|{one.get('todo')}" not in taken:
                left[todo] = one
            elif todo in going:
                left[todo] = going[todo]
        return list(left.values())

    def _all_waiting(self) -> bool:
        """Every to-do this run was given waits still (none named in its brief: the waits set are all it has)."""
        waited = {str(one.get("todo") or "") for one in self._waits_left()}
        todos = self._session_todos()
        return bool(waited) and (not todos or set(todos) <= waited)

    def _paused_for_wait(self, why: str) -> str:
        """ENDED WAITING ON SOMEONE ELSE (WAITING_OTHERS): no more model calls; its folder, plan and report kept - the wait
        it set wakes its session when what it waits for comes (agent/work_stage/waits.py `arrival`, every minute in code)
        or its day is past."""
        wait = (self._waits_left() or [{}])[-1]
        self.stop_reason = (f"waiting for {_clip(wait.get('for'), 200)}"
                            + (f" from {_clip(wait.get('from'), 80)}" if wait.get("from") else "")
                            + (f" until {wait.get('until')}" if wait.get("until") else "") + f" ({why})")
        self._note("ended waiting on others", waits_for=wait.get("for"), until=wait.get("until"), why=why)
        self._event("run", "waiting", "Ended for now - waiting for " + _clip(wait.get("for"), 160))
        self.owner.save(self)
        return "waiting on others"

    def _paused_for_answer(self, waiting: List[Dict[str, Any]], why: str) -> str:
        """PAUSED FOR THE USER'S ANSWER: no more model calls; the run ends WAITING_ANSWER, its folder, plan and report
        kept - their answer carries it on from here (app.py `_work_question_answered`, `WorkRuns.continue_run`)."""
        asked = waiting[-1]
        self.stop_reason = f"waiting for your answer to: {_clip(asked.get('question'), 200)} ({why})"
        self.plan["waiting_on"] = [str(one["id"]) for one in waiting][:8]
        self._note("paused for the user's answer", questions=self.plan["waiting_on"], why=why)
        self._event("run", "waiting", "Paused - waiting for your answer: " + _clip(md_line(asked.get("question")), 160))
        self.owner.save(self)
        return "waiting for answer"

    def _monitor_brief(self) -> str:
        """What the monitor is told of the work: the task, the user's
        instruction and words, and what was learned of how they work."""
        words = [str(one) for one in self.plan.get("words") or []]
        carried = str(self.plan.get("carried") or "")
        # Nothing the learning read, while `LEARNED_FOR_WORK` is off (the user, 2026-11-24).
        learned = str((self.experience_given("quick") or {}).get("text") or "") if self.finder is not None else ""
        return "\n".join(filter(None, [
            f"THE TASK: {self.unit.get('name', '')}", self._description_text(),
            f"WHAT THE USER ASKED: {_clip(self.instruction or 'carry the work forward', 8000)}",
            ("THE USER'S WORDS SINCE:\n" + "\n".join(f"  - {_clip(one, 1500)}" for one in words))
            if words else "",
            ("IT IS CARRIED ON WITH NOW:\n  " + _clip(carried, 1500)) if carried else "",
            ("WHAT WAS LEARNED OF HOW THEY WORK:\n" + _clip(learned, 6000)) if learned else "",
            f"IT WRITES IN: {self.folder}"]))

    def _monitored(self, text: str) -> str:
        """The next message to the agent, with the monitor's reminders not
        yet given."""
        notes = self.monitor.take() if self.monitor is not None else []
        if not notes:
            return text
        return ("YOUR MONITOR REMINDS YOU:\n" + "\n".join(f"  - {one}" for one in notes)
                + "\n\n" + text)

    def _quick_learned(self) -> str:
        """QUICK: WHAT WAS LEARNED OF THE USER'S WORK, for this job - its
        terms and the model's questions asked once, with no tools, then
        found for them (learning/find.py), as the reviewer's are for a
        contract. Kept with the run, so a run continued is given the same.
        "" for any other way, or where nothing was learned."""
        if self.variant != QUICK or self.finder is None:
            return ""
        kept = self.experience_given("quick")
        if kept and kept.get("text"):
            self._facets = dict(kept.get("facets") or {})
            return str(kept["text"])
        try:
            if not self.finder.anything_learned():
                return ""
            self.activity = "what was learned of how you work, for this job"
            kinds = "\n".join(f'  "{name}" - {words}' for name, words in QUESTION_KINDS.items())
            shown = "\n".join(filter(None, [f"{self.unit.get('name', '')}",
                                             self._description_text(),
                                             self.instruction[:6000]]))
            said = self._ask(ALONE_SYSTEM.split("\n\n", 1)[0], [{
                "role": "user", "content": QUICK_QUESTIONS.format(
                    kinds=kinds, words=self.finder.word_list(), shown=shown)}],
                NoTools(self.tools), writing=False, rounds=1, work=False, who="learned",
                language=in_english("the terms and the questions"))
            questions = [{"q": _clip(one.get("q") or one.get("question"), 400),
                          "kind": str(one.get("kind") or "requirement")}
                         for one in (said.get("questions") or []) if isinstance(one, dict)
                         and str(one.get("q") or one.get("question") or "").strip()][:10]
            self._facets = self.finder.job_facets(said.get("terms"))
            package = self.finder.answer(self.instruction[:3000], self._facets, questions,
                                         ask=self._learned_ask, explain=False)
        except Exception:                      # pragma: no cover - it works without
            log.warning("what was learned could not be found for a quick run", exc_info=True)
            return ""
        self._log_questions("the start", "quick agent", questions,
                            package.get("found") or {})
        text = QUICK_LEARNED.format(
            questions="\n".join(f"  {n}. ({one['kind']}) {one['q']}"
                                for n, one in enumerate(questions, 1)),
            found=package.get("whole", package.get("text", "")))
        self.keep_experience_given("quick", {"text": text, "facets": self._facets,
                                             "found": package.get("found") or {}})
        return text

    def _alone(self) -> str:
        """THE SINGLE MODEL AT WORK: the task, given once, and the model's
        own loop - as many tools as it wants in a turn, then a report of
        where it is; told to go on until it says it is done. No contract,
        no cards, no stages, no reviewer. It stops when it says the whole
        task is done, at a limit (if one was set - by default none is), when
        the user stops it, or after STALLS_TO_STOP turns in a row with no
        tool used and no end said. A version is saved after each turn, so
        it can be rolled back and continued like any run."""
        self.plan["phase"] = "alone"
        if self.resumed:
            self._note("continued", phase="work")
        else:
            # THE WHOLE INSTRUCTION GIVEN TO IT (the user, 2026-11-30: "这里要显示agent到底给了什么instruction") - the
            # line shows its start, opened its whole.
            self._note("instruction", text=self.instruction[:INSTRUCTION_KEPT])
        if self.amend_words:
            # No contract to amend: the words join the task, as said - the user's kept for good, others only till the
            # next carry-on (`split_words`); the to-dos the one before named kept by their ids.
            self._note("branch instruction", text=self.amend_words)
            before = str(self.plan.get("carried") or "")
            if before:
                self.plan["todo_ids"] = list(dict.fromkeys([*[str(one) for one in self.plan.get("todo_ids") or []],
                                                            *_todo_ids(before)]))
            if self.amend_users:
                self.plan["words"] = [*self._users_words(), self.amend_words]
                self.plan["carried"] = ""
            else:
                self.plan["carried"] = self.amend_words
            if self.plan.get("work_stage"):
                # A SESSION CARRIED ON WITH NEW TO-DOS: a hand-over of its own - its references judged afresh
                # (agent/work_stage/references.py).
                from ..work_stage.references import new_hand_over
                new_hand_over(self.plan)
                judge = (self.tools.extra.get("judge_reference") or (None, None))[1]
                if judge is not None:
                    judge.book = self.plan["references"]
                    judge.book.setdefault("verdicts", [])
        self._stage("alone", "Quick: one agent with what was learned of your work, on "
                    "its own judgement - it works until it says it is done"
                    if self.variant == QUICK else
                    "One model on its own: no contract, no reviewer, no "
                    "stages - it works until it says it is done")
        messages: List[Dict[str, Any]] = [{"role": "user", "content": self._alone_brief()}]
        # A WORK FROM THE CHAT WATCHED TOO (the user, 2026-11-30, after a draft told someone to change DNS where it is
        # not kept: "从chat开始的work也要加monitor 和reviewer").
        if self.variant == QUICK and self.monitor is None:
            self.monitor = _Monitor(self)
            # Its reminders go with the agent's next tool result.
            self.tools.notes = self.monitor.take
        try:
            return self._alone_turns(messages)
        finally:
            if self.monitor is not None:
                self.monitor.stop()

    def _alone_turns(self, messages: List[Dict[str, Any]]) -> str:
        quiet = 0
        while True:
            # SAFE POINT: between turns.
            self._hold("between turns")
            if not self._going():
                return "paused"
            number = int(self.plan.get("round") or 0) + 1
            self._stage(f"turn {number}", f"Turn {number}")
            tools_before = self._worker_tools
            mark = self._progress_mark()
            # CAPPED AS A BUILDER CALL IS, by its steps, minutes and what it reads (2026-11-22) - till
            # ALONE_HANDOVERS_MOST, then the last call is let finish.
            handovers = int(self.plan.get("handovers") or 0)
            said = self._ask(self._system(), messages, self.tools, writing=True,
                             rounds=WORK_TOOL_ROUNDS, pause=ALONE_PAUSE,
                             cap=(CALL_MOST_STEPS, CALL_MOST_MINUTES)
                             if handovers < ALONE_HANDOVERS_MOST else None)
            if not said:
                return "paused"
            # WHAT IT USED OF WHAT IT FOUND, added to the run's row turn by turn (common/used_results.py). Its searches
            # are logged by `_ask` as the call ends, used or not (2026-12-15).
            if isinstance(said, dict) and said.get("used"):
                keep_used(getattr(self.owner, "db", None), "work_session", self.tools.refs, said.get("used"),
                          task=self.id, merge=True)
            if (self.plan.get("stage_review") or {}).get("stopped"):
                # STOPPED BY THE SESSION'S REVIEWER at an outside step (agent/work_stage/reviewer.py): its answer is
                # its report; nothing more is done.
                report = str(said.get("report") or "").strip() if isinstance(said, dict) else ""
                if report:
                    self.plan["last_report"] = report[:20000]
                self.owner.save(self)
                return "review stopped"
            note = said.get("handover") if isinstance(said, dict) else None
            if isinstance(note, dict) and not said.get("interrupted") and self._going():
                # HANDED OVER: a fresh call goes on from the brief and the note - not from all that was read.
                measured = dict(getattr(_MEASURED, "last", None) or {})
                self.plan["handovers"] = handovers + 1
                self.plan["handover"] = {"calls": handovers + 1, "note": note}
                self._note("call handed over", call=handovers + 1, steps=measured.get("steps"),
                           context_tokens=measured.get("context_tokens"), read_tokens=measured.get("read_tokens"),
                           minutes=measured.get("minutes"),
                           next=[_clip(str(one), 160) for one in note.get("next") or []][:3])
                self._event("worker", "handover",
                            f"Call {handovers + 1} handed over after {measured.get('steps', '?')} tool steps, "
                            f"about {round((measured.get('read_tokens') or 0) / 1e6, 1)}M tokens read "
                            "- a fresh call goes on from its note",
                            full=json.dumps(note, ensure_ascii=False, indent=1))
                messages[:] = [{"role": "user", "content": self._alone_brief() + "\n\n" + ALONE_HANDED_OVER.format(
                    calls=handovers + 2, note=_plain(json.dumps(note, ensure_ascii=False, indent=1))[:12000])}]
                self.owner.save(self)
                continue
            answer = messages[-1].get("content") if messages[-1].get("role") == "assistant" \
                else ""
            report = str(said.get("report") or "").strip() or str(answer or "").strip()
            used = self._worker_tools - tools_before
            interrupted = bool(said.get("interrupted"))
            # A CUT ANSWER IS NO REPORT (2026-11-07): never taken as done; kept, marked, and the
            # model told in its next turn (`_ask`).
            cut = self._last_cut and not interrupted
            if cut:
                report = (report + " [cut off at the output limit]").strip()
            done = said.get("done") is True and not interrupted and not cut
            # MOVED, OR ONLY LOOKED AGAIN (PROGRESS_TOOLS; the user, 2026-11-24).
            moved = self._progressed_since(mark)
            progress = ("done" if done else "interrupted" if interrupted
                        else "cut off" if cut
                        else "went on" if moved else "looked again only" if used else "no tool used")
            self.plan["round"] = number
            self.plan.setdefault("rounds", []).append({
                "n": number, "card": f"Turn {number}", "objective": _clip(report, 300),
                "progress": progress, "tools": used, "at": _now()})
            self.plan["last_report"] = report[:20000]
            self.plan["next"] = str(said.get("next") or "")[:2000]
            self._event("worker", "milestone", f"Turn {number}: {progress} - "
                        f"{_clip(report, 200)}", full=report)
            self.owner.save(self)
            if self.monitor is not None and not done:
                self.monitor.seen(turn={"report": report, "next": self.plan["next"]})
            if interrupted:
                return "paused"
            if done and self.monitor is not None and self._held_for_monitor < 2:
                # Said done: a reminder the monitor found and has not given
                # yet, given first - at most twice; NOTHING IS WAITED FOR.
                notes = self.monitor.before_done()
                if notes and self._going():
                    self._held_for_monitor += 1
                    messages.append({"role": "user", "content": MONITOR_BEFORE_DONE.format(
                        notes="\n".join(f"  - {one}" for one in notes))})
                    quiet = 0
                    continue
            # NO HAND-OVER HELD FOR A REFERENCE (the user, 2026-12-13: "但是不强制检查"): its rule is in its words only.
            if done:
                if not self._checks_on():
                    return "complete"
                # The same two final checks as every way's: not done until
                # both pass - what they found goes back to it to fix.
                checked, findings = self._final_checks()
                if checked == "passed":
                    if findings and self.plan.get("work_stage") and self._going():
                        self.plan["small_fixes_told"] = True
                        messages.append({"role": "user", "content": SMALL_FIXES.format(findings="\n".join(
                            f"  - {_plain(one.get('say', ''))}{' - ' + one['file'] if one.get('file') else ''}"
                            for one in findings))})
                        quiet = 0
                        continue
                    return "complete"
                if checked == "failed":
                    return "check failed"
                if not self._going():
                    return "paused"
                messages.append({"role": "user", "content": ALONE_CHECKS_FAILED.format(
                    which=("the reviewer: privacy, the user's rules in the mds, and the goal"
                           if self.plan.get("work_stage") else
                           "whether it keeps the user's private information private"
                           if self.variant == QUICK else "its quality, and whether it "
                           "keeps the user's private information private"),
                    findings="\n".join(
                        f"  - ({one.get('severity', '')}) {_plain(one.get('say', ''))}"
                        f"{' - ' + one['file'] if one.get('file') else ''}"
                        for one in findings))})
                quiet = 0
                continue
            # NO SPINNING (the user, 2026-11-24: "可以" - 267 turns re-checking for a file only the user could bring):
            # a turn that only looked again counts as one that did nothing; STALLS_TO_STOP of them in a row, and the run
            # stops - noted in its log. With a question of its own open, it pauses at the first: nothing more is asked
            # of the model until the user answers (`_paused_for_answer`).
            quiet = 0 if moved else quiet + 1
            waiting = self._open_questions()
            if waiting and (not moved or said.get("until_answered") is True):
                self._version("turn", f"Turn {number}: {progress}",
                              message=commit_message(said, re.split(r"(?<=[.!?。])\s", report)[0]
                                                     or f"Turn {number}"),
                              round=number, progress=progress)
                return self._paused_for_answer(waiting, "it said it can do nothing more until answered"
                                               if said.get("until_answered") is True and moved
                                               else "its last turn made no progress")
            # SUSPENDED AT ONCE (the user, 2026-11-26: "如果是认为要等待那就应该挂起等待loop呀"): at the end of the turn that
            # set the wait when every to-do of its own waits; else at the first turn that does not move - never a turn
            # spent looking again for what it waits for.
            if self._waits_left() and (self._all_waiting() or not moved):
                return self._paused_for_wait("every to-do of it waits" if self._all_waiting()
                                             else "nothing more to do but wait")
            if quiet >= STALLS_TO_STOP:
                self.stop_reason = (f"{STALLS_TO_STOP} turns in a row with no progress - nothing written, changed, "
                                    "asked anew or done, only looked again - and the work not said to be done")
                self._note("stopped: no progress", turns=quiet)
                return "stalled"
            # KEY POINT: a turn ended, and the work goes on.
            self._version("turn", f"Turn {number}: {progress}",
                          message=commit_message(said, re.split(r"(?<=[.!?。])\s", report)[0]
                                                 or f"Turn {number}"),
                          round=number, progress=progress)
            if len(json.dumps(messages, ensure_ascii=False, default=str)) > ALONE_CONTEXT_CHARS:
                reports = "\n".join(f"  {one['n']}. {one['objective']}"
                                    for one in self.plan["rounds"][-40:])
                messages[:] = [{"role": "user", "content": self._alone_brief() + "\n\n"
                                + ALONE_RESTARTED.format(reports=reports)
                                + "\n\n" + ALONE_GO_ON}]
            else:
                messages.append({"role": "user", "content": self._monitored(ALONE_GO_ON)})

    def _hand_over_its_report(self) -> None:
        """WORK ENDS WITH SOMETHING TO OPEN (the user, 2026-11-06). Done with nothing handed over
        and no file made, what it found is in its report alone: that is the answer. Files made
        are opened by their folder (`Delegate._made_by`)."""
        made = [one for one in self.plan.get("changed_files") or [] if Path(one).exists()]
        report = str(self.plan.get("last_report") or "").strip()
        if report and not made and not self.plan.get("handed"):
            self.plan["handed"] = handed.kept([], {
                "kind": "answer", "title": _clip(self.unit.get("name") or "Answer", 200),
                "text": report[:handed.LONG], "at": _now()})

    def _wrap_up_alone(self, ended: str) -> None:
        """The single model's end: how it ended, what is next if it is not
        done, and its report - the run's final word, as it wrote it."""
        finished = ended == "complete"
        self.status = {"complete": DONE, "paused": NOT_FINISHED, "stalled": STALLED,
                       "check failed": CHECK_FAILED, "review stopped": STOPPED_BY_REVIEW,
                       "waiting for answer": WAITING_ANSWER,
                       "waiting on others": WAITING_OTHERS}.get(ended, NOT_FINISHED)
        if finished:
            self.plan["phase"] = "done"
            self._hand_over_its_report()
        else:
            self.plan["todo"] = {"open": [], "blocked": [], "interrupted": {},
                                 "next": [one for one in [self.plan.get("next")] if one],
                                 "final_review": []}
        report = str(self.plan.get("last_report") or "")
        # The README of what was made, when anything was - quick work only
        # when it made more than one file: an email needs none. AND ONLY WHEN THIS RUN WROTE SOMETHING (the user,
        # 2026-12-02: "README 只在这次续跑改了文件时才重写。 可以的") - a run carried on that changed nothing leaves it.
        made = [one for one in self.plan.get("changed_files") or [] if Path(one).exists()]
        wrote = int(getattr(self, "_writes_made", 0) or 0) > 0
        due = bool(self.plan.get("readme_due"))
        if (len(made) > 1 and (wrote or due) if self.variant == QUICK else (finished or made)):
            if finished:
                if self._readme(finished) is not None:
                    self.plan["readme_due"] = False
            else:
                self.plan["readme_due"] = True             # only stopped: written once it is finished (see README_MARK)
        total = {k: int((self.plan.get("total") or {}).get(k, 0)) + int(self.used.get(k, 0))
                 for k in ("calls", "tokens_in", "tokens_out")}
        self.final = dict(self.final, done=finished, ended=ended, reason=self.stop_reason,
                          answer=report, rounds=len(self.plan.get("rounds") or []),
                          total=total, report=f"Run {self.id}: {self.status}")
        self._write(f"runs/{self.id}/report.md", "\n".join([
            f"# Report - {self.unit.get('name', '')}", "",
            f"Run {self.id}: {self.status}"
            + (f" ({self.stop_reason})" if self.stop_reason else ""), "",
            f"Asked: {self.instruction}", "",
            f"This session: {self.used['calls']} model calls, "
            f"{self.used['tokens_in'] + self.used['tokens_out']} tokens "
            f"({self.used['tokens_in']} in, {self.used['tokens_out']} out), "
            f"{round(self._minutes(), 1)} minutes", "",
            "## Its report", "", report or "(none)"]
            # A WORK SESSION'S RUN: the references it used and every verdict (agent/work_stage/references.py).
            + (["", "## Its references", ""] + self._references_lines() if self._judged_work() else [])))
        self._note("ended", status=self.status, reason=self.stop_reason)

    def _judged_work(self) -> bool:
        """A run whose hand-over waits for a judged reference: a work session's, or work handed over from the chat."""
        return bool(self.plan.get("work_stage")) or self.plan.get("started_from") == "chat"

    def _references_lines(self) -> List[str]:
        from ..work_stage.references import summary, summary_lines
        return summary_lines(summary(self.plan.get("references")))

    # -- the final checks -------------------------------------------------------------------------
    # (The contract, its core promises and tiers, its amendments, the rounds and their reviews, the full and the final
    # review and the deck went with the thorough way, 2026-12-16: "thorough 可以都删掉".)
    def _at_once(self, asks: List[Callable[[], Any]]) -> List[Any]:
        """THE CHECKS THAT DO NOT DEPEND ON ONE ANOTHER, SIDE BY
        SIDE (the user, 2026-10-28) - each its own context, at most
        CHECKS_SIDE_BY_SIDE at once, one at a time while the computer is busy
        (parallel.machine_busy). Not merged: each is the call it was. What
        each returned, in order; a failure raised once all are back."""
        from .parallel import machine_busy
        if len(asks) <= 1 or machine_busy():
            return [one() for one in asks]
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=min(len(asks), CHECKS_SIDE_BY_SIDE),
                                thread_name_prefix=f"check-{self.id}") as pool:
            futures = [pool.submit(one) for one in asks]
        results: List[Any] = []
        failed: Optional[BaseException] = None
        for future in futures:
            try:
                results.append(future.result())
            except BaseException as exc:       # raised once all are back
                failed = failed or exc
                results.append({})
        if failed is not None:
            raise failed
        return results

    def _environments_note(self) -> str:
        """THE INSTALLED ENVIRONMENTS IN THE WORK'S FOLDER, for a check:
        left out of every file list, and said to be there - each judged as
        to whether it belongs in what the work delivers (environments.py)."""
        from .environments import said
        from .versions import environments_of
        note = said(environments_of(self.folder, self.id))
        return "\n\n" + note if note else ""

    def _resolve(self, path: str) -> Path:
        target = Path(path).expanduser()
        return target if target.is_absolute() else self.folder / target

    def _testing_tools(self) -> WorkTools:
        """The tools of a context that tries the work and changes nothing -
        the tester's and the two final checks': reading, and code run in
        the checks folder alone."""
        if getattr(self, "tester_tools", None) is None:
            self.tester_tools = WorkTools(self._checking_runtime(),
                                          log=lambda name, said: self._tool_used(
                                              name, said, who="reviewer"))
            self.tester_tools.locked = list(self.tools.locked)
            self.tester_tools.runs_code = ("run_python", "run_tests")
            self.tester_tools.label = "the tester"
            self.tester_tools.test_runs = self.tools.test_runs
            self.tester_tools.python_runs = self.tools.python_runs
            # A work session's final reviewer opens the references the work used from the library (find_examples
            # open=<id>) - for their content not copied; no style check of its own (2026-12-13).
            self.tester_tools.examples = getattr(self.tools, "examples", None)
        return self.tester_tools

    def _checks_on(self) -> bool:
        """Whether the two final checks are made: for every run - each way of
        the Work debugger, and the user's own work alike. (Off only where the
        application is driven by its tests with models of their own.) A WORK FROM THE CHAT TOO (the user, 2026-11-30:
        "从chat开始的work也要加monitor 和reviewer")."""
        return bool(getattr(self.owner, "final_checks", True))

    def _chat_task(self) -> bool:
        """A TASK BEGUN FROM THE CHAT (`work_stage.chat`): the user talks to it in its panel; its screen steps and
        reports go to the main chat agent. Watched and reviewed as any work (the user, 2026-11-30: "从chat开始的work也要加
        monitor 和reviewer" - it was "对chat 发起的工作，不需要审核/监督" earlier that day)."""
        stage = self.plan.get("work_stage") if isinstance(self.plan.get("work_stage"), dict) else {}
        return str(stage.get("chat") or "") == "1"

    def _final_checks(self) -> Tuple[str, List[Dict[str, Any]]]:
        """THE TWO FINAL CHECKS, quality and privacy, each by a context of its
        own that never saw how the work was built: "passed" when both pass;
        "fix", with what they found, for a round of fixes; "failed" when one
        still fails after CHECK_FIXES rounds of them - `stop_reason` says
        which, and what it found. A check that could not open the work, or
        said nothing that can be read, has not passed."""
        self._stage("final checks", "The final checks: the quality, and the user's privacy "
                    "- each by a reviewer who never saw how it was built")
        files = [one for one in self.plan.get("changed_files") or [] if Path(one).exists()]
        words = "\n".join([self.instruction or "",
                           *self._words_given()]).strip()
        kept = self.plan.setdefault("final_checks", {})
        fixes = self.plan.setdefault("check_fixes", {})
        findings: List[Dict[str, Any]] = []
        failing: List[str] = []
        # QUICK: the privacy check alone (the user, 2026-10-26) - its quality
        # is the user's to read.
        kinds = ((("privacy", PRIVACY_SYSTEM),) if self.variant == QUICK
                 else (("quality", QUALITY_SYSTEM), ("privacy", PRIVACY_SYSTEM)))
        # A WORK SESSION'S RUN (agent/work_stage/reviewer.py; the user, 2026-11-22): THE REVIEWER - privacy, the
        # user's rules, the goal, with the project's md, work.md and the project's context - in place of the privacy
        # check alone, whose list it carries; three fails and the run stops for the user.
        # A ROUTINE'S RUN TOO (the user, 2026-12-22: "例行工作应该和后台一样是审查") - with work.md for its rules, it having
        # no project.
        session = bool(self.plan.get("work_stage")) or bool(self.plan.get("routine"))
        # NOTHING HANDED OVER, NOTHING CHECKED (the user, 2026-12-22: "没有交卡片就不审查"; "一个交付物都没有时也不查（没有卡片
        # 也不查）"; of a work begun in the chat, "是的"): what reaches the user is what is handed over - none, and neither
        # the reviewer nor the privacy check is asked. A way or a try of the Work debugger is checked all the same.
        if (session or self.variant == QUICK) and not self.plan.get("handed") and not self.debug:
            self._event("reviewer", "verdict", "The final check: nothing handed over - nothing to look at",
                        verdict="passed", problems=0)
            self._note("final check", check="stage" if session else "privacy", passed=True,
                       problems=["nothing handed over - not checked"])
            return "passed", []
        rules = ""
        if session:
            from ..work_stage import reviewer as _reviewer
            kinds = ((_reviewer.KIND, _reviewer.FINAL_SYSTEM),)
            rules = _reviewer.FINAL_RULES.format(rules=self._session_context())
            # THE DELIVERABLES ONLY (the user, 2026-12-02: "审查应该看的就是deliverable和文件要求（task description)吧，工作的
            # 步骤好像不需要") - looked at again only when they changed since it passed, and at most MOST_REVIEWS times a
            # work, across its runs ("跨续跑也设一个总上限").
            files = _deliverables_of(files)
            book = self.plan.setdefault("stage_review", {})
            prints = _prints_of(files, self._handed_text())
            if self.plan.pop("small_fixes_told", None):
                book["passed_prints"] = prints
                self._note("final check", check=_reviewer.KIND, passed=True,
                           problems=["its small things fixed - not reviewed again"])
                return "passed", []
            if prints and prints == book.get("passed_prints"):
                self._event("reviewer", "verdict", "The reviewer: passed before, and the deliverables are unchanged "
                            "since - not looked at again", verdict="passed", problems=0)
                return "passed", []
            if int(book.get("reviews") or 0) >= _reviewer.MOST_REVIEWS:
                self.stop_reason = (f"the reviewer has looked at this work {int(book.get('reviews') or 0)} times across "
                                    "its runs - what it made goes to the user as it is, not reviewed again")
                _reviewer.final_stopped(book, int(book.get("reviews") or 0), [{"say": self.stop_reason}])
                self._note("final check", check=_reviewer.KIND, passed=False, problems=[self.stop_reason])
                return "failed", []
        if not self._going(work=False):
            return "fix", []
        own = self._own_plans_text()

        environments = self._environments_note()

        def check(kind: str, system: str) -> Callable[[], Dict[str, Any]]:
            # SIDE BY SIDE (the user, 2026-10-28): neither waits for the other.
            beside = ("\n\n" + BESIDE.format(folder=self.checks_folder / f"final-{kind}")
                      if len(kinds) > 1 else "")
            return lambda: self._ask(
                system.replace("{checks}", str(self.checks_folder)) + "\n\n" + zone_rule()
                + native_rule(),
                [{"role": "user", "content": CHECK_ASK.format(
                    words=words or "(carry the work forward)",
                    goal=words or "(as the user asked)",
                    files=("\n".join(f"  {one}" for one in files[:200]) or "  (no files)")
                    + environments
                    + ("\n\n" + self._handed_text() if self._handed_text() else ""))
                    + (OWN_PLAN_CHECK.format(plan=own) if kind in ("privacy", "stage") and own else "")
                    + (rules if kind == "stage" else "")
                    + beside}],
                self._testing_tools(), writing=False, work=False, who=kind)
        if session:
            book["reviews"] = int(book.get("reviews") or 0) + 1
        answers = self._at_once([check(kind, system) for kind, system in kinds])
        small: List[Dict[str, Any]] = []
        for (kind, system), said in zip(kinds, answers):
            said = said if isinstance(said, dict) else {}
            problems = [one for one in said.get("problems") or [] if isinstance(one, dict)]
            checked = [str(one) for one in said.get("checked") or [] if str(one).strip()]
            serious = [one for one in problems
                       if str(one.get("severity") or "").lower() in ("high", "medium")]
            passed = said.get("passed") is True and bool(checked) and not serious
            if not passed and not serious:
                serious = [{"say": (f"the {CHECK_LABELS[kind]} could not be made: "
                                    + ("nothing it could read came back" if not said
                                       else "it could not open or try the work"
                                       if not checked else "it did not pass the work")),
                            "severity": "high"}]
            kept[kind] = {"passed": passed, "checked": checked[:20], "problems": problems[:20],
                          "round": int(self.plan.get("round") or 0), "at": _now()}
            label = CHECK_LABELS[kind]
            self._event("reviewer", "verdict", f"The {label}: " + (
                "passed" if passed else f"not passed - {_clip(serious[0].get('say'), 160)}"),
                verdict="passed" if passed else "not passed", problems=len(serious))
            self._note("final check", check=kind, passed=passed,
                       problems=[one.get("say") for one in serious][:6])
            # THE SMALL THINGS (a session's): sent back with what must change, or, passed, to be fixed once.
            lows = [one for one in problems if one not in serious] if session else []
            if not passed:
                failing.append(kind)
                findings += [dict(one, say=f"[{label}] {one.get('say', '')}", by=kind)
                             for one in serious + lows]
            else:
                small += [dict(one, say=f"[{label}] {one.get('say', '')}", by=kind) for one in lows]
        if session:
            # A REFERENCE'S CONTENT COPIED INTO THE WORK - found by the code itself, beside the reviewer's look (agent/
            # work_stage/references.py; the user, 2026-11-23: "学习style, 方式什么的，不要学content"): a "high" problem
            # of the reviewer's checkpoint.
            from ..work_stage import references as _refs
            try:
                copies = _refs.copied(files, _refs.reference_texts(_refs.used(self.plan.get("references")),
                                                                   getattr(self.tools, "examples", None)))
            except Exception:
                log.debug("the work could not be compared with its references", exc_info=True)
                copies = []
            if copies:
                label = CHECK_LABELS[_reviewer.KIND]
                findings += [dict(one, say=f"[{label}] {one['say']}", by=_reviewer.KIND) for one in copies]
                if _reviewer.KIND not in failing:
                    failing.append(_reviewer.KIND)
                kept.setdefault(_reviewer.KIND, {})["passed"] = False
                kept[_reviewer.KIND].setdefault("problems", []).extend(copies)
                self._note("final check", check="references", passed=False,
                           problems=[one["say"] for one in copies][:6])
        if not failing:
            if session:
                book["passed_prints"] = prints
                return "passed", small
            return "passed", []
        # The session's reviewer: MOST_FAILS fails at this checkpoint - the first and the fixes after it - stop it.
        most = {"stage": (_reviewer.MOST_FAILS - 1) if session else CHECK_FIXES}
        spent = [kind for kind in failing if int(fixes.get(kind) or 0) >= most.get(kind, CHECK_FIXES)]
        if session and "stage" in failing:
            book = self.plan.setdefault("stage_review", {})
            final = book.setdefault("final", {"fails": 0, "reasons": []})
            final["fails"] = int(final.get("fails") or 0) + 1
            final["reasons"] = (list(final.get("reasons") or []) + [
                _clip(one.get("say"), 600) for one in findings if one.get("by") == "stage"])[-12:]
            if "stage" in spent:
                _reviewer.final_stopped(book, final["fails"], [
                    {"say": one} for one in final["reasons"]],
                    last=[one for one in findings if one.get("by") == "stage"])
        if spent:
            self.stop_reason = "; ".join(
                f"the {CHECK_LABELS[kind]} did not pass after {CHECK_FIXES} rounds of fixes"
                f" - {_clip(next(one['say'] for one in findings if one['by'] == kind), 200)}"
                for kind in spent)
            return "failed", findings
        for kind in failing:
            fixes[kind] = int(fixes.get(kind) or 0) + 1
        return "fix", findings

    # -- the wrap-up ----------------------------------------------------------------------------
    def _readme(self, finished: bool) -> Optional[str]:
        """THE DELIVERABLE'S README, in the work's folder: what was made,
        where, how to check it and how to use it. Not over a README of the
        user's: beside it, then. The relative path written, or None. Told
        what was asked, its report and the files it changed."""
        if not self._going(work=False):
            return None
        self._stage("readme", "The README of what was made: how to check it and use it")
        # IN THE WORK'S OWN SESSION, AS ANY OTHER TURN (the user, 2026-12-02: "我觉得README就和其它的一样好了，不用单独操作"):
        # the same instructions, the same tools and words as the work's - a call made otherwise was a session of its
        # own, the work's ended for it and its record lost (none of 24 resumed, 2026-12-01/02); and where its process
        # has heard the work, nothing of it told again.
        live = getattr(self, "_live", None)
        in_session = live is not None and live.has_heard()
        brief = "THE WORK IS AT ITS END FOR NOW." if in_session else (
                "\n".join([f"WHAT WAS ASKED: {self.instruction}",
                            f"ITS REPORT: {self.plan.get('last_report') or '(none)'}",
                            "FILES IT CHANGED:",
                            *[f"  - {one}" for one in (self.plan.get("changed_files") or [])[:60]]]))
        messages = [{"role": "user", "content": brief + "\n\n" + README_PROMPT.format(
            unfinished="" if finished else (
                "\nTHE WORK IS NOT FINISHED: say what exists so far, and what is left."))}]
        try:
            said = self._ask(self._system(), messages, self.tools, writing=True, work=False,
                             language=WORK_LANGUAGE)
        except Exception:        # pragma: no cover - the report is there anyway
            log.warning("the README of %s could not be written", self.id, exc_info=True)
            return None
        text = str((said or {}).get("readme") or "").strip()
        if not text:
            return None
        name = "README.md"
        try:
            there = self.runtime.read_text(name)
        except Exception:
            there = None
        if there is not None and not str(there).startswith(README_MARK):
            name = "README-deliverable.md"
        self._write(name, README_MARK + "\n\n" + text + "\n")
        self.final = dict(self.final, readme=name)
        self._event("run", "readme", f"Wrote {name}: what was made, where, how to check "
                    "it and how to use it")
        return name

    def _write(self, relative: str, text: str) -> None:
        try:
            self.runtime.write_text(relative, text)
        except Exception:        # pragma: no cover - the record is in the plan
            log.debug("could not write %s", relative, exc_info=True)

    # -- what it hands over -------------------------------------------------------------------
    def _a_whole_project(self) -> bool:
        """Whether this work is a whole project handed over as one (delegate.py)."""
        try:
            for row in self.owner.db.query("SELECT options FROM work_drafts WHERE unit_id = ? AND "
                                           "source = 'project'", (str(self.unit.get("id") or ""),)):
                if (json.loads(row["options"] or "{}") or {}).get("whole"):
                    return True
        except Exception:                        # told as any work, then
            log.debug("whether it is a whole project could not be read", exc_info=True)
        return False

    def _hand_over(self, item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """A result handed to the user (handed.py): kept - in place of the
        one of the same kind and title - and said in the live session.
        ONE WAY OF ONE THING (the user, 2026-11-01): at most WAYS_MOST ways
        of it; each READY when handed over - opened by the user while the
        next is made, so kept at once and never changed once they changed it."""
        if item.get("kind") == "guide":
            # THE WHOLE PROJECT'S GUIDE: one, in its plan - not among what it made.
            self.plan["guide"] = dict(item, at=_now())
            self._event("worker", "milestone",
                        f"Handed to you: the guide to the whole - {_clip(item.get('title'), 160)}")
            try:
                self.owner.save(self)
            except Exception:                            # pragma: no cover - saved at the end
                log.debug("the guide was not saved at once", exc_info=True)
            return None
        items = list(self.plan.get("handed") or [])
        same = [one for one in items if (one.get("kind"), one.get("title"))
                == (item.get("kind"), item.get("title"))]
        if same and same[0].get("edited_at"):
            return {"error": "the user has changed this one - leave it, or hand over "
                             "another under a title of its own"}
        if item.get("choice"):
            ways = {(one.get("kind"), one.get("title")) for one in items
                    if one.get("choice") == item["choice"]}
            ways.discard((item.get("kind"), item.get("title")))
            if len(ways) >= handed.WAYS_MOST:
                return {"error": f"at most {handed.WAYS_MOST} ways of one thing - this one "
                                 "has them: hand one of them over again to change it"}
            # CHECKED AS SOON AS IT IS DONE (the user, 2026-11-01: "隐私检查
            # 什么的是每个方案做好就检查"): the final checks, on this way
            # alone, before it opens - not at the end, when it may be sent.
            passed, findings = self._way_checks(item)
            item = dict(item, ready=passed, way_checked=passed)
            if not passed:
                self.plan["handed"] = handed.kept(items, dict(item, at=_now()))
                self._event("worker", "milestone",
                            f"Handed to you, not yet to open: {item['kind']} - "
                            f"{_clip(item.get('title'), 160)} ({item.get('way')})")
                return {"error": "kept, but not opened for the user yet - the checks of this "
                                 "way found:\n" + "\n".join(f"  - {one}" for one in findings)
                                 + "\nFix it and hand this way over again."}
        self.plan["handed"] = handed.kept(items, dict(item, at=_now()))
        self._event("worker", "milestone",
                    f"Handed to you: {item['kind']} - {_clip(item.get('title'), 160)}"
                    + (f" ({item['way']})" if item.get("way") else ""))
        # A DELIVERABLE CHANGED, TOLD TO THE MAIN AGENT (the user, 2026-11-30: the email was fixed in its instructions, and
        # the main agent, not knowing, fixed the copy in Gmail apart - "When a work changes a deliverable, report it to
        # the main agent ... 就可以了"): a work from the chat, one of the same kind and title handed again, its words
        # changed - what it says now.
        if same and handed.shown(same[0]) != handed.shown(item):
            reporting = getattr(self.owner, "report_to_chat", None)
            if callable(reporting) and self._chat_task():
                try:
                    reporting({"run": self.id, "updated": {"kind": item.get("kind"), "title": item.get("title")},
                               "report": f"DELIVERABLE CHANGED - {item.get('kind')} \u201c{item.get('title')}\u201d now "
                                         f"reads (in its instructions panel):\n{handed.shown(item)[:3000]}"})
                except Exception:
                    log.debug("a deliverable's change could not be told to the main agent", exc_info=True)
        if item.get("ready"):
            try:
                self.owner.save(self)                    # to open while the next is made
            except Exception:                            # pragma: no cover - saved at the end
                log.debug("a way handed over was not saved at once", exc_info=True)
        return None

    def _way_checks(self, item: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """THE FINAL CHECKS ON ONE WAY, as soon as it is handed over (the
        user, 2026-11-01): the user may open it, and send it, while the next
        is made - so it is checked before, as the run's end checks it: the
        privacy check, and the quality check but for a quick run, each by a
        context that never saw how it was made. (True, []) when each passes;
        else False and what they found. Not made where the checks are off."""
        if not self._checks_on():
            return True, []
        # A WORK SESSION'S: REVIEWED ONCE, AT ITS END (`_final_checks`; the user, 2026-11-30) - not each way as it is
        # handed over.
        if self.plan.get("work_stage"):
            return True, []
        if not self._going(work=False):
            return False, ["the run is stopping - it opens once the run is done"]
        label = f"{item.get('title') or item.get('kind')} ({item.get('way')})"
        # Said, not a stage of its own: the round it is made in goes on.
        self._event("reviewer", "stage", f"Checking one way before it opens: {_clip(label, 120)}")
        words = "\n".join([self.instruction or "",
                           *self._words_given()]).strip()
        kinds = ((("privacy", PRIVACY_SYSTEM),) if self.variant == QUICK
                 else (("quality", QUALITY_SYSTEM), ("privacy", PRIVACY_SYSTEM)))
        work = ("  (no files: only this one way, handed over now)\n\n" + WAY_CHECKED
                + handed.shown(item)[:12000])
        if self.plan.get("work_stage"):
            # A WORK SESSION'S RUN: its reviewer, with the user's rules (agent/work_stage/reviewer.py).
            from ..work_stage import reviewer as _reviewer
            kinds = ((_reviewer.KIND, _reviewer.FINAL_SYSTEM),)
            work += _reviewer.FINAL_RULES.format(rules=self._session_context())

        def check(kind: str, system: str) -> Callable[[], Dict[str, Any]]:
            beside = ("\n\n" + BESIDE.format(folder=self.checks_folder / f"way-{kind}")
                      if len(kinds) > 1 else "")
            return lambda: self._ask(
                system.replace("{checks}", str(self.checks_folder)) + "\n\n" + zone_rule()
                + native_rule(),
                [{"role": "user", "content": CHECK_ASK.format(
                    words=words or "(carry the work forward)",
                    goal=words or "(as the user asked)", files=work) + beside}],
                self._testing_tools(), writing=False, work=False, who=kind)
        found: List[str] = []
        for (kind, _system), said in zip(kinds, self._at_once(
                [check(kind, system) for kind, system in kinds])):
            said = said if isinstance(said, dict) else {}
            serious = [one for one in said.get("problems") or [] if isinstance(one, dict)
                       and str(one.get("severity") or "").lower() in ("high", "medium")]
            checked = [one for one in said.get("checked") or [] if str(one).strip()]
            passed = said.get("passed") is True and bool(checked) and not serious
            if not passed and not serious:
                serious = [{"say": f"the {CHECK_LABELS[kind]} could not be made"}]
            self._event("reviewer", "verdict", f"The {CHECK_LABELS[kind]} of {_clip(label, 80)}: "
                        + ("passed" if passed else
                           f"not passed - {_clip(serious[0].get('say'), 160)}"),
                        verdict="passed" if passed else "not passed", problems=len(serious))
            self._note("way check", check=kind, way=item.get("way"), passed=passed,
                       problems=[one.get("say") for one in serious][:6])
            if not passed:
                found += [f"[{CHECK_LABELS[kind]}] {one.get('say', '')}" for one in serious]
        return not found, found

    def _own_plans_text(self) -> str:
        """WHAT IT SAYS IT WOULD DO ON ITS OWN (agent/work/own_plan.py, OWN_PLAN_HEADING), as
        the one-click approval reads it: in what it hands over, and in its last report - each once;
        "" when it wrote none."""
        from .own_plan import own_plan
        texts = [str(one.get("text") or "") for one in self.plan.get("handed") or []
                 if isinstance(one, dict)]
        texts.append(str(self.plan.get("last_report") or ""))
        out: List[str] = []
        for text in texts:
            said = own_plan(text, most=6000)
            if said and said not in out:
                out.append(said)
        return "\n\n".join(out)[:12000]

    def _handed_text(self) -> str:
        """What is handed to the user, as the checks and the reviewer read
        it - each as it will be opened for them; "" when nothing is yet."""
        items = list(self.plan.get("handed") or [])
        if not items:
            return ""
        return ("WHAT IS HANDED TO THE USER - each opened for them, as it is "
                "(nothing is sent or saved for them):\n"
                + "\n\n".join(handed.shown(one)[:6000] for one in items))

class NoWeb:
    """A REVIEWER'S TOOLS WITH NO WEB, for step 1 of writing criteria (the
    user's decision, 2026-10-18): every tool of theirs but the web's - no
    search, no page, and no web guard, so a client's own web tools are not
    offered either - and what it read, for the evidence of what
    it answers to be checked against."""

    WEB = ("web_search", "fetch_url", "fetch_page")
    #: No guard: no client's own web tools (claude_code_provider, codex).
    guard = None

    def __init__(self, tools: Any) -> None:
        self._tools = tools
        self.read: Dict[str, str] = {}

    def __getattr__(self, name: str) -> Any:
        return getattr(self._tools, name)

    def specs(self, writing: bool = True) -> List[ToolSpec]:
        return [one for one in self._tools.specs(writing=writing) if one.name not in self.WEB]

    def call(self, name: str, arguments: Dict[str, Any]) -> Any:
        if name in self.WEB:
            return {"error": "there is no web here - leave the question open, it is "
                             "answered later"}
        said = self._tools.call(name, arguments)
        if isinstance(said, dict) and not said.get("error"):
            if name == "read_file":
                where = _path_key(str(said.get("path") or (arguments or {}).get("path") or ""))
                self.read[where] = self.read.get(where, "") + "\n" + str(said.get("text") or "")
        return said

    def read_text(self, ref: str) -> Optional[str]:
        """What was read of this file in step 1 - None when it was not."""
        key = _path_key(ref)
        if not key:
            return None
        if key in self.read:
            return self.read[key]
        for where, text in self.read.items():
            if where.endswith("/" + key.lstrip("/")):
                return text
        return None


class NoTools(NoWeb):
    """No tools at all: an answer from what it was told alone."""

    def specs(self, writing: bool = True) -> List[ToolSpec]:
        return []

    def call(self, name: str, arguments: Dict[str, Any]) -> Any:
        return {"error": "no tools here - answer from what you were told"}


def _resumes_from(run_dir: Optional[Path], head: Dict[str, Any]) -> Dict[str, Any]:
    """Where a run cut off goes on from: its resume point - after the
    latest round that advanced - when there is one after the head, else the
    head, its last milestone."""
    point = VersionStore(run_dir).resume_point() if run_dir else None
    if point is not None:
        return {"version": head["id"], "label": point.get("label", ""), "resume": True,
                "round": point.get("round")}
    return {"version": head["id"], "label": head.get("label", "")}


def _left_out(unit: Dict[str, Any]) -> Optional[Any]:
    """What a debugger way's reviewer is given nothing of: its project's
    folders (its own and those the user named for it), and what Claude Code
    and Codex kept of work in them. None for any other run."""
    debug = unit.get("debug") if isinstance(unit.get("debug"), dict) else None
    folders = list((debug or {}).get("leave_out") or [])
    if not folders:
        return None
    from ...learning.leave_out import LeaveOut
    from .debug_projects import sessions_under
    return LeaveOut(folders, sessions_under([Path(one) for one in folders]))


class _Learned:
    """open_case and open_reason, for the reviewer: the cases closest to
    the job's terms first."""

    def __init__(self, finder: Finder, facets: Any) -> None:
        self.finder = finder
        self.facets = facets

    def open_case(self, case_id: str) -> str:
        return self.finder.open_case(case_id)

    def open_reason(self, reason_id: str, page: int = 1) -> str:
        return self.finder.open_reason(reason_id, page, self.facets())


def _path_key(path: str) -> str:
    return str(path or "").replace("\\", "/").strip().lower()


