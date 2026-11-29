# Personal Agent WaterMelon - browser extension privacy policy

*As of 29 November 2026 (extension version 0.0.11).*

The Personal Agent WaterMelon browser extension (Chrome, Firefox) connects your
browser to the Personal Agent WaterMelon app on the same computer. It keeps what
you read and write on the web for your own agent, so that the agent knows what
you are working on. It reads and fills a form when you ask the agent to in its
chat. It also fits a page beside the app's side panel. It has no right-click
menu: you give the app work in its own chat.

## What it reads, and when

From version 0.0.9 it reads **every website** you open in a normal window, except
the ones listed under "What it never reads". It reads the whole page, not just
the part on screen:

- **Mail in Gmail and Outlook on the web:** the open thread's subject, and each
  mail's sender, time and full text. It reads the names of attachments, not the
  attachments themselves.
- **ChatGPT, Claude and Gemini:** the whole conversation, your messages and the
  answers. It reads it once each answer has finished.
- **GitHub, Notion and Slack on the web:** the main text, its comments and its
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
- **Any other page:** its main text, after you have had the page in view for ten
  seconds.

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
  still writing. Boxes are not read at all.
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
