"""THE ONE DELIVERY OUTLET TO THE SIDE PANEL (the user, 2026-11-22, the redesign's outline: "single delivery outlet
(dedupe, quiet in meetings) -> side panel"; section 7: "monitor.relay -> its own 'notification delivery' module").

Every sender says what it has to say here: the notification model (agent/notify_model/outlet.py - after its own check
right before sending and its dedupe by the project pictures, which need the picture and stay there), the judgment
system (heartbeat/judgment/), the timed reminders (scheduler/execution/executors.py), the work stage's lines, the
approvals and the report (agent/approvals.py, agent/reports.py), the application itself (common/notifications.py
`system`), the morning and evening summaries (agent/notify_model/summaries.py), the Society's replies waiting. (The
Monitor and its `relay` were deleted, 2026-11-23.) In this order:

  1. ITS SWITCH - its MODULE'S alone (Calendar for the reminders, the judgment system's, the question agent's): THE
     PER-SENDER SWITCHES AND POP-OR-WAIT TABLE WENT WITH THE MONITOR (the user, 2026-11-23: "现在被新的redminder
     (notification), heads up, recommendation代替了，之前可以不要（每天3次的report和早晚的summary还是要有的)"). Off:
     nothing is said, None.
  2. THE SAME ITEM AGAIN, BY LINKED IDS (free): one about an item - a to-do, a hand-off entry, a reminder - that a card
     still open told in the last LINKED_HOURS is a follow-up in that card's own thread, not a card of its own (the
     redesign's section 4: "checks before sending, by linked item ids ... free"); with no thread to put it in, it is
     not told. A MANDATORY one - a reminder at its time, a deadline, the application, the report - is never held back
     so: it keeps its time; nor is one that asks the user something (its buttons stay on its own card).
  3. THE SAME WORDS AGAIN, BY KEY AND SIGNATURE: the same dedupe key said in the same words within the cooldown
     (`notification_cooldown_seconds`) - across a restart too: the signature is kept with each one. (The application's
     own warnings keep the notifications' own check, which is cleared when the trouble is over.)
  4. QUIET (quiet.py): in a meeting, a presentation or deep work, or under the user's "No notifications", nothing
     pops - it is written into the list ("held_by") and, if it would have popped, goes out when the quiet is over
     (`look`, every LOOK_SECONDS). An URGENT SAFETY WARNING - a scam - goes at once ("through"), but not over the user's
     own "No notifications".
  4b. WHILE THE USER IS CHATTING (the user, 2026-11-23, on morning question 42: "这个我在聊天时 agent还是要暂缓给我
     report。你看看怎么处理"): a message of theirs in the chat in the last CHAT_QUIET_MINUTES, or the agent answering
     them now - what is not urgent (a work's report, the notification model's "now", a heads-up, a recommendation, the
     Society's summaries, the morning and evening summaries, the daily report, a question) is HELD: written, marked
     "held" as the notifications keep it - in no list, nothing told - and told, in the order it came, once the chat has
     been quiet that long (`look`). The full agent answering them is given what is held (the old information queue's
     `for_the_chat`, agent/information_queue.py) and may tell one in the chat - then it is told there. WHAT MUST NOT
     WAIT GOES as ever: a reminder at its time and a deadline's (SENDERS "through_chat"), the application's own, an
     error or a warning, a scam warning, an approval or a click the user's own action waits on. Nothing is dropped.
     (In a meeting or under another quiet, that quiet's holding comes first, as in 4.)
  5. OUT: popped, or waiting in the list beside the avatar, as the sender is made (pop | wait: SENDERS "mode") and as
     the caller would rather (`wait`); the side panel lists both.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional

from ..common.events.models import new_id
from .quiet import NO_NOTIFICATIONS_NAME, quiet_now

log = logging.getLogger(__name__)

#: WHO SAYS THINGS, as the Monitor's built-in Activators named them: the name shown, the group, the module whose
#: switch it goes by, whether it is mandatory (never held back as the same item), popped or waiting.
SENDERS: Dict[str, Dict[str, Any]] = {
    # "through_chat": never held while the user chats (4b) - a reminder at its time, a deadline's, the application's.
    "calendar_reminder": {"shown_as": "A reminder at its time", "group": "calendar", "module": "calendar",
                          "mandatory": True, "links_of": ("task_id",), "through_chat": True},
    "deadline": {"shown_as": "Due soon, not done yet", "group": "deadline", "mandatory": True,
                 "links_of": ("task_id",), "through_chat": True},
    "summary": {"shown_as": "Your report", "group": "summary", "mandatory": True},
    "system": {"shown_as": "System", "group": "system", "mandatory": True, "own_dedupe": True, "through_chat": True},
    "agent_work": {"shown_as": "Your agent's work", "group": "summary"},
    "judgment": {"shown_as": "Judgment system", "group": "judgment", "module": "judgment"},
    "waiting_on_others": {"shown_as": "Waiting on others", "group": "deadline"},
    "briefing": {"shown_as": "Overview", "group": "summary"},
    # THE MORNING AND EVENING SUMMARIES, BUILT IN (agent/notify_model/summaries.py; the user, 2026-11-22): written, not
    # spoken - waiting for the user, as the Monitor's "The day ahead" and "Closing up for the evening" did.
    "morning": {"shown_as": "The day ahead", "group": "summary", "mode": "wait"},
    "evening": {"shown_as": "Closing up for the evening", "group": "summary", "mode": "wait"},
    # THE QUESTION AGENT (agent/question_agent/; the user, 2026-11-22): a fix it made, said in one line with Undo, and a
    # question with quick replies - by its module's switch.
    "question_agent": {"shown_as": "Question agent", "group": "question_agent", "module": "question_agent"},
    # THE AGENT STARTING A CHAT (heartbeat/judgment/agent_chat.py; the user, 2026-12-14: "主动聊天也是走notification的"):
    # what it says told as any notice - popped at the chat's end, held in a meeting - by the judgment system's switch.
    "agent_chat": {"shown_as": "Your agent", "group": "judgment", "module": "judgment"},
}
#: How far back what was told is looked at for the same item; the most of it read.
LINKED_HOURS, LINKED_ROWS = 24, 400
#: A notice the quiet held longer than this does not pop when it is over: it stays in the list, as it is.
RELEASE_WITHIN_HOURS = 12
#: How often it looks whether a quiet is over.
LOOK_SECONDS = 15.0
#: WHILE THE USER IS CHATTING (4b; the user, 2026-11-23): chatting while their last message in the chat is this
#: recent, or the agent is answering them - what waited is told once the chat has been quiet this long.
CHAT_QUIET_MINUTES = 5.0
CHATTING_NAME = "While chatting"


def _meta(row: Any) -> Dict[str, Any]:
    found = row.get("metadata") if isinstance(row, dict) else None
    if isinstance(found, dict):
        return dict(found)
    try:
        value = json.loads(found or "{}")
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def links_of(sender: str, metadata: Dict[str, Any], links: Optional[Iterable[Any]] = None) -> List[str]:
    """THE ITEMS A NOTICE IS ABOUT, by their ids: those given, those in its metadata ("links"), the notification
    model's hand-off entries and to-dos - and, for a reminder or a deadline, the calendar entry it is."""
    found: List[str] = []
    for one in list(links or []) + list(metadata.get("links") or []):
        found.append(str(one))
    model = metadata.get("notify_model") if isinstance(metadata.get("notify_model"), dict) else {}
    for key in ("entries", "todos"):
        found += [str(one) for one in model.get(key) or []]
    for key in SENDERS.get(sender, {}).get("links_of", ()):
        if metadata.get(key):
            found.append(str(metadata[key]))
    return list(dict.fromkeys(one.strip() for one in found if str(one or "").strip()))[:40]


