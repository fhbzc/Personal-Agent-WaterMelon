"""A THING'S WORKS (the user, 2026-11-27: "我们要对work thing这个连线做更好的connection" - "work 挂 thing ... 可以的").

Every work that was for a thing, read from where each kind keeps itself - a work handed over from the chat for it
(chat_works.project, agent/work/chat_work.py) and its work sessions' runs (the Work panel's activities whose project is
the thing, agent/work/activity.py) - each with where it stands, what it made, and THE LINK THAT OPENS ITS INSTRUCTIONS
PANEL: `agent://instructions/<run>/<n>`, which the side panel draws as the Work panel's own button (notes.js linkify).
So the chat finds a thing's work, and hands the user its panel; and a work is not handed over again while one is on it.
And ANY WORK, by its run's id, for the chat's read_work_report (the user, 2026-12-15: "chat 看不到 work 做出的东西 ... 这些允许
chat查"): its report and what it made (`run_report`), and the latest works with their ids (`recent_works`).
Nothing here calls a model.
"""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)

#: How a work's instructions panel is linked to in what the chat writes (notes.js draws it as a button).
LINK = "agent://instructions/{run}/{n}"
LINK_SHAPE = re.compile(r"^agent://instructions/(run_[0-9a-f]{6,40})/(\d{1,3})$")
#: Where a work stands while it is still at it.
GOING = ("starting", "running", "waiting")
MOST = 6


def link(run: str, n: int = 0) -> str:
    return LINK.format(run=run, n=int(n or 0))


def _clip(value: Any, most: int) -> str:
    return " ".join(str(value or "").split())[:most]


def _made(app: Any, run_id: str) -> List[Dict[str, Any]]:
    """What a run handed over: each its place (n) and title."""
    try:
        run = app.work.run(run_id) or {}
    except Exception:
        return []
    items = [one for one in (run.get("plan") or {}).get("handed") or [] if isinstance(one, dict)]
    return [{"n": n, "title": _clip(one.get("title") or one.get("kind"), 160)} for n, one in enumerate(items)][:8]


def _run_state(app: Any, run_id: str) -> str:
    try:
        if app.work.run_going(run_id):
            return "running"
        return str((app.work.run(run_id) or {}).get("status") or "")
    except Exception:
        return ""


def works_of(app: Any, thing_id: str, most: int = MOST) -> List[Dict[str, Any]]:
    """EVERY WORK THAT WAS FOR THE THING, the newest first: {"kind" ("from the chat" | "its work session"), "title",
    "state", "at", "run", "made" [titles], "open" (its instructions panel's link, when it made anything)}."""
    thing_id = str(thing_id or "")
    if not thing_id:
        return []
    out: List[Dict[str, Any]] = []
    runs: set = set()
    chat = getattr(app, "chat_work", None)
    if chat is not None:
        try:
            rows = app.db.query("SELECT * FROM chat_works WHERE project = ? AND removed_at = '' "
                                "ORDER BY created_at DESC LIMIT ?", (thing_id, int(most)))
        except Exception:
            rows = []
        for row in rows:
            try:
                said = chat.state(dict(row))
            except Exception:
                log.debug("a work from the chat could not be read for its thing", exc_info=True)
                continue
            run = str(said.get("run") or "")
            # WHATEVER ITS STATE (the user, 2026-12-02: a work waiting on the user to send its draft gave no link - "C ...
            # 这个就行"): what it handed so far, its instructions panel a press away.
            made = _made(app, run) if run else []
            runs.add(run)
            out.append({"kind": "from the chat", "work": said["id"], "title": _clip(said.get("title"), 160),
                        "state": str(said.get("state") or ""), "why": _clip(said.get("why") or said.get("step"), 200),
                        "at": str(said.get("began") or ""), "run": run, "made": [one["title"] for one in made],
                        "open": link(run, made[0]["n"]) if made else ""})
    store = getattr(app, "work_activity", None)
    if store is not None:
        try:
            listed = store.listed()
        except Exception:
            listed = []
        for one in listed:
            run = str(one.get("run") or "")
            if str(one.get("project") or "") != thing_id or not run or run in runs:
                continue
            runs.add(run)
            made = _made(app, run)
            out.append({"kind": "its work session", "title": _clip(one.get("title") or one.get("work"), 160),
                        "state": _run_state(app, run), "why": _clip(one.get("why"), 200), "at": str(one.get("at") or ""),
                        "run": run, "made": [m["title"] for m in made], "open": link(run, made[0]["n"]) if made else ""})
    out.sort(key=lambda one: one["at"], reverse=True)
    return out[:most]


# -- ANY WORK, READ BY THE CHAT (the user, 2026-12-15: "chat 看不到 work 做出的东西 ... 这些允许chat查"): its report and
# what it made, by its run's id, whoever began it - the chat, the work step, the heartbeat, the user in the Work panel
# (until then read_work_report read only a work given from the chat). Read only; nothing here starts, stops or changes.

#: Of a work read: its report, so many characters; what it handed, so many, each so much of it; its instruction.
REPORT_CHARS, MADE_MOST, MADE_CHARS, ASKED_CHARS = 6000, 8, 1500, 800
#: The latest works listed, at most; the runs looked through for them.
LISTED_MOST, LISTED_LOOKED = 12, 300


def _private(where: str, config: Any = None) -> bool:
    """A deliverable in a privacy folder, or at a private page: never read for the chat, as no tool of its reads them
    (common/privacy_folders.py)."""
    from ...common.privacy_folders import address_is_private, is_private
    where = str(where or "").strip()
    if not where:
        return False
    try:
        if where.lower().startswith(("http://", "https://")):
            return bool(address_is_private(where, config))
        return bool(is_private(where, config))
    except Exception:
        return True


