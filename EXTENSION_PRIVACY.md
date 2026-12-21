# Personal Agent WaterMelon - browser extension privacy policy

*As of 21 December 2026 (extension version 0.0.16).*

The Personal Agent WaterMelon browser extension (Chrome, Firefox) connects your
browser to the Personal Agent WaterMelon app on the same computer. It keeps what
you read and write on the web for your own agent, so that the agent knows what
you are working on. It reads and fills a form when you ask the agent to in its
chat, and changes a passage you are writing when you ask for that. It also fits
a page beside the app's side panel. It has no right-click
menu: you give the app work in its own chat.

## What it reads, and when

From version 0.0.9 it reads **every website** you open in a normal window, except
the ones listed under "What it never reads". It reads the whole page, not just
the part on screen:

- **Mail in Gmail and Outlook on the web:** the open thread's subject, and each
  mail's sender, time and full text. It reads the names of attachments, not the
  attachments themselves.
- **Mail lists** (an inbox, a folder or a search) in Gmail (from 0.0.14), and in
  Outlook, QQ Mail, 163, 126, yeah.net and Yahoo (from 0.0.15): each mail's
  sender, subject, opening words and time, and whether it is unread. From 0.0.15
  the sender's email address is read too.
- **ChatGPT, Claude and Gemini:** the whole conversation, your messages and the
  answers. It reads it once each answer has finished.
- **GitHub (page by page from 0.0.16):** an issue's, a pull request's or a
  discussion's conversation; a repository's description, topics and README; lists
  of issues, pull requests and Actions runs; a run's status, jobs and
  annotations, and the last lines of a failed step's log; the text of a file you
  open, up to 20,000 characters; a folder's entries; commits; the lines a pull
  request or a commit changes; releases. Any other GitHub page is read as its
  main text. This includes private repositories, when you open them.
- **Notion and Slack on the web:** the main text, its comments and its
  discussion.
- **Google Docs (from 0.0.10):** the document's name and its outline. Google Docs
  draws a document's words as a picture, so the page itself does not hold them.
  The extension gets them from the document's own "Download as plain text" link
  instead, using your own sign-in. It does this when you open the document, and
  at most every three minutes after that while you have it open. This only reads
  the document. Nothing is typed, clicked or saved in it. If downloading is
  turned off for that document, only its name and outline are kept. In a
  Google Workspace account, your organisation's admin may see these downloads in
  its audit log.
- **Overleaf (from 0.0.10):** the project's name, the file you have open, that
  file's outline, and the text of the compiled PDF preview. It **never** reads the
  editor where you type the LaTeX source.
- **Google Forms (from 0.0.15):** the form's text as the page shows it, each
  question with its options, and which option you chose. What you type in its
  boxes is not kept.
- **Any other page:** its main text, after you have had the page in view for ten
  seconds. From 0.0.15, a page you reached from another page of the same site,
  such as the next page of a form or the page after you submit it, is read when
  you leave it, if it was on screen for at least a second.
- **Choices on a form (from 0.0.15):** which option is chosen on a form or
  elsewhere on a page, such as a radio button, a checkbox or a list, with the
  question it answers, by the page's own words. The page is read as soon as you
  choose, without waiting ten seconds. What you type is never kept.
- **What was on your screen (from 0.0.14):** as you scroll, which part of the
  page's text was in view.

When a page changes, only the new or changed part is read again. The same part
is never sent twice.

## What it never reads

- **Private (incognito) windows.** The extension does not run there at all.
- **Private mode.** While the app is in private mode, only a page's address and
  title are kept. The page's text and its mail or chat content are thrown away
  before anything is stored. The extension also stops reading pages for a while.
- **Your private addresses and privacy folders**, as you set them in the app.
  Nothing of those pages is kept.
- **Sites that ask for privacy.** A site that sets the `agent-private-mode`
  signal is never read.
- **Banks, payment services and brokerages.** These sites are never read. They
  are known by a list of their addresses and by signs on the page itself, such
  as "online banking" in the title or a box for a card number.

## What it never keeps

