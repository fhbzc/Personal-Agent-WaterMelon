"""THE ACTIVITY PATH (the user, 2026-12-03: "activity path, 类似用游戏的树状图，画出你不同activity, 并且登记你的play给你设计的
design 物件(大的物件图片也大)"): the second view of the Achievements tab - a game's skill tree of what the user did over
the last weeks, left to right along time, with the keepsakes Play designed for them hung where their moments were.

  TRUNKS    the lines of their life: work, leisure, routine.
  BRANCHES  the things they went on with - each one of Play's day threads (playdigest.py: "a paper, a friend's
            application, an evening of games", named by Play as it read each day), or, where Play has read none of
            the window's days, each project of the state heartbeat (state_run_tasks grouped by project_id, the
            project a row of state_tasks - heartbeat/states/task_projects.py). Its trunk: the kind it was most.
  NODES     one a day a branch went on: its size the minutes spent on it that day; its milestones (Play) or its
            tasks (the heartbeat) that day; the user's activities of that day on it (`states`, source 'agent').
  LIT       a node glows where THE AGENT TOOK PART: one of that day's activities on it was taken part in, by the
            Overview's own rule (agent/together.py `_activities`) - a matter seen in it became one of the agent's
            things (state_items.thing_id), or an event of it was linked (event_activity), or the user wrote to the
            agent or answered it while it went on. The heartbeat's tasks hold their activities (state_run_tasks.states);
            Play's threads do not, so each activity of a day Play read is hung on the day's thread its words match
            best (`_assign`: shared words, the rarer among that day's activities weighing more) - or on none.
  KEEPSAKES Play's keepsakes of the world now standing (playkeepsakes.of_world; all of the library with no world),
            each on the node of the branch its moment is of (moment.task) on its day - or that branch's nearest day
            in the window; a LARGE one (a great piece) drawn large, a small one small. Its picture is the painting
            kept beside the world (pictures/<painting>.jpg, served by /api/play/picture), its card's painting the SVG
            (`painting_of`).

Read only, no model call: everything is counted and laid out by code, the drawing by the page (activitypath.js).
Bounded: at most MOST_BRANCHES branches - the rest of a trunk, and any under SMALL_MINUTES in the window, merged into
one "smaller things" branch of that trunk - and at most MOST_NODES nodes.
"""

from __future__ import annotations

import json
import logging
import math
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

log = logging.getLogger(__name__)

#: The weeks drawn: by default, at least, at most.
WEEKS, LEAST_WEEKS, MOST_WEEKS = 8, 1, 26
TRUNKS = ("work", "leisure", "routine")
#: At most so many branches drawn of their own; the rest of each trunk merged into its "smaller things".
MOST_BRANCHES = 36
#: A branch with fewer minutes than this in the window is merged into its trunk's "smaller things".
SMALL_MINUTES = 20.0
#: At most so many nodes in all: past it, the smallest branches are merged too.
MOST_NODES = 1500
#: The id of a trunk's merged branch.
MERGED = "small:"
#: A day's milestones or tasks told on a node, at most; their words, at most so long.
MOST_MARKS, MARK_CHARS = 6, 220
#: The activity's words that match a thread at least so much (`_assign`).
MATCH_LEAST = 3.0
#: The longest an activity counts for, in hours, when the user's words to the agent are looked for in it (together.py).
MOST_ACTIVITY_HOURS = 6
ACTIVITY_SOURCE = "agent"
#: What the user answered the agent with (together.py ANSWERED_HELD).
ANSWERED_HELD = ("approved", "declined", "done_already")

_WORD = re.compile(r"[a-z0-9][a-z0-9'+#.-]*[a-z0-9]|[a-z0-9]")
_CJK = re.compile(r"[㐀-鿿]+")
_STOP = frozenset("""a an the and or but nor so of to in on at by for with from into onto over under about after before
between through during while than then this that these those there here their them they they're it its it's is are was
were be been being has have had do does did done doing not no yes as if also again still just now more most some any each
every other another one two three new old user user's users he she his her him we our you your i me my up down out off
very much many such which who whom what when where why how all both same own can could will would should may might must
use uses used using open opens opened opening look looks looked looking read reads reading work works worked working
page pages window windows screen screens tab tabs file files app apps get gets got getting go goes going went see seen
saw seeing make makes made making take takes took keep keeps kept back next last first time times day days today
run runs ran running write writes wrote writing check checks checked checking try tries tried trying set sets
agent agent's
""".split())


