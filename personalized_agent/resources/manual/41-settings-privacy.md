---
id: settings-privacy
title: Settings, Privacy - what the agent listens to
summary: The Privacy view has a switch for each thing the agent records - the window in front, the text on screen, pictures of slides, browser history, files, coding assistants - with what you lose without it and what it costs the computer. It also lists what the browser extension kept, to delete.
places:
  - main:settings|[data-settings-view="privacy"]
  - main:settings|#privacy-card
  - main:settings|#web-kept-card
settings: [listener_hide_credentials, listener_application_enabled, listener_screen_enabled, listener_screenshots_enabled, listener_browser_enabled, listener_filesystem_enabled, listener_integrations_enabled, listener_assistant_enabled, listener_assistant_content_tools]
---
## The switches

All are on by default. Each one off, the agent knows less of what you do; each one on, the computer does more work. Each row says what is left without it and what it costs.

- **Hide passwords and codes** - passwords, one-time codes and keys are cut out before anything is kept, and a screenshot showing one is not kept. Done on this computer; no model ever sees a password.
- **Application monitoring** - which program and window you use. Off, the agent loses the most.
- **Read what is on the screen** - the text of the window in front. The heaviest on the computer, and the one to turn off first if you would rather the agent did not read inside windows.
- **Take pictures of slides and figures** - a picture of a window that holds more than text.
- **Browser monitoring** - pages visited, from your browser's history.
- **Filesystem monitoring** - files created and changed in the watched folders (not their contents).
- **Application integrations** - richer detail from apps' own plugins.
- **Assistant activity** and **Record conversations from** - work done with coding assistants such as Claude Code, and, for the assistants you tick, what you and it said.

Change a switch, then press **Save**.

Finer lists - watched folders, applications and websites never to observe, windows never to read, privacy folders - are in **Settings > Others** under Listener. (Others is only in the Debugger build, run from the source - not in the installed program.) On a Mac, a card lists the macOS permissions to give, Full Disk Access first.

## Kept from your browser

What the browser extension read and kept for the agent, newest first: each page's site, title, kind and a short look at what was kept. Search it, press **Delete** for one page, or **Delete all from** a site. After 30 days the agent keeps only a summary.
