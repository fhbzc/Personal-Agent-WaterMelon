---
id: work-step-sessions
title: Work step and work sessions - what the agent does for a thing
summary: After each heartbeat, the work step decides for each thing whether it is yours, small, a job for a work session, not the agent's, or something to ask you about. Work sessions then do what you would hand a secretary, in the agent's own folder, and report each result. Anything that sends, publishes or deletes waits for your click.
places:
  - side|#side-drawer-ongoing
  - main:settings|#modules-card
settings: [module_work_sessions_enabled]
---
## The work step

The work step runs after each heartbeat on the large model, only when there is something new - new notes from your screen, or a thing woken because what it waited for came. For every thing it touches it chooses one of five ways:

- **Yours** - you are doing it yourself, or it is yours to do. The agent does nothing for it except tell you when its time matters.
- **Small** - small and quick, taken off your hands.
- **Session** - more than small: a work session does it.
- **Not the agent's** - something done in person, on a call, or a payment.
- **Unsure** - the agent cannot tell whether you want it done, so it asks you **one** question, with a few short answers to choose from, at a moment you are not busy.

A promise you made someone ("I'll draft the summary for Theo") counts as something a secretary would draft for you to approve. The step also marks what is **urgent** (due within about two days, or blocking something).

## Work sessions

A thing classed small or session is worked by a **work session**:

- Each piece of work is one session that carries on - when news comes, or you answer, it goes on where it was.
- It works in the agent's **own folder**, not in yours.
- The most urgent go first, as many at once as your computer has room for, and slower when your subscription's usage is filling up.
- While it works it is watched, and what it made is reviewed once at the end.
- When it needs you - its result, a question, a review, or a Resume after it was cut off - a card appears in the **Work** panel and the notification model decides whether you are told now or in your next report.

A work session never sends, posts, publishes, invites, deletes or pays by itself. Each of those waits for your press on a card (see "Approvals").

## Your rules come first

The order is: what you said about that one thing, then the work step's rules, then the agent's own judgement. To change the rules, tell the agent in the chat, for example: "Never draft replies to newsletters" or "Recommendation letters are always mine to write." Lasting rules are kept, with earlier versions so a change can be undone.

## Turning it off

Settings > Functions > untick **Work sessions**. Then nothing is worked by itself and no questions are asked - but things are still kept and sorted, and anything whose time matters still goes to your notifications.

## Example

Mara Quell asks you for a reference letter by 12 May. The work step makes the thing "Mara Quell's reference letter" and classes it **session**. A work session drafts the letter; a Work card says it is done, with the draft to open. Sending it waits for your Approve.
