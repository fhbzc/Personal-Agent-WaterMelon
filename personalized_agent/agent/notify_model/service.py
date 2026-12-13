"""THE NOTIFICATION MODEL, RUNNING (the user, 2026-11-22, the redesign's sections 4, 6, 26, 29, 31, 38-40).

ITS INPUTS:
  - the work stage's HAND-OFF QUEUE (agent/work_stage/handoff.py): its deliverable reports and the to-dos it handed
    straight over - and any kind it may add later ("not_done"), shown to the model as it is;
  - THE HEARTBEAT'S "OTHERS" (section 26): a notification step 3 or an instant trigger proposed that is linked to no
    task (`heartbeat_candidate`) - handed here AT ONCE instead of being put on the calendar; one linked to a task
    stays a timed reminder. The Society checker's urgent ones come the same way (section 31, item 5: `others`);
  - as CONTEXT ONLY: the timed reminders around now, the notices told lately, what waits for the next report, the
    projects' pictures, its own md and history doc (common/step_notes.py "notification_model", `context(now)`).

WHEN: whenever something new comes in (a moment later, so what comes together is one batch: `wake`), and on a
gentle clock (`LOOK_SECONDS`) - which also writes the morning and evening summaries and, right after each, the daily
report (summaries.py; the user, 2026-11-23: "每日汇报和summary用同一个时间，改成每天2次 ... summary写完之后后面跟汇报"),
and looks after the offline-done asks.

ONE MODEL CALL A BATCH (decide.py) - then the decision carried out: told now (outlet.py: checked right before
sending, deduped by linked ids), kept for the next report, not told (kept, with why), put on the calendar at its own
time, merged into a timed reminder (which keeps its time and carries the result) or into an earlier notice (a
follow-up in its card's thread). A model that cannot be had leaves the entries waiting; one waiting too long
(`STALE_HOURS`) is decided by the code from its own hints - nothing is lost.

TIMED REMINDERS - step 3's events, the user's own reminders, deadline checks - are never its: they go out at their
time directly (scheduler/execution/executors.py), as before.
"""

from __future__ import annotations

import json
import logging
import math
import re
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence

from ...common import card_replies as _card_replies
from ...common.words import words as words_of
from .asks import DoneAsks
from . import context as _context
from .decide import Decider, fallback
from .outlet import Outlet, _PLAIN, things_of
from . import report as _report
from .store import DECISIONS, HELD, QUEUE, SENT, STATE, NotifyStore, moment, new_id

log = logging.getLogger(__name__)

#: How often it looks by itself (cheap: files read, a model asked only for something new); how long a new entry
#: waits for others that come with it.
LOOK_SECONDS, SETTLE_SECONDS = 60.0, 20.0
#: A question kept for a moment the user is not busy is told after this long whatever they are doing.
MOST_WAIT_HOURS = 3.0
#: What waits for such a moment.
QUIET_WAIT = "not_busy_wait.json"
#: An entry the model could not be asked about for this long is decided by the code.
STALE_HOURS = 2.0
#: Entries of the hand-off queue older than this when it first reads them are let go (they came before it).
OLDEST_DAYS = 3
#: What the agent did of a question never answered (agent/approvals.py `_unanswered`), told in the report's "Unconfirmed".
UNANSWERED_KINDS = frozenset(("unconfirmed", "set_aside", "let_go_unanswered"))
#: A recommendation kept for the report (heartbeat/judgment/look.py RECOMMENDATION_KEPT).
RECOMMENDATION_KEPT = "recommendation_kept"
#: The timed reminders shown as context: from so long ago to so far ahead.
REMINDERS_BACK_HOURS, REMINDERS_AHEAD_HOURS = 24, 72
#: What was told lately, shown as context.
EARLIER_HOURS = 48
#: A heartbeat candidate is linked to a task when it shares this many rare words, this heavy, with one.
LINK_LEAST_SHARED, LINK_LEAST_WEIGHT, LINK_FEW_DOCS = 2, 2.5, 30


def _clip(value: Any, most: int) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= most else text[:most - 1] + "…"


