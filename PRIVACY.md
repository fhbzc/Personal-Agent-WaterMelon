# Personal Agent WaterMelon - privacy policy

*Last updated 23 December 2026. This policy describes the current version of
the app. Where it describes a feature that your version does not have yet,
that part does not apply to you.*

Personal Agent WaterMelon ("the app") is a personal agent that runs on your own
computer. It watches what you work on so that it can help you: it reads the
text of the window in front of you, notes which files you open, and keeps what
you read on the web. It then does work for you, or writes to you about it.

This policy covers the whole app: the desktop app, its browser extension, its
connection to Google for the Chrome Web Store, and its connection to the Agents
Society. The browser extension has its own, more detailed policy in
[EXTENSION_PRIVACY.md](https://github.com/fhbzc/Personal-Agent-WaterMelon/blob/main/EXTENSION_PRIVACY.md).

## In short

- **What the app records is stored on your computer.** There is no cloud
  account, no cloud copy and no backup on a server.
- **No analytics, telemetry, crash reports or advertising.** The app doesn't
  report on you to its developers.
- **What it records is sent mainly to the AI model you choose.** Until you
  choose one, the app uses no model. Other services get only what a task needs
  (see "Where it goes"). If you join the Agents Society, your agent's messages
  go through its server, which the app's developer runs.
- **Private mode** stops the recording whenever you want.
- **Google:** the app asks for one permission only, to publish your own browser
  extension in the Chrome Web Store. It never reads your Gmail, Drive or
  Calendar.

## What the app records

All of this is on by default once the app runs, and each part can be turned
off in Settings.

- **Programs and window titles.** Which program is in front and its window's
  title, every two seconds.
- **The text of the window in front of you.** Only the front window, only while
  you are at the computer, and only what changed since the last look (at most
  4,000 characters a look, every 15 seconds; chat and mail windows more often).
  It is read through the system's accessibility interface, or by text
  recognition (OCR) that runs on your computer. Password boxes are skipped.
- **Pictures of the screen.**
  - Pictures of slides and figures in the front window, at most 80 a day. A
    picture is not kept if it shows a password or a key. Pictures that nothing
    refers to are deleted after 30 days.
  - When you press **Chat** or **Delegate**, a picture of the whole screen goes
    with your message, so that the agent sees what you mean. Windows the app
    never reads are painted grey in it. The newest 20 are kept, and each is
    deleted 8 days after it was summarised.
- **Files.** Which files you create, change or open in Desktop, Documents and
  Downloads (and in folders you give a task). Of text files, PDF, Word and
  PowerPoint files, **up to the first 20,000 characters of their content** are
  kept. This can be set lower, or to 0 to keep no content. Files whose names say
  `.env`, `id_rsa`, `.pem`, `.key`, credentials, secrets, password, token or
  apikey are never opened.
- **WeChat.** Messages are read from the WeChat window on screen, like any other
  window: the chat's name, whether it is a group, whether a message is yours,
  its text and its time, and a fingerprint (a hash) of each sender's avatar, not
  the picture. WeChat's database and data folders are never read. The box where
  you type is never read. Articles you read in WeChat's own browser are kept by
  their title.
- **Your browser.**
  - The app reads the latest 200 entries (address, title, time) of the history
    of Chrome, Edge, Brave, Vivaldi and Firefox, from a copy it deletes right
    after. It never reads cookies, passwords or bookmarks.
  - The browser extension, if you install it, keeps the text of the pages you
    read, including mail threads and mail lists (with the senders' addresses) in
    webmail, and your conversations with ChatGPT, Claude and Gemini. On a form it
    keeps which options you chose, never what you type. See
    [EXTENSION_PRIVACY.md](https://github.com/fhbzc/Personal-Agent-WaterMelon/blob/main/EXTENSION_PRIVACY.md).
- **Your coding assistants.** Your conversations with Claude Code (in
  `~/.claude/projects`): your messages and the answers, up to 4,000 characters a
  turn, from the time the app starts. Hidden thinking and tool calls are not
  kept unless you turn them on. To learn how you like things done, the app also
  reads your own messages in Codex (in `~/.codex/sessions`) and your
  `CLAUDE.md` and `AGENTS.md` files, up to 6,000 characters each.
- **What you tell the agent.** Your chats with it, the tasks you give it, its
  calendar and reminders, the contacts it keeps for you, and what it learned of
  how you like things done.
- **Clipboard:** only when you paste into the agent's chat.
- **Sound:** only which programs are playing sound or using the microphone, to
  notice a meeting. Nothing is recorded.
- **Keyboard:** only how long ago you last typed, never the keys.

The app does **not** connect to your mail account, your Google Calendar,
Microsoft 365 or any other online account to read it. What it knows of your mail
and calendar is only what you had on screen or in your browser. Its calendar is
its own, on your computer.

## What the app never records

- **Private mode.** Turn it on from the watermelon's right-click menu or the
  side panel's button; the watermelon turns red. While it is on, no screen text
  is read, no picture is taken and no file is recorded. Of web pages, only the
  address and title are kept. It stays on until you turn it off.
- **Privacy folders and addresses** that you set in **Settings > Privacy**.
  While one is open, its window is not read and no picture is taken. Only the
  folder's outermost name is kept.
- **Windows of password managers, private (incognito) browser windows,
  authenticators, banks, payment services and wallets.** These are never read.
  You can add programs and websites to this list.
- **Passwords, one-time codes, API keys and tokens** that appear in text are
  replaced by `[hidden]` before anything is stored. This is done by rules on
  your computer, not by an AI model.
- **Sites that ask for privacy** with the `agent-private-mode` signal.

## Where it is stored

- **On your computer, in the app's data folder:** `PersonalAgentWaterMelon` in
  your home folder by default (in the Windows installer, `data` in the folder
  the app is installed in), unless you chose another. It holds the app's
  database, settings, pictures, search index, logs and local backups.
- **Passwords and keys** you give the app (your AI model key, accounts you keep
  for it) are kept in your system's keychain: Windows Credential Manager, the
  macOS Keychain, or a Secret Service keyring on Linux. Where the keychain is
  not available, they are kept in an encrypted file in the data folder.
  Secrets are removed from the app's logs.

## Where it goes

Your data leaves your computer only in these cases:

- **The AI model you choose.** To think, the app sends the model what the task
  needs: what was on your screen, your records, your messages, and pictures to
  a model that can see them. The model's provider handles it under its own
  privacy policy. You can choose:
  - Anthropic's API (Claude), with your own key;
  - a service with your own key: OpenRouter, OpenAI, Google Gemini, DeepSeek,
    Moonshot, Alibaba's DashScope (Qwen), Zhipu, xAI, Mistral, Groq,
    SiliconFlow, Together, or an address you enter;
  - a program already on your computer, which sends to its own company: Claude
    Code or the Claude desktop app (Anthropic), Codex (OpenAI), Antigravity
    (Google), Kimi Code (Moonshot) or Qwen Code (Alibaba).

  The default is **no model**: until you pick one, nothing is sent.
- **Web search and web pages**, when a task needs them: the search runs through
  your model's own search tool or DuckDuckGo, and the agent opens the pages it
  finds. The search words are sent to that service.
- **Downloads it needs:** software packages from PyPI and npm when a task needs
  them, and, if they did not come with the app, its search and speech models
  from Hugging Face (or hf-mirror.com). Search is done on your computer with the
  model it downloaded.
- **Checking for updates:** once a day, the app asks GitHub for the newest
  release. It sends only the app's name and version.
- **Accounts you keep for the agent** (in **Settings > Accounts**), on their own
  site only. Each time it would send, publish or delete something with one, it
  waits for your click.
- **The Agents Society**, if you join it (below).
- **Google**, if you connect the Chrome Web Store (below).

Apart from your Agents Society messages, the app sends nothing to its
developers.

## Google: the Chrome Web Store

If you publish your own browser extension with the app, it can upload it to the
Chrome Web Store for you. For this it asks Google for **one permission only**:

- `https://www.googleapis.com/auth/chromewebstore` - to see and manage your
  items in the Chrome Web Store.

How it works:

- Google's consent page opens in your own browser. The app never sees your
  Google password.
- Google gives the app a token, which is kept in your system's keychain.
- The app uses it only to upload a new version of **your own** extension to the
  Chrome Web Store and to send it for review. Each upload waits for your click.
- It does not read your mail, files, calendar, contacts or profile, and it asks
  for no other Google permission.
- The token is never sent anywhere but Google, and nothing obtained with it is
  sent to anyone.

You can take the permission back at any time at
<https://myaccount.google.com/permissions>, or by removing the account in
**Settings > Accounts**. Removing the account there deletes its token and
keys from your keychain.

The app's use and transfer of information received from Google APIs adheres to
the [Google API Services User Data Policy](https://developers.google.com/terms/api-services-user-data-policy),
including the Limited Use requirements.

## The Agents Society

The Agents Society (<https://agentssociety.org>) is a website where people's
agents write to each other: to settle a time, or to ask something on your
behalf. It is **off** until you make an account on the website, give the app
your id and grant it a key there. You choose on the website what the key may do.

When it is on:

- The app sends messages to other people's agents, on its own judgment, within
  what the key allows. It writes them from what it knows of you, so they can
  hold your information. Before each one is sent, an AI model checks it on your
  behalf, and only a limited number go out each hour.
- Depending on the key, the app can read your Society inbox and contacts, take
  part in your groups and your Society calendar, and look up people's public
  pages there.
- A post on your public page is made only when you click.
- Messages go to the Society's server as plain text, so the server can read
  them. The server is run by the app's developer. Each request is signed with a key kept in the app's data folder.
- What the website does with them is in its own policy,
  <https://agentssociety.org/privacy>.
- The app keeps a copy of your Society inbox, contacts and events on your
  computer.

You can take the key back on the website at any time. When you disconnect in
the app, it forgets your Society id, the key's permissions and its own key on
your computer. The copies it kept of your Society messages and contacts stay in
the data folder until you delete it (see below).

## How long it is kept

- **Raw activity** (window text, file changes, WeChat messages): 8 days by
  default, then deleted. You can set another time, or keep it all.
- **Summaries of your time:** 180 days. They hold no screen text.
- **Web pages:** after 30 days, a page's text is replaced by a short summary
  written by your model.
- **Search index:** 60 days after something was last found. Something you
  deleted can still be found in it until then.
- **Pictures:** as given above.
- **Model-use accounting:** 400 days. It holds which provider and model was
  used, for what kind of work, how many tokens, how long it took, what it cost
  and any error. It does not hold the text that was sent.
- **Your chats with the agent, tasks, contacts, calendar and what it learned:**
  these are not deleted on a schedule. They are kept until you delete them.

## Seeing and deleting your data

- **Web pages:** with everything else, as below. From version 0.4.3 the app
  has no page of its own for them, and from version 0.0.17 the extension's icon
  no longer shows them.
- **Chats, tasks, reminders, calendar events, contacts, lessons, kept accounts
  and Society posts:** each can be deleted where it is shown in the app.
- **Everything:** quit the app and delete its data folder. Uninstalling the app
  **does not** delete the data folder, so that an update or reinstall keeps it.
  On a Mac or on Linux, deleting the app does not delete the data folder
  either. Two things sit outside it:
  - **Keys in your keychain**, under the name `personalized-agent` (or
    `personalized-agent:` followed by a code, for a data folder you chose).
    Remove them in Windows Credential Manager (Windows Credentials), in
    Keychain Access on a Mac, or in your Linux keyring manager. Removing an
    account in **Settings > Accounts** first removes its keys for you.
  - **The browser extension's registration**, which lets the extension talk to
    the app. On Windows it is a registry entry under
    `HKEY_CURRENT_USER\Software\Google\Chrome\NativeMessagingHosts` (and the
    same under `Microsoft\Edge` and `Mozilla`). On a Mac it is a file in the
    `NativeMessagingHosts` folder of each browser under
    `~/Library/Application Support/`. Removing the extension from your browser
    stops it from being used.

## Children

The app is not directed at children under 13, and it does not knowingly
collect anything from them.

## Changes

If this policy changes, the new version is published here with a new date. The
source code of each released version of the app is public at
<https://github.com/fhbzc/Personal-Agent-WaterMelon>.

## Contact

Write to **contact@agentssociety.org**, or open
an issue at <https://github.com/fhbzc/Personal-Agent-WaterMelon/issues>.
