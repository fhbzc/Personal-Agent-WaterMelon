"""THE ONE WAY OUT (the user, 2026-11-22, the redesign's section 4: "a check right before sending - still needed?
(cancelled/moved/already done -> not sent, why kept) -> single delivery outlet (dedupe, quiet in meetings) -> side
panel").

Everything the notification model tells goes out here, in this order:

  1. THE CHECK RIGHT BEFORE SENDING (`still_needed`, code, free): the to-dos it is about read again in their project's
     picture - one asking something of the user whose to-do is done now, gone from the picture, or left unconfirmed
     is not sent; one whose deadline moved says so. What waited for the report is read again by a model too, once for
     the whole report, beside what was seen on the computer since (`check_report`). Not sent: kept, with why.
  2. THE DEDUPE BY LINKED ITEM IDS (`same_as`, free): one about an entry told already is a duplicate - not sent; one
     about a to-do a card told lately is a FOLLOW-UP in that card's thread (a new card saying so when that card is
     closed). A NEAR MISS - the same project, alike words, no id shared - asks the small model whether it is the same.
  3. THE ONE DELIVERY OUTLET TO THE SIDE PANEL (personalized_agent/delivery/, `relay` = its `send`; item 6): "Your
     agent's work" - its switch, the same words or item not told twice across every sender, and the quiet of a
     meeting, a presentation or deep work (told into the list, popped when it is over). The linked ids go with it.

What went out is kept (sent.jsonl) with its linked ids, and written into the project's change log ("notification
sent"); what did not, with why (held.jsonl) - the daily report's "not told, and why".
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from ...common import card_replies
from ...common.languages import in_display, in_english
from ...common.words import words as words_of
from ...models.base import ModelRequest
from .store import HELD, SENT, NotifyStore, moment, new_id
from ...common.times import shown as time_shown

log = logging.getLogger(__name__)

TASK_SAME, TASK_CHECK = "notify_model_same", "notify_model_check"
#: How far back what was told is looked at for the same thing.
DEDUPE_HOURS = 24
#: Alike words: the share of the smaller one's words the two have in common, at least.
ALIKE_AT = 0.4
#: The sender everything here is said as, through the one delivery outlet (personalized_agent/delivery/ SENDERS).
BUILTIN = "agent_work"
#: Words that say nothing of what a notice is about.
_PLAIN = frozenset("""a an the and or of to in on at for by with from is are was were be been it its this that
these those your you my me we our their they he she his her as not no done made ready draft agent work task todo
to-do now today will can has have had do did""".split())

SAME_SYSTEM = """Two notices for the user, the agent's: is the NEW one about the same thing as the EARLIER one - the \
same matter, so that telling it apart would tell the user one thing twice? The same project or person alone is not \
the same thing. Answer with JSON only: {"same": true | false, "why": "one sentence"}"""

CHECK_SYSTEM = """You check the notices waiting for the user's report, right before the report is made: is each \
still needed? You are given each notice (what it says, when it was decided) and what was seen on the user's \
computer since: their states and the words of the windows in front, newest first.

Drop a notice ONLY on plain evidence that what it says is over - done, answered, cancelled, moved - and nothing is \
left for the user to know or do about it. Evidence is something seen that says so directly and about this very \
thing. When unsure, keep it: a notice held back that was needed costs the user more than one that was not.

Answer with JSON only: {"drop": [{"id": "<the notice's id>", "why": "one sentence: what was seen, with when"}]}"""


def _clip(value: Any, most: int) -> str:
    text = " ".join(str(value or "").split())
    return text if len(text) <= most else text[:most - 1] + "…"


def things_of(notice: Dict[str, Any]) -> set:
    """THE THINGS A NOTICE OR A CARD'S RECORD IS OF (agent/things/; the user, 2026-11-27: "一个notification可以来自于好几个
    thing"): its thing ids - its project and its to-dos are things in v4-light - and those it was given."""
    found = {str(one) for one in [notice.get("project"), *(notice.get("todos") or []), *(notice.get("things") or [])]
             if str(one or "").startswith("th_")}
    return found


def word_set(text: Any) -> set:
    return {one for one in words_of(str(text or "").lower()) if one not in _PLAIN and len(one) > 1}


def alike(one: Any, other: Any) -> float:
    """The share of the smaller one's words the two have in common."""
    first, second = word_set(one), word_set(other)
    if not first or not second:
        return 0.0
    return len(first & second) / min(len(first), len(second))


