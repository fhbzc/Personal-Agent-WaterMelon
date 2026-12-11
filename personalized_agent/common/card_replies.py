"""A CARD'S OWN QUICK REPLIES (the user, 2026-11-24, of a "Heads up" about a work's question waiting that offered
"Got it / Remind me later / Not needed": "这个快速回复也不对"; 2026-11-25, of a card of three options offering two:
"怎么只有option 1和3" - every option its own reply).

What a card offers, in this order - never by its words, always by what it is linked to:

1. A CARD ABOUT A HELD QUESTION - a work's question still open (approvals_held, kind "work_question"; app.ask_from_work),
   linked BY ITS ID: named by the call that wrote the card, from the questions it was given (`open_questions`), or by
   the card's own run, project and to-do, or by the card it follows up. THAT question's own answers, each answering it
   (/api/approvals/decide, key "held:<id>", the choice as its text) - as the question's own card; with no choices,
   none (the box under the card takes the answer).
2. THE REPLIES THE CALL THAT WROTE THE CARD WROTE FOR IT ("replies": 0-4 short ones that fit it - a reminder: Done /
   Remind me later; a recommendation: Useful / Not interested; a plain note: none or one): each SAID - pressed, it is
   the user's words in the card's own thread (notes.js sideQuickOrder), as the side panel's generic ones are; [] - no
   buttons at all.
3. Neither: nothing from here - the side panel's generic words for its kind (notes.js SIDE_QUICK), for cards made
   before (2026-11-24).
"""

from __future__ import annotations

import json
import logging
from typing import Any, Dict, Iterable, List, Optional

from .md_words import md_line

log = logging.getLogger(__name__)

#: At most so many replies on a card, each so long.
MOST_REPLIES, REPLY_CHARS = 4, 40
#: The open questions a call is shown, the newest first.
QUESTIONS_SHOWN = 8
#: Where a question's answer goes (agent/approvals.py `decide`).
DECIDE_PATH = "/api/approvals/decide"
#: The kind held for a work's question (app.ask_from_work).
WORK_QUESTION = "work_question"

#: The words a call is told, of the replies it writes (decide.py, heartbeat/judgment/look.py).
REPLIES_RULE = ('"replies": 0 to 4 short replies (a few words each, in the display language) the user would press '
                'to answer THIS card - a reminder: "Done", "Remind me later"; a recommendation: "Useful", "Not '
                'interested"; a card about a decision or a choice among options: EVERY one of its options, each '
                'its own reply, NONE LEFT OUT - the user chooses, not you, however unwise one looks (say why in the '
                'card instead); one more ("Let me check first") only if there is room; more options than fit - none, '
                'the box under the card takes the answer; a plain note: none or one. [] for none. "question": when the card is about one of the QUESTIONS WAITING FOR THE USER\'S ANSWER, its id '
                '(its own answers go on the card then); else empty.')


def said_replies(given: Any) -> Optional[List[Dict[str, str]]]:
    """The replies a call wrote, as a card's quick items with no path - each said as the user's words. None when it
    wrote none at all (not a list): the card keeps the generic ones; [] when it said none fit."""
    if not isinstance(given, list):
        return None
    out: List[Dict[str, str]] = []
    seen = set()
    for one in given:
        label = " ".join(str((one.get("label") if isinstance(one, dict) else one) or "").split())[:REPLY_CHARS]
        if label and label.lower() not in seen:
            seen.add(label.lower())
            out.append({"label": label})
    return out[:MOST_REPLIES]


def question_quick(ident: str, choices: Iterable[Any]) -> List[Dict[str, Any]]:
    """A held question's own answers as a card's quick items - each answering it (as app.ask_from_work's card)."""
    labels = [" ".join(str(one or "").split())[:80] for one in choices or []]
    return [{"label": one, "path": DECIDE_PATH, "body": {"key": f"held:{ident}", "yes": True, "text": one}}
            for one in labels if one][:MOST_REPLIES]


