"""What the user did to their calendar and their notifications, written down.

Each time the user adds, edits, disables or deletes an event on the
calendar, or marks a notification as a bad notification, the whole of it is
kept (`calendar_actions`): the event as it was, the notification as it was
shown, what was done and when, and the user's own words. An edit is kept
both ways: the event whole before it, whole after it, and the fields that
changed from one value to the other - facts only, never what the change is
taken to mean. Each action is also kept among what the user did
(`lesson_evidence`, heartbeat/lessons/evidence.py).

Nothing is reasoned about here and no model is asked. (The lessons once drawn
from each action by a model - the running list of notification lessons, its
prompt and its worker - were deleted with the lessons engine, the user,
2026-12-21: "好的，删吧". Their tables are kept as they were.)
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from ...common.events.models import new_id, utcnow

log = logging.getLogger(__name__)


#: What the user did. Each is the user saying something about a
#: notification - that they want one, that they wanted it otherwise, that
#: they do not want this one any more, that it should never have been there,
#: or that it was a bad one.
ACTIONS = ("add", "edit", "disable", "delete", "bad_notification")


class CalendarNature:
    """The record of the user's actions on their calendar and notifications."""

    def __init__(self, db: Any, lessons: Any = None) -> None:
        self.db = db
        #: WHAT THE USER DID (heartbeat/lessons/evidence.py): every action is
        #: kept there too.
        self.lessons = lessons

    # -- what the user did ------------------------------------------------
    def record(self, action: str, task: Any = None,
               notification: Any = None, said: str = "",
               after: Any = None) -> Optional[str]:
        """Write down one action, whole. `said` is the user's own reason,
        when they gave one.

        For an edit, `task` is the event as it was BEFORE and `after` the
        event as it is now; both are kept whole, with what changed from one
        to the other."""
        if action not in ACTIONS:
            return None
        task_row = _as_dict(task)
        notice = _as_dict(notification)
        raw = {"task": task_row or None, "notification": notice or None,
               "user_said": str(said or "").strip()[:2000] or None}
        if action == "edit":
            after_row = _as_dict(after)
            raw["after"] = after_row or None
            raw["changes"] = changes_between(task_row, after_row)
        action_id = new_id("calact")
        try:
            self.db.execute(
                "INSERT INTO calendar_actions (id, acted_at, action, task_id, "
                "event) VALUES (?, ?, ?, ?, ?)",
                (action_id, utcnow().isoformat(), action,
                 str(task_row.get("id") or (notice.get("metadata") or {}).get(
                     "task_id") or ""),
                 json.dumps(raw, ensure_ascii=False, default=str)))
        except Exception:
            log.warning("a notification action could not be recorded",
                        exc_info=True)
            return None
        if self.lessons is not None:
            try:
                self.lessons.record("notifications", action_id,
                                    evidence_text(action, raw), action=action,
                                    reason=raw.get("user_said") or "",
                                    content=json.dumps(raw, ensure_ascii=False, default=str))
            except Exception:
                log.warning("the action could not be kept as what the user did", exc_info=True)
        return action_id


# -- helpers --------------------------------------------------------------
def _as_dict(value: Any) -> Dict[str, Any]:
    if value is None:
        return {}
    if hasattr(value, "to_dict"):
        value = value.to_dict()
    return dict(value) if isinstance(value, dict) else {}


def evidence_text(action: str, raw: Dict[str, Any]) -> str:
    """One action, as a piece of evidence: what the user did, and the event
    as it read - without the complete record."""
    whole = _record_text(raw)
    readable = whole.split("THE COMPLETE RECORD", 1)[0].strip()
    said = raw.get("user_said")
    return (f"The user {_verb(action)}.\n{readable}"
            + (f"\nThe user said: {said}" if said else ""))[:2000]


def _record_text(raw: Dict[str, Any]) -> str:
    """The record, readable first and then whole. An edit's is the event
    before, the event after, and what changed - side by side, so the two can
    be compared rather than one of them remembered."""
    task = raw.get("task") or {}
    notice = raw.get("notification") or {}
    lines = []
    if "after" in raw:
        changed = _change_lines(raw)
        lines += _event_lines(task, "THE EVENT BEFORE THE EDIT")
        lines += _event_lines(raw.get("after") or {}, "THE EVENT AFTER THE EDIT")
        lines += (["WHAT CHANGED"] + [f"- {line}" for line in changed]
                  + ([] if changed else ["- (nothing)"]) + [""])
    elif task:
        lines += _event_lines(task, "THE EVENT")
    if notice:
        lines += ["THE NOTIFICATION AS IT WAS SHOWN",
                  f"Title: {notice.get('title') or '(none)'}",
                  f"Message: {notice.get('message') or '(none)'}",
                  f"Shown: {_local(notice.get('created_at'))}",
                  ""]
    lines += ["THE COMPLETE RECORD",
              json.dumps(raw, ensure_ascii=False, indent=1, sort_keys=True,
                         default=str)]
    return "\n".join(lines)


