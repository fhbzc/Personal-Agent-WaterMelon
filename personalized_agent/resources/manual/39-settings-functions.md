---
id: settings-functions
title: Settings, Functions - what the agent does by itself
summary: The Functions view lists what the agent does on its own, with what each spent lately. Seven of them can be turned off to spend fewer tokens; the rest are always on because everything else stands on them. A chart at the top shows the tokens or cost by function.
places:
  - main:settings|[data-settings-view="modules"]
  - main:settings|#modules-card
  - main:settings|#dbg-tokens
settings: [module_work_sessions_enabled, module_judgment_enabled, module_society_checker_enabled, module_connections_enabled, module_question_agent_enabled, module_play_world_enabled, module_growth_enabled]
---
## The chart

**Token usage** at the top shows what each part of the agent spent. Choose **per day** or the **last 600 calls**, how many days, and whether to show total, input or output tokens or the **API-price equivalent** - each call at its model's list price. On a Claude Code or Codex subscription your plan pays, not this: it is only what the same calls would cost on the API.

## The seven you can turn off

Each row says what it does, what turning it off means, and what it spent in the last hours. A coloured bar on its left shows its share: pale for little, deep red for the most.

- **Work sessions** - the agent works the open to-dos of your work projects that you would hand a secretary, in its own folder, and reports each result. Off: nothing is worked by itself; the to-dos are still sorted and passed to your notifications.
- **Judgment system** - about once a minute, when your screen has changed: a heads-up when you should know something, a recommendation found on the web, a warning when something looks like a scam; and morning news recommendations. Off: none of these, and no scam warnings.
- **Society checker** - each Agents Society message matched to the project it is about; others judged for urgency and summarised every 12 hours. Off: messages are kept and answered as before, nothing matched or summarised.
- **Contacts** - people found on your screen added or updated (they are not looked up on the web for now). Off: contacts are no longer added or updated.
- **Question agent** - while you are away, the agent's notes are checked for planted instructions, mistakes and what is out of date. Off: not checked.
- **Play** - the Play world grows from your days. Off: the world stays as it is; you can still walk in it.
- **Growth** - once a day, the agent evaluates your day before and moves your six attributes a little (the Achievements tab's Growth view) (one model call a day). Off: no day is evaluated; the attributes still show what your own data counts.

To change: tick or untick, then press **Save** (or **Cancel**).

## Always on

Listed under "Always on" with what each spent: the heartbeat that reads your screen, the state heartbeat (tasks and projects), project pictures, the work scheduler, the notification model, the main chat, the Instruction tab, and learning from your work and feedback. These cannot be turned off.

What you started yourself - work runs, the chat and the like - is shown at the end, apart from the functions.

## Learning package

The **Learning package** card packs everything learned about how you work into one folder and a zip, to carry to another computer and **Load a learning package** there.
