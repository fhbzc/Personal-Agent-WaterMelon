---
id: side-chat
title: Talking to your agent
summary: Type in the box at the bottom of the side panel to talk to your agent - a quick answer comes at once and the full agent adds to it when it has more. While it thinks you can stop it with the ×, and links, files and folders in its answers open with a click.
places:
  - side|#side-input
  - side|#side-send
  - side|#side-search-open
settings: [chat_two_speed, chat_fast_model]
---
# Talking to your agent

The box at the bottom of the side panel ("Message your agent") is where you talk to your agent.

## Sending

- **Enter** sends. **Shift+Enter** starts a new line.
- The box grows as you write.
- What is on your screen goes with your message as context, so you can say "this page" or "the mail in front of me". A line under your message says whether a picture of your screen went with it, or why not.

## How the answer comes

1. A **quick answer** comes at once from a small model.
2. If there is more to do, a second line says "Looking into it…" and the **full agent** answers there.

While it works, the line shows "Thinking…", the seconds so far, and what it is doing ("Searching the web", "Reading a page"…). Under each answer, "Took N s" says how long it took.

You can turn the quick answer off in Settings ("Quick reply in Chat"); then every message waits for the full agent.

## Sending several messages in a row

You need not wait for an answer before you send more. What you send while the agent is still answering shows at the end of the chat as sent, dimmed and marked **Queued**, till its turn comes; its **×** ("Take it back") takes it back.

- **It belongs with what the agent is answering** ("and in English, please"): while nothing of the answer is shown yet and the agent has done nothing, it starts again with both and answers them together. Otherwise it answers what you added right after.
- **It is about something else**: it waits, and is answered after what is above it.

The agent judges which by your own words: whether what you just wrote goes on with the messages just above it that belong together. It takes a second or so, and when it cannot tell, it takes them together. A file sent without words goes with the message waiting just before it.

## Stopping a reply

While a line says "Thinking…", it has a small **×** ("Stop - as if not said"). Press it and your message and its reply are taken back, as if never said - every message it is answering, when it answers several together. If the agent has already done something, it cannot be stopped - you are told why.

## In the answers

- **Links** open in your own browser. Web addresses written without https:// are links too.
- **Files and folders** on your computer, written in an answer, are buttons - press to open. Only the work's own folders (and ones you granted) open this way; a program is shown, never run.
- **Quick replies** - some answers end with a few buttons; a press answers with those words.
- **Pictures and charts** the agent draws appear under its words.
- **Add to collection** (the bookmark mark) keeps an answer in Collections.
- **Open what it handed you** and **See its progress** buttons belong to work it started for you - see "Tasks started from the chat".

## Commands it runs on your computer

Your agent can run a command in the background - no window opens, and your mouse and keyboard stay yours. One that only reads (list files, check git) runs at once. One that installs or removes software, deletes, changes things outside the chat's own folder, or makes a device or robot move asks first: a **Run this command?** card in the chat shows the whole command, the folder and why it asks.

- **Approve and run** runs exactly that command, once. **Decline** - it does not run it.
- Saying yes in the chat is not enough; only your press on the card counts.
- Not pressed within a minute, the card waits (up to 24 hours) and the chat is free. Press it later and your agent goes on.

Some commands never run, approved or not: those that reach a privacy folder, where your sign-ins are kept, or the app's own data, and those that send something out with your accounts (a git push has its own card).

## Asking about one passage

Select some words in an answer and an **Ask about** button appears beside them. Type your question (Tab fills in "what is …") and press **Ask**. The answer is a small card to the right, joined by a line to those words. Press the card to fold or open it, and its × to delete it.

## Finding earlier talk

Scroll up and earlier messages load. The **Search** button at the top searches the whole conversation.

## Example

"Find the budget sheet I edited yesterday and tell me the total for March." The quick answer says it is looking; the full agent finds the file, gives the total, and shows the file's path as a button you can open.
