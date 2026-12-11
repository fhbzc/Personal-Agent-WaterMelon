---
id: how-news-is-told
title: Told at once or kept for the report
summary: One part of the agent, the notification model, decides for each piece of news whether you are told now, whether it waits for your next report, or whether it is not told at all. Work cards show which it chose, and quiet hours or "No notifications" keep pop-ups away.
places:
  - side|#side-notes-handle
  - main:settings|#settings-form
settings: [quiet_hours, monitor_no_notifications, task_sounds, proactive_conversation_enabled]
---
## One place decides

Everything the agent wants to tell you - a finished piece of work, a question from a work, a to-do whose time matters, a reminder you or it set, something it noticed on your screen - goes to one place, the **notification model**. Every notification is an interruption, so it decides each one as a thoughtful assistant would, following its own rules and anything you told it in the chat:

- **Told you at once** - it needs you soon: an answer, an approval, a step only you can take today, or a deadline close by. It comes as a card now.
- **Kept for the report** - worth knowing, nothing urgent. It waits for your next morning or evening report.
- **Added to an earlier card** - it is about the same thing as a card you already have, so it goes into that card's thread as a follow-up.
- **Asked as a card of its own** - a question that needs its own card.
- **Not told** - you do not need it (you know it already, or it was settled meanwhile). It is still listed, with the reason, in the report's "Not told, and why".

A work's result or anything a work needs from you is never dropped.

## Where you see the choice

Each card in the side panel's Work drawer shows a small line saying how its news was told, for example "Kept for the report" with the report's time, or "Not told" with the reason.

## Checked once more before it goes

Right before a card is sent, the agent checks whether it is still needed. A to-do already done, gone, or moved is not sent, and the reason is kept for the report. The same news is not told twice.

## Keeping it quiet

During a meeting or a presentation, notifications are held and shown when it is over. In **Settings > Others**, under Notifications: (Others is only in the Debugger build, run from the source - not in the installed program.)

- **Quiet hours** - a daily period, for example 22:00-08:00, when nothing is delivered. What comes then waits until it ends.
- **No notifications** - nothing pops up at all, not even a scam warning. Everything is still kept in the side panel.
- **Sound when a task needs you or is done** - a sound from your computer when a chat task waits for you or finishes.
- **Allow proactive messages** - whether the agent may raise something on its own in a bubble beside the avatar.

## Changing how it decides

Tell the agent in the chat, for example "Don't tell me about newsletter replies until the evening report". It keeps such rules and follows them.
