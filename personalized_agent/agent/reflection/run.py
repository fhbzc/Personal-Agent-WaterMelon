"""THE REFLECTION'S RUN (the user, 2026-12-20: "reflection按照C5版本替换" - trials F, C3/C4, C5 and P2), once a day.

WHEN - by code, after a heartbeat: for each of the user's days (06:00 to 06:00 on their clock) once it is over, the
day just ended first read; a day missed while the app was off read at its next chance - the last CATCH_UP days at
most, the oldest first, never one before a day already read (the very first run: the day before alone). A WEEKLY
REVIEW in the same run once a week, the first a week after the first day read (the user, 2026-12-20: "每天的就每天跑，
每周的就一周后跑" - a new user's first days are not enough for a week's portrait): when the day read is 7 days or more
after the first day read and the last weekly portrait is 7 days or more before it (none yet: the first). Until then
each day's portrait is written from yesterday's and the day's scenes alone (the very first: the scenes alone). One run
at a time, in the
background tier (models/usage_budget.py): a step that could not be had - the model down, held for the subscription's
room - is done at a later heartbeat, an hour after the last try at the soonest, from the step it stopped at (each
step's output kept apart: memory.py); a day tried MOST_TRIES times is given up.

WHAT - the steps, each its own model call(s), in order:
1. THE DAY'S SCENES (`reflection_scenes`, the small model): the day's records grouped (graph.py) and each group's
   scene written - what happened, who, when, how it stood, what is still owed.
2. A weekly day: THE WEEK'S SCENES (`reflection_week_scenes`, the small model) from the records of the last 30 days
   (groups spanning 3 days or more), then THE WEEKLY PORTRAIT (`reflection_week`, the large model) from them and last
   week's portrait.
3. THE PORTRAIT AS IT STANDS (`reflection_day`, the large model): yesterday's portrait (none the very first day),
   this week's, the day's scenes - who the user is first, then their mood, tastes, matters, people, guesses.
4. THE PEOPLE (`reflection_people`, the large model, 20 people a call, 6 at once): each contact the day's scenes name
   (and, a weekly day, the week's) - a line and a paragraph, both written every time, from their contact card, what
   was last written of them, the scenes that name them and their promises, asks and waits of the last 30 days.
5. WHAT IT MEANS TO BRING UP (`reflection_bring_up`, the large model): from the portrait, every person's line and
   paragraph and what is open with each - five to fifteen things, each kept as a topic of the agent's chat notes
   (heartbeat/judgment/chat_notes.py, its "when" and "until"); the review's topics of before not talked of and not past
   set aside (kept in .set_aside/) - never a note another step wrote.
Nothing is said in the chat; what it did is in the Debugger (the Reflection panel)."""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from ...common.step_notes import steps_root
from . import graph as G
from . import people as P
from . import prompts as PR
from .memory import ReflectionMemory, now_iso, read_json, write_json, write_text

log = logging.getLogger(__name__)

TASK_SCENES, TASK_WEEK_SCENES = "reflection_scenes", "reflection_week_scenes"
TASK_WEEK, TASK_DAY, TASK_PEOPLE, TASK_BRING_UP = ("reflection_week", "reflection_day", "reflection_people",
                                                   "reflection_bring_up")
TASKS = (TASK_SCENES, TASK_WEEK_SCENES, TASK_WEEK, TASK_DAY, TASK_PEOPLE, TASK_BRING_UP)
#: The small model writes the scenes (the chat's quick voice's role); the large one the rest.
SMALL, LARGE = "fast_reply", "primary"
CATCH_UP, MOST_TRIES = 3, 4
#: The most a portrait may run to: about 4,000 words of prose and room past it (the user, 2026-12-22: longer).
PIECE_TOKENS = 12_000
RETRY_AFTER = timedelta(hours=1)
#: The scenes kept as records the next groupings may join: those written in so many days.
SCENES_KEPT = timedelta(days=30)
#: Calls at once: the scenes', the people's; people a call.
SCENE_CALLS, PEOPLE_CALLS, EACH_CALL = 3, 6, 20
STEPS = ("scenes_day", "scenes_week", "week_piece", "day_piece", "people_day", "people_week", "bring_up")


