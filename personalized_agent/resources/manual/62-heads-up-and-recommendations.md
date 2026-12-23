---
id: heads-up-recommendations
title: Heads-ups, chats the agent starts and scam warnings while you work
summary: About once a minute, when your screen has changed, the agent glances at what you are doing - for something you should know now, a good moment to start a chat with you (a topic it prepared, or something on the web worth bringing you), or a sign of a scam. A chat it starts appears at the end of the side panel's chat. Turn it off under Judgment system in Settings > Usage.
places:
  - side|#side-notes-logo
settings: [module_judgment_enabled]
---
## When it looks

- At most once a minute, and only when what is in front of you **changed** - the same screen is never judged twice.
- It reads only what the app has **already recorded** of the window in front - no extra screenshot is taken for it.
- **Never** in private mode, with a privacy-folder file or a private page open, or while you are away. Never the agent's own windows, and never text showing a password.

## What it can say

A quick model looks at the whole screen, what is in view first, and judges three things at once:

- **A heads-up** - something you should know now (for example, that the email you are writing to Mara Quell answers a question she asked about a different file). It is said at once if the model is sure enough. One about something on screen waiting for you to act on is held until the next heartbeat checks it is still not done.
- **Whether to start a chat with you** - as a friend who knows you would: about a topic the agent kept for you (see "Chats the agent starts" below), something on the web worth bringing you, or anything else such a friend would bring up now. It is given your screen, what you have been doing these hours and how you seemed to feel, its portrait of you, and what it said lately with what came of each - whether you looked at it and for how long, answered it, chose **Chat about this**, opened its link, and the first few messages after. No rule of its own says how often: it judges, with the rules below. The quick model only says yes or no and what for; then the large model, in a friend's voice, reads your screen again, searches your records and the web when it helps and writes it - or says nothing.
- **A scam warning** - when a message or page looks like a scam or phishing. It is shown at once. If the model cannot be reached, a built-in word check stands in.

## Chats the agent starts

- What it says comes as a **notification** from "Your agent": it pops up at the end of the side panel's chat, counts on the watermelon if you did not see it, and waits while you are in a meeting or a presentation. Answer it with **Chat about this** and the chat goes on as usual; leave it and nothing more comes of it.
- It is never started while you are chatting with the agent or while the agent is working on your screen.
- It talks about one of two things: a **topic** it prepared for you, or **something it found on the web** for what you are doing or what interests you.
- When the quick look calls it, it says what it saw and why now is a good moment; the large model reads that first.
- The large model keeps **notes of its own** for these chats, as the chat keeps its memory - one thing a note: topics to bring up later, what interests you, what kinds of finds suit you, how you like to be talked to. It reads the ones that bear on the moment and adds or changes them as it learns; each day the agent's reflection adds what it means to bring up with you, each with when it suits and until when, and sets aside what it wrote the day before and no longer means to (see "How the agent learns from you"). A note written again or taken out is kept first, never deleted.
- Something found is said while you are **still on** what it was found for; if you have moved on, it is kept for your next report under **Recommended for you**.
- The same page is never brought twice (within about two weeks), a topic once talked of is put aside, and a heads-up is not repeated within a day.

During a meeting or a presentation nothing pops up - it is kept and told when it is over. A scam warning still comes at once.

## Morning news

Each morning, after the morning summary, the agent may add a short list of **news you may care about** and have not seen yet, found on the web. This is part of the same function.

## Changing how it judges

Two sets of rules, both of which you can change in the chat:

- **When to speak up** - for the quick look: when a heads-up, a scam warning or a chat is worth it. For example: "Don't start a chat while I'm writing" or "Warn me about any message asking for a gift card."
- **Agent chat** - for the large model: what its chats bring up and how. For example: "Bring me papers rather than blog posts."

They are kept and used from the next look. The tokens of the chats it starts are counted under **Agent starts a chat**.

## Turning it off

Settings > Usage > untick **Judgment system**. Your screen is then not looked at for these, no model is asked, there are no scam warnings and no morning news.
