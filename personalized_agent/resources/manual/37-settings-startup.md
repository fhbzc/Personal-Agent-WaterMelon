---
id: settings-startup
title: Settings, Startup - starting when you sign in
summary: Start when I sign in starts the agent when you sign in to this computer. On by default.
places:
  - main:settings|#startup-settings-card
settings: [start_at_login]
---
## Startup

**Start when I sign in** starts the agent when you sign in to this computer. On by default; the installer also asks on its last page.

It is started the way it was last started - the installed program, or the copy run from its source folder - with the same data folder.

Each system's own way is used, in your own part of it, so no administrator is asked:

- **Windows**: an entry in your own startup programs (the Run key), also listed in Task Manager under Startup apps.
- **macOS**: a launch agent in your own Library.
- **Linux**: an autostart entry in your own settings.

Each start puts that entry back in line with the setting, so a moved installation is followed and one turned off stays off.

If two copies are on this computer, only one can start at sign-in. Turning it on in the other is refused, and the card says which copy holds it.

Changes in the card are held until you press its **Save**; **Cancel** puts the card back.
