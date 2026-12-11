"""A THING'S WORKS (the user, 2026-11-27: "我们要对work thing这个连线做更好的connection" - "work 挂 thing ... 可以的").

Every work that was for a thing, read from where each kind keeps itself - a work handed over from the chat for it
(chat_works.project, agent/work/chat_work.py) and its work sessions' runs (the Work panel's activities whose project is
the thing, agent/work/activity.py) - each with where it stands, what it made, and THE LINK THAT OPENS ITS INSTRUCTIONS
PANEL: `agent://instructions/<run>/<n>`, which the side panel draws as the Work panel's own button (notes.js linkify).
So the chat finds a thing's work, and hands the user its panel; and a work is not handed over again while one is on it.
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


def going_on(app: Any, thing_id: str) -> Optional[Dict[str, Any]]:
    """A WORK STILL AT IT FOR THE THING - none is handed over again meanwhile (the chat's assign_work, the work stage)."""
    for one in works_of(app, thing_id):
        if one["state"] in GOING:
            return one
    return None


__all__ = ["LINK", "LINK_SHAPE", "GOING", "link", "works_of", "going_on"]