class NotificationModel:
    """Its inputs, its batches, its outlet, its report, its asks."""

    def __init__(self, config: Any, models: Any, notes: Callable[[str], Any], folder: Any, *,
                 handoff: Any = None, pictures: Any = None, relay: Optional[Callable[..., Any]] = None,
                 notifications: Any = None, scheduler: Any = None,
                 follow_up: Optional[Callable[[str, str], bool]] = None,
                 not_busy: Optional[Callable[[], bool]] = None, user_now: Optional[Callable[[], str]] = None,
                 waiting_for_user: Optional[Callable[[], List[Dict[str, Any]]]] = None,
                 did_since: Optional[Callable[[str], List[Dict[str, Any]]]] = None,
                 seen_since: Optional[Callable[[datetime], Dict[str, List[str]]]] = None,
                 open_url: Optional[Callable[[str], bool]] = None,
                 tasks: Optional[Callable[[], List[Dict[str, Any]]]] = None,
                 words: Optional[Callable[..., str]] = None, language: Optional[Callable[[], str]] = None,
                 clock: Optional[Callable[[], datetime]] = None) -> None:
        self.config, self.models, self.notes = config, models, notes
        self.store = NotifyStore(folder)
        self.handoff, self.pictures, self.notifications, self.scheduler = handoff, pictures, notifications, scheduler
        self.not_busy = not_busy or (lambda: True)
        self.user_now = user_now
        self.waiting_for_user, self.did_since = waiting_for_user, did_since
        self.open_url, self.tasks = open_url, tasks
        self.words = words or (lambda text, *values: text.format(*values))
        self.language = language or (lambda: "en")
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self.decider = Decider(models)
        self.outlet = Outlet(self.store, relay, pictures=pictures, models=models, notifications=notifications,
                             follow_up=follow_up, seen_since=seen_since, words=self.words, clock=self.clock)
        self.asks = DoneAsks(self.store, pictures, self.outlet, models=models, seen_since=seen_since,
                             mark_read=getattr(notifications, "mark_read", None), words=self.words, clock=self.clock)
        self._batch = threading.Lock()
        self._again = False
        self._timer: Optional[threading.Timer] = None
        self._stop = threading.Event()
        self._begun = False
        #: THE HEARTBEAT'S "OTHERS" TAKEN - only while it runs (`begin`): before the application starts, or in a
        #: test that only builds it, nothing would decide them, so they stay timed reminders, as before.
        self.taking = False
        self._thread: Optional[threading.Thread] = None
        #: The morning and evening summaries (summaries.py `DaySummaries`), set by the application - and with them the
        #: daily report, at their two times (the user, 2026-11-23).
        self.summaries: Any = None
        #: EACH DECISION ABOUT A WORK, AN ACTIVITY IN THE WORK PANEL (agent/work/activity.py; the user, 2026-11-26:
        #: "每次这个决策被trigger的时候把activity要放到work panel里"): `on_work(entry, decided, said, report_at)`, set by
        #: the application.
        self.on_work: Optional[Callable[..., Any]] = None

    # == WHEN =========================================================================================================
    def begin(self) -> None:
        """Its clock, from now (the application started) - never in a test that only builds it."""
        self._stop.clear()
        self._begun = True
        self.taking = True
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, name="notification-model", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._begun = False
        self.taking = False
        self._stop.set()
        if self._timer is not None:
            self._timer.cancel()

    def _loop(self) -> None:
        while not self._stop.wait(LOOK_SECONDS):
            try:
                self.look()
            except Exception:                          # pragma: no cover - looked again later
                log.warning("the notification model could not look", exc_info=True)

    def wake(self) -> None:
        """Something new: a batch a moment later (what comes with it in the same one)."""
        if not self._begun:
            return
        if self._timer is not None and self._timer.is_alive():
            return
        self._timer = threading.Timer(SETTLE_SECONDS, self._batch_now)
        self._timer.daemon = True
        self._timer.start()

    def _batch_now(self) -> None:
        try:
            self.run_batch()
        except Exception:                              # pragma: no cover - the clock tries again
            log.warning("the notification model's batch failed", exc_info=True)

    def look(self, now: Optional[datetime] = None) -> Dict[str, Any]:
        """The clock's look: what came in and was not decided, the summaries and the report at their times, the
        asks."""
        now = (now or self.clock()).astimezone(timezone.utc)
        out: Dict[str, Any] = {"batch": self.run_batch(now)}
        out["told_when_not_busy"] = self._quiet_look(now)
        # THE MORNING AND EVENING SUMMARIES (summaries.py; the user, 2026-11-22, the redesign's section 7): set by the
        # application, each once in the user's day at its time from their routine - THE DAILY REPORT RIGHT AFTER EACH
        # (the user, 2026-11-23: "每日汇报和summary用同一个时间 ... summary写完之后后面跟汇报"); no longer at the old
        # report's three times ("approval_summary_times", kept and hidden).
        if self.summaries is not None:
            try:
                out["summaries"] = self.summaries.look(now)
            except Exception:
                log.warning("the day's summaries could not be looked after", exc_info=True)
        # THE OLD DONE-CHECK, NO LONGER RUN (asks.py RUNS; the user, 2026-12-03): what it had open closed, once.
        try:
            from . import asks as _asks
            out["asks"] = (self.asks.look(bool(self.not_busy()), now) if _asks.RUNS
                           else {"retired": self.asks.retire(now)})
        except Exception:
            log.warning("the offline-done asks could not be looked after", exc_info=True)
        return out

    # == ASKED WHEN THE USER IS NOT BUSY ===============================================================================
    def when_not_busy(self, builtin: str, title: str, message: str, **said: Any) -> Any:
        """A QUESTION FOR THE USER, TOLD AT A MOMENT THEY ARE NOT BUSY (the user, 2026-11-22: "所有task需要人帮忙的时候，都
        可以问问（在人不忙的时候）") - what the old information queue's judge did for a work's question: now when they
        are not busy, else kept and told at the first moment they are not (looked at each minute), at the latest after
        MOST_WAIT_HOURS (into the list, if they are in a meeting then). The notification, or None while it waits."""
        relay = self.outlet.relay
        if relay is None:
            return None
        # Not running (before the application starts, or a test that only builds it): nothing would tell it later.
        if not self._begun or self.not_busy():
            return relay(builtin, title, message, **said)
        record = {"id": new_id("qw"), "at": self.clock().isoformat(), "builtin": builtin, "title": title,
                  "message": message, "said": said}
        self.store.change(QUIET_WAIT, [], lambda kept: kept.append(record))
        return None

    def _quiet_look(self, now: datetime) -> List[str]:
        """What waited for a moment the user is not busy: told now, when it is one - or when it waited too long."""
        kept = self.store.read(QUIET_WAIT, [])
        if not kept or self.outlet.relay is None:
            return []
        free = bool(self.not_busy())
        late = (now - timedelta(hours=MOST_WAIT_HOURS)).isoformat()
        due = [one for one in kept if free or str(one.get("at") or "") <= late]
        if not due:
            return []
        gone = {one["id"] for one in due}
        self.store.change(QUIET_WAIT, [], lambda rows: rows.__setitem__(slice(None), [
            one for one in rows if one.get("id") not in gone]))
        for one in self._one_card_a_request(due):
            try:
                self.outlet.relay(one["builtin"], one["title"], one["message"], **dict(one.get("said") or {}))
            except Exception:
                log.warning("a question kept for a moment the user is not busy could not be told", exc_info=True)
        return sorted(gone)

    @staticmethod
    def _question_group(record: Dict[str, Any]) -> str:
        """The request a kept card asks about - a work's question's group (agent/approvals.py `group_of`), else ""."""
        asked = ((record.get("said") or {}).get("metadata") or {}).get("work_question")
        return str(asked.get("group") or asked.get("held") or "") if isinstance(asked, dict) else ""

    def _one_card_a_request(self, due: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """CARDS ABOUT THE SAME REQUEST, TOLD TOGETHER, GO OUT AS ONE (the user, 2026-11-24: one work's three questions
        held while the user was away all popped at once on their return): the newest words, in the place of the first;
        the rest not told (their questions close with its answer - agent/approvals.py `_same_held`)."""
        out: List[Dict[str, Any]] = []
        where: Dict[str, int] = {}
        for one in due:
            group = self._question_group(one)
            if group and group in where:
                out[where[group]] = one                    # kept in the order they came: the later is the newer
                continue
            if group:
                where[group] = len(out)
            out.append(one)
        return out

    def change_waiting(self, held: str, title: str, message: str, why: str = "",
                       quick: Optional[List[Dict[str, Any]]] = None) -> int:
        """A WORK'S QUESTION ASKED AGAIN AS THE SAME (app.ask_from_work same_as) while its card still waits for a moment
        the user is not busy: that card changed - the newer words - not another kept. How many were changed."""
        held = str(held or "")
        changed = [0]

        def change(rows: List[Dict[str, Any]]) -> None:
            for one in rows:
                said = dict(one.get("said") or {})
                meta = dict(said.get("metadata") or {})
                asked = meta.get("work_question")
                if not (isinstance(asked, dict) and str(asked.get("held") or "") == held):
                    continue
                if why:
                    meta["reason"] = why
                if quick is not None:
                    meta["quick"] = quick
                said["metadata"] = meta
                one.update(title=title, message=message, said=said)
                changed[0] += 1

        if held:
            self.store.change(QUIET_WAIT, [], change)
        return changed[0]

    def drop_waiting(self, held: str) -> int:
        """A WORK'S QUESTION TAKEN BACK BY ITS WORK (app.withdraw_work_question) while its card still waits for a moment
        the user is not busy: that card never told. How many were dropped."""
        held = str(held or "")
        dropped = [0]

        def drop(rows: List[Dict[str, Any]]) -> None:
            kept = []
            for one in rows:
                asked = ((one.get("said") or {}).get("metadata") or {}).get("work_question")
                if isinstance(asked, dict) and str(asked.get("held") or "") == held:
                    dropped[0] += 1
                    continue
                kept.append(one)
            rows[:] = kept

        if held:
            self.store.change(QUIET_WAIT, [], drop)
        return dropped[0]

    # == INPUTS =======================================================================================================
    def handed(self, entry: Dict[str, Any]) -> bool:
        """THE WORK STAGE HANDED SOMETHING OVER (its `deliver`): decided in the next batch. False - it is not told
        to the side panel here (the hand-off queue keeps it waiting for this model)."""
        self.wake()
        return False

    def others(self, source: str, title: str, message: str, why: str = "", when: str = "",
               schedule: Optional[Dict[str, Any]] = None, **more: Any) -> Dict[str, Any]:
        """"OTHERS" - linked to no task, handed over AT ONCE (the user, 2026-11-22, sections 26 and 31): its source,
        time and evidence; `when` the time it is for, if it has one; `schedule` the calendar entry it would have been
        (made at its time when the model says "at_time")."""
        record = self.store.add_other({"at": self.clock().isoformat(), "source": str(source or "")[:120], "title": _clip(title, 300),
                                       "message": str(message or "")[:2000], "why": str(why or "")[:1500],
                                       "when": str(when or ""), "schedule": schedule or {},
                                       **{key: value for key, value in more.items() if value not in (None, "", [], {})}})
        self.wake()
        return record

    def heartbeat_candidate(self, candidate: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """A NOTIFICATION STEP 3 OR A TRIGGER PROPOSED (heartbeat/core/heartbeat.py `_add_notifications`): linked to a
        task - None, it stays a timed reminder; linked to none - taken here as an "other", its record. Not
        while it is not running (`taking`): then it stays timed."""
        if not self.taking:
            return None
        words = f"{candidate.get('title') or ''}\n{candidate.get('message') or ''}"
        link = self.linked_task(words)
        if link is not None:
            log.info("a heartbeat notification stays timed - it is about %s: %s", link.get("title"),
                     _clip(candidate.get("title"), 80))
            return None
        schedule = candidate.get("schedule") if isinstance(candidate.get("schedule"), dict) else {}
        return self.others(candidate.get("source") or "the heartbeat's notifications step",
                           str(candidate.get("title") or ""), str(candidate.get("message") or ""),
                           why=str(candidate.get("why") or ""), when=str(schedule.get("scheduled_at") or ""),
                           schedule=schedule, kind=candidate.get("kind") or "", place=candidate.get("place") or "",
                           time=candidate.get("time") or {})

    def linked_task(self, text: str) -> Optional[Dict[str, Any]]:
        """THE TASK A CANDIDATE IS ABOUT, BY ITS WORDS (code, free): the work projects' pictures - their titles, one
        lines, to-dos and what is linked under them - and the state heartbeat's latest tasks. Linked when it shares
        LINK_LEAST_SHARED words with one, weighing LINK_LEAST_WEIGHT (a rare word weighs much, one on every line
        nothing)."""
        docs: List[Dict[str, Any]] = []
        if self.pictures is not None:
            try:
                for project in self.pictures.projects():
                    if project.get("joined_into"):
                        continue
                    structured = (self.pictures.picture(project["id"]) or {}).get("structured") or {}
                    docs.append({"project": project["id"], "title": project.get("title") or "",
                                 "text": f"{project.get('title') or ''} {structured.get('one_line') or ''}"})
                    for one in (structured.get("todos") or []) + (structured.get("linked") or []):
                        if isinstance(one, dict) and one.get("text"):
                            docs.append({"project": project["id"], "title": project.get("title") or "",
                                         "todo": str(one.get("id") or ""), "text": str(one["text"])})
            except Exception:
                log.debug("the pictures could not be read to link a candidate", exc_info=True)
        if callable(self.tasks):
            try:
                for one in self.tasks() or []:
                    docs.append({"project": str(one.get("project_id") or ""), "title": str(one.get("title") or ""),
                                 "task": str(one.get("id") or ""), "text": str(one.get("title") or "")})
            except Exception:
                log.debug("the tasks could not be read to link a candidate", exc_info=True)
        asked = {one for one in words_of(str(text or "").lower()) if one not in _PLAIN and len(one) > 1}
        if not docs or not asked:
            return None
        worded = [{one for one in words_of(doc["text"].lower()) if one not in _PLAIN and len(one) > 1} for doc in docs]
        seen: Dict[str, int] = {}
        for words in worded:
            for word in words:
                seen[word] = seen.get(word, 0) + 1
        total = len(worded)
        best, best_weight = None, 0.0
        for doc, words in zip(docs, worded):
            shared = asked & words
            if len(shared) < LINK_LEAST_SHARED:
                continue
            weight = sum(math.log((total + 1) / seen[word]) for word in shared)
            # Among few texts how rare a word is says little: sharing three is enough (as heartbeat/core/related.py).
            linked = weight >= LINK_LEAST_WEIGHT or (total < LINK_FEW_DOCS and len(shared) >= 3)
            if linked and weight > best_weight:
                best, best_weight = dict(doc, weight=round(weight, 2)), weight
        return best

    # == THE BATCH ====================================================================================================
    def pending(self, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
        """Every entry waiting for a decision, as the model is shown it - those handed over before it existed
        (told to the side panel already, or too old) taken and let go."""
        now = now or self.clock()
        out: List[Dict[str, Any]] = []
        if self.handoff is not None:
            oldest = (now - timedelta(days=OLDEST_DAYS)).isoformat()
            let_go = []
            for entry in self.handoff.pending():
                if entry.get("told") or str(entry.get("at") or "") < oldest:
                    let_go.append(entry["id"])
                    continue
                out.append(self._from_handoff(entry))
            if let_go:
                self.handoff.take(let_go, by="notification model (handed before it was there, or told already)")
        out += [self._from_other(one) for one in self.store.others_waiting()]
        return out

    def _from_handoff(self, entry: Dict[str, Any]) -> Dict[str, Any]:
        kind = str(entry.get("kind") or "")
        hints = dict(entry.get("hints") or {}) if isinstance(entry.get("hints"), dict) else {}
        base = {"id": str(entry["id"]), "kind": kind, "origin": "handoff", "at": entry.get("at") or "",
                "project": str(entry.get("project") or ""), "project_title": str(entry.get("project_title") or ""),
                "hints": hints, "deadline": dict(entry.get("deadline") or {}) if isinstance(entry.get("deadline"),
                                                                                           dict) else {},
                # WHAT THE CARD IS ABOUT (context.py; the user, 2026-11-23: "所有的event你得给我context"): where it came
                # from in the work stage, its work's folder, and the to-dos' words as the entry gave them.
                "from": str(entry.get("source") or ""), "folder": str(entry.get("folder") or ""),
                "todo_texts": {str(one.get("todo")): str(one.get("text") or "") for one in entry.get("items") or []
                               if isinstance(one, dict) and one.get("todo")},
                # A WORK STARTED FROM THE CHAT (agent/work/chat_work.py): its card opens its work and conversation.
                "chat_work": dict(entry.get("chat_work") or {}) if isinstance(entry.get("chat_work"), dict) else {},
                "work_title": str(entry.get("work_title") or ""),
                # A ROUTINE'S RESULT (agent/routines.py): its activities under its one card (the user, 2026-11-26).
                "routine": str(entry.get("routine") or "")}
        # A REPORT - or one the reviewer stopped, "not done, for the user" (item 2b: a report's fields, with the work
        # instruction written for the user).
        if kind in ("deliverable", "not_done"):
            items = [one for one in entry.get("items") or [] if isinstance(one, dict)]
            status = str(entry.get("status") or ("not done, for the user" if kind == "not_done" else ""))
            made = [{"title": str(one.get("title") or one.get("kind") or ""), "kind": str(one.get("kind") or ""),
                     "where": str(one.get("where") or "")} for one in entry.get("deliverable") or []
                    if isinstance(one, dict)]
            left = [str(one) for one in entry.get("left") or [] if str(one).strip()]
            stopped = entry.get("stopped") if isinstance(entry.get("stopped"), dict) else {}
            why = "; ".join(str(one) for one in (stopped.get("reasons") or [])[:3]) if stopped else ""
            return dict(base, source=f"work stage ({entry.get('source') or kind or 'work'})",
                        instruction=str(entry.get("instruction") or ""),
                        title=f"{base['project_title']}: {status}".strip(": "),
                        text="\n".join(filter(None, ["; ".join(_clip(one.get("text"), 160) for one in items),
                                                     str(entry.get("summary") or "")])),
                        status=status, where=str(entry.get("instruction") or entry.get("where") or ""), made=made,
                        left=left, run=str(entry.get("run") or ""), why=why,
                        todos=[str(one) for one in entry.get("todos") or [] if one],
                        asks_user=kind == "not_done" or bool(left) or status in ("needs the user", "draft ready")
                        or bool(hints.get("waits_for_user")),
                        # A WORK'S RESULT NEEDS THE USER (the user, 2026-11-26): told now or in the report - never
                        # dropped (decide.py) - and an activity in the Work panel (`on_work`).
                        needs_user=True)
        if kind == "item":
            # THE WORK SCHEDULER'S CLASS AND URGENCY ON IT (the user, 2026-11-23: the scheduler runs with Work sessions
            # off and its classes come here) - for the model to say "these are yours", "this one is urgent".
            klass = str(entry.get("class_words") or entry.get("class") or "")
            status = "; ".join(filter(None, [f"the work scheduler's class: {klass}" if klass else "",
                                             "urgent" if entry.get("urgent") else ""]))
            return dict(base, source="work stage (a to-do handed straight over)", title=_clip(entry.get("text"), 200),
                        status=status, class_words=klass, urgent=bool(entry.get("urgent")),
                        todo_texts={str(entry.get("todo") or ""): str(entry.get("text") or "")},
                        text=str(entry.get("text") or ""), why=str(entry.get("why") or ""),
                        where=str(entry.get("where") or ""), todos=[str(entry.get("todo") or "")] if entry.get(
                            "todo") else [], asks_user=True)
        # A KIND IT DOES NOT KNOW (the work stage may add one - "not_done"): shown as it is.
        rest = {key: value for key, value in entry.items()
                if key not in ("id", "kind", "at", "state", "marks", "told", "key")}
        todos = entry.get("todos") if isinstance(entry.get("todos"), list) else (
            [entry["todo"]] if entry.get("todo") else [])
        return dict(base, source=f"work stage ({kind or 'an entry'})",
                    title=_clip(entry.get("title") or entry.get("text") or kind or "work", 200),
                    text=_clip(entry.get("summary") or entry.get("text") or entry.get("why")
                               or json.dumps(rest, ensure_ascii=False, default=str), 1500),
                    status=str(entry.get("status") or kind), where=str(entry.get("where") or ""),
                    left=[str(one) for one in entry.get("left") or [] if str(one).strip()]
                    if isinstance(entry.get("left"), list) else [],
                    todos=[str(one) for one in todos or [] if one], asks_user=True)

    @staticmethod
    def _from_other(record: Dict[str, Any]) -> Dict[str, Any]:
        when = moment(record.get("when"))
        return {"id": str(record["id"]), "kind": "other", "origin": "others", "at": record.get("at") or "",
                "source": record.get("source") or "", "title": record.get("title") or "",
                "text": record.get("message") or "", "why": record.get("why") or "",
                "time": when.astimezone().strftime("%Y-%m-%d %H:%M") if when else "", "project": "",
                "project_title": "", "todos": [], "asks_user": record.get("kind") == "reminder",
                "place": record.get("place") or "",
                "schedule": record.get("schedule") or {}, "hints": {},
                # A THING'S OWN NOTIFICATION (agent/things/notices.py): its thing, its facts, its calendar entry, and
                # told as a reminder at its time is (never held while the user chats).
                **({"todos": [str(record["thing"])]} if str(record.get("thing") or "").startswith("th_") else {}),
                **{key: record[key] for key in ("facts", "task_id", "builtin") if record.get(key)},
                # A WORK'S QUESTION (`question`): its card as it would be told, the question's id, its project.
                **({"card": record["card"], "question": str(record.get("question") or ""), "asks_user": True,
                    "needs_user": True, "project": str(record.get("project") or ""),
                    "project_title": str(record.get("project_title") or ""),
                    "todos": [str(one) for one in record.get("todos") or [] if one],
                    **({"context": record["context"]} if isinstance(record.get("context"), dict) else {})}
                   if isinstance(record.get("card"), dict) else {})}

    def run_batch(self, now: Optional[datetime] = None) -> Dict[str, Any]:
        """ONE BATCH: every entry waiting, one call, each decision carried out."""
        if not self._batch.acquire(blocking=False):
            self._again = True
            return {"skipped": "a batch is going"}
        try:
            record = self._run(now or self.clock())
        finally:
            self._batch.release()
        if self._again:
            self._again = False
            self.wake()
        return record

    def _run(self, now: datetime) -> Dict[str, Any]:
        entries = self.pending(now)
        record: Dict[str, Any] = {"at": now.isoformat(), "entries": len(entries), "decided": [], "waiting": []}
        if not entries:
            return record
        entries = entries[:40]
        for entry in entries:
            entry["context"] = self._about(entry)
        result = self.decider.decide(entries, self.context(entries, now))
        record.update(called=result["called"], error=result["error"], tokens_in=result["tokens_in"])
        if result.get("md_edits"):
            from ...common.step_notes import own_edits
            try:
                own_edits(self.notes("notification_model"), result["md_edits"], "the notification model")
            except Exception:
                log.debug("the notification model's own md could not be written", exc_info=True)
        stale = (now - timedelta(hours=STALE_HOURS)).isoformat()
        taken_handoff, taken_others = [], []
        for entry in entries:
            decided = result["decisions"].get(entry["id"])
            if decided is None:
                continue
            if not result["called"] and str(entry.get("at") or "") >= stale:
                record["waiting"].append(entry["id"])      # the model could not be had: asked again later
                continue
            said = self.carry_out(entry, decided, now)
            record["decided"].append({"entry": entry["id"], **decided, **said})
            if entry.get("needs_user") and self.on_work is not None:
                try:
                    self.on_work(entry, decided, said, self.next_report(now))
                except Exception:
                    log.warning("a work's activity could not be kept for the Work panel", exc_info=True)
            (taken_handoff if entry["origin"] == "handoff" else taken_others).append(entry["id"])
        if taken_handoff and self.handoff is not None:
            self.handoff.take(taken_handoff, by="notification model")
        if taken_others:
            self.store.take_others(taken_others, "decided")
        self.store.change(STATE, {}, lambda state: state.update(last_batch=record) or None)
        return record

    # -- the context ---------------------------------------------------------------------------------------------
    def context(self, entries: Sequence[Dict[str, Any]], now: datetime) -> Dict[str, Any]:
        context: Dict[str, Any] = {"now": now.astimezone().strftime("%Y-%m-%d %H:%M (%A)")}
        try:
            context["notes"] = str(self.notes("notification_model").context(now=now) or "")
        except Exception:
            log.debug("the notification model's md could not be read", exc_info=True)
        # (NO LESSONS - the user, 2026-12-08: "不读" - "lessons应该是被完全弃用了": its own md is what it reads.)
        if callable(self.user_now):
            try:
                context["user_now"] = str(self.user_now() or "")
            except Exception:
                pass
        upcoming = self.next_report(now)
        if upcoming is not None:
            context["next_report"] = upcoming.astimezone().strftime("%Y-%m-%d %H:%M")
        context["reminders"] = self.reminders(now)
        earlier: Dict[str, Dict[str, Any]] = {}
        for one in self.outlet.recent(EARLIER_HOURS):
            if one.get("how") == "card" and one.get("decision") != "report":
                earlier[one["notification"]] = {"id": one["notification"], "title": one.get("title"),
                                                "told": _local(one.get("at")), "project": one.get("project_title") or ""}
        context["earlier"] = list(earlier.values())[-30:]
        context["waiting"] = [{"id": one["id"], "title": one.get("title"), "project": one.get("project_title"),
                               "decided": _local(one.get("at"))} for one in self.queue()]
        projects = {}
        for entry in entries:
            project = entry.get("project")
            if project and project not in projects and self.pictures is not None:
                try:
                    structured = (self.pictures.picture(project) or {}).get("structured") or {}
                except Exception:
                    structured = {}
                status = structured.get("status") or {}
                projects[project] = {"title": entry.get("project_title") or "",
                                     "one_line": _clip(structured.get("one_line"), 200),
                                     "status": _clip(f"{status.get('state') or ''} - {status.get('text') or ''}", 300)}
        context["projects"] = projects
        # THE WORK'S QUESTIONS STILL WAITING, EACH BY ITS ID (common/card_replies.py; the user, 2026-11-24: "这个快速回复也
        # 不对"): a card about one names it, and carries that question's own answers.
        context["questions"] = [{key: one[key] for key in ("id", "question", "choices", "about")}
                                for one in _card_replies.open_questions(getattr(self.notifications, "db", None))]
        return context

    def reminders(self, now: datetime) -> List[Dict[str, Any]]:
        """THE TIMED REMINDERS AROUND NOW - context only: never dropped, never moved."""
        store = getattr(self.scheduler, "store", None)
        if store is None:
            return []
        try:
            rows = store.list(start=now - timedelta(hours=REMINDERS_BACK_HOURS),
                              end=now + timedelta(hours=REMINDERS_AHEAD_HOURS), limit=200)
        except Exception:
            return []
        out = []
        for task in rows:
            # A CLOSED ONE IS NOT REMINDED ABOUT (the user, 2026-11-23: "不能直接删，只能close").
            if task.execution_type != "notification" or task.status in ("cancelled", "failed", "closed"):
                continue
            if not (task.task_payload or {}).get("notify_user", True):
                continue
            out.append({"id": task.id, "title": _clip(task.title, 160),
                        "message": _clip((task.task_payload or {}).get("message") or task.description, 240),
                        "at": _local(task.scheduled_at), "told": task.status != "pending"})
        return out[:30]

    # == CARRYING OUT ================================================================================================
    def _notice(self, entry: Dict[str, Any], decided: Dict[str, Any], decision_id: str, now: datetime) -> Dict[str, Any]:
        # WHAT IT IS ABOUT, BUILT FROM ITS ENTRY (context.py; the user, 2026-11-23: "所有的event你得给我context, 我都不知道
        # 你是什么project的"): its project and picture, its to-dos, where it came from, what it names to open.
        about = entry.get("context") if isinstance(entry.get("context"), dict) else self._about(entry)
        # THE FILES ITS OWN WORDS NAME, AN OPEN EACH (the user, 2026-11-24: "这个怎么没有open program list之类的东西可以让
        # 我打开" - the card named a spreadsheet of the project's and had no Open for it): the model's title and words,
        # written after its context was built, looked for in the project's own folders (context.py `with_named`).
        try:
            about = _context.with_named(about, [decided.get("title"), decided.get("say")], self.pictures,
                                        str(entry.get("folder") or ""), self.words)
        except Exception:
            log.debug("the files a card names could not be looked for", exc_info=True)
        return {"id": new_id("nt"), "decision": decision_id, "entries": [entry["id"]], "kind": entry.get("kind"),
                "context": about,
                "project": entry.get("project") or "", "project_title": entry.get("project_title") or "",
                "todos": list(entry.get("todos") or []), "title": decided.get("title") or entry.get("title") or "",
                "say": decided.get("say") or "", "text": entry.get("text") or "", "why": decided.get("why") or "",
                "panel": decided.get("panel") is not False,     # its Open for the work, or its words alone
                "made": entry.get("made") or [], "run": entry.get("run") or "", "left": entry.get("left") or [],
                "asks_user": bool(entry.get("asks_user")), "deadline": entry.get("deadline") or {},
                # ITS OWN QUICK REPLIES, AS THE MODEL WROTE THEM, AND THE QUESTION WAITING IT IS ABOUT (outlet.py
                # `quick_of`; the user, 2026-11-24: "这个快速回复也不对").
                "replies": decided.get("replies"), "question": decided.get("question") or "",
                # WHAT IT ASKS OF THE USER, ITS CATEGORY (common/notifications.py; 2026-11-29, no "Other"): the model's
                # word, else the entry's own - asking them, done, or how it goes.
                "work_kind": decided.get("kind") or ("needs_you" if entry.get("asks_user") or entry.get("needs_user")
                                                     or decided.get("question") else
                                                     "done" if entry.get("done") or entry.get("made") else "update"),
                **({"chat_work": entry["chat_work"]} if entry.get("chat_work") else {}),
                **{key: entry[key] for key in ("task_id", "builtin") if entry.get(key)},
                "at": now.isoformat()}

    def _about(self, entry: Dict[str, Any]) -> Dict[str, Any]:
        try:
            return _context.of_entry(entry, self.pictures, self.words)
        except Exception:
            log.debug("a card's context could not be built", exc_info=True)
            return {}

    def carry_out(self, entry: Dict[str, Any], decided: Dict[str, Any], now: datetime) -> Dict[str, Any]:
        decision_id = new_id("dc")
        self.store.append(DECISIONS, {"id": decision_id, "at": now.isoformat(), "entry": entry["id"],
                                      "kind": entry.get("kind"), "source": entry.get("source"),
                                      "project": entry.get("project") or "",
                                      "project_title": entry.get("project_title") or "",
                                      "todos": entry.get("todos") or [],
                                      "entry_title": _clip(entry.get("title"), 200),
                                      "entry_text": _clip(entry.get("text"), 600), **decided})
        notice = self._notice(entry, decided, decision_id, now)
        how = decided["decision"]
        if isinstance(entry.get("card"), dict):
            return self._question_carried_out(entry, notice, how)
        if how == "now":
            return self.outlet.send(notice)
        if how == "report":
            return self._keep_for_report(notice)
        if how == "drop":
            return {"how": "dropped", "why": decided.get("why") or ""}
        if how == "at_time":
            return self._at_time(entry, notice)
        if how == "merge_reminder":
            return self._merge_reminder(decided["target"], entry, notice)
        if how == "merge_notice":
            return self._merge_notice(decided["target"], notice)
        return self.outlet.send(notice)

    # == A WORK'S QUESTION, DECIDED BY THIS MODEL (the user, 2026-12-03: "是给notification model看，然后notification model
    # 选择写进报告对吧" - its md's default rule: a question waits for the next report unless that is too late) ==========
    def question(self, builtin: str, title: str, message: str, said: Dict[str, Any], question: str, why: str = "",
                 project: str = "", project_title: str = "", todos: Optional[List[str]] = None,
                 context: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
        """A WORK'S QUESTION FOR THE USER, HANDED TO THE NOTIFICATION MODEL: in its next batch, told now - as the card it
        is (`said`: its metadata, its answers), at a moment the user is not busy - or kept for the next report. Not
        running: told at a moment they are not busy, as before. The entry, or the card told."""
        card = {"builtin": builtin, "title": title, "message": message, "said": dict(said or {})}
        if not self._begun or not getattr(self, "taking", True):
            return self.when_not_busy(builtin, title, message, **card["said"])
        record = self.store.add_other({"at": self.clock().isoformat(), "source": "a work's question for the user",
                                       "title": _clip(title, 300), "message": str(message or "")[:2000],
                                       "why": str(why or "")[:1500], "card": card, "question": str(question or ""),
                                       "project": str(project or ""), "project_title": str(project_title or ""),
                                       "todos": list(todos or []), **({"context": context} if context else {})})
        self.wake()
        return record

    def _question_carried_out(self, entry: Dict[str, Any], notice: Dict[str, Any], how: str) -> Dict[str, Any]:
        """Its decision: "now" (or at a time, or with a reminder of the same thing) - its own card, at a moment the user
        is not busy; anything else - in the next report, where it is answered (and in the Work panel's questions). A
        question is never dropped."""
        card = entry["card"]
        if how in ("now", "at_time", "merge_reminder"):
            told = self.when_not_busy(card.get("builtin") or "agent_work", card.get("title") or "",
                                      card.get("message") or "", **dict(card.get("said") or {}))
            return {"how": "told", "card": (told or {}).get("id") if isinstance(told, dict) else None}
        return self._keep_for_report(dict(notice, question=notice.get("question") or entry.get("question") or ""))

    def _keep_for_report(self, notice: Dict[str, Any]) -> Dict[str, Any]:
        item = dict(notice, id=new_id("rp"))
        mine = things_of(notice)
        into: Dict[str, str] = {}

        def add(queue: List[Dict[str, Any]]) -> None:
            # ONE ITEM A THING IN THE REPORT (the user, 2026-11-27: one card can come of several things, a thing's
            # later notices go to its card): a notice of a thing already waiting for the report merged into it, by
            # code - its things, its entries, its words together.
            for queued in queue:
                if mine and mine & things_of(queued):
                    queued["entries"] = list(dict.fromkeys(list(queued.get("entries") or []) + notice["entries"]))
                    queued["todos"] = list(dict.fromkeys(list(queued.get("todos") or []) + notice["todos"]))
                    queued["say"] = "\n".join(filter(None, [queued.get("say"), notice.get("say") or notice.get("text")]))
                    queued["merged"] = list(queued.get("merged") or []) + [notice["decision"]]
                    into["id"] = queued["id"]
                    return
            queue.append(item)
        self.store.change(QUEUE, [], add)
        if into:
            return {"how": "merged into what waits for the report - the same thing", "into": into["id"]}
        return {"how": "kept for the report", "queued": item["id"]}

    def queue(self) -> List[Dict[str, Any]]:
        return self.store.read(QUEUE, [])

    def _at_time(self, entry: Dict[str, Any], notice: Dict[str, Any]) -> Dict[str, Any]:
        """AT ITS OWN TIME: on the calendar as the heartbeat would have put it - then a timed reminder like any."""
        spec = entry.get("schedule") or {}
        when = moment(spec.get("scheduled_at"))
        if not spec or when is None or self.scheduler is None:
            return self.outlet.send(notice)
        from ...common.events.models import ScheduledTask
        when = max(when, self.clock() + timedelta(minutes=1))
        metadata = dict(spec.get("metadata") or {}, decided_by="notification model",
                        notify_model={"decision": notice["decision"], "entry": entry["id"]})
        try:
            created = self.scheduler.create_task(ScheduledTask(
                title=str(spec.get("title") or notice["title"])[:200],
                description=str(spec.get("description") or entry.get("text") or ""),
                scheduled_at=when, execution_type="notification", task_payload=dict(spec.get("task_payload") or {}),
                metadata=metadata, timezone_name=str(spec.get("timezone_name") or "UTC"),
                created_by=str(spec.get("created_by") or "heartbeat"),
                reason=str(spec.get("reason") or notice.get("why") or "")))
        except Exception as exc:
            log.warning("an \"other\" could not be put on the calendar; told now", exc_info=True)
            said = self.outlet.send(notice)
            return dict(said, why=f"it could not be put on the calendar ({exc})")
        return {"how": "on the calendar at its time", "task": created.id, "at": when.isoformat()}

    def _merge_reminder(self, target: str, entry: Dict[str, Any], notice: Dict[str, Any]) -> Dict[str, Any]:
        """INTO A TIMED REMINDER (the user, 2026-11-22, section 4: "the mandatory one is never dropped and keeps its
        time; a work notification about the SAME thing merges into it (the reminder carries the work's result), or,
        once the reminder went out, arrives as a follow-up in that card's own thread")."""
        store = getattr(self.scheduler, "store", None)
        task = store.get(target) if store is not None else None
        words = (notice.get("say") or notice.get("text") or notice.get("title") or "").strip()
        if task is None or task.status in ("cancelled", "failed", "closed"):
            said = self.outlet.send(notice)
            return dict(said, why="the reminder it was about is gone: told on its own")
        if task.status == "pending":
            payload = dict(task.task_payload or {})
            metadata = dict(task.metadata or {})
            # THE LATEST RESULT ALONE (the user, 2026-11-25: three near-identical "From your agent's work" parts - "怎么3个
            # 基本一模一样的信息" - then "为什么不直接用最新的来替代呢"): the reminder's own words kept apart, once; after
            # them the newest result only - what came before it is in the Work tab and the Instructions still.
            base_message = str(metadata.get("carried_base_message") or payload.get("message") or task.description or "")
            base_description = str(metadata.get("carried_base_description") or task.description or base_message)
            carries = [{"entries": notice["entries"], "decision": notice["decision"], "words": words[:1500],
                        "at": self.clock().isoformat()}]
            carried = "\n\n".join(self.words("From your agent's work: {0}", str(one.get("words") or ""))
                                  for one in carries)
            payload["message"] = f"{base_message}\n\n{carried}".strip()
            metadata.update(carries=carries, carried_base_message=base_message,
                            carried_base_description=base_description)
            store.update(target, description=f"{base_description}\n\n{carried}".strip(),
                         task_payload=payload, metadata=metadata)
            self.store.append(SENT, {"id": new_id("sn"), "at": self.clock().isoformat(), "notification": "", "how": "into reminder",
                                     "reminder": target, "notice": notice["id"], "entries": notice["entries"],
                                     "project": notice.get("project") or "", "todos": notice.get("todos") or [],
                                     "title": _clip(notice.get("title"), 200), "words": _clip(words, 1500)})
            return {"how": "merged into the reminder", "reminder": target, "keeps_its_time": task.scheduled_at.isoformat()}
        # TOLD ALREADY: a follow-up in that reminder's own card - the reminder the event it is about.
        notice = dict(notice, context=_context.with_event(dict(notice.get("context") or {}), task))
        card = self._card_of_task(target)
        if card:
            return self._follow_up_or_card(card, notice, why="the reminder it is about was told already")
        said = self.outlet.send(notice)
        return dict(said, why="the reminder was told already and its card is not found: told on its own")

    def _card_of_task(self, task_id: str) -> str:
        db = getattr(self.notifications, "db", None)
        if db is None:
            return ""
        try:
            row = db.query_one("SELECT id FROM notifications WHERE json_valid(metadata) AND "
                               "json_extract(metadata, '$.task_id') = ? ORDER BY created_at DESC LIMIT 1", (task_id,))
        except Exception:
            return ""
        return str(row["id"]) if row else ""

    def _merge_notice(self, target: str, notice: Dict[str, Any]) -> Dict[str, Any]:
        if target.startswith("rp_"):
            found = {}

            def merge(queue: List[Dict[str, Any]]) -> None:
                for item in queue:
                    if item["id"] == target:
                        item["entries"] = list(dict.fromkeys(list(item.get("entries") or []) + notice["entries"]))
                        item["todos"] = list(dict.fromkeys(list(item.get("todos") or []) + notice["todos"]))
                        item["say"] = "\n".join(filter(None, [item.get("say"), notice.get("say")
                                                              or notice.get("text")]))
                        item["merged"] = list(item.get("merged") or []) + [notice["decision"]]
                        found["yes"] = True
            self.store.change(QUEUE, [], merge)
            if found:
                return {"how": "merged into what waits for the report", "into": target}
            return self._keep_for_report(notice)
        return self._follow_up_or_card(target, notice, why="about the same thing as an earlier notice")

    def _follow_up_or_card(self, card: str, notice: Dict[str, Any], why: str) -> Dict[str, Any]:
        words = (notice.get("say") or notice.get("text") or "").strip()
        follow = self.outlet.follow_up
        open_card = False
        if follow is not None:
            try:
                open_card = bool(follow(card, f"{notice.get('title') or ''}\n{words}".strip()))
            except Exception:
                log.warning("a follow-up could not be put in its card's thread", exc_info=True)
        if open_card:
            self.store.append(SENT, {"id": new_id("sn"), "at": self.clock().isoformat(), "notification": card, "how": "follow_up",
                                     "notice": notice["id"], "entries": notice["entries"],
                                     "project": notice.get("project") or "", "todos": notice.get("todos") or [],
                                     "things": sorted(things_of(notice)),
                                     "title": _clip(notice.get("title"), 200), "words": _clip(words, 1500)})
            return {"how": "follow_up", "notification": card, "why": why}
        said = self.outlet.deliver(dict(notice, title=self.words("Follow-up: {0}", notice.get("title") or ""),
                                        follow_up_of=card))
        return dict(said, why=f"{why} - its card is closed: a card of its own")

    # == THE DAILY REPORT ============================================================================================
    def next_report(self, now: datetime) -> Optional[datetime]:
        """WHEN THE NEXT REPORT COMES - with the next summary, about (summaries.py `next_time`); None without them."""
        summaries = self.summaries
        if summaries is None:
            return None
        try:
            return summaries.next_time(now)
        except Exception:
            log.debug("the next summary's time could not be read", exc_info=True)
            return None

    def report_with_summary(self, which: str, day: str, now: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
        """THE REPORT AT A SUMMARY'S TIME (the user, 2026-11-23: "每日汇报和summary用同一个时间，改成每天2次 ... summary
        写完之后后面跟汇报"): made once for that summary of that day - the issue since the last one, KEPT, NOT TOLD:
        the summary is told first, the report right after it (`tell_report`). None when it was made already or there is
        nothing since the last one."""
        now = (now or self.clock()).astimezone(timezone.utc)
        mark = f"{which}:{day}"
        if str(self.store.read(STATE, {}).get("report_for") or "") == mark:
            return None
        self.store.change(STATE, {}, lambda kept: kept.update(report_for=mark))
        return self.make_report(now, why=f"after the {which} summary", tell=False)

    def make_report(self, now: Optional[datetime] = None, why: str = "asked for", tell: bool = True
                    ) -> Optional[Dict[str, Any]]:
        """THE REPORT: everything since the last one - an issue kept, its page made when opened, told in a card."""
        now = (now or self.clock()).astimezone(timezone.utc)
        state = self.store.read(STATE, {})
        since = str(state.get("last_report_at") or (now - timedelta(days=1)).isoformat())
        gathered = self._gather(since, now)
        if not any(gathered.values()):
            self.store.change(STATE, {}, lambda kept: kept.update(last_report_at=now.isoformat()))
            return None
        issue = _report.make_issue(self.store, gathered, since, now, why)
        self.store.change(STATE, {}, lambda kept: kept.update(last_report_at=now.isoformat(), last_issue=issue["id"]))
        if tell:
            self.tell_report(issue)
        return issue

    def tell_report(self, issue: Dict[str, Any]) -> Dict[str, Any]:
        """An issue told: one card in the side panel, the whole report laid out in it."""
        counts = issue.get("counts") or {}
        title = self.words("Your report: {0} to know, {1} waiting for you", counts.get("for_you", 0),
                           counts.get("waits", 0))
        lines = [f"- {self.words(name)}: {counts.get(key, 0)}" for key, name in _report.SECTIONS
                 if counts.get(key)]
        # THE WHOLE REPORT IN THE CARD (the user, 2026-11-23: "summaries 还是要整个展开，而不是让我open the
        # report"): each section with its things, laid out in the side panel; the counts' lines no longer.
        sections = self.card_sections(issue)
        said = self.outlet.deliver({"id": new_id("nt"), "decision": "report", "entries": [f"report:{issue['id']}"],
                                    "title": title, "say": title if sections else "\n".join(lines),
                                    "builtin": "summary",
                                    "summary": True, "daily_report": {"issue": issue["id"], "sections": sections},
                                    "why": self.words("The report at its time.")})
        issue["told"] = said.get("notification") or ""
        return said

    def card_sections(self, issue: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """AN ISSUE AS ITS CARD LAYS IT OUT (the user, 2026-11-23: "summaries 还是要整个展开"): each section that has
        things, with them - for a card told now, and one told before that asks for it (/api/notify/report/card)."""
        if not isinstance(issue, dict):
            return []
        parts = issue.get("sections") or {}
        # WHAT STILL WAITS FOR AN ANSWER, ANSWERED IN THE CARD (the user, 2026-11-23: "我在panel上就要能打开reply什么
        # 的"): a thing of it still waiting has its approval's whole words and its yes and no - as it is now, so one
        # answered since has none; found by its title for an issue made before they were kept with it.
        waiting: Dict[str, Dict[str, Any]] = {}
        if callable(self.waiting_for_user):
            try:
                waiting = {str(one.get("title") or ""): dict(one["approval"]) for one in self.waiting_for_user() or []
                           if isinstance(one.get("approval"), dict) and one["approval"].get("key")}
            except Exception:
                log.info("what waits could not be read for a card", exc_info=True)
        known = self._known_projects()

        def laid(one: Dict[str, Any]) -> Dict[str, Any]:
            # ITS PROJECT, FOR THE CARD TO GROUP BY (the user, 2026-11-24: "waiting for you 这里好几个同一项目的，能不能在
            # report的时候把它们group, 我可以expand"): as kept, or found for an issue made before it was kept with it.
            one = self._projected(one, known)
            out = {"title": _clip(one.get("title") or one.get("text"), 200),
                   "text": _clip(one.get("text") if one.get("text") != one.get("title") else "", 600),
                   "project": _clip(one.get("project"), 80), "project_id": str(one.get("project_id") or ""),
                   **({"about": _clip(one.get("about"), 160)} if one.get("about") else {}),
                   # its Opens by kind and name - what each is, opened from the issue kept, never from the page
                   # (2026-11-24: "这个怎么没有open program list之类的东西可以让我打开")
                   **({"opens": [{"kind": str(o.get("kind") or ""), "label": _clip(o.get("label"), 120)}
                                 for o in one["opens"] if isinstance(o, dict)][:_context.MOST_OPENS]}
                      if isinstance(one.get("opens"), list) and one["opens"] else {}),
                   "why": _clip(one.get("why"), 300)}
            approval = waiting.get(str(one.get("title") or ""))
            if approval:
                out["approval"] = approval
                if approval.get("shown"):          # what it answers and the letter in short; the whole under Open
                    out["text"] = str(approval["shown"]).strip()[:900]     # its two lines kept
            return out
        out = []
        for key, name in _report.SECTIONS:
            if not parts.get(key):
                continue
            items = [laid(one) for one in parts.get(key) or []]
            # each project two or more share, folded under its title (report.py `project_groups`); the items stay
            # in their places - a group names its items by them
            out.append({"key": key, "title": self.words(name), "items": items,
                        "groups": _report.project_groups(items)})
        return out

    # -- each thing's project ------------------------------------------------------------------------------------------
    def _known_projects(self) -> Dict[str, Dict[str, Any]]:
        """THE PROJECTS A REPORT'S THINGS MAY BE OF: by id - its title, the names it is known by (its title, and its
        aliases where the picture keeps any) and the one it was joined into, if it was."""
        if self.pictures is None:
            return {}
        try:
            rows = self.pictures.projects() or []
        except Exception:
            log.debug("the projects could not be read for the report", exc_info=True)
            return {}
        out: Dict[str, Dict[str, Any]] = {}
        for row in rows:
            ident = str(row.get("id") or "")
            if not ident:
                continue
            title = str(row.get("title") or "").strip()
            names = [title] + [str(one).strip() for one in row.get("aliases") or [] if str(one).strip()]
            out[ident] = {"title": title, "names": [one for one in names if one],
                          "into": str(row.get("joined_into") or "")}
        return out

    @staticmethod
    def _projected(one: Dict[str, Any], known: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        """A THING OF THE REPORT WITH ITS PROJECT'S ID AND TITLE (the user, 2026-11-24: "waiting for you 这里好几个
        同一项目的，能不能在report的时候把它们group"), when it is known - never guessed:
          1. the project it carries (`project_id`: its entry's, its to-do's, its held thing's work), when it is one
             of the projects (one joined into another: that one);
          2. else the project whose title its "project" is, word for word (one only);
          3. else the one project whose title - or an alias - is in its title, its words or what it is about, as a
             whole word, in any case; two or more found there: none.
        A copy; a thing with none found is as it was, with no project id."""
        out = dict(one)
        if not known:
            return out

        def final(ident: str) -> str:
            seen = set()
            while ident in known and known[ident]["into"] and ident not in seen:
                seen.add(ident)
                ident = known[ident]["into"] if known[ident]["into"] in known else ident
            return ident if ident in known else ""

        ident = final(str(one.get("project_id") or "").strip())
        out.pop("project_id", None)           # one no project has (gone since): found again, or none
        if not ident:
            named = str(one.get("project") or "").strip().casefold()
            same = {final(key) for key, project in known.items() if named and named in
                    {name.casefold() for name in project["names"]}} - {""}
            ident = next(iter(same)) if len(same) == 1 else ""
        if not ident:
            ident = _project_in_words(" \n ".join(str(one.get(key) or "") for key in ("title", "text", "about")),
                                      known, final)
        if ident:
            out["project_id"] = ident
            out["project"] = known[ident]["title"] or str(one.get("project") or "")
        return out

    def _gather(self, since: str, now: datetime) -> Dict[str, List[Dict[str, Any]]]:
        out: Dict[str, List[Dict[str, Any]]] = {key: [] for key, _name in _report.SECTIONS}
        # FOR YOU TO KNOW: what waited for the report, read again right before it is made.
        queue = self.store.change(QUEUE, [], lambda kept: [kept.pop() for _ in range(len(kept))][::-1])
        kept = []
        for item in queue:
            needed, why, note = self.outlet.still_needed(item)
            if not needed:
                self.outlet.hold(item, "not needed", why)
                continue
            if note:
                item["say"] = (str(item.get("say") or "") + "\n" + note).strip()
            kept.append(item)
        for ident, why in self.outlet.check_report(kept).items():
            item = next(one for one in kept if one["id"] == ident)
            self.outlet.hold(item, "not needed", why)
            kept.remove(item)
        out["for_you"] = [{"title": one.get("title"), "text": one.get("say") or one.get("text"),
                           "project": one.get("project_title"), "project_id": one.get("project") or "",
                           "at": one.get("at"),
                           # the to-do it is about (the user, 2026-11-23: "所有的event你得给我context")
                           "about": str((one.get("context") or {}).get("todo_text") or "")
                           if isinstance(one.get("context"), dict) else "",
                           "where": self._where_of(one), "why": one.get("why"),
                           # WHAT IT NAMES, AN OPEN EACH IN THE REPORT TOO (the user, 2026-11-24: "这个怎么没有open
                           # program list之类的东西可以让我打开" - a thing of the report named the project's spreadsheet):
                           # its context's, opened only from the issue kept (/api/notify/open with its section, item).
                           "opens": [dict(o) for o in ((one.get("context") or {}).get("opens") or [])
                                     if isinstance(o, dict)][:_context.MOST_OPENS]
                           if isinstance(one.get("context"), dict) else []} for one in kept]
        # WAITING FOR YOU.
        if callable(self.waiting_for_user):
            try:
                out["waits"] += [dict(one) for one in self.waiting_for_user() or []]
            except Exception:
                log.warning("what waits for the user could not be read for the report", exc_info=True)
        out["waits"] += [{"title": self.words("Done already? {0}", one.get("text") or ""),
                          "project": one.get("project_title"), "project_id": one.get("project") or "",
                          "at": (one.get("asked") or [""])[-1],
                          "where": one.get("where"), "why": self.words("Asked, not answered yet.")}
                         for one in self.asks.waiting()]
        # DONE BY THE AGENT: its work's reports, and what it did on its own.
        for entry in (self.handoff.entries(("deliverable", "not_done"), since=since)
                      if self.handoff is not None else []):
            if entry.get("kind") == "not_done":
                # STOPPED BY THE REVIEWER: not done, for the user - with the work instruction written for them.
                out["waits"].append({"title": f"{entry.get('project_title') or ''}: "
                                              f"{entry.get('status') or 'not done, for the user'}".strip(": "),
                                     "text": _clip(entry.get("summary"), 600), "project": entry.get("project_title"),
                                     "project_id": entry.get("project") or "", "at": entry.get("at"), "where": str(entry.get("instruction") or ""),
                                     "why": "; ".join(str(one) for one in ((entry.get("stopped") or {}).get(
                                         "reasons") or [])[:2]) if isinstance(entry.get("stopped"), dict) else ""})
                continue
            line = {"title": f"{entry.get('project_title') or ''}: {entry.get('status') or ''}".strip(": "),
                    "text": "\n".join(filter(None, ["; ".join(_clip(one.get("text"), 160) for one in entry.get(
                        "items") or [] if isinstance(one, dict)), _clip(entry.get("summary"), 600)])),
                    "project": entry.get("project_title"), "project_id": entry.get("project") or "",
                    "at": entry.get("at"),
                    "where": "; ".join(filter(None, [str(one.get("where") or "") for one in entry.get(
                        "deliverable") or [] if isinstance(one, dict)])) or str(entry.get("where") or "")}
            left = [str(one) for one in entry.get("left") or [] if str(one).strip()]
            if left or entry.get("status") in ("needs the user", "draft ready"):
                out["waits"].append(dict(line, why=self.words("Left for you: {0}", "; ".join(left))
                                         if left else entry.get("status")))
            if entry.get("status") != "needs the user":
                out["done"].append(line)
        quiet: List[Dict[str, Any]] = []
        if callable(self.did_since):
            try:
                for one in self.did_since(since) or []:
                    line = {"title": one.get("title"), "text": one.get("detail") or "", "at": one.get("at"),
                            # where it came from (heartbeat, project_round ...) - not a project: its project
                            # found from its words, if one is named there (`_projected`)
                            "why": one.get("why") or "", "project": "", "source": one.get("source") or ""}
                    # WHAT WAS ASKED AND NEVER ANSWERED, SAID ONCE WHERE IT BELONGS (the user, 2026-12-03: "在下一次报告里
                    # 明确告诉你一次'这件事搁下了'"): set aside till before its deadline, or let go - not "done".
                    if one.get("kind") == RECOMMENDATION_KEPT:
                        # A RECOMMENDATION THE USER HAD MOVED ON FROM (heartbeat/judgment/look.py): its own section.
                        out["recommended"].append(dict(line, url=one.get("ref") or ""))
                        continue
                    (quiet if one.get("kind") in UNANSWERED_KINDS else out["done"]).append(line)
            except Exception:
                log.warning("what the agent did could not be read for the report", exc_info=True)
        # TOLD SINCE THE LAST ONE.
        out["told"] = [{"title": one.get("title"), "project": one.get("project_title"),
                        "project_id": one.get("project") or "", "at": one.get("at"),
                        "why": self.words("A follow-up in an earlier card.") if one.get("how") == "follow_up"
                        else (self.words("Carried by the reminder at its time.") if one.get("how") == "into reminder"
                              else "")}
                       for one in self.store.lines(SENT, since=since) if one.get("decision") != "report"]
        # UNCONFIRMED: never told again.
        out["unconfirmed"] = quiet + self._unconfirmed(since)
        # NOT TOLD, AND WHY.
        out["not_told"] = [{"title": one.get("title") or one.get("entry_title"), "text": one.get("say")
                            or one.get("entry_text"), "project": one.get("project_title"),
                            "project_id": one.get("project") or "", "at": one.get("at"),
                            "why": one.get("why")} for one in self.store.lines(DECISIONS, since=since)
                           if one.get("decision") == "drop"]
        out["not_told"] += [{"title": one.get("title"), "text": one.get("text"), "project": one.get("project_title"),
                             "project_id": one.get("project") or "", "at": one.get("at"), "why": f"{self.words(_HELD_WORDS.get(one.get('how'), 'Not told'))}: "
                                                         f"{one.get('why') or ''}"}
                            for one in self.store.lines(HELD, since=since) if one.get("how") != "report"]
        # EACH THING WITH ITS PROJECT, WHEN IT IS KNOWN (the user, 2026-11-24: "waiting for you 这里好几个同一项目的，能不能
        # 在report的时候把它们group, 我可以expand"): its own, else found from what it has (`_projected`) - grouped by.
        known = self._known_projects()
        return {key: [self._projected(one, known) for one in items] for key, items in out.items()}

    @staticmethod
    def _where_of(item: Dict[str, Any]) -> str:
        made = [str(one.get("where") or "") for one in item.get("made") or [] if isinstance(one, dict)]
        return "; ".join(one for one in made if one)

    def _unconfirmed(self, since: str) -> List[Dict[str, Any]]:
        out = []
        if self.pictures is None:
            return out
        try:
            projects = self.pictures.projects()
        except Exception:
            return out
        for project in projects:
            structured = (self.pictures.picture(project["id"]) or {}).get("structured") or {}
            for todo in structured.get("todos") or []:
                if isinstance(todo, dict) and todo.get("state") == "unconfirmed" \
                        and str(todo.get("since") or "") >= since:
                    out.append({"title": todo.get("text"), "project": project.get("title"),
                                "project_id": project.get("id") or "",
                                "at": todo.get("since"), "where": todo.get("where"),
                                "why": todo.get("set_by") or self.words("Nothing shows it done, and it was not "
                                                                         "confirmed.")})
        return out

    # -- the page ------------------------------------------------------------------------------------------------------
    def issues(self) -> List[Dict[str, Any]]:
        return self.store.issues()

    def page(self, issue_id: str = "") -> str:
        issues = self.store.issues()
        ident = issue_id or (issues[0]["id"] if issues else "")
        issue = self.store.issue(ident) if ident else None
        if issue is None and issues:
            # "latest" - a summary's link made before the issue it would open (summaries.py) - or one let go: the latest.
            issue = self.store.issue(issues[0]["id"])
        if issue is None:
            return _report.empty_page(self.words, self.language())
        # An issue made before its things were kept with their projects: found for the page as the card finds them.
        known = self._known_projects()
        issue = dict(issue, sections={key: [self._projected(one, known) if isinstance(one, dict) else one
                                            for one in items or []]
                                      for key, items in (issue.get("sections") or {}).items()})
        return _report.page(issue, issues, self.words, self.language())

    def open_report(self, issue_id: str = "") -> bool:
        """THE REPORT OPENED (from the side panel): the main window at its Report panel (the user, 2026-12-03: "你把report
        做成一个panel"), at that issue or the latest - no longer a page of its own in the browser."""
        if not callable(self.open_url):
            return False
        from urllib.parse import quote
        return bool(self.open_url("/#dailyreport" + (f"={quote(issue_id, safe='')}" if issue_id else "")))

    # -- what it is doing, for a look -----------------------------------------------------------------------------------
    def view(self) -> Dict[str, Any]:
        state = self.store.read(STATE, {})
        return {"last_batch": state.get("last_batch") or {}, "last_report_at": state.get("last_report_at") or "",
                "queue": [{key: one.get(key) for key in ("id", "title", "project_title", "at")} for one in self.queue()],
                "others_waiting": len(self.store.others_waiting()),
                "asks": [{key: one.get(key) for key in ("id", "state", "text", "project_title", "asked")}
                         for one in self.asks.asks().values()],
                "decisions": self.store.lines(DECISIONS)[-30:], "issues": self.store.issues()[:10]}


_HELD_WORDS = {"not needed": "No longer needed", "duplicate": "Told already", "off": "Not told"}


def _local(value: Any) -> str:
    from ...common.times import shown
    when = moment(value)
    return shown(when) if when else ""


#: A project's name looked for in a thing's words only when it is at least this long (a short one is in too much).
LEAST_NAME = 3


def _project_in_words(words: str, known: Dict[str, Dict[str, Any]], final: Callable[[str], str]) -> str:
    """The one project whose name is in these words as a whole word (no letter or digit just before or after it - so
    "org.lumenwick?" has "Lumenwick"), in any case; "" when none is, or two or more are."""
    if not words.strip():
        return ""
    found = set()
    for ident, project in known.items():
        for name in project["names"]:
            if len(name) < (LEAST_NAME if name.isascii() else 2):
                continue
            if re.search(r"(?<![0-9A-Za-z])" + re.escape(name) + r"(?![0-9A-Za-z])", words, re.IGNORECASE):
                found.add(final(ident) or ident)
                break
    return next(iter(found)) if len(found) == 1 else ""


def project_in_payload(payload: Any) -> str:
    """THE PROJECT A HELD THING CARRIES (agent/approvals.py approvals_held.payload - a work's question: its
    "work_stage" project; a project round's reminder: its "project"), "" when it carries none. For the report to group
    it by (the user, 2026-11-24: "waiting for you 这里好几个同一项目的，能不能在report的时候把它们group")."""
    if isinstance(payload, str):
        try:
            payload = json.loads(payload or "{}")
        except ValueError:
            return ""
    if not isinstance(payload, dict):
        return ""
    for place in (payload, payload.get("work_stage"), payload.get("args"), payload.get("context")):
        if isinstance(place, dict) and isinstance(place.get("project"), str) and place["project"].strip():
            return place["project"].strip()
    return ""


__all__ = ["NotificationModel", "project_in_payload", "LOOK_SECONDS", "SETTLE_SECONDS", "STALE_HOURS", "fallback"]
