"""WHAT THE REFLECTION GIVES THE CHAT, THE GLANCE AND THE AGENT'S CHATS (the user, 2026-12-20: "那感觉所有都确定了，
reflection按照C5版本替换，然后这个主动提示也变成现在的想法" - then "下一步"). The words are the trials' own - C5 for the chat
(scratchpad trial_d chat_test_f.py: CONNECT5, the portrait, the people's head), P2 for the glance and the opening
(proactive2.py: LOOK_ADD2, OPEN_REASON, the fixed daily part; proactive_test.py: OPEN_ADD).

WHAT IS FIXED FOR THE DAY GOES LAST IN THE SYSTEM TEXT, cached (the user, 2026-12-20: "要注意合理利用cache，想说的事情是每
天固定的，因为是reflection加的"): the portrait and what the agent means to bring up change once a day, with the review;
what changes each call - the screen, the last hours' states, the people in them - goes in the message.

Nothing written by the reflection yet (its first days): each part is "" / [] and what is given is as before."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Set

log = logging.getLogger(__name__)

# -- THE CHAT (trial C5) ----------------------------------------------------------------------------------------------
#: The rule in place of the trials' "in a line or two" (the user, 2026-12-20: "尽可能把所有的knowledge piece connect起来").
#: THE ANSWER FIRST, MADE OF ALL THAT IS KNOWN (the user, 2026-12-22: "不是比，而是和已知事实进行联系，综合考虑背景知识进行回答",
#: "你告诉他可以搜", "联系之前的事情，但是不需要先总结"): asked to connect "before you answer", replays wrote the connecting
#: out as the reply - 600 characters of working notes, then a reply of nothing else. Those were one-call replays with no
#: thinking and no tools; replayed as the chat runs (its own Claude Code call, its tools, a question of where a group
#: should eat), this wording opened with the answer and used the group's past meals - and one more line asking it not to
#: sum up opened with a table of what it had read ("你改一下吧", 2026-12-23: back to this one).
CONNECT5 = ("Before you answer, connect the question with all you know that bears on it - the people in it and what they "
            "have done together before, what came of it, their tastes, where things stand now - and answer from all of "
            "that together, the background weighed in. What you do not have, search for: search_context finds the "
            "records of given people (people: their ids, people_mode all for those together) - past occasions with "
            "them, what they said and chose. Put the answer first in the reply. The user's character, as the picture below has it: shape your advice to how they are - how they decide, what they put "
            "off, what they care about - and say so where it helps. Their mood and their tastes. Each person in it: who "
            "that person is and their character, how they stand with the user, and what is open between them - remind "
            "the user of what is due or slipping. And what the user would not think of themselves. You may infer and guess "
            "beyond what the records say - about the people, how the user feels toward them, what may come next - saying "
            "it is a guess and what it rests on. Check dates, amounts and who said what in the records themselves.")
#: The portrait, in the chat's system text.
CHAT_PORTRAIT = ("\nWHAT THE AGENT KNOWS OF THE USER NOW (written by its reflection on {day} from its long-term memory; a "
                 "picture to read, not checked facts):\n{text}\n")
#: Said once the people have their lines.
CHAT_PEOPLE = ("Under the records found, PEOPLE IN THESE RECORDS gives each person's line - who they are to the user and how "
               "things stand now - how they stand with the user, whole, and what is open with them now; those only named "
               "there are opened by read_found with their id.\n")

# -- THE STATE STEP (trial C10) ----------------------------------------------------------------------------------------
#: WHO THEY ARE, FOR READING HOW THEY FEEL (the user, 2026-12-22: "你说的话当作"你选择表现出来的"，结合性格和处境去猜背后
#: 的意思"; "情绪...能不能改成多种"; "允许在情绪的时候进行猜测"; of the portrait given to it: "你试试" - then "改吧"): replayed
#: on four of 12-21's evening calls, a line that stung read as play without it; with it, "a real sense of falling short"
#: among the readings, from what else was going on for them.
STATE_KNOWS = ("\n\nWHAT THE AGENT KNOWS OF THE USER (written by its daily review this morning; a picture to read, not "
               "checked facts) - read how they feel with who they are:\n{text}")


def for_the_state_step(memory: Any, at: Any = None) -> str:
    """THE PORTRAIT, AFTER THE STATE STEP'S SYSTEM TEXT (STATE_KNOWS); "" with none written yet."""
    if memory is None:
        return ""
    try:
        piece = memory.portrait(at)
        text = str((piece or {}).get("text") or "").strip()
        return STATE_KNOWS.format(text=text) if text else ""
    except Exception:
        log.debug("the portrait could not be read for the state step", exc_info=True)
        return ""


