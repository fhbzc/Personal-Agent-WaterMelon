---
id: settings-accounts
title: Settings, Accounts - accounts the agent may sign in with
summary: Accounts are added by you alone, each bound to one site and to what you tick. Passwords and tokens go into your system's keychain and the agent never sees them; every sign-in, send, post, delete, invite or share still waits for your click, and the agent never pays.
places:
  - main:settings|[data-settings-view="accounts"]
  - main:settings|#accounts-card
settings: []
---
## What it is for

Some work needs the agent to sign in somewhere - to publish a browser extension, to post on a site you use, to call an API. You give it an account here, for that one site only.

## Adding an account

1. Open **Settings > Accounts**.
2. Under **Add an account**, pick the kind:
   - **A website** - its sign-in page address, user name or email, password, and an authenticator secret if it has one.
   - **Chrome Web Store** - your extension's item id and your Publisher ID; then **Allow on Google and save** opens Google's own page to allow it. No password.
   - **Firefox Add-ons** - the add-on id and the API key pair from the Developer Hub.
   - **An API token** - the site it is only for, the header (Authorization by default) and the token.
3. Give it a **Name**, for example "My Chrome developer account".
4. Tick what the agent may do: **Sign in and look**, and/or **Send, upload and publish**.
5. Press **Save the account**. What was kept is said back at the top, plainly: the site it is bound to and what the agent may do.

The agent can also ask for an account it needs: an "Add an account" card appears in Approvals, and what you type there goes to the application alone, never to the agent.

## Your accounts

Each account shows its site, what it may do, its kind, and how many times and when it was last used. Tick or untick its permissions in place, or press **Take off** to remove it. A Chrome Web Store account's Publisher ID can be changed in place.

## The rules

- Each account is only for the site you gave it.
- Passwords, keys and tokens are kept in your system's keychain; the agent never sees them.
- Each sign-in, and each send, post, delete, invite or share, waits for your click in the side panel's Approvals. For a key or token, each use waits for your click.
- The agent never pays, and no bank, payment or other finance account can be added.

## Commands you always allow

Below the accounts, **Commands you always allow** lists each exact command, and the folder it runs in, that you allowed for good from an approval card. They run as you, with your own sign-ins on this computer, without asking. Press **Take away** to have one asked again.
