---
id: heads-up-recommendations
title: Heads-ups, recommendations and scam warnings while you work
summary: About once a minute, when your screen has changed, the agent glances at what you are doing - for something you should know now, a page worth recommending, or a sign of a scam. A recommendation is shown while you are still on that page, otherwise kept for your report's "Recommended for you". Turn it off under Judgment system in Settings > Functions.
places:
  - side|#side-notes-handle
  - main:settings|#modules-card
settings: [module_judgment_enabled]
---
## When it looks

- At most once a minute, and only when what is in front of you **changed** - the same screen is never judged twice.
- It reads only what the app has **already recorded** of the window in front - no extra screenshot is taken for it.
- **Never** in private mode, with a privacy-folder file or a private page open, or while you are away. Never the agent's own windows, and never text showing a password.

## What it can say

A quick model looks at the whole screen, what is in view first, and judges three things at once:

- **A heads-up** - something you should know now (for example, that the email you are writing to Mara Quell answers a question she asked about a different file). It is said at once if the model is sure enough. One about something on screen waiting for you to act on is held until the next heartbeat checks it is still not done.
- **A recommendation** - a page worth offering for what you are doing. The quick model only flags it; then the large model reads your screen again and searches the web. If nothing good is found, nothing is sent.
- **A scam warning** - when a message or page looks like a scam or phishing. It is shown at once. If the model cannot be reached, a built-in word check stands in.

## Where recommendations go

- If you are **still on** the page it was found for, it is told now.
- If you have moved on, it is kept for your next report under **Recommended for you**.
- The same page and title are never recommended twice (within about two weeks), and a heads-up is not repeated within a day.

During a meeting or a presentation nothing pops up - it is kept and told when it is over. A scam warning still comes at once.

## Morning news

Each morning, after the morning summary, the agent may add a short list of **news you may care about** and have not seen yet, found on the web. This is part of the same function.

## Changing how it judges

Each of the three has its own rules, which you can change in the chat - for example: "Don't recommend papers while I'm writing" or "Warn me about any message asking for a gift card." They are kept and used from the next look.

## Turning it off

Settings > Functions > untick **Judgment system**. Your screen is then not looked at for these, no model is asked, there are no scam warnings and no morning news.
