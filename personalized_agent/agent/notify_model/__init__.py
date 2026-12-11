"""THE NOTIFICATION MODEL - THE ONE PLACE DECIDING WHETHER AND WHEN THE USER IS TOLD (the user, 2026-11-22, the
redesign's sections 4, 6, 26, 29, 31, 38-40: "deliverable reports -> NOTIFICATION MODEL (own md), the one place
deciding whether/when").

    store.py    its own folder: the "others" handed to it, every decision, what was sent and what was not (and why),
                what waits for the next report, the report's issues, the offline-done asks - append only where it can be
    decide.py   THE ONE CALL A BATCH: for each entry - tell now / at the next report / not at all / at its own time /
                merged into a timed reminder (it then carries the work's result) / merged into an earlier notice (a
                follow-up in that card's thread) - with its md and history doc, the timed reminders around, the
                earlier notices and what waits for the report as context
    outlet.py   THE ONE WAY OUT: the check right before sending (still needed?), the dedupe by linked item ids (free;
                a near miss - same project, alike words - asks the small model), a follow-up in a card's thread, and
                the one delivery outlet to the side panel (personalized_agent/delivery/: switches, the same item or
                words not told twice, quiet in meetings - it waits and goes out after)
    report.py   THE DAILY REPORT: everything since the last one as an HTML page, opened in the browser, past issues
                switchable
    summaries.py THE MORNING AND EVENING SUMMARIES (section 7, built in): once in the user's day each, timed from their
                routine, one small call at most, a link to the daily report
    morning_news.py THE MORNING RECOMMENDATIONS (the user, 2026-11-23): right after the morning summary and its
                report, a few news items they would want and have not seen - one message in the chat, in parts
    asks.py     OFFLINE-DONE ASKS (section 29): a to-do past its time with no sign it was done - asked when the user is
                not busy (done / not yet / not needed), once more later, then unconfirmed and never again
    service.py  NotificationModel: its inputs (the work stage's hand-off queue, the heartbeat's "others"), its clock,
                what the application gives it

TIMED REMINDERS - step 3's events, the user's own reminders, deadline checks - go out AT THEIR TIME directly, never
through it (section 6): it sees them only to merge into them, never drops or moves one.

Its calls are the "notification model" module (common/modules.py, always on - it cannot be switched off), IMPORTANT
to the subscription's room (models/usage_budget.py).
"""

from .service import NotificationModel

__all__ = ["NotificationModel"]
