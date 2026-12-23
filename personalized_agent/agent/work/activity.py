"""THE WORK PANEL'S ACTIVITY (the user, 2026-11-26: "每个work 不管当前是什么情况，遇到用户一定要参与的时候（比如做完了给用户汇报，
需要用户review, 需要用户resume), 都要交给notification model, notification model可以做一个决策（要不要单独说还是放到report),
然后每次这个决策被trigger的时候把activity要放到work panel里，work panel只有用户explicitly 移除才移除").

Every time a work needs the user - its result to look at, a question to answer, a run to Resume - the notification model
decides how they are told (now, or in the next report); and each such decision is ONE ACTIVITY here: which work, what
it needs, what the notification model said and how it was told. A work's question (app.ask_from_work) is one too, told
as its own card. The Work panel lists them, newest first - and an activity leaves it ONLY when the user removes it
(`remove`): never by age, never because it was told or answered.

Kept in <data>/work_activity.json - the application's own records.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

log = logging.getLogger(__name__)

FILE = "work_activity.json"
#: THE TRASH (the user, 2026-11-26: "work 要有一个垃圾箱，清掉的东西保存3天，这样可以误删了resume"): what the user removed,
#: kept so many days to be put back, then gone.
TRASH_DAYS = 3
#: What a work needs of the user, as the panel names it - and, as its work changes (`ChatWork.refresh`), where it
#: stands now: going again, closed, answered, or taken by the user (accepted, done by them).
NEEDS = ("done", "answer", "review", "resume", "stopped", "others", "running", "closed", "answered", "accepted",
         "unanswered", "declined", "expired")
#: The needs that wait for the user - each card of them has its buttons (`ChatWork.actions_of`).
FOR_THE_USER = ("answer", "review", "resume")
#: How it was told, from the notification model's decision and what came of it.
TOLD_NOW, TOLD_REPORT, TOLD_MERGED, TOLD_CARD, TOLD_NOT = "now", "report", "merged", "card", "not told"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clip(text: Any, most: int) -> str:
    said = " ".join(str(text or "").split())
    return said if len(said) <= most else said[:most - 1] + "…"


def needs_of(status: str, left: Any = None) -> str:
    """WHAT THE WORK NEEDS OF THE USER, from its report's status: its result to look at ("done"), an answer, a review,
    a Resume, or to know it stopped."""
    said = str(status or "").lower()
    if "waiting on others" in said:
        return "others"
    if "resume" in said or "interrupted" in said or "cut off" in said:
        return "resume"
    if "answer" in said or "waiting for you" in said or "question" in said:
        return "answer"
    if "review" in said or "check" in said or "draft ready" in said or "needs the user" in said:
        return "review"
    if "stopped" in said or "not done" in said or "failed" in said or "skipped" in said:
        return "stopped"
    return "done"


def told_of(decision: str, said: Dict[str, Any]) -> str:
    """HOW IT WAS TOLD: now (its own card), in the next report, merged with an earlier one, or not told (and why)."""
    how = str((said or {}).get("how") or "")
    if how in ("not needed", "duplicate", "off", "dropped"):
        return TOLD_NOT
    if how == "follow_up" or decision in ("merge_notice", "merge_reminder"):
        return TOLD_MERGED
    if decision == "report" or how == "kept for the report":
        return TOLD_REPORT
    return TOLD_NOW


class WorkActivity:
    """The activities, kept; listed, removed, seen."""

    def __init__(self, folder: Any, clock: Optional[Callable[[], datetime]] = None) -> None:
        self.path = Path(folder) / FILE
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._lock = threading.Lock()

    # -- the file ----------------------------------------------------------------------------------------------------
    def _read(self) -> List[Dict[str, Any]]:
        try:
            said = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [one for one in said if isinstance(one, dict)] if isinstance(said, list) else []

    def _trash_from(self) -> str:
        return (self.clock() - timedelta(days=TRASH_DAYS)).isoformat()

    def _write(self, rows: List[Dict[str, Any]]) -> None:
        # Out of the trash after TRASH_DAYS: gone.
        oldest = self._trash_from()
        rows = [one for one in rows if not one.get("removed_at") or str(one["removed_at"]) >= oldest]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        part = self.path.with_suffix(".part")
        part.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(part, self.path)

    # -- what comes in -----------------------------------------------------------------------------------------------
    def add(self, record: Dict[str, Any], at: str = "", seen: bool = False) -> Dict[str, Any]:
        """ONE ACTIVITY: {"work": its title, "project", "needs", "told", "title"/"say" (the card's words), "why",
        "run", "chat_work", "session", "report_at", "question"...} - kept as given, with its id and time (`at`: one of
        before, at its own; `seen`: not counted as new)."""
        row = {key: value for key, value in dict(record).items() if value not in (None, "", [], {})}
        row.update(id="wa_" + uuid.uuid4().hex[:12], at=at or self.clock().isoformat(), seen=bool(seen), removed_at="")
        with self._lock:
            rows = self._read()
            rows.append(row)
            self._write(rows)
        return row

    def decided(self, entry: Dict[str, Any], decided: Dict[str, Any], said: Dict[str, Any],
                report_at: Optional[datetime] = None, at: str = "", seen: bool = False) -> Optional[Dict[str, Any]]:
        """THE NOTIFICATION MODEL DECIDED ABOUT A WORK'S ENTRY (agent/notify_model/service.py `_run`): its activity."""
        decision = str((decided or {}).get("decision") or "")
        told = told_of(decision, said)
        # A WORK'S QUESTION HAS ITS CARD ALREADY (app.ask_from_work; the user, 2026-12-23: "为什么这里跳出来2个" - "好"):
        # the decision told on that card - how and when it was told, the notification model's words - not a second card.
        # Its title stays the question's, the words it is answered by.
        question = str(entry.get("question") or "")
        if question:
            with self._lock:
                had = next((one for one in reversed(self._read())
                            if one.get("question") == question and not one.get("removed_at")), None)
            if had is not None:
                return self.update(str(had["id"]), entry=str(entry.get("id") or ""), decision=decision, told=told,
                                   say=str((decided or {}).get("say") or "")[:1500],
                                   not_told_why=_clip((said or {}).get("why"), 300) if told == TOLD_NOT else "",
                                   notification=str((said or {}).get("notification") or ""),
                                   report_at=report_at.isoformat() if told == TOLD_REPORT and report_at is not None
                                   else "")
        chat_work = entry.get("chat_work") if isinstance(entry.get("chat_work"), dict) else {}
        return self.add({
            "work": _clip(entry.get("work_title") or entry.get("project_title") or entry.get("title"), 200),
            "project": str(entry.get("project") or ""), "project_title": _clip(entry.get("project_title"), 200),
            "source": str(entry.get("from") or ""), "entry": str(entry.get("id") or ""),
            "needs": needs_of(str(entry.get("status") or ""), entry.get("left")),
            "status": _clip(entry.get("status"), 200), "decision": decision, "told": told,
            "title": _clip((decided or {}).get("title") or entry.get("title"), 200),
            "say": str((decided or {}).get("say") or "")[:1500], "why": _clip((decided or {}).get("why"), 400),
            "not_told_why": _clip((said or {}).get("why"), 300) if told == TOLD_NOT else "",
            "notification": str((said or {}).get("notification") or ""),
            "report_at": report_at.isoformat() if told == TOLD_REPORT and report_at is not None else "",
            "run": str(entry.get("run") or ""), "made": [_clip(one.get("title"), 160) for one in entry.get("made") or []
                                                         if isinstance(one, dict) and one.get("title")][:8],
            "chat_work": str(chat_work.get("id") or ""), "routine": str(entry.get("routine") or "")}, at=at, seen=seen)

    def update(self, ident: str, why: str = "", **fields: Any) -> Optional[Dict[str, Any]]:
        """AN ACTIVITY AS ITS WORK CHANGED, or as the user pressed (the user, 2026-11-26: "你这件事情变了之后你应该去更新卡片
        状态") - its fields changed, each change of what it needs kept with its time and why."""
        with self._lock:
            rows = self._read()
            row = next((one for one in rows if one.get("id") == ident), None)
            if row is None:
                return None
            if fields.get("needs") and fields["needs"] != row.get("needs"):
                row.setdefault("changes", []).append({"at": self.clock().isoformat(), "from": row.get("needs") or "",
                                                      "to": fields["needs"], "why": _clip(why, 300)})
                row["changes"] = row["changes"][-20:]
            row.update(fields)
            self._write(rows)
            return dict(row)

    def get(self, ident: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return next((dict(one) for one in self._read() if one.get("id") == ident), None)

    # -- what the panel reads ----------------------------------------------------------------------------------------
    def listed(self) -> List[Dict[str, Any]]:
        """Every activity not removed, the newest first."""
        with self._lock:
            rows = self._read()
        # The newest first - at the same moment, the later written.
        kept = [(n, one) for n, one in enumerate(rows) if not one.get("removed_at")]
        return [one for _n, one in sorted(kept, key=lambda pair: (str(pair[1].get("at")), pair[0]), reverse=True)]

    def latest_of_chat_work(self) -> Dict[str, Dict[str, Any]]:
        """Each work started from the chat: its newest activity not removed."""
        out: Dict[str, Dict[str, Any]] = {}
        for one in self.listed():
            if one.get("chat_work") and one["chat_work"] not in out:
                out[one["chat_work"]] = one
        return out

    def remove(self, ident: str) -> bool:
        """THE USER REMOVED IT - the one way an activity leaves the panel. A routine's card goes whole: every result
        of that routine with it, at the one moment (put back together, `restore`)."""
        with self._lock:
            rows = self._read()
            found = next((one for one in rows if one.get("id") == ident and not one.get("removed_at")), None)
            if found is None:
                return False
            at = self.clock().isoformat()
            for one in rows:
                if one is found or (found.get("routine") and one.get("routine") == found["routine"]
                                    and not one.get("removed_at")):
                    one["removed_at"] = at
            self._write(rows)
        return True

    def trash(self) -> List[Dict[str, Any]]:
        """WHAT THE USER REMOVED IN THE LAST TRASH_DAYS, the newest removed first - each can be put back."""
        oldest = self._trash_from()
        with self._lock:
            rows = self._read()
        return sorted([one for one in rows if one.get("removed_at") and str(one["removed_at"]) >= oldest],
                      key=lambda one: str(one.get("removed_at")), reverse=True)

    def restore(self, ident: str) -> bool:
        """PUT BACK FROM THE TRASH - in the panel again, as it was."""
        oldest = self._trash_from()
        with self._lock:
            rows = self._read()
            found = next((one for one in rows if one.get("id") == ident and one.get("removed_at")
                          and str(one["removed_at"]) >= oldest), None)
            if found is None:
                return False
            for one in rows:                             # a routine's card back whole
                if one is not found and found.get("routine") and one.get("routine") == found["routine"] \
                        and one.get("removed_at") == found["removed_at"]:
                    one["removed_at"] = ""
            found["removed_at"] = ""
            self._write(rows)
        return True

    def unseen(self) -> int:
        return sum(1 for one in self.listed() if not one.get("seen"))

    def seen_all(self) -> int:
        """The Work tab opened: every activity seen - its count goes. How many were new."""
        with self._lock:
            rows = self._read()
            new = [one for one in rows if not one.get("seen") and not one.get("removed_at")]
            for one in new:
                one["seen"] = True
            if new:
                self._write(rows)
        return len(new)


#: WHAT THE WORK DID SINCE THE APPLICATION BECAME v4-LIGHT, BROUGHT INTO THE WORK PANEL ONCE (the user, 2026-11-26: "你帮我把
#: 那个之前几个task，什么mcp registry, recommendation letter都调出来在work上（就是我改版为light后本来应该显示在work上的都调出
#: 来，这个算是migration 代码的一部分)"): done once (this internal setting), from the moment v4-light brought the projects in
#: (agent/things/migrate.py IMPORTED); with no such moment, the last BACKFILL_DAYS.
BACKFILLED, BACKFILL_DAYS = "work_activity_backfilled", 14


def backfill(app: Any) -> int:
    """EACH WORK RESULT THE NOTIFICATION MODEL DECIDED ABOUT SINCE v4-LIGHT, AN ACTIVITY - as it would have been had the
    Work panel kept them then (`WorkActivity.decided`): at the time it was decided, told as it was (told now, kept for
    the report and when, merged, or not told and why), seen already - not counted as new. One already there is not
    made twice. Done once. How many were made."""
    from datetime import timedelta
    config, store = getattr(app, "config", None), getattr(app, "work_activity", None)
    model = getattr(app, "notify_model", None)
    handoff = getattr(getattr(app, "work_stage", None), "handoff", None)
    if config is None or store is None or model is None or handoff is None or config.get(BACKFILLED, ""):
        return 0
    from ..notify_model.store import DECISIONS, HELD, SENT
    from ..things.migrate import IMPORTED
    began = str(config.get(IMPORTED, "") or "")
    if not re.match(r"\d{4}-\d{2}-\d{2}T", began):
        began = (datetime.now(timezone.utc) - timedelta(days=BACKFILL_DAYS)).isoformat()
    decisions: Dict[str, Dict[str, Any]] = {}
    for one in model.store.lines(DECISIONS):
        decisions[str(one.get("entry") or "")] = one          # the last for each entry
    how_by_decision: Dict[str, Dict[str, Any]] = {}
    for one in model.store.lines(SENT):
        how_by_decision.setdefault(str(one.get("decision") or ""), {"how": one.get("how"),
                                                                    "notification": one.get("notification")})
    for one in model.store.lines(HELD):
        how_by_decision.setdefault(str(one.get("decision") or ""), {"how": one.get("how"), "why": one.get("why")})
    issues = sorted(str(one.get("at") or "") for one in model.store.issues())
    have = {str(one.get("entry") or "") for one in store.listed() + store.trash()}
    made = 0
    for entry in handoff.entries(kinds=("deliverable", "not_done")):
        if str(entry.get("at") or "") < began or entry["id"] in have:
            continue
        decided = decisions.get(entry["id"])
        if decided is None:
            continue                                  # not decided yet: the notification model's next batch makes it
        view = model._from_handoff(entry)
        said = dict(how_by_decision.get(str(decided.get("id") or "")) or {})
        if not said:
            said = {"how": {"report": "kept for the report", "drop": "dropped"}.get(str(decided.get("decision")), "")}
        report_at = None
        if decided.get("decision") == "report":
            after = next((at for at in issues if at > str(decided.get("at") or "")), "")
            report_at = datetime.fromisoformat(after) if after else None
        store.decided(view, decided, said, report_at, at=str(decided.get("at") or entry.get("at") or ""), seen=True)
        made += 1
    config.set(BACKFILLED, datetime.now(timezone.utc).isoformat(), internal=True)
    log.info("the work done since v4-light brought into the Work panel: %d", made)
    return made


__all__ = ["WorkActivity", "backfill", "TRASH_DAYS", "needs_of", "told_of", "NEEDS", "TOLD_NOW", "TOLD_REPORT", "TOLD_MERGED", "TOLD_CARD",
           "TOLD_NOT"]
