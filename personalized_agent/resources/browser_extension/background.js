/* THE AGENT'S BROWSER EXTENSION (platform_layer/browser_extension.py) - one
   extension, carrying the agent's parts in the browser.

   NO "DELEGATE WORK" ON THE RIGHT-CLICK MENU ANY MORE (0.0.8; the user,
   2026-11-23: "现在没有delegate work 这个按钮了，extension里这部分也要删除。全部在
   chat里说就行"): work is started by saying it in the chat. What is left is
   helping with the pages themselves:

   * what is read and written on every site, kept for the agent - pushed down
     one line as it is read (capture.js; 0.0.9, the user, 2026-11-23:
     "extension会实时把信息传给app"); the icon marks a page read;
   * a form's boxes filled, as the agent handed it over, or read and filled
     from the chat - Next pressed between its pages, never the final submit
     (fill.js);
   * a page's full screen beside the pinned side panel, and its zoom fitted
     to the room left (fullscreen.js, side.js);
   * the tab in front, its address and title, as the user turns to it (0.0.11;
     `sayFront`).

   All of it goes to the agent on this computer by the browser's native
   messaging - no network, no port. Nothing is sent anywhere else. The one
   request it makes itself (0.0.10; the user, 2026-11-24): a Google Doc's own
   plain-text download, from Google, for the document open in the tab - read
   with the user's sign-in, its words handed to the page's capture.js. */

const ext = globalThis.browser || globalThis.chrome;
const HOST = "com.watermelon.personal_agent";
/* SAFARI (platform_layer/safari_extension.py; the user, 2026-12-21: "你做吧"): its messages go one by one to the
   application the extension comes in, which hands them to the agent - no line kept open, so nothing comes down
   unasked: the chat's asks of the page are asked for (`safariAsks`). */
const SAFARI = /Safari\//.test(navigator.userAgent || "")
  && !/Chrome\/|Chromium\/|Edg\/|Firefox\/|OPR\//.test(navigator.userAgent || "");

