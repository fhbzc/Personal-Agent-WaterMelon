---
id: chat-tab
title: The Chat tab
summary: The conversation with your agent in the main window, with every past conversation in a sidebar to reopen, pin, rename or group into topics. It is the same agent as the side panel's chat - ask it anything, or tell it what to do.
places:
  - main:chat|[data-tab="chat"]
  - main:chat|#chat-form
settings: [chat_two_speed]
---
## What it is

The Chat tab is a full-size conversation with your agent - the same agent you talk to in the side panel. Type in the box at the bottom ("Ask the agent…") and press **Send**. While the agent works, the steps it is taking are shown, and they disappear when the answer arrives.

By default a small model answers at once and the full agent adds to it below. To always wait for the full agent, turn off **Quick reply in Chat** in Settings > Others. (Others is only in the Debugger build, run from the source - not in the installed program.)

## The sidebar of conversations

Press **☰** at the top left to open the list of conversations:

- **New chat** starts a conversation that knows nothing of the others.
- **New topic** makes a topic: a group of conversations with a **shared context** that is given to every chat in it. For example, a topic "Harbor project" with "Mara Quell leads the design; we deliver on Fridays" in its shared context.
- Click any past conversation to reopen it as it was left. Carrying on in it gives the agent that conversation's earlier messages.
- Each conversation can be **pinned**, **renamed**, **deleted** or taken out of its topic from its menu.
- Search boxes find a conversation by title or a message in the one shown.

## Asking about a reply

Under an answer, **Ask about this reply** lets you ask a follow-up about that answer alone, shown in the margin beside it.

## Files and pictures

Attach files or pictures with the attach button, or drop them on the conversation.

## A summary document

You can tick answers and have them organised into a **summary document** - plain, or enriched with highlights, headings and small diagrams - to save as PDF or PNG pages.

## Good to know

- What you say is the agent's to act on: it can change your calendar, start work, set reminders and change its own rules for you.
- What you start yourself - a conversation, a piece of work - always goes, even when tokens run low.
- Conversations you have with the agent cost tokens; they are counted as "Main chat" in Settings > Usage.