- **Anything typed in a box:** a password, a search, or a message or mail you are
  still writing. When the extension reads a page, it leaves its boxes out. The one
  exception is a file you open on GitHub: the site keeps the file's text in a
  read-only box, where nothing can be typed. On a form, only the options chosen
  are kept, as above. Boxes are looked at only when you ask the agent in its chat
  to fill in a form or change a passage (both below).
- **Card numbers, ID numbers, passwords and one-time codes.** If any of these
  appear in a page's text, they are cut out before the text is sent.

## Forms, from the app's chat

When you ask the agent in its chat to fill in a form:

- The extension reads the form on the page in front of you: each box's label,
  type, choices, whether it is required, and its hint. It also reads which page
  of the form you are on. It does not read what secret boxes hold.
- It fills the boxes with the answers the agent drafted. It can attach a file
  from your computer only if you named that file in the chat.
- A list at the top of the page shows what was filled, what is missing and what
  the agent was unsure of.
- If you ask, it presses **Next** or **Continue** to move between the form's
  pages.
- It **never** presses the final submit, send, pay or delete button. It never
  fills a password, a card number or an ID number.

## Changing a passage you are writing, from the app's chat (from 0.0.12)

When you ask the agent in its chat to change some words you are writing on a web
page, such as a sentence in an email draft:

- The extension looks for those exact words in the text boxes of the page in
  front of you, and types the new words over them. Ctrl+Z undoes it.
- It tells the app what it did: the name of the box, and the words just before
  and after the change.
- If the words are in no box, in more than one, or more than once, it changes
  nothing and tells the app why, with the names of the page's boxes.
- It only types. It **never** presses a button, sends or submits. It never
  touches a password box, a private window or a site that asks for privacy.

## Seeing and deleting what was kept

The extension's icon is marked on a page it has read. Click the icon to see what
was kept of that page, and to delete it. In the app, **Settings > Privacy >
Kept from your browser** lists everything that was kept. You can search it, and
delete one page or everything from a site.

## Where it goes

- To the **Personal Agent WaterMelon app on your own computer**, through the
  browser's native messaging. It is never sent over the network.
- The extension makes one request of its own: a Google Doc's plain-text
  download, from Google, for the document open in your tab (see above). Nothing
  is sent to Google in it except the request itself, with your sign-in.
- The app is told of each page as soon as it is read. If the app is not running,
  what was read waits on your computer until the app starts.
- **Nowhere else.** The extension sends nothing to its developers or to anyone
  else. There is no analytics, advertising or tracking.
- What the app then does with it is up to the app, on your computer, as you have
  set it up. This includes any AI model provider you chose for it.

## How long it is kept

The app keeps what was read in its own database on your computer. **After 30
days, the original text is replaced by a short summary.** The summary is written
by the AI model you chose for the app. Pages too small to need a summary keep
only their title. You can delete any of it from the extension's icon at any time.

## What it tells the app by itself

When the browser starts, and every six hours while it runs, the extension tells
the app on the same computer that it is installed. It says which browser it is
in and whether it came from a store. The app's Settings use this to tell you if
the extension was paused or removed.

From version 0.0.11, when you switch to a tab or a window, or a tab opens a new
page, the extension tells the app that tab's **address and title**. Windows
tells the app only a window's title, so this is how the app knows which page you
are looking at. It is never sent for a private window, for a bank, payment or
brokerage site, or for one of your private addresses. The app keeps each page's
latest address by its title, on your computer.

## What the extension itself stores

- For as long as the browser runs: each tab's zoom from before the extension
  shrank it to fit beside the side panel, so that it can be put back.
- For as long as the browser runs: which records each tab's pages went to, so
  that its icon can show them to you.

## Permissions

- **Access to all websites** (`<all_urls>`): so that every site you use can be
  read for your own agent, except the ones listed above.
- **Native messaging:** to talk to the app on the same computer.
- **Storage:** for the zoom and the records described above, for the browser's
  session only.
- **Alarms:** to tell the app every six hours that the extension is still
  installed.

## Questions

Open an issue at
<https://github.com/fhbzc/Personal-Agent-WaterMelon/issues>.
