"""Tasks that survive the round that found them.

The grouping used to be rebuilt from nothing every hour: the tree was
computed, the tasks were numbered one to five in order of size, and the
numbers meant nothing an hour later. A reader who opened task 3 on Monday
and task 3 on Tuesday was looking at two unrelated things, and every
summary was written again for a group that had gained one state.

So a task is a row that persists. New states are *appended* to the task
they belong to - one dot product each against the task's centre - and the
grouping is only rebuilt when appending has stopped being honest: when
what is left over has become a task of its own, when a task's centre has
drifted away from what it was about, when it has spread wide enough to be
absorbing rather than matching, or when two tasks have started taking the
same states.

When a rebuild does happen, the new grouping is *matched* to the old one
by who is in it, so a task that is substantially the same thing keeps its
identity, its history, and its summary. What split, merged, appeared or
ended is recorded as that, rather than showing up as a renumbering.
"""

from __future__ import annotations

import array
import json
import logging
import math
import time
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import todo

log = logging.getLogger(__name__)

#: The real run, and the debugger's sandbox.
#:
#: The sandbox exists so that the grouping can be tried on states somebody
#: made up, which is the only way to see what it does to a shape you chose
#: - on real states you can only see what it did. Same code, same limits,
#: same tables; a different library root and a different scope.
LIVE = "live"
SANDBOX = "sandbox"

#: How much of a task's membership may turn over before its summary is
#: written again.
#:
#: A task that gained four states is the same task and says so; a task
#: that is half new is a different claim and the old summary would be a
#: description of something that is no longer there.
RESUMMARISE_AFTER = 0.3


#: HOW FAST A TASK'S CENTRE FOLLOWS ITS WORK. A state's weight halves after
#: this many later states, so the centre is a mean that leans towards what
#: the task is now. With a plain mean a long task's centre stops moving, and
#: the work it has turned into starts failing to fit it. Counted in states,
#: not days: a task left alone for six months is not worn away by the wait.
HALF_LIFE_STATES = 50

#: How many of its state ids a task keeps by name. Older ones are in the
#: profile - the centre, the spread, the places - and not listed.
MEMBERS_KEPT = 200

#: How many of its most recent states a round reads back for each task, to
#: draw it, find the tasks inside it and describe where it stands.
RECENT_READ = 60

#: How many places a task's workspace profile keeps.
PLACES_KEPT = 40

#: WHEN A TASK GOES QUIET, AND WHEN IT GOES DORMANT. Quiet is drawn and
#: marked; archived is not drawn, and is still there to be picked up.
QUIET_AFTER_DAYS = 3
ARCHIVE_AFTER_DAYS = 30

#: How many separate stretches of activity a task remembers. Past this the
#: two closest together are joined, so the oldest history coarsens rather
#: than being dropped.
STRETCHES_KEPT = 40

#: A state that has fitted nothing for this long is let go of: it was not
#: the start of something.
LOOSE_KEPT_DAYS = 30

#: HOW A STATE IS PLACED, measured on one machine's six weeks: the first
#: half of every task's states built it, and the second half was streamed
#: through in the order it happened (`calibrate_placement` in the commit
#: that set these).
#:
#: A state goes to the task with the lowest
#:
#:     distance from its centre  -  PLACE_COUNTS * W
#:
#: where W is how strongly it shares the task's places (0 to 1), if that
#: is at most FAR - and is left loose otherwise.
#:
#: What was measured, and why this and not the obvious rule:
#:
#:   - "within the task's own radius plus a few of its spreads" was the
#:     obvious rule and it is the wrong yardstick. A task's spread, taken
#:     from the states that made it, is far smaller than where its later
#:     states land: the median later state was 5.7 spreads out. At one
#:     spread 69% of them were left loose; at four, 70% went to the wrong
#:     task. The nearest centre, by contrast, picked the right task for 81%.
#:   - so: the nearest, by meaning and place, unless even that is too far.
#:     Own-task distances ran p50 0.41, p90 0.54; the states that belonged
#:     to no task sat p10 0.42, p50 0.48 from the nearest centre. 0.5:
#:            FAR   right  wrong  loose
#:           0.45   0.671  0.288  0.041
#:           0.50   0.676  0.302  0.022
#:           0.60   0.695  0.302  0.002   - and keeps 4 of 35 loose
#:   - the place counts: with PLACE_COUNTS 0 -> 0.25, right 0.632 -> 0.676
#:     and wrong 0.327 -> 0.305. Letting a place WIDEN a task as well, as a
#:     second setting, changed nothing measurable, so there is one.
#:   - how fast the centre follows its work hardly mattered (half-lives of
#:     20 to 1000 states all 0.68 right); 50 keeps a changing task one task.
FAR = 0.5
PLACE_COUNTS = 0.25

