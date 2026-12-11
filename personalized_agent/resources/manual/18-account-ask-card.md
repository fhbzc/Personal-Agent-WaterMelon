---
id: account-ask-card
title: When the agent asks for an account
summary: When a job needs an account the agent does not have, it asks with a card saying which site, what for and what it may do there. You type the sign-in into the card yourself - it goes to the app alone, never to the agent - or decline.
places:
  - side|#side-drawer-actions
  - side|#side-drawer-task
  - main:settings|#accounts-card
settings: []
---
# When the agent asks for an account

Some work needs to sign in somewhere - a website, the Chrome Web Store, Firefox Add-ons, a service with an API token. The agent never asks you for a password in the chat. It asks with an **Add an account** card.

## Where the card is

- In the **Work** panel, under **Approvals**.
- Or, when a task started from the chat asked for it, in that task's progress panel.

## What the card says

- what it is and **Why** it is needed, and **For** which work,
- **Site** - the address the account will be bound to,
- **Kind** - a website's sign-in, Chrome Web Store, Firefox Add-ons, or an API token,
- **It may** - for example "Sign in and look - no click needed", or "Send, upload and publish - each time with your click",
- **If you add it** - what happens next,
- when the card **Expires**.

## Adding it

1. Press **Add it here**. A small form opens in the card.
2. Fill it in. What it asks depends on the kind:
   - a website: a name, user name or email, password, and (optional) an authenticator secret;
   - Firefox Add-ons: the add-on id and the two API keys (the card links to where to get them);
   - Chrome Web Store: the extension's item id and your publisher ID (the card links to where to find it); then Google's own page opens in your browser - sign in and press Allow;
   - an API token: the token, and optionally its header.
3. Press **Add the account** (or **Sign in with Google and add**).

The card then says "✓ Added". If something is wrong, it says what, and you can try again.

**Decline** says no, and the work is told.

## Good to know

- What you type here goes to the app alone, never to an agent or a model.
- For the Chrome Web Store no password is kept, and only the Web Store is allowed - nothing else of your Google account.
- If the agent asks while it is using your screen, the card says to add it in Approvals once the screen is yours again.
- Accounts you added are kept in Settings > Accounts.
