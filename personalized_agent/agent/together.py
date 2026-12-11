"""THE OVERVIEW PAGE (the user, 2026-12-03: "你做一个新的overview panel( 在那个打开的main panel里)。 里面是avatar的形象，
然后有使用时长，和avatar的互动次数，等等"): the avatar as it is drawn, how long it has been with the user, how often they
have talked with it, and what it has done for them - each counted from what is kept already, nothing new recorded.

  * together: since the first thing kept (a chat message, a notification, a stretch of time at the computer), and
    on how many days the user was at the computer with it running;
  * time: the stretches of time at the computer it watched (activity_windows - 15 minutes each while it runs),
    only while the user was there - an away stretch not counted, of the others their idle share left out: today, the last 7 days, all of it, and the last 30 days day by day;
  * talked: the messages the user wrote it, the conversations, what they answered it - an approval or a question
    held for them, a request to act;
  * for you: the works it finished, the things it saw through, the notifications it sent;
  * with the agent (the user, 2026-12-03: "这个要画整个电脑上的操作和有personal agent参与的操作，然后有个agent involvement
    rate的计算"): of each quarter hour at the computer, whether the agent took part - the user wrote to it or answered
    it, or it worked for them (`_involved`) - and the share over the last 30 days, and each day's; WEIGHED with the
    user's activities it took part in and the matters it took on and saw done ("最终参与率是时间/activity等等的一系列
    加权": `WEIGHTS`), with the events, matters and tasks it took part in counted.

Read only; a table not there (a new data folder) counts nothing. Times by the computer's own day.
"""

from __future__ import annotations

import base64
import logging
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

log = logging.getLogger(__name__)

#: How many days the day-by-day time goes back.
DAYS_SHOWN = 30
#: The most frames of a state sent to be played.
MOST_FRAMES = 12
#: What the user answered the agent with: an approval or question held for them (agent/approvals.py) - by them,
#: not passed by time or done by the agent - and a request to act (agent/action_requests).
ANSWERED_HELD = ("approved", "declined", "done_already")
ANSWERED_ACTIONS = ("approved", "declined", "used")
#: A stretch of time the user was away from the computer (heartbeat/: activity_windows.main).
AWAY = "away"
#: The longest a work's run counts as the agent working, in hours: a run left open is not stretched over days.
MOST_RUN_HOURS = 6
#: THE AGENT'S PART, WEIGHED (the user, 2026-12-03: "最终参与率是时间/activity等等的一系列加权" - these three and these
#: weights "可以的"): the time at the computer, the user's activities on it, the matters seen in them.
WEIGHTS = {"time": 0.4, "activities": 0.3, "matters": 0.3}
#: A quarter hour the user talked with it or answered it counts whole; one it only worked in the background, this much.
WORKING_ONLY = 0.5
#: The longest an activity counts for, in hours, when it is looked at for the agent's part.
MOST_ACTIVITY_HOURS = 6
#: What the state step keeps of what the user does (`states.source`).
ACTIVITY_SOURCE = "agent"


def _one(db: Any, sql: str, args: tuple = ()) -> Any:
    try:
        rows = db.query(sql, args)
    except Exception:
        log.debug("the overview could not read: %s", sql.split(" FROM ")[-1][:60], exc_info=True)
        return None
    if not rows:
        return None
    row = rows[0]
    try:
        return row[0]
    except (KeyError, IndexError, TypeError):
        return next(iter(dict(row).values()), None)


def _rows(db: Any, sql: str, args: tuple = ()) -> List[Any]:
    try:
        return list(db.query(sql, args) or [])
    except Exception:
        log.debug("the overview could not read: %s", sql.split(" FROM ")[-1][:60], exc_info=True)
        return []


def _day_of(text: Any) -> Optional[date]:
    """The computer's own day of a kept moment."""
    raw = str(text or "").strip()
    if not raw:
        return None
    try:
        moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        try:
            return date.fromisoformat(raw[:10])
        except ValueError:
            return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone().date()