function browserName() {
  const agent = navigator.userAgent || "";
  if (SAFARI) return "Safari";
  if (/Edg\//.test(agent)) return "Microsoft Edge";
  if (/Firefox\//.test(agent)) return "Firefox";
  if (/OPR\//.test(agent)) return "Opera";
  if (/Vivaldi/.test(agent)) return "Vivaldi";
  if (navigator.brave) return "Brave";
  return "Google Chrome";
}

/* HERE, IN THIS BROWSER: the agent told, so that its Settings show the
   extension installed in this browser. */
function sayHere() {
  // HOW IT WAS INSTALLED (0.0.2; the user, 2026-11-02: only the stores' one
  // counts as installed in the agent's Settings): "normal" from a store,
  // "development" loaded by hand - asked of the browser, no permission needed.
  let asking;
  try {
    asking = ext.management && ext.management.getSelf ? Promise.resolve(ext.management.getSelf())
      : Promise.resolve(null);
  } catch (_err) {
    asking = Promise.resolve(null);
  }
  // ITS OWN VERSION TOO (0.0.12; the user, 2026-11-30: "是不是也得告诉agent在哪些browser下现在已经安装了extension(和对应安装
  // 的版本？）"): what it can do is told to the chat's agent by it.
  asking.catch(() => null).then((self) => ext.runtime.sendNativeMessage(HOST, {
    type: "here", browser: browserName(), install: (self && self.installType) || "",
    version: (ext.runtime.getManifest && ext.runtime.getManifest().version) || "" }))
    .catch(() => { /* not connected yet: the agent's Settings say how */ });
}

/* HERE EVERY SIX HOURS, while the browser runs (0.0.2): a browser kept open
   for weeks would else be taken by the agent's Settings for one the extension
   was paused or removed in. "alarms" asks the user nothing - an update adding
   it is not held. */
const HERE_EVERY_MINUTES = 360;
function keepSayingHere() {
  try {
    if (ext.alarms) ext.alarms.create("here", { periodInMinutes: HERE_EVERY_MINUTES });
  } catch (_err) { /* said as it starts, and as it is used */ }
}
if (ext.alarms) ext.alarms.onAlarm.addListener((alarm) => { if (alarm.name === "here") sayHere(); });
ext.runtime.onInstalled.addListener(() => { sayHere(); keepSayingHere(); });
if (ext.runtime.onStartup) ext.runtime.onStartup.addListener(() => { sayHere(); keepSayingHere(); });

/* ONE LINE TO THE AGENT, KEPT OPEN (0.0.9; the user, 2026-11-23: "extension会实时把信息传给app"): each capture
   pushed down it as it is read, and the chat's asks of the page (`push`) coming up it unasked. Opened again a
   while after it closed - the agent not installed here, it stays closed. */
let line = null, lineAgainAt = 0;
const LINE_AGAIN_MS = 60000;
/* Each message's answer, in the order they were sent: the agent answers them one by one
   (native_host.serve). */
let lineWaiting = [];
function onLine(message) {
  if (SAFARI) {
    return Promise.resolve().then(() => ext.runtime.sendNativeMessage(HOST, message))
      .then((said) => (said && typeof said === "object" ? said : null), () => null);
  }
  return new Promise((resolve) => {
    try {
      if (!line) {
        line = ext.runtime.connectNative(HOST);
        line.onMessage.addListener((said) => {
          if (said && said.push) { onPush(said); return; }      // the chat's ask, not an answer
          const one = lineWaiting.shift();
          if (one) one(said);
        });
        line.onDisconnect.addListener(() => {
          line = null;
          const gone = lineWaiting;
          lineWaiting = [];
          gone.forEach((one) => one(null));
        });
      }
      lineWaiting.push(resolve);
      line.postMessage(message);
    } catch (_err) {
      line = null;
      resolve(null);
    }
  });
}
/* OPENED AS THE BROWSER STARTS, and again a while after it closed: the chat's asks reach the page only while it is
   open. A ping answers nothing that matters. */
function keepLineOpen() {
  if (line || Date.now() < lineAgainAt) return;
  lineAgainAt = Date.now() + LINE_AGAIN_MS;
  onLine({ type: "ping" }).then((said) => { agentPrivate = Boolean(said && said.private); });
}
/* WHETHER THE AGENT IS IN PRIVATE MODE, as its last answer said (native_host.py): then no page's words leave here. */
let agentPrivate = false;
if (ext.alarms) {
  try { ext.alarms.create("line", { periodInMinutes: 1 }); } catch (_err) { /* opened as it is used */ }
  ext.alarms.onAlarm.addListener((alarm) => { if (alarm.name === "line") keepLineOpen(); });
}
ext.runtime.onInstalled.addListener(keepLineOpen);
if (ext.runtime.onStartup) ext.runtime.onStartup.addListener(keepLineOpen);

/* THE TAB IN FRONT (0.0.11; the user, 2026-11-29: "有extension的输入就用这个"): its address and title, said to the agent
   as the user turns to it - another tab, another window, or a new page or title in it. Windows tells the agent only a
   window's title; this is how it knows the page. Never a private window's; only a web page's (http, https). Said once
   for each page and title in a row. */
let frontSaid = "";
function sayFront(tab) {
  if (!tab || !tab.active || tab.incognito) return;
  const url = String(tab.url || ""), title = String(tab.title || "");
  if (!/^https?:\/\//i.test(url) || !title) return;
  const now = `${url}\n${title}`;
  if (now === frontSaid) return;
  frontSaid = now;
  onLine({ type: "tab-front", url, title, browser: browserName(), incognito: false }).then((said) => {
    if (said && said.ok) agentPrivate = Boolean(said.private);
  });
}
if (ext.tabs && ext.tabs.onActivated) {
  ext.tabs.onActivated.addListener((info) => { tabsCall("get", info.tabId).then(sayFront); });
}
if (ext.tabs && ext.tabs.onUpdated) {
  ext.tabs.onUpdated.addListener((_id, change, tab) => {
    if (change && (change.url || change.title || change.status === "complete")) sayFront(tab);
  });
}
if (ext.windows && ext.windows.onFocusChanged) {
  ext.windows.onFocusChanged.addListener((id) => {
    if (id === ext.windows.WINDOW_ID_NONE) return;
    frontSaid = "";                                       // back to a window: its tab said again
    tabsCall("query", { active: true, windowId: id }).then((tabs) => sayFront(tabs && tabs[0]));
  });
}

/* THE ICON MARKS A PAGE READ (the user's plan, 2026-11-23: "The extension icon marks a page that was read"). */
function markRead(tab, on) {
  try {
    if (!ext.action) return;
    ext.action.setBadgeText({ tabId: tab, text: on ? "•" : "" });
    if (on) {
      ext.action.setBadgeBackgroundColor({ tabId: tab, color: "#2e9e5b" });
      ext.action.setTitle({ tabId: tab, title: (ext.i18n && ext.i18n.getMessage("badge_title")) || "Read for your agent" });
    }
  } catch (_err) { /* no icon to mark */ }
}
/* THE CHAT'S ASK OF THE PAGE IN FRONT (platform_layer/web_forms.py): handed to the page's fill.js, its answer sent
   back up the line. Only the agent on this computer asks: it comes up this extension's own line. */
function tabMessage(tab, message) {
  return new Promise((resolve) => {
    try {
      if (globalThis.browser && globalThis.browser.tabs) {
        globalThis.browser.tabs.sendMessage(tab, message).then(resolve, () => resolve(null));
        return;
      }
      globalThis.chrome.tabs.sendMessage(tab, message, (said) => { void globalThis.chrome.runtime.lastError; resolve(said); });
    } catch (_err) { resolve(null); }
  });
}
async function onPush(said) {
  // A PASSAGE CHANGED IN A BOX (0.0.12, edit.js) beside the form's read and fill.
  if (!["form-read", "form-fill", "text-edit"].includes(said.push) || typeof said.id !== "string") return;
  const tabs = await tabsCall("query", { active: true, lastFocusedWindow: true });
  const tab = tabs && tabs[0];
  let answer = null;
  if (tab && typeof tab.id === "number" && !tab.incognito) {
    answer = await tabMessage(tab.id, { type: said.push, id: said.id, order: said.order || {} });
  }
  onLine({ type: "ask-done", id: said.id,
           answer: answer || { error: "the page in front could not be read - not a web page, or still loading" } });
}

/* SAFARI'S ASKS, ASKED FOR: each time a page in front asks whether the panel is pinned (side.js, every few seconds),
   the chat's ask of the page taken, if there is one - one at a time. */
let safariAsking = false;
function safariAsks() {
  if (safariAsking) return;
  safariAsking = true;
  onLine({ type: "take-ask" }).then((said) => {
    safariAsking = false;
    if (said && said.ask && said.ask.push) onPush(said.ask);
  });
}

/* Each window's state and place before a page's full screen beside the panel made it as large as it could be. */
const windowsBefore = new Map();
/* ON A MAC, THE ROOM BESIDE THE PINNED PANEL, as the agent last said it (native_host "side-docked"): left, top, right,
   bottom of the screen in its points - none on Windows, where the panel's strip is the system's own. */
let sideRoom = null;
/* A windows call, by Firefox's promise or Chromium's callback. */
function windowsCall(name, ...args) {
  return new Promise((resolve) => {
    try {
      if (globalThis.browser && globalThis.browser.windows) {
        globalThis.browser.windows[name](...args).then(resolve, () => resolve(null));
        return;
      }
      globalThis.chrome.windows[name](...args, (said) => { void globalThis.chrome.runtime.lastError; resolve(said); });
    } catch (_err) { resolve(null); }
  });
}
/* A PAGE FITTED BESIDE THE PINNED PANEL (side.js; the user, 2026-11-17: "扩展自动缩到放得下"): each tab's zoom
   before the extension made it smaller, and what it made it - kept for the browser's session (a Chromium
   background stops now and then), so that it is put back once the panel is not pinned, and only while the zoom is
   still what the extension set: one the user changed since is theirs. */
const FIT_LEAST = 0.3;                  // never smaller than this
const FIT_MOST_OVER = 2;                // a page meant to be wider than any window (a sheet, a map) left as it is
const fitMemory = new Map();
function tabsCall(name, ...args) {
  return new Promise((resolve) => {
    try {
      if (globalThis.browser && globalThis.browser.tabs) {
        globalThis.browser.tabs[name](...args).then(resolve, () => resolve(null));
        return;
      }
      globalThis.chrome.tabs[name](...args, (said) => { void globalThis.chrome.runtime.lastError; resolve(said); });
    } catch (_err) { resolve(null); }
  });
}
function fitSession() {
  return (ext.storage && ext.storage.session) || null;
}
async function fitBefore(tab) {
  if (fitMemory.has(tab)) return fitMemory.get(tab);
  const session = fitSession();
  if (!session) return null;
  try {
    const key = `fit:${tab}`;
    const said = await session.get(key);         // a promise in both (Chromium 116+, Firefox 128+)
    return (said && said[key]) || null;
  } catch (_err) { return null; }
}
function fitKeep(tab, value) {
  if (value) fitMemory.set(tab, value); else fitMemory.delete(tab);
  const session = fitSession();
  if (!session) return;
  try {
    if (value) session.set({ [`fit:${tab}`]: value });
    else session.remove(`fit:${tab}`);
  } catch (_err) { /* kept here only */ }
}
async function fitTab(tab, over) {
  if (!(over > 1.005) || over > FIT_MOST_OVER) return;
  const now = await tabsCall("getZoom", tab);
  if (!now) return;
  const had = await fitBefore(tab);
  if (had && Math.abs(now - had.set) > 0.001) { fitKeep(tab, null); return; }   // the user zoomed since: theirs
  const next = Math.max(FIT_LEAST, Math.floor((now / over) * 20) / 20);           // in steps of 5 %
  if (next >= now) return;
  fitKeep(tab, { was: had ? had.was : now, set: next });
  await tabsCall("setZoom", tab, next);
}
async function unfitTab(tab) {
  const had = await fitBefore(tab);
  if (!had) return;
  fitKeep(tab, null);
  const now = await tabsCall("getZoom", tab);
  if (now && Math.abs(now - had.set) <= 0.001) await tabsCall("setZoom", tab, had.was);
}
if (ext.tabs && ext.tabs.onRemoved) ext.tabs.onRemoved.addListener((tab) => fitKeep(tab, null));

/* A GOOGLE DOC'S TEXT (0.0.10; the user, 2026-11-24: Google Docs "draws its text on a canvas - read it another way
   that works without the user's editing being touched"): the document's own File > Download > Plain text link,
   docs.google.com/document/d/<id>/export?format=txt, read with the user's own sign-in. A plain read: nothing typed,
   pressed or saved in the document. Asked from here, not the page: Google answers it with a redirect to
   docstext.googleusercontent.com (seen 2026-11-23 on Google's public sample document), which this extension's
   site access may follow and a page's request may not. Only for the document the asking tab shows; a document
   whose download is turned off, or one not signed in to, answers no text - its name and outline are kept then. */
const DOC_TEXT_MOST = 200000, DOC_TEXT_WAIT_MS = 20000;
function docAddress(url, id) {
  const found = String(url).match(/^https:\/\/docs\.google\.com\/document\/(u\/\d+\/)?d\/([A-Za-z0-9_-]{20,})(?:[/?#]|$)/);
  if (!found || found[2] !== id) return "";
  return `https://docs.google.com/document/${found[1] || ""}d/${id}/export?format=txt`;
}
async function docText(url, id) {
  const address = docAddress(url, id);
  if (!address) return { error: "not the document this tab shows" };
  if (agentPrivate) return { private: true };
  const stop = typeof AbortController === "function" ? new AbortController() : null;
  const timer = stop ? setTimeout(() => stop.abort(), DOC_TEXT_WAIT_MS) : 0;
  try {
    const got = await fetch(address, { credentials: "include", redirect: "follow", cache: "no-store",
                                       signal: stop ? stop.signal : undefined });
    if (!got.ok) return { error: `its download answered ${got.status}` };
    if (!/^text\/plain\b/i.test(got.headers.get("content-type") || "")) {
      return { error: "its download is turned off, or not signed in" };     // a sign-in or a refusal page instead
    }
    return { text: (await got.text()).slice(0, DOC_TEXT_MOST) };
  } catch (_err) {
    return { error: "its download was not reached" };
  } finally {
    if (timer) clearTimeout(timer);
  }
}

ext.runtime.onMessage.addListener((message, sender, answer) => {
  // WHAT WAS READ OF A PAGE (capture.js): down the line to the agent at once - never from a private window.
  if (message && message.type === "capture" && sender && sender.tab && message.capture
      && typeof message.capture === "object" && !sender.tab.incognito) {
    const tab = sender.tab.id;
    let capture = Object.assign({}, message.capture, { browser: browserName(), incognito: false });
    // THE AGENT IN PRIVATE MODE (the user, 2026-11-23: "只记录title/网址，不记录具体内容，extension获得的信息也discard"):
    // only where the page is and its title go down the line; the page told to read nothing for a while.
    if (agentPrivate) {
      capture = { url: capture.url, title: capture.title, kind: capture.kind, key: capture.key, site: capture.site,
                  browser: capture.browser, incognito: false, parts: [], fields: {}, private: true };
    }
    onLine({ type: "capture", capture }).then((said) => {
      agentPrivate = Boolean(said && said.private);
      if (said && said.ok && (said.sent === "app" || said.sent === "queued") && said.kept !== false) {
        markRead(tab, true);
      }
    });
    answer({ private: agentPrivate });
    return false;
  }
  // A GOOGLE DOC'S OWN WORDS (capture.js, 0.0.10; the user, 2026-11-24): its plain-text download, for the document
  // open in that very tab - never in a private window, never while the agent is private.
  if (message && message.type === "doc-text" && sender && sender.tab && !sender.tab.incognito) {
    docText(String(sender.url || sender.tab.url || ""), String(message.id || "")).then(answer);
    return true;
  }
  // A PAGE JUST OPENED ASKS WHETHER THE AGENT LEFT IT BOXES TO FILL (fill.js): only the agent on
  // this computer can have left one - nothing a page or a site says is an order.
  if (message && message.type === "fill-ask" && sender && sender.tab && typeof message.url === "string") {
    onLine({ type: "fill-ask", url: message.url }).then((said) => {
      answer(said && said.order ? { order: said.order } : {});
    });
    return true;
  }
  // WHETHER THE SIDE PANEL IS PINNED AND SHOWN (side.js, for fullscreen.js) - asked of the agent on this computer.
  if (message && message.type === "side-docked" && sender && sender.tab) {
    onLine({ type: "side-docked" }).then((said) => {
      sideRoom = said && said.docked && Array.isArray(said.room) && said.room.length === 4 ? said.room : null;
      answer({ docked: Boolean(said && said.docked) });
    });
    if (SAFARI) safariAsks();
    return true;
  }
  // A PAGE'S FULL SCREEN BESIDE THE PANEL GIVEN, OR ENDED: its window as large as the screen leaves it beside the
  // panel (maximised - the panel's strip is not the screen's to fill), and as it was again after.
  if (message && message.type === "side-fullscreen" && sender && sender.tab && ext.windows) {
    const id = sender.tab.windowId;
    if (message.on) {
      windowsCall("get", id).then(async (seen) => {
        if (seen && !windowsBefore.has(id)) {
          windowsBefore.set(id, { state: seen.state, left: seen.left, top: seen.top, width: seen.width,
                                  height: seen.height });
        }
        // ON A MAC, THE ROOM BESIDE THE PANEL AT ONCE (the user, 2026-12-21: "全屏没有那么丝滑，要先resize到整个屏幕，
        // 再resize到扣除固定部分的"): a Mac has no strip a maximized window keeps out of - it filled the screen, then
        // was moved beside the panel. Its size where the browser takes one; else maximized, as on Windows.
        const room = sideRoom;
        const sized = room && await windowsCall("update", id, { state: "normal", left: room[0], top: room[1],
                                                                width: room[2] - room[0], height: room[3] - room[1] });
        if (!sized) windowsCall("update", id, { state: "maximized" });
      });
    } else if (windowsBefore.has(id)) {
      const was = windowsBefore.get(id);
      windowsBefore.delete(id);
      if (was && was.state && was.state !== "maximized" && was.state !== "normal") windowsCall("update", id, { state: was.state });
      else if (was && was.state === "normal" && typeof was.width === "number") {
        windowsCall("update", id, { state: "normal", left: was.left, top: was.top, width: was.width, height: was.height });
      }
    }
    return false;
  }
  // A PAGE WIDER THAN ITS WINDOW BESIDE THE PINNED PANEL, OR THE PANEL NO LONGER PINNED (side.js): its tab's zoom
  // made smaller till it fits, or put back. Answered once done, so the page looks again as it is then.
  if (message && (message.type === "side-fit" || message.type === "side-unfit") && sender && sender.tab
      && typeof sender.tab.id === "number" && ext.tabs && ext.tabs.setZoom) {
    const done = message.type === "side-fit" ? fitTab(sender.tab.id, Number(message.over)) : unfitTab(sender.tab.id);
    done.then(() => answer({ done: true }), () => answer({ done: false }));
    return true;
  }
  // IT FILLED BOXES OF IT: the agent lets the order go. A page that filled none says nothing.
  // A FORM'S NEXT PAGE, A NEW PAGE (fill.js, after Next pressed from the chat): what is left of it kept by the agent
  // for the page that opens next on that site - as its own orders are.
  if (message && message.type === "fill-carry" && sender && sender.tab && !sender.tab.incognito
      && Array.isArray(message.parts)) {
    onLine({ type: "fill-carry", url: String(sender.tab.url || message.url || ""), parts: message.parts.slice(0, 500),
             next: true });
    return false;
  }
  if (message && message.type === "fill-done" && sender && sender.tab && typeof message.id === "string") {
    onLine({ type: "fill-done", id: message.id });
    return false;
  }
  return false;
});