def _state_of(app: Any, row: Any) -> str:
    """Where a run stands, its row read already: "running" while it works this moment, else its row's status."""
    try:
        if app.work.run_going(str(row["id"])):
            return "running"
    except Exception:
        pass
    return str(row["status"] or "")


def _shown_time(value: Any) -> str:
    from ...common.times import shown
    return shown(value) if value else ""


def made_of(app: Any, run_id: str, row: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """WHAT A RUN MADE: each thing it handed (its place n, kind, title, where, its words as the checks read them, and the
    link that opens it in its instructions panel) and its files to open - none in a privacy folder or at a private
    page (said how many were left out)."""
    from ..work import handed as handing
    config = getattr(app, "config", None)
    try:
        row = row if row is not None else app.work.run(run_id)
    except Exception:
        row = None
    if not row:
        return {}
    items = [one for one in (row.get("plan") or {}).get("handed") or [] if isinstance(one, dict)]
    made, left = [], 0
    for n, one in enumerate(items):
        where = str(one.get("path") or one.get("url") or "")
        if _private(where, config):
            left += 1
            continue
        try:
            words = handing.shown(one)[:MADE_CHARS]
        except Exception:
            words = ""
        made.append({"n": n, "kind": str(one.get("kind") or ""), "title": _clip(one.get("title"), 200),
                     **({"where": where} if where else {}), **({"shown": words} if words else {}),
                     "open": link(run_id, n)})
    try:
        files = [dict(one) for one in app.work.results_of(row) if not _private(str(one.get("path") or ""), config)]
    except Exception:
        log.debug("a run's files could not be read for the chat", exc_info=True)
        files = []
    out: Dict[str, Any] = {"made": made[:MADE_MOST]}
    if len(made) > MADE_MOST:
        out["more_made"] = len(made) - MADE_MOST
    if files:
        out["files"] = files
    if left:
        out["left_out"] = f"{left} in a privacy folder or at a private page - not read"
    return out


def run_report(app: Any, run_id: str) -> Dict[str, Any]:
    """ANY WORK'S LATEST, BY ITS RUN'S ID: its name, what it was asked (the start), where it stands, when it began and
    ended, its thing, its report - its last answer once it has one, else its last report - and what it made. {} for no
    such run."""
    run_id = str(run_id or "").strip()
    work = getattr(app, "work", None)
    if not run_id or work is None:
        return {}
    try:
        row = work.run(run_id)
    except Exception:
        row = None
    if not row:
        return {}
    plan, final = row.get("plan") or {}, row.get("final") or {}
    answer = str(final.get("answer") or "") if isinstance(final, dict) else ""
    report, by = (answer, "its last answer") if answer.strip() else (str(plan.get("last_report") or ""), "its last report")
    try:
        thing = str(app.thing_of_run(run_id) or "") if hasattr(app, "thing_of_run") else ""
    except Exception:
        thing = ""
    out: Dict[str, Any] = {"work": run_id, "title": _clip(row.get("unit_name"), 200),
                           "asked": _clip(row.get("instruction"), ASKED_CHARS), "state": _state_of(app, row),
                           "began": _shown_time(row.get("started_at")), "ended": _shown_time(row.get("ended_at")),
                           **({"thing": thing} if thing else {}),
                           "report": report[:REPORT_CHARS], "by": by if report.strip() else "no report from it yet"}
    out.update(made_of(app, run_id, row))
    return {key: value for key, value in out.items() if value not in ("", None)}


def recent_works(app: Any, words: str = "", most: int = LISTED_MOST) -> List[Dict[str, Any]]:
    """THE LATEST WORKS, WHOEVER BEGAN THEM, the newest first - each its id (its run's), name, where it stands, when
    it began and its thing; `words`: only those whose name or instruction holds every one of them. None the user
    removed from the Work panel's tries."""
    wanted = [one.casefold() for one in str(words or "").split() if one.strip()]
    try:
        rows = app.db.query("SELECT id, unit_name, status, instruction, started_at, ended_at, CASE WHEN json_valid(plan) "
                            "THEN json_extract(plan, '$.hidden') END AS hidden FROM work_runs ORDER BY started_at DESC "
                            "LIMIT ?", (LISTED_LOOKED,))
    except Exception:
        log.debug("the works could not be listed for the chat", exc_info=True)
        return []
    out: List[Dict[str, Any]] = []
    for row in rows:
        hay = f"{row['unit_name'] or ''} {row['instruction'] or ''}".casefold()
        if wanted and not all(one in hay for one in wanted):
            continue
        if row["hidden"]:
            continue
        try:
            thing = str(app.thing_of_run(str(row["id"])) or "") if hasattr(app, "thing_of_run") else ""
        except Exception:
            thing = ""
        out.append({key: value for key, value in (
            ("work", str(row["id"])), ("title", _clip(row["unit_name"], 160)), ("state", _state_of(app, row)),
            ("began", _shown_time(row["started_at"])), ("ended", _shown_time(row["ended_at"])), ("thing", thing))
            if value})
        if len(out) >= max(1, int(most)):
            break
    return out


def going_on(app: Any, thing_id: str) -> Optional[Dict[str, Any]]:
    """A WORK STILL AT IT FOR THE THING - none is handed over again meanwhile (the chat's assign_work, the work stage)."""
    for one in works_of(app, thing_id):
        if one["state"] in GOING:
            return one
    return None


__all__ = ["LINK", "LINK_SHAPE", "GOING", "link", "works_of", "going_on", "made_of", "run_report", "recent_works"]
