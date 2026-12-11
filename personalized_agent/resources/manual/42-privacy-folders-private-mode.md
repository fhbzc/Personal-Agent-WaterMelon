---
id: privacy-folders-private-mode
title: Privacy folders and private mode
summary: Privacy folders are folders, files and web addresses whose contents the agent never reads, and while one is open no picture of the screen is taken. Private mode, the P button in the side panel, stops the agent recording your activity until you turn it off.
places:
  - side|#side-private-mode
  - main:settings|#settings-form
settings: [listener_privacy_paths, listener_private_mode]
---
## Privacy folders, files and web addresses

Add anything the agent must stay out of - a folder of medical letters, a diary file, a web address.

1. Open **Settings > Others** and find **Privacy folders, files and web addresses** under Listener. (Others is only in the Debugger build, run from the source - not in the installed program.)
2. Press **Add folder…** or **Add file…** and pick it, or **Add web address…**, type an address starting with https:// and press Enter.
3. Press **Save**.

What it does:

- Only the name of what you added is recorded - never a name inside it, never what is in it.
- No search reads it, and the agent's own work cannot open it.
- While one of its files is open anywhere on the screen, **no picture of the screen is taken at all**, and that window is not read.
- A web address covers every page under it: never read (by the browser extension, the history or the agent's own web reads), and no picture while one is open.

Good to know: the agent recognises a window by its title or how the file was opened. A window whose title names none of these cannot be recognised. A name common enough to appear elsewhere is treated as private, to be safe.

A website can also ask agents not to watch it (the "agent private mode" signal). Its window alone is then left out in the same way.

## Private mode

For a while when you want nothing recorded - say, a private call or personal shopping:

- Press the **P** button at the top of the side panel.
- While it is on, the button stays pressed and a "Private mode" line shows under the side panel's header.
- The screen is not read or pictured and file activity is not recorded. At most page titles and addresses are kept, never their content. The browser extension reads no page.
- The morning news recommendations are not made.
- Press **P** again to turn it off. Nothing turns it off by itself.

## What these do NOT do

- They do not delete what was recorded before. To delete pages the browser extension kept, use Settings > Privacy, "Kept from your browser".
- Private mode stops the recording of your activity; it does not stop the agent itself or your chat with it.
