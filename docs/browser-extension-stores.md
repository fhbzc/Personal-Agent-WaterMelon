# Putting the browser extension in the stores

The user, 2026-11-02: "你帮我在chrome和firefox上都release 这个extension吧".

The extension belongs to the agent alone - it talks only to the Personal
Agent WaterMelon app on the same computer. Its privacy policy is
`EXTENSION_PRIVACY.md`, at the root of the repository.

Uploading, paying and signing in are the user's, with their own developer
accounts. Everything else is here: the packages, the words for each listing,
and what changes in the agent once a store gives the extension its id.

## 1. The packages

```
python -X utf8 scripts/package_extension.py
```

Makes, in `dist/browser_extension/`:

| File | For |
|---|---|
| `personal-agent-watermelon-chrome-edge-<version>.zip` | Chrome Web Store, Microsoft Edge Add-ons |
| `personal-agent-watermelon-firefox-<version>.zip` | addons.mozilla.org (AMO) |
| `icon-128.png` | the listing's icon |

The Chrome/Edge package has no `key` (a store refuses one and gives its own
id). The Firefox one declares that nothing is collected
(`data_collection_permissions: none`): what it reads of a page goes to the
agent on the same computer, by native messaging, and nowhere else.

## 2. The order

1. **Chrome: upload first, publish later.** Upload the package as a new item
   and do not submit yet. The dashboard then shows the item's **ID** (32
   letters).
2. **That ID goes in the agent**: `STORE_IDS` in
   `personalized_agent/platform_layer/browser_extension.py`. The agent's host
   answers only the ids it names - without it, the store's extension cannot
   reach the agent. The same for Edge's id, if it is listed there too.
3. **A release of the agent** with that id (and with the Firefox sign-in fix
   of 2026-11-02 - without it the box never opens in Firefox). The release
   also puts `EXTENSION_PRIVACY.md` in the public repository, where the
   stores' privacy policy link points.
4. **Submit both for review.** Firefox's id is fixed
   (`delegate@personal-agent-watermelon`), so its submission does not wait for
   anything but the release.

## 3. Chrome Web Store

Developer dashboard: <https://chrome.google.com/webstore/devconsole> - a
one-time registration fee of US$5.

- **Publisher name**: Personal Agent WaterMelon
- **Contact email**: the user's own address - the extension is the agent's, not the
  society website's (the user, 2026-11-02). As a non-trader it is usually not shown on
  the listing.
- **Category**: Productivity (Tools)
- **Language**: English (the extension carries 2 languages, English and Chinese)

**Summary** (132 characters at most) - from the package itself (its
`description`, in 2 languages, English and Chinese):

> Your Personal Agent WaterMelon in the browser: it keeps what you read on the web for your agent, and fills forms from its chat.

**Description** - the extension is the agent's place in the browser. FROM 0.0.8 NO DELEGATE
WORK ON ITS RIGHT-CLICK MENU (the user, 2026-11-23: "extension里这部分也要删除。全部在chat里说就行"):
work is given to the agent in its own chat. FROM 0.0.9 EVERY SITE READ AND KEPT FOR THE AGENT, AT
ONCE (the user, 2026-11-23: "浏览器extension做更aggresively的content retrieval"; "Scope: every";
"extension会实时把信息传给app"), and forms read and filled from the chat, Next pressed between pages -
never the final submit. FROM 0.0.10 GOOGLE DOCS AND OVERLEAF (the user, 2026-11-24): a Doc's name, outline
and its own plain-text download (its words are drawn on a canvas - background.js makes this one request,
to Google, with the user's sign-in); Overleaf's project, file open, outline and compiled PDF text - never
its editor.

> Personal Agent WaterMelon is a desktop agent that works for you on your own
> computer. This extension is its place in your browser: it helps the agent
> with the pages you have open.
>
> What it does:
> - **Keeps what you read and write on the web for your agent** - a mail
>   thread in Gmail or Outlook, your conversations with ChatGPT, Claude and
>   Gemini, the discussion on GitHub, Notion and Slack, a Google Doc, an
>   Overleaf project's compiled PDF (never its editor), and the main text of
>   other pages - so the agent knows what you are working on. Each page is
>   handed to the agent on your computer as it is read.
> - **Fills a form from the agent's chat** - it reads the form, fills the
>   boxes the agent drafted, lists what is missing or unsure, and presses Next
>   between pages if you ask. It never presses the final submit, send, pay or
>   delete.
> - **Fits pages beside the agent's side panel** - a page's full screen, and
>   its zoom, made to fit the room the pinned panel leaves.
>
> Private by design:
> - What it reads goes to the agent on your own computer, through the
>   browser's native messaging - not over the network, and not to us.
> - Never in a private window, in the agent's private mode (only the address
>   and title then), at your private addresses, or on bank, payment and
>   brokerage sites.
> - Never what you type in a box; card numbers, ID numbers and codes cut out.
> - The icon marks a page that was read; click it to see what was kept and
>   delete it. After 30 days the agent keeps only a summary.
> - No analytics, no tracking.
>
> Requires the Personal Agent WaterMelon app:
> https://github.com/fhbzc/Personal-Agent-WaterMelon/releases

**Screenshots**: at least one, 1280×800 (or 640×400) - a form filled by the
agent, outlined, and a page beside the pinned side panel.