# -- THE GLANCE (trial P2) ----------------------------------------------------------------------------------------------
LOOK_ADD2 = ("\n\nTHE RECENT STATES (\"recent_states\": what the user has been doing these three hours and how they felt, as "
             "the agent wrote it down) and THE PEOPLE IN IT (\"people_in_it\": each one's line - who they are to the user, how things stand - "
             "how they stand with the user, whole, and what is open with them) are given too, and below, WHAT THE AGENT KNOWS OF THE USER and WHAT IT MEANS TO "
             "BRING UP. Use them in judging what matters to the user now, as a friend who knows them this well would. "
             "When you start one, write in \"why\" your REASON for waking the "
             "larger model - what you saw, which thing it bears on, why now - as a pointer it will weigh, not orders; put "
             "the thing's name in \"topic\" when it is one it means to bring up.")
#: (A FRIEND'S JUDGEMENT, NO LIST OF WHAT A CHAT MAY BE FOR - trial C7b, the user, 2026-12-22: "这些都可以，改吧".)
#: The glance's notes, given in its system text rather than with each glance (the user, 2026-12-20: cached).
LOOK_NOTES = "\n\nTHE NOTES, given here once rather than with each glance:\n"

# -- THE OPENING (trial P2: OPEN_ADD of P1, then OPEN_REASON) ---------------------------------------------------------------
OPEN_ADD = ("\n\nWHAT THE AGENT KNOWS OF THE USER (\"what_the_agent_knows_of_the_user\", written by its daily review this "
            "morning - a picture to read, not checked facts) and THE PEOPLE IN IT (\"people_in_it\", and under the records "
            "your searches find: each one's line, how they stand with the user, whole, and what is open with them) are given "
            "too. Bring in all of it that bears on what you say and connect the "
            "pieces: the user's character - shape what you say to how they are; their mood and tastes; each person in it - "
            "who that person is, how they stand with the user, what is open between them - and remind them of what is due "
            "or slipping; and what they would not think of themselves. You may infer and guess beyond the records, saying "
            "it is a guess and what it rests on. Keep to the length above.")
OPEN_REASON = ("\n\nTHE GLANCE'S \"why_now\" IS ITS REASON FOR WAKING YOU - a pointer, not orders. Weigh it with all you are "
               "given (the screen, \"recent_states\", \"people_in_it\", what the agent knows of the user and what it means to "
               "bring up, below) and say what you judge best now - on what it pointed to, on something better, or nothing.")

#: The last hours' states given with a glance and an opening.
STATES_HOURS = 3


def _local_day(at: Any) -> str:
    try:
        moment = datetime.fromisoformat(str(at).replace("Z", "+00:00"))
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=timezone.utc)
        return moment.astimezone().strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return str(at or "")[:10]


def chat_part(memory: Any, at: Any = None) -> str:
    """THE CHAT'S SYSTEM TEXT ADDED (trial C5): the connect rule, the portrait, the people's head - "" with no portrait."""
    if memory is None:
        return ""
    try:
        piece = memory.portrait(at)
        if not piece or not str(piece.get("text") or "").strip():
            return ""
        out = CONNECT5 + "\n" + CHAT_PORTRAIT.format(day=_local_day(piece.get("at")), text=str(piece["text"]).strip())
        if memory.people_notes(at):
            out += CHAT_PEOPLE
        return out
    except Exception:
        log.debug("the portrait could not be given to the chat", exc_info=True)
        return ""