#: NOT A WALL, AND NO EXTRA ROOM, INSIDE A PROJECT. Both were measured on
#: the same replay, with the user's seven personalized_agent_release tasks
#: as one project: only 13 to 15 of its 223 states went to a task outside
#: it either way, a wall around it took right placements from 0.612 to
#: 0.598, and extra room inside it changed nothing at any amount. What goes
#: wrong is the other direction - large tasks taking states that are not
#: theirs - and a wall does not touch that. So a project groups its tasks;
#: it does not change where a state goes.

#: A state the two nearest tasks would take about equally is left loose
#: rather than guessed: at 0.01, wrong fell from 0.305 to 0.276 and right
#: stayed 0.678. The pile decides what it is.
TIE_WITHIN = 0.01

#: How far a task's centre may move from where it was when it was named
#: before the name is written again.
RENAME_AFTER = 0.15


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _keep_factor() -> float:
    return 0.5 ** (1.0 / max(1, HALF_LIFE_STATES))


class Task:
    """One task, as it is kept between rounds."""

    def __init__(self, **fields: Any) -> None:
        self.id: str = fields.get("id", "")
        self.number: int = int(fields.get("number", 0))
        #: WHERE IT SITS ON THE PAGE, assigned once and kept for life.
        #:
        #: `number` is its position in the current reading order and moves
        #: whenever the order does; this is the thing the order is made
        #: from. A task that is still the same task is still in the same
        #: place, so a reader who opened the third row yesterday finds the
        #: same work in the third row today. Anything genuinely new goes
        #: after everything that already existed - including the extra
        #: pieces of a task that split, of which one inherits the seat and
        #: the rest are new things that happen to have a parent.
        #:
        #: -1 until it has one, which is how a task written before seats
        #: existed is told from one sitting in position zero.
        self.seat: int = int(fields.get("seat", -1))
        self.members: List[str] = list(fields.get("members") or [])
        #: The sum of the member vectors, not their mean: appending a
        #: state is then exact rather than a mean of means.
        self.total: List[float] = list(fields.get("total") or [])
        #: The centre as it was at the last rebuild, which is what drift
        #: is measured against.
        self.anchor: List[float] = list(fields.get("anchor") or [])
        self.radius: float = float(fields.get("radius", 0.0))
        self.spread: float = float(fields.get("spread", 0.0))
        self.anchor_radius: float = float(fields.get("anchor_radius", 0.0))
        self.created_at: str = fields.get("created_at") or now()
        self.rebuilt_at: str = fields.get("rebuilt_at") or self.created_at
        self.updated_at: str = fields.get("updated_at") or self.created_at
        self.version: int = int(fields.get("version", 1))
        self.born_of: Dict[str, Any] = dict(fields.get("born_of") or
                                            {"kind": "new", "from": []})
        self.retired_at: str = fields.get("retired_at") or ""
        self.summary_id: str = fields.get("summary_id") or ""
        self.summary_at: str = fields.get("summary_at") or ""
        self.summary_members: int = int(fields.get("summary_members", 0))
        #: The task described in parts: where the work lives, what it is
        #: in aid of, what it is, and where it stands. Kept apart from the
        #: summary sentence because they are updated differently - a round
        #: that finds three new states usually changes only `status`, and
        #: rewriting the other three would be three claims restated by a
        #: model that had no new reason to restate them.
        self.described: Dict[str, Any] = dict(fields.get("described") or {})
        #: WHAT IT KEEPS INSTEAD OF EVERY STATE: the weight behind its
        #: centre, how many states it has ever taken, when it was first and
        #: last active, its places and their weights, its most recent states.
        self.profile: Dict[str, Any] = dict(fields.get("profile") or {})
        #: When it went dormant. Not drawn; still there to be picked up.
        self.archived_at: str = fields.get("archived_at") or ""
        #: What happened to it in the round being reported. Not stored.
        self.happened: Dict[str, Any] = {}

    # -- what it is --------------------------------------------------------
    @property
    def size(self) -> int:
        return len(self.members)

    @property
    def centre(self) -> List[float]:
        """The mean of its members, scaled to unit length."""
        return _unit(self.total)

    @property
    def profiled(self) -> bool:
        """Whether it keeps a profile - every task does once it has been
        read through once since profiles existed."""
        return bool(self.profile.get("v"))

    @property
    def count(self) -> int:
        """How many states it has ever taken, not only those it lists."""
        return int(self.profile.get("count") or len(self.members))

    @property
    def first_seen(self) -> str:
        return str(self.profile.get("first_seen") or "")

    @property
    def last_seen(self) -> str:
        return str(self.profile.get("last_seen") or "")

    def recent(self, how_many: int = RECENT_READ) -> List[str]:
        """Its most recent states, newest last."""
        return list(self.members[-max(1, how_many):])

    def phase(self, at: Optional[datetime] = None) -> str:
        """active, quiet, or archived - from when it was last worked on."""
        if self.archived_at:
            return "archived"
        last = _moment(self.last_seen)
        if last is None:
            return "active"
        idle = ((at or datetime.now(timezone.utc)) - last).total_seconds()
        if idle >= ARCHIVE_AFTER_DAYS * 86400:
            return "archived"
        if idle >= QUIET_AFTER_DAYS * 86400:
            return "quiet"
        return "active"

    def places(self) -> Dict[str, float]:
        return dict(self.profile.get("places") or {})

    def coverage(self, place: str) -> float:
        """The share of the task's (weighted) states that touched a place."""
        weight = float(self.profile.get("weight") or 0.0)
        if weight <= 0:
            return 0.0
        return min(1.0, float(self.places().get(place, 0.0)) / weight)

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "number": self.number, "seat": self.seat,
                "size": self.size, "count": self.count,
                "phase": self.phase(), "first_seen": self.first_seen,
                "last_seen": self.last_seen, "stretches": self.stretches(),
                "archived_at": self.archived_at,
                "members": list(self.members),
                "radius": round(self.radius, 4),
                "spread": round(self.spread, 4),
                "drift": round(self.drift(), 4),
                "widened": round(self.widened(), 3),
                "created_at": self.created_at, "rebuilt_at": self.rebuilt_at,
                "updated_at": self.updated_at, "version": self.version,
                "born_of": dict(self.born_of),
                "summary_id": self.summary_id,
                "summary_at": self.summary_at,
                "summary_members": self.summary_members,
                "described": dict(self.described),
                "happened": dict(self.happened)}

    # -- how it has moved ---------------------------------------------------
    def drift(self) -> float:
        """How far its centre is from where the last rebuild left it."""
        if not self.anchor or not self.total:
            return 0.0
        return max(0.0, 1.0 - _cosine(self.centre, self.anchor))

    def widened(self) -> float:
        """How much wider it is than the last rebuild left it."""
        if self.anchor_radius <= 0:
            return 1.0
        return self.radius / self.anchor_radius

    # -- changing it --------------------------------------------------------
    def take(self, state_id: str, vector: Sequence[float],
             places: Sequence[str] = (), began: str = "",
             ended: str = "") -> None:
        """Append one state, and move the centre by its share.

        A profiled task weighs the new state against the old ones decayed:
        the centre, the spread and the places all lean towards what the
        task is now, and none of them needs the old states to be read
        again. A task from before profiles keeps the plain sum it had.
        """
        if state_id in self.members:
            return
        self.members.append(state_id)
        if len(self.members) > MEMBERS_KEPT:
            self.members = self.members[-MEMBERS_KEPT:]
        if not self.profiled:
            if not self.total:
                self.total = list(vector)
            else:
                self.total = [a + b for a, b in zip(self.total, vector)]
            self.updated_at = now()
            return
        keep = _keep_factor()
        weight = float(self.profile.get("weight") or 0.0)
        if self.total and weight > 0:
            apart = 1.0 - _cosine(vector, self.centre)
            before = weight * keep
            after = before + 1.0
            mean = self.radius
            fresh = mean + (apart - mean) / after
            variance = (before * (self.spread ** 2 + (mean - fresh) ** 2)
                        + (apart - fresh) ** 2) / after
            self.radius = fresh
            self.spread = math.sqrt(max(0.0, variance))
            self.total = [a * keep + b for a, b in zip(self.total, vector)]
        else:
            after = 1.0
            self.total = list(vector)
            self.radius = self.spread = 0.0
        held = {place: value * keep
                for place, value in (self.profile.get("places") or {}).items()}
        for place in set(places):
            held[place] = held.get(place, 0.0) + 1.0
        if len(held) > PLACES_KEPT:
            held = dict(sorted(held.items(), key=lambda pair: -pair[1])
                        [:PLACES_KEPT])
        self.profile["places"] = {place: round(value, 4)
                                  for place, value in held.items()}
        self.profile["weight"] = round(after, 4)
        self.profile["count"] = int(self.profile.get("count") or 0) + 1
        if began and (not self.first_seen or began < self.first_seen):
            self.profile["first_seen"] = began
        if ended and ended > self.last_seen:
            self.profile["last_seen"] = ended
        if began:
            self._stretch(began, ended or began)
        self.updated_at = now()

    def stretches(self) -> List[List[str]]:
        """When it was worked on, as separate stretches, oldest first."""
        return [list(one) for one in (self.profile.get("stretches") or [])]

    def _stretch(self, began: str, ended: str) -> None:
        """Add one state's time to the stretches it falls in or between.

        A new stretch starts where nothing was added for longer than a task
        takes to go quiet - so six months away is a gap in the drawing,
        not a line drawn through it as if the work had gone on.
        """
        gap = QUIET_AFTER_DAYS * 86400
        held = [list(one) for one in (self.profile.get("stretches") or [])]
        held.append([began, ended])
        held.sort(key=lambda one: one[0])
        joined: List[List[str]] = []
        for start, end in held:
            if joined:
                last = _moment(joined[-1][1])
                here = _moment(start)
                if (last is not None and here is not None
                        and (here - last).total_seconds() <= gap):
                    joined[-1][1] = max(joined[-1][1], end)
                    continue
            joined.append([start, end])
        while len(joined) > STRETCHES_KEPT:
            # The two with the shortest gap between them become one.
            gaps = []
            for index in range(len(joined) - 1):
                left = _moment(joined[index][1])
                right = _moment(joined[index + 1][0])
                gaps.append(((right - left).total_seconds()
                             if left and right else 0.0, index))
            _gap, index = min(gaps)
            joined[index] = [joined[index][0],
                             max(joined[index][1], joined[index + 1][1])]
            del joined[index + 1]
        self.profile["stretches"] = joined

    #: What a profile keeps when it is built again from the states: which
    #: states the name was written from is about the name, not the states;
    #: and the states the model took out of it, which it is offered again
    #: only in a round it also gains others (heartbeat, `kicked_out`).
    KEPT_THROUGH_A_REBUILD = ("summarised", "summarised_sampled", "kicked_out")

    def start_profile(self) -> None:
        """Begin keeping a profile; `take` fills it in."""
        kept = {key: self.profile[key] for key in self.KEPT_THROUGH_A_REBUILD
                if key in (getattr(self, "profile", None) or {})}
        self.profile = {"v": 1, "weight": 0.0, "count": 0, "places": {},
                        "first_seen": "", "last_seen": "", **kept}
        self.total = []
        self.radius = self.spread = 0.0