def _payload(row: Dict[str, Any]) -> Dict[str, Any]:
    try:
        found = json.loads(row.get("payload") or "{}")
    except (TypeError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _shown(row: Dict[str, Any]) -> Dict[str, Any]:
    payload = _payload(row)
    stage = payload.get("work_stage") if isinstance(payload.get("work_stage"), dict) else {}
    return {"id": str(row.get("id") or ""), "question": md_line(payload.get("question") or row.get("title"))[:300],
            "choices": [str(one) for one in payload.get("choices") or [] if str(one).strip()][:MOST_REPLIES],
            "about": str(payload.get("title") or stage.get("text") or "")[:160],
            "run": str(payload.get("run") or ""), "project": str(stage.get("project") or ""),
            "todo": str(stage.get("todo") or "")}


def open_questions(db: Any, most: int = QUESTIONS_SHOWN) -> List[Dict[str, Any]]:
    """The work's questions still waiting for the user's answer, the newest first: {id, question, choices, about, run,
    project, todo}."""
    if db is None:
        return []
    try:
        rows = db.query("SELECT id, title, payload FROM approvals_held WHERE status = 'open' AND kind = ? "
                        "ORDER BY at DESC LIMIT ?", (WORK_QUESTION, int(most)))
    except Exception:
        log.debug("the questions waiting could not be read", exc_info=True)
        return []
    return [_shown(dict(row)) for row in rows or []]


def open_question(db: Any, ident: str) -> Optional[Dict[str, Any]]:
    """One work's question by its id - while it is still open."""
    if db is None or not str(ident or "").strip():
        return None
    try:
        row = db.query_one("SELECT id, title, payload FROM approvals_held WHERE id = ? AND status = 'open' AND kind = ?",
                           (str(ident).strip(), WORK_QUESTION))
    except Exception:
        log.debug("a question waiting could not be read", exc_info=True)
        return None
    return _shown(dict(row)) if row else None


def _held_of_card(db: Any, notification: str) -> str:
    """The held question a card told before is about: the question's own card, or one linked to it."""
    if db is None or not notification:
        return ""
    try:
        row = db.query_one("SELECT metadata FROM notifications WHERE id = ?", (notification,))
        meta = json.loads((row or {}).get("metadata") or "{}") if row else {}
    except Exception:
        return ""
    for key in ("work_question", "about_question"):
        if isinstance(meta, dict) and isinstance(meta.get(key), dict) and meta[key].get("held"):
            return str(meta[key]["held"])
    return ""


def question_of(db: Any, named: Iterable[Any] = (), run: str = "", project: str = "", todos: Iterable[Any] = (),
                follows: str = "") -> Optional[Dict[str, Any]]:
    """THE HELD QUESTION A CARD IS ABOUT, BY ID - one still open: the id its call named, the question of the card it
    follows up, else the one asked by its run or about its project's to-do. None when it is about none."""
    for ident in list(named or []) + [_held_of_card(db, str(follows or ""))]:
        found = open_question(db, str(ident or ""))
        if found is not None:
            return found
    run, project = str(run or ""), str(project or "")
    todos = {str(one) for one in todos or [] if one}
    if not (run or (project and todos)):
        return None
    for one in open_questions(db, most=50):
        if (run and one["run"] == run) or (project and one["project"] == project and one["todo"] in todos):
            return one
    return None


def quick_for(db: Any, replies: Any = None, named: Iterable[Any] = (), run: str = "", project: str = "",
              todos: Iterable[Any] = (), follows: str = "") -> Dict[str, Any]:
    """WHAT A CARD OFFERS: {"quick": [...], "about_question": {"held": id}} - a held question's own answers when it is
    about one; else {"quick": the replies written for it} - [] none; else {} (the side panel's generic words)."""
    held = question_of(db, named=named, run=run, project=project, todos=todos, follows=follows)
    if held is not None:
        return {"quick": question_quick(held["id"], held["choices"]), "about_question": {"held": held["id"]}}
    said = said_replies(replies)
    return {"quick": said} if said is not None else {}


__all__ = ["said_replies", "question_quick", "open_questions", "open_question", "question_of", "quick_for",
           "REPLIES_RULE", "DECIDE_PATH", "MOST_REPLIES"]
