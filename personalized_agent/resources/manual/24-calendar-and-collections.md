---
id: side-calendar-collections
title: Calendar in the side panel
summary: The Calendar button on the side panel's left edge opens a quick panel with the calendar the agent keeps for you, month by month. The Main panel button below it opens the main window at its Overview - the one window, brought back if it is open.
places:
  - side|#side-drawer-calendar
  - side|[data-main-panel]
settings: []
---
# Calendar

It opens to the left of the side panel from its button on the panel's left edge, and closes with the button again, its ×, or Esc.

## Calendar

The calendar the agent keeps - the events and reminders it manages for you. It is the app's only calendar: the main window has no Calendar tab any more.

- A month grid, Monday first, today marked. **‹** and **›** go to the month before and after.
- Each event is a small chip on its day; a closed one is struck through.
- Press a day (today at first) to list its events under the grid: time, title, project, who and where, and its state (for example "Reminded already" or "Paused - not reminded").
- An event you attend stands at **its own time** - "10:00-11:00" - with the time of its reminder in small beside its
  project ("Reminder at 09:50"). One the agent reminds you of twice is there once; its other reminders are in its details.
- **An end marked "about"** is the agent's estimate: the message or page the event came from did not say when it ends, so
  it looked at past events like it. Its details say what the estimate rests on. The real end, once known, or the one you
  set, takes its place.
- Press an event for its details: what it is, why, who added it (you or the agent), when it ends and how it repeats. A closed one says why and by whom it was closed, and has **Open again**.
- Under an open event's details:
  - **Edit** changes its title, message, time and repeat. An event you attend has three times there - when it starts, when
    it ends, and when to remind you - and changing the event never moves the reminder, nor the other way round; the form
    says how long before the start the reminder comes, and warns you before saving one that comes after it. You can also
    say why, so the agent learns which notifications you want. For a repeating event it first asks which ones (below).
  - **Pause** keeps it on the calendar but stops its reminders; **Turn on again** brings them back.
  - **Delete** asks "are you sure" first, then takes it off the calendar.
- A repeating event shows on every day it comes. Its **Edit** and **Delete** ask which, as Google Calendar does:
  - **Only this one**: that day alone - its time, title or message. How it repeats can't be changed for one day.
  - **This and the ones after**: from that day on. Edited, a new series starts from that day; deleted, the series ends
    the day before.
  - **All of them**: the whole series.
  - **Pause** and **Turn on again** are always for all of them.
- When you pause, delete or change a notification the agent set for one of its tasks, the task is not touched - it
  goes on. The agent sees what you did and why, and won't set that notification again unless something about the
  task changes. What you did also teaches the notification model which notifications you want.

The calendar is read again each time you open it.

## Main panel

The last button of the row, **Main panel**, opens the app's main window at its **Overview**. The daily report is the
main window's **Report** tab, with earlier issues beside it.
