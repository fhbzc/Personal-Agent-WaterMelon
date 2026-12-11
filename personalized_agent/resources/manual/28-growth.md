---
id: growth
title: How you are growing
summary: In the Achievements tab's Growth view, how you have grown over time - six attributes of yours (focus, output, social, learning, creating and rhythm), each with its points and its level, counted from your own days and moved a little each day by the agent's short evaluation of the day before.
places:
  - main:achievements|[data-tab="achievements"]
  - main:achievements|[data-ach-view="growth"]
  - main:achievements|#ach-growth
  - main:settings|#modules-card
settings: [module_growth_enabled]
---
## What it shows

**How you are growing** is the **Growth** view of the **Achievements** tab: open the tab and choose **Growth** at its top.

- **Over time**, at the top: a tall curve of the six together, from the first day the app has your data to today - or the last 30 or 90 days, chosen at its right (a span is offered once your data goes back further). Faint lines mark the levels. The large number is where you stand today, and beside it how far you came over the time shown. Point at a day to read it: the six that day, and whether the agent evaluated it. Past about four months it shows a point a week.
- **Each attribute over the same time**: a small curve for each of the six, on the same scale. Pointing at a day in one shows that day in all of them. Choose one (or its row further down) to see its curve in the large one; choose it again, or **Show all six together**, to go back. **As a table** lists every point.
- **Your six attributes**: a hexagon, one corner for each. The filled shape is where each stands now; the dashed line is what your own data alone counts. **Overall** is the six together, with its level.
- **Where each stands**: a row for each attribute - its points out of 100, its level (Seed, Sprout, Seedling, Leafy, Budding, Blooming, Ripe), a bar, what your data counted (for example "Focused work: 120 min a day") and what the agent gave it so far (**From the agent**). The dashed mark on the bar is where your data alone would put it.
- **The agent's evaluation**: a note pinned to the board - a sentence or two on your day before, written in your display language, with what it moved, such as **+2 Focus** or **-1 Rhythm**.
- **Earlier evaluations**: the ones before it, one after another every few seconds. Point at them or move to them with Tab to hold one still; use the arrows (or the left and right keys) to go back and forth. With reduced motion set in your system they do not move by themselves.
- A dark seed on the curve marks a day the agent evaluated.

## The six attributes

- **Focus** - long stretches on one piece of work without breaking off (an hour or more counts), a little less when you switch windows very often.
- **Output** - things finished: your to-dos done and the works the agent finished for you.
- **Social** - time with people: messages, calls and meetings, the people seen in what you did, your Agents Society messages.
- **Learning** - reading, courses and studying.
- **Creating** - making things: code, writing, files you made.
- **Rhythm** - a steady day: starting and ending at your usual times, not too late at night.

## How the points are counted

Each attribute has two parts:

1. **From your data** - counted by the app from what it already keeps of the last 30 days (your time at the computer by kind, its stretches, what was done). At most 60 points. No model is asked for this.
2. **From the agent** - its daily evaluation adds between -3 and +5 to each attribute. Most days move two or three of them a little; a step back only when a day clearly went the other way, never for a quiet day or a day off. All it gave adds up, held between -30 and +50.

The points are the two together, between 0 and 100.

## When the agent evaluates, and what it costs

Once a day, after a heartbeat in the morning (from 5:00), the agent looks back at the day before - only if you were at the computer at least 30 minutes that day. It reads a short summary of the day: your time by kind, your activities with how long each took, what was done, how much you worked with the agent. That is **one model call a day**, on your main model - about 3,000 tokens (some 2,500 read and a few hundred written). Its cost is shown under **Growth** in Settings > Functions and in Usage. If the model cannot be reached or your usage is held, it tries again after a later heartbeat. If the app was off, it looks back up to three days.

## Turning it off

In **Settings > Functions**, untick **Growth** and press **Save**. No day is evaluated and no model is asked for it. The Growth view still shows your attributes as your own data counts them, with what the agent gave before.
