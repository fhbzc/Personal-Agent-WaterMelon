---
id: play-world
title: Play - the world of your days
summary: Play is a small pixel world the agent draws from your days, to walk in from the side panel. It starts as your home and grows as the agent reads what you did; each place and thing says when and why it was made. Walking in it costs nothing; growing it uses tokens, and you can stop the growing or switch the view off.
places:
  - side|#side-play-open
  - side|[data-play-power]
  - main:settings|#modules-card
settings: [module_play_world_enabled, play_language]
---
## What it is

Play is the agent's picture of your life, drawn as a small game world that you walk in. The agent reads what you did each day (what the heartbeat wrote down about your screen - never the raw screen), sums up each day, and turns the lines of your life into places: rooms, buildings, gardens and grounds, each with things in it. Every place and every thing says when it was made and why the agent made it, in its own words.

It only grows. Places you know stay where they are; rooms get finer, larger or fuller, and new places come when your days change.

## Opening and closing it

1. Open the side panel.
2. Press the **Play** button (the game pad) at the top of the panel.
3. Press it again to go back to the chat.

The first time, you may see only your home, with a line saying the world outside opens once the agent knows how your days feel. In the world, the watermelon walks for you.

## How it grows

- Growing starts once you have opened Play for the first time.
- A new world is first drawn from what you already did - up to about 180 days back, fifteen days at a time - until it has caught up.
- After that it grows about once a day.
- The line in the corner says how far it has been drawn ("Drawn from your activity up to ...") and whether it is adding more.

## What it costs, and how to stop it

Growing the world asks the large model (reading your days, designing places and keepsakes, translating its words). These tokens are counted under **Play** in Settings > Functions. When tokens run low, growing pauses by itself and the corner says when it should start again.

There are two separate switches:

- **Stop the growing**: Settings > Functions, untick **Play**. The world stays as it is and you can still walk in it, but no model is asked for it.
- **Turn the view off**: the power button (⏻) in the Play view's corner. The view goes dark - nothing is loaded, drawn or played, which saves memory. Press the same button to turn it on again. This does not stop the growing; only the switch in Settings does.

## Language

The **Language of the world** button in the corner switches the world's signs and cards between English and Chinese. The words are put into the new language a batch at a time.

## What Play does not do

It does not change anything outside the world, and it does not show pictures of mail, messages, social sites, job applications, banking or sign-in pages.
