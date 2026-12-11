---
id: learning-from-you
title: How the agent learns from you
summary: The agent learns from what you do with what it tells you and makes - every button you press on a card, every edit to its drafts, every correction - and from what you say in the chat. Lasting rules are written into each part's own rules, with earlier versions kept so a change can be undone. Learning is always on.
places:
  - side|#side-chat-log
settings: []
---
## What it learns from

- **Your answers on cards** - "Useful", "Not needed", "More like this", "Looks good", "Needs changes", "I did it", and the like. Each press is kept as evidence of what you want.
- **No answer** - a question left unanswered counts as a weak no (see "Notifications the agent sets, and unanswered questions").
- **Your edits** - when you change something the agent drafted for you before using it, the before and after are kept as an example of how you want it done. A draft you send as it was counts as approved.
- **The chat** - while the chat is quiet, the agent reads what was said since it last learned: how you want things done, a notification you found useless, something worth remembering next time.

## Where it goes

Each part of the agent that decides things on its own - the work step, the notification model, the waiting check, the heads-up and recommendations, the rules for dealing with people - has its own **rules**, and a history of what you told it.

What you say lands at the right level:

- about **one thing** ("Mara's letter can wait till next week") - kept with that thing;
- a **temporary** instruction ("No reminders while I'm travelling this week") - kept in that part's history, with its end;
- a **lasting** rule ("Never notify me about newsletter replies") - written into that part's rules at once.

An instruction you give again and again becomes a lasting rule, and you are told. Your word on one thing comes first, then unexpired instructions, then lasting rules, then the agent's own judgement.

After an answer in the chat, a small grey line says where your words were kept - for example "In the notification model's history (until 14 June)" or "Updated" a set of rules. If the agent put it at the wrong level, say so: "that is a lasting rule" or "only for this week". Every change to a rule keeps the version before it, dated, with why it was changed, so it can be traced and undone.

## Learning from your own work

Every 12 hours the agent updates a library of **your own examples** - pieces of your work and drafts you approved or corrected - so that its work sessions follow how you actually do things, not general rules.

## Keeping it honest

While you are away, the **question agent** (Settings > Functions) checks the agent's notes and rules for instructions planted by a page or a message, mistakes, contradictions and what is out of date. Something planted is hidden at once; a plain fix is made and told to you with Undo; anything else is asked.

## What it does not do

- It learns only from **your** actions. What the agent did itself never counts as your feedback.
- Learning cannot be turned off; its tokens are counted in Settings > Functions under **Learning from your work and feedback**.