**Privacy practices** tab:

- **Single purpose**: Connects the browser to the user's Personal Agent
  WaterMelon desktop app on the same computer, so that the agent knows what the
  user reads and writes on the web, can fill a form for the user to check, and
  can fit pages beside its side panel.
- **Site access (0.0.9) - the justification for `<all_urls>`**: the agent is
  the user's own assistant for everything they do on their computer; the user
  chose that every site is read (2026-11-23: "Scope: every"), so a content
  script on every page (`capture.js`) reads its main text - a mail thread, a
  conversation with an AI assistant, a discussion - and hands it at once to the
  user's own agent on the same computer through native messaging. It leaves the
  computer for nowhere. Never read: private windows (`incognito: not_allowed`),
  the agent's private mode (address and title only), the user's private
  addresses, sites asking for privacy (`agent-private-mode`), banks, payment
  services and brokerages. Never kept: anything typed in a box, card numbers,
  ID numbers, passwords and codes. (0.0.10) On Google Docs, whose words are drawn on a canvas, the
  background script reads the open document's own plain-text download
  (`docs.google.com/document/d/<id>/export?format=txt`, which redirects to
  `docstext.googleusercontent.com`) with the user's sign-in - only for the
  document the asking tab shows, never in a private window or private mode, at
  most every three minutes; a plain read, nothing typed or saved. On Overleaf
  it reads the project's name, the file open, its outline and the compiled
  PDF's text layer - never the source editor. A browser pauses an installed extension when an update asks for
  this, until the user allows it. In Firefox the user grants the site access on
  the extension's page (MV3 host access is optional there).
- **Permission justifications**:
  - `nativeMessaging` - talks to the Personal Agent WaterMelon app on the
    same computer.
  - `alarms` - says to the agent on the same computer, every six hours while the
    browser runs, that it is still installed - so the agent's Settings can tell
    the user when it was paused or removed.
  - `storage` - remembers, for the browser's session only, each tab's zoom
    from before it was fitted beside the side panel, to put it back.
  - `host_permissions: <all_urls>` (0.0.9) - see Site access above.
  - `action` (0.0.9, no permission) - the icon's mark on a page read (no popup
    from 2026-12-21).
  - (No `contextMenus`, `activeTab` or `scripting` from 0.0.8: only Delegate
    work's menu asked for them.)
- **Remote code**: No.
- **Data usage** (0.0.9): Website content (pages' main text), Personal
  communications (mail threads, conversations with AI assistants, discussion
  sites), and Web history (the addresses and titles of the pages read). Kept by
  the user's own agent on the same computer; after 30 days only a summary.
  Certify: not sold to third parties; not used or transferred for purposes
  unrelated to the single purpose; not used to determine creditworthiness or
  for lending.
- **Privacy policy URL**: https://github.com/fhbzc/Personal-Agent-WaterMelon/blob/main/EXTENSION_PRIVACY.md

## 4. Firefox (addons.mozilla.org)

Developer hub: <https://addons.mozilla.org/developers/> - a Mozilla account;
no fee.

1. **Submit a New Add-on** > **On this site** (listed).
2. Upload the Firefox package. It is validated at once.
3. **Source code**: No - the extension's code is not minified, bundled or
   generated.
4. Listing:
   - **Name**: Personal Agent WaterMelon
   - **Summary** (250 characters at most): the Chrome summary above.
   - **Description**: the Chrome description above.
   - **Categories**: Other (or Productivity).
   - **Support email**: the user's own address (or none - the support site is the
     repository's issues)
   - **Homepage**: https://github.com/fhbzc/Personal-Agent-WaterMelon
   - **Privacy policy**: the text of `EXTENSION_PRIVACY.md`
5. Submit for review.

## 5. Microsoft Edge

FROM THE CHROME WEB STORE (the user, 2026-11-29: "edge也要有按钮，导入chrome商店链接"):
Settings has an Edge row; its Install makes the agent known to Edge (Windows:
`HKCU\Software\Microsoft\Edge\NativeMessagingHosts`; macOS:
`~/Library/Application Support/Microsoft Edge/NativeMessagingHosts`) and opens
the Chrome Web Store's page in Edge. Edge asks once to allow extensions from
other stores; the extension keeps the Chrome store's id, which the host
answers already. Nothing to upload for Edge.

Its own store, Edge Add-ons, only if wanted later (Partner Center:
<https://partner.microsoft.com/dashboard/microsoftedge/>, the same package):
it gives another id - upload without submitting, put the id in `STORE_IDS`
and its page in `EDGE_STORE`, release the agent, then submit. Both installed
in one Edge would read each page twice.

## 6. After they are listed

- `STORES` in `browser_extension.py`: each store's page, so Settings > General
  links to the store instead of "Load unpacked".
- THE EXTENSION HAS ITS OWN VERSION (`EXTENSION_VERSION` in
  `browser_extension.py`, first 0.0.1), not the agent's. The agent's updates
  leave the extension alone: it is uploaded again only when it changes
  itself - its files, its manifest, its words. Then: raise
  `EXTENSION_VERSION` (a store takes only a higher one), package again, upload
  to each store, submit. The stores update the users' browsers by themselves.
- What the extension and the agent say to each other only grows - fields
  added, none taken away or changed - so an older agent and a newer
  extension, or the other way round, still work together.
