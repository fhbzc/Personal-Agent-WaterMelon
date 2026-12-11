"""DONE AWAY FROM THE COMPUTER? - ASKED WHEN THE USER IS NOT BUSY (the user, 2026-11-22, the redesign's sections 27
and 29: "通知评估器可以和之前一样，问，如果我没回答可以再问一次").

A to-do of a work project's picture, still open, its deadline gone by (`GRACE_MINUTES`) with no sign it was done:

  1. ITS OWN EVIDENCE FIRST - the small model shown the facts of now and what was seen on the computer since a while
     before its deadline; the large one when the small cannot tell. Plainly done: set done in the picture, its change
     log says why, nobody asked.
  2. ONE PRECISE ASK at a moment the user is not busy - "done" / "not yet" / "not needed", quick buttons on the card.
  3. NO ANSWER: ONE more ask later, at another not-busy moment, `REASK_HOURS` after (the first card put away).
  4. STILL NONE, `GIVE_UP_HOURS` after that: the to-do UNCONFIRMED in the picture (the work stage skips it, the
     notification model never tells it again), and never asked again - a weak no.

An answer sets the to-do in the picture (done / open / done as not needed) and goes into the project's change log as
the user's word. This replaces the daily agenda's done-check, deleted with the agenda (the user, 2026-11-23: "好的").
One ask per to-do and deadline: a deadline moved is a new one.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from ...common.languages import in_english
from ...models.base import ModelRequest
from .store import ASKS, NotifyStore, moment, new_id, now_iso
from ...common.times import shown as time_shown

log = logging.getLogger(__name__)

TASK = "notify_done_check"
#: NO LONGER RUN (the user, 2026-12-03: "把这套老检查停掉（代码留着）。截止过后的事统一交给工作步骤判断：问不问、什么时候问、问几次"
#: - three "Done already?" cards popped a minute apart, past the notification model, with its own re-ask and give-up by
#: code): a thing whose deadline went by is the work step's to judge (agent/things/ - woken once, its notifications its
#: own). Its code kept; while off, what it still had open is closed once (`retire`).
RUNS = False
#: After its deadline, so long before it is looked at.
GRACE_MINUTES = 60
#: No answer: asked once more after so many hours; still none, unconfirmed so many hours after the second.
REASK_HOURS, GIVE_UP_HOURS = 4.0, 4.0
#: A deadline further back than this is not asked about (an old picture's to-do: left as it is).
LOOK_BACK_DAYS = 7
#: To-dos whose evidence is read in one look, at most (each once).
MOST_CHECKS = 2
#: What was seen is read from so long before the deadline.
SEEN_BEFORE_HOURS = 6
#: The answers, and what each makes of the to-do in the picture.
ANSWERS = {"done": ("done", "Done"), "not_yet": ("open", "Not yet"), "not_needed": ("done", "Not needed")}
SMALL_ROLE, LARGE_ROLE = "fast_reply", "heartbeat"

EVIDENCE_SYSTEM = """You check one to-do of the user's work whose deadline has passed, before the user's personal \
agent asks them whether they did it away from the computer.

You are given the to-do, its deadline, the facts of now, and what was seen on the computer since a while before the \
deadline: the user's states and the words of the windows in front, newest first.

