"""CHAT ABOUT THIS (the user, 2026-11-28: "所有agent给的消息，除了快速按钮，不给chat bar, 所有需要chat的，有个chat about this
按钮"; "是的开始做").

No card has a box of its own any more. Its "Chat about this" puts the card in the side panel's one chat as a reference
("About: <its title>"), and what the user then says goes to the main chat with that card said in full beside it - its
words, why it was raised, its answers, and the keys its tools take - so the chat acts on THAT card (a question it
holds answered with waiting_for_user, a work card's buttons with work_card_act, a report's item with
report_item_answer) and says what it did. Kept with the user's message ("about"), drawn over it; the card itself read
and its words a lesson, as a reply on it always was (app.learn_answer).

The kinds a reference may be - each the ids its card has, and what the page knew of it (its title):
  card         a notification card: `note` (its id)
  report_item  one thing of a report card: `note`, its `section`, `title`, and `key` when it waits for an approval
  report_ask   what a report event asks: `event`, `ref`, `key`, `issue`
  activity     a Work card: `id` (wa_...)
  ongoing      an Ongoing work item: `ref`
  waiting      a question in the Waiting for you drawer: `key` (held:...)
  thing        a thing of the user's: `id` (th_...)
  task         a work asked in the chat, from its word there ("... is waiting for you", "... is done"): `id` (cw_...)
  message      one of the agent's answers in the chat itself: `message` (its id) - its words, when it was said, and what
               it answered (the user, 2026-12-13: "每个chat都可以refer (chat about this), 会给chat的内容，时间等做为context")
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional, Tuple

log = logging.getLogger(__name__)

KINDS = ("card", "report_item", "report_ask", "activity", "ongoing", "waiting", "thing", "task", "approval", "message")
#: The ids a reference may carry, each kept as text.
IDS = ("note", "message", "key", "id", "ref", "event", "issue", "section")
MOST_WORDS = 2500

HEAD = ("THE USER PRESSED \"CHAT ABOUT THIS\" ON ONE OF YOUR CARDS - what they say now is about IT, and about it "
        "alone (\"this\", \"it\", \"yes\", \"skip it\" mean this card):")
HOW = ("What they say is their word on this card. Do what it asks AS THEIR OWN PRESS WOULD, with your tools and the keys "
       "given here (never search for a key, never ask them for one): a question it holds - waiting_for_user with its "
       "key; a Work card's own buttons (answer, not needed, looks good, needs changes, resume, I did it - did_mine) - "
       "work_card_act with its id; a thing of theirs (its_thing) to close - close_thing, to tell it something - "
       "update_thing; a report's item that waits for an approval - report_item_answer. A question about it: answer from what is "
       "given here, looking further only when that is not enough. Then say in a line what you did with it.")


def _clip(value: Any, most: int = MOST_WORDS) -> str:
    text = str(value or "").strip()
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


def reference(raw: Any) -> Optional[Dict[str, str]]:
    """What the page sent, held to its shape: a kind of KINDS, its ids as text, its title - None for what is none."""
    if not isinstance(raw, dict):
        return None
    kind = str(raw.get("kind") or "").strip()
    if kind not in KINDS:
        kind = "card" if raw.get("note") else ""
    if not kind:
        return None
    out = {"kind": kind, "title": _clip(raw.get("title"), 200)}
    for key in IDS:
        if str(raw.get(key) or "").strip():
            out[key] = _clip(raw.get(key), 200)
    return out if len(out) > 2 or out.get("title") else None


def _card(app: Any, note: str) -> Dict[str, Any]:
    shown = app.notifications.get(note) if note and getattr(app, "notifications", None) is not None else None
    if not shown:
        return {}
    meta = shown.get("metadata") or {}
    out: Dict[str, Any] = {"card": note, "title": shown.get("title") or "", "said": _clip(shown.get("message")),
                           "why_it_was_raised": _clip(meta.get("reason"), 600)}
    # A recommendation's made before 2026-12-04 kept its answers as bare words.
    quick = [str((one.get("label") if isinstance(one, dict) else one) or "") for one in meta.get("quick") or []]
    if quick:
        out["its_answers"] = [one for one in quick if one]
    asked = meta.get("work_question") if isinstance(meta.get("work_question"), dict) else {}
    if asked.get("held"):
        out["the_question_it_holds_key"] = f"held:{asked['held']}"
    context = meta.get("context") if isinstance(meta.get("context"), dict) else {}
    if context.get("project"):
        out["its_thing"] = str(context["project"])
    if isinstance(meta.get("delivered"), dict) and meta["delivered"].get("run"):
        out["the_work_run"] = str(meta["delivered"]["run"])
    if isinstance(meta.get("approval"), dict) and meta["approval"].get("key"):
        out["the_approval_key"] = str(meta["approval"]["key"])
    return out


def _activity(app: Any, ident: str) -> Dict[str, Any]:
    store = getattr(app, "work_activity", None)
    one = store.get(ident) if store is not None and ident else None
    if not one:
        return {}
    out = {"work_card": ident, "title": one.get("title") or "", "what_it_needs": one.get("needs") or "",
           "why": one.get("why") or "", "the_work_run": one.get("run") or "", "its_thing": one.get("project") or ""}
    replied = one.get("replied") or {}
    if replied.get("words"):
        # WHAT THEY REPLIED ON IT BEFORE (the user, 2026-12-03): what they say now comes after it - more to that reply.
        out["the_user_replied_on_it_before"] = {"words": replied["words"], "at": replied.get("at") or ""}
    if one.get("question"):
        out["the_question_it_holds_key"] = f"held:{one['question']}"
        held = app.db.query_one("SELECT title, payload FROM approvals_held WHERE id = ?", (str(one["question"]),))
        if held:
            out["the_question"] = held["title"]
            try:
                out["its_answers"] = list((json.loads(held["payload"] or "{}") or {}).get("choices") or [])
            except ValueError:
                pass
    return {key: value for key, value in out.items() if value}


def _thing(app: Any, ident: str) -> Dict[str, Any]:
    """A THING, AS ITS CARD SHOWS IT (a wait with no card of its own; the user, 2026-12-03: every card its chat)."""
    things = getattr(app, "things", None)
    one = things.get(ident) if things is not None and ident else None
    if not one:
        return {}
    keep = {"its_thing": one["id"], "title": one.get("title") or "", "status": one.get("status") or "",
            "why": one.get("why") or "", "waiting": one.get("waiting") or {}, "due": one.get("due") or ""}
    return {key: value for key, value in keep.items() if value}


def _task(app: Any, ident: str) -> Dict[str, Any]:
    """A WORK ASKED IN THE CHAT, FROM ITS WORD THERE (the user, 2026-12-04: "为什么这个不能chat about this" - "加上"): its
    thing as its card shows it, and where its work stands now - what it waits for from the user (each click or answer,
    with its key), what it handed, its run."""
    works = getattr(app, "chat_work", None)
    row = works._row(ident) if works is not None and str(ident or "").startswith("cw_") else None
    if not row:
        return {}
    out: Dict[str, Any] = _thing(app, str(row.get("thing") or "")) if row.get("thing") else {}
    out.setdefault("title", row.get("label") or row.get("title") or "")
    try:
        said = works.state(row)
    except Exception:
        log.info("the work chatted about could not be read", exc_info=True)
        said = {}
    out["its_work_now"] = said.get("state") or ""
    if said.get("run"):
        out["the_work_run"] = said["run"]
    asks = []
    for one in said.get("asks") or []:
        ask = {"what": _clip(one.get("what"), 300),
               "kind": "an answer" if one.get("kind") == "question" else "a click"}
        if one.get("kind") == "question" and one.get("key"):
            ask["the_question_it_holds_key"] = one["key"]
        asks.append(ask)
    if asks:
        out["what_it_waits_for_from_the_user"] = asks
    elif said.get("why"):
        out["why"] = _clip(said["why"], 600)
    made = [one.get("title") for one in said.get("deliverables") or [] if one.get("title")]
    if made:
        out["what_it_handed"] = made
    if said.get("report"):
        out["its_report"] = _clip(said["report"], 1200)
    return {key: value for key, value in out.items() if value not in ("", None, [], {})}


def _approval(app: Any, ident: str) -> Dict[str, Any]:
    """A CARD ASKING FOR THE USER'S CLICK (common/action_requests.py; the user, 2026-12-12: "各种approval的card, 也有chat
    about this 按钮，我可以在主界面问"): what it asks, what approving does, why, where and with which account, how it
    stands - to be talked of. Approved or declined only by the user's own press on it, never by the chat."""
    store = getattr(app, "action_requests", None)
    one = store.get(ident) if store is not None and ident else None
    if not one:
        return {}
    asks = one.get("asks") if isinstance(one.get("asks"), dict) else {}
    keep = {"approval_card": one.get("id"), "what_it_asks": _clip(asks.get("overview") or one.get("what"), 1200),
            "its_kind": one.get("kind"), "if_approved": _clip(one.get("does"), 600), "why": _clip(one.get("why"), 600),
            "site": one.get("site"), "account": one.get("account"), "its_state": one.get("status"),
            "for_the_work": one.get("project_title") or one.get("project"), "the_work_run": one.get("run"),
            "approved_only_by": "the user's own press on its Approve button - never by you"}
    return {key: value for key, value in keep.items() if value not in ("", None)}