def _usage(response: Any) -> Dict[str, int]:
    u = getattr(response, "usage", None)
    return {"input": int(getattr(u, "input_tokens", 0) or 0), "cached": int(getattr(u, "cached_input_tokens", 0) or 0),
            "written": int(getattr(u, "cache_written_tokens", 0) or 0), "output": int(getattr(u, "output_tokens", 0) or 0)}


def _add(total: Dict[str, int], more: Dict[str, int]) -> None:
    for k, v in more.items():
        total[k] = total.get(k, 0) + v


def _at_six(day: date) -> datetime:
    """06:00 on the user's clock of a day, as naive UTC."""
    return datetime(day.year, day.month, day.day, 6, 0).astimezone().astimezone(timezone.utc).replace(tzinfo=None)


def _offset(t: datetime) -> str:
    off = t.replace(tzinfo=timezone.utc).astimezone().utcoffset() or timedelta(0)
    minutes = int(off.total_seconds() // 60)
    sign = "+" if minutes >= 0 else "-"
    h, m = divmod(abs(minutes), 60)
    return f"UTC{sign}{h}" + (f":{m:02d}" if m else "")


def _iso(t: datetime) -> str:
    return t.replace(tzinfo=timezone.utc).isoformat(timespec="seconds")


class Failed(Exception):
    """A step that could not be had - done again at a later heartbeat."""


class Reflection:
    """`index_path`: the search index's file (agent/search/index.py); `later(job)`: where a run goes (a thread);
    `pool`: the app's one pool (common/pool.py).

    BY THE COMPUTER'S ROOM, AS EVERYTHING ELSE (the user, 2026-12-20: "跑这个的任务不是统一给scheduler吗，他不是会根据
    电脑用量调度吗"): each model call, and the grouping's heavy part (the graph built and divided), takes a place of kind
    "reflection" in the pool before it starts and gives it back when it ends - so how many go at once is decided with
    all the agent has going, by whether the user is at the computer, the processor, memory, the battery (room.py).
    The threads below only cap how many may wait at once."""

    def __init__(self, db: Any, models: Any, data_dir: Any, index_path: Any,
                 later: Optional[Callable[[Callable[[], None]], Any]] = None, pool: Any = None) -> None:
        self.db, self.models, self.data_dir = db, models, data_dir
        self.pool = pool
        self.index_path = Path(index_path)
        self.memory = ReflectionMemory(data_dir, db)
        self.root = self.memory.root
        self.later = later or (lambda job: threading.Thread(target=job, name="reflection", daemon=True).start())
        self._running = threading.Lock()
        self._now_doing = ""

    # -- its state ----------------------------------------------------------------------------------------------------
    def _state(self) -> Dict[str, Any]:
        found = read_json(self.root / "state.json", {})
        return found if isinstance(found, dict) else {}

    def _keep_state(self, state: Dict[str, Any]) -> None:
        write_json(self.root / "state.json", state)

    def _run_file(self, day: str) -> Path:
        return self.memory.day_folder(day) / "run.json"

    # -- when ----------------------------------------------------------------------------------------------------------
    def due(self, now: Optional[datetime] = None) -> List[str]:
        """The days to read now, oldest first ("YYYY-MM-DD", the user's day)."""
        now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).replace(tzinfo=None)
        last = G.local_day(now) - timedelta(days=1)          # the last day already over
        had = self.memory.days()
        days = [last] if not had else [last - timedelta(days=k) for k in range(CATCH_UP - 1, -1, -1)]
        out = []
        for d in days:
            if had and d.isoformat() < had[-1]:
                continue                                      # never a day before one read: the portrait is a chain
            run = self.memory.run_of(d.isoformat())
            if run.get("finished") or run.get("given_up"):
                continue
            tried = G.ts(run.get("last_try"))
            if tried is not None and now - tried < RETRY_AFTER:
                continue
            out.append(d.isoformat())
        return out

    def after_heartbeat(self, *_: Any) -> None:
        """After a heartbeat: the days due read - on their own thread, one run at a time."""
        if self._running.locked() or not self.due():
            return

        def job() -> None:
            if not self._running.acquire(blocking=False):
                return
            try:
                for day in self.due():
                    if not self.run_day(day):
                        break
            except Exception:
                log.warning("the reflection could not run", exc_info=True)
            finally:
                self._now_doing = ""
                self._running.release()
        self.later(job)

    def status(self) -> Dict[str, Any]:
        """For the Debugger: what it is doing, the last day read and each of its steps."""
        missing = G.needed()
        days = self.memory.days()
        last = self.memory.run_of(days[-1]) if days else {}
        return {"state": "cannot group: " + missing + " not installed" if missing else
                ("running: " + self._now_doing if self._now_doing else "idle"),
                "last_day": days[-1] if days else "", "weekly": bool(last.get("weekly")),
                "finished": last.get("finished") or "", "given_up": bool(last.get("given_up")),
                "tries": last.get("tries") or 0,
                "steps": {name: ("done" if one.get("done") else "failed: " + str(one.get("error") or "")[:120])
                          for name, one in (last.get("steps") or {}).items()}}

    # -- a day -----------------------------------------------------------------------------------------------------------
    def run_day(self, day: str) -> bool:
        """One day read, from the step it stopped at. True when it is finished (or given up)."""
        d = date.fromisoformat(day)
        t0, t1 = _at_six(d), _at_six(d + timedelta(days=1))
        run = self.memory.run_of(day) or {"day": day, "steps": {}, "tries": 0}
        run["tries"] = int(run.get("tries") or 0) + 1
        run["last_try"] = now_iso()
        if "weekly" not in run:                              # a week after the first day read, then every 7 days
            week = self.memory.week_piece(at=now_iso())
            first = date.fromisoformat(min(self.memory.days() + [day]))
            run["weekly"] = bool(d - first >= timedelta(days=7)
                                 and (week is None or date.fromisoformat(week["day"]) <= d - timedelta(days=7)))
        write_json(self._run_file(day), run)
        ctx = {"day": day, "d": d, "t0": t0, "t1": t1, "weekly": run["weekly"],
               "run": "d" + d.strftime("%m%d"), "week_run": "wk" + (d + timedelta(days=1)).strftime("%m%d")}
        order = [("scenes_day", self._scenes_day)]
        if run["weekly"]:
            order += [("scenes_week", self._scenes_week), ("week_piece", self._week_piece)]
        order += [("day_piece", self._day_piece), ("people_day", self._people_day)]
        if run["weekly"]:
            order += [("people_week", self._people_week)]
        order += [("bring_up", self._bring_up)]
        for name, step in order:
            if (run["steps"].get(name) or {}).get("done"):
                continue
            self._now_doing = f"{day} {name}"
            tokens: Dict[str, int] = {}
            try:
                step(ctx, tokens)
            except Failed as exc:
                run["steps"][name] = {"done": False, "error": str(exc), "at": now_iso(), "tokens": tokens}
                if run["tries"] >= MOST_TRIES:
                    run["given_up"] = now_iso()
                write_json(self._run_file(day), run)
                self._now_doing = ""
                log.info("reflection %s: %s could not be had: %s", day, name, exc)
                return bool(run.get("given_up"))
            except Exception as exc:
                log.warning("reflection %s: %s failed", day, name, exc_info=True)
                run["steps"][name] = {"done": False, "error": repr(exc)[:300], "at": now_iso(), "tokens": tokens}
                if run["tries"] >= MOST_TRIES:
                    run["given_up"] = now_iso()
                write_json(self._run_file(day), run)
                self._now_doing = ""
                return bool(run.get("given_up"))
            run["steps"][name] = {"done": True, "at": now_iso(), "tokens": tokens}
            write_json(self._run_file(day), run)
        run["finished"] = now_iso()
        write_json(self._run_file(day), run)
        self._now_doing = ""
        log.info("reflection %s: finished", day)
        return True

    @contextmanager
    def _place(self, label: str) -> Any:
        """A place in the app's pool while the work inside goes (none given: at once, as in a test)."""
        place = self.pool.take("reflection", label) if self.pool is not None else None
        try:
            yield
        finally:
            if self.pool is not None:
                self.pool.give_back(place)

    # -- the model ----------------------------------------------------------------------------------------------------------
    def _ask(self, task: str, role: str, system: Optional[str], content: str, max_tokens: int,
             tokens: Dict[str, int]) -> str:
        from ...common.languages import in_english
        from ...models.base import ModelRequest
        try:
            # IN ENGLISH, as the agent's other records (the old reflection's calls said the same).
            with self._place(task):
                response = self.models.invoke(ModelRequest(
                    messages=[{"role": "user", "content": content}], system=system, max_tokens=max_tokens, task=task,
                    metadata={"kind": task}, builtin_web=False, language=in_english("everything it writes")), role=role)
        except Exception as exc:
            raise Failed(f"{task}: {exc}") from exc
        _add(tokens, _usage(response))
        text = str(getattr(response, "text", "") or "")
        if not text.strip():
            raise Failed(f"{task}: an empty answer")
        return text

    def _ask_json(self, task: str, role: str, system: Optional[str], content: str, max_tokens: int,
                  tokens: Dict[str, int]) -> Dict[str, Any]:
        from ...models.answers import json_of
        text = self._ask(task, role, system, content, max_tokens, tokens)
        got = json_of(text)
        if not isinstance(got, dict):
            raise Failed(f"{task}: the answer could not be read")
        return got

    def _now_line(self, ctx: Dict[str, Any], weekly: bool) -> str:
        t1 = ctx["t1"]
        return (f"NOW: {G.local(t1, '%Y-%m-%d %H:%M')} ({_offset(t1)}, the user's clock), right after the agent's "
                f"{'weekly review' if weekly else 'daily run'} ({ctx['week_run'] if weekly else ctx['run']}).")

    # -- the scenes ------------------------------------------------------------------------------------------------------------
    def _scenes(self, before: datetime, written_since: datetime) -> List[Dict[str, Any]]:
        """The scenes written before `before` and since `written_since` (day and week alike)."""
        out = []
        for day in self.memory.days():
            for name in ("scenes_day", "scenes_week"):
                got = read_json(self.memory.day_folder(day) / f"{name}.json", {}) or {}
                for one in got.get("scenes") or []:
                    at = G.ts(one.get("made_at"))
                    if at is not None and written_since <= at < before:
                        out.append(one)
        return out

    def _write_scenes(self, R: Any, cands: List, at: datetime, prefix: str, task: str,
                      tokens: Dict[str, int]) -> Dict[str, Any]:
        """The groups to the small model, so many a call; the scenes made of what it wrote."""
        calls = G.batches(cands)
        lock = threading.Lock()

        def one(batch: List) -> Dict[str, Any]:
            mine: Dict[str, int] = {}
            try:
                got = self._ask_json(task, SMALL, None, PR.SCENE_PROMPT + "\n\n".join(c[1] for c in batch), 8000, mine)
                error = ""
            except Failed as exc:
                got, error = {}, str(exc)
            with lock:
                _add(tokens, mine)
            return {"members": {c[0]: c[2] for c in batch}, "answer": got, "error": error}
        with ThreadPoolExecutor(SCENE_CALLS) as pool:
            answers = list(pool.map(one, calls))
        if calls and all(a["error"] for a in answers):
            raise Failed(answers[0]["error"])
        scenes, n = [], 0
        for c in answers:
            for r in (c.get("answer") or {}).get("results") or []:
                ids_ = c["members"].get(r.get("group")) or []
                for e in r.get("entities") or []:
                    raw, ms = [], set()
                    for m in e.get("members") or []:
                        k = str(m)[1:]
                        if k.isdigit() and 0 < int(k) <= len(ids_):
                            x = ids_[int(k) - 1]
                            raw.append(list(x) if isinstance(x, (tuple, list)) else x)
                            ms |= R.nodes_of(*x) if isinstance(x, (tuple, list)) else ({x} if x in R.node else set())
                    if not ms:
                        continue
                    n += 1
                    scenes.append({"id": f"{prefix}_{n}", "level": e.get("level") or "scene",
                                   "title": e.get("title") or "", "insight": e.get("insight") or "",
                                   "people": [str(p) for p in (e.get("people") or [])],
                                   "matters": [str(p) for p in (e.get("matters") or [])],
                                   "chat": e.get("chat") or "", "members": sorted(ms), "raw": raw,
                                   "made_at": _iso(at), "group": r.get("group")})
        return {"at": now_iso(), "groups": len(cands), "calls": len(calls),
                "errors": [a["error"] for a in answers if a["error"]], "scenes": scenes}

    def _need_grouping(self) -> None:
        missing = G.needed()
        if missing:
            raise Failed(f"the grouping needs {missing}, not installed")

    def _scenes_day(self, ctx: Dict[str, Any], tokens: Dict[str, int]) -> None:
        self._need_grouping()
        t0, t1 = ctx["t0"], ctx["t1"]
        live = self._scenes(t1, t1 - SCENES_KEPT)
        prev = (read_json(self.memory.day_folder((ctx["d"] - timedelta(days=1)).isoformat()) / "scenes_day.json", {})
                or {}).get("scenes") or []
        made_prev = {one["id"] for one in prev}
        R = G.Records(self.db, self.index_path, since=t0 - G.OLD_BACK, until=t1, records_since=t0, scenes=live)
        node = R.node
        live_ids = [one["id"] for one in live if one["id"] in node]
        window = {x for x, v in node.items() if v["kind"] != "E" and v["sub"] != "reminder" and t0 <= v["at"] < t1} \
            | {x for x in made_prev if x in node}
        sched = {x for x, v in node.items() if v["sub"] == "reminder"
                 and ((v.get("listed") and t0 <= v["listed"] < t1) or t0 <= v["at"] < t1 + timedelta(days=2))}
        offered = ({x for x, v in node.items() if v["kind"] == "S" and t0 - G.OLD_BACK <= v["at"] < t0}
                   | (set(live_ids) - made_prev) | sched)
        ids = window | offered
        if not window:
            write_json(self.memory.day_folder(ctx["day"]) / "scenes_day.json",
                       {"at": now_iso(), "groups": 0, "calls": 0, "errors": [], "scenes": [], "why": "no records"})
            return
        with self._place("grouping the day"):
            L = R.build(ids, window=window)
            part, size, nl = R.communities(L)
        sd = self._state().get("spread") or R.spread(self.db, part, size, nl) or [1.0] * len(G.LAYERS + ("RS", "SS"))
        clusters = R.combine(part, size, nl, window, R.edge_pairs(L), sd, sorted(ids))
        keep = R.jaccard_skip(clusters, live_ids)
        cands = R.candidates(keep, R.couse(self.db, t0, t1))
        got = self._write_scenes(R, cands, t1, ctx["run"], TASK_SCENES, tokens)
        write_json(self.memory.day_folder(ctx["day"]) / "scenes_day.json", got)

    def _scenes_week(self, ctx: Dict[str, Any], tokens: Dict[str, int]) -> None:
        self._need_grouping()
        at = ctx["t1"]
        since = at - timedelta(days=G.WEEK_DAYS)
        live = self._scenes(at + timedelta(seconds=1), at - SCENES_KEPT)     # the day's own scenes too
        R = G.Records(self.db, self.index_path, since=since, until=at, records_since=since, scenes=live)
        node = R.node
        live_ids = [one["id"] for one in live if one["id"] in node]
        ids = [x for x, v in node.items() if v["kind"] != "E" and since <= v["at"] < at
               and (v["sub"] != "reminder" or (v.get("listed") or v["at"]) < at)] + live_ids
        if not ids:
            write_json(self.memory.day_folder(ctx["day"]) / "scenes_week.json",
                       {"at": now_iso(), "groups": 0, "calls": 0, "errors": [], "scenes": [], "why": "no records"})
            return
        with self._place("grouping the 30 days"):
            L = R.build(ids)
            part, size, nl = R.communities(L)
        sd = R.spread(self.db, part, size, nl)
        if sd is not None:
            state = self._state()
            state["spread"], state["spread_at"] = sd, now_iso()
            self._keep_state(state)
        else:
            sd = self._state().get("spread") or [1.0] * len(G.LAYERS + ("RS", "SS"))
        clusters = R.combine(part, size, nl, set(ids), R.edge_pairs(L), sd, ids)
        long = [(cm, st) for cm, st in clusters if len({G.local_day(node[x]["at"]) for x in cm}) >= G.WEEK_SPAN_DAYS]
        keep = R.jaccard_skip(long, live_ids)
        got = self._write_scenes(R, R.candidates(keep, []), at, ctx["week_run"], TASK_WEEK_SCENES, tokens)
        write_json(self.memory.day_folder(ctx["day"]) / "scenes_week.json", got)

    @staticmethod
    def _scene_text(scenes: List[Dict[str, Any]]) -> str:
        return "\n\n".join(f"[{e.get('level', 'scene')}] {e.get('title', '')}\n{e.get('insight', '')}" for e in scenes)

    def _scenes_of(self, ctx: Dict[str, Any], name: str) -> List[Dict[str, Any]]:
        return (read_json(self.memory.day_folder(ctx["day"]) / f"{name}.json", {}) or {}).get("scenes") or []

    # -- the portrait -------------------------------------------------------------------------------------------------------------
    def _week_piece(self, ctx: Dict[str, Any], tokens: Dict[str, int]) -> None:
        scenes = self._scenes_of(ctx, "scenes_week")
        last = self.memory.week_piece(at=now_iso())
        msg = (self._now_line(ctx, True) + (f"\n\nLAST WEEK'S PIECE:\n{last['text']}" if last else "")
               + f"\n\nTHE SCENES ({len(scenes)}):\n\n{self._scene_text(scenes)}")
        text = self._ask(TASK_WEEK, LARGE, PR.WEEK_SYS, msg, PIECE_TOKENS, tokens)
        write_text(self.memory.day_folder(ctx["day"]) / "week_piece.txt", text)

    def _day_piece(self, ctx: Dict[str, Any], tokens: Dict[str, int]) -> None:
        week = self.memory.week_piece(at=now_iso())                  # none in the first week
        yesterday = self.memory.portrait(at=now_iso()) or week       # none the very first day: the scenes alone
        scenes = self._scenes_of(ctx, "scenes_day")
        head = (self._now_line(ctx, False) + "\n\n"
                + (f"YESTERDAY'S PIECE:\n{yesterday['text']}\n\n" if yesterday else "")
                + (f"THIS WEEK'S PIECE:\n{week['text']}\n\n" if week else ""))
        msg = head + (f"TODAY'S SCENES ({len(scenes)}):\n\n{self._scene_text(scenes)}" if scenes
                      else "TODAY'S SCENES: none yet today.")
        text = self._ask(TASK_DAY, LARGE, PR.DAY_SYS, msg, PIECE_TOKENS, tokens)
        write_text(self.memory.day_folder(ctx["day"]) / "day_piece.txt", text)

    # -- the people -------------------------------------------------------------------------------------------------------------------
    def _people(self, ctx: Dict[str, Any], tokens: Dict[str, int], scenes_name: str, weekly: bool) -> None:
        rows, names = P.contacts(self.db)
        seen: Dict[str, List[str]] = {}
        for e in self._scenes_of(ctx, scenes_name):
            for p in e.get("people") or []:
                for pid in P.who(p, names):
                    seen.setdefault(pid, []).append(f"[{e.get('level', 'scene')}] {e.get('title', '')}\n{e.get('insight', '')}")
        items = P.items_by_person(self.db, _iso(ctx["t1"]))
        for pid in seen:
            it = items.get(pid) or []
            seen[pid] = seen[pid] + ["PROMISES, ASKS AND WAITS WITH THEM (last 30 days):\n"
                                     + ("\n".join(it) if it else "none recorded")]
        notes = self.memory.people_notes()
        day_at = G.local(ctx["t1"], "%Y-%m-%d")
        out_path = self.memory.day_folder(ctx["day"]) / f"{'people_week' if weekly else 'people_day'}.json"
        partial = out_path.with_suffix(".partial.json")
        kept = read_json(partial, {}) or {}
        done_chunks: Dict[str, Any] = kept.get("chunks") or {}
        blocks = []
        for pid, sc in sorted(seen.items(), key=lambda kv: (-len(kv[1]), kv[0])):
            if pid not in rows:
                continue
            last = notes.get(pid)
            blocks.append(f"=== PERSON {pid}\nCONTACT CARD:\n{P.card(rows[pid])}\n\n"
                          + (f"LAST WRITTEN ({last['at']}):\nline: {last['line']}\nparagraph: {last['paragraph']}\n\n"
                             if last else "LAST WRITTEN: none yet.\n\n")
                          + f"THE SCENES THAT NAME THEM ({len(sc)}):\n\n" + "\n\n".join(sc))
        system = PR.PEOPLE_SYS.format(what=PR.PEOPLE_WEEK_WHAT if weekly else PR.PEOPLE_DAY_WHAT)
        head = self._now_line(ctx, weekly) + "\n\n"
        chunks = [blocks[i:i + EACH_CALL] for i in range(0, len(blocks), EACH_CALL)]
        lock = threading.Lock()

        def one(i: int) -> Optional[str]:
            if str(i) in done_chunks:
                return None
            mine: Dict[str, int] = {}
            try:
                got = self._ask_json(TASK_PEOPLE, LARGE, system,
                                     head + f"THE PEOPLE ({len(chunks[i])}):\n\n" + "\n\n".join(chunks[i]), 16000, mine)
                people = [g for g in got.get("people") or [] if isinstance(g, dict)]
                error = None
            except Failed as exc:
                people, error = [], str(exc)
            with lock:
                _add(tokens, mine)
                if error is None:
                    done_chunks[str(i)] = people
                    write_json(partial, {"chunks": done_chunks})
            return error
        with ThreadPoolExecutor(PEOPLE_CALLS) as pool:
            errors = [e for e in pool.map(one, range(len(chunks))) if e]
        if errors:
            raise Failed(errors[0])
        wrote = {}
        for got in done_chunks.values():
            for g in got:
                pid = g.get("id")
                if pid in seen and pid in rows and g.get("line") and g.get("paragraph"):
                    wrote[pid] = {"name": rows[pid]["name"], "line": str(g["line"]).strip(),
                                  "paragraph": str(g["paragraph"]).strip(), "at": day_at, "day": ctx["day"],
                                  "written": now_iso()}
        write_json(out_path, {"at": now_iso(), "named": len(seen), "calls": len(chunks), "people": wrote})
        all_notes = self.memory.people_notes()
        all_notes.update(wrote)
        write_json(self.root / "people.json", all_notes)
        try:
            partial.unlink()
        except OSError:
            pass

    def _people_day(self, ctx: Dict[str, Any], tokens: Dict[str, int]) -> None:
        self._people(ctx, tokens, "scenes_day", False)

    def _people_week(self, ctx: Dict[str, Any], tokens: Dict[str, int]) -> None:
        self._people(ctx, tokens, "scenes_week", True)

    # -- what it means to bring up -----------------------------------------------------------------------------------------------------------
    def _bring_up(self, ctx: Dict[str, Any], tokens: Dict[str, int]) -> None:
        piece = self.memory.portrait(at=now_iso())
        if piece is None:
            raise Failed("no portrait yet")
        notes = self.memory.people_notes()
        opened = P.open_items(self.db, _iso(ctx["t1"]))
        people = "\n\n".join(f"{p} {n.get('name', '')} ({n.get('at', '')})\nline: {n.get('line', '')}\n{n.get('paragraph', '')}"
                             + "".join(f"\nopen with them: {x}" for x in opened.get(p, []))
                             for p, n in notes.items())
        t1 = ctx["t1"]
        msg = (f"NOW: {G.local(t1, '%Y-%m-%d %H:%M')} ({_offset(t1)}, the user's clock).\n\n"
               f"THE PICTURE ({ctx['run']}):\n{piece['text']}\n\nTHE PEOPLE ({len(notes)}):\n\n{people}")
        got = self._ask_json(TASK_BRING_UP, LARGE, PR.BRING_UP_SYS, msg, 6000, tokens)
        items = [one for one in got.get("bring_up") or [] if isinstance(one, dict) and one.get("name") and one.get("what")]
        items = self._as_topics(items, ctx)
        write_json(self.memory.day_folder(ctx["day"]) / "bring_up.json", {"at": now_iso(), "items": items})

    def _as_topics(self, items: List[Dict[str, Any]], ctx: Dict[str, Any]) -> List[Dict[str, Any]]:
        """THE ITEMS AS TOPICS OF THE AGENT'S CHAT NOTES: those the review wrote before and that are still to say set
        aside; never a note another step wrote (an item named as one gets a name of its own)."""
        from ...agent.memory_files import slug
        from ...heartbeat.judgment.chat_notes import chat_notes_of
        notes = chat_notes_of(steps_root(self.data_dir))
        state = self._state()
        ours = set(state.get("topics") or [])
        names = [slug(one["name"]) for one in items]
        today = G.local(ctx["t1"], "%Y-%m-%d")
        for ident in sorted(ours - set(names)):
            one = notes.file(ident)
            if one is None or one.get("kind") != "topic" or one.get("talked"):
                continue
            if str(one.get("until") or "9999")[:10] < today:
                continue
            notes.set_aside(ident, f"the daily review of {ctx['day']} wrote what it means to bring up again")
        written = []
        for one in items:
            ident = slug(one["name"])
            if notes.file(ident) is not None and ident not in ours:
                ident = slug(ident + "-review")
            people = ", ".join(str(p) for p in (one.get("people") or []))
            content = (f"{one.get('what', '')}\n\nWhy: {one.get('why', '')}"
                       + (f"\n\nPeople: {people}" if people else "")
                       + f"\n\nWritten by the daily review of {ctx['day']}.")
            said = notes.write(ident, str(one.get("what") or ""), "topic", content, when=str(one.get("when") or ""),
                               until=str(one.get("until") or ""))
            note = said.get("kept") if isinstance(said, dict) else None
            if note:
                written.append(note)
            written_item = dict(one, note=note or "")
            if isinstance(said, dict) and said.get("error"):
                written_item["note_error"] = said["error"]
            one.clear()
            one.update(written_item)
        state["topics"] = sorted(set(written))
        state["topics_at"] = now_iso()
        self._keep_state(state)
        return items


__all__ = ["Reflection", "TASKS", "STEPS"]
