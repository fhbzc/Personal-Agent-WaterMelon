---
id: settings-usage
title: Settings, Usage - your subscription's room and where the tokens went
summary: The Usage view shows how full your Claude subscription's 5-hour and weekly windows are, lets background work slow down and wait so a share stays yours, and lists where the tokens went by each part of the agent - work sessions per project, Play by cause.
places:
  - main:settings|[data-settings-view="usage"]
  - main:settings|#usage-card
  - main:settings|#usage-classes
settings: []
---
## Your subscription's room

When the agent uses your Claude subscription through Claude Code, it paces itself by the **5-hour window** and the **weekly window**, as Claude Code reports them on each call. Each bar shows how much of the window is used and when it resets. Until the agent's next call through your subscription, they say "not known yet".

- **Smart token protection** (on by default) - background work saves, then waits, as your plan's room runs short, so your share is kept. Off: background work goes on until a real limit is hit.
- **Keep for yourself (%)** - the share of each window left for your own use of Claude Code.
- **Now** - the level the agent is at: Normal; Saving (optional background work waits); Paused (background work waits); or At the limit (waiting for it to reset).

Your chat and the work you ask for always go, whatever the level. When background work is paused, a line at the top of the side panel says so.

## Where the tokens went

A table of every part of the agent, over **the last day**, **the last 7 days** or **the last 30 days**. For each:

- **Tier** - how its calls wait when tokens run low: Foreground, Important, Background or Optional.
- **Calls**, **Input** (everything a call read, cache reads among it), **Cache read**, **Output** (what it wrote) and **API-price equivalent**.
- **Work sessions** are broken down **per project**, and **Play** **by cause**.
- A part that is switched off is marked "off". "All of it" at the bottom is the total.

The API-price equivalent is at the list price of the model that answered; on a subscription it is not what you pay, only what the same calls would cost on the API. What you ran yourself with a button is counted in the part it belongs to.

## Using it

1. Open **Settings > Usage** and pick a span.
2. Find the rows that cost the most.
3. If one of them can be turned off and you do not need it, turn it off in **Settings > Functions**.

Example: if "Play" spends more than you like, turn off Play; the world stays and stops growing.
