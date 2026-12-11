---
id: settings-models
title: Settings, General - models, startup, updates, heartbeats
summary: The General view of Settings sets which AI models the agent thinks with, in order, whether it starts when you sign in, how it gets new versions, and how often its two heartbeats run. The first model in the list that works answers each call.
places:
  - main:settings|#models-card
  - main:settings|#startup-settings-card
  - main:settings|#updates-card
  - main:settings|#heartbeat-settings-card
settings: [start_at_login, updates, heartbeat_interval_seconds, state_heartbeat_every_hours]
---
## Models, in order

The agent needs at least one model; with none on the list, nothing that needs one runs. Each call goes to the **first model that works**. When one cannot answer - its sign-in expired, its key refused, its credit or usage limit used up, not installed - the next one answers, and the first is used again once it works. A call that only timed out is tried again, not passed on.

To add one:

1. Press **+ Add a model**.
2. Choose what it is: **An API, with a key** (OpenAI, Gemini, DeepSeek, OpenRouter, Anthropic and others) or **A service on this computer** (Claude Code, Codex, Google Antigravity).
3. Pick the provider, the sign-in method and the model. An API key is kept in your system's credential store and never shown again.
4. Press **Add to the list**. Some services sign in through your browser; follow the steps shown.

Each model on the list shows whether it is ready, and has:

- its **model** and **reasoning effort**;
- a **Small model** - the one that gives the chat's quick reply;
- **Sees pictures / Text only** - press it if the model is wrong about whether it can see pictures;
- **↑ ↓** to change the order, and **Remove**;
- for Claude Code, **Sign in** and **Check again**; for some APIs, **Read its balance**.

A warning shows when an API billed by the token sits below a subscription service: it would answer whenever the subscription cannot, which can cost a lot on long work.

## Startup

**Start when I sign in** starts the agent when you sign in to this computer. On by default.

## Updates

New versions come from this project's published releases. Choose to have the newest installed by itself, to be told and choose, or Off. A new version is used from the next start, or when you have been away and no work is running; **Restart now** uses it at once. **Check now** looks right away. A required fix is installed whatever you choose.

## Heartbeats

How often each runs, in minutes:

- **Agent heartbeat** reads what you have been doing and writes it down (every 15 minutes by default). Less often costs less.
- **State heartbeat** groups that into your tasks and projects (every 4 hours by default).

Changes in a card are held until you press its **Save**; **Cancel** puts the card back.
