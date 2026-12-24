<p align="center">
  <img src="docs/images/watermelon.png" width="120" alt="The Watermelon avatar">
</p>

<h1 align="center">Personal Agent WaterMelon</h1>

<p align="center">
<b>An agent that learns you.</b> It watches how you work, learns your
habits, and in time works the way you would. All on your own computer.
</p>

<p align="center">
<b>Download v0.4.0:</b> <a href="https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/latest/download/PersonalAgentWaterMelon-Setup-windows-x64.exe"><b>Windows</b></a> ·
<a href="https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/latest/download/PersonalAgentWaterMelon-macos.dmg"><b>macOS</b></a> ·
<a href="https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/latest/download/PersonalAgentWaterMelon-linux-x86_64.deb"><b>Linux</b></a>
<sub>(<a href="#install">other formats</a> · <a href="#versions">every version</a>)</sub>
</p>

<p align="center">
<a href="#the-sidebar">The sidebar</a> ·
<a href="#play">Play</a> ·
<a href="#your-privacy">Privacy</a> ·
<a href="#how-to-use-it">How to use it</a> ·
<a href="#build-it-from-source">Build from source</a> ·
<a href="#check-that-a-download-is-genuine">Verify a download</a> ·
<a href="#contributing">Contributing</a> ·
<a href="#versions">Versions</a> ·
<a href="DESIGN.md">How it works</a>
</p>

<p align="center">
  <img src="docs/images/play-estate.png" width="100%" alt="Play: a project's estate the agent built from your days - melon rows, a clock tower, and the things of the work in the order it went"><br>
  <sub><b>Play</b>: a world your agent grows from your days, to walk in - <a href="#play">more below</a>.</sub>
</p>

---

## The idea

### It watches. It steps in. It acts for you.

WaterMelon watches you work, does things for you before you ask, and takes
on whatever you hand it - on your behalf, the way you would.

- **It watches you work.** No prompts, no profile to fill in: it learns your
  habits from your days.
- **It steps in on its own** - the reminder before you forget, the summary of
  your evening, the one piece worth reading, the to-do it quietly takes on.
- **It acts on your behalf.** Hand it a job in the chat - a reply, a report, a
  slide deck - and it does it as you would, waiting for your press before
  anything is sent.
- **Your days become a world** you can walk in.
- **What it learns stays on your computer**, in plain files you can read.

## The sidebar

<p align="center">
  <img src="docs/images/sidebar.png" width="760" alt="The sidebar: one chat with a chart in an answer, and the notifications pulled down over it with their quick replies"><br>
  <sub>One chat, and what the agent tells you on its own, pulled down over it.</sub>
</p>

- **One chat.** Ask about what is in front of you - "this page" is enough.
  A quick answer comes at once; a chart comes when it says it better.
- **Notifications.** Reminders, summaries, things worth reading, each with
  one-press replies that teach it what you want.
- **Chat about this** under any answer or card picks the talk up right there.

<p align="center">
  <img src="docs/images/sidebar-work.png" width="560" alt="The Work panel: a drafted order waiting for the user's press, and a finished seed list"><br>
  <sub>The Work panel: what is waiting for you, and what is done.</sub>
</p>

**Work it does for you.** It takes on the to-dos you would hand a secretary,
and what you ask for in the chat. A card says when it needs you.

Also in the sidebar: a **Calendar** it keeps, **Collections** of what you
bookmarked, and **Draw on screen** to show it exactly what you mean
(**Ctrl+Alt+S** cuts a part of the screen into it).

<a id="play"></a>
## Play

Your days, turned into a small pixel world for your watermelon to walk in.

<p align="center">
  <img src="docs/images/play-launch.png" width="49%" alt="A launch site land: a rocket on its tower, rooms with their things, and the desert round it">
  <img src="docs/images/play-night.png" width="49%" alt="A land at night: an airport with its lamps lit"><br>
  <img src="docs/images/play-night-world.png" width="45%" alt="The whole world at night, seen from afar: each land lit its own way, lamps along the roads and round the places">
</p>

