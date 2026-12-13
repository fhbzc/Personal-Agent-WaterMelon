"""PAST EVENTS WHOSE SOURCE SAID HOW LONG THEY WERE, FOUND BY WORDS (the user, 2026-12-11: "如果没有结束时间，能不能让model选
类似会议的时间长度进行判断"; "为什么不...让模型可以自己根据关键词搜索") - the work step's own tool, for the end of an event
its source did not write (work_step.py ENDS_RULE).

Looked for where the lengths are: the calendar's entries and the things - the search over everything else has neither the
calendar nor a length to ask for, and the events without one crowd out those that have it. The words are the model's, and
so is the judgement: each is given as it was written, for "arrive 5-6 pm" is not a length and "2-4 pm, pick one" is none
either. An event's several reminders are one answer. ONE WHOSE END WAS GUESSED IS LEFT OUT: a guess never rests on a guess.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

WORDS = ("PAST EVENTS WHOSE LENGTH IS KNOWN, BY WORDS, for an event whose end is not written: the user's calendar and "
         "things, only those that say from when to when or how long. Words of any language, one found is enough; a kind "
         "(\"dinner\", \"lab meeting\", \"call\"), a name or a person. Each with its day, its title and the words that say "
         "its time, as they were written - judge what they mean.")
#: At most so many given, and so much of the words around a time.
MOST, AROUND = 10, 90

_CLOCK = r"\d{1,2}(?::\d\d)?\s*(?:[ap]\.?m\.?)?"
#: "10:00-11:00", "3 to 4 pm", "10点到11点" - one of its two times at least with a clock's mark, or it may be any numbers.
_RANGE = re.compile(
    r"(?<![\d/.–-])(?:\d{1,2}:\d\d\s*(?:[ap]\.?m\.?)?\s*(?:–|—|-|to|until|till|至|到)\s*" + _CLOCK
    + r"|\d{1,2}\s*[ap]\.?m\.?\s*(?:–|—|-|to|until|till)\s*" + _CLOCK
    + r"|\d{1,2}\s*(?:–|—|-|to|until|till)\s*(?:\d{1,2}:\d\d|\d{1,2}\s*[ap]\.?m\b)"
    + r"|\d{1,2}\s*点(?:半|\d{1,2}分?)?\s*(?:–|—|-|至|到)\s*\d{1,2}\s*点)(?![\d/%])", re.I)
#: "for an hour", "a 90-minute call", "两个小时" - not "in 10 minutes".
_LONG = re.compile(r"\b(?:for|lasts?|takes?|lasting)\s+(?:about\s+)?(?:an?|one|two|three|half an|\d+(?:\.\d)?)[ -]?"
                   r"(?:hours?|hrs?|minutes?|mins?)\b|\b\d+(?:\.\d)?-(?:hour|minute)\b|[\d一两二三四半]+个?半?小时", re.I)
#: What a reminder's title says of the moment, not of the event: left out when two are compared.
_MOMENT = re.compile(r"\b(?:at|in|on|today|tonight|tomorrow|this|now|starts?|afternoon|morning|evening|noon|minutes?|mins?"
                     r"|ten|am|pm)\b|[\W\d_]+", re.I)


def said_of(text: Any) -> str:
    """The words that say how long, with a little around them; "" for none."""
    text = " ".join(str(text or "").split())
    found = _RANGE.search(text) or _LONG.search(text)
    if found is None:
        return ""
    start, end = max(0, found.start() - AROUND), min(len(text), found.end() + AROUND)
    return ("..." if start else "") + text[start:end] + ("..." if end < len(text) else "")


def _name(title: Any) -> str:
    return _MOMENT.sub(" ", str(title or "").casefold()).strip()


def _known(store: Any, things: Any) -> List[Dict[str, Any]]:
    """Every event that says its length, the newest first, one a name."""
    from ...common.times import shown
    from ...scheduler.core import event_times
    from .store import ACTIVE, ENDED
    out: List[Dict[str, Any]] = []
    guessed = set()
    for thing in [*things.active(ACTIVE), *things.active(ENDED)] if things is not None else []:
        timing = thing.get("timing") if isinstance(thing.get("timing"), dict) else {}
        if timing.get("ends_guess"):
            guessed.add(thing["id"])
            continue
        starts, ends = event_times.moment_of(timing.get("starts")), event_times.moment_of(timing.get("ends"))
        if starts is not None and ends is not None and ends > starts:
            out.append({"at": starts, "title": str(thing.get("title") or ""), "thing": thing["id"],
                        "said": f"{shown(starts)} to {shown(ends)}"})
    told = {one["thing"] for one in out}
    for task in store.list(limit=100_000):
        metadata = task.metadata or {}
        thing = str(metadata.get("thing") or "")
        if (task.execution_type != "notification" or task.status == "failed" or thing in guessed or thing in told
                or (metadata.get(event_times.EVENT) or {}).get("ends_guess")):
            continue
        message = str((task.task_payload or {}).get("message") or task.description or "")
        said = said_of(f"{task.title}. {message}")
        if said:
            out.append({"at": task.scheduled_at, "title": task.title, "said": said})
    out.sort(key=lambda one: one["at"], reverse=True)
    seen: set = set()
    return [one for one in out if not (_name(one["title"]) in seen or seen.add(_name(one["title"])))]


def find(store: Any, things: Any, words: str) -> Dict[str, Any]:
    """The tool: {"events": [{"day", "title", "said"}]}, those that match best first."""
    from ...common.keyword_rank import rank_texts
    if not str(words or "").strip():
        return {"error": "say a few words of what the event is"}
    found = rank_texts(words, _known(store, things), lambda one: {"title": one["title"], "said": one["said"]},
                       {"title": 2.0})[:MOST]
    out: Dict[str, Any] = {"events": [{"day": one["at"].astimezone().strftime("%Y-%m-%d"), "title": one["title"][:160],
                                       "said": one["said"]} for _score, one in found]}
    if not found:
        out["note"] = "no past event with those words says its length"
    return out


__all__ = ["WORDS", "MOST", "said_of", "find"]