class Delivery:
    """The one way out to the side panel. `signals()`: the activity signals now (heartbeat/activity/ - a meeting, a
    presentation); `deep_work()`: a deep block, named, or "" - none gives it now (the day's plan that did was deleted,
    2026-11-23); `follow_up(notification id, words)`: said in that card's thread - True while it is open;
    `chat()`: how many seconds ago the user last said something in the chat - 0 while the agent answers them there,
    None when they have not (4b)."""

    def __init__(self, db: Any, config: Any, notifications: Any, *,
                 signals: Optional[Callable[[], Dict[str, Any]]] = None,
                 deep_work: Optional[Callable[[], Any]] = None,
                 follow_up: Optional[Callable[[str, str], bool]] = None,
                 chat: Optional[Callable[[], Optional[float]]] = None,
                 clock: Optional[Callable[[], datetime]] = None) -> None:
        self.db, self.config, self.notifications = db, config, notifications
        self.signals = signals or (lambda: {})
        self.deep_work, self.follow_up, self.chat = deep_work, follow_up, chat
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    # -- who says it ----------------------------------------------------------------------------------------------
    @staticmethod
    def spec(sender: str) -> Dict[str, Any]:
        return dict(SENDERS.get(sender) or {"shown_as": sender or "Other", "group": "other"})

    def allowed(self, sender: str) -> bool:
        """Its module's switch - the only one there is (the per-sender switches went with the Monitor, 2026-11-23)."""
        module = self.spec(sender).get("module")
        if module:
            from ..common.modules import enabled as module_on
            return module_on(self.config, str(module))
        return True

    def mode_of(self, sender: str) -> str:
        """POPPED OR WAITING, BY CODE (the user, 2026-11-07: "不要让模型判断是否弹出了还是waiting"): the sender's own."""
        return str(self.spec(sender).get("mode") or "pop")

    # -- quiet ----------------------------------------------------------------------------------------------------
    def quiet(self) -> str:
        """The silence that holds now, by its name - "" when none does (quiet.py)."""
        try:
            signals = dict(self.signals() or {})
        except Exception:
            log.debug("the signals could not be read for the quiet", exc_info=True)
            signals = {}
        return quiet_now(self.config, signals, self.deep_work)

    def urgent(self, sender: str, metadata: Dict[str, Any], said: Optional[bool] = None) -> bool:
        """AN URGENT SAFETY WARNING - a scam (the judgment system's, by the model or its keywords): through a quiet."""
        if said is not None:
            return bool(said)
        judged = metadata.get("judgment") if isinstance(metadata.get("judgment"), dict) else {}
        return bool(metadata.get("scam")) or judged.get("kind") == "scam" or bool(self.spec(sender).get("urgent"))

    # -- while the user is chatting (4b) ----------------------------------------------------------------------------
    def chatting(self) -> bool:
        """Whether the user is in a conversation in the chat now: their last message there less than
        CHAT_QUIET_MINUTES ago, or the agent answering them."""
        if self.chat is None:
            return False
        try:
            ago = self.chat()
        except Exception:
            log.debug("whether the user is chatting could not be read", exc_info=True)
            return False
        return ago is not None and float(ago) < CHAT_QUIET_MINUTES * 60

    def goes_while_chatting(self, sender: str, kind: str, metadata: Dict[str, Any], urgent: Optional[bool]) -> bool:
        """WHAT MUST NOT WAIT FOR THE CHAT (the user, 2026-11-23): a reminder at its time, a deadline's, the
        application's own (SENDERS "through_chat"); an error, a warning or an approval (common/notifications.py
        ALWAYS_POP); a scam warning; a click the user's own action waits on (common/action_requests.py)."""
        from ..common.notifications import ALWAYS_POP
        return (bool(self.spec(sender).get("through_chat")) or kind in ALWAYS_POP
                or self.urgent(sender, metadata, urgent) or isinstance(metadata.get("action_request"), dict))

    # -- out ------------------------------------------------------------------------------------------------------
    def send(self, sender: str, title: str, message: str, kind: str = "proactive",
             metadata: Optional[Dict[str, Any]] = None, dedupe_key: str = "", template: Any = None,
             question: Any = None, wait: bool = False, links: Optional[Iterable[Any]] = None,
             urgent: Optional[bool] = None, signature: Optional[str] = None, action_hint: Optional[str] = None,
             **more: Any) -> Any:
        """One notice out - the notification made, the earlier card it was put under as a follow-up, or None (switched
        off, the same thing again, nothing to say it with)."""
        if self.notifications is None:
            return None
        sender = str(sender or "")
        if more:
            log.debug("the delivery leaves aside %s for %s", sorted(more), sender)
        if not self.allowed(sender):
            log.info("not told - %s is switched off: %s", sender, str(title)[:80])
            return None
        spec, said = self.spec(sender), dict(metadata or {})
        linked = links_of(sender, said, links)
        # WHAT ASKS THE USER SOMETHING keeps its own card and its buttons - an ask (done / not yet / not needed), a
        # question, an approval: never folded into another's thread.
        # (A quick reply with no path is only said in the card's thread - it answers nothing: common/card_replies.py,
        # the user, 2026-11-24.)
        quick = said.get("quick") if isinstance(said.get("quick"), list) else []
        asks = (any(isinstance(one, dict) and one.get("path") for one in quick) or question is not None
                or kind == "approval")
        if linked and not spec.get("mandatory") and not asks:
            earlier = self._same_item(linked)
            if earlier is not None:
                put = self._put_under(earlier, title, message)
                if put is not None or self.follow_up is None:
                    return put
        signature = str(signature or f"{kind}:{str(message or '')[:120]}")
        if dedupe_key and not spec.get("own_dedupe") and self._said_already(dedupe_key, signature):
            log.info("not told - said in the same words lately (%s): %s", dedupe_key, str(title)[:80])
            return None
        from ..common.notifications import ALWAYS_POP, COLLAPSE, POP
        quiet = self.quiet()
        through = bool(quiet) and quiet != NO_NOTIFICATIONS_NAME and self.urgent(sender, said, urgent)
        held = quiet if quiet and not through else ""
        # WHILE THE USER IS CHATTING (4b): held - in no list, told nothing of - till the chat has been quiet (`look`).
        chat_held = (not quiet and self.chatting()
                     and not self.goes_while_chatting(sender, kind, said, urgent))
        pops = self.mode_of(sender) == "pop" and not wait
        shown = str(spec["shown_as"])
        now = self.clock().isoformat()
        said["delivery"] = {"sender": sender, "shown_as": shown, "group": spec["group"], "links": linked,
                            "signature": signature[:200], "at": now,
                            **({"quiet": quiet} if quiet else {}),
                            # WAITS FOR THE QUIET TO BE OVER, then pops (`look`) - not what pops whatever is said.
                            **({"after_quiet": True} if held and pops and kind not in ALWAYS_POP else {}),
                            **({"chat_hold": True} if chat_held else {})}
        said["through"] = through
        if held:
            said["held_by"] = held                       # in the list until it is over: nothing pops
        if chat_held:
            # The notifications' own mark (common/notifications.py `held`): written, published as held, not listed.
            said.update(held=True, held_at=now, held_by=CHATTING_NAME)
        return self.notifications.notify(
            title, message, kind=kind, dedupe_key=dedupe_key or f"delivery:{new_id('dl')}", metadata=said,
            template=template, question=question, level=POP if through or (pops and not held) else COLLAPSE,
            signature=signature, action_hint=action_hint)

    def _same_item(self, links: List[str]) -> Optional[Dict[str, Any]]:
        """A card still open, told lately, about any of these items."""
        since = (self.clock() - timedelta(hours=LINKED_HOURS)).isoformat()
        wanted = set(links)
        try:
            rows = self.db.query("SELECT * FROM notifications WHERE read = 0 AND created_at >= ? AND metadata LIKE ? "
                                 "ORDER BY created_at DESC LIMIT ?", (since, '%"delivery"%', LINKED_ROWS))
        except Exception:
            log.debug("what was told lately could not be read", exc_info=True)
            return None
        for row in rows:
            meta = _meta(row)
            if wanted & set((meta.get("delivery") or {}).get("links") or []):
                return dict(row, metadata=meta, read=False)
        return None

    def _put_under(self, earlier: Dict[str, Any], title: str, message: str) -> Optional[Dict[str, Any]]:
        """In the earlier card's own thread: that card, said under - or None (no thread to put it in, or closed now)."""
        if self.follow_up is None:
            log.info("not told - a card still open told the same item: %s", str(title)[:80])
            return None
        try:
            open_card = bool(self.follow_up(str(earlier["id"]), f"{title}\n{message}".strip()))
        except Exception:
            log.warning("a follow-up could not be put in its card's thread", exc_info=True)
            open_card = False
        if not open_card:
            return None
        log.info("told as a follow-up in an earlier card (%s): %s", earlier["id"], str(title)[:80])
        return dict(earlier, followed_up=True)

    def _said_already(self, dedupe_key: str, signature: str) -> bool:
        """The same key, in the same words, within the cooldown - from what was written, so a restart forgets nothing."""
        cooldown = int((self.config.get("notification_cooldown_seconds", 3600) if self.config is not None else 3600)
                       or 3600)
        since = (self.clock() - timedelta(seconds=cooldown)).isoformat()
        try:
            row = self.db.query_one("SELECT metadata FROM notifications WHERE dedupe_key = ? AND created_at >= ? "
                                    "ORDER BY created_at DESC LIMIT 1", (str(dedupe_key), since))
        except Exception:
            return False
        if row is None:
            return False
        # One written before the delivery kept no signature: the notifications' own check is left to judge it.
        return (_meta(row).get("delivery") or {}).get("signature") == signature[:200]

    # -- after the quiet ------------------------------------------------------------------------------------------
    def look(self, now: Optional[datetime] = None) -> List[str]:
        """THE QUIET OVER: what it held, and would have popped, goes out now - not what waited longer than
        RELEASE_WITHIN_HOURS, which stays in the list. And the chat quiet (4b): what it held. The ids told."""
        if self.notifications is None:
            return []
        now = now or self.clock()
        told = [] if self.chatting() else self._after_chat(now)
        if self.quiet():
            return told
        return told + self._after_quiet(now)

    def _after_chat(self, now: datetime) -> List[str]:
        """THE CHAT QUIET FOR CHAT_QUIET_MINUTES (4b): each it held told now, in the order it came - as it would have
        been told then (popped or waiting), or, under a quiet now, into the list, to pop when that is over. One the
        chat told already (agent/information_queue.py `told`, `tell_apart`) is held no more and is left as it is."""
        from ..common.notifications import ALWAYS_POP, COLLAPSE, POP
        try:
            rows = self.db.query("SELECT * FROM notifications WHERE read = 0 AND metadata LIKE ? ORDER BY created_at",
                                 ("%chat_hold%",))
        except Exception:
            log.debug("what the chat held could not be read", exc_info=True)
            return []
        quiet = ""
        told: List[str] = []
        for row in rows:
            meta = _meta(row)
            said = dict(meta.get("delivery") or {})
            if not said.get("chat_hold") or not meta.get("held"):
                continue
            quiet = quiet or self.quiet()
            said.update(chat_hold=False, after_chat=now.isoformat())
            meta.pop("held_by", None)
            if quiet and meta.get("level") == POP and row.get("kind") not in ALWAYS_POP:
                said.update(after_quiet=True, quiet=quiet)
                meta.update(level=COLLAPSE, held_by=quiet)
            meta["delivery"] = said
            self.notifications.set_metadata(row["id"], meta)
            # Told now, shown where it is told (common/notifications.py `release`: "released_at").
            self.notifications.release(row["id"], "after the chat")
            told.append(str(row["id"]))
        if told:
            log.info("the chat is quiet: %d it held told now", len(told))
        return told

    def waiting_for_chat(self) -> int:
        """How many wait for the chat to be quiet."""
        try:
            rows = self.db.query("SELECT metadata FROM notifications WHERE read = 0 AND metadata LIKE ?",
                                 ("%chat_hold%",))
        except Exception:
            return 0
        return sum(1 for row in rows if (_meta(row).get("delivery") or {}).get("chat_hold") and _meta(row).get("held"))

    def _after_quiet(self, now: datetime) -> List[str]:
        from ..common.notifications import POP
        since = (now - timedelta(hours=RELEASE_WITHIN_HOURS)).isoformat()
        try:
            rows = self.db.query("SELECT * FROM notifications WHERE read = 0 AND created_at >= ? AND metadata LIKE ? "
                                 "ORDER BY created_at", (since, "%after_quiet%"))
        except Exception:
            log.debug("what the quiet held could not be read", exc_info=True)
            return []
        told: List[str] = []
        for row in rows:
            meta = _meta(row)
            said = dict(meta.get("delivery") or {})
            if not said.get("after_quiet"):
                continue
            said.update(after_quiet=False, released_at=now.isoformat())
            # SHOWN WHERE IT WAS TOLD (common/notifications.py `release`): the side panel places it by this.
            meta.update(delivery=said, level=POP, released="after the quiet", released_at=now.isoformat())
            self.notifications.set_metadata(row["id"], meta)
            told.append(str(row["id"]))
            bus = getattr(self.notifications, "bus", None)
            if bus is not None:
                quiet_hours = getattr(self.notifications, "_in_quiet_hours", None)
                bus.publish("notification.created", {**dict(row), "metadata": meta, "read": False,
                                                     "quiet": bool(quiet_hours()) if callable(quiet_hours) else False})
        if told:
            log.info("the quiet is over: %d told now", len(told))
        return told

    def waiting_for_quiet(self) -> int:
        """How many wait for the quiet to be over."""
        try:
            rows = self.db.query("SELECT metadata FROM notifications WHERE read = 0 AND metadata LIKE ?",
                                 ("%after_quiet%",))
        except Exception:
            return 0
        return sum(1 for row in rows if (_meta(row).get("delivery") or {}).get("after_quiet"))

    def begin(self) -> None:
        """Its clock: whether a quiet is over, every LOOK_SECONDS (the application started)."""
        self._stop.clear()
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._loop, name="delivery", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(LOOK_SECONDS):
            try:
                self.look()
            except Exception:                               # pragma: no cover - looked again later
                log.warning("the delivery could not look whether the quiet is over", exc_info=True)

    def status(self) -> Dict[str, Any]:
        return {"quiet": self.quiet(), "waiting_for_quiet": self.waiting_for_quiet(),
                "chatting": self.chatting(), "waiting_for_chat": self.waiting_for_chat()}


__all__ = ["Delivery", "SENDERS", "links_of", "LINKED_HOURS", "RELEASE_WITHIN_HOURS", "LOOK_SECONDS",
           "CHAT_QUIET_MINUTES", "CHATTING_NAME"]