#: What "Chat about this" on one of the chat's own answers says (a message, not a card: nothing of it to press).
MESSAGE_HEAD = ("THE USER PRESSED \"CHAT ABOUT THIS\" ON ONE OF YOUR EARLIER ANSWERS IN THIS CHAT - what they say now is "
                "about IT (\"this\", \"it\" mean that answer):")
MESSAGE_HOW = "Take what they say as said of that answer, when it was said; look further only when this is not enough."


def _local(at: Any) -> str:
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(at)).astimezone().strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError):
        return str(at or "")


def _message(app: Any, ident: str) -> Dict[str, Any]:
    """ONE OF THE CHAT'S OWN ANSWERS: its words, when it was said (the user's time), and the user's message it answered."""
    store = getattr(app, "conversations", None)
    one = store.message(ident) if store is not None and ident else None
    if not one or one.get("role") != "assistant":
        return {}
    out: Dict[str, Any] = {"your_answer": _clip(one.get("content")), "said_at": _local(one.get("created_at"))}
    # BEFORE IT - by its time, and in the same instant by the order written (a clock's tick holds several).
    before = app.db.query_one(
        "SELECT content, created_at FROM messages WHERE conversation_id = ? AND role = 'user' AND (created_at < ? "
        "OR (created_at = ? AND rowid < (SELECT rowid FROM messages WHERE id = ?))) "
        "ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (one.get("conversation_id"), one.get("created_at"), one.get("created_at"), ident))
    if before and str(before["content"] or "").strip():
        out["what_it_answered"] = {"the_user_said": _clip(before["content"], 800), "at": _local(before["created_at"])}
    return out


def _ongoing(app: Any, ref: str) -> Dict[str, Any]:
    items = getattr(app, "ongoing_items", None)
    one = items.one(ref) if items is not None and ref else None
    if not one:
        return {}
    keep = {key: one.get(key) for key in ("id", "title", "question", "why", "state", "work", "run") if one.get(key)}
    button = one.get("button") if isinstance(one.get("button"), dict) else {}
    if button.get("key") or one.get("key"):
        keep["the_question_it_holds_key"] = button.get("key") or one.get("key")
    if button.get("choices"):
        keep["its_answers"] = list(button["choices"])
    return keep


def said_about(app: Any, raw: Any) -> Tuple[str, Optional[Dict[str, str]]]:
    """THE CARD, AS THE CHAT IS GIVEN IT: (the words put beside the user's message, the reference kept with it).
    ("", None) for none."""
    about = reference(raw)
    if about is None:
        return "", None
    kind = about["kind"]
    found: Dict[str, Any] = {}
    try:
        if kind in ("card", "report_item"):
            found = _card(app, about.get("note", ""))
        elif kind == "activity":
            found = _activity(app, about.get("id", ""))
        elif kind == "ongoing":
            found = _ongoing(app, about.get("ref", ""))
        elif kind == "thing":
            found = _thing(app, about.get("id", ""))
        elif kind == "task":
            found = _task(app, about.get("id", ""))
        elif kind == "approval":
            found = _approval(app, about.get("id", ""))
        elif kind == "message":
            found = _message(app, about.get("message", ""))
    except Exception:
        log.info("the card chatted about could not be read whole", exc_info=True)
    if kind == "report_item":
        found["the_item_of_the_report"] = {"section": about.get("section", ""), "title": about.get("title", "")}
        if about.get("key"):
            found["the_item_approval_key"] = about["key"]
    elif kind == "report_ask":
        found.update({"report_event": about.get("event", ""), "its_ref": about.get("ref", ""),
                      "the_approval_key": about.get("key", ""), "issue": about.get("issue", ""),
                      "what_it_asks": about.get("title", "")})
    elif kind == "waiting":
        found.update({"the_question_it_holds_key": about.get("key", ""), "the_question": about.get("title", "")})
    if not found.get("title") and about.get("title"):
        found["title"] = about["title"]
    found = {key: value for key, value in found.items() if value not in ("", None, [], {})}
    words = json.dumps(found, ensure_ascii=False, default=str, indent=1)
    if kind == "message":
        return f"\n\n{MESSAGE_HEAD}\n{words}\n{MESSAGE_HOW}\n", about
    return f"\n\n{HEAD}\n{words}\n{HOW}\n", about


def after(app: Any, about: Optional[Dict[str, str]], message: str) -> None:
    """ITS WORD ON THE CARD KEPT, AS A REPLY ON IT ALWAYS WAS (app.notification_chat): the card read, and what they said
    of it a lesson - nothing more said in the chat (their message is there already)."""
    if not about or not str(message or "").strip():
        return
    note = about.get("note", "")
    if about.get("kind") not in ("card", "report_item") or not note:
        return
    try:
        shown = app.notifications.get(note)
        if shown is None:
            return
        app.notifications.mark_read(note)
        meta = shown.get("metadata") or {}
        if meta.get("question_id"):
            app.questions.expire(str(meta["question_id"]))
        app.learn_answer(shown, "chat_reply", "the user chatted about it", said=str(message), tell_side=False)
    except Exception:
        log.info("the card chatted about could not be marked", exc_info=True)


# -- the chat's tool for a Work card's own buttons -------------------------------------------------------------------
ACTS = ("answer", "not_needed", "accept", "changes", "resume", "did_mine")


def add_tools(registry: Any, app: Any) -> None:
    """work_card_act: a Work card's own button pressed for the user, when they say so in the chat (chat_work.act - as
    their press would be, kept on the card and as a lesson)."""
    from ..models.base import ToolSpec

    def run(args: Dict[str, Any]) -> Any:
        works = getattr(app, "chat_work", None)
        if works is None:
            return {"error": "the Work panel is not ready"}
        action = str(args.get("action") or "").strip()
        if action not in ACTS:
            return {"error": f"action is one of {', '.join(ACTS)}"}
        return works.act(str(args.get("id") or ""), action, str(args.get("text") or ""))

    if not registry.has("work_card_act"):
        registry.add(ToolSpec(
            "work_card_act",
            "Press one of a Work card's own buttons for the user, when THEY say so here: answer (its question, in "
            "`text` - a choice or their words), not_needed, accept (looks good), changes (what to change, in `text`), "
            "resume, did_mine (I did it: their part of a wait done). `id`: the card's (wa_...), as \"Chat about this\" gives it. Carried out as their press would be.",
            {"type": "object", "properties": {"id": {"type": "string"}, "action": {"type": "string", "enum": list(ACTS)},
                                              "text": {"type": "string"}}, "required": ["id", "action"]}), run)


__all__ = ["KINDS", "reference", "said_about", "after", "add_tools", "HEAD"]
