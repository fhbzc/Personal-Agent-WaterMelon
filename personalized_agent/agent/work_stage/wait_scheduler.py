"""THE WAIT SCHEDULER (the user, 2026-12-01: "work stage里的等待调度器和线程管理器 ... 分开"): what each thing waits on, and
what becomes of it - apart from the work stage's thread manager, which runs the sessions (agent/work_stage/stage.py).

- KEPT: the waits a session set (`take_now`, the moment it sets one; `take_waits`, from its run's report), kept on its
  thing too (`_thing_waiting`); what a session said came of them (`take_done` - and `done_now`, as it says it).
- ONLY THE WORK STEP JUDGES (the user, 2026-12-01: "等待调度器就负责查有没有到了的，有的话直接唤醒工作步骤，然后工作步骤结束
  唤醒会话。会话结束之后看看需不需要继续等待"): what may have come (its day; a reply on the Agents Society; the waiting
  check's look) is told to the work step to judge (`_may_have_come`) - its thing OPENED by it, the wait over and its session carried
  on by the round (`opened`, `_came`), every part at once, the rest set waiting again by the session if needed; timed
  out - followed up, then the user asked once, then a weak no; its thing done or closed - ended.
- AN ARRIVAL SEEN ELSEWHERE (`arrived` - a Society letter answering the work's own); THE USER'S ANSWER ON A WAIT
  (`answered`).
- NO WAIT BROUGHT BACK BY ITSELF (the user, 2026-12-05: "删掉"): a session that ends waiting on others and sets no
  new wait no longer has the wait that last came set going again ("an arrival that was not it", 2026-11-26) - every
  time it did, what had come had come (a reply from the one waited on, the user's word) and its session waited on
  something else; a thing left waiting is still looked at by the waiting check (agent/things/hanging.py).

Its only ways to the thread manager: `wake(wait, words)` - this thing's session woken with these words - and, the other
way, the waits store the thread manager asks whether a to-do waits (`waits.of_todo`). Everything else it is given as
ports: the clock, the change log, the things, the user's question, the record of what was worked.
"""

from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, Optional

from ...common.times import shown as time_shown
from . import waits as _waits

log = logging.getLogger(__name__)


def _clip(text: Any, most: int) -> str:
    said = " ".join(str(text or "").split())
    return said if len(said) <= most else said[: most - 1].rstrip() + "…"