def _unit(vector: Sequence[float]) -> List[float]:
    size = math.sqrt(sum(value * value for value in vector))
    if size <= 0:
        return list(vector)
    return [value / size for value in vector]


def _cosine(left: Sequence[float], right: Sequence[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    size = (math.sqrt(sum(a * a for a in left))
            * math.sqrt(sum(b * b for b in right)))
    return 0.0 if size <= 0 else max(-1.0, min(1.0, dot / size))


def _moment(value: Any) -> Optional[datetime]:
    if not value:
        return None
    try:
        when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


#: How many times a read that lost a race is tried again, and how long
#: it waits the first time (doubling, then trebling). Three tries inside
#: a tenth of a second: long enough to outlast a task being written,
#: short enough that a page waiting on it never notices.
WHEN_BUSY_TRIES = 3
WHEN_BUSY_WAIT = 0.02


class Kept:
    """Where the tasks live between runs.

    Two vectors per task are stored as raw floats rather than JSON: at
    three hundred and eighty-four dimensions a task's sum is a page and a
    half of decimal text, and there are two of them, and the file the
    user reads is not improved by that. They are a machine's working
    numbers, so they are kept the way `state_vectors` keeps them.

    Every read tolerates a database made before this table existed, and
    every write tolerates failing: a lost task is a grouping rebuilt from
    nothing, which is what the old behaviour was, not a broken run.
    """

    def __init__(self, db: Any, scope: str = LIVE) -> None:
        self.db = db
        #: Whose tasks these are. The debugger runs the same code over a
        #: different library, and it must not rewrite the real tasks on
        #: the way past - a test that damages what it is testing beside
        #: is not a test.
        self.scope = str(scope or LIVE)

    # -- reading ------------------------------------------------------------
    def live(self) -> List[Task]:
        """The tasks that are neither retired nor dormant, in their own order."""
        rows = self._rows("SELECT * FROM state_tasks WHERE scope = ? "
                          "AND (retired_at IS NULL OR retired_at = '') "
                          "AND (archived_at IS NULL OR archived_at = '') "
                          "ORDER BY number", (self.scope,))
        return [self._task(row) for row in rows]

    def all(self, limit: int = 200) -> List[Task]:
        rows = self._rows(
            "SELECT * FROM state_tasks WHERE scope = ? "
            "ORDER BY retired_at IS NOT NULL, number LIMIT ?",
            (self.scope, int(limit)))
        return [self._task(row) for row in rows]

    def by_ids(self, task_ids: Sequence[str]) -> List[Task]:
        """These tasks, retired or not; any that are gone are left out."""
        wanted = [str(one) for one in task_ids if one]
        if not wanted:
            return []
        holes = ", ".join("?" for _ in wanted)
        rows = self._rows(
            f"SELECT * FROM state_tasks WHERE scope = ? AND id IN ({holes})",
            (self.scope, *wanted))
        return [self._task(row) for row in rows]

    def runs(self, limit: int = 20) -> List[Dict[str, Any]]:
        """The last few runs, newest first."""
        rows = self._rows("SELECT * FROM state_task_runs WHERE scope = ? "
                          "ORDER BY ran_at DESC LIMIT ?",
                          (self.scope, int(limit)))
        out = []
        for row in rows:
            entry = dict(row)
            for field in ("signals", "lineage"):
                entry[field] = _loads(entry.get(field), [])
            out.append(entry)
        return out

    def loose(self) -> List[str]:
        """The states already offered to every task and taken by none."""
        rows = self._rows("SELECT state_id FROM state_task_loose "
                          "WHERE scope = ? ORDER BY since", (self.scope,))
        return [str(dict(row).get("state_id") or "") for row in rows]

    def _rows(self, sql: str, args: Tuple[Any, ...] = ()) -> List[Any]:
        """The rows, or an empty list - and it waits before saying so.

        AN EMPTY LIST MEANT TWO THINGS AND ONE OF THEM WAS A LIE. The
        quiet `except` here was written for a table that does not exist
        yet, which is a real case on a first run. But it also caught a
        read that lost a race with a write, and then "the folder has no
        tasks" was returned for a folder with nine - so the panel threw
        away its drawing and told the reader to wait for their first
        hundred states. Reported as the picture emptying every time a
        task was saved, which is exactly when the race happens.

        So a read that was merely in the way is tried again, briefly, and
        anything that still fails is said out loud rather than whispered
        into the debug log.
        """
        if self.db is None:
            return []
        last: Optional[Exception] = None
        for attempt in range(WHEN_BUSY_TRIES):
            try:
                return list(self.db.query(sql, args))
            except Exception as exc:
                last = exc
                busy = any(word in str(exc).lower()
                           for word in ("locked", "busy"))
                if not busy:
                    break
                time.sleep(WHEN_BUSY_WAIT * (attempt + 1))
        missing = "no such table" in str(last).lower()
        if missing:
            log.debug("the task table is not there yet", exc_info=True)
        else:
            log.warning("could not read the kept tasks: %s", last)
        return []

    @staticmethod
    def _task(row: Any) -> Task:
        row = dict(row)
        return Task(
            id=row.get("id", ""), number=row.get("number", 0),
            seat=row.get("seat", -1),
            members=_loads(row.get("members"), []),
            total=_floats(row.get("total")), anchor=_floats(row.get("anchor")),
            radius=row.get("radius", 0.0), spread=row.get("spread", 0.0),
            anchor_radius=row.get("anchor_radius", 0.0),
            version=row.get("version", 1),
            born_of=_loads(row.get("born_of"), {"kind": "new", "from": []}),
            summary_id=row.get("summary_id") or "",
            summary_at=row.get("summary_at") or "",
            summary_members=row.get("summary_members", 0),
            described=_loads(row.get("described"), {}),
            profile=_loads(row.get("profile"), {}),
            archived_at=row.get("archived_at") or "",
            created_at=row.get("created_at"), rebuilt_at=row.get("rebuilt_at"),
            updated_at=row.get("updated_at"), retired_at=row.get("retired_at"))

    # -- writing ------------------------------------------------------------
    def save(self, tasks: Iterable[Task]) -> int:
        """Write these tasks down, keeping what is already there."""
        if self.db is None:
            return 0
        tasks = list(tasks)
        # THE NEXT STEPS ARE THE ROW'S, NOT THIS COPY'S. The user edits
        # them from the page while a round holds its tasks in memory, so
        # the round's copy is whatever they were when it read them - and
        # writing it back would quietly undo the edit. See `todo`.
        with todo.LOCK:
            todo.carried(self.db, "state_tasks", self.scope, tasks)
            return self._save(tasks)

    def _save(self, tasks: List[Task]) -> int:
        written = 0
        for task in tasks:
            try:
                self.db.execute(
                    "INSERT INTO state_tasks (id, number, members, total, "
                    "anchor, dims, radius, spread, anchor_radius, version, "
                    "born_of, summary_id, summary_at, summary_members, "
                    "described, seat, profile, archived_at, "
                    "created_at, rebuilt_at, updated_at, retired_at, "
                    "scope) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
                    "?, ?, ?, ?, ?, ?, ?) "
                    "ON CONFLICT(id) DO UPDATE SET number = excluded.number, "
                    "members = excluded.members, total = excluded.total, "
                    "anchor = excluded.anchor, dims = excluded.dims, "
                    "radius = excluded.radius, spread = excluded.spread, "
                    "anchor_radius = excluded.anchor_radius, "
                    "version = excluded.version, born_of = excluded.born_of, "
                    "summary_id = excluded.summary_id, "
                    "summary_at = excluded.summary_at, "
                    "summary_members = excluded.summary_members, "
                    "described = excluded.described, "
                    "seat = excluded.seat, "
                    "profile = excluded.profile, "
                    "archived_at = excluded.archived_at, "
                    "rebuilt_at = excluded.rebuilt_at, "
                    "updated_at = excluded.updated_at, "
                    "retired_at = excluded.retired_at "
                    # Belt and braces behind the unique ids: one scope can
                    # never update another's row, whatever an id collision
                    # would otherwise allow.
                    "WHERE state_tasks.scope = excluded.scope",
                    (task.id, task.number, json.dumps(task.members),
                     _blob(task.total), _blob(task.anchor),
                     len(task.total), task.radius, task.spread,
                     task.anchor_radius, task.version,
                     json.dumps(task.born_of), task.summary_id,
                     task.summary_at or None, task.summary_members,
                     json.dumps(task.described), task.seat,
                     json.dumps(task.profile), task.archived_at or None,
                     task.created_at, task.rebuilt_at, task.updated_at,
                     task.retired_at or None, self.scope))
                written += 1
            except Exception:    # pragma: no cover - see the class note
                log.debug("could not keep task %s", task.id, exc_info=True)
        return written

    def shape_at_last_rebuild(self) -> Dict[str, Any]:
        """The settings the grouping was built with, last time it was built."""
        rows = self._rows("SELECT shape FROM state_task_runs "
                          "WHERE scope = ? AND rebuilt = 1 "
                          "ORDER BY ran_at DESC LIMIT 1", (self.scope,))
        return _loads(dict(rows[0]).get("shape"), {}) if rows else {}


class Project:
    """Several tasks that are one larger piece of work.

    Found from where the work lives - the same project folder, the same
    paper - and only kept once the model has said they are one thing. The
    tasks keep their own names, profiles and pieces under it.
    """

    def __init__(self, **fields: Any) -> None:
        self.id: str = fields.get("id", "")
        self.name: str = fields.get("name", "") or ""
        self.why: str = fields.get("why", "") or ""
        self.home: str = fields.get("home", "") or ""
        self.tasks: List[str] = list(fields.get("tasks") or [])
        self.places: List[str] = list(fields.get("places") or [])
        #: The tasks the model said are not part of it, each with how many
        #: states it had then - a task that has grown by a third since is
        #: asked about again, because it may not be the same work any more.
        held = fields.get("declined") or {}
        self.declined: Dict[str, int] = (
            dict(held) if isinstance(held, dict)
            else {str(one): 0 for one in held})
        #: Its status, the urgency and importance of its most pressing task,
        #: and how many tasks it had when it was named.
        self.described: Dict[str, Any] = dict(fields.get("described") or {})
        self.created_at: str = fields.get("created_at") or now()
        self.updated_at: str = fields.get("updated_at") or self.created_at

    def to_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "name": self.name, "why": self.why,
                "home": self.home, "tasks": list(self.tasks),
                "places": list(self.places),
                "status": str(self.described.get("status") or ""),
                # Its next steps: a project is always at the top, so it
                # always has a list, even an empty one.
                **todo.drawn(self.described),
                "created_at": self.created_at,
                "updated_at": self.updated_at}


class Projects:
    """Where the projects live between rounds."""

    def __init__(self, db: Any, scope: str = LIVE) -> None:
        self.db = db
        self.scope = str(scope or LIVE)

    def all(self, include_history: bool = False) -> List[Project]:
        """The projects in use - and with `include_history`, also those of
        the scheme before tasks and projects were made per run (section
        34.5), kept as history."""
        if self.db is None:
            return []
        try:
            rows = self.db.query("SELECT * FROM state_projects WHERE scope = ? "
                                 "ORDER BY created_at", (self.scope,))
            if not include_history:
                rows = [row for row in rows
                        if not (dict(row).get("archived_at") or "")]
        except Exception:
            log.debug("the projects table is not there yet", exc_info=True)
            return []
        out = []
        for row in rows:
            row = dict(row)
            out.append(Project(
                id=row.get("id", ""), name=row.get("name", ""),
                why=row.get("why", ""), home=row.get("home", ""),
                tasks=_loads(row.get("tasks"), []),
                places=_loads(row.get("places"), []),
                declined=_loads(row.get("declined"), {}),
                described=_loads(row.get("described"), {}),
                created_at=row.get("created_at"),
                updated_at=row.get("updated_at")))
        return out

    def save(self, project: Project) -> None:
        if self.db is None:
            return
        # Its next steps as the row has them, for the reason `Kept.save`
        # gives: the user may have changed them since this copy was read.
        with todo.LOCK:
            todo.carried(self.db, "state_projects", self.scope, [project])
            self._save(project)

    def _save(self, project: Project) -> None:
        project.updated_at = now()
        try:
            self.db.execute(
                "INSERT INTO state_projects (id, scope, name, why, home, tasks, "
                "places, declined, described, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET name = excluded.name, "
                "why = excluded.why, home = excluded.home, "
                "tasks = excluded.tasks, places = excluded.places, "
                "declined = excluded.declined, described = excluded.described, "
                "updated_at = excluded.updated_at "
                "WHERE state_projects.scope = excluded.scope",
                (project.id, self.scope, project.name, project.why,
                 project.home, json.dumps(project.tasks),
                 json.dumps(project.places), json.dumps(project.declined),
                 json.dumps(project.described),
                 project.created_at, project.updated_at))
        except Exception:        # pragma: no cover
            log.debug("could not keep project %s", project.id, exc_info=True)


def _blob(values: Sequence[float]) -> bytes:
    return array.array("f", [float(value) for value in values]).tobytes()


def _floats(blob: Any) -> List[float]:
    if not blob:
        return []
    try:
        return list(array.array("f", bytes(blob)))
    except Exception:            # pragma: no cover - a truncated row
        return []


def _loads(text: Any, fallback: Any) -> Any:
    if not text:
        return fallback
    try:
        return json.loads(text)
    except Exception:            # pragma: no cover
        return fallback


__all__ = ["Task", "Kept", "Project", "Projects", "LIVE", "SANDBOX",
           "HALF_LIFE_STATES", "MEMBERS_KEPT", "RECENT_READ",
           "QUIET_AFTER_DAYS", "ARCHIVE_AFTER_DAYS", "LOOSE_KEPT_DAYS",
           "FAR", "PLACE_COUNTS", "TIE_WITHIN",
           "RENAME_AFTER", "now",
           "RESUMMARISE_AFTER"]