def _event_lines(task: Dict[str, Any], heading: str) -> List[str]:
    """One event, whole and readable: what it says, when (in the user's own
    time), how it repeats in words, what kind, who made it and why."""
    if not task:
        return []
    payload = task.get("task_payload") or {}
    lines = [heading, f"Title: {task.get('title') or '(none)'}"]
    if payload.get("message"):
        lines.append(f"Message the notification shows: {payload['message']}")
    if task.get("description"):
        lines.append(f"Detail: {task['description']}")
    lines.append(f"Kind: {task.get('execution_type') or 'notification'}"
                 + (f" ({payload['template']})" if payload.get("template") else ""))
    if task.get("scheduled_at"):
        lines.append(f"Set for: {_local(task['scheduled_at'])} (the user's time)"
                     + (f", timezone {task['timezone_name']}"
                        if task.get("timezone_name") else ""))
    lines.append(f"Repeats: {_repeat_words(task.get('recurrence'))}"
                 + (f" ({task['runs']} run(s) so far)" if task.get("runs") else ""))
    if task.get("status"):
        lines.append(f"Status: {task['status']}")
    lines.append(f"Made by: {_made_by(task)}"
                 + (f", on {_local(task['created_at'])}"
                    if task.get("created_at") else ""))
    if task.get("reason"):
        lines.append(f"Why {'the user' if task.get('created_by') == 'user' else 'the agent'}"
                     f" made it: {task['reason']}")
    lines.append(f"Interrupts the user when it runs: "
                 f"{'yes' if payload.get('notify_user') else 'no'}")
    lines.append("")
    return lines


def _repeat_words(rule: Any) -> str:
    """How an event repeats, as a person says it."""
    from ...scheduler.core.recurrence import describe

    if not rule or not isinstance(rule, dict):
        return "does not repeat - runs once"
    rule = dict(rule)
    if isinstance(rule.get("until"), str):
        try:
            rule["until"] = datetime.fromisoformat(
                rule["until"].replace("Z", "+00:00"))
        except ValueError:
            rule.pop("until")
    try:
        return describe(rule)
    except (TypeError, ValueError, AttributeError):
        return json.dumps(rule, default=str)


def _message_of(task: Dict[str, Any]) -> str:
    """The words a notification shows."""
    payload = task.get("task_payload") or {}
    return str(payload.get("message") or task.get("description") or "")


def changes_between(before: Dict[str, Any],
                    after: Dict[str, Any]) -> List[Dict[str, str]]:
    """What an edit changed, field by field, each value in words. Facts only
    - what it was and what it is - never what the change is taken to mean."""
    if not before or not after:
        return []
    readings = (
        ("title", lambda t: str(t.get("title") or "")),
        ("message", _message_of),
        ("time", lambda t: _local(t.get("scheduled_at"))
         if t.get("scheduled_at") else ""),
        ("repeat", lambda t: _repeat_words(t.get("recurrence"))),
    )
    changes = []
    for field_name, read in readings:
        was, now = read(before), read(after)
        if was != now:
            changes.append({"field": field_name, "before": was, "after": now})
    return changes


def _change_lines(raw: Dict[str, Any]) -> List[str]:
    """Each change as one line: the field, what it was, what it is."""
    lines = []
    for change in raw.get("changes") or []:
        if isinstance(change, dict):
            lines.append(f"{change.get('field')}: \"{change.get('before') or ''}\""
                         f" -> \"{change.get('after') or ''}\"")
    return lines


def _made_by(task: Dict[str, Any]) -> str:
    by = str(task.get("created_by") or "")
    return {"user": "the user", "heartbeat": "the agent heartbeat",
            "scheduler": "the scheduler"}.get(by, "the agent")


def _verb(action: str) -> str:
    return {"add": "added this event", "edit": "edited this event",
            "disable": "disabled this event",
            "delete": "deleted this event",
            "bad_notification": "marked this as a bad notification"}.get(
        action, action)


def _local(value: Any) -> str:
    try:
        when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return str(value or "")
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    from ...common.times import zone_mark
    there = when.astimezone()
    return f"{there:%a %d %b %Y %H:%M} ({zone_mark(there)})"


__all__ = ["CalendarNature", "ACTIONS", "changes_between", "evidence_text"]