class WaitScheduler:
    """The waits: kept, looked at, ended - the sessions woken through `wake`."""

    def __init__(self, waits: _waits.Waits, db: Callable[[], Any], clock: Callable[[], datetime], wake: Callable[..., None],
                 woken: Callable[[str, str], None], log_change: Callable[..., None],
                 worked: Callable[[str, Dict[str, Any]], None], enabled: Callable[[], bool],
                 things: Callable[[], Any], ask: Callable[[], Any],
                 news: Optional[Callable[[str, str], None]] = None,
                 came_note: Optional[Callable[[str, str], None]] = None) -> None:
        #: `db()`, `things()` - (thing_of, thing_waits) - and `ask()`: as the work stage holds them NOW (each set after it
        #: is made).
        self.waits, self._db, self.clock = waits, db, clock
        self._wake, self._woken, self._log, self.worked, self.enabled = wake, woken, log_change, worked, enabled
        self._things, self._ask = things, ask
        #: `news(thing, why)`: WHAT MAY HAVE COME, FOR THE WORK STEP TO JUDGE - its thing marked (never opened) and a
        #: round begun; `came_note(thing, words)`: what came, for its session when the round carries it on.
        self._news, self._came_note = news, came_note
        self._lock = threading.RLock()

    @property
    def db(self) -> Any:
        return self._db()

    @property
    def thing_of(self) -> Any:
        return self._things()[0]

    @property
    def thing_waits(self) -> Any:
        return self._things()[1]

    @property
    def ask(self) -> Any:
        return self._ask()

    def answered(self, wait_id: str, answer: str) -> bool:
        """THE USER'S ANSWER ON A WAIT THAT TIMED OUT: the wait over, the session woken with their words at once."""
        wait = self.waits.get(str(wait_id or "")) if wait_id else None
        if wait is None or wait.get("state") not in _waits.ACTIVE:
            return False
        self.waits.update(wait["id"], _waits.ANSWERED, answer=answer[:2000], ended_at=self.clock().isoformat())
        self._wake(wait, f"THE USER ANSWERED about the wait for {wait.get('for')}: \"{answer[:1500]}\". Go on as "
                         "they say: wait longer (set_waiting again), follow it up, or leave it.")
        return True

    def done_now(self, said: Dict[str, Any], project: str) -> int:
        """WHAT A SESSION SAYS CAME OF ITS WAIT, AT THE MOMENT IT SAYS IT (`waiting_done`): as `take_done` would at its
        report - its panel changing now, not when the run ends."""
        return self.take_done({"project": project, "waits_done": [said]})

    def look(self, now: datetime) -> Dict[str, int]:
        """EACH WAIT LOOKED AT, cheaply, in code: come - its session woken at once; timed out - woken to follow it up
        as work.md says; still nothing after the follow-up - the user asked once; that unanswered - a weak no."""
        out = {"arrived": 0, "followed_up": 0, "asked": 0, "weak_no": 0}
        for wait in self.waits.active():
            try:
                found = self.waits.arrival(wait, self.db, now)
            except Exception:
                log.debug("a wait's arrival could not be looked for", exc_info=True)
                found = ""
            project, what = str(wait.get("project") or ""), _clip(wait.get("for"), 160)
            if found:
                # SEEN IN CODE (its day; a reply on the Agents Society): told to the work step, which judges (the user,
                # 2026-12-01: "等待调度器就负责查有没有到了的，有的话直接唤醒工作步骤") - once
                if str(wait.get("news_of") or "") != found:
                    self.waits.update(wait["id"], wait.get("state"), news_of=found, news_at=now.isoformat())
                    self._may_have_come(wait, found)
                    out["arrived"] += 1
                continue
            # ITS THING TELLS (v4-light): done or closed - the wait ended; OPEN - judged to need its work again (what it
            # waited for came, or something changed: the work step, the user) - the wait over and its session carried
            # on. Its status, never the woken mark the work step clears when it has taken it (the user, 2026-12-01:
            # the mark gone before this look, the session never woke).
            thing = self._thing(wait)
            if thing is not None:
                status = str(thing.get("status") or "")
                if status in ("done", "closed"):
                    self.waits.update(wait["id"], _waits.ENDED, ended_at=now.isoformat(),
                                      ended_why=f"its thing was {status}")
                    continue
                # ASKING THE USER IS NOT WORK TO DO (the user, 2026-12-01: "可以的" - the waiting check asking "wait
                # longer?" ended the wait before they answered): open but unsure - the wait goes on till they answer
                if status == "open" and str(thing.get("class") or "") == "unsure":
                    continue
                if status == "open":
                    woken = str(thing.get("woken_at") or "") > str(wait.get("begun") or "")
                    why = str((thing.get("woken_why") if woken else "") or thing.get("why")
                              or "judged to need its work again")
                    self._came(wait, why, now, wake=True)
                    out["arrived"] += 1
                    continue
                # Not come: what to do of it is the waiting check's (agent/things/hanging.py) - remind, follow up,
                # ask - not this look's own follow-up besides.
                continue
            until = _waits._at(wait.get("until"))
            state = wait.get("state")
            if state == _waits.WAITING and until is not None and now >= until:
                later = now + timedelta(hours=_waits.FOLLOW_UP_HOURS)
                self.waits.update(wait["id"], _waits.FOLLOWED_UP, followed_up_at=now.isoformat(),
                                  first_until=wait.get("until"), until=later.isoformat())
                words = _waits.FOLLOW_UP.format(what=what, until=until.astimezone().strftime("%Y-%m-%d %H:%M"))
                if wait.get("follow_up"):
                    words += f" How it said to follow it up: {wait['follow_up']}"
                self._wake(wait, words)
                self._log(project, f"The wait for {what} timed out: its work session follows it up as work.md says",
                          ref=str(wait.get("todo") or ""))
                out["followed_up"] += 1
            elif state == _waits.FOLLOWED_UP and until is not None and now >= until:
                question = (f"Still nothing of {what}" + (f" from {wait['from']}" if wait.get("from") else "")
                            + f" for “{_clip(wait.get('text') or wait.get('for'), 120)}”, followed up already. "
                              "Should your agent wait longer, or leave it?")
                held = ""
                if self.ask is not None:
                    try:
                        held = str(self.ask(question, "a wait that timed out, followed up already", {
                            "project": project, "todo": wait.get("todo"), "text": wait.get("text") or "",
                            "wait": wait["id"], "ask": "decide", "choices": ["Wait longer", "Leave it"]}) or "")
                    except Exception:
                        log.warning("a wait's question could not be asked", exc_info=True)
                self.waits.update(wait["id"], _waits.ASKED, asked_at=now.isoformat(), held=held, question=question)
                self._log(project, f"The wait for {what} is still open after its follow-up: the user was asked once - "
                                   f"{question}", ref=str(wait.get("todo") or ""))
                out["asked"] += 1
            elif state == _waits.ASKED:
                asked = _waits._at(wait.get("asked_at"))
                if asked is not None and now - asked >= timedelta(days=_waits.ANSWER_DAYS):
                    # UNANSWERED: A WEAK NO (the user, 2026-11-22) - not done, unconfirmed, never asked again.
                    self.waits.update(wait["id"], _waits.WEAK_NO, ended_at=now.isoformat())
                    self.worked(str(wait.get("todo") or ""), {
                        "at": now.isoformat(), "result": "not done - no answer on its wait, a weak no",
                        "text": wait.get("text") or "", "by": "wait"})
                    self._log(project, f"No answer on the wait for {what}: a weak no - not done, unconfirmed",
                              ref=str(wait.get("todo") or ""), source="wait ended",
                              data={"todo": wait.get("todo"), "wait": wait["id"], "how": "weak no",
                                    "state": "unconfirmed"})
                    out["weak_no"] += 1
        return out

    def take_done(self, report: Dict[str, Any]) -> int:
        """WHAT A SESSION SAID CAME OF ITS WAITS (`waiting_done`): the parts that came marked - the rest waiting on, its
        thing with them - or the whole wait over (`all`, or every part come), its thing woken."""
        taken = 0
        for said in report.get("waits_done") or []:
            wait = self.waits.of_todo(str(said.get("todo") or ""))
            if wait is None or str(said.get("at") or "") <= str(wait.get("begun") or ""):
                continue                                   # none going, or set again after it was said
            if said.get("taken"):
                continue                                   # taken already, as it was said (`done_now`)
            project = str(report.get("project") or wait.get("project") or "")
            why = str(said.get("why") or "")
            if said.get("all"):
                now = self.clock().isoformat()
                self.waits.update(wait["id"], _waits.ENDED, ended_at=now, ended_why=f"its session: {why}")
                over = True
            else:
                wait = self.waits.parts_came(wait["id"], list(said.get("came") or []), why) or wait
                over = wait.get("state") not in _waits.ACTIVE
            if over:
                self._woken(project, f"its wait is over: {why}")
                self._log(project, f"The wait for {_clip(wait.get('for'), 160)} ended: {why}",
                          ref=str(wait.get("todo") or ""), source="wait ended",
                          data={"todo": wait.get("todo"), "wait": wait["id"], "how": "its session"})
            else:
                self._thing_waiting(wait)
                self._log(project, f"Came of the wait: {', '.join(said.get('came') or [])} - {why}; still waiting on "
                                   + "; ".join(one["label"] for one in _waits.parts_of(wait)),
                          ref=str(wait.get("todo") or ""), source="wait news",
                          data={"todo": wait.get("todo"), "wait": wait["id"]})
            taken += 1
        return taken

    def arrived(self, wait_id: str, seen: str, now: Optional[datetime] = None) -> bool:
        """A WAIT'S ARRIVAL SEEN ELSEWHERE - the Society checker's look at a message as it comes (society/checker.py;
        the user, 2026-11-22, the redesign's sections 15 and 16: a Society message "wakes a waiting task it
        answers"): the wait ended and its session woken at once, as the minute's look does when it sees it. False -
        not waiting (any more), or work sessions switched off (then nothing new begins)."""
        if not self.enabled():
            return False
        now = now or self.clock()
        with self._lock:
            wait = self.waits.get(str(wait_id or ""))
            if wait is None or wait.get("state") not in _waits.ACTIVE:
                return False
            # FOR THE WORK STEP TO JUDGE (the user, 2026-12-01): its thing marked, a round begun - never the wait ended
            # here
            self.waits.update(wait["id"], wait.get("state"), news_of=str(seen or "")[:400], news_at=now.isoformat())
            self._may_have_come(wait, str(seen or "it came")[:400])
        return True

    def opened(self, thing_id: str, why: str, now: Optional[datetime] = None) -> bool:
        """ITS THING OPENED BY THE WORK STEP'S JUDGEMENT (what it waited for came, or something needs its work): the
        wait over NOW, in the round that judged it - the round's handing out carries its session on, told what came
        (`came_note`); nothing woken here. False - no wait going on it."""
        now = now or self.clock()
        with self._lock:
            wait = self.waits.of_todo(str(thing_id or ""))
            if wait is None:
                return False
            self._came(wait, str(why or "")[:400] or "judged to need its work again", now, wake=False)
        return True

    def replaced(self, thing_id: str, why: str, now: Optional[datetime] = None,
                 new: Optional[Dict[str, Any]] = None) -> bool:
        """ITS THING WAITS FOR SOMETHING ELSE NOW, by the work step's judgement (the user, 2026-12-02): the wait it set
        over - nothing woken, nothing followed up; the thing waits on with its new one (`new`, its thing's `waiting`),
        KEPT HERE TOO in its place (the user, 2026-12-04: "一个 wait 分好几部分时，只到了一部分就不要关整个 wait" - "这个
        是要做的": Firefox's half came, the work step said "Google's review alone now", and the wait was ended with
        nothing in its place - its task said "stopped" while it waited on Google). False - none going on."""
        now = now or self.clock()
        with self._lock:
            wait = self.waits.of_todo(str(thing_id or ""))
            if wait is None:
                return False
            self.waits.update(wait["id"], _waits.ENDED, ended_at=now.isoformat(),
                              ended_why=str(why or "")[:400] or "a new wait in its place")
            if isinstance(new, dict) and (new.get("for") or new.get("label")):
                made = self.waits.add(str(wait.get("project") or ""), str(wait.get("project_title") or ""),
                                      str(wait.get("run") or ""), self._wait_of(wait, new, now),
                                      text=str(wait.get("text") or ""))
                self._thing_waiting(made)
        return True

    @staticmethod
    def _wait_of(old: Dict[str, Any], new: Dict[str, Any], now: datetime) -> Dict[str, Any]:
        """A thing's new wait, as the work step wrote it on the thing, made one of the waits kept here - in the old
        one's place: its to-do, its project and its run; one part, as it was said."""
        what = _clip(new.get("for") or new.get("label"), 300)
        label = _clip(new.get("label") or what, _waits.LABEL_MOST)
        on = _waits.on_of(new.get("on"), "", new.get("from"))
        until = _waits._at(new.get("until")) or now + timedelta(days=_waits.DEFAULT_DAYS)
        return {"todo": old.get("todo") or "", "for": what, "from": _clip(new.get("from"), 200), "how": "other",
                "names": [], "label": label,
                "parts": [{"label": label, "for": what, "from": _clip(new.get("from"), 200), "on": on}], "on": on,
                "words": [], "path": "", "file_before": {}, "until": until.isoformat(),
                "check_every_hours": _waits.check_hours(new.get("check_every_hours")), "follow_up": "",
                "set_at": now.isoformat(), "key": f"{old.get('run')}|{now.isoformat()}|{old.get('todo')}",
                "by": "the work step", "replaces": old.get("id") or ""}

    def _may_have_come(self, wait: Dict[str, Any], seen: str) -> None:
        project = self._thing_id(wait) or str(wait.get("project") or "")
        if callable(self._news):
            try:
                self._news(project, f"what it waits for may have come: {_clip(wait.get('for'), 200)} - {seen}")
            except Exception:
                log.warning("what may have come could not be told to the work step", exc_info=True)

    def _came(self, wait: Dict[str, Any], seen: str, now: datetime, wake: bool) -> None:
        """THE WAIT OVER - every part of it: what came said to its session (now, `wake`; else by the round that judged
        it, `came_note`); the parts not said to have come it sets waiting again if they are still needed (the user,
        2026-12-01: "会话结束之后看看需不需要继续等待，需要的话再去等待调度器注册")."""
        project, what = str(wait.get("project") or ""), _clip(wait.get("for"), 160)
        self.waits.update(wait["id"], _waits.ARRIVED, arrived=seen, ended_at=now.isoformat())
        words = _waits.ARRIVED_WORDS.format(what=what, seen=seen)
        parts = _waits.parts_of(wait)
        if len(parts) > 1:
            words += (" It waited in parts: " + "; ".join(one["label"] for one in parts) + ". See which came; for "
                      "those still to come, if still needed, set_waiting again.")
        if wake:
            self._wake(wait, words)
        elif callable(self._came_note):
            try:
                self._came_note(project or self._thing_id(wait), words)   # by its session's project, as it is carried on
            except Exception:
                log.debug("what came could not be kept for its session", exc_info=True)
        self._log(project, f"The wait for {what} ended: {seen}", ref=str(wait.get("todo") or ""),
                  source="wait ended", data={"todo": wait.get("todo"), "wait": wait["id"], "how": "arrived"})

    def take_now(self, wait: Dict[str, Any], project: str, title: str = "", run: str = "") -> int:
        """A WAIT TAKEN THE MOMENT IT IS SET (`set_waiting`; the user, 2026-12-01: "上传之后能不能马上更新 waiting for XX
        的状态" - "可以的"): as `take_waits` would at its report - the same key, so the report takes it no second time."""
        return self.take_waits({"project": project, "project_title": title, "run": run, "waits": [wait],
                                "items": [{"todo": wait.get("todo"), "text": title}]})

    def take_waits(self, report: Dict[str, Any]) -> int:
        """THE WAITS A RUN SET (set_waiting), each taken once: kept, its to-do not worked meanwhile, begun in the
        project's change log ("wait begun")."""
        taken = 0
        known = {str(one.get("key") or "") for one in self.waits.all()}
        project = str(report.get("project") or "")
        for wait in report.get("waits") or []:
            key = f"{report.get('run')}|{wait.get('set_at')}|{wait.get('todo')}"
            if key in known or not project:
                continue
            text = next((str(one.get("text") or "") for one in report.get("items") or []
                         if one.get("todo") == wait.get("todo")), "")
            made = self.waits.add(project, str(report.get("project_title") or ""), str(report.get("run") or ""),
                                  dict(wait, key=key), text=text)
            self._thing_waiting(made)
            self._log(project, f"Waiting for {_clip(wait.get('for'), 160)}"
                               + (f" from {wait['from']}" if wait.get("from") else "")
                               + f" until {time_shown(wait.get('until'))} - “{_clip(text, 100)}” is not worked meanwhile",
                      ref=str(wait.get("todo") or ""), source="wait begun",
                      data={"todo": wait.get("todo"), "wait": made["id"],
                            "waiting": {"for": wait.get("for"), "from": wait.get("from"), "seen_by": wait.get("how"),
                                        "until": wait.get("until")}})
            taken += 1
        return taken

    @staticmethod
    def _thing_id(wait: Dict[str, Any]) -> str:
        """The thing a wait is of: v4-light, its to-do is the thing (th_...); set before it, its to-do's old id (td-...),
        which the app finds as the thing that to-do was brought in as (`thing_of`)."""
        for key in ("todo", "project"):
            said = str(wait.get(key) or "")
            if said.startswith("th_"):
                return said
        said = str(wait.get("todo") or "")
        return said if said.startswith("td-") else ""

    def _thing(self, wait: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        ident = self._thing_id(wait)
        if not ident or self.thing_of is None:
            return None
        try:
            return self.thing_of(ident)
        except Exception:
            log.debug("a wait's thing could not be read", exc_info=True)
            return None

    def _thing_waiting(self, wait: Dict[str, Any]) -> None:
        """A wait its session set kept on its thing too - one list of what waits, the waiting check's and the Work
        panel's (the user, 2026-11-26)."""
        ident = self._thing_id(wait)
        if not ident or self.thing_waits is None:
            return
        try:
            self.thing_waits(ident, {"for": wait.get("for") or "", "from": wait.get("from") or "",
                                     "on": _waits.on_now(wait),
                                     # ITS LABEL AND ITS PARTS, each said short, each on whom it is (2026-12-01)
                                     "label": wait.get("label") or "", "parts": _waits.parts_of(wait),
                                     "seen_by": wait.get("how") or "", "until": wait.get("until") or "",
                                     "check_every_hours": wait.get("check_every_hours") or _waits.CHECK_EVERY_HOURS,
                                     "wait": wait.get("id") or ""})
        except Exception:
            log.warning("a wait could not be kept on its thing", exc_info=True)

__all__ = ["WaitScheduler"]
