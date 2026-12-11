---
id: heartbeat
title: The heartbeat - how the agent follows your day
summary: Every 15 minutes or so the agent reads what was on your screen and writes down what you were doing as short "states", with the promises, requests, waits and deadlines in them and the people involved. Everything else the agent does by itself starts from these. It is always on, and it never reads what your privacy settings keep out.
places:
  - main:settings|#heartbeat-settings-card
  - main:settings|#privacy-card
settings: [heartbeat_interval_seconds]
---
## What it does

While the app runs, it keeps a record of your activity: which program and window are in front, the words on the screen, files you work on, and pages read by the browser extension. The **heartbeat** wakes on a regular clock (every 15 minutes by default) and reads what was recorded since it last looked.

From that it writes **states** - a few short, high-level lines about what you were actually doing, such as "Mara is revising the grant budget with Theo Lark". With each state it notes the things that may need action:

- a promise you made ("I'll send the draft on Friday"),
- something someone asked of you,
- something you are waiting on,
- a deadline or a decision,
- and who was involved.

These notes are what the rest of the agent works from: the list of things (see "Things"), the waits, notifications, contacts and the Play world.

## When it runs

- Every heartbeat interval. You can change how often in Settings > General > **Heartbeats** ("Agent heartbeat, every (minutes)"). Shorter means the agent notices sooner but spends more.
- A window with nothing new in it is not sent to the model at all.
- **While you are away** (the screen locked or idle), rounds are held. What came in meanwhile - for example mail arriving in an open inbox - is read in one go when you are back, or at most every 4 hours.
- Being at the desk or away is never written down as something you did.

## What it costs

The heartbeat is the agent's base and cannot be turned off in Settings > Functions; its tokens are counted there under **Heartbeat (screen and reminders)**. Reading the screen is the largest part of what the agent spends when nobody is talking to it.

## What it never reads

- No screen, no screenshot and no file while **private mode** is on - at most the titles and addresses of pages.
- Nothing inside your **privacy folders**, files or web addresses, and no picture of the screen while one of them is open.
- Banks, payment and brokerage sites, private browser windows, passwords and codes.

See "Privacy folders and private mode" for how to set these, and "Settings, Privacy" for the switch of each kind of listening.

## The browser extension's part

With the browser extension installed, the pages you read - a mail thread, a conversation with an AI assistant, an article's main text after you stay on it a little - are passed to the app as they are read, and the heartbeat reads them with the rest. The extension never reads a box before you send it, and never a private window or a finance site. What it kept is listed in Settings > Privacy > **Kept from your browser**, where you can delete it.
