"""PLAY READS THE DAYS ITSELF (v4-light, the user, 2026-11-25: "play ... 自己去读每段时间的states (而不是原始input), 然后
自己去extract milestone和meaningful info, 包括summarize一天整体在做什么"; both on the large model - "这两个现在都用大模型先").

With no grouping there are no tasks nor projects for Play's world to grow from. So each day the user lived, its STATES
(what the screen showed them doing, as the heartbeat wrote it - never the raw screen) are read by Play in two calls:

  1. THE DAY'S SUMMARY - what the day was, as a whole - and its THREADS: the few lines of their life it went on (a
     paper, a friend's application, an evening of games), each with how long - an earlier day's thread named again
     when it goes on. The summary is given to the world's overall design (`history`); the threads stand where the
     tasks stood - a place in the world each, its days, its weight (`tasks`, in important_tasks' shape).
  2. ITS MILESTONES - what was made, done, met or begun that day, each for a keepsake (`moments`, in
     playkeepsakes.moments_between's shape; `described`).

Kept in Play's own folder (digest.json): each day digested once, again only when its states grew. Called from Play's
own clock (its growth reads `tasks` and `moments`): no clock of its own.
"""

from __future__ import annotations

import json
import logging
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..common.languages import in_english
from ..models import answers as _answers
from ..models.base import ModelRequest

log = logging.getLogger(__name__)

TASK_SUMMARY, TASK_MILESTONES = "play_day_summary", "play_milestones"
FILE = "digest.json"
#: Of one day: at most so many states read, each so long; a day digested again when it has this many more.
MOST_STATES, STATE_CHARS, GROWN = 120, 400, 5
#: Days looked back for, at most, in one ask.
MOST_DAYS = 14
MAX_OUT = 4000
#: A thread shorter than this in all is small (playworld TASK_MINUTES' sense); shorter than SMALL not a place at all.
SMALL_MINUTES, TASK_MINUTES = 30.0, 120.0

SUMMARY_SYSTEM = """You read one day of the user's life as their agent saw it - the STATES it wrote from their screen, \
each with when and for how long - for the world of their own that the agent draws for them. Write:
- "summary": what the day was, as a whole, in two to four sentences - what they spent it on, how it went.
- "threads": the few lines of their life the day went on (a paper, a friend's application, an evening of games), \
each {"id": an EARLIER THREAD's id when it is the same line going on, else "new", "name": a short name, "what": a \
line, "minutes": how long it took that day, "kind": "work" | "leisure", "states": the labels ([s1], [s2] ...) of \
ITS STATES that belong to it, as ["s1", "s4"]}. Most days have two to six.
Answer with ONE JSON object only: {"summary": "...", "threads": [...]}"""

MILESTONES_SYSTEM = """You read one day of the user's life as their agent saw it - the STATES it wrote from their \
screen - and the threads it went on, for the KEEPSAKES of a world of their own: each a small thing standing for one \
moment worth keeping. Say the day's MILESTONES: what was MADE (a draft finished, a release), DONE (a submission, a \
decision), MET (someone new, a talk), BEGUN (a new piece of work) - only what matters, most days one to four, none \
on an empty day. Each {"title": a short name, "what": a line on what it was, "at": the time it happened (ISO, from the \
states), "thread": the thread's id it belongs to, "kind": "made" | "done" | "met" | "begun"}.
Answer with ONE JSON object only: {"milestones": [...]}"""


def _clip(value: Any, most: int) -> str:
    return " ".join(str(value or "").split())[:most]


