---
id: thing-notifications
title: Notifications the agent sets, and unanswered questions
summary: Every notification the agent sets for itself belongs to one of your things, and the work step sets, moves and cancels it as the thing changes. At its time it is told only if the thing is still going on, now or in your report. A question you leave unanswered counts as a weak no; the agent may ask again later or let it go and say so in the report.
places:
  - side|#side-drawer-calendar
settings: []
---
## Each notification belongs to a thing

Every notification the agent sets is a **thing's** (see "Things"), and the work step sets, changes, moves and cancels it as it looks after that thing. No thing, no notification. Reminders you set yourself, or asked for in the chat, work as before.

A thing keeps its **time** as information - when an event starts and ends (an end its source does not give is estimated from past events like it, and said to be an estimate), where, its link, how it repeats - and its notifications are entries on the calendar, each with a purpose:

- **before its deadline**;
- **as its event starts**;
- **along the way**, for a longer piece of work;
- **when what it waits for should be done**;
- **may interest you** - put on the calendar quietly and never told.

## At its time

1. If the thing is already done or closed, nothing is told, and your report says so.
2. Otherwise the notification goes to the **notification model** with the facts worked out at that moment: whether this is the last notification before the deadline or start, how long is left, and whether that comes before your next report.
3. The notification model tells you **now** or keeps it for your **report**.

## Checks the agent makes by itself

- **An event whose time has passed** is put to the work step once, to judge whether it is done or what is left. It is never closed just because the time passed.
- **A thing going on with a deadline ahead and no notification** is put to the work step once, to set its notifications - or decide it needs none.

## Questions you do not answer

No answer is read as a **weak no**.

- A question is not counted as unanswered before its own deadline, nor for the first 24 hours.
- If it is about a thing still going on, that thing is woken and the work step decides: ask again on a day it chooses - as often as it thinks right - or let it go and tell you so in the report. The card then says **No answer - not asked again**.
- A work paused for your answer stays under **Waiting for you** until you answer, skip it, or the work no longer waits.
- Anything else important may be asked up to two more times; after that it is listed folded in the report as unconfirmed and not asked again.

## Changing how it is done

What is kept for later comes in your morning or evening report (see "The morning and evening summaries and the daily report"). To change how the agent handles notifications, tell it in the chat - for example "Remind me of deadlines two days ahead, not one." It keeps such rules.

## Example

"Harbor grant application" is due Friday 17:00; the work step sets notifications for Thursday and Friday noon. You submit it on Thursday, the thing is done, and Friday's notification is not told.
