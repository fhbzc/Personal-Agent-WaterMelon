"""MAYBE THE SAME THING AS ONE ON THE CALENDAR - ASKED, NOT GUESSED (the user, 2026-11-26: one get-together on
the calendar twice, "港口实验室百家宴 今晚6点" at 09:00 and "Potluck get-together at the Harbour Lab at 6:00" at
17:35 - the words check found nothing alike between Chinese and English and no model was asked; "同一天，地点，人有一个重合就
判断，再加上关键词判断").

An entry waiting on the calendar is put to the model as perhaps the same thing as a new one when ANY of these holds:
  - the same day, on the user's clock;
  - the same place - their places, or one's place in the other's words;
  - the same people - a contact's name (or one of their other names) in both;
  - most of the words - the shorter text's terms the other has too (Chinese by pairs of characters, as the keywords).
Then the model says whether it is the same thing (the chat's schedule_task and the heartbeat's notifications step).
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from typing import Any, Callable, Dict, Iterable, List, Optional

#: How much of the shorter text's terms the other must have to be "most of the words".
WORDS_AT = 0.5
#: How much of the shorter place's terms the other must have to be the same place.
PLACE_AT = 0.5
#: At most so many put to the model - those with the most reasons first.
MOST = 6
#: A name shorter than this is not looked for (an initial, "Li").
NAME_LEAST = 3

#: THE CONTACTS' NAMES, set by the application (connections): a list of each person's names. Read again after a while.
people_names: Optional[Callable[[], List[List[str]]]] = None
_PEOPLE_FOR = 600.0
#: Not read yet: `at` None - never 0.0, which a computer started less than _PEOPLE_FOR ago (its clock's 0 is its start)
#: took for read just now, so for its first ten minutes no one was named.
_people_kept: Dict[str, Any] = {"at": None, "names": []}


def _terms(text: str) -> set:
    from ...agent.overview.keywords import terms
    return set(terms(str(text or "")))


def _share(one: set, other: set) -> float:
    if not one or not other:
        return 0.0
    return len(one & other) / min(len(one), len(other))


def words_alike(one: str, other: str) -> float:
    """How much of the shorter text's terms the other shares."""
    return _share(_terms(one), _terms(other))


def place_of(task: Any) -> str:
    """Where a calendar entry happens, as it was kept (its details' "place")."""
    details = (getattr(task, "metadata", None) or {}).get("details") or {}
    if isinstance(details, str):
        try:
            details = json.loads(details)
        except ValueError:
            details = {}
    return str((details or {}).get("place") or "") if isinstance(details, dict) else ""


def _numbers(text: str) -> set:
    """A street's number and the like: three digits or more."""
    return set(re.findall(r"\d{3,}", str(text or "")))


def same_place(place: str, other_place: str, other_words: str) -> bool:
    """The same place: their places alike, a number in an address shared, or the place in the other's words."""
    if not place.strip():
        return False
    if other_place.strip():
        if _share(_terms(place), _terms(other_place)) >= PLACE_AT or (_numbers(place) & _numbers(other_place)):
            return True
    return bool(_numbers(place) & _numbers(other_words)) or (
        len(_terms(place)) >= 2 and _share(_terms(place), _terms(other_words)) >= 0.8)


def _names() -> List[List[str]]:
    if people_names is None:
        return []
    if _people_kept["at"] is None or time.monotonic() - _people_kept["at"] > _PEOPLE_FOR:
        try:
            _people_kept["names"] = [[str(n) for n in one if len(str(n).strip()) >= NAME_LEAST]
                                     for one in people_names() or []]
        except Exception:
            _people_kept["names"] = []
        _people_kept["at"] = time.monotonic()
    return _people_kept["names"]


def _named(names: Iterable[str], words: str) -> bool:
    low = words.lower()
    for name in names:
        name = name.strip().lower()
        if not name:
            continue
        if re.search(r"[A-Za-z]", name):
            if re.search(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", low):
                return True
        elif name in low:
            return True
    return False


def same_people(one: str, other: str) -> List[str]:
    """The contacts named in both - each by their first name kept."""
    return [names[0] for names in _names() if names and _named(names, one) and _named(names, other)]


def _day(moment: Any) -> Any:
    try:
        return moment.astimezone().date()
    except Exception:
        return None


def reasons(title: str, message: str, when: datetime, task: Any, place: str = "") -> List[str]:
    """Why `task` may be the same thing as the new one (title, message, when, place) - none: it is not."""
    new_words = f"{title}\n{message}\n{place}"
    old_words = f"{getattr(task, 'title', '')}\n{getattr(task, 'description', '') or ''}\n" \
                f"{((getattr(task, 'task_payload', None) or {}).get('message') or '')}"
    old_place = place_of(task)
    out = []
    if _day(when) is not None and _day(when) == _day(getattr(task, "scheduled_at", None)):
        out.append("the same day")
    if same_place(place, old_place, old_words) or same_place(old_place, place, new_words):
        out.append("the same place")
    who = same_people(new_words, old_words + "\n" + old_place)
    if who:
        out.append("the same people: " + ", ".join(who[:3]))
    if words_alike(new_words, old_words) >= WORDS_AT:
        out.append("most of the words")
    return out


def maybe_same(title: str, message: str, when: datetime, waiting: Iterable[Any], place: str = "") -> List[Any]:
    """The entries waiting that may be the same thing - those with the most reasons first, MOST at most - each with its
    reasons kept on it (`maybe_same_why`)."""
    found = []
    for task in waiting:
        why = reasons(title, message, when, task, place)
        if why:
            try:
                task.maybe_same_why = why
            except Exception:
                pass
            found.append((len(why), task))
    found.sort(key=lambda pair: -pair[0])
    return [task for _n, task in found[:MOST]]


__all__ = ["reasons", "maybe_same", "words_alike", "same_place", "same_people", "place_of", "people_names",
           "WORDS_AT", "MOST"]