class PlayDigest:
    """Each day read by Play: its summary, its threads, its milestones."""

    def __init__(self, db: Any, models: Any, folder: Path) -> None:
        self.db, self.models, self.folder = db, models, Path(folder)
        self._lock = threading.Lock()

    # -- kept -----------------------------------------------------------------------------------------------------
    def _read(self) -> Dict[str, Any]:
        try:
            said = json.loads((self.folder / FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            said = {}
        said = said if isinstance(said, dict) else {}
        said.setdefault("days", {})
        said.setdefault("threads", {})
        return said

    def _write(self, said: Dict[str, Any]) -> None:
        from ..heartbeat.pictures.store import write_atomically
        self.folder.mkdir(parents=True, exist_ok=True)
        write_atomically(self.folder / FILE, json.dumps(said, ensure_ascii=False, indent=1, default=str))

    # -- the states of a day ----------------------------------------------------------------------------------------
    def states_of(self, day: str) -> List[Dict[str, Any]]:
        start = datetime.fromisoformat(day).replace(tzinfo=datetime.now().astimezone().tzinfo)
        since, until = start.astimezone(timezone.utc).isoformat(), (start + timedelta(days=1)).astimezone(
            timezone.utc).isoformat()
        try:
            rows = list(self.db.query(
                "SELECT id, title, detail, starts_at, metadata FROM states WHERE starts_at >= ? AND starts_at < ? "
                "AND about != 'agent' ORDER BY starts_at LIMIT ?", (since, until, MOST_STATES)))
        except Exception:
            return []
        out = []
        for row in rows:
            try:
                meta = json.loads(row["metadata"] or "{}")
            except ValueError:
                meta = {}
            out.append({"id": row["id"], "at": str(row["starts_at"] or ""), "title": _clip(row["title"], 200),
                        "detail": _clip(row["detail"], STATE_CHARS), "minutes": float(meta.get("minutes") or 0),
                        "kind": str(meta.get("kind") or "")})
        return out

    @staticmethod
    def days_between(since: str, until: str) -> List[str]:
        try:
            a = datetime.fromisoformat(str(since).replace("Z", "+00:00")).astimezone()
            b = datetime.fromisoformat(str(until).replace("Z", "+00:00")).astimezone()
        except ValueError:
            return []
        days, at = [], a.date()
        while at <= b.date() and len(days) < MOST_DAYS:
            days.append(at.isoformat())
            at += timedelta(days=1)
        return days[-MOST_DAYS:]

    # -- one day read -----------------------------------------------------------------------------------------------
    def digest(self, day: str) -> Optional[Dict[str, Any]]:
        """THE DAY, READ - once, and again only when its states grew by GROWN or more."""
        with self._lock:
            said = self._read()
            states = self.states_of(day)
            kept = said["days"].get(day)
            if not states:
                return kept
            if kept and len(states) - int(kept.get("states") or 0) < GROWN:
                return kept
            # EACH STATE LABELLED, for the thread to name the states it holds (the user, 2026-12-03, the activity path:
            # "可以的" - an activity on its thread for certain, no longer by its words; no call more).
            labels = {f"s{at + 1}": str(one["id"]) for at, one in enumerate(states)}
            lines = "\n".join(f"- [s{at + 1}] {one['at'][11:16]} ({one['minutes']:g} min"
                              f"{', ' + one['kind'] if one['kind'] else ''}) {one['title']} - {one['detail']}"
                              for at, one in enumerate(states))
            earlier = "\n".join(f"- [{ident}] {one.get('name')} - {one.get('what')} (last {one.get('last')})"
                                for ident, one in sorted(said["threads"].items(),
                                                         key=lambda kv: str(kv[1].get("last") or ""), reverse=True)[:30])
            summary = self._ask(SUMMARY_SYSTEM, f"THE DAY: {day}\n\nEARLIER THREADS:\n{earlier or 'None yet.'}\n\n"
                                                f"ITS STATES:\n{lines}", TASK_SUMMARY, ("threads",))
            if summary is None:
                return kept
            threads = []
            holds: Dict[str, List[str]] = {}
            for one in summary.get("threads") or []:
                if not isinstance(one, dict) or not _clip(one.get("name"), 80):
                    continue
                ident = str(one.get("id") or "")
                if ident not in said["threads"]:
                    ident = "pt_" + uuid.uuid4().hex[:12]
                thread = said["threads"].setdefault(ident, {"name": _clip(one.get("name"), 80), "first": day,
                                                            "days": {}})
                thread.update(name=_clip(one.get("name"), 80), what=_clip(one.get("what"), 240), last=day,
                              kind="leisure" if str(one.get("kind") or "") == "leisure" else "work")
                try:
                    minutes = float(one.get("minutes") or 0)
                except (TypeError, ValueError):
                    minutes = 0.0
                thread["days"][day] = round(minutes, 1)
                threads.append(ident)
                named = one.get("states") if isinstance(one.get("states"), list) else []
                held = [labels[str(label).strip("[] ")] for label in named if str(label).strip("[] ") in labels]
                if held:
                    holds.setdefault(ident, []).extend(one_id for one_id in held if one_id not in holds.get(ident, []))
            names = "\n".join(f"- [{ident}] {said['threads'][ident]['name']}" for ident in threads)
            found = self._ask(MILESTONES_SYSTEM, f"THE DAY: {day}\n\nITS THREADS:\n{names or 'None.'}\n\n"
                                                 f"ITS STATES:\n{lines}", TASK_MILESTONES, ("milestones",)) or {}
            milestones = []
            for one in found.get("milestones") or []:
                if isinstance(one, dict) and _clip(one.get("title"), 100):
                    milestones.append({"id": "ms_" + uuid.uuid4().hex[:12], "title": _clip(one.get("title"), 100),
                                       "what": _clip(one.get("what"), 300), "at": _clip(one.get("at"), 40) or day,
                                       "thread": str(one.get("thread") or "") if str(one.get("thread") or "") in threads
                                       else (threads[0] if threads else ""),
                                       "kind": _clip(one.get("kind"), 20)})
            said["days"][day] = {"summary": _clip(summary.get("summary"), 1200), "threads": threads,
                                 "milestones": milestones, "states": len(states),
                                 # which of the day's states each thread holds (activitypath.py)
                                 "thread_states": holds,
                                 "at": datetime.now(timezone.utc).isoformat()}
            self._write(said)
            return said["days"][day]

    def _ask(self, system: str, text: str, task: str, wants: tuple) -> Optional[Dict[str, Any]]:
        try:
            response = self.models.invoke(ModelRequest(messages=[{"role": "user", "content": text}], system=system,
                                                       max_tokens=MAX_OUT, task=task, metadata={"kind": task},
                                                       # Play's own words are English; it translates what it shows.
                                                       language=in_english("everything you write - Play translates "
                                                                           "what it shows")),
                                          role="primary")
        except Exception:
            log.info("Play could not read a day (%s)", task, exc_info=True)
            return None
        answer = _answers.read(response, parse=_answers.json_of, wants=wants)
        return answer.data if answer.ok and isinstance(answer.data, dict) else None

    def digest_between(self, since: str, until: str) -> Dict[str, Dict[str, Any]]:
        out = {}
        for day in self.days_between(since, until):
            got = self.digest(day)
            if got:
                out[day] = got
        return out

    # -- in the shapes Play reads -----------------------------------------------------------------------------------
    def history(self, since: str, until: str) -> str:
        """The days' summaries, for the world's overall design."""
        days = self.digest_between(since, until)
        return "\n".join(f"- {day}: {one.get('summary')}" for day, one in sorted(days.items()) if one.get("summary"))

    def tasks(self, since: str, until: str) -> List[Dict[str, Any]]:
        """THE THREADS OF THESE DAYS, IN THE SHAPE OF important_tasks (agent/playworld.py): a place in the world each."""
        from .playworld import complexity_of, fill_of, task_scale, task_things
        days = self.digest_between(since, until)
        said = self._read()
        milestones: Dict[str, List[Dict[str, Any]]] = {}
        for day in days.values():
            for one in day.get("milestones") or []:
                milestones.setdefault(one.get("thread") or "", []).append(one)
        out = []
        for ident, thread in said["threads"].items():
            day_minutes = {d: float(m) for d, m in (thread.get("days") or {}).items()}
            if not any(d in days for d in day_minutes):
                continue
            minutes = sum(day_minutes.values())
            if minutes < SMALL_MINUTES:
                continue
            mine = sorted(milestones.get(ident) or [], key=lambda one: str(one.get("at") or ""))
            measures = {"hours": round(minutes / 60, 2), "switches": len(day_minutes), "days": len(day_minutes),
                        "places": 0, "deliverables": len(mine), "pieces": len(day_minutes)}
            complexity = complexity_of(measures)
            weight = minutes + 3 * len(day_minutes)
            out.append({"id": ident, "title": thread.get("name") or ident, "summary": thread.get("what") or "",
                        **({"leisure": True} if thread.get("kind") == "leisure" else {}),
                        **({"small": True} if minutes < TASK_MINUTES else {}),
                        "lived": [min(day_minutes), max(day_minutes)], "day_minutes": day_minutes,
                        "measures": measures, "complexity": complexity, "fill": fill_of(complexity),
                        "story": [{"step": one["title"], "did": one.get("what") or "", "said": "",
                                   "from": one.get("at") or "", "to": one.get("at") or "", "pictures": []}
                                  for one in mine],
                        "materials": [], "pictures": [], "sources": [], "weight": weight, "scale": task_scale(weight),
                        "things": task_things(weight, 0)})
        out.sort(key=lambda one: -one["weight"])
        return out

    def moments(self, since: str, until: str) -> List[Dict[str, Any]]:
        """THE DAYS' MILESTONES, IN THE SHAPE OF playkeepsakes.moments_between: a keepsake each."""
        from .playkeepsakes import moment
        days = self.digest_between(since, until)
        said = self._read()
        out = []
        for day, got in sorted(days.items()):
            for one in got.get("milestones") or []:
                thread = said["threads"].get(one.get("thread") or "", {})
                made = moment("milestone", one["id"], str(one.get("at") or day),
                              f"{one.get('kind') or ''}: {one['title']} - {one.get('what') or ''}".strip(": "),
                              str(thread.get("name") or ""), str(one.get("thread") or ""))
                if made:
                    made["described"] = {"title": one["title"], "what_it_is": one.get("what") or "",
                                         "summary": f"{one.get('kind') or 'a milestone'} on {day}"
                                                    + (f", of {thread.get('name')}" if thread.get("name") else "")}
                    made["directories"] = []
                    out.append(made)
        return out

    def described(self, ids: List[str]) -> Dict[str, Dict[str, Any]]:
        said = self._read()
        return {ident: {"described": {"title": said["threads"][ident].get("name") or "",
                                      "what_it_is": said["threads"][ident].get("what") or "",
                                      "kind": said["threads"][ident].get("kind") or "work"},
                        "directories": []} for ident in ids if ident in said["threads"]}


__all__ = ["PlayDigest"]