Answer one of three:
- "done": plainly done already - something seen says so directly and about this very to-do (a page showing it sent \
or submitted, the user's own reply). Not enough: that it was likely done, that time passed, that it did not come up.
- "not_done": not done, or nothing says it is.
- "unsure": something points to it being done, but you cannot tell.

Answer with JSON only: {"verdict": "done" | "not_done" | "unsure", "why": "one sentence: what was seen, with when"}"""


def deadline_of(todo: Dict[str, Any]) -> Optional[datetime]:
    """A firm or estimated deadline as a moment (UTC): "YYYY-MM-DD HH:MM" on the computer's clock, a day alone its
    end."""
    deadline = todo.get("deadline") if isinstance(todo.get("deadline"), dict) else {}
    if deadline.get("kind") not in ("firm", "estimate"):
        return None
    text = str(deadline.get("date") or "").strip()
    for shape, whole_day in (("%Y-%m-%d %H:%M", False), ("%Y-%m-%dT%H:%M", False), ("%Y-%m-%d", True)):
        try:
            when = datetime.strptime(text[:16] if not whole_day else text[:10], shape)
        except ValueError:
            continue
        if whole_day:
            when = when.replace(hour=23, minute=59)
        return when.astimezone(timezone.utc)
    return None


class DoneAsks:
    """The asks, their answers and their giving up."""

    def __init__(self, store: NotifyStore, pictures: Any, outlet: Any, models: Any = None,
                 seen_since: Optional[Callable[[datetime], Dict[str, List[str]]]] = None,
                 mark_read: Optional[Callable[[str], Any]] = None,
                 words: Optional[Callable[..., str]] = None,
                 clock: Optional[Callable[[], datetime]] = None) -> None:
        self.store, self.pictures, self.outlet, self.models = store, pictures, outlet, models
        self.seen_since, self.mark_read = seen_since, mark_read
        self.words = words or (lambda text, *values: text.format(*values))
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    # -- kept ----------------------------------------------------------------------------------------------------
    def asks(self) -> Dict[str, Dict[str, Any]]:
        return self.store.read(ASKS, {})

    def _put(self, key: str, ask: Dict[str, Any]) -> None:
        def put(kept: Dict[str, Any]) -> None:
            kept[key] = ask
        self.store.change(ASKS, {}, put)

    def by_id(self, ident: str) -> Tuple[str, Optional[Dict[str, Any]]]:
        for key, one in self.asks().items():
            if one.get("id") == ident:
                return key, one
        return "", None

    # -- what is due -----------------------------------------------------------------------------------------------
    def candidates(self, now: datetime) -> List[Dict[str, Any]]:
        """Each open to-do of a picture whose deadline is gone by, within LOOK_BACK_DAYS, not asked about yet."""
        if self.pictures is None:
            return []
        kept = self.asks()
        out = []
        for project in self.pictures.projects():
            if project.get("joined_into") or project.get("flag"):
                continue
            structured = (self.pictures.picture(project["id"]) or {}).get("structured") or {}
            for todo in structured.get("todos") or []:
                if not isinstance(todo, dict) or todo.get("state") != "open":
                    continue
                due = deadline_of(todo)
                if due is None or due > now - timedelta(minutes=GRACE_MINUTES) \
                        or due < now - timedelta(days=LOOK_BACK_DAYS):
                    continue
                key = f"{project['id']}|{todo.get('id')}|{(todo.get('deadline') or {}).get('date')}"
                if key in kept:
                    continue
                out.append({"key": key, "project": project["id"], "project_title": project.get("title") or "",
                            "todo": str(todo.get("id")), "text": str(todo.get("text") or ""),
                            "where": str(todo.get("where") or ""), "deadline": dict(todo.get("deadline") or {}),
                            "due": due.isoformat()})
        return sorted(out, key=lambda one: one["due"])

    # -- every look ------------------------------------------------------------------------------------------------
    def look(self, not_busy: bool, now: Optional[datetime] = None) -> Dict[str, Any]:
        """The asks looked after: given up, asked again, or a new one asked - one ask at a time, only when the
        user is not busy."""
        now = now or self.clock()
        out: Dict[str, Any] = {"asked": [], "again": [], "unconfirmed": [], "done_seen": []}
        for key, ask in list(self.asks().items()):
            if ask.get("state") != "asking":
                continue
            last = moment((ask.get("asked") or [""])[-1])
            if last is None:
                continue
            if len(ask.get("asked") or []) >= 2:
                if now - last >= timedelta(hours=GIVE_UP_HOURS):
                    if not self._still_open(ask):     # done (or gone) meanwhile: nothing to leave unconfirmed
                        self._put(key, dict(ask, state="closed", closed_why="the to-do is no longer open"))
                        continue
                    self._give_up(key, ask, now)
                    out["unconfirmed"].append(ask["id"])
            elif now - last >= timedelta(hours=REASK_HOURS) and not_busy and not out["asked"] + out["again"]:
                if self._still_open(ask):
                    self._ask(key, ask, again=True, now=now)
                    out["again"].append(ask["id"])
                else:
                    self._put(key, dict(ask, state="closed", closed_why="the to-do is no longer open"))
        # ITS OWN EVIDENCE FIRST, ONCE A TO-DO (a few a look): seen done, or kept to be asked.
        for candidate in self.candidates(now)[:MOST_CHECKS]:
            verdict = self._evidence(candidate, now)
            if verdict.get("verdict") == "done":
                self._done_seen(candidate, verdict)
                out["done_seen"].append(candidate["todo"])
                continue
            self._put(candidate["key"], {"id": new_id("ask"), "state": "to_ask", "asked": [], "cards": [],
                                         **candidate, "evidence": verdict.get("why") or "",
                                         "found_at": now.isoformat()})
        # THEN ASKED, ONE AT A TIME, ONLY AT A MOMENT THEY ARE NOT BUSY - the oldest deadline first.
        if not_busy and not out["again"]:
            waiting = sorted(((key, one) for key, one in self.asks().items() if one.get("state") == "to_ask"),
                             key=lambda pair: str(pair[1].get("due") or ""))
            for key, ask in waiting:
                if not self._still_open(ask):
                    self._put(key, dict(ask, state="closed", closed_why="the to-do is no longer open"))
                    continue
                self._ask(key, dict(ask, state="asking"), again=False, now=now)
                out["asked"].append(ask["id"])
                break
        return out

    def _still_open(self, ask: Dict[str, Any]) -> bool:
        structured = (self.pictures.picture(ask["project"]) or {}).get("structured") or {}
        return any(str(one.get("id")) == ask["todo"] and one.get("state") == "open"
                   for one in structured.get("todos") or [] if isinstance(one, dict))

    def _ask(self, key: str, ask: Dict[str, Any], again: bool, now: Optional[datetime] = None) -> None:
        now = now or self.clock()
        due = moment(ask.get("due"))
        when = due.astimezone().strftime("%Y-%m-%d %H:%M") if due else ""
        text = (ask.get("text") or "")[:160]
        title = self.words("Done already? {0}", text)
        say = self.words("“{0}” ({1}) was due {2}, and nothing on the computer shows it done. Did you do it away "
                         "from the computer?", text, ask.get("project_title") or "", when)
        if again:
            say += "\n" + self.words("(Asked once more - if there is no answer, it is left unconfirmed.)")
            for card in ask.get("cards") or []:
                if self.mark_read is not None:
                    try:
                        self.mark_read(card)              # the first card put away: one card for one question
                    except Exception:
                        log.debug("the first ask's card could not be put away", exc_info=True)
        quick = [{"label": self.words(label), "path": "/api/notify/ask/answer", "body": {"ask": ask["id"], "how": how}}
                 for how, (_state, label) in ANSWERS.items()]
        said = self.outlet.deliver({"id": new_id("nt"), "decision": "ask", "entries": [f"ask:{ask['id']}"],
                                    "project": ask["project"], "project_title": ask.get("project_title") or "",
                                    "todos": [ask["todo"]], "title": title, "say": say, "quick": quick,
                                    "why": self.words("Its deadline went by with no sign it was done.")})
        ask = dict(ask, asked=list(ask.get("asked") or []) + [now.isoformat()],
                   cards=list(ask.get("cards") or []) + ([said["notification"]] if said.get("notification") else []))
        self._put(key, ask)
        self._log(ask, f"Asked the user{' once more' if again else ''} whether “{text}” was done away from the "
                       f"computer (due {when})")

    def _give_up(self, key: str, ask: Dict[str, Any], now: Optional[datetime] = None) -> None:
        """TWICE ASKED, NO ANSWER: unconfirmed in the picture, never asked again (a weak no)."""
        self._put(key, dict(ask, state="unconfirmed", unconfirmed_at=(now or self.clock()).isoformat()))
        for card in ask.get("cards") or []:
            if self.mark_read is not None:
                try:
                    self.mark_read(card)
                except Exception:
                    pass
        self._log(ask, f"Asked twice whether “{ask.get('text')}” was done - no answer: unconfirmed, not asked again",
                  source="picture check")

    def _done_seen(self, candidate: Dict[str, Any], verdict: Dict[str, str]) -> None:
        self._put(candidate["key"], {"id": new_id("ask"), "state": "done_seen", "asked": [], **candidate,
                                     "evidence": verdict.get("why") or "", "by": verdict.get("by") or ""})
        self._log(candidate, f"Its deadline went by; seen done, so not asked: “{candidate['text']}” - "
                             f"{verdict.get('why') or ''}", source="picture check")

    # -- the answer ------------------------------------------------------------------------------------------------
    def answer(self, ident: str, how: str) -> Dict[str, Any]:
        """THE USER'S ANSWER: the to-do set in the picture, their word in its change log."""
        if how not in ANSWERS:
            return {"error": f"not an answer: {how!r}"}
        key, ask = self.by_id(ident)
        if ask is None:
            return {"error": "no such question"}
        if ask.get("state") == "answered":
            return {"answered": ask.get("answer"), "already": True}
        state, label = ANSWERS[how]
        self._put(key, dict(ask, state="answered", answer=how, answered_at=self.clock().isoformat()))
        for card in ask.get("cards") or []:
            if self.mark_read is not None:
                try:
                    self.mark_read(card)
                except Exception:
                    pass
        try:
            self.pictures.append(ask["project"], "user's word",
                                 f"Asked whether “{ask.get('text')}” was done away from the computer: {label}",
                                 words=self.words(label), ref=ask["todo"],
                                 data={"todo": ask["todo"], "answer": how, "state": state})
        except Exception:
            log.warning("the user's answer could not be written into the change log", exc_info=True)
        return {"answered": how, "state": state, "label": self.words(label)}

    # -- the evidence ----------------------------------------------------------------------------------------------
    def _evidence(self, candidate: Dict[str, Any], now: datetime) -> Dict[str, str]:
        """{"verdict": done | not_done, "why", "by"} - the small model, then the large one when it cannot tell.
        Nothing seen, no model, or a failure: not done (then asked)."""
        told = {"verdict": "not_done", "why": "", "by": ""}
        if self.models is None or self.seen_since is None:
            return told
        due = moment(candidate.get("due")) or now
        try:
            seen = self.seen_since(due - timedelta(hours=SEEN_BEFORE_HOURS))
        except Exception:
            return told
        if not (seen.get("states") or seen.get("screens")):
            return told
        content = "\n".join([
            f"Now: {time_shown(now)}", "",
            f"The to-do: {candidate.get('text')}", f"Its project: {candidate.get('project_title')}",
            f"Where it is: {candidate.get('where') or '-'}", f"Its deadline: {time_shown(due)}", "",
            "The user's states, newest first:", *(seen.get("states") or ["(none)"]), "",
            "Words read from the windows in front, newest first:", *(seen.get("screens") or ["(none)"])])
        from ...models import answers as _answers
        for role in (SMALL_ROLE, LARGE_ROLE):
            try:
                response = self.models.invoke(ModelRequest(
                    messages=[{"role": "user", "content": content}], system=EVIDENCE_SYSTEM, max_tokens=400,
                    task=TASK, language=in_english("the answer")), role=role)
            except Exception:
                log.info("whether a to-do was done could not be asked (%s): asked of the user", role, exc_info=True)
                return told
            answer = _answers.read(response, parse=_answers.json_of, wants=("verdict",))
            verdict = str(answer.data.get("verdict") or "") if answer.ok else ""
            why = str(answer.data.get("why") or "").strip()[:400] if answer.ok else ""
            if verdict == "done" and why:
                return {"verdict": "done", "why": why, "by": role}
            if verdict == "not_done":
                return {"verdict": "not_done", "why": why, "by": role}
        return dict(told, by=LARGE_ROLE)

    def _log(self, ask: Dict[str, Any], what: str, source: str = "notification sent") -> None:
        try:
            self.pictures.append(ask["project"], source, what, ref=ask.get("todo") or "")
        except Exception:
            log.debug("the ask could not be written into the change log", exc_info=True)

    # -- no longer run ----------------------------------------------------------------------------------------------
    def retire(self, now: Optional[datetime] = None) -> List[str]:
        """WHAT IT STILL HAD OPEN, CLOSED (RUNS off): to be asked, or asked and not answered - closed, its cards put
        away; an answer pressed on one still counts (`answer`). Nothing open: nothing done."""
        now = now or self.clock()
        closed = []
        for key, ask in list(self.asks().items()):
            if ask.get("state") not in ("to_ask", "asking"):
                continue
            self._put(key, dict(ask, state="closed", closed_at=now.isoformat(),
                                closed_why="the done-check is no longer run: the work step judges a deadline gone by"))
            for card in ask.get("cards") or []:
                if self.mark_read is not None:
                    try:
                        self.mark_read(card)
                    except Exception:
                        log.debug("a done-check card could not be put away", exc_info=True)
            closed.append(str(ask.get("id") or key))
        return closed

    # -- for the report ----------------------------------------------------------------------------------------------
    def waiting(self) -> List[Dict[str, Any]]:
        return [one for one in self.asks().values() if one.get("state") == "asking"]


__all__ = ["DoneAsks", "ANSWERS", "TASK", "deadline_of", "GRACE_MINUTES", "REASK_HOURS",
           "GIVE_UP_HOURS", "LOOK_BACK_DAYS"]