def picture_todo(pictures: Any, project: str, todo: str) -> Tuple[bool, Optional[Dict[str, Any]]]:
    """(the project has a structured picture, its to-do there or None)."""
    if pictures is None or not project:
        return False, None
    try:
        structured = (pictures.picture(project) or {}).get("structured")
    except Exception:
        return False, None
    if not isinstance(structured, dict):
        return False, None
    found = next((one for one in structured.get("todos") or [] if isinstance(one, dict)
                  and str(one.get("id")) == str(todo)), None)
    return True, found


class Outlet:
    """The check before sending, the dedupe, the delivery - and what was and was not sent, kept."""

    def __init__(self, store: NotifyStore, relay: Optional[Callable[..., Any]], pictures: Any = None,
                 models: Any = None, notifications: Any = None,
                 follow_up: Optional[Callable[[str, str], bool]] = None,
                 seen_since: Optional[Callable[[datetime], Dict[str, List[str]]]] = None,
                 words: Optional[Callable[..., str]] = None,
                 clock: Optional[Callable[[], datetime]] = None) -> None:
        self.store, self.relay, self.pictures, self.models = store, relay, pictures, models
        self.notifications = notifications
        #: `follow_up(notification id, words)`: said in that card's thread - True when the card is still open.
        self.follow_up = follow_up
        self.seen_since = seen_since
        self.words = words or (lambda text, *values: text.format(*values))
        self.clock = clock or (lambda: datetime.now(timezone.utc))

    # -- 1. the check right before sending ------------------------------------------------------------------------
    def still_needed(self, notice: Dict[str, Any]) -> Tuple[bool, str, str]:
        """(still needed, why not, a note to add) - by the project's picture, read now."""
        note = ""
        for todo in notice.get("todos") or []:
            pictured, found = picture_todo(self.pictures, str(notice.get("project") or ""), str(todo))
            if not pictured:
                continue
            asks = bool(notice.get("asks_user"))
            if found is None:
                if asks:
                    return False, f"its to-do ({todo}) is no longer in the project's picture", ""
                continue
            state = str(found.get("state") or "")
            if state == "unconfirmed":
                return False, (f"its to-do “{_clip(found.get('text'), 80)}” is unconfirmed - it is never told "
                               "again"), ""
            if state == "done" and asks:
                return False, f"its to-do “{_clip(found.get('text'), 80)}” is done in the project's picture", ""
            # CLOSED, NOT DONE (the user, 2026-11-26: "关闭"和"完成"分开显示) - said as it is.
            if state == "closed" and asks:
                return False, f"its to-do “{_clip(found.get('text'), 80)}” was closed - not done", ""
            was = str(((notice.get("deadline") or {}) if isinstance(notice.get("deadline"), dict) else {})
                      .get("date") or "")
            now_date = str((found.get("deadline") or {}).get("date") or "")
            if was and now_date and was != now_date:
                note = self.words("Its deadline is now {0}.", now_date)
        return True, "", note

    def check_report(self, items: Sequence[Dict[str, Any]]) -> Dict[str, str]:
        """What waited for the report, read again by a model beside what was seen since it was decided: {id: why}
        for those no longer needed. Nothing seen since, no model, or any failure: none dropped."""
        if not items or self.models is None or self.seen_since is None:
            return {}
        since = min((moment(one.get("at")) for one in items if moment(one.get("at"))), default=None)
        if since is None:
            return {}
        try:
            seen = self.seen_since(since)
        except Exception:
            log.debug("what was seen since could not be read", exc_info=True)
            return {}
        if not (seen.get("states") or seen.get("screens")):
            return {}
        content = "\n".join([
            f"Now: {time_shown(self.clock())}", "",
            "THE NOTICES WAITING FOR THE REPORT:",
            json.dumps([{"id": one["id"], "decided": time_shown(one.get("at")), "title": one.get("title"),
                         "says": _clip(one.get("say") or one.get("text"), 600)} for one in items],
                       ensure_ascii=False), "",
            "The user's states since then, newest first:", *(seen.get("states") or ["(none)"]), "",
            "Words read from the windows in front since then, newest first:", *(seen.get("screens") or ["(none)"])])
        try:
            response = self.models.invoke(ModelRequest(
                messages=[{"role": "user", "content": content}], system=CHECK_SYSTEM, max_tokens=1500,
                task=TASK_CHECK, language=in_display('each "why" - the user reads it in the report')
                + in_english("the ids")), role="heartbeat")
        except Exception:
            log.warning("the report's notices could not be read again; all are kept", exc_info=True)
            return {}
        from ...models import answers as _answers
        answer = _answers.read(response, parse=_answers.json_of, wants=("drop",))
        if not answer.ok:
            return {}
        known = {one["id"] for one in items}
        return {str(one.get("id")): _clip(one.get("why"), 300) for one in answer.data.get("drop") or []
                if isinstance(one, dict) and str(one.get("id")) in known and str(one.get("why") or "").strip()}

    # -- 2. the dedupe by linked ids ------------------------------------------------------------------------------
    def recent(self, hours: float = DEDUPE_HOURS) -> List[Dict[str, Any]]:
        since = (self.clock() - timedelta(hours=hours)).isoformat()
        return [one for one in self.store.lines(SENT, since=since) if one.get("notification")]

    def same_as(self, notice: Dict[str, Any]) -> Tuple[str, Optional[Dict[str, Any]], str]:
        """("new" | "duplicate" | "follow_up", the earlier one, why)."""
        entries = set(notice.get("entries") or [])
        todos = {str(one) for one in notice.get("todos") or [] if one}
        mine = things_of(notice)
        project = str(notice.get("project") or "")
        near: List[Dict[str, Any]] = []
        for earlier in reversed(self.recent()):
            if entries & set(earlier.get("entries") or []):
                return "duplicate", earlier, "told already: the same entry"
            if todos and todos & {str(one) for one in earlier.get("todos") or []}:
                return "follow_up", earlier, "about a to-do told lately: a follow-up in that card's thread"
            if mine and mine & things_of(earlier):
                return "follow_up", earlier, "about a thing told lately: a follow-up in that card's thread"
            if project and earlier.get("project") == project and alike(
                    f"{notice.get('title')} {notice.get('say')}", earlier.get("words")) >= ALIKE_AT:
                near.append(earlier)
        for earlier in near[:2]:
            same, why = self._same(notice, earlier)
            if same:
                return "follow_up", earlier, f"the small model says it is the same thing: {why}"
        return "new", None, ""

    def _same(self, notice: Dict[str, Any], earlier: Dict[str, Any]) -> Tuple[bool, str]:
        if self.models is None:
            return False, ""
        content = json.dumps({"earlier": {"title": earlier.get("title"), "words": _clip(earlier.get("words"), 800),
                                          "told": earlier.get("at")},
                              "new": {"title": notice.get("title"), "words": _clip(notice.get("say")
                                                                                 or notice.get("text"), 800)}},
                             ensure_ascii=False)
        try:
            response = self.models.invoke(ModelRequest(
                messages=[{"role": "user", "content": content}], system=SAME_SYSTEM, max_tokens=300,
                task=TASK_SAME, language=in_english("the answer")), role="fast_reply")
        except Exception:
            log.debug("the small model could not say whether two notices are the same", exc_info=True)
            return False, ""
        from ...models import answers as _answers
        answer = _answers.read(response, parse=_answers.json_of, wants=("same",))
        return (bool(answer.data.get("same")), _clip(answer.data.get("why"), 200)) if answer.ok else (False, "")

    # -- 3. out --------------------------------------------------------------------------------------------------
    def send(self, notice: Dict[str, Any], checked: bool = True) -> Dict[str, Any]:
        """The notice told - or not, and why. {"how": "sent" | "follow_up" | "not needed" | "duplicate" | "off",
        "notification", "why"}."""
        if checked:
            needed, why, note = self.still_needed(notice)
            if not needed:
                return self.hold(notice, "not needed", why)
            if note:
                notice = dict(notice, say=(str(notice.get("say") or "").rstrip() + "\n" + note).strip())
        how, earlier, why = self.same_as(notice)
        if how == "duplicate":
            return self.hold(notice, "duplicate", why)
        if how == "follow_up" and earlier is not None and self.follow_up is not None:
            words = self._message(notice)
            try:
                open_card = bool(self.follow_up(str(earlier["notification"]), f"{notice.get('title')}\n{words}"))
            except Exception:
                log.warning("a follow-up could not be put in its card's thread", exc_info=True)
                open_card = False
            if open_card:
                self._kept(notice, str(earlier["notification"]), "follow_up", earlier=earlier)
                return {"how": "follow_up", "notification": str(earlier["notification"]), "why": why}
            # That card is closed: a card of its own, saying what it follows.
            notice = dict(notice, title=self.words("Follow-up: {0}", notice.get("title") or ""),
                          follow_up_of=str(earlier["notification"]))
        return self.deliver(notice)

    def _message(self, notice: Dict[str, Any]) -> str:
        said = str(notice.get("say") or "").strip()
        if said:
            return said
        lines = [_clip(notice.get("text"), 600)] if notice.get("text") else []
        made = [one for one in notice.get("made") or [] if isinstance(one, dict) and one.get("title")]
        if made:
            lines += [self.words("It made:")] + [f"- {_clip(one['title'], 120)}"
                                                 + (f" ({one['where']})" if one.get("where") else "") for one in made[:6]]
        if notice.get("left"):
            lines += [self.words("Left for you:")] + [f"- {_clip(one, 160)}" for one in notice["left"][:4]]
        return "\n".join(lines).strip() or str(notice.get("title") or "")

    def deliver(self, notice: Dict[str, Any]) -> Dict[str, Any]:
        """Through the existing delivery to the side panel - the Monitor's relay (its switch; quiet in a meeting)."""
        if self.relay is None:
            return self.hold(notice, "off", "nothing to tell it through")
        message = self._message(notice)
        metadata: Dict[str, Any] = {
            "notify_model": {"notice": notice.get("id"), "entries": list(notice.get("entries") or []),
                             "project": notice.get("project") or "", "todos": list(notice.get("todos") or []),
                             "decision": notice.get("decision") or ""},
            "reason": str(notice.get("why") or ""), "said": message}
        made = [one for one in notice.get("made") or [] if isinstance(one, dict)]
        if notice.get("run") and made:
            # Each a press away, as finished work is (/api/work/handed/open by its place in the run's list).
            metadata["delivered"] = {"run": str(notice["run"]),
                                     "items": [{"n": n, "title": _clip(one.get("title"), 120),
                                                "kind": str(one.get("kind") or "")} for n, one in enumerate(made)][:6]}
        for key in ("follow_up_of", "daily_report", "summary", "chat_work", "work_kind", "task_id"):
            if notice.get(key):
                metadata[key] = notice[key]
        metadata.update(self.quick_of(notice))
        about = self.context_of(notice, metadata)
        if about:
            metadata["context"] = about
        try:
            sent = self.relay(str(notice.get("builtin") or BUILTIN), str(notice.get("title") or "")[:200], message,
                              kind="info", dedupe_key=f"notify-model:{notice.get('id')}", metadata=metadata)
        except Exception:
            log.warning("a notice could not be told", exc_info=True)
            return self.hold(notice, "off", "it could not be told")
        ident = str(getattr(sent, "id", "") or (sent.get("id") if isinstance(sent, dict) else "") or "")
        if not ident:
            return self.hold(notice, "off", "its switch is off (the Monitor's “Your agent's work”)")
        self._kept(notice, ident, "card")
        return {"how": "sent", "notification": ident, "why": ""}

    def quick_of(self, notice: Dict[str, Any]) -> Dict[str, Any]:
        """ITS QUICK REPLIES (common/card_replies.py; the user, 2026-11-24: "这个快速回复也不对" - a card about a work's
        question offered "Got it / Remind me later / Not needed"): its own answers when it has them (an ask's: asks.py);
        a card about a work's question still waiting - named by the model, or by its run, to-do or the card it follows,
        by id - that question's answers; else the replies the model wrote for it ([] none); else nothing - the side
        panel's generic words. The daily report's card lays out its own."""
        if isinstance(notice.get("quick"), list) and notice["quick"]:
            return {"quick": list(notice["quick"])}
        if notice.get("daily_report") or notice.get("summary"):
            return {}
        try:
            return card_replies.quick_for(getattr(self.notifications, "db", None), replies=notice.get("replies"),
                                          named=[notice.get("question")], run=str(notice.get("run") or ""),
                                          project=str(notice.get("project") or ""), todos=notice.get("todos") or [],
                                          follows=str(notice.get("follow_up_of") or ""))
        except Exception:
            log.debug("a card's quick replies could not be made", exc_info=True)
            return {}

    def context_of(self, notice: Dict[str, Any], metadata: Dict[str, Any]) -> Dict[str, Any]:
        """WHAT THE CARD IS ABOUT (context.py; the user, 2026-11-23: "所有的event你得给我context ... more details要有
        associated project之类的信息"): its entry's, else what its notice says - with the card it follows up. None for
        the daily report's own card (it lays out its things). What the delivered work's own Opens show is not shown
        twice."""
        if notice.get("daily_report"):
            return {}
        from . import context as _context
        about = dict(notice["context"]) if isinstance(notice.get("context"), dict) else {}
        if not about:
            try:
                about = _context.of_notice(notice, self.pictures, self.words)
            except Exception:
                log.debug("a card's context could not be built", exc_info=True)
                about = {}
        about.setdefault("when", str(notice.get("at") or ""))
        earlier = str(notice.get("follow_up_of") or "")
        if earlier:
            about["follows"] = {"notification": earlier, "title": self._title_of(earlier)}
        delivered = metadata.get("delivered") if isinstance(metadata.get("delivered"), dict) else {}
        if delivered and about.get("opens"):
            shown = {str(one.get("title") or "") for one in delivered.get("items") or []}
            made = {Path(str(one.get("where") or "")).name for one in notice.get("made") or []
                    if isinstance(one, dict) and one.get("where")}
            about["opens"] = [one for one in about["opens"] if not (one.get("kind") == "file" and (
                Path(str(one.get("ref") or "")).name in made or one.get("label") in shown))]
        # ITS WORDS SAY IT ALL (the user, 2026-11-25: "如果比较简单的就用structured text就行（不用给open XX), 如果有open XX,
        # 就是open instruction panel"): no Open for the work's panel then - its files and pages still opened.
        if notice.get("panel") is False and about.get("opens"):
            about["opens"] = [one for one in about["opens"] if one.get("kind") not in ("run", "draft")]
        return {key: value for key, value in about.items() if value not in ("", None, [], {})}

    def _title_of(self, notification: str) -> str:
        """The title of a card told before - as it was kept, else as the side panel has it."""
        for one in reversed(self.store.lines(SENT)):
            if one.get("notification") == notification and one.get("title"):
                return _clip(one["title"], 160)
        getting = getattr(self.notifications, "get", None)
        if callable(getting):
            try:
                row = getting(notification) or {}
            except Exception:
                row = {}
            return _clip(row.get("title"), 160)
        return ""

    # -- kept --------------------------------------------------------------------------------------------------
    def _kept(self, notice: Dict[str, Any], notification: str, how: str,
              earlier: Optional[Dict[str, Any]] = None) -> None:
        self.store.append(SENT, {
            "id": new_id("sn"), "at": self.clock().isoformat(), "notification": notification, "how": how,
            "notice": notice.get("id"), "decision": notice.get("decision") or "", "entries": notice.get("entries") or [],
            "project": notice.get("project") or "", "project_title": notice.get("project_title") or "",
            "todos": notice.get("todos") or [], "things": sorted(things_of(notice)), "title": _clip(notice.get("title"), 200),
            "words": _clip(f"{notice.get('title')} {notice.get('say') or notice.get('text') or ''}", 1500),
            **({"follow_up_of": earlier.get("notification")} if earlier else {})})
        self._logged(notice, f"Told the user{' (a follow-up in an earlier card)' if how == 'follow_up' else ''}: "
                             f"{_clip(notice.get('title'), 160)}", notification)

    def hold(self, notice: Dict[str, Any], how: str, why: str) -> Dict[str, Any]:
        """NOT SENT - kept, with why, for the report's "not told, and why"."""
        self.store.append(HELD, {"id": new_id("hd"), "at": self.clock().isoformat(), "how": how, "why": str(why)[:500],
                                 "notice": notice.get("id"), "decision": notice.get("decision") or "",
                                 "entries": notice.get("entries") or [], "project": notice.get("project") or "",
                                 "project_title": notice.get("project_title") or "",
                                 "todos": notice.get("todos") or [], "title": _clip(notice.get("title"), 200),
                                 "text": _clip(notice.get("say") or notice.get("text"), 600)})
        log.info("a notice was not told (%s): %s - %s", how, _clip(notice.get("title"), 80), why)
        return {"how": how, "notification": "", "why": why}

    def _logged(self, notice: Dict[str, Any], what: str, ref: str = "") -> None:
        project = str(notice.get("project") or "")
        if not project or self.pictures is None:
            return
        try:
            self.pictures.append(project, "notification sent", what, ref=ref,
                                 data={"todos": list(notice.get("todos") or []), "notice": notice.get("id")})
        except Exception:
            log.debug("what was told could not be written into %s's change log", project, exc_info=True)


__all__ = ["Outlet", "alike", "word_set", "picture_todo", "TASK_SAME", "TASK_CHECK", "DEDUPE_HOURS", "BUILTIN"]