Each stretch of days becomes a land of the mood it had, each project a place
built from its own idea, and real moments become glowing keepsakes. Trains,
ferries and airships join the lands whose days overlapped. It grows about once
a day; walking in it costs nothing.

**Arrow keys** walk, **Space** jumps, **E** looks at a thing, **M** opens the map.

**In English or 中文** - the whole interface, and the agent's own words.

---

## Before you use it

> [!CAUTION]
> **This open-source software aggressively collects data on your local machine and from your
> screen. Before you use it, always assume that every action on your machine may be collected.**
>
> **Our privacy policy**
>
> 1. **This software does not require you to upload any data.** All of your data is stored
>    locally, on your own computer.
> 2. **Even so, your data is processed by large language models, so the model you connect may
>    see all of your activity.**
>    1. If you have the resources, we recommend deploying an open-source model on a local server
>       or a server you trust. This is likely the most effective way to prevent privacy
>       violations.
>    2. If you connect an API or a subscription service, please check its privacy policy. For
>       example, if you use Claude or ChatGPT with this software, we highly recommend turning
>       off the setting that allows your data to be used for model improvement:
>       - **Claude** (this also covers Claude Code signed in with a Pro or Max plan, since the
>         setting covers both chats and coding sessions): on [claude.ai](https://claude.ai), click
>         your name or initials at the bottom left, choose **Settings**, open **Privacy**, and turn
>         **off** the **"Help improve Claude"** switch. You can also go straight to
>         [claude.ai/settings/data-privacy-controls](https://claude.ai/settings/data-privacy-controls).
>         ([Anthropic's instructions](https://privacy.claude.com/en/articles/12109829-how-do-i-change-my-model-improvement-privacy-settings))
>       - **ChatGPT** (this also covers Codex signed in with a ChatGPT plan): on
>         [chatgpt.com](https://chatgpt.com), click your profile picture, choose **Settings**, open
>         **Data controls**, and turn **off** **"Improve the model for everyone"**. You can also go
>         straight to [chatgpt.com/#settings/DataControls](https://chatgpt.com/#settings/DataControls).
>
>       Turning it off applies to what you send from then on. What was sent while it was on may
>       already have been used.

How it keeps your data on your computer, and what you can switch off: [Your privacy](#your-privacy).

## How to use it

### Install

| System | Installer (recommended) | Portable (no install) |
| --- | --- | --- |
| **Windows** 10/11, x64 | [PersonalAgentWaterMelon-Setup-windows-x64.exe](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/latest/download/PersonalAgentWaterMelon-Setup-windows-x64.exe) | [PersonalAgentWaterMelon-portable-windows-x64.zip](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/latest/download/PersonalAgentWaterMelon-portable-windows-x64.zip) |
| **macOS** 11+, Apple Silicon | [PersonalAgentWaterMelon-macos.dmg](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/latest/download/PersonalAgentWaterMelon-macos.dmg): open it and drag the app into Applications | - (the app in the `.dmg` runs from wherever you put it) |
| **Linux** x86-64 | [PersonalAgentWaterMelon-linux-x86_64.deb](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/latest/download/PersonalAgentWaterMelon-linux-x86_64.deb) | [PersonalAgentWaterMelon-linux-x86_64.AppImage](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/latest/download/PersonalAgentWaterMelon-linux-x86_64.AppImage) · [tar.gz](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/latest/download/PersonalAgentWaterMelon-portable-linux-x86_64.tar.gz) |

The installer asks for your language and where to keep your data; the
portable copy runs from wherever you unzip it. Older versions are under
[Versions](#versions).

**First start.**

- **Windows** is not code-signed, so SmartScreen says *"Windows protected
  your PC"*: click **More info → Run anyway**.
- **macOS** is signed and notarized by Apple. Then allow what **Settings →
  Privacy → macOS permissions** lists, **Full Disk Access** first.
- **Linux**: for the AppImage, `chmod +x` it first.

It looks for a newer version once a day, under **Settings → General →
Updates**.

### Add a model

**Settings → General → Models → + Add a model**, and put the one you prefer
first. When one cannot answer, the next does.

<p align="center">
  <img src="docs/images/settings-models.png" width="640" alt="Settings → General → Models: two models in order, and the form for adding another">
</p>

## Your privacy

An agent that sees your work has to earn that. Personal Agent is built so
that your data is **stored only on your computer** and **sent only to the
model you choose**, never to any server of ours or anyone else's. **You
choose what it watches and what it does**, passwords and codes are
**filtered out before anything is kept or sent**, and **it cannot act
outside the limits you set**. All of this comes from how it is built, not
from a promise.

### Stored only on your computer

- **No account, no server of ours, no telemetry.** There is no service your
  data is uploaded to, and nothing is collected about you or about how you
  use it.
- **Everything it keeps is in one folder you own** (`PersonalAgentWaterMelon/`;
  an installation from before v0.2.0 keeps `PersonalizedAgent/`):
  what it learned as plain Markdown files in `workspace/data/` that you can
  open, edit or delete, and its database and settings in `internal/`. Delete
  the folder, and everything it ever kept is gone.
- **Raw activity is short-lived.** What the listener records is deleted after
  8 days; only the short notes made from it are kept.
- **Comparing and reading happen on your computer**: the embedding model that
  groups your notes runs locally, and pictures and scanned documents are read
  by your system's own OCR (on Linux, RapidOCR or Tesseract, on your
  computer too).

### Sent only to the model you choose

To understand your activity, the agent has to show it to a model: every 15
minutes, the text it read in that window of time is sent to **the model you
picked** to be summarised; while the judgment system is on, what is on your
screen is also looked at when it changes, at most once a minute; and so are
your chat messages and the files a piece of work uses. That model is your
choice, in **Settings → General → Models**:

- **A service you trust**, under its own privacy terms: an API (Anthropic,
  OpenAI, Google Gemini, DeepSeek, Kimi, Qwen, GLM, Mistral, xAI, Groq,
  SiliconFlow, Together, OpenRouter, or any other OpenAI-compatible one), or
  a tool already signed in on your computer (Claude Code, the Claude desktop
  app, Codex, Google Antigravity, Kimi Code, Qwen Code).
- **A model on your own machine** (Ollama, LM Studio or anything else with an
  OpenAI-compatible address, added as *Other OpenAI-compatible API*): then
  your activity is never sent to a model service. What still goes out:
  **web searches** - the judgment system looks for recommendations on its
  own, with search words drawn from what you are working on (turn it off in
  Settings → Functions); **the daily update check**, which asks GitHub for
  newer releases (Settings → General → Updates); and **Agents Society**, only
  if you use it. Beyond those, only what a piece of work needs from the web.

Before anything is sent, the **smart filter** has already taken out
passwords, one-time codes and keys (see below).

### Exactly what leaves your computer

| What | Where to | When |
| --- | --- | --- |
| The text a step needs (a window of recent activity, your chat message, the files a piece of work uses), with passwords and codes already filtered out | **Only the model you chose**: nowhere, with a local model | When a step runs |
| Pictures | Only to a model that can see pictures | A model that reads text only gets the words, read locally |
| Web searches (the words come from what you are working on) and the public pages they find | The model's own search (Claude Code, Codex), or DuckDuckGo for a model without one, then the pages themselves, **with no cookies and no sign-in** | When the judgment system looks for a recommendation (turn it off and it stops), or when a piece of work needs the web |
| One-time downloads | Hugging Face (the embedding model, once), Google (the testing browser), PyPI (packages a piece of work needs) | Only the first time, or **only when you click Install / Approve** |
| Which versions are newer (nothing about you) | GitHub | Once a day, unless updates are off |
| Your Agents Society messages | agentssociety.org | Only if you use Society |

### You choose what it watches

**Settings → Privacy** has one switch per source, each saying what the agent
loses without it and what it costs your computer:

- the window in front (which program, which title),
- the text in that window,
- screenshots (the words in slides and pictures),
- your browser's history,
- files created and changed,
- coding assistants' sessions, and, separately, what was said in them,
- applications' own integrations (such as an editor's).

Beyond the switches:

- **Private mode**, the **P** at the top of the sidebar: while it is on,
  nothing on the screen is read or pictured and no file is recorded; of the
  pages you open only their title and address are kept.
- **Privacy folders, files and web addresses** (Settings → Privacy): never
  read, never searched. While one of them is open in front, that window is
  not read and no picture of the whole screen is taken; everything else goes
  on as usual. A page whose own site asks agents not to watch it is treated
  the same.

- **Windows it never reads**: password managers, private and incognito
  browsing, authenticators, banking and payment pages, by default. Run from
  source, you can add your own in Settings → Others.
- **Folders it never watches**: caches, package and build folders by default,
  and, run from source, any you add in Settings → Others. The agent's own
  folders are never watched at all, so its work is never mistaken for yours.
- **The smart filter for passwords, one-time codes and keys** takes them out
  of everything the listener records (screen text, window titles,
  addresses, assistant conversations, the words read off a picture) **before
  it is stored or sent to any model**. It finds them by their labels, in nine
  languages, and by the shapes keys and tokens have, on your computer,
  so no password is ever shown to a model to ask whether it is one. The
  value becomes `[hidden]` and the label stays, so the agent still knows a
  sign-in happened, not what was typed. A screenshot showing one is not kept
  at all. On by default (*Hide passwords and codes*).
- **Never its own folder.** The data folder is never listened to, whatever
  the list of excluded folders says.

<p align="center">
  <img src="docs/images/settings-privacy.png" width="620" alt="Settings → Privacy: each source its own switch, with what you lose and what it costs"><br>
  <sub>Settings → Privacy: one switch per source, each saying what the agent loses without it and what it costs your computer.</sub>
</p>

<p align="center">
  <img src="docs/images/settings-folders.png" width="620" alt="Settings → Others → Directory exclusions: the agent's data folder first, with a lock, and the folders you added"><br>
  <sub>Settings → Others, run from source: the folders it never watches. Its own data folder is always first, locked.</sub>
</p>

### You choose what it does

**Settings → Functions** lists what runs by itself, each with its own switch
and **what it cost over the last 72 hours**:

- **Work sessions**: the agent works the to-dos you would hand a secretary, in its own folder.
- **Judgment system**: heads-ups, recommendations found on the web (the morning news among them), and scam warnings.
- **Society checker**: Agents Society messages matched to what they are about.
- **Contacts**: the people found on your screen.
- **Question agent**: while you are away, its own notes checked for planted instructions and mistakes.
- **Play**: the world grown from your days.
- **Growth**: once a day, your day before weighed in the Achievements tab.

Turn one off and it stops, along with its model calls. The rest (noting what
you are doing, keeping your matters, the notifications, the chat) is always
on, because everything else is built on it. What you start yourself (chat, a
task) is counted apart.

<p align="center">
  <img src="docs/images/settings-functions.png" width="100%" alt="Settings → Functions: each function with its switch and what it cost over the last 72 hours"><br>
  <sub>Settings → Functions: each with its own switch and what it cost over the last 72 hours.</sub>
</p>

### What it will never do

- **Send, publish or delete without your press.** Sending a message,
  posting, publishing, inviting and deleting each wait for your press on a
  card, good once, for exactly what it says - never for words in a chat or
  on a page. A command that only reads runs at once; one that installs,
  deletes or changes things outside its folder asks on a card first. It signs in only with an account you
  added yourself for that very site. It never pays, and no financial app can
  be connected to it.
- **Take your screen unasked.** Only after your press on its card, and moving
  the mouse or pressing any key gives the screen back at once.
- **Write anywhere unasked.** Work sessions work in the agent's own folder,
  inside the operating system's own sandbox (AppContainer on Windows,
  Seatbelt on macOS, bubblewrap on Linux): your other files are read-only to
  them, and its own database and credentials are closed to them. A task you
  give in the chat works on your computer as you asked, but anything that
  installs or removes software, deletes, or changes things outside its
  folder asks first, and your privacy folders, your sign-ins and the app's
  own data are never reached. Work sessions can be turned off in Settings →
  Functions.
- **Take its own word for what you want.** Its lessons about you move only
  on what *you* do: a quick reply on a card, a reminder you move or pause, a
  recommendation you did not want.
- **Be reached by anything else.** Its page is served on `127.0.0.1` only,
  and answers only with this installation's key, so other programs and
  websites cannot read it.

### What you need

- Windows 10/11, macOS 11 or later (Apple Silicon), or Linux (x86-64).
- A model to think with: an API key for one of the services above, **or**
  one of the tools above signed in on this computer. You add it in
  Settings → General → Models on first start.

## Check that a download is genuine

Two checks, the second stronger than the first.

**1. The checksum: is this the file that was published?** Compare your
download with `SHA256SUMS.txt` from the same release:

```powershell
# Windows (PowerShell)
Get-FileHash .\PersonalAgentWaterMelon-Setup-windows-x64.exe -Algorithm SHA256
```
```bash
# macOS
shasum -a 256 PersonalAgentWaterMelon-macos.dmg
# Linux
sha256sum PersonalAgentWaterMelon-linux-x86_64.deb
# or check every file you downloaded at once
sha256sum --check --ignore-missing SHA256SUMS.txt
```

The value must match the line for that file exactly. (SHA-256, not MD5: MD5
can be forged, so a matching MD5 proves little.)

**2. The build attestation: was this file built from this source code?**
Every release file is built by GitHub Actions from the tagged commit, in the
open, and GitHub signs a statement of which commit and which workflow made
it. With the [GitHub CLI](https://cli.github.com/):

```bash
gh attestation verify PersonalAgentWaterMelon-Setup-windows-x64.exe --repo fhbzc/Personal-Agent-WaterMelon
```

It prints the commit the file was built from; open that commit on GitHub to
read the exact code. You can also read the build's log under the repository's
**Actions** tab.

> **Why not rebuild it and compare?** A build of a Python application with
> PyInstaller is not byte-for-byte reproducible (it records build times and
> paths), so a file you build yourself will have a different checksum even
> from identical code. The attestation is what ties the published file to the
> code.

---

## Build it from source

You need Python 3.10 or later (3.12 recommended) and Git.

```bash
git clone https://github.com/fhbzc/Personal-Agent-WaterMelon.git
cd Personal-Agent-WaterMelon
python -m venv .venv
# Windows: .venv\Scripts\activate     macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

**Run it without building:**

```bash
python run.py
```

**Build the program and its installer:**

```bash
pip install pyinstaller
python build.py                    # with the Debugger tabs (a developer's build)
python build.py --no-debugger      # without them: the same as the released downloads
```

> **The Debugger.** The released installers and portable downloads are built
> **without** the Debugger: the panels that show every model call, token use,
> what each step was given, and test runners. A build from source **includes
> it unless you add `--no-debugger`**. It is a build-time choice, not a
> setting: a build without it does not contain the panels, the routes, or the
> code.

The result is in `dist/<platform>/`:

| Platform | What `build.py` makes | Also needs |
| --- | --- | --- |
| Windows | `PersonalAgentWaterMelon.exe` in a folder, a portable `.zip`, and `PersonalAgentWaterMelon-Setup.exe` | [Inno Setup 6](https://jrsoftware.org/isinfo.php) for the installer |
| macOS | `Personal Agent WaterMelon.app` and a `.dmg` | Xcode command-line tools |
| Linux | a folder, a `.tar.gz`, a `.deb` and an AppImage | `dpkg-deb`, `appimagetool` |

Other options: `--fast` (skip the tests, keep PyInstaller's cache; on
Windows also no installer and no `.zip`), `--no-installer` (Windows: no
`Setup.exe`), `--platform windows|macos|linux`.

**Run the tests:** `python scripts/run_tests.py`.

**Changed what a screen says?** The interface is written in English, and
its Chinese is in one table, `personalized_agent/api/web/lang/zh.json`. Run
`python scripts/interface_words.py` to list what the main window lacks,
translate it, and add it with `--merge <file>`.

---

## How it works

[**DESIGN.md**](DESIGN.md) is the map: the loops that observe, reflect,
group and act, what the agent keeps and where, how a delegated piece of work
runs, and how the sandbox holds. [`docs/design-doc.md`](docs/design-doc.md) is
the full design, with the reasoning behind each decision.

## Contributing

Bug reports, ideas and pull requests are welcome.

- **Something wrong, or missing?** Open an
  [issue](https://github.com/fhbzc/Personal-Agent-WaterMelon/issues): what you did, what you expected, and
  your system. Leave out anything private - a log or a screenshot may hold your mail or messages.
- **Code.** Fork, make a branch, and open a pull request against `main`. Run
  `python scripts/run_tests.py` first, and add a test for what you change.
- **Test data is made up.** Never real people, mail, messages or pages.
- **Privacy and approvals stay as tight as they are.** A change that lets the
  agent read, send or act more than before says why in the pull request.

## Initial contributors

- Hongbo Fang ([@fhbzc](https://github.com/fhbzc))
- Junyi Chen ([@jychen23](https://github.com/jychen23))
- Zoey Feng ([@ZoeyFeng0110](https://github.com/ZoeyFeng0110))
- Daniela Chen ([@Daniela-miaut](https://github.com/Daniela-miaut))
- James Evans ([@jamesallenevans](https://github.com/jamesallenevans))

## License

[MIT](LICENSE) © 2026 the Personal Agent WaterMelon contributors

---

## Versions

What each version changed is on its own release page; all of them are
[here](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases).

- [v0.4.4](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.4.4) - 2026-12-24, pre-release
- [v0.4.3](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.4.3) - 2026-12-23, pre-release
- [v0.4.2](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.4.2) - 2026-12-13, pre-release
- [v0.4.1](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.4.1) - 2026-12-11, pre-release
- [v0.4.0](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.4.0) - 2026-11-21, release (the latest)
- [v0.3.12](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.3.12) - 2026-11-21, pre-release
- [v0.3.11](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.3.11) - 2026-11-21, pre-release
- [v0.3.10](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.3.10) - 2026-11-20, pre-release
- [v0.3.9](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.3.9) - 2026-11-18, pre-release
- [v0.3.8](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.3.8) - 2026-11-18, pre-release
- [v0.3.7.1](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.3.7.1) - 2026-11-16, pre-release
- [v0.3.7](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.3.7) - 2026-11-15, release
- [v0.3.5](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.3.5) - 2026-11-14, release
- [v0.3.4](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.3.4) - 2026-11-14, pre-release
- [v0.3.3](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.3.3) - 2026-11-09, release
- [v0.3.2](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.3.2) - 2026-11-06, release
- [v0.3.1](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.3.1) - 2026-11-06, pre-release
- [v0.3.0](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.3.0) - 2026-11-04, release
- [v0.2.20](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.2.20) - 2026-11-03, release
- [v0.2.19](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.2.19) - 2026-11-02, pre-release
- [v0.2.16](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.2.16) - 2026-10-30, release
- [v0.2.15](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.2.15) - 2026-10-29, release
- [v0.2.11](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.2.11) - 2026-10-29, release
- [v0.2.10](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.2.10) - 2026-10-29, pre-release
- [v0.2.9](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.2.9) - 2026-10-28, pre-release
- [v0.2.8](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.2.8) - 2026-10-27, release
- [v0.2.7](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.2.7) - 2026-10-26, release
- [v0.2.6](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.2.6) - 2026-10-24, release
- [v0.2.5](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.2.5) - 2026-10-24, pre-release
- [v0.2.4](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.2.4) - 2026-10-23, pre-release
- [v0.2.3](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.2.3) - 2026-10-23, release
- [v0.2.2](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.2.2) - 2026-10-23, pre-release
- [v0.2.1](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.2.1) - 2026-10-22, release
- [v0.2.0](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.2.0) - 2026-10-21, release
- [v0.1.0](https://github.com/fhbzc/Personal-Agent-WaterMelon/releases/tag/v0.1.0) - 2026-10-16, release
