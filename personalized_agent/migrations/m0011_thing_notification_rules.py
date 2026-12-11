"""A THING'S NOTIFICATIONS: THE RULES, IN THE TWO MDS THAT USE THEM (the user, 2026-12-03: the heartbeat's notifications
step taken out, "你直接切换"; "具体notification怎么发，交给work自己定"; "可以" - the notification model says by its md's rule
whether one pops or waits for the report; "没回答就关 ... 让模型判断", "模型可以无限期postpone(只要他愿意)").

  * the WORK STEP's md ("work_scheduler"): what a thing's notifications are for, and a question the user left
    unanswered - asked again later, set aside till a day, or let go - its own judgement, as often as it likes.
  * the NOTIFICATION MODEL's md ("notification_model"): which of a thing's notifications pop at once, which wait for
    the next report.

Changed in the chat like every step's md (agent/chat_writes.py). An md with nothing in it is written as these; one
with rules of its own has these put before them - the version before kept (common/step_notes.py `write_md`). Run
again, it finds them there and changes nothing.
"""

from __future__ import annotations

from typing import Any, Dict

PHASE = "data"
SUMMARY = "A thing's notifications: the rules written into the work step's md and the notification model's."

#: How the rules are known to be there already.
MARK = "<!-- the user's rules for a thing's notifications, 2026-12-03 -->"

WORK_RULES = MARK + """
# A thing's notifications and an unanswered question - the user's rules (2026-12-03; change them in the chat)

## A thing's notifications
Every notification the agent sets is a thing's: set, changed and cancelled here as the thing is kept.
- A deadline the user must meet: one before it, early enough to act (a day or two for a form; a week for a paper),
  and one on the day for what must be done that day.
- An event the user will attend (a meeting, a call, a visit, a talk): one as it starts - early enough to get there
  (an hour for a place across town, 10 minutes for a call); its place and link in its timing.
- A wait with a time ("they will reply by Friday"): one when it should have come, to see whether to chase.
- A promise of the user's with a loose time ("next week", "after the holidays"): turned into a day, said so.
- An event that may interest them and is not theirs to attend: put on the calendar quietly, never told.
Change one when its time moves; cancel one that no longer serves - with why. Never two for the same moment.
A thing that is a decision about an event (whether to go, whether to move it) and the event itself are two things:
closing the decision never takes away the event's reminders.

## A question the user did not answer
No answer is a weak no. Judge by how much it matters:
- It matters (a deadline, money, someone waiting on them, a promise of theirs): ask again later - choose when, as
  often as it is worth; it stays in "Waiting for you".
- Not urgent but may be wanted: set aside till a day it matters again (a week before its deadline), asked then.
- It does not matter: let it go - the user is told once in the next report.
Letting it go never takes away an event's reminders: keep the event as a thing of its own and move them to it.
"""

NOTIFY_RULES = MARK + """
# A thing's notifications at their time - the user's rules (2026-12-03; change them in the chat)
Each comes with what code knows of it now: its purpose, whether it is the thing's last before its deadline or start,
how many hours are left, and whether that comes before the next report.
Told at once ("now"):
- the last one before a deadline, or one whose deadline comes before the next report;
- one as an event starts;
- one the user set themselves;
- anything about safety, money due, or someone waiting on the user right now.
The rest wait for the next report ("report"): one along the way with days left, a wait that should have come.
A thing's notification is never dropped: when in doubt, "now".
"""


def _write(ctx: Any, step: str, rules: str, why: str) -> bool:
    from ..common.step_notes import StepNotes, steps_root
    notes = StepNotes(step, steps_root(ctx.data_dir))
    before = notes.md()
    if MARK in before:
        return False
    notes.write_md(rules if not before.strip() else rules + "\n" + before, why)
    return True


def run(ctx: Any) -> Dict[str, Any]:
    # NO LONGER WRITTEN (2026-12-03, "你就两份md，每次只更新初始md就行"): these are the application's default rules now,
    # resources/step_rules/scheduler.md and notification.md, read with every call; m0014 takes back out what this
    # wrote before.
    return {"written": False, "note": "superseded: the defaults are resources/step_rules/"}


def _written_before(ctx: Any) -> Dict[str, Any]:
    """(What this did before 2026-12-03 - kept to read, never run.)"""
    if ctx.data_dir is None:
        return {"written": False, "note": "no data folder here"}
    work = _write(ctx, "work_scheduler", WORK_RULES,
                  "the user's rules for a thing's notifications and an unanswered question (2026-12-03)")
    notify = _write(ctx, "notification_model", NOTIFY_RULES,
                    "the user's rules for which of a thing's notifications pop (2026-12-03)")
    return {"written": work or notify, "work_scheduler": work, "notification_model": notify}