def fixed_part(memory: Any, at: Any = None) -> str:
    """THE FIXED DAILY PART (trial P2 `fixed`): the portrait and what the agent means to bring up - the end of the glance's
    and the opening's system text; "" with no portrait."""
    if memory is None:
        return ""
    try:
        piece = memory.portrait(at)
        if not piece or not str(piece.get("text") or "").strip():
            return ""
        items = (memory.bring_up(at) or {}).get("items") or []
        lines = "\n".join(f"- {i.get('note') or i.get('name')}: {i.get('what')} | why: {i.get('why')} | when: "
                          f"{i.get('when')} | until: {i.get('until')}" for i in items)
        return (f"\n\nWHAT THE AGENT KNOWS OF THE USER (written by its daily review this morning; a picture to read, not "
                f"checked facts):\n{str(piece['text']).strip()}\n\nWHAT IT MEANS TO BRING UP (written by the same review "
                f"this morning; fixed for the day):\n{lines}")
    except Exception:
        log.debug("the fixed daily part could not be read", exc_info=True)
        return ""


#: Of a state's emotion, so much is given.
EMOTION_GIVEN = ("feeling", "about", "strength", "tone", "trend", "sure", "why", "readings")


def recent_states(db: Any, now: Optional[datetime] = None, hours: float = STATES_HOURS) -> Dict[str, Any]:
    """THE LAST HOURS' STATES, WHOLE (trial P2 `states`): {"states": [{at, title, detail, and its "emotion" where it has
    one}], "people": [ids in their metadata]}, oldest first. (The trial compared a "T" time with a " " one and so read the whole UTC day; here the three
    hours, as agreed.)"""
    moment = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    since = (moment - timedelta(hours=hours)).isoformat()
    out: List[Dict[str, Any]] = []
    pids: List[str] = []
    try:
        rows = db.query("SELECT title, detail, created_at, metadata FROM states WHERE created_at <= ? AND created_at > ? "
                        "ORDER BY created_at", (moment.isoformat(), since))
    except Exception:
        log.debug("the recent states could not be read", exc_info=True)
        return {"states": [], "people": []}
    from ...common.times import shown
    for r in rows:
        one = {"at": shown(r["created_at"], mark=False)[:16], "title": r["title"], "detail": r["detail"]}
        out.append(one)
        try:
            md = json.loads(r["metadata"] or "{}")
        except (TypeError, ValueError):
            md = {}
        # HOW THEY FELT IN IT (the user, 2026-12-22: "情绪肯定要加"): the state step's reading, its other readings too -
        # their own words of it as quoted, never the records' ids.
        feeling = md.get("emotion") if isinstance(md, dict) else None
        if isinstance(feeling, dict) and str(feeling.get("feeling") or "").strip():
            one["emotion"] = {**{k: feeling[k] for k in EMOTION_GIVEN if feeling.get(k)},
                              "quotes": [str(q.get("quote") or "")[:200] for q in feeling.get("evidence") or []
                                         if isinstance(q, dict) and q.get("quote")][:3]}
        for p in (md.get("people") or []) if isinstance(md, dict) else []:
            if isinstance(p, dict) and p.get("id") and p["id"] not in pids:
                pids.append(str(p["id"]))
    return {"states": out, "people": pids}


#: Of the people only named on the screen or in the records' words, so many given whole; the rest by name and id.
NAMED_MOST = 10