def _frames(characters: Any, name: str, state: str) -> List[str]:
    """A state's frames as pictures the page can show."""
    try:
        package = characters.get(name) or {}
    except Exception:
        return []
    out = []
    for path in list((package.get("frames") or {}).get(state) or [])[:MOST_FRAMES]:
        try:
            out.append("data:image/png;base64," + base64.b64encode(Path(path).read_bytes()).decode("ascii"))
        except OSError:
            continue
    return out


def avatar(characters: Any, config: Any, name_of: Optional[Callable[[], str]] = None) -> Dict[str, Any]:
    """The avatar: its name and its frames, idle and talking."""
    chosen = str((config.get("character") if config is not None else "") or "watermelon")
    name = ""
    if callable(name_of):
        try:
            name = str(name_of() or "")
        except Exception:
            name = ""
    return {"character": chosen, "name": name or chosen,
            "idle": _frames(characters, chosen, "idle"), "talking": _frames(characters, chosen, "talking")}


def _slot(text: Any) -> Optional[datetime]:
    """The quarter hour a kept moment falls in, in UTC - as activity_windows are kept."""
    raw = str(text or "").strip()
    if not raw:
        return None
    try:
        moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    moment = moment.astimezone(timezone.utc)
    return moment.replace(minute=moment.minute // 15 * 15, second=0, microsecond=0)


def _involved(db: Any) -> tuple:
    """THE QUARTER HOURS THE AGENT TOOK PART IN: (talking, working) - sets of `_slot`s.

      * talking: the user wrote to it (a chat message), or answered it (an approval or a question held for them, a
        request to act);
      * working: a work of its ran (from its start to its end - at most MOST_RUN_HOURS, a run left open not
        stretched over days), or it did something on the computer (agent.* in raw_events, kept a few weeks).
    """
    talking, working = set(), set()
    for row in _rows(db, "SELECT created_at FROM messages WHERE role = 'user'"):
        talking.add(_slot(row["created_at"]))
    marks = ",".join("?" * len(ANSWERED_HELD))
    for row in _rows(db, f"SELECT decided_at FROM approvals_held WHERE status IN ({marks})", ANSWERED_HELD):
        talking.add(_slot(row["decided_at"]))
    for row in _rows(db, "SELECT answered_at FROM action_requests WHERE answered_at IS NOT NULL"):
        talking.add(_slot(row["answered_at"]))
    for row in _rows(db, "SELECT started_at, ended_at, updated_at FROM work_runs"):
        begun = _slot(row["started_at"])
        ended = _slot(row["ended_at"] or row["updated_at"]) or begun
        if begun is None:
            continue
        ended = min(max(ended, begun), begun + timedelta(hours=MOST_RUN_HOURS))
        at = begun
        while at <= ended:
            working.add(at)
            at += timedelta(minutes=15)
    for row in _rows(db, "SELECT timestamp FROM raw_events WHERE event_type LIKE 'agent.%'"):
        working.add(_slot(row["timestamp"]))
    talking.discard(None)
    working.discard(None)
    return talking, working


def _slots_of(start: Any, end: Any, most_hours: int) -> List[datetime]:
    """The quarter hours from `start` to `end` - at most `most_hours` of them."""
    begun = _slot(start)
    if begun is None:
        return []
    ended = _slot(end) or begun
    ended = min(max(ended, begun), begun + timedelta(hours=most_hours))
    out, at = [], begun
    while at <= ended:
        out.append(at)
        at += timedelta(minutes=15)
    return out


def _share(part: Any, whole: Any) -> Optional[float]:
    return round(float(part) / float(whole), 3) if whole else None


def _weighed(parts: Dict[str, Optional[float]]) -> Optional[float]:
    """The weighted share of the parts there are (`WEIGHTS`) - a part with nothing to count left out, the others'
    weights taken as the whole."""
    there = {name: share for name, share in parts.items() if share is not None}
    weight = sum(WEIGHTS[name] for name in there)
    return round(sum(WEIGHTS[name] * share for name, share in there.items()) / weight, 3) if weight else None


def _activities(db: Any, talking: set, working: set, days: set) -> Dict[date, Dict[str, int]]:
    """THE USER'S ACTIVITIES ON THE COMPUTER (the state step's, `states`), BY DAY: how many, and how many the agent took
    part in: a matter seen in it became one of its things or went into its report, or the user talked with it or
    answered it while it went on - its work in the background alone not counted (the time counts that)."""
    taken = {str(row["state_id"]) for row in _rows(
        db, "SELECT DISTINCT state_id FROM state_items WHERE thing_id IS NOT NULL AND thing_id != ''")}
    taken |= {str(row["state_id"]) for row in _rows(db, "SELECT DISTINCT state_id FROM event_activity")}
    by_day: Dict[date, Dict[str, int]] = {}
    for row in _rows(db, "SELECT id, starts_at, ends_at FROM states WHERE source = ?", (ACTIVITY_SOURCE,)):
        day = _day_of(row["starts_at"])
        if day not in days:
            continue
        one = by_day.setdefault(day, {"count": 0, "with_agent": 0})
        one["count"] += 1
        if str(row["id"]) in taken or any(at in talking for at in _slots_of(row["starts_at"], row["ends_at"], MOST_ACTIVITY_HOURS)):
            one["with_agent"] += 1
    return by_day


def _matters(db: Any, days: set) -> Dict[date, Dict[str, int]]:
    """THE MATTERS SEEN IN WHAT THE USER DID (`state_items` - a deadline, a request, a promise...), BY DAY: how many, how
    many the agent took on (one of its things), and of those taken on and over, how many done with its help."""
    status = {str(row["id"]): str(row["status"] or "") for row in _rows(db, "SELECT id, status FROM things")}
    by_day: Dict[date, Dict[str, int]] = {}
    for row in _rows(db, "SELECT seen_at, created_at, thing_id FROM state_items"):
        day = _day_of(row["seen_at"] or row["created_at"])
        if day not in days:
            continue
        one = by_day.setdefault(day, {"noticed": 0, "taken_up": 0, "done": 0, "ended": 0})
        one["noticed"] += 1
        thing = str(row["thing_id"] or "")
        if not thing:
            continue
        one["taken_up"] += 1
        if status.get(thing) in ("done", "closed"):
            one["ended"] += 1
            one["done"] += status.get(thing) == "done"
    return by_day


def _matters_share(one: Dict[str, int]) -> Optional[float]:
    """Of the matters seen, the share taken on - and of those over, the share done with its help: the two halves."""
    halves = [share for share in (_share(one.get("taken_up", 0), one.get("noticed", 0)),
                                  _share(one.get("done", 0), one.get("ended", 0))) if share is not None]
    return round(sum(halves) / len(halves), 3) if halves else None


def counts(db: Any, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Everything counted (the module's doc)."""
    today = (now or datetime.now(timezone.utc)).astimezone().date()
    # -- time at the computer, by the computer's own day -------------------------------------------------------
    by_day: Dict[date, Any] = {}
    slots: Dict[datetime, Any] = {}                      # each stretch: (its day, the minutes the user was there)
    # ONLY WHILE THE USER WAS THERE: a stretch they were away not counted, and of the rest its idle share left out.
    for row in _rows(db, "SELECT start_at, minutes, idle_share, main FROM activity_windows"):
        day = _day_of(row["start_at"])
        if day is None or str(row["main"] or "") == AWAY:
            continue
        try:
            idle = min(1.0, max(0.0, float(row["idle_share"] or 0.0)))
        except (TypeError, ValueError):
            idle = 0.0
        there = float(row["minutes"] or 0) * (1.0 - idle)
        by_day[day] = by_day.get(day, 0.0) + there
        at = _slot(row["start_at"])
        if at is not None:
            slots[at] = (day, there)
    by_day = {day: int(round(minutes)) for day, minutes in by_day.items() if minutes >= 0.5}
    week_from = today - timedelta(days=6)
    # -- with the agent: the stretches it took part in (`_involved`) ---------------------------------------------
    talking, working = _involved(db)
    with_day: Dict[date, Any] = {}
    for at, (day, there) in slots.items():
        took = with_day.setdefault(day, {"with_agent": 0.0, "talking": 0.0, "working": 0.0, "weighed": 0.0})
        if at in talking or at in working:
            took["with_agent"] += there
        if at in talking:
            took["talking"] += there
        if at in working:
            took["working"] += there
        # TALKED WITH IT, WHOLE; ONLY ITS WORK IN THE BACKGROUND, WORKING_ONLY of it.
        took["weighed"] += there * (1.0 if at in talking else WORKING_ONLY if at in working else 0.0)
    shown_days = {today - timedelta(days=back) for back in range(DAYS_SHOWN)}
    acts = _activities(db, talking, working, shown_days)
    seen = _matters(db, shown_days)
    daily = []
    for back in range(DAYS_SHOWN - 1, -1, -1):
        day = today - timedelta(days=back)
        took = with_day.get(day) or {}
        minutes = by_day.get(day, 0)
        with_agent = min(minutes, int(round(took.get("with_agent", 0.0))))
        act = acts.get(day) or {"count": 0, "with_agent": 0}
        matter = seen.get(day) or {"noticed": 0, "taken_up": 0, "done": 0, "ended": 0}
        parts = {"time": _share(min(took.get("weighed", 0.0), minutes), minutes) if minutes else None,
                 "activities": _share(act["with_agent"], act["count"]),
                 "matters": _matters_share(matter)}
        daily.append({"day": day.isoformat(), "minutes": minutes, "with_agent": with_agent,
                      "talking": min(with_agent, int(round(took.get("talking", 0.0)))),
                      "working": min(with_agent, int(round(took.get("working", 0.0)))),
                      "weighed": round(took.get("weighed", 0.0), 1),
                      "activities": act, "matters": matter, "parts": parts,
                      # THE DAY'S PART, WEIGHED - none on a day with nothing to count.
                      "rate": _weighed(parts) if minutes or act["count"] or matter["noticed"] else None})
    shown = sum(one["minutes"] for one in daily)
    shown_with = sum(one["with_agent"] for one in daily)
    acts_all = {"count": sum(one["count"] for one in acts.values()),
                "with_agent": sum(one["with_agent"] for one in acts.values())}
    seen_all = {key: sum(one[key] for one in seen.values()) for key in ("noticed", "taken_up", "done", "ended")}
    parts_all = {"time": _share(min(sum(one["weighed"] for one in daily), shown), shown),
                 "activities": _share(acts_all["with_agent"], acts_all["count"]),
                 "matters": _matters_share(seen_all)}
    month_from = (datetime.now(timezone.utc) if now is None else now.astimezone(timezone.utc)) - timedelta(days=DAYS_SHOWN)
    events = sum(1 for row in _rows(db, "SELECT timing, created_at, updated_at FROM things WHERE timing LIKE '%starts%'")
                 if str(row["updated_at"] or row["created_at"] or "") >= month_from.isoformat())
    works_done = int(_one(db, "SELECT COUNT(*) FROM work_runs WHERE status = 'done' AND COALESCE(ended_at, updated_at) "
                              ">= ? AND unit_id NOT LIKE 'dbg%'", (month_from.isoformat(),)) or 0)
    things_done = int(_one(db, "SELECT COUNT(*) FROM things WHERE status = 'done' AND COALESCE(closed_at, updated_at) "
                               ">= ?", (month_from.isoformat(),)) or 0)
    things_taken = int(_one(db, "SELECT COUNT(*) FROM things WHERE created_at >= ?", (month_from.isoformat(),)) or 0)
    # -- since when ----------------------------------------------------------------------------------------------
    firsts = [_day_of(_one(db, "SELECT MIN(created_at) FROM messages")),
              _day_of(_one(db, "SELECT MIN(created_at) FROM notifications")),
              min(by_day) if by_day else None]
    since = min((one for one in firsts if one is not None), default=today)
    # -- talked ------------------------------------------------------------------------------------------------
    marks = ",".join("?" * len(ANSWERED_HELD))
    answered = int(_one(db, f"SELECT COUNT(*) FROM approvals_held WHERE status IN ({marks})", ANSWERED_HELD) or 0)
    marks = ",".join("?" * len(ANSWERED_ACTIONS))
    answered += int(_one(db, f"SELECT COUNT(*) FROM action_requests WHERE status IN ({marks})",
                         ANSWERED_ACTIONS) or 0)
    messages_today = sum(1 for row in _rows(db, "SELECT created_at FROM messages WHERE role = 'user' "
                                                "AND created_at >= ?",
                                            ((datetime.now(timezone.utc) - timedelta(days=2)).isoformat(),))
                         if _day_of(row["created_at"]) == today)
    return {
        "together": {"since": since.isoformat(), "days": (today - since).days + 1,
                     "days_at_computer": len(by_day)},
        "time": {"today": by_day.get(today, 0),
                 "week": sum(minutes for day, minutes in by_day.items() if day >= week_from),
                 "total": sum(by_day.values()), "daily": daily,
                 # SINCE WHEN IT IS COUNTED: the first stretch at the computer kept - later than `together`'s first day
                 # when the time was kept from later on.
                 "from": min(by_day).isoformat() if by_day else ""},
        # THE AGENT'S PART, OVER THE LAST 30 DAYS (the user, 2026-12-03: "agent involvement rate ... 显示参与率是最近30天的，
        # 然后每天的ratio有longitudional的"): of the time at the computer, the share it took part in - each day's in `daily`.
        # WEIGHED (2026-12-03: "最终参与率是时间/activity等等的一系列加权"): the time (talked whole, its background work
        # WORKING_ONLY), the activities it took part in, the matters it took on and saw done - WEIGHTS; and what it
        # did, counted: the events (a thing with a time), the matters taken on, those done with its help.
        "involvement": {"rate": _weighed(parts_all), "parts": parts_all, "weights": dict(WEIGHTS),
                        "working_only": WORKING_ONLY, "activities": acts_all, "matters": seen_all,
                        "events": events, "things_taken": things_taken,
                        "done_with_help": works_done + things_done, "works_done": works_done,
                        "things_done": things_done,
                        "time_share": round(shown_with / shown, 3) if shown else None, "minutes": shown,
                        "with_agent": shown_with,
                        "talking": sum(one["talking"] for one in daily),
                        "working": sum(one["working"] for one in daily),
                        "today": daily[-1]["rate"] if daily else None},
        "talked": {"messages": int(_one(db, "SELECT COUNT(*) FROM messages WHERE role = 'user'") or 0),
                   "messages_today": messages_today,
                   "conversations": int(_one(db, "SELECT COUNT(*) FROM conversations") or 0),
                   "answered": answered},
        "for_you": {"works_done": int(_one(db, "SELECT COUNT(*) FROM work_runs WHERE status = 'done'") or 0),
                    "things_done": int(_one(db, "SELECT COUNT(*) FROM things WHERE status = 'done'") or 0),
                    "notifications": int(_one(db, "SELECT COUNT(*) FROM notifications") or 0)},
    }


def overview(db: Any, characters: Any, config: Any, name_of: Optional[Callable[[], str]] = None,
             now: Optional[datetime] = None) -> Dict[str, Any]:
    return {"avatar": avatar(characters, config, name_of), **counts(db, now)}


__all__ = ["overview", "counts", "avatar", "DAYS_SHOWN"]