# -- times --------------------------------------------------------------------------------------------------------------
def _moment(text: Any) -> Optional[datetime]:
    raw = str(text or "").strip()
    if not raw:
        return None
    try:
        at = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def _day_of(text: Any) -> Optional[date]:
    """The computer's own day of a kept moment (as the Overview counts days); a bare date as it is."""
    raw = str(text or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
        try:
            return date.fromisoformat(raw)
        except ValueError:
            return None
    at = _moment(raw)
    return at.astimezone().date() if at else None


def _slot(at: Optional[datetime]) -> Optional[datetime]:
    if at is None:
        return None
    at = at.astimezone(timezone.utc)
    return at.replace(minute=at.minute // 15 * 15, second=0, microsecond=0)


def window(now: Optional[datetime] = None, weeks: Any = WEEKS) -> Tuple[date, date, int]:
    """The days drawn: (first, last, weeks) - the last `weeks` weeks to today, the computer's own day."""
    try:
        weeks = int(weeks)
    except (TypeError, ValueError):
        weeks = WEEKS
    weeks = max(LEAST_WEEKS, min(MOST_WEEKS, weeks))
    today = (now or datetime.now(timezone.utc)).astimezone().date()
    return today - timedelta(days=weeks * 7 - 1), today, weeks


# -- reading --------------------------------------------------------------------------------------------------------------
def _rows(db: Any, sql: str, args: tuple = ()) -> List[Any]:
    try:
        return list(db.query(sql, args) or [])
    except Exception:
        log.debug("the activity path could not read: %s", sql.split(" FROM ")[-1][:60], exc_info=True)
        return []


def _json(text: Any, default: Any) -> Any:
    if isinstance(text, (dict, list)):
        return text
    try:
        said = json.loads(text or "")
    except (TypeError, ValueError):
        return default
    return said if isinstance(said, type(default)) else default


def _short(text: Any, most: int) -> str:
    said = " ".join(str(text or "").split())
    return said if len(said) <= most else said[:most - 1].rstrip() + "…"


def _minutes(value: Any) -> float:
    try:
        return max(0.0, float(value or 0))
    except (TypeError, ValueError):
        return 0.0


def _talking(db: Any, since: str) -> Set[datetime]:
    """THE QUARTER HOURS THE USER WROTE TO THE AGENT OR ANSWERED IT since `since` (together.py `_involved`'s talking)."""
    out: Set[datetime] = set()
    for row in _rows(db, "SELECT created_at FROM messages WHERE role = 'user' AND created_at >= ?", (since,)):
        out.add(_slot(_moment(row["created_at"])))
    marks = ",".join("?" * len(ANSWERED_HELD))
    for row in _rows(db, f"SELECT decided_at FROM approvals_held WHERE status IN ({marks}) AND decided_at >= ?",
                     (*ANSWERED_HELD, since)):
        out.add(_slot(_moment(row["decided_at"])))
    for row in _rows(db, "SELECT answered_at FROM action_requests WHERE answered_at IS NOT NULL AND answered_at >= ?",
                     (since,)):
        out.add(_slot(_moment(row["answered_at"])))
    out.discard(None)
    return out


def _taken(db: Any) -> Set[str]:
    """The activities a matter of which the agent took on (one of its things), or an event of which was linked."""
    taken = {str(row["state_id"]) for row in _rows(
        db, "SELECT DISTINCT state_id FROM state_items WHERE thing_id IS NOT NULL AND thing_id != ''")}
    taken |= {str(row["state_id"]) for row in _rows(db, "SELECT DISTINCT state_id FROM event_activity")}
    return taken


def _activities(db: Any, first: date, last: date) -> Dict[str, Dict[str, Any]]:
    """THE USER'S ACTIVITIES OF THE WINDOW (`states`, as the state step keeps them), each with its day and whether the
    agent took part in it (`with_agent`) - by id."""
    since = datetime.combine(first - timedelta(days=1), datetime.min.time(), timezone.utc).isoformat()
    until = datetime.combine(last + timedelta(days=2), datetime.min.time(), timezone.utc).isoformat()
    rows = _rows(db, "SELECT id, title, starts_at, ends_at FROM states WHERE source = ? AND starts_at >= ? "
                     "AND starts_at < ?", (ACTIVITY_SOURCE, since, until))
    if not rows:
        return {}
    taken, talking = _taken(db), _talking(db, since)
    out: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        day = _day_of(row["starts_at"])
        if day is None or not (first <= day <= last):
            continue
        begun = _slot(_moment(row["starts_at"]))
        ended = _slot(_moment(row["ends_at"])) or begun
        ended = min(max(ended, begun), begun + timedelta(hours=MOST_ACTIVITY_HOURS))
        talked, at = False, begun
        while at <= ended and not talked:
            talked = at in talking
            at += timedelta(minutes=15)
        out[str(row["id"])] = {"day": day, "title": str(row["title"] or ""),
                               "with_agent": str(row["id"]) in taken or talked}
    return out


# -- words, for hanging an activity on a thread -----------------------------------------------------------------------------
def _words(text: Any) -> Set[str]:
    said = str(text or "").lower()
    out = {w for w in _WORD.findall(said) if w not in _STOP and (len(w) > 2 or w.isdigit())}
    for run in _CJK.findall(said):
        out |= {run[i:i + 2] for i in range(max(1, len(run) - 1))}
    return out


def _assign(activities: List[Dict[str, Any]], threads: Dict[str, str]) -> Dict[str, str]:
    """EACH ACTIVITY OF A DAY HUNG ON THE DAY'S THREAD ITS WORDS MATCH BEST: {activity id: thread id}. A word shared
    weighs 1, and the more the fewer of that day's activities have it (1 + log((n + 1) / (with it + 0.5))); an
    activity matching no thread by MATCH_LEAST - one word few of the day's activities have, or two or three more
    common - is on none."""
    if not activities or not threads:
        return {}
    words = {one["id"]: _words(one["title"]) for one in activities}
    have: Dict[str, int] = {}
    for found in words.values():
        for word in found:
            have[word] = have.get(word, 0) + 1
    n = len(activities)
    weigh = lambda word: 1 + math.log((n + 1) / (have.get(word, 0) + 0.5))   # noqa: E731
    thread_words = {tid: _words(text) for tid, text in threads.items()}
    out: Dict[str, str] = {}
    for one in activities:
        best, best_score = "", 0.0
        for tid, theirs in thread_words.items():
            score = sum(weigh(word) for word in words[one["id"]] & theirs)
            if score > best_score:
                best, best_score = tid, score
        if best and best_score >= MATCH_LEAST:
            out[one["id"]] = best
    return out


# -- the branches ----------------------------------------------------------------------------------------------------------
def _node(branch: str, day: date) -> Dict[str, Any]:
    return {"id": f"{branch}@{day.isoformat()}", "day": day.isoformat(), "minutes": 0.0, "marks": [],
            "activities": 0, "with_agent": 0, "lit": False}


def _add_activity(node: Dict[str, Any], one: Optional[Dict[str, Any]]) -> None:
    if one is None:
        return
    node["activities"] += 1
    node["with_agent"] += 1 if one["with_agent"] else 0


def _play_words_shown(folder: Optional[Path], shown_in: str):
    """Play's words as it put them into the language shown (translated.json), read only; the words as they are else.
    (No model is asked: `shown_in`, not `language`, which the language check reads as a call's.)"""
    table: Dict[str, str] = {}
    if folder is not None and shown_in and shown_in != "en":
        said = _json(_read_text(Path(folder) / "translated.json"), {})
        table = said.get(shown_in) if isinstance(said.get(shown_in), dict) else {}
    return lambda text: table.get(str(text or ""), str(text or "")) if table else str(text or "")


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _play_branches(digest: Dict[str, Any], first: date, last: date, activities: Dict[str, Dict[str, Any]],
                   shown) -> Tuple[List[Dict[str, Any]], List[str]]:
    """FROM PLAY'S DAY THREADS (playdigest.py): a branch a thread, a node a day it went on - and the days of the window
    Play has read."""
    threads = digest.get("threads") if isinstance(digest.get("threads"), dict) else {}
    days = digest.get("days") if isinstance(digest.get("days"), dict) else {}
    read = sorted(d for d in days if _day_of(d) and first <= _day_of(d) <= last)
    by_day: Dict[date, List[Dict[str, Any]]] = {}
    for ident, one in activities.items():
        by_day.setdefault(one["day"], []).append({"id": ident, "title": one["title"]})
    branches: Dict[str, Dict[str, Any]] = {}
    for day_text in read:
        day = _day_of(day_text)
        said = days.get(day_text) or {}
        milestones: Dict[str, List[Dict[str, Any]]] = {}
        for one in said.get("milestones") or []:
            if isinstance(one, dict):
                milestones.setdefault(str(one.get("thread") or ""), []).append(one)
        today: Dict[str, Dict[str, Any]] = {}
        for tid in said.get("threads") or []:
            thread = threads.get(str(tid))
            if not isinstance(thread, dict):
                continue
            minutes = _minutes((thread.get("days") or {}).get(day_text))
            if minutes <= 0 and not milestones.get(str(tid)):
                continue
            branch = branches.setdefault(str(tid), {
                "id": str(tid), "title": _short(shown(thread.get("name")) or tid, 120),
                "summary": _short(shown(thread.get("what")), 400),
                "trunk": "leisure" if thread.get("kind") == "leisure" else "work", "nodes": {}})
            node = branch["nodes"].setdefault(day, _node(str(tid), day))
            node["minutes"] += minutes
            for one in milestones.get(str(tid)) or []:
                node["marks"].append({"title": _short(shown(one.get("title")), 120),
                                      "what": _short(shown(one.get("what")), MARK_CHARS),
                                      "kind": _short(one.get("kind"), 20), "at": _short(one.get("at"), 40)})
            today[str(tid)] = node
        text = {tid: " ".join([str((threads.get(tid) or {}).get("name") or ""),
                               str((threads.get(tid) or {}).get("what") or "")]
                              + [f"{m.get('title') or ''} {m.get('what') or ''}" for m in milestones.get(tid) or []])
                for tid in today}
        # HELD BY ITS THREAD AS PLAY READ THE DAY (playdigest.py "thread_states", from 2026-12-03): for certain; the
        # rest - a day read before, a state no thread named - by their words.
        held: Dict[str, str] = {}
        named = said.get("thread_states") if isinstance(said.get("thread_states"), dict) else {}
        for tid, ids in named.items():
            if str(tid) in today and isinstance(ids, list):
                for ident in ids:
                    held.setdefault(str(ident), str(tid))
        rest = [one for one in by_day.get(day, []) if one["id"] not in held]
        for ident, tid in list(held.items()) + list(_assign(rest, text).items()):
            if ident in activities:
                _add_activity(today[tid], activities.get(ident))
    return list(branches.values()), read


def _heartbeat_branches(db: Any, first: date, last: date, activities: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """FROM THE STATE HEARTBEAT: a branch a project (state_run_tasks by project_id, its name its state_tasks row's),
    a node a day it was worked on - its tasks that day, their minutes and the activities they hold."""
    since = datetime.combine(first - timedelta(days=1), datetime.min.time(), timezone.utc).isoformat()
    until = datetime.combine(last + timedelta(days=2), datetime.min.time(), timezone.utc).isoformat()
    rows = _rows(db, "SELECT id, title, summary, title_display, summary_display, kind, states, minutes, starts_at, "
                     "ends_at, project_id FROM state_run_tasks WHERE scope = 'live' AND put_away = '' "
                     "AND starts_at >= ? AND starts_at < ? ORDER BY starts_at", (since, until))
    if not rows:
        return []
    projects = {str(r["project_id"] or "") for r in rows if r["project_id"]}
    named: Dict[str, Dict[str, Any]] = {}
    if projects:
        marks = ",".join("?" * len(projects))
        for row in _rows(db, f"SELECT id, described FROM state_tasks WHERE id IN ({marks})", tuple(sorted(projects))):
            named[str(row["id"])] = _json(row["described"], {})
    branches: Dict[str, Dict[str, Any]] = {}
    kinds: Dict[str, Dict[str, float]] = {}
    for row in rows:
        day = _day_of(row["starts_at"])
        if day is None or not (first <= day <= last):
            continue
        kind = str(row["kind"] or "work") if str(row["kind"] or "") in TRUNKS else "work"
        project = str(row["project_id"] or "")
        ident = project or MERGED + kind
        said = named.get(project) or {}
        branch = branches.setdefault(ident, {
            "id": ident, "title": _short(said.get("title") or "", 120),
            "summary": _short(said.get("line_display") or said.get("what_it_is") or said.get("summary") or "", 400),
            "trunk": kind, "nodes": {}, **({} if project else {"merged": True})})
        minutes = _minutes(row["minutes"])
        kinds.setdefault(ident, {}).setdefault(kind, 0.0)
        kinds[ident][kind] += minutes or 0.01
        node = branch["nodes"].setdefault(day, _node(ident, day))
        node["minutes"] += minutes
        title = str(row["title_display"] or row["title"] or "")
        if title:
            node["marks"].append({"title": _short(title, 120),
                                  "what": _short(row["summary_display"] or row["summary"], MARK_CHARS),
                                  "minutes": round(minutes, 1), "starts_at": str(row["starts_at"] or ""),
                                  "ends_at": str(row["ends_at"] or "")})
        if not branch["title"]:
            branch["title"] = _short(title, 120)
        for state in _json(row["states"], []):
            node.setdefault("_states", set()).add(str(state))
    for ident, branch in branches.items():
        if not ident.startswith(MERGED):
            branch["trunk"] = max(kinds[ident].items(), key=lambda kv: kv[1])[0]
        for node in branch["nodes"].values():
            for state in node.pop("_states", set()):
                _add_activity(node, activities.get(state))
    return list(branches.values())


def _merge(trunk: str, branches: List[Dict[str, Any]], into: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """The branches given, of one trunk, as its one "smaller things" branch."""
    merged = into or {"id": MERGED + trunk, "title": "", "summary": "", "trunk": trunk, "nodes": {}, "merged": True}
    merged["count"] = int(merged.get("count") or 0) + len(branches)          # the lines merged in it
    names = list(merged.get("names") or [])
    for branch in branches:
        if branch.get("title") and branch["title"] not in names:
            names.append(branch["title"])
        for day, node in branch["nodes"].items():
            mine = merged["nodes"].setdefault(day, _node(merged["id"], day))
            mine["minutes"] += node["minutes"]
            mine["activities"] += node["activities"]
            mine["with_agent"] += node["with_agent"]
            for mark in node["marks"]:
                mine["marks"].append({**mark, "of": branch.get("title") or ""})
            mine.setdefault("of", [])
            if branch.get("title") and branch["title"] not in mine["of"]:
                mine["of"].append(branch["title"])
            mine.setdefault("_from", []).append(branch["id"])
    merged["names"] = names[:12]
    return merged


def _capped(branches: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, str]]:
    """AT MOST MOST_BRANCHES OF THEIR OWN AND MOST_NODES IN ALL: the smallest, and any under SMALL_MINUTES, merged into
    their trunk's "smaller things". Also: which branch each merged one went into."""
    total = lambda b: sum(n["minutes"] for n in b["nodes"].values())                 # noqa: E731
    own = sorted((b for b in branches if not b.get("merged")), key=lambda b: (-total(b), b["id"]))
    merged = {b["trunk"]: b for b in branches if b.get("merged")}
    keep = [b for b in own if total(b) >= SMALL_MINUTES][:MOST_BRANCHES]
    while keep and sum(len(b["nodes"]) for b in keep) + sum(len(b["nodes"]) for b in merged.values()) > MOST_NODES:
        keep.pop()
    kept = {b["id"] for b in keep}
    went: Dict[str, str] = {}
    for trunk in TRUNKS:
        small = [b for b in own if b["id"] not in kept and b["trunk"] == trunk]
        if small:
            merged[trunk] = _merge(trunk, small, merged.get(trunk))
            for b in small:
                went[b["id"]] = merged[trunk]["id"]
    out = keep + [merged[t] for t in TRUNKS if t in merged]
    # The merged ones capped too: past MOST_NODES in all, their smallest days let go.
    over = sum(len(b["nodes"]) for b in out) - MOST_NODES
    if over > 0:
        for branch in reversed(out):
            if over <= 0 or not branch.get("merged"):
                continue
            days = sorted(branch["nodes"], key=lambda d: branch["nodes"][d]["minutes"])[:over]
            for day in days:
                branch["nodes"].pop(day, None)
            over -= len(days)
    return out, went


# -- keepsakes ---------------------------------------------------------------------------------------------------------------
def _library(folder: Optional[Path]) -> Dict[str, Dict[str, Any]]:
    """Play's keepsakes, of the world standing now (playkeepsakes.of_world) - all of them with no world. Read only."""
    if folder is None:
        return {}
    from . import playkeepsakes
    library = playkeepsakes.load_library(Path(folder))
    world = _json(_read_text(Path(folder) / "world.json"), {})
    if world:
        library = playkeepsakes.of_world(library, world)
    return {str(k): v for k, v in (library.get("keepsakes") or {}).items() if isinstance(v, dict)}


def _hang(keepsakes: Dict[str, Dict[str, Any]], branches: List[Dict[str, Any]], went: Dict[str, str],
          folder: Optional[Path], first: date, last: date) -> Tuple[List[Dict[str, Any]], int]:
    """EACH KEEPSAKE ON THE NODE OF ITS MOMENT: its branch (moment.task, or the "smaller things" it was merged into) on
    its day, else that branch's nearest day. Also how many have a moment in the window and no branch drawn."""
    by_id = {b["id"]: b for b in branches}
    out, off = [], 0
    for kid, one in sorted(keepsakes.items(), key=lambda kv: (str((kv[1].get("moment") or {}).get("when") or ""), kv[0])):
        moment = one.get("moment") if isinstance(one.get("moment"), dict) else {}
        day = _day_of(moment.get("when"))
        if day is None or not (first <= day <= last):
            continue
        task = str(moment.get("task") or "")
        branch = by_id.get(task) or by_id.get(went.get(task, ""))
        if branch is None or not branch["nodes"]:
            off += 1
            continue
        on = min(branch["nodes"], key=lambda d: (abs((d - day).days), d))
        node = branch["nodes"][on]
        painting = re.sub(r"[^A-Za-z0-9_-]", "", str(one.get("painting") or ""))
        has_picture = bool(painting and folder is not None and (Path(folder) / "pictures" / f"{painting}.jpg").is_file())
        large = str(one.get("size") or "") == "large"
        card = {"id": kid, "node": node["id"], "branch": branch["id"], "size": "large" if large else "small",
                "name": _short(one.get("name"), 80), "what": _short(one.get("what"), 300),
                "when": day.isoformat(), "moment": _short(one.get("moment_line") or moment.get("what"), 300),
                "project": _short(moment.get("project"), 120), "idea": _short(one.get("idea"), 700),
                "why": _short(one.get("why"), 400), "painting_title": _short(one.get("painting_title"), 80),
                "picture_url": f"/api/play/picture?id={painting}" if has_picture else "",
                "painting": bool(one.get("painting_svg"))}
        node.setdefault("keepsakes", []).append(kid)
        out.append(card)
    return out, off


def painting_of(folder: Optional[Path], kid: Any) -> str:
    """A keepsake's painting as its SVG (its card shows it as Play's card does - in an <img>, nothing of it runs)."""
    if folder is None:
        return ""
    from . import playkeepsakes
    one = (playkeepsakes.load_library(Path(folder)).get("keepsakes") or {}).get(str(kid or ""))
    svg = str((one or {}).get("painting_svg") or "")
    return svg if svg.lstrip().startswith("<svg") else ""


# -- the whole ---------------------------------------------------------------------------------------------------------------
def path(db: Any, folder: Optional[Path] = None, weeks: Any = WEEKS, now: Optional[datetime] = None,
         language: str = "") -> Dict[str, Any]:
    """THE ACTIVITY PATH OF THE LAST `weeks` WEEKS: its trunks, branches (each with its nodes, by day) and keepsakes.
    `folder` is Play's (playworld/) - its day threads, its keepsakes and their pictures; `language` the one shown
    (Play's words put into it where it has). Read only."""
    first, last, weeks = window(now, weeks)
    folder = Path(folder) if folder is not None else None
    activities = _activities(db, first, last)
    digest = _json(_read_text(folder / "digest.json"), {}) if folder is not None else {}
    branches, read = _play_branches(digest, first, last, activities, _play_words_shown(folder, language)) if digest else ([], [])
    source = "play" if read else ""
    if not read:
        branches = _heartbeat_branches(db, first, last, activities)
        source = "heartbeat" if branches else ""
    branches, went = _capped(branches)
    for branch in branches:
        for node in branch["nodes"].values():
            node["lit"] = node["with_agent"] > 0
    keepsakes, off = _hang(_library(folder), branches, went, folder, first, last)
    out_branches = []
    for branch in branches:
        nodes = []
        for day in sorted(branch["nodes"]):
            node = branch["nodes"][day]
            node.pop("_from", None)
            node["minutes"] = round(node["minutes"], 1)
            node["marks"] = node["marks"][:MOST_MARKS]
            nodes.append(node)
        if not nodes:
            continue
        out_branches.append({
            "id": branch["id"], "trunk": branch["trunk"], "title": branch.get("title") or "",
            "summary": branch.get("summary") or "", "merged": bool(branch.get("merged")),
            **({"count": branch.get("count", 0), "names": branch.get("names", [])} if branch.get("merged") else {}),
            "first": nodes[0]["day"], "last": nodes[-1]["day"],
            "minutes": round(sum(n["minutes"] for n in nodes), 1), "days": len(nodes),
            "lit": sum(1 for n in nodes if n["lit"]), "nodes": nodes})
    trunks = []
    for trunk in TRUNKS:
        mine = [b for b in out_branches if b["trunk"] == trunk]
        if mine:
            trunks.append({"id": trunk, "minutes": round(sum(b["minutes"] for b in mine), 1), "branches": len(mine),
                           "lit": sum(b["lit"] for b in mine)})
    lit_days = {n["day"] for b in out_branches for n in b["nodes"] if n["lit"]}
    # The days Play has not read yet: from the first it read (before it, its record had not begun) to today.
    unread: List[str] = []
    if source == "play":
        begun = min((_day_of(d) for d in (digest.get("days") or {}) if _day_of(d)), default=first)
        day = max(first, begun)
        while day <= last:
            if day.isoformat() not in read:
                unread.append(day.isoformat())
            day += timedelta(days=1)
    return {"from": first.isoformat(), "to": last.isoformat(), "weeks": weeks, "source": source,
            "read": read if source == "play" else [], "unread": unread, "trunks": trunks, "branches": out_branches,
            "keepsakes": keepsakes,
            "counts": {"branches": len(out_branches), "nodes": sum(len(b["nodes"]) for b in out_branches),
                       "lit": sum(b["lit"] for b in out_branches), "lit_days": len(lit_days),
                       "keepsakes": len(keepsakes), "large": sum(1 for k in keepsakes if k["size"] == "large"),
                       "keepsakes_off_path": off, "activities": len(activities),
                       "with_agent": sum(1 for a in activities.values() if a["with_agent"])}}


__all__ = ["path", "painting_of", "window", "WEEKS", "MOST_WEEKS", "MOST_BRANCHES", "MOST_NODES", "SMALL_MINUTES",
           "MERGED", "TRUNKS"]