def people_in(memory: Any, text: str, pids: Iterable[str] = (), at: Any = None,
              shown: Optional[Set[str]] = None, more: Iterable[str] = ()) -> List[str]:
    """THE PEOPLE IN IT (trial P2 `people_for`): those named in `text`, then `pids` - each one whole (line, paragraph,
    what is open with them); [] with no notes. `more`: other words, most telling first - the records' words, the screen
    (the user, 2026-12-22: "主聊天也拿屏幕文字和挑出来的记录正文去匹配名字" - "好的"): of the people named only there, the
    most named first, NAMED_MOST given whole and the rest by name and id, for read_found."""
    if memory is None:
        return []
    try:
        seen: List[str] = []
        for p in list(memory.named_in(text)) + list(pids):
            if p and p not in seen:
                seen.append(p)
        rest: List[str] = []
        texts = [one for one in more if str(one or "").strip()]
        if texts:
            notes = memory.people_notes(at)
            for words in texts:
                for p in memory.named_counts(words):
                    if p not in seen and p not in rest and p in notes and p not in (shown or ()):
                        rest.append(p)
            seen += rest[:NAMED_MOST]
            rest = rest[NAMED_MOST:]
        lines = memory.people_lines(seen, at, shown) if seen else []
        if rest:
            notes = memory.people_notes(at)
            lines.append("ALSO NAMED, NOT GIVEN HERE (read_found with an id opens them): "
                         + "; ".join(f"{p} {notes.get(p, {}).get('name', '')}" for p in rest))
        return lines
    except Exception:
        log.debug("the people could not be read", exc_info=True)
        return []


def people_of(found: Any) -> List[str]:
    """The people ids of the records a search found (each one's "people")."""
    out: List[str] = []
    items = found.get("found") if isinstance(found, dict) else found
    for one in items or []:
        if not isinstance(one, dict):
            continue
        said = one.get("people") or []
        for p in (said.split() if isinstance(said, str) else said):
            if isinstance(p, str) and p.startswith("person_") and p not in out:
                out.append(p)
    return out


def with_people(memory: Any, outcome: Any, shown: Optional[Set[str]] = None, at: Any = None) -> Any:
    """A SEARCH'S RESULTS WITH THE PEOPLE IN THEM (trial mcp_wm_p.py): under them, each person whole once a conversation
    (`shown`) - the first NAMED_MOST of them, in the order the results name them, and the rest by name and id (the user,
    2026-12-22: "是的", to a limit as each is given whole); the results as they were when there is none."""
    if memory is None or not isinstance(outcome, dict) or not outcome.get("found"):
        return outcome
    try:
        notes = memory.people_notes(at)
        fresh = [p for p in people_of(outcome) if p in notes and p not in (shown or ())]
        lines = memory.people_lines(fresh[:NAMED_MOST], at, shown)
        if fresh[NAMED_MOST:]:
            lines.append("ALSO NAMED, NOT GIVEN HERE (read_found with an id opens them): "
                         + "; ".join(f"{p} {notes.get(p, {}).get('name', '')}" for p in fresh[NAMED_MOST:]))
    except Exception:
        log.debug("the people of a search could not be read", exc_info=True)
        return outcome
    if not lines:
        return outcome
    from .memory import HEAD
    return {**outcome, "people_in_these_records": HEAD + "\n" + "\n".join(lines)}


def person_read(memory: Any, ident: str, at: Any = None) -> Optional[Dict[str, Any]]:
    """read_found WITH A PERSON'S ID (trial mcp_wm_p.py): their line and paragraph whole - None when none was written."""
    if memory is None or not str(ident or "").startswith("person_"):
        return None
    try:
        whole = memory.whole(str(ident), at)
    except Exception:
        log.debug("a person's paragraph could not be read", exc_info=True)
        return None
    return {"id": str(ident), "kind": "person", "text": whole} if whole else None


__all__ = ["CONNECT5", "CHAT_PORTRAIT", "CHAT_PEOPLE", "LOOK_ADD2", "LOOK_NOTES", "OPEN_ADD", "OPEN_REASON",
           "STATES_HOURS", "STATE_KNOWS", "EMOTION_GIVEN", "chat_part", "fixed_part", "for_the_state_step", "recent_states", "people_in", "people_of", "with_people",
           "person_read"]
