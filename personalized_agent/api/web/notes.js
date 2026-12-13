/* THE WAITING NOTIFICATIONS, A PAGE OF THEIR OWN (the user, 2026-11-14: "精简页面是可以的"). The side panel used
   to load the whole application - 1.5 MB of script, and a dozen requests the panel never needs (the agenda,
   tokens, the debugger) queued ahead of its list: measured on a copy of the user's data, the list came
   7.5 s after opening while the agent was busy, 31 ms when asked alone. This page asks for the list, and
   draws it. Its words are the application's, translated by i18n.js as the rest are. */

function escapeHtml(text) {
  return String(text ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
  );
}

const $ = (selector, scope = document) => scope.querySelector(selector);

/* A moment the agent wrote down, in UTC, in this computer's time zone (as app.js's localStamp). */
function localStamp(value) {
  const text = String(value || "");
  const zoned = /T\d\d:\d\d.*(Z|[+-]\d\d:?\d\d)$/.test(text);
  const when = zoned ? new Date(text) : null;
  if (!when || Number.isNaN(when.getTime())) return text.slice(0, 16).replace("T", " ");
  const pad = (n) => String(n).padStart(2, "0");
  return `${when.getFullYear()}-${pad(when.getMonth() + 1)}-${pad(when.getDate())} ${pad(when.getHours())}:${pad(when.getMinutes())}`;
}

function toast(message, kind = "info") {
  const item = document.createElement("div");
  item.className = "toast-item";
  item.textContent = message;
  // A PLACE IT NAMES, A PRESS AWAY (goto.js; 2026-12-03)
  if (typeof gotoLinkifyElement === "function") gotoLinkifyElement(item);
  if (kind === "error") item.style.borderLeftColor = "var(--err)";
  $("#toast").appendChild(item);
  setTimeout(() => item.remove(), 6000);
}

/* Not signed in (opened by hand, or its sign-in gone): said once, at the top - as app.js says it. */
let signInNoticeShown = false;
function signInNeeded(response) {
  if (response.status !== 401 || signInNoticeShown) return;
  signInNoticeShown = true;
  const notice = document.createElement("div");
  notice.setAttribute("role", "alert");
  notice.style.cssText = "position:fixed;left:0;right:0;top:0;z-index:10000;padding:10px 16px;" +
    "background:#7a2e1f;color:#fff;font:14px/1.4 system-ui,sans-serif;text-align:center";
  notice.textContent = "This page is not signed in to the agent. Open it again from the agent's icon " +
    "beside the clock, or from its window.";
  document.body.appendChild(notice);
}

const PAGE_ZONE = (() => {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch (_err) { return ""; }
})();

const api = {
  async get(path) {
    const response = await fetch(path, { headers: { Accept: "application/json", "X-Time-Zone": PAGE_ZONE } });
    signInNeeded(response);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || response.statusText);
    return data;
  },
  async post(path, body) {
    const response = await fetch(path, { method: "POST",
      headers: { "Content-Type": "application/json", "X-Time-Zone": PAGE_ZONE }, body: JSON.stringify(body || {}) });
    signInNeeded(response);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || response.statusText);
    return data;
  },
};

/* -- THE WAITING NOTIFICATIONS, A PANEL DOWN THE WHOLE SIDE OF THE SCREEN (the user, 2026-11-13: "你现在这个
   notifications/recommendation的channel太不现代了，能不能直接占满整个侧边框的那种（类似reports每个事项点击之后弹出来
   的内容)"): its own window, docked to the right edge, as tall as the screen; each by its title, opened in
   place - its words, why it was told, its answers, and a reply in words. Answered, it folds away. -- */
// Always alone in its window, now: its own page (notes.html).
// THE DRAWER'S OWN WINDOW (notes.html?drawer=1; the user, 2026-11-24: "还是要先闪一下 ... 能不能有不闪的方法"): the same page
// as a rail's drawer alone, shown against the panel's left edge (sideDrawerPageBoot) - not the chat.
const SIDE_DRAWER_PAGE = (() => {
  try { return new URLSearchParams(location.search).has("drawer"); } catch (_err) { return false; }
})();
const NOTES_SOLO = !SIDE_DRAWER_PAGE;

/* PUT AWAY, THE PAGE ASLEEP (the user, 2026-12-11: "电脑上也要考虑耗电问题" - "页面看不见时停掉网页定时器"): the side panel put
   away to its tab, or the drawer's own window shut, the desktop only hides the window - its browser still takes itself for
   seen (2026-11-27), so `document.hidden` never stopped anything: what looks every few seconds went on all day, and its
   animations were drawn for no one. What looks again and again is made by sideEvery; asleep (sideSleep), each is stopped
   and every animation paused; awake, each starts again - those marked `now` at once, so what is shown is fresh. */
var SIDE_SLEEPERS = [];
var sideAsleep = false;
function sideEvery(work, ms, now) {
  const one = { work, ms, now: Boolean(now), id: null };
  SIDE_SLEEPERS.push(one);
  if (!sideAsleep) one.id = setInterval(work, ms);
  return one;
}
function sideSleep(asleep) {
  asleep = Boolean(asleep);
  if (asleep === sideAsleep) return;
  sideAsleep = asleep;
  document.documentElement.classList.toggle("side-asleep", asleep);
  if (typeof sideTrail === "function") sideTrail(asleep ? "asleep: put away" : "awake: shown again");
  if (!asleep && typeof sideAlive !== "undefined") sideAlive.last = performance.now();   // not "late" for having slept
  for (const one of SIDE_SLEEPERS) {
    clearInterval(one.id);
    one.id = null;
    if (asleep) continue;
    one.id = setInterval(one.work, one.ms);
    if (one.now) { try { one.work(); } catch (_err) { /* at its next turn */ } }
  }
}
const notesState = { sections: [], open: new Set(), leaving: new Set(), q: "", drawn: "", writing: "" };

/* WHEN, IN THE USER'S OWN TIME, THE DATE WRITTEN OUT (the user, 2026-11-16: "你标的时间要用用户的时间，写清楚日期"): this
   computer's time zone, "2026-11-16 20:51" - never a bare "08:51 PM". */
function notesAt(at) {
  if (!at) return "";
  const when = new Date(at);
  if (Number.isNaN(when.getTime())) return "";
  return localStamp(at);
}

/* ONE WAITING, AS THE AGENT SAYING IT (the user, 2026-11-16: "你现在整个sidebar都变成chat, agent发notification的时候
   也是相当于在给用户chat"): a message of the agent's in the chat - what kind and when, its words whole, why it was
   said, and its answers under it. Its words the agent's, never looked up to be translated (.chat-message). */
/* ITS ANSWERS AS QUICK REPLIES BY THE BOX (the user, 2026-11-16: "这些按钮本质上作为快速回复（在input旁边有按钮，点击可以
   快速回复)"): each a reply the user can give with one press - its own answers, a reply in words (the box says to
   which), and Go to it, in the report (the user, 2026-11-15: "要有一个option是go to the task"). */
function sideQuickHtml(row) {
  // Short on the button - what it does in brackets left to its tip: "Got it (no more notifications)" is "Got it".
  const short = (label) => String(label || "").replace(/\s*[(（][^)）]*[)）]\s*$/, "") || String(label || "");
  const answers = (row.actions || []).filter((one) => !one.writes).map((one, n) => `<button type="button"
      class="small${n ? " secondary" : ""} side-quick-one" title="${escapeHtml(one.label)}" data-notes-act="${escapeHtml(row.id)}" data-key="${escapeHtml(one.key)}">${escapeHtml(short(one.label))}</button>`).join("");
  const reply = (row.actions || []).find((one) => one.writes);
  const replies = reply ? `<button type="button" class="small secondary side-quick-one" data-notes-replyto="${escapeHtml(row.id)}">${escapeHtml(reply.label || "Reply")}</button>` : "";
  const goes = row.goes ? `<button type="button" class="small secondary side-quick-one" data-notes-go="${escapeHtml(row.id)}">${escapeHtml("Go to it")}</button>` : "";
  return answers + replies + goes;
}

/* WHAT A CARD IS ABOUT (agent/notify_model/context.py; the user, 2026-11-23: "所有的event你得给我context, 我都不知道你是什么
   project的（描述里有，然后more details要有associated project之类的信息)"; "这个也是没头没尾的"): above its words, small, "<project>
   · <to-do or event>" - the project a press away from its picture; under them, an Open for each thing it names (a draft,
   a file, a run's logs - never an id in its words); in More details, the project with its one line and where it stands,
   the to-dos, where it came from, when, and the card it follows up. A card made before (no context): nothing here. */
function sideContextOf(row) {
  const ctx = row && row.context;
  return ctx && typeof ctx === "object" && !Array.isArray(ctx) ? ctx : null;
}
function sideContextHead(row) {
  const ctx = sideContextOf(row);
  if (!ctx) return "";
  const event = ctx.event && typeof ctx.event === "object" ? ctx.event : null;
  const about = String(ctx.todo_text || (event ? [event.title, event.at].filter(Boolean).join(" ") : "") || "");
  const title = String(ctx.project_title || "");
  if (!title && !about) return "";
  const project = !title ? "" : (ctx.project
    ? `<button type="button" class="side-context-project" data-side-project="${escapeHtml(String(ctx.project))}" title="${escapeHtml("Open the project's picture")}"><span class="chat-message">${escapeHtml(title)}</span><span class="side-context-caret" aria-hidden="true">▸</span></button>`
    : `<span class="side-context-project chat-message">${escapeHtml(title)}</span>`);
  // STRUCTURED, NOT ONE RUN-ON LINE (the user, 2026-11-24: "你这个context expand之后显示的不够structured, 看不清楚"): each
  // its own labelled row - the project, then the to-do or event - and the to-do left out where the card already says it
  // word for word (its title, its words), never three times over.
  const said = `${row.title || ""}\n${row.said || ""}\n${row.detail || ""}`.toLowerCase();
  const shownAbout = about && !said.includes(about.toLowerCase().slice(0, 60)) ? about : "";
  const rowOf = (label, html) => `<div class="side-context-line"><span class="side-context-label">${escapeHtml(sideWords(label))}</span>${html}</div>`;
  return `<div class="side-context-head">${project ? rowOf("Project", project) : ""}${
    shownAbout ? rowOf(event && !ctx.todo_text ? "Event" : "To-do", `<span class="side-context-about chat-message">${escapeHtml(shownAbout)}</span>`) : ""}</div>
    ${ctx.project ? `<div class="side-context-picture" hidden></div>` : ""}`;
}
function sideContextOpens(row) {
  const ctx = sideContextOf(row);
  const opens = ctx && Array.isArray(ctx.opens) ? ctx.opens.filter((one) => one && typeof one === "object") : [];
  if (!opens.length || !row.id) return "";
  return `<div class="side-context-opens">${opens.map((one, n) => `<button type="button" class="side-delivered-open side-context-open"
      data-side-open="${escapeHtml(String(n))}" data-note-id="${escapeHtml(String(row.id))}" data-open-kind="${escapeHtml(String(one.kind || ""))}"${
      one.kind === "work" ? ` data-open-ref="${escapeHtml(String(one.ref || ""))}"` : ""}><span>${escapeHtml("Open")}</span>
      <span class="chat-message">${escapeHtml(String(one.label || ""))}</span></button>`).join("")}</div>
    <div class="side-context-shown chat-message" hidden></div>`;
}
/* A PROJECT'S PICTURE (its md) LAID OUT (the user, 2026-11-24: "看不清楚"): "#" headings as headings, "- "/"* "/"1. " lines
   as lists, **bold**, a blank line between paragraphs, links made links - escaped first, so nothing in it is markup of its
   own. Only what a picture uses; anything else shown as plain text. */
function sideMdHtml(md) {
  const inline = (text) => linkify(escapeHtml(text)).replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>");
  const out = [];
  let list = null, para = [], fence = null;
  const flush = () => {
    if (para.length) { out.push(`<p>${para.map(inline).join("<br>")}</p>`); para = []; }
    if (list) { out.push(`</${list}>`); list = null; }
  };
  for (const raw of String(md || "").replace(/\r\n/g, "\n").split("\n")) {
    const line = raw.trimEnd();
    // COMMANDS IN A BLOCK, ONE A LINE, COPIED WITH A PRESS (the user, 2026-11-30: "可以让instruction用markdown形式输出吗 ...
    // 比如几个命令单独一行之类的" - "改"): ``` ... ``` drawn as written, never linked, its Copy in the corner.
    if (/^\s*```/.test(line)) {
      if (fence === null) { flush(); fence = []; continue; }
      const words = fence.join("\n");
      out.push(`<div class="side-md-code"><button type="button" class="side-md-copy" data-side-copy="${escapeHtml(words)}">${
        escapeHtml(sideWords("Copy"))}</button><pre><code>${escapeHtml(words)}</code></pre></div>`);
      fence = null;
      continue;
    }
    if (fence !== null) { fence.push(raw.replace(/\s+$/, "")); continue; }
    const head = line.match(/^(#{1,4})\s+(.*)$/);
    const item = line.match(/^\s*(?:[-*+]|(\d+)[.)])\s+(.*)$/);
    if (!line.trim()) { flush(); continue; }
    if (head) { flush(); const level = Math.min(6, head[1].length + 3); out.push(`<h${level}>${inline(head[2])}</h${level}>`); continue; }
    if (item) {
      if (para.length) { out.push(`<p>${para.map(inline).join("<br>")}</p>`); para = []; }
      const kind = item[1] ? "ol" : "ul";
      // A NUMBERED STEP AFTER A COMMAND'S BLOCK GOES ON FROM ITS OWN NUMBER, never from 1 again
      const from = kind === "ol" && Number(item[1]) > 1 ? ` start="${Number(item[1])}"` : "";
      if (list !== kind) { if (list) out.push(`</${list}>`); out.push(`<${kind}${from}>`); list = kind; }
      out.push(`<li>${inline(item[2])}</li>`);
      continue;
    }
    if (list) { out.push(`</${list}>`); list = null; }
    para.push(line.trim());
  }
  if (fence !== null) out.push(`<pre><code>${escapeHtml(fence.join("\n"))}</code></pre>`);   // never closed: as written
  flush();
  return out.join("");
}
function sideContextDetails(row) {
  const ctx = sideContextOf(row);
  if (!ctx) return "";
  const line = (label, value) => (value ? `<p class="side-context-row"><span class="side-context-label">${escapeHtml(sideWords(label))}</span>
      <span>${escapeHtml(String(value))}</span></p>` : "");
  const todos = (Array.isArray(ctx.todos) ? ctx.todos : []).map((one) => String((one && one.text) || "")).filter(Boolean);
  const event = ctx.event && typeof ctx.event === "object" ? [ctx.event.title, ctx.event.at].filter(Boolean).join(" - ") : "";
  const follows = ctx.follows && typeof ctx.follows === "object" ? String(ctx.follows.title || "") : "";
  return `<div class="side-context-details">${line("Project", ctx.project_title)}${line("What it is", ctx.project_line)}${
    line("Where it stands", ctx.project_status)}${todos.length ? `<p class="side-context-row"><span class="side-context-label">${
    escapeHtml(sideWords(todos.length > 1 ? "To-dos" : "To-do"))}</span></p><ul class="side-context-todos">${
    todos.map((one) => `<li>${escapeHtml(one)}</li>`).join("")}</ul>` : ""}${line("Event", event)}${
    line("Came from", ctx.source_words)}${line("When", notesAt(ctx.when))}${line("Follows", follows)}</div>`;
}
/* A CARD'S PROJECT, IN A SMALL PANEL OF ITS OWN (the user, 2026-11-26: "这种里面的project, 点击之后能不能弹出一个小panel里面是
   project的description, 这样不用原地展开"): over the card, beside its name - what the project is (its picture laid out:
   headings, lists and bold drawn - 2026-11-24 "看不清楚"), its ×; shut by the ×, Esc, a press outside it, or its name
   pressed again. Each project read once. */
const sideProjectRead = new Map();
/* MOVED BY ITS HEAD, OPENED WHERE IT WAS LAST (the user, 2026-11-26: "这个panel要能移动，并且上次关闭的位置记录，下次直接在那里
   打开"): its place this viewer's own, kept as it is shut. */
const SIDE_PROJECT_POP_AT = "side-project-pop-at";
function sideProjectPopKeep(pop) {
  const z = Number(getComputedStyle(document.documentElement).zoom) || 1;
  const rect = pop.getBoundingClientRect();
  try { localStorage.setItem(SIDE_PROJECT_POP_AT, JSON.stringify({ left: rect.left / z, top: rect.top / z })); }
  catch (_err) { /* kept this time only */ }
}
function sideProjectPopKept() {
  try {
    const at = JSON.parse(localStorage.getItem(SIDE_PROJECT_POP_AT) || "null");
    return at && Number.isFinite(at.left) && Number.isFinite(at.top) ? at : null;
  } catch (_err) { return null; }
}
function sideProjectPopDrag(pop) {
  const head = pop.querySelector(".side-project-pop-head");
  head.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || event.target.closest(".side-project-pop-close")) return;
    event.preventDefault();
    const z = Number(getComputedStyle(document.documentElement).zoom) || 1;
    const rect = pop.getBoundingClientRect();
    const from = { x: event.clientX, y: event.clientY, left: rect.left / z, top: rect.top / z };
    const wide = window.innerWidth / z, tall = window.innerHeight / z;
    pop.style.bottom = "";
    try { head.setPointerCapture(event.pointerId); } catch (_err) { /* moved while over its head */ }
    const move = (moved) => {
      // The cross only once it moves, a hand till then (the user, 2026-12-09: "header只有在拖动的时候才会是十字，不然是手形").
      if (Math.abs(moved.clientX - from.x) > 4 || Math.abs(moved.clientY - from.y) > 4) head.classList.add("moving");
      const left = Math.max(0, Math.min(wide - 60, from.left + (moved.clientX - from.x) / z));
      const top = Math.max(0, Math.min(tall - 40, from.top + (moved.clientY - from.y) / z));
      pop.style.left = `${left}px`;
      pop.style.top = `${top}px`;
      pop.style.maxHeight = `${Math.max(120, tall - top - 8)}px`;
    };
    const end = () => {
      head.classList.remove("moving");
      head.removeEventListener("pointermove", move);
      head.removeEventListener("pointerup", end);
      head.removeEventListener("pointercancel", end);
      sideProjectPopKeep(pop);
    };
    head.addEventListener("pointermove", move);
    head.addEventListener("pointerup", end);
    head.addEventListener("pointercancel", end);
  });
}
function sideProjectPopShut() {
  const pop = document.querySelector("#side-project-pop");
  if (!pop) return;
  sideProjectPopKeep(pop);                         // where it was shut: where it opens next
  document.querySelectorAll("[data-side-project].open").forEach((one) => one.classList.remove("open"));
  pop.remove();
}
/* IN A WINDOW OF ITS OWN WHERE THERE IS ONE (ui/desktop.py project_pop, api/web/project_pop.html; the user, 2026-11-26:
   "那个panel允许拖到左边屏幕上"): told which project on the "side-project" channel before it is shown, shown where it was
   last - moved anywhere by its head; its name pressed again hides it. Where there is none (the panel in a browser, a
   Mac), the small panel over the card (below). */
const sideProjectApart = { now: null, channel: undefined };
function sideProjectChannel() {
  if (sideProjectApart.channel !== undefined) return sideProjectApart.channel;
  try { sideProjectApart.channel = typeof BroadcastChannel === "function" ? new BroadcastChannel("side-project") : null; }
  catch (_err) { sideProjectApart.channel = null; }
  if (sideProjectApart.channel) {
    sideProjectApart.channel.onmessage = (event) => {
      const said = (event && event.data) || {};
      if (said.hello && sideProjectApart.now) sideProjectApart.channel.postMessage(sideProjectApart.now);   // its page new
      if (said.closed) {
        sideProjectApart.now = null;
        document.querySelectorAll("[data-side-project].open").forEach((one) => one.classList.remove("open"));
      }
    };
  }
  return sideProjectApart.channel;
}
async function sideProjectInWindow(button, id, name) {
  const channel = sideProjectChannel();
  if (!channel) return false;
  const z = Number(getComputedStyle(document.documentElement).zoom) || 1;
  const top = Math.round(button.getBoundingClientRect().bottom * z * (window.devicePixelRatio || 1));
  const said = { open: id, title: name };
  channel.postMessage(said);                         // drawn before it is seen
  let shown = null;
  try { shown = await api.post("/api/side/project_pop", { show: true, top }); } catch (_err) { shown = null; }
  if (!shown || !shown.apart) return false;
  sideProjectApart.now = said;
  channel.postMessage(said);                         // and again, its page up now
  document.querySelectorAll("[data-side-project].open").forEach((one) => one.classList.remove("open"));
  button.classList.add("open");
  return true;
}
async function sideProjectPop(button) {
  const id = String(button.dataset.sideProject || "");
  const name0 = button.querySelector(".chat-message") ? button.querySelector(".chat-message").textContent : "";
  if (sideProjectApart.now && sideProjectApart.now.open === id && button.classList.contains("open")) {
    api.post("/api/side/project_pop", { show: false }).catch(() => {});      // pressed again: hidden, its place kept
    sideProjectApart.now = null;
    button.classList.remove("open");
    return;
  }
  if (!document.querySelector("#side-project-pop") && await sideProjectInWindow(button, id, name0)) return;
  const open = document.querySelector("#side-project-pop");
  if (open && open.dataset.project === id && button.classList.contains("open")) { sideProjectPopShut(); return; }
  sideProjectPopShut();
  const pop = document.createElement("div");
  pop.id = "side-project-pop";
  pop.className = "side-project-pop";
  pop.dataset.project = id;
  pop.setAttribute("role", "dialog");
  const name = button.querySelector(".chat-message") ? button.querySelector(".chat-message").textContent : "";
  pop.innerHTML = `<div class="side-project-pop-head"><span class="chat-message">${escapeHtml(name)}</span>
      <button type="button" class="side-project-pop-close" aria-label="${escapeHtml(sideWords("Close"))}"
        title="${escapeHtml(sideWords("Close"))}">✕</button></div>
    <div class="side-project-pop-body side-context-picture">${escapeHtml(sideWords("Loading…"))}</div>`;
  document.body.appendChild(pop);
  button.classList.add("open");
  // Beside its name: below it where there is room, else above it; never past the panel's edges. In the page's own
  // units: the side panel zoomed (sideZoomTo, html's zoom), the name's place is the screen's - divided by it.
  const z = Number(getComputedStyle(document.documentElement).zoom) || 1;
  const rect = button.getBoundingClientRect(), edge = 8;
  const at = { left: rect.left / z, top: rect.top / z, bottom: rect.bottom / z };
  const wide = window.innerWidth / z, tall = window.innerHeight / z;
  const width = Math.min(380, wide - 2 * edge);
  pop.style.width = `${width}px`;
  pop.style.left = `${Math.max(edge, Math.min(at.left, wide - width - edge))}px`;
  const below = tall - at.bottom - edge, above = at.top - edge;
  const kept = sideProjectPopKept();
  if (kept) {                                      // where it was last, kept on the screen
    const left = Math.max(edge, Math.min(kept.left, wide - width - edge)), top = Math.max(edge, Math.min(kept.top, tall - 120));
    pop.style.left = `${left}px`;
    pop.style.top = `${top}px`;
    pop.style.maxHeight = `${Math.max(120, tall - top - edge)}px`;
  } else if (below >= 200 || below >= above) { pop.style.top = `${at.bottom + 4}px`; pop.style.maxHeight = `${Math.max(120, below - 4)}px`; }
  else { pop.style.bottom = `${tall - at.top + 4}px`; pop.style.maxHeight = `${Math.max(120, above - 4)}px`; }
  sideProjectPopDrag(pop);
  pop.querySelector(".side-project-pop-close").addEventListener("click", sideProjectPopShut);
  const body = pop.querySelector(".side-project-pop-body");
  try {
    let md = sideProjectRead.get(id);
    if (md === undefined) {
      const said = await api.get(`/api/projects/picture?id=${encodeURIComponent(id)}`);
      md = String((said && (said.md || said.summary)) || "");
      sideProjectRead.set(id, md);
    }
    if (!pop.isConnected) return;
    body.innerHTML = md ? sideMdHtml(md) : `<p>${escapeHtml(sideWords("This project has no picture yet."))}</p>`;
  } catch (err) { body.textContent = err.message; }
}
document.addEventListener("click", (event) => {
  const button = event.target.closest && event.target.closest("[data-side-project]");
  if (button) { sideProjectPop(button); return; }
  const pop = document.querySelector("#side-project-pop");
  if (pop && !pop.contains(event.target)) sideProjectPopShut();
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Escape" && document.querySelector("#side-project-pop")) { event.preventDefault(); sideProjectPopShut(); }
}, true);
document.addEventListener("click", async (event) => {
  const button = event.target.closest && event.target.closest("[data-side-open]");
  if (!button || button.disabled) return;
  // A WORK FROM THE CHAT (agent/work/chat_work.py): its panel, in the Ongoing work tab - nothing asked of the server.
  if (button.dataset.openKind === "work") { sideOngoingOpen(button.dataset.openRef); return; }
  const shown = button.closest(".side-context-opens") && button.closest(".side-context-opens").nextElementSibling;
  button.disabled = true;
  try {
    // A thing of a report laid out in the card: by its section and place, the card its own (sideReportOpens).
    const card = button.closest("[data-note]");
    const body = { notification: button.dataset.noteId || (card ? card.dataset.note : ""), n: Number(button.dataset.sideOpen || 0) };
    if (button.dataset.reportSection) Object.assign(body, { section: button.dataset.reportSection, item: Number(button.dataset.reportItem || 0) });
    const said = await api.post("/api/notify/open", body);
    // A DRAFT'S WORDS, IN THE CARD: read here, and copied from here.
    if (said && said.kind === "draft" && shown && shown.classList.contains("side-context-shown")) {
      shown.textContent = String(said.text || "");
      shown.hidden = !shown.hidden && shown.dataset.open === button.dataset.sideOpen;
      shown.dataset.open = button.dataset.sideOpen;
    }
  } catch (err) { if (typeof toast === "function") toast(err.message, "error"); }
  button.disabled = false;
});

/* EACH MESSAGE ITS TITLE, EACH ONE FOLDED TO IT (the user, 2026-11-24: "每个消息有个title, 每个消息可以collapose (只留title和
   类型, 时间还是可以看到)"): its title in its head, under its kind - its own title, else its headline, else its first
   line - and a press on the head folds it to that head alone (its kind, its time and its title) or opens it again.
   Kept folded across redraws and restarts (this browser's storage, the last few hundred). */
const SIDE_FOLDED_KEY = "sideFoldedNotes", SIDE_FOLDED_MOST = 400;
function sideFoldedSet(key = SIDE_FOLDED_KEY) {
  try { return new Set(JSON.parse(localStorage.getItem(key) || "[]")); } catch (_err) { return new Set(); }
}
function sideFoldedKeep(set, key = SIDE_FOLDED_KEY) {
  try { localStorage.setItem(key, JSON.stringify([...set].slice(-SIDE_FOLDED_MOST))); } catch (_err) { /* not kept */ }
}
function sideNoteTitle(row) {
  const own = String((row && row.title) || "").trim();
  if (own) return own;
  const headline = String((row && row.structured && row.structured.headline) || "").trim();
  const first = headline || String((row && (row.said || row.detail)) || "").split("\n").map((one) => one.trim()).find(Boolean) || "";
  return first.length > 90 ? `${first.slice(0, 88).trimEnd()}…` : first;
}
function sideFoldHead(line, row) {
  const head = line && line.querySelector(":scope > .side-note-head");
  if (!head || !row || !row.id) return;
  const title = sideNoteTitle(row);
  head.insertAdjacentHTML("beforeend", `<button type="button" class="side-fold" aria-expanded="true"
      title="${escapeHtml("Fold")}" aria-label="${escapeHtml("Fold")}"><svg viewBox="0 0 24 24" width="14" height="14"
      aria-hidden="true"><path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"
      stroke-linejoin="round"/></svg></button>${title ? `<span class="side-note-head-title chat-message">${escapeHtml(title)}</span>` : ""}`);
  // its own title shown in its head: not again under it
  if (title && title === String(row.title || "").trim()) line.classList.add("has-head-title");
  sideFoldSet(line, sideFoldedSet().has(String(row.id)));
}
function sideFoldSet(line, folded) {
  line.classList.toggle("folded", folded);
  const button = line.querySelector(":scope > .side-note-head .side-fold");
  if (!button) return;
  const label = folded ? "Open" : "Fold";
  button.setAttribute("aria-expanded", folded ? "false" : "true");
  button.title = label;
  button.setAttribute("aria-label", label);
}
document.addEventListener("click", (event) => {
  const head = event.target.closest && event.target.closest(".side-note > .side-note-head");
  if (!head || (event.target.closest("a, button") && !event.target.closest(".side-fold"))) return;
  const line = head.parentElement;
  if (!line.querySelector(":scope > .side-note-head .side-fold")) return;
  const folded = !line.classList.contains("folded");
  sideFoldSet(line, folded);
  // OPENED AGAIN WHERE IT WAS FOLDED (the user, 2026-12-05: "最下面一个needs you ... 再点title, 不会原地expand, view还是
  // 变了"): folded at the chat's end, the room kept for it (sideFoldKept) left the view at the end - taken for "kept at its
  // end" (sideStickToEnd), so what opened under it pulled the view down. Where it stands said at once, as a part's
  // <summary> does, before that is drawn; the room no longer needed let go.
  const scroll = sideScroller();
  if (scroll) {
    sideChat.atEnd = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 48;
    sideFoldRoomTrim();
    if (SIDE_TRAIL_ON === true) {
      sideTrail("a card folded in place", { folded, atEnd: sideChat.atEnd, room: SIDE_FOLD_KEEP.room,
        now: Math.round(scroll.scrollTop) });
    }
  }
  const kept = sideFoldedSet(), id = String(line.dataset.note || "");
  if (!id) return;
  kept.delete(id);
  if (folded) kept.add(id);
  sideFoldedKeep(kept);
});

function notesCard(row, kind) {
  // TOLD IN THE AGENT'S OWN WORDS, EVERY LINK KEPT (the user, 2026-11-17: "允许agent整体转述，但是要agent一定保留里面的所有
  // url/超链接信息"): what it said of it (agent/information_queue.py "say", its links checked there), its own link under
  // it if the words do not have it; what it was as it was made, and why it was raised, under its marks (sideExtras).
  // Not judged by the agent (the user's own reminder, an error): why first, then what it is, as it was made.
  // ITS OWN QUICK REPLIES, AS BUTTONS (the user, 2026-11-22: a heads-up ended "Quick replies: Stop the upload | ..." in
  // words, under the generic three): taken off its words; with them, its reply box (a thread about it alone).
  const { words: spoken, replies: ownReplies } = sideRepliesOf(String(row.said || ""));
  const said = spoken;
  // ANSWERED ON ANOTHER CARD, OR ASKED AGAIN IN A NEWER ONE (app.py `_fold_cards`; the user, 2026-11-24: "其它都可以"): it
  // says so, and has no buttons - answered, as a card answered here is drawn.
  const elsewhere = sideAnsweredElsewhere(row);
  row = Object.assign({}, row, { said, ownReplies }, elsewhere ? { answered: true, quick: [] } : {});
  const details = [row.why ? `<p>${linkify(escapeHtml(row.why))}</p>` : "",
    said ? sideContentHtml({ title: row.title, detail: row.detail }) : "",
    row.note ? `<p>${linkify(escapeHtml(row.note))}</p>` : ""].filter((one) => one.trim()).join("");
  const url = String(row.url || "").trim();
  if (Array.isArray(row.report) && row.report.length) return sideReportCard(row, kind);
  const followUps = typeof sideFollowUpsHtml === "function" ? sideFollowUpsHtml(row) : "";
  if (row.delivered && row.delivered.run) return sideDeliveredCard(row, kind) + followUps;
  // WHAT IT IS ABOUT (sideContextHead; the user, 2026-11-23): its head line, its Opens, and in More details the rest.
  const about = typeof sideContextDetails === "function" ? sideContextDetails(row) : "";
  const moreDetails = [about, said ? details : (row.note ? `<p>${linkify(escapeHtml(row.note))}</p>` : "")].join("");
  return `<div class="side-note-head"><i class="side-note-dot" aria-hidden="true"></i><span class="notes-kind">${escapeHtml(kind)}</span>
      <span class="notes-when">${escapeHtml(notesAt(row.at))}</span></div>
    ${typeof sideContextHead === "function" ? sideContextHead(row) : ""}
    ${said ? `<div class="notes-text chat-message">${sideSaidHtml(said)}</div>
        ${url && !said.includes(url) ? sideContentHtml({ url }) : (url ? "" : sideOpenThePage("", row.goes ? row.id : ""))}`
      // WHAT IT IS FIRST, WHY UNDER IT IN SMALL (the user, 2026-11-23: "把title和内容放在前面，那个理由在下面用小字").
      : `${row.structured ? sideStructuredHtml(row, kind) : sideContentHtml(row)}${row.why ? `<p class="side-note-why chat-message">${linkify(escapeHtml(row.why))}</p>` : ""}`}
    ${typeof sideContextOpens === "function" ? sideContextOpens(row) : ""}
    ${typeof sideDailyReportHtml === "function" ? sideDailyReportHtml(row) : ""}${followUps}
    ${elsewhere ? `<p class="side-note-why side-answered-elsewhere chat-message">${escapeHtml(elsewhere)}</p>` : ""}
    ${(row.ownReplies.length && !row.answered) || sideReportWhole(row) || (typeof sideItemsAnswered === "function" && sideItemsAnswered(row, kind)) ? "" : sideCardQuickHtml(row, kind)}
    ${row.answered ? "" : sideSameAsHtml(row.same_as_answered, row.held_question)}
    ${sideReplyHtml(row.answered ? [] : row.ownReplies)}
    ${row.answered ? "" : sideChatAboutHtml({ kind: "card", note: String(row.id || ""), title: String(row.title || said || "").slice(0, 160) })}
    ${sideExtras([{ key: "rules", label: "Rules used", html: sideRulesList(row.rules) },
                  { key: "details", label: "More details", html: moreDetails }])}
    ${typeof sideReactHtml === "function" ? sideReactHtml(row.reactions || [], row.bad, row.good) : ""}`;
}

/* QUICK REPLIES ON WHAT THE AGENT TOLD (the user, 2026-11-22: "你的notification, recommendation 什么的都要带上quick
   response, 方便用户回应"): its own question's answers when it asks one; else a few words for its kind - said as the user's
   words on it (/api/notifications/chat: it closes, and it is a lesson), as if typed. */
const SIDE_QUICK = {
  "Recommended content": ["Useful", "Read it already", "Not interested", "More like this"],
  "delivered": ["Looks good", "Not right"],
  "Summaries": ["Useful", "Not needed", "More like this"],
  "Overview": ["Useful", "Not needed", "More like this"],
  "": ["Got it", "Remind me later", "Not needed"],
};
/* THE NOTIFICATION MODEL'S (agent/notify_model/; the user, 2026-11-22): the daily report, opened in the browser - the
   issue this card told, past issues beside it there; and the FOLLOW-UPS said in this card's own thread, under it. */
/* A REPORT LAID OUT IN ITS CARD: each thing its own replies, the card none of its own (the user, 2026-11-23: "所有
   button都在一个系统里"). A summary only links to the report told after it ("link_only") - not laid out again. */
function sideReportWhole(row) {
  return Boolean(row && row.daily_report && row.daily_report.issue && !row.daily_report.link_only);
}
function sideDailyReportHtml(row) {
  const issue = row && row.daily_report && row.daily_report.issue;
  if (!issue || row.daily_report.link_only) return "";
  // THE WHOLE REPORT, LAID OUT IN THE CARD (the user, 2026-11-23: "summaries 还是要整个展开，而不是让我open the
  // report"): each section and its things (notify_model/service.py make_report); a card from before, its page.
  const sections = Array.isArray(row.daily_report.sections) ? row.daily_report.sections : [];
  // A CARD TOLD BEFORE ITS SECTIONS CAME WITH IT (the user, 2026-11-23: "还是没改呀"), and EVERY CARD AS IT IS SHOWN
  // ("我在panel上就要能打开reply什么的" - what waits as it is now: one answered since, no answers): asked for again
  // (sideReportFill), what it kept shown till then; the page's button only when the issue is not found.
  return `<div data-report-load="${escapeHtml(String(issue))}">${sections.length ? sideReportSectionsHtml(sections) : ""}</div>`;
}
/* EACH PART OF A REPORT FOLDED ON ITS OWN (the user, 2026-11-24: "report的几个category也可以collapose, 比如for you to know可以
   collapose"): its heading a press away; a part folded stays folded in every report after (by its key: for_you, waits). */
const SIDE_REPORT_FOLDED_KEY = "sideReportFolded";
/* A PROJECT'S THINGS IN A PART, ONE GROUP (the user, 2026-11-24: "waiting for you 这里好几个同一项目的，能不能在report的时候把
   它们group, 我可以expand"): folded at first; one opened stays open while the panel is (by its part and project). */
const SIDE_REPORT_GROUPS_OPEN_KEY = "sideReportGroupsOpen";
document.addEventListener("toggle", (event) => {
  const part = event.target;
  if (part && part.classList && part.classList.contains("side-report-group") && part.dataset.group) {
    const open = sideFoldedSet(SIDE_REPORT_GROUPS_OPEN_KEY);
    open.delete(part.dataset.group);
    if (part.open) open.add(part.dataset.group);
    sideFoldedKeep(open, SIDE_REPORT_GROUPS_OPEN_KEY);
    return;
  }
  if (!part || !part.classList || !part.classList.contains("side-report-part") || !part.dataset.part) return;
  const kept = sideFoldedSet(SIDE_REPORT_FOLDED_KEY);
  kept.delete(part.dataset.part);
  if (!part.open) kept.add(part.dataset.part);
  sideFoldedKeep(kept, SIDE_REPORT_FOLDED_KEY);
}, true);
function sideReportSectionsHtml(sections) {
  const folded = sideFoldedSet(SIDE_REPORT_FOLDED_KEY);
  return `<div class="side-report-whole">${sections.map((part) => `<details class="side-report-part part-${escapeHtml(String(part.key || ""))}"
      data-part="${escapeHtml(String(part.key || ""))}"${folded.has(String(part.key || "")) ? "" : " open"}>
      <summary><h4>${escapeHtml(String(part.title || ""))} <span class="side-report-n">${(part.items || []).length}</span></h4></summary>
      ${sideReportPartItemsHtml(part)}
    </details>`).join("")}</div>`;
}
/* A PART'S THINGS: each project two or more share one group - its title and how many, folded till opened - in the
   order the server gave (the most urgent first: notify_model/report.py project_groups), then the rest as they were.
   Each thing drawn as ever, by its place in the part (its Opens, its answers, its bookmark). */
function sideReportPartItemsHtml(part) {
  const items = Array.isArray(part.items) ? part.items : [];
  const groups = (Array.isArray(part.groups) ? part.groups : [])
    .map((group) => ({ ...group, items: (Array.isArray(group.items) ? group.items : []).filter((i) => Number.isInteger(i) && items[i]) }))
    .filter((group) => group.project && group.items.length >= 2);
  const grouped = new Set(groups.flatMap((group) => group.items));
  const open = sideFoldedSet(SIDE_REPORT_GROUPS_OPEN_KEY);
  const drawn = groups.map((group) => {
    const key = `${part.key || ""}:${group.project}`;
    return `<details class="side-report-group" data-group="${escapeHtml(key)}"${open.has(key) ? " open" : ""}>
      <summary><span class="side-report-group-title">${escapeHtml(String(group.title || group.project))}</span>
        <span class="side-report-n">${group.items.length}</span></summary>
      <ul>${group.items.map((i) => sideReportItemHtml(part, items[i], i, true)).join("")}</ul></details>`;
  });
  const rest = items.map((one, i) => (grouped.has(i) ? "" : sideReportItemHtml(part, one, i, false))).join("");
  return `${drawn.join("")}${rest ? `<ul>${rest}</ul>` : ""}`;
}
/* One thing of a part - in its project's group, its project not said again under it. */
function sideReportItemHtml(part, one, i, inGroup) {
  const chip = [inGroup ? "" : one.project, one.about].filter(Boolean).map(String).join(" · ");
  return `<li data-report-n="${i}"><span class="side-report-title chat-message">${linkify(escapeHtml(String(one.title || "")))}</span>
        ${chip ? `<span class="side-report-project">${escapeHtml(chip)}</span>` : ""}
        ${one.text ? `<div class="side-report-text chat-message">${linkify(escapeHtml(String(one.text)))}</div>` : ""}
        ${one.why ? `<div class="side-note-why chat-message">${linkify(escapeHtml(String(one.why)))}</div>` : ""}
        ${sideReportOpens(part, one, i)}${sideReportItemAnswers(part, one)}</li>`;
}
/* WHAT A THING OF THE REPORT NAMES, AN OPEN EACH (the user, 2026-11-24: "这个怎么没有open program list之类的东西可以让我打开"):
   by its section and its place there - the server opens only what the issue it told kept for it (/api/notify/open). */
function sideReportOpens(part, one, i) {
  const opens = Array.isArray(one && one.opens) ? one.opens.filter((o) => o && typeof o === "object") : [];
  if (!opens.length) return "";
  return `<div class="side-context-opens">${opens.map((o, n) => `<button type="button" class="side-delivered-open side-context-open"
      data-side-open="${escapeHtml(String(n))}" data-report-section="${escapeHtml(String(part.key || ""))}" data-report-item="${
      escapeHtml(String(i))}" data-open-kind="${escapeHtml(String(o.kind || ""))}"><span>${escapeHtml("Open")}</span>
      <span class="chat-message">${escapeHtml(String(o.label || ""))}</span></button>`).join("")}</div>
    <div class="side-context-shown chat-message" hidden></div>`;
}
/* EACH THING OF THE REPORT ITS OWN QUICK REPLIES AND ITS OWN CHAT (the user, 2026-11-23: "这个每个item都要有单独的quick
   response和chat按钮"): a press says it in the card's thread, about that thing - shown under it; Chat opens a box for it. */
const SIDE_REPORT_ITEM_QUICK = { waits: ["Done", "Remind me later", "Not needed"], for_you: ["Got it", "Not needed"],
                                 done: ["Looks good", "Not right"], unconfirmed: ["Done", "Not needed"] };
function sideReportItemAnswers(part, one) {
  // ITS BOX THERE AT ONCE (the user, 2026-11-23: "不要chat按钮，直接给个chat框我可以输入").
  const words = SIDE_REPORT_ITEM_QUICK[part.key] || ["Got it"];
  const about = escapeHtml(JSON.stringify({ section: String(part.title || ""), title: String(one.title || "") }));
  // WAITING FOR AN APPROVAL (the user, 2026-11-23: "我在panel上就要能打开reply什么的"): what it asks, opened whole -
  // a reply drafted, a command - and its own yes and no, answered here.
  const approval = one.approval && one.approval.key ? one.approval : null;
  const opened = approval && approval.detail ? `<details class="side-report-open"><summary>${escapeHtml("Open")}</summary>
      <div class="side-report-detail chat-message">${linkify(escapeHtml(String(approval.detail)))}</div></details>` : "";
  // A QUESTION IS ANSWERED IN WORDS (the user, 2026-11-24: "你这个quick response 给了个answer 是什么意思"): its own choices
  // as buttons, each answering it in those words, and "Skip it"; no choices - only "Skip it", the box under it takes the
  // answer (data-report-answer). Never a bare "Answer" that sends nothing.
  const asked = approval && approval.answer;
  const pairs = !approval ? [] : asked
    ? [...(approval.choices || []).map((choice) => [true, String(choice), String(choice)]), [false, approval.no || "Skip it", ""]]
    : [[true, approval.yes || "Approve", ""], [false, approval.no || "Decline", ""]];
  const decide = pairs.map(([yes, label, text]) => `<button
      type="button" class="side-report-decide${yes ? " yes" : ""}" data-report-key="${escapeHtml(String(approval.key))}"
      data-report-yes="${yes ? "1" : ""}"${text ? ` data-report-text="${escapeHtml(text)}"` : ""}>${escapeHtml(String(label))}</button>`).join("");
  // ITS OWN BOOKMARK (the user, 2026-11-24: "每个item都有单独的评价和add to collections ... report也是这样的").
  const words2 = [String(one.title || ""), String(one.text || "")].filter(Boolean).join("\n");
  const item = { id: `report:${sideCollectHash(`${part.key || ""}|${one.title || ""}`)}`, title: String(one.title || "").slice(0, 160),
                 detail: words2.slice(0, 4000), url: (words2.match(/https?:\/\/[^\s<>"')\]]+/) || [])[0] || "" };
  // THE SAME RUN'S QUESTION ANSWERED SINCE (2026-11-24): "Same as the answered one - close" (sideSameAsHtml).
  const same = asked && approval.same_as_answered ? sideSameAsHtml(approval.same_as_answered,
                                                                  String(approval.key).replace(/^held:/, "")) : "";
  return `${opened}<div class="side-report-answers" data-report-about="${about}">${decide}${same}${(approval ? [] : words).map((w) => `<button type="button"
      class="side-report-quick">${escapeHtml(w)}</button>`).join("")}${item.title ? sideCollectHtml(sideCollection.kept.has(item.id), item) : ""}
      ${sideChatAboutHtml({ kind: "report_item", section: String(part.title || ""), title: String(one.title || "").slice(0, 160),
                            key: approval ? String(approval.key) : "" })}</div><div class="side-report-thread"></div>`;
}
function sideReportSay(from, words, pressed = false) {
  const row = from.closest(".side-report-answers");
  const card = from.closest(".side-msg:not(.side-thread-msg)") || from.closest(".side-note");
  if (!row || !card || !words) return;
  let about = {};
  try { about = JSON.parse(row.dataset.reportAbout || "{}"); } catch (_err) { about = {}; }
  const thread = row.nextElementSibling && row.nextElementSibling.classList.contains("side-report-thread") ? row.nextElementSibling : null;
  // Sent with which thing of the report it is about, so the agent acts on that one; shown as the user said it.
  const what = about.what ? String(about.what) : `this thing of the report (${about.section || ""}): "${about.title || ""}"`;
  sideReplyOnly(card, pressed ? sideQuickOrder(words, what) : `About ${what} - ${words}`, thread, words);
}
document.addEventListener("click", (event) => {
  const button = event.target.closest && event.target.closest(".side-report-quick");
  if (button) sideReportSay(button, button.textContent.trim(), true);
});
document.addEventListener("click", async (event) => {
  const button = event.target.closest && event.target.closest(".side-report-decide");
  if (!button || button.disabled) return;
  const row = button.closest(".side-report-answers");
  row.querySelectorAll(".side-report-decide").forEach((one) => { one.disabled = true; });
  try {
    await api.post("/api/approvals/decide", { key: button.dataset.reportKey, yes: Boolean(button.dataset.reportYes),
                                              ...(button.dataset.reportText ? { text: button.dataset.reportText } : {}) });
    row.querySelectorAll(".side-report-decide").forEach((one) => one.remove());
    row.insertAdjacentHTML("afterbegin", `<span class="side-report-done">✓ ${escapeHtml(button.textContent.trim())}</span>`);
    SIDE_REPORT_CARDS.clear();                       // read again next time: it waits no more
  } catch (err) {
    row.querySelectorAll(".side-report-decide").forEach((one) => { one.disabled = false; });
    if (typeof toast === "function") toast(err.message, "error");
  }
});
document.addEventListener("submit", (event) => {
  const box = event.target.closest && event.target.closest(".side-report-box");
  if (!box) return;
  event.preventDefault();
  const input = box.querySelector("input");
  const said = input.value.trim();
  if (!said) return;
  input.value = "";
  // A question's box answers it (/api/approvals/decide with the words) - shown in its thread as said.
  if (box.dataset.reportAnswer) {
    const row = box.closest(".side-report-answers");
    api.post("/api/approvals/decide", { key: box.dataset.reportAnswer, yes: true, text: said }).then(() => {
      row.querySelectorAll(".side-report-decide").forEach((one) => one.remove());
      row.insertAdjacentHTML("afterbegin", `<span class="side-report-done">✓ ${escapeHtml(said)}</span>`);
      SIDE_REPORT_CARDS.clear();
    }).catch((err) => { input.value = said; if (typeof toast === "function") toast(err.message, "error"); });
    return;
  }
  sideReportSay(box, said);
});
/* A SUMMARY IN PARTS, EACH SAID WHAT IT IS (common/structured_summary.py; the user, 2026-11-23: "能加点高亮，然后每个部分
   说明是什么内容" - "所有的summary要给structured output"): its title, its headline, each part under its own label - each
   point's head in bold - and what is asked of the user, marked, when something is; its link under them. */
function sideStructuredHtml(row, kind = "") {
  const s = row.structured || {};
  const parts = (Array.isArray(s.parts) ? s.parts : []).filter((part) => part && Array.isArray(part.points) && part.points.length);
  const url = String(row.url || "").trim();
  const each = sideItemsAnswered(row, kind);
  return `<div class="side-ov">${row.title ? `<div class="side-ov-title chat-message">${linkify(escapeHtml(String(row.title)))}</div>` : ""}
    ${s.headline ? `<p class="side-ov-what chat-message">${linkify(escapeHtml(String(s.headline)))}</p>` : ""}
    ${parts.map((part) => `${part.label ? `<div class="side-ov-label chat-message">${escapeHtml(String(part.label))}</div>` : ""}
      <ul class="side-ov-points">${part.points.map((one) => `<li class="chat-message">${one.head
        ? `${sidePointHead(one)}${one.text ? " · " : ""}` : ""}${linkify(escapeHtml(String(one.text || "")))}${each && one.head
        ? sideItemAnswersHtml(row, kind, one) : ""}</li>`).join("")}</ul>`).join("")}
    ${s.asked ? `<div class="side-ov-asked"><div class="side-ov-label">${escapeHtml("Asked of you")}</div><p class="chat-message">${linkify(escapeHtml(String(s.asked)))}</p></div>` : ""}
    ${url ? sideContentHtml({ url }) : ""}</div>`;
}
/* EACH THING OF A CARD OF MANY ITS OWN ANSWERS AND ITS OWN BOOKMARK (the user, 2026-11-24: "对recommended content, 每个
   item都有单独的评价和add to collections (对其它多个event的事件，比如report也是这样的)"): a card of recommendations - its
   items each with a head - has under each item the kind's quick replies and "Add to collection" for that item alone,
   and none of the card's own under it all. A press is said in the card's own thread, about that item (sideReportSay),
   as a report's things are. */
const SIDE_ITEM_KINDS = new Set(["Recommended content"]);
function sideItemsAnswered(row, kind) {
  if (!row || !row.id || row.answered || !SIDE_ITEM_KINDS.has(kind)) return false;
  const parts = row.structured && Array.isArray(row.structured.parts) ? row.structured.parts : [];
  return parts.some((part) => part && Array.isArray(part.points) && part.points.some((one) => one && one.head));
}
function sideItemAnswersHtml(row, kind, one) {
  const head = String(one.head || ""), link = String(one.url || "").trim();
  const about = escapeHtml(JSON.stringify({ what: `this item of the card "${String(row.title || kind)}": "${head}"` }));
  const item = { id: `item:${row.id}:${sideCollectHash(link || head)}`, title: head.slice(0, 160),
                 detail: [head, String(one.text || "")].filter(Boolean).join("\n").slice(0, 4000), url: link };
  return `<div class="side-report-answers side-item-answers" data-report-about="${about}">${(SIDE_QUICK[kind] || SIDE_QUICK[""])
    .map((w) => `<button type="button" class="side-report-quick">${escapeHtml(w)}</button>`).join("")}${sideCollectHtml(
    sideCollection.kept.has(item.id), item)}</div><div class="side-report-thread"></div>`;
}
/* A POINT'S HEAD IN BOLD - ITS OWN LINK ON IT WHEN IT HAS ONE (the morning recommendations, agent/notify_model/
   morning_news.py; the user, 2026-11-23: "早间recommendation ... 直接在chat里给"): each news item's title opens it. */
function sidePointHead(one) {
  const head = `<strong>${escapeHtml(String(one.head))}</strong>`;
  const link = String(one.url || "").trim();
  return /^https?:\/\//i.test(link)
    ? `<a href="${escapeHtml(link)}" target="_blank" rel="noopener noreferrer" title="${escapeHtml(link)}">${head}</a>` : head;
}
/* A QUICK REPLY IS THE CHAT AGENT'S TO CARRY OUT (the user, 2026-11-23: "这个所有的快速回复，都让agent处理如何做吧，比如这个
   remind me later, chat是有最高权限的，chat agent可以选择比如插入notification之类的"): what was pressed, on what - said to
   the agent in the card's own thread with all its tools, to do as the user means it (a reminder set for later, a
   to-do marked done, a thing let go, an answer sent), and to say in a line what it did. */
function sideQuickOrder(pressed, about) {
  return `The user pressed the quick reply "${pressed}" on ${about}. Do what they mean by it, as you judge, with your `
    + `tools - e.g. "Remind me later": set a reminder (a notification at a fitting later time); "Done": mark what it `
    + `is about done; "Not needed": let it go and remember they did not want it. Then say in one short line what you did.`;
}
const SIDE_REPORT_CARDS = new Map();
function sideReportFill() {
  document.querySelectorAll("[data-report-load]:not([data-loading])").forEach(async (box) => {
    box.dataset.loading = "1";
    const issue = box.dataset.reportLoad;
    let sections = SIDE_REPORT_CARDS.get(issue);
    if (!sections) {
      try { sections = (await api.get(`/api/notify/report/card?issue=${encodeURIComponent(issue)}`)).sections || []; }
      catch (_err) { sections = []; }
      SIDE_REPORT_CARDS.set(issue, sections);
    }
    if (sections.length) box.outerHTML = sideReportSectionsHtml(sections);
    else if (!box.querySelector(".side-report-whole")) {
      box.outerHTML = `<div class="side-quick-row"><button type="button" class="small" data-daily-report="${escapeHtml(String(issue))}">${escapeHtml("Open the report")}</button></div>`;
    }
  });
}
let sideReportFillSoon = 0;
new MutationObserver(() => {
  if (sideReportFillSoon) return;
  sideReportFillSoon = requestAnimationFrame(() => { sideReportFillSoon = 0; sideReportFill(); });
}).observe(document.documentElement, { childList: true, subtree: true });
function sideFollowUpsHtml(row) {
  const ups = (row && Array.isArray(row.follow_ups)) ? row.follow_ups : [];
  if (!ups.length) return "";
  return `<div class="side-thread side-follow-ups">${ups.map((one) => `<div class="side-msg agent side-thread-msg chat-message">
      <span class="notes-when">${escapeHtml(notesAt(one.at))}</span> ${linkify(escapeHtml(String(one.text || "")))}</div>`).join("")}</div>`;
}
async function sideOpenDailyReport(issue) {
  let said = null;
  try { said = await api.post("/api/notify/report/open", { issue: issue || "" }); } catch (_err) { said = null; }
  if (!said || !said.opened) toast("The report could not be opened.", "error");
}
document.addEventListener("click", (event) => {
  const at = event.target.closest && event.target.closest("[data-daily-report]");
  if (!at) return;
  event.preventDefault();
  sideOpenDailyReport(at.dataset.dailyReport);
});

function sideCardQuickHtml(row, kind) {
  if (!row || !row.id || row.answered) return "";
  // ITS OWN QUICK ANSWERS (agent/notify_model/asks.py: done / not yet / not needed): each its path, a press away.
  // A QUESTION'S CARD WITH NO ANSWERS OF ITS OWN (app.ask_from_work, quick: []): no buttons - "Got it" answers nothing
  // (the user, 2026-11-24: "这个quick response 的按钮好像有问题"); the box under it takes the answer.
  if (Array.isArray(row.quick) && !row.quick.length) return "";
  // THE REPLIES WRITTEN FOR THIS CARD (common/card_replies.py; the user, 2026-11-24: "这个快速回复也不对"): one with no
  // path is SAID - the user's words in the card's own thread (sideQuickOrder), as the generic ones below.
  if (Array.isArray(row.quick) && row.quick.length) {
    // BARE WORDS TAKEN AS A LABEL (the user, 2026-12-04: a recommendation's "Not interested" / "No more of this kind",
    // kept as words before then, were drawn as two empty buttons - "missing parameter: text" when pressed); one with no
    // words not drawn at all.
    const quick = row.quick.map((one) => (typeof one === "string" ? { label: one } : one))
      .filter((one) => one && String(one.label || "").trim());
    if (!quick.length) return "";
    return `<div class="side-quick-row">${quick.map((one) => (one && one.path
      ? `<button type="button" class="side-quick" data-quick-path="${escapeHtml(String(one.path))}" data-quick-card="${escapeHtml(row.id)}"
        data-quick-body="${escapeHtml(JSON.stringify(one.body || {}))}">${escapeHtml(String(one.label || ""))}</button>`
      : `<button type="button" class="side-quick" data-quick-note="${escapeHtml(row.id)}"
        data-quick-about="${escapeHtml(row.title || row.said || "")}">${escapeHtml(String((one && one.label) || ""))}</button>`)).join("")}</div>`;
  }
  // WHAT WAITS FOR APPROVAL, BROUGHT UP WHEN IT FITS: approved, done, or later.
  if (row.approval && row.approval.key) {
    const key = row.approval.key;
    const decide = (body, words) => `<button type="button" class="side-quick" data-quick-path="/api/approvals/decide"
        data-quick-body="${escapeHtml(JSON.stringify(Object.assign({ key }, body)))}">${escapeHtml(words)}</button>`;
    return `<div class="side-quick-row">${decide({ yes: true }, "Approve")}${decide({ yes: false, already: true }, "Already done")}
      <button type="button" class="side-quick" data-quick-note="${escapeHtml(row.id)}" data-quick-about="${escapeHtml(row.title || "")}">${escapeHtml("Remind me later")}</button></div>`;
  }
  // (Waiting on someone's nudge and its answers went with the old daily agenda - the user, 2026-11-23: "好的".)
  const asked = (row.actions || []).filter((one) => String(one.key || "").startsWith("answer:"));
  const buttons = asked.length
    ? asked.map((one) => `<button type="button" class="side-quick" data-quick-path="${escapeHtml(one.path)}"
        data-quick-body="${escapeHtml(JSON.stringify(one.body || {}))}">${escapeHtml(one.label || "")}</button>`)
    : (SIDE_QUICK[kind] || SIDE_QUICK[""]).map((words) => `<button type="button" class="side-quick"
        data-quick-note="${escapeHtml(row.id)}" data-quick-about="${escapeHtml(row.title || row.said || "")}">${escapeHtml(words)}</button>`);
  return `<div class="side-quick-row">${buttons.join("")}</div>`;
}
document.addEventListener("click", async (event) => {
  const at = event.target.closest && event.target.closest(".side-quick");
  if (!at || at.disabled || at.dataset.sideCopy) return;
  const row = at.closest(".side-quick-row");
  row.querySelectorAll("button").forEach((one) => { one.disabled = true; });
  const words = at.textContent.trim();
  try {
    if (at.dataset.quickPath) await api.post(at.dataset.quickPath, JSON.parse(at.dataset.quickBody || "{}"));
    else await api.post("/api/notifications/chat", { id: at.dataset.quickNote, text: words });
    row.textContent = `✓ ${words}`;
    row.classList.add("answered");
    // KEPT ON THE CARD, NOT ONLY DRAWN (the user, 2026-11-30: "我已经回复的是不是应该保留我回复的内容（不让我再选一次）"):
    // its answer said on it from now on - the panel opened again, the app started again.
    const answeredCard = at.dataset.quickCard || at.dataset.quickNote;
    if (answeredCard && !String(at.dataset.quickPath || "").startsWith("/api/notify/ask/")) {
      api.post("/api/notifications/answered", { id: answeredCard, said: words }).catch(() => {});
    }
    // AND SAID TO THE AGENT, WHICH DOES IT - IN THIS CARD'S OWN CONVERSATION, NOT THE MAIN CHAT (the user, 2026-11-22:
    // "这条消息不仅会作为学习反馈，也会真的在chat里和agent执行"; "你的快速回复，只会给conversation内的回复，不是在主chat里说的").
    const card = at.closest(".side-msg");
    if (at.dataset.quickNote && card && typeof sideReplyOnly === "function") sideReplyOnly(card, sideQuickOrder(words, "this card"), null, words);
  } catch (err) {
    row.querySelectorAll("button").forEach((one) => { one.disabled = false; });
    if (typeof toast === "function") toast(err.message, "error");
  }
});

/* A WORK'S QUESTIONS ABOUT THE SAME REQUEST, ONE (the user, 2026-11-24: one work asked the same thing three times -
   "不需要code backstop, 其它都可以"). A card answered on another card, or asked again in a newer one, says so in place of
   its buttons (app.py `_fold_cards`). */
function sideAnsweredElsewhere(row) {
  // (or its matter done or closed - every card of it ends with it, app.py `_end_cards_of_thing`; the user, 2026-12-08)
  const mark = (row && (row.answered_elsewhere || row.folded_under || row.ended)) || null;
  return mark && typeof mark === "object" ? String(mark.said || "") : "";
}
/* A question still open whose run had another answered since: that one under it, and "Same as the answered one - close"
   - the user says they are the same, the code never (agent/approvals.py `close_as_same`); its answer is that one's, and
   the work is not told again. */
function sideSameAsHtml(same, held) {
  if (!same || !same.id || !held) return "";
  const answered = [String(same.question || ""), same.answer ? `→ ${String(same.answer)}` : ""].filter(Boolean).join(" ");
  return `<div class="side-same-as"><p class="side-note-why chat-message">${escapeHtml("Answered earlier in this work:")} ${
      escapeHtml(answered)}</p><button type="button" class="small side-same-as-close" data-same-key="held:${escapeHtml(String(held))}"
      data-same-as="${escapeHtml(String(same.id))}">${escapeHtml("Same as the answered one - close")}</button></div>`;
}
document.addEventListener("click", async (event) => {
  const button = event.target.closest && event.target.closest(".side-same-as-close");
  if (!button || button.disabled) return;
  button.disabled = true;
  try {
    const said = await api.post("/api/approvals/decide", { key: button.dataset.sameKey, yes: false, same_as: button.dataset.sameAs });
    if (said && said.done === false && said.said) throw new Error(said.said);
    const box = button.closest(".side-same-as");
    // (a thing of a report: its own answers only - never the rest of the report's card)
    // (and a paused work's entry in the Approvals panel, sideWaitingHtml: its answers and box gone, read again soon)
    const card = button.closest(".side-report-answers") || button.closest(".side-note") || button.closest(".side-waiting");
    if (card) card.querySelectorAll(".side-quick-row, .side-report-decide, .side-waiting-answers, .side-waiting-box").forEach((one) => one.remove());
    if (box) box.outerHTML = `<span class="side-report-done">✓ ${escapeHtml("Closed - the same as the one answered")}</span>`;
    SIDE_REPORT_CARDS.clear();                       // read again next time: it waits no more
    if (card && card.classList.contains("side-waiting") && typeof sideActionsLoad === "function") setTimeout(sideActionsLoad, 4000);
  } catch (err) {
    button.disabled = false;
    if (typeof toast === "function") toast(err.message, "error");
  }
});
/* Told the moment it happens (the "card_answered" event): the cards named, their buttons gone, the reason said. */
function sideCardsAnswered(said) {
  if (!SIDE_LOG || !said || !Array.isArray(said.notes)) return;
  said.notes.forEach((id) => {
    sideInLogs(`.side-note[data-note="${CSS.escape(String(id))}"]`).forEach((node) => {
      node.querySelectorAll(".side-quick-row, .side-same-as, .side-report-decide").forEach((one) => one.remove());
      if (said.said && !node.querySelector(".side-answered-elsewhere")) {
        const line = document.createElement("p");
        line.className = "side-note-why side-answered-elsewhere chat-message";
        line.textContent = String(said.said);
        const head = node.querySelector(".side-note-head");
        if (head && head.parentNode === node) head.insertAdjacentElement("afterend", line); else node.prepend(line);
      }
      sideNoteAnswered(node);
    });
  });
}

/* THE INSTRUCTIONS PANEL, IN THE SIDE PANEL (the user, 2026-11-22: "这个panel似乎很卡很笨重，有没有别的实现方法" - "可以的"):
   over the chat, as wide as the panel or all of it; on one side what was handed over - its lines, its words to change, copy
   and save - on the other how it is used and what to check, each a box to tick (kept); a whole project's items, each
   opened in turn. The browser draws it: it scrolls, selects, copies and zooms as any page. */
// Drawn in this page all the same (no drawer's own window): sideHandedPane below.
let sideHandedHere = false;
/* SWITCHING THINGS AT ONCE (the user, 2026-11-26: "现在你切换item的时候感觉很卡"): each thing's panel read once - the others
   read in the background when the panel opens - and the row pressed coloured at once. `${run}:${n}` -> its note. */
const sideHandedNotes = new Map();
let sideHandedWant = "";
async function sideHandedRead(run, n) {
  const key = `${run}:${n}`;
  if (sideHandedNotes.has(key)) return sideHandedNotes.get(key);
  const said = await api.post("/api/work/handed/note", { run, n, quiet: true });
  if (said && said.note) sideHandedNotes.set(key, said.note);
  return (said && said.note) || null;
}
async function sideHandedAhead(note) {
  for (const one of note.items || []) {
    const run = one.run || note.run;            // a thing's: each in the run that handed it (work_record.py)
    if (sideHandedNotes.has(`${run}:${one.n}`)) continue;
    try { await sideHandedRead(run, one.n); } catch (_err) { return; }
  }
}
async function sideHandedSwitch(note, n, at) {
  const run = (at && at.dataset.handedRun) || note.run;
  const key = `${run}:${n}`;
  sideHandedWant = key;
  at.closest(".side-handed")?.querySelectorAll(".side-handed-pick").forEach((one) => one.classList.toggle("chosen", one === at));
  at.closest(".side-handed")?.classList.add("side-handed-loading");
  const next = await sideHandedRead(run, n);
  if (sideHandedWant === key && next) sideHandedPane(next);
}
/* WHERE IT WAS OPENED FROM - back goes there (the user, 2026-11-25: "如果点返回，返回的为什么不是work而是别的panel"). */
let sideHandedFrom = "";
function sideHandedCameFrom() {
  if (sideDrawerNow && sideDrawerNow !== "handed") sideHandedFrom = sideDrawerNow;
}
/* EVERY PANEL OUT OF THE SIDE PANEL, WHOLE OR ITS HEAD ALONE, ITS HEAD PRESSED (the user, 2026-11-30: "不要最小化按钮，但是点一下header
   就是最小化，然后是小屏，最后是现在这样。最小化和小屏是置顶的（就是header位置保持不变）" - "这个功能对所有sidebar延展出的panel都
   加"): "full" - as tall as it was sized whole (floating since 2026-12-09; at first the panel's height); "bar" - its head
   alone; its head where it is, at the top. No "small" between them any more (the user, 2026-12-10: "本来应该点一下就在最小化/
   展开切换，现在好像有一下是没反应的"): floating, the whole one is as tall as they drag it - the small one, dragged as tall, made
   a press that changed nothing; one left small opens whole. Its window sized so (/api/notifications/drawer_size) where it is a window of its own, laid out so here where it is not; each
   as it was itself left (the user, 2026-12-11: "每个打开的大小和位置都是单独保存的" - one for them all before), its place and its
   size the desktop's to keep (ui/desktop.py `_drawer_turned`). */
const SIDE_DRAWER_SIZES = ["full", "bar"];                   // a press on its head: the other one
function sideDrawerSizeKept(which = sideDrawerNow) {
  try { const kept = localStorage.getItem(`side-drawer-size:${which}`); return SIDE_DRAWER_SIZES.includes(kept) ? kept : "full"; }
  catch (_err) { return "full"; }
}
let sideDrawerSizeAsked = "";
function sideDrawerSizeSet(mode, keep = true) {
  mode = SIDE_DRAWER_SIZES.includes(mode) ? mode : "full";
  const marked = [$("#side-visual"), document.querySelector("#side-handed")].filter(Boolean);
  marked.forEach((one) => SIDE_DRAWER_SIZES.forEach((size) => one.classList.toggle(`drawer-size-${size}`, size === mode)));
  document.querySelectorAll("#side-visual .side-visual-head, .side-handed-head").forEach((head) => {
    head.title = sideWords("Press its head: collapsed, or whole again");
  });
  if (keep) { try { localStorage.setItem(`side-drawer-size:${sideDrawerNow}`, mode); } catch (_err) { /* this time only */ } }
  document.body.classList.toggle("side-drawer-bar", mode === "bar");       // its lower edge put away (sideDrawerPageBoot)
  const asked = `${sideDrawerNow}|${mode}`;
  if (SIDE_DRAWER_PAGE && sideDrawerNow && sideDrawerSizeAsked !== asked) {     // a window of its own: the window as tall
    sideDrawerSizeAsked = asked;
    api.post("/api/notifications/drawer_size", { size: mode, which: sideDrawerNow }).catch(() => {});
  }
}
function sideDrawerSizeNext() {
  const now = sideDrawerSizeKept();
  sideDrawerSizeSet(SIDE_DRAWER_SIZES[(SIDE_DRAWER_SIZES.indexOf(now) + 1) % SIDE_DRAWER_SIZES.length]);
}
/* ITS HEAD HELD AND MOVED, ITS WINDOW MOVES - FLOATING (the user, 2026-12-09: "你可以把那些弹出框都变成浮动的，不一定和侧边栏
   在一起"): the desktop follows the pointer till it is let go (ui/desktop.py window_drag), where it is left kept. Told
   apart from a press on the screen's own coordinates (the window moves under the pointer, the page's stay the same). */
let sideDrawerHeadHeld = null;
document.addEventListener("pointerdown", (event) => {
  if (!SIDE_DRAWER_PAGE || event.button !== 0) return;
  const head = event.target.closest && event.target.closest("#side-visual .side-visual-head, .side-handed-head");
  if (!head || event.target.closest("button, a, input, textarea, select")) return;
  event.preventDefault();
  sideDrawerHeadHeld = { x: event.screenX, y: event.screenY };
  api.post("/api/side/window_drag", { which: "drawer", sides: "move" }).catch(() => {});
});
/* A HAND ON ITS HEAD, THE CROSS ONLY ONCE IT MOVES (the user, 2026-12-09: "header只有在拖动的时候才会是十字，不然是手形"). */
document.addEventListener("pointermove", (event) => {
  const held = sideDrawerHeadHeld;
  if (held && !held.up && (Math.abs(event.screenX - held.x) > 4 || Math.abs(event.screenY - held.y) > 4)) {
    document.body.classList.add("side-drawer-moving");
  }
});
document.addEventListener("pointerup", () => {
  if (sideDrawerHeadHeld) sideDrawerHeadHeld.up = true;      // let go: kept for its click (moved or pressed), no cross
  document.body.classList.remove("side-drawer-moving");
});
/* ITS HEAD PRESSED - never one of its buttons, nor words being selected, nor moved: the next size. */
document.addEventListener("click", (event) => {
  const head = event.target.closest && event.target.closest("#side-visual .side-visual-head, .side-handed-head");
  const held = sideDrawerHeadHeld;
  sideDrawerHeadHeld = null;
  if (!head || event.target.closest("button, a, input, textarea, select")) return;
  if (held && (Math.abs(event.screenX - held.x) > 4 || Math.abs(event.screenY - held.y) > 4)) return;
  if (String(window.getSelection && window.getSelection()) !== "") return;
  sideDrawerSizeNext();
});
function sideHandedPane(note) {
  sideHandedCameFrom();
  // IN THE DRAWER'S OWN WINDOW, WHERE THERE IS ONE (sideApartOpen; the user, 2026-11-24: "能不能有不闪的方法"): drawn there;
  // here only where there is none.
  if (!sideHandedHere && !SIDE_DRAWER_PAGE && $("#side-drawer-handed") && sideApartChannel()) {
    sidePick("handed");
    sideOpenAside({ note }).then((apart) => {
      if (apart) return;
      sideHandedHere = true;
      try { sideHandedPane(note); } finally { sideHandedHere = false; }
    });
    return;
  }
  document.querySelector("#side-handed")?.remove();
  // This one kept as read; the others read now, in the background, for a switch at once.
  if (note.run) {
    sideHandedWant = `${note.run}:${note.n || 0}`;
    sideHandedNotes.set(sideHandedWant, note);
    if ((note.items || []).length > 1) setTimeout(() => sideHandedAhead(note), 0);
  }
  const pane = document.createElement("section");
  pane.id = "side-handed";
  pane.className = "side-handed";
  const item = note.item || {};
  const ticked = new Set(note.ticked || []);
  const checks = (note.check || []).map((one, k) => `<label class="side-handed-check"><input type="checkbox" data-handed-tick="${k}"
      ${ticked.has(String(one)) ? "checked" : ""}><span class="chat-message">${linkify(escapeHtml(String(one)))}</span></label>`).join("");
  const project = note.project && typeof note.project === "object" ? note.project : null;
  // EACH A ROW TO CHOOSE, THE ONE SHOWN COLOURED (the user, 2026-11-26: "不要是show, 而是每个Item我可以选（选中的标色)"):
  // pressed, shown in its place - one at a time (2026-11-25).
  const pick = (one, why) => {
    const chosen = String(one.n) === String(note.n || 0) && String(one.run || note.run) === String(note.run) && !project;
    // THE REVIEWER'S LAST POINTS, A DELIVERABLE OF ITS OWN KIND (the user, 2026-12-08: "作为一个特殊deliverable"): marked so.
    const special = one.special === "open points"
      ? `<span class="side-handed-special">${escapeHtml(sideWords("From the review"))}</span>` : "";
    return `<li><button type="button" class="side-handed-pick${chosen ? " chosen" : ""}${special ? " special" : ""}" ${chosen
      ? 'aria-current="true"' : `data-handed-item="${escapeHtml(String(one.n))}" data-handed-run="${
        escapeHtml(String(one.run || note.run || ""))}"`}>${special}<span class="chat-message">${
      escapeHtml(one.title || one.kind || "")}</span>${why ? `<span class="chat-message muted side-handed-why">${
      escapeHtml(why)}</span>` : ""}</button></li>`;
  };
  const items = (note.items || []).map((one) => pick(one, "")).join("");
  // OBSOLETE, FOLDED UNDER WHAT STILL MATTERS, SAID WHY (agent/work_stage/work_record.py; the user, 2026-12-01: "不能是取代，
  // 而是 obsolete ... 他就是不重要了") - never gone; open when the one shown is one of them.
  const gone = note.obsolete || [];
  const showingGone = gone.some((one) => String(one.n) === String(note.n || 0) && String(one.run) === String(note.run));
  const obsolete = gone.length ? `<details class="side-handed-obsolete"${showingGone ? " open" : ""}><summary class="chat-message muted">${
    escapeHtml(sideWords("Obsolete"))} (${gone.length})</summary><ul class="side-handed-picks">${
    gone.map((one) => pick(one, one.why || "")).join("")}</ul></details>` : "";
  // ITS OPEN SAYS WHAT IT OPENS - none when there is nothing to open (the user, 2026-11-26).
  // THE DELIVERABLES' FOLDER, ALWAYS BESIDE IT (the user, 2026-12-08: "固定给一个打开deliverable文件夹的选项(in addition to
  // open file)") - whatever the thing is, the folder its run's deliverables are in (/api/work/handed/folder).
  const opens = (note.run && note.opens ? `<button type="button" class="side-delivered-open" data-handed-open>${
    escapeHtml(sideWords("Open the deliverable ({0})").replace("{0}", sideWords(String(note.opens))))}</button>` : "")
    + (note.run ? `<button type="button" class="side-delivered-open" data-handed-folder>${
      escapeHtml(sideWords("Open the deliverables folder"))}</button>` : "");
  pane.innerHTML = `
    <header class="side-handed-head"><button type="button" class="side-handed-back" title="${escapeHtml("Back to the list")}"
        aria-label="${escapeHtml("Back to the list")}">←</button><span class="side-handed-title">${escapeHtml(note.work || note.title || "")}</span>
      <button type="button" class="side-handed-wide" title="${escapeHtml("Wider")}" aria-label="${escapeHtml("Wider")}">⤢</button>
      <button type="button" class="side-handed-close" title="${escapeHtml("Close")}" aria-label="${escapeHtml("Close")}">✕</button></header>
    <div class="side-handed-body">
      <div class="side-handed-side side-handed-item">
        <h3>${escapeHtml(note.title || "")}</h3>
        ${(item.meta || []).map((line) => `<p class="side-handed-meta chat-message">${escapeHtml(String(line))}</p>`).join("")}
        ${item.text !== undefined && item.text !== "" ? `<textarea class="side-handed-text" spellcheck="false">${escapeHtml(String(item.text || ""))}</textarea>
          <div class="side-handed-actions"><button type="button" class="side-delivered-open" data-handed-copy>${escapeHtml(note.copied ? "Copy again" : "Copy")}</button>
          <button type="button" class="side-delivered-open" data-handed-save hidden>${escapeHtml("Save")}</button>
          ${opens}
          <span class="side-handed-said"></span></div>` : (opens ? `<div class="side-handed-actions">${opens}</div>` : "")}
        ${note.copied ? `<p class="side-handed-copied">${escapeHtml("Copied - paste it with Ctrl+V")}</p>` : ""}
        ${items ? `<ul class="side-handed-picks">${items}</ul>` : ""}
        ${obsolete}
      </div>
      <div class="side-handed-side side-handed-how">
        ${project && project.about ? `<div class="chat-message side-handed-about">${sideLinkPaths(linkify(escapeHtml(project.about)), note.run)}</div>` : ""}
        ${note.how ? `<h4>${escapeHtml("How to use it")}</h4><div class="side-handed-md">${sideLinkPaths(sideMdHtml(note.how), note.run)}</div>` : ""}
        ${checks ? `<h4>${escapeHtml("Check before you use it")}</h4>${checks}` : ""}
      </div>
    </div>`;
  // OUT TO THE LEFT OF THE PANEL, JOINED TO IT (the user, 2026-11-22: "sidebar的左侧（进入主屏幕的位置）弹出一个
  // instruction, 是连着sidebar的那种"): the panel's second layer, the window widened leftwards for it - the chat stays as
  // it is beside it; closed, the panel is as narrow as before. Where the desktop cannot widen it: above the chat.
  const drawer = $("#side-drawer-handed");
  if (drawer) {
    pane.classList.add("in-column");
    pane.querySelector(".side-handed-wide")?.remove();
    drawer.replaceChildren(pane);
    sidePick("handed");
    sideOpenAside();                                 // out to the panel's left, the chat as it is (2026-11-24)
  } else (document.querySelector("#notes-page") || document.body).appendChild(pane);
  sideDrawerSizeSet(sideDrawerSizeKept(), false);           // as it was left
  const words = pane.querySelector(".side-handed-text");
  const saved = pane.querySelector("[data-handed-save]");
  const said = pane.querySelector(".side-handed-said");
  if (words) words.addEventListener("input", () => { if (saved) saved.hidden = false; said.textContent = ""; });
  pane.addEventListener("click", async (event) => {
    const at = event.target.closest("button, input");
    if (!at) return;
    // BACK TO THE LIST OF WHAT WAS HANDED OVER (the user, 2026-11-23: "没有回退（回到instruction列表)的按钮").
    if (at.classList.contains("side-handed-back")) {
      pane.remove();
      const from = sideHandedFrom;
      sideHandedFrom = "";
      if (from && SIDE_DRAWERS[from]) {                  // back where it was opened from - the Work tab, say
        if (SIDE_DRAWER_PAGE) sideDrawerPageOpen(from, {}); else sideDrawer(from);
        return;
      }
      if (sideDrawerNow === "handed") sideHandedList();
      return;
    }
    if (at.classList.contains("side-handed-close")) {
      pane.remove();
      if (pane.classList.contains("in-column") && sideDrawerNow === "handed") sideHideView();
      return;
    }
    if (at.classList.contains("side-handed-wide")) { pane.classList.toggle("wide"); return; }
    try {
      if (at.matches("[data-handed-copy]")) {
        await navigator.clipboard.writeText(words ? words.value : "");
        said.textContent = "✓";
      } else if (at.matches("[data-handed-save]")) {
        sideHandedNotes.delete(`${note.run}:${note.n || 0}`);          // read again next time: changed
        await api.post("/api/work/handed/save", { run: note.run, n: note.n || 0, text: words.value });
        saved.hidden = true;
        said.textContent = "✓";
      } else if (at.matches("[data-handed-open]")) {
        await api.post("/api/work/handed/open", { run: note.run, n: note.n || 0 });
      } else if (at.matches("[data-handed-folder]")) {
        await api.post("/api/work/handed/folder", { run: note.run, n: note.n || 0 });
      } else if (at.matches("[data-handed-item]")) {
        await sideHandedSwitch(note, Number(at.dataset.handedItem) || 0, at);
      } else if (at.matches("[data-handed-tick]")) {
        sideHandedNotes.delete(`${note.run}:${note.n || 0}`);          // its ticks changed: read again next time
        const kept = [...pane.querySelectorAll("[data-handed-tick]")].filter((one) => one.checked)
          .map((one) => String((note.check || [])[Number(one.dataset.handedTick)] || ""));
        await api.post("/api/work/handed/ticks", { run: note.run, n: note.n || 0, ticked: kept });
      }
    } catch (err) { if (typeof toast === "function") toast(err.message, "error"); }
  });
}

/* WHAT THE AGENT FINISHED, BROUGHT HERE (the user, 2026-11-21, plan 3: "工作一做完，就在侧栏推一张结果卡片 ... 点开看"): what
   was done, and each thing it made a press away - opened as Work's own Open opens it. */
/* WHAT WAS HANDED OVER LATELY (GET /api/work/handed/recent; the user, 2026-11-23: "现在instruction打开就一条黑框呀" -
   opened from its tab it had nothing in it): each work told, its things each with Open - its instructions, here. */
async function sideHandedList() {
  const drawer = $("#side-drawer-handed");
  if (!drawer) return;
  drawer.innerHTML = `<p class="side-drawer-empty">${escapeHtml("Loading…")}</p>`;
  let said = null;
  try { said = await api.get("/api/work/handed/recent"); } catch (_err) { said = null; }
  if (drawer.querySelector(".side-handed")) return;          // one opened meanwhile
  const handed = (said && said.handed) || [];
  drawer.innerHTML = handed.length ? `<div class="side-handed-list">${handed.map((one) => `<div class="side-handed-work">
      <div class="side-handed-work-head"><span class="chat-message">${escapeHtml(one.title || "")}</span>
        <span class="muted">${escapeHtml(notesAt(one.at))}</span></div>
      <ul class="side-delivered">${sideMadeOpenHtml(one.run, one.items || [])}</ul></div>`).join("")}</div>`
    : `<p class="side-drawer-empty">${escapeHtml("Nothing handed over yet - when your agent hands work over, its instructions to check it are here.")}</p>`;
}
/* ONGOING WORK, A TAB OF ITS OWN (the user, 2026-11-23: "有一个ongoing work panel (在sidebar上), 里面显示每个chat里打开的ongoing
   work。做好了有deliverable, 然后也会agent在chat上提醒你做好了（并且有链接，点击就是打开那个ongoing work 结果的panel)"): every
   piece of work started from a chat (assign_work - agent/work/chat_work.py), the newest first - its title, its project,
   when it began, where it stands, and done, what it made, each with Open; pressed, ITS panel - what was asked, its steps
   (its own conversation), its references judged, what it made - with ← back to the list. A count on the tab while any
   are going; told by the side events ("ongoing"). */
// "others" said in words (the user, 2026-11-30: "我现在不知道他在waiting on others, 你要explicitly 写出状态呀")
const SIDE_ONGOING_STATES = { starting: "Starting", running: "Running", waiting: "Waiting for you", done: "Done", stopped: "Stopped",
  others: "Waiting on others" };
/* WAITING FOR A CLICK OR FOR AN ANSWER, SAID APART (the user, 2026-11-29: "不是只有要approve什么的才waiting for me 吗"). */
function sideWaitingWords(one) {
  if (!one || one.state !== "waiting") return "";
  return { approval: "Waiting for your approval", answer: "Waiting for your answer" }[one.waiting_for] || "";
}
function sideOngoingBox() {
  let box = $("#side-drawer-ongoing");
  if (box) return box;
  const column = $("#side-visual");
  if (!column) return null;
  box = document.createElement("div");
  box.id = "side-drawer-ongoing";
  box.className = "side-visual-body side-drawer-ongoing";
  box.dataset.drawer = "ongoing";
  box.hidden = true;
  column.appendChild(box);
  return box;
}
/* ITS RED COUNT: ONLY WHAT IS NEW AND NOT SEEN YET (the user, 2026-11-26: "红点是这样，我还没看过的新通知，在panel旁边是红点") -
   each time a work needed them not yet seen, and each approval not yet seen - gone once the drawer is opened
   (POST /api/work/ongoing/seen); what they have seen and still waits is not counted again. One button, one count. */
function sideOngoingCount(finished) {
  sideOngoingCount.last = Math.max(0, Number(finished) || 0);
  const n = sideOngoingCount.last + Math.max(0, Number(sideActions.fresh) || 0);
  const badge = $("#side-ongoing-count");
  if (badge) { badge.textContent = n > 9 ? "9+" : String(n); badge.hidden = !n; }
  document.querySelector('.side-rail [data-drawer="ongoing"]')?.classList.toggle("has-waiting", n > 0);
}
async function sideOngoingLoad() {
  let said = null;
  try { said = await api.get("/api/work/ongoing"); } catch (_err) { return null; }
  // THE RAIL'S RED: WHAT WAITS FOR THE USER, NOT SEEN YET (the user, 2026-12-01: "如果是新的closed, 就不要弹出通知的红点，只有在
  // waiting for you 有红点") - what was finished, stopped or closed told apart, in green, in the drawer.
  sideOngoingCount(said ? sideWorkAll(said).all.filter((one) => sideWorkStateOf(one) === "waiting" && sideWorkUnseen(one)).length : 0);
  return said;
}
/* EVERY WORK CARD OF THE DRAWER, ITS ROUTINES APART - as the drawer lists them and the rail counts them. */
function sideWorkAll(said) {
  const works = (said && said.works) || [];
  const items = (said && said.items) || [];
  // a card pressed and not yet heard back drawn as its reply makes it (sideActivityPending)
  const activity = ((said && said.activity) || []).map((one) => ({ ...sideActivityPending(one), activity: true, began: one.at }));
  const routines = ((said && said.routines) || []).map((one) => ({ ...one, activity: true, began: one.at }));
  const waiting = ((said && said.waiting) || []).map((one) => ({ ...one, began: one.at }));
  const all = [...items, ...works, ...activity, ...waiting].sort((a, b) => (Number(b.one_click && b.state === "waiting") - Number(a.one_click && a.state === "waiting"))
    || String(b.began || "").localeCompare(String(a.began || "")));
  return { works, activity, routines, all };
}
/* WHAT IT HANDED: ONE BUTTON, "Open what it handed you", ITS ONE PANEL - one thing or several (the user, 2026-11-25: "work
   里面，为什么还有2个open"; 2026-11-30: "只有一样交付物时 ... 统一交open the instruction"). */
function sideMadeOpenHtml(run, made, thing = "") {
  if (!run || !(made || []).length) return "";
  // ITS BUTTON ON A LINE OF ITS OWN, ONE LINE UNDER IT (the user, 2026-12-01: "open the instruction这行是不是太高了" - every
  // title strung beside the button ran down a dozen lines): how many and the newest, cut at its end; all of them, one a
  // line, unfolded on asking. Each is in its panel all the same.
  const titles = made.map((item) => String(item.title || item.kind || "")).filter(Boolean);
  const newest = titles[titles.length - 1] || "";
  // A THING'S ONE LINK (2026-12-01): its newest that still matters, whatever its runs handed since
  const last = made[made.length - 1] || {};
  const button = thing ? `<button type="button" class="side-delivered-open" data-side-deliver="${escapeHtml(String(last.run || run))}"
      data-n="${escapeHtml(String(last.n || 0))}" data-side-thing="${escapeHtml(String(thing))}">${escapeHtml(sideWords("Open what it handed you"))}</button>`
    : `<button type="button" class="side-delivered-open"
      data-side-deliver="${escapeHtml(String(run))}" data-n="${escapeHtml(String(made[0].n || 0))}">${escapeHtml(sideWords("Open what it handed you"))}</button>`;
  if (titles.length <= 1) {
    return `<li class="side-made-row">${button}<span class="chat-message side-made-line">${escapeHtml(newest)}</span></li>`;
  }
  return `<li class="side-made-row">${button}<details class="side-made-more"><summary class="chat-message side-made-line">${
    escapeHtml(`${titles.length} ${sideWords("things handed")} · ${sideWords("newest")}: ${newest}`)}</summary>
    <ol class="side-made-all">${titles.slice().reverse().map((one) => `<li class="chat-message">${escapeHtml(one)}</li>`).join("")}</ol></details></li>`;
}
function sideOngoingMade(one) {
  return sideMadeOpenHtml(one.run, one.deliverables || [], typeof one.thing === "string" ? one.thing : "");
}
function sideOngoingStateHtml(one) {
  const words = sideWords(SIDE_ONGOING_STATES[one.state] || one.state || "");
  const more = one.state === "running" ? one.step : (one.state === "waiting" || one.state === "stopped") ? one.why : "";
  return `<span class="side-ongoing-state" data-state="${escapeHtml(String(one.state || ""))}">${escapeHtml(words)}</span>${
    more ? ` <span class="chat-message muted">· ${escapeHtml(String(more))}</span>` : ""}`;
}
/* TAKEN OUT ONLY BY THE USER (the user, 2026-11-26: "work panel只有用户explicitly 移除才移除"): its ×. */
function sideOngoingRemoveHtml(id) {
  return `<button type="button" class="side-ongoing-remove" data-ongoing-remove="${escapeHtml(String(id))}"
    title="${escapeHtml(sideWords("Remove from Work"))}" aria-label="${escapeHtml(sideWords("Remove from Work"))}">×</button>`;
}
/* HOW THE NOTIFICATION MODEL TOLD IT (agent/work/activity.py; the user, 2026-11-26: "要不要单独说还是放到report"). */
const SIDE_ACTIVITY_TOLD = { now: "Told you at once", report: "Kept for the report", merged: "Added to an earlier card",
  card: "Asked as a card of its own", "not told": "Not told" };
function sideActivityToldHtml(one) {
  if (!one || !one.told) return "";
  let words = sideWords(SIDE_ACTIVITY_TOLD[one.told] || one.told);
  if (one.told === "report" && one.report_at) words += ` · ${notesAt(one.report_at)}`;
  if (one.told === "not told" && one.not_told_why) words += ` - ${one.not_told_why}`;
  return `<span class="side-activity-told muted chat-message">${escapeHtml(words)}</span>`;
}
function sideOngoingItemHtml(one) {
  const made = sideOngoingMade(one);                 // whatever its state, once it handed something (2026-11-30)
  return `<div class="side-ongoing-work" role="button" tabindex="0" data-ongoing-open="${escapeHtml(String(one.id))}">
      <div class="side-ongoing-head"><span class="chat-message">${escapeHtml(one.title || "")}</span>
        <span class="muted">${escapeHtml(notesAt(one.began))}</span>${sideOngoingRemoveHtml(one.id)}</div>
      ${one.project ? `<div class="muted chat-message">${escapeHtml(one.project)}</div>` : ""}
      <div>${sideOngoingStateHtml(one)}</div>
      ${one.told ? `<div>${sideActivityToldHtml(one.told)}</div>` : ""}
      ${sideOngoingResumeHtml(one)}
      ${made ? `<ul class="side-delivered">${made}</ul>` : ""}</div>`;
}
/* ITS RESUME, WHERE ONLY THE USER'S PRESS CARRIES IT ON (the user, 2026-11-25: "如果有必须要我点resume的，要写在work里写
   pending"): a work cut off by a restart that could not go on by itself (agent/work/chat_work.py NEEDS_RESUME) - waiting,
   counted with what asks for them, its Resume here (/api/work/continue). */
function sideOngoingResumeHtml(one) {
  if (!one || !one.resume || !one.run) return "";
  return `<div class="side-ongoing-buttons"><button type="button" class="small" data-ongoing-resume="${escapeHtml(String(one.run))}">${
    escapeHtml(sideWords("Resume"))}</button></div>`;
}
document.addEventListener("click", async (event) => {
  const at = event.target.closest && event.target.closest("[data-ongoing-resume]");
  if (!at || at.disabled) return;
  at.disabled = true;
  try {
    await api.post("/api/work/continue", { run: at.dataset.ongoingResume });
    sideOngoingList();
  } catch (err) {
    at.disabled = false;
    toast(err.message, "error");
  }
});
/* EACH TIME A WORK NEEDED THE USER (agent/work/activity.py; the user, 2026-11-26: "遇到用户一定要参与的时候（比如做完了给用户
   汇报，需要用户review, 需要用户resume), 都要交给notification model ... 每次这个决策被trigger的时候把activity要放到work panel里"):
   which work, what it needs, what was said and how it was told, its thing DONE OR CLOSED - two different things ("关闭"和
   "完成"分开显示) - its deliverables to open, its Resume while its run is cut off, and its ×. */
const SIDE_ACTIVITY_NEEDS = { done: "Done - its result for you", answer: "Waiting for your answer", review: "Needs your review",
  resume: "Cut off - press Resume", stopped: "Stopped", others: "Waiting on someone else", yours: "Waiting for you",
  running: "Going again",
  // REPLIED, WITH THE AGENT NOW (chat_work.act; the user, 2026-12-03): what they replied shown, its chat alone left.
  replied: "You replied - the agent takes it from here",
  closed: "Closed", answered: "Answered", accepted: "Taken by you",
  // A QUESTION ENDED WITHOUT THE USER'S ANSWER, SAID AS IT ENDED (chat_work.QUESTION_ENDED; the user, 2026-12-03: "可以的").
  unanswered: "No answer - not asked again", declined: "You said no", expired: "Its time passed",
  // TAKEN BACK BY ITS OWN WORK, NO ANSWER NEEDED (approvals.WITHDRAWN; the user, 2026-12-12: "我觉得这个比较好").
  withdrawn: "Taken back by its work - no answer needed" };
/* EACH CARD THAT WAITS FOR THE USER, ITS BUTTONS (chat_work.actions_of; the user, 2026-11-26: "这些waiting for you, 我应该都
   有选项让我怎么操作吧"): what the server says it may do - an answer's choices and words, looks good / what to change, Resume,
   not needed. Pressed: carried out there (POST /api/work/activity/act), the card moved on and kept with the choice. */
const SIDE_ACT_WORDS = { not_needed: "Not needed", changes: "Needs changes", resume: "Resume", accept: "Looks good",
  did_mine: "I did it" };
/* EVERY CARD ITS CHAT (the user, 2026-12-03: "就这条聊聊每张卡都有，不管有没有其它按钮") - with buttons or none. */
function sideActivityActsHtml(one) {
  const acts = one.actions || [];
  if (!acts.length && !one.id) return "";                 // a routine not yet run: no card to talk of
  const id = escapeHtml(String(one.id));
  const buttons = [];
  let box = "";
  acts.forEach((act) => {
    if (act.do === "answer") {
      (act.choices || []).forEach((choice) => buttons.push(`<button type="button" class="small" data-activity-act="answer"
        data-activity-id="${id}" data-activity-text="${escapeHtml(choice)}">${escapeHtml(choice)}</button>`));
      box = "";                                              // in words: Chat about this
    } else if (act.do === "changes") {
      // WHAT TO CHANGE, SAID IN THE CHAT: the card its reference there (work_card_act "changes").
      buttons.push(sideChatAboutHtml({ kind: "activity", id: String(one.id), title: String(one.title || "").slice(0, 160) },
                                     SIDE_ACT_WORDS.changes));
    } else {
      const words = act.label || SIDE_ACT_WORDS[act.do] || act.do;
      buttons.push(`<button type="button" class="small${act.do === "accept" || act.do === "resume" ? " primary" : ""}"
        data-activity-act="${escapeHtml(act.do)}" data-activity-id="${id}">${escapeHtml(sideWords(words))}</button>`);
    }
  });
  buttons.push(sideChatAboutHtml({ kind: "activity", id: String(one.id), title: String(one.title || "").slice(0, 160) }));
  return `<div class="side-ongoing-buttons side-activity-acts">${buttons.join("")}</div>${box}`;
}
document.addEventListener("click", (event) => {
  const at = event.target.closest && event.target.closest("[data-activity-open-box]");
  if (!at) return;
  const box = document.querySelector(`[data-activity-box="${CSS.escape(at.dataset.activityOpenBox)}"]`);
  if (box) { box.hidden = !box.hidden; const field = box.querySelector("input"); if (field && !box.hidden) field.focus(); }
});
document.addEventListener("click", async (event) => {
  const at = event.target.closest && event.target.closest("[data-activity-act]");
  if (!at || at.disabled) return;
  const id = at.dataset.activityId;
  let text = at.dataset.activityText || "";
  if (at.dataset.activityFromBox) {
    const field = document.querySelector(`[data-activity-words="${CSS.escape(id)}"]`);
    text = field ? field.value.trim() : "";
    if (!text) { if (field) field.focus(); return; }
  }
  at.disabled = true;
  // THE CARD ANSWERED AT ONCE, CARRIED OUT BEHIND (the user, 2026-12-05: "这些卡我点按钮之后很卡，不能先把卡清空了后台再操作
  // 吗" - "做吧"): what they replied shown and its buttons gone the moment it is pressed - kept so while the server
  // takes it (SIDE_ACT_PENDING, sideWorkAll), the list read again quietly a little later; refused - the card as it was.
  const action = at.dataset.activityAct;
  const words = text || at.textContent.trim();
  SIDE_ACT_PENDING.set(id, { action, words, at: new Date().toISOString() });
  sideActivityPressed(at.closest(".side-activity"), action, words);
  try {
    await api.post("/api/work/activity/act", { id, action, text });
    setTimeout(() => { SIDE_ACT_PENDING.delete(id); sideOngoingList(); }, SIDE_ACT_AGAIN_MS);
  } catch (err) {
    SIDE_ACT_PENDING.delete(id);
    sideOngoingList();
    if (typeof toast === "function") toast(err.message, "error");
  }
});
/* PRESSED, NOT YET HEARD BACK: each card's reply as it was pressed (`id` -> {action, words, at}). */
const SIDE_ACT_PENDING = new Map();
const SIDE_ACT_AGAIN_MS = 4000;
/* A CARD AS ITS REPLY MAKES IT, BEFORE THE SERVER HAS SAID SO: replied (Resume - going again), its buttons gone save its
   chat, what was replied under it. */
function sideActivityPending(one) {
  const pending = one && SIDE_ACT_PENDING.get(String(one.id));
  if (!pending || (one.replied && one.replied.at >= pending.at)) return one;
  return { ...one, needs: pending.action === "resume" ? "running" : "replied", actions: [],
           replied: { do: pending.action, words: pending.words, at: pending.at }, handed_failed: null };
}
function sideActivityPressed(card, action, words) {
  if (!card) return;
  const state = card.querySelector(".side-ongoing-state");
  if (state) {
    state.dataset.state = "running";
    state.textContent = sideWords(SIDE_ACTIVITY_NEEDS[action === "resume" ? "running" : "replied"]);
  }
  card.querySelectorAll(".side-activity-chose, .side-activity-failed").forEach((one) => one.remove());
  const acts = card.querySelector(".side-activity-acts");
  if (!acts) return;
  acts.querySelectorAll("button:not(.side-chat-about)").forEach((one) => one.remove());
  acts.insertAdjacentHTML("beforebegin", `<div class="chat-message side-activity-chose">${escapeHtml(sideWords("You replied"))}: ${
    escapeHtml(sideWords(words))} <span class="muted">· ${escapeHtml(notesAt(new Date().toISOString()))}</span></div>`);
}
document.addEventListener("keydown", (event) => {
  const field = event.target.closest && event.target.closest("[data-activity-words]");
  if (!field || event.key !== "Enter") return;
  event.preventDefault();
  const send = field.parentElement && field.parentElement.querySelector("[data-activity-from-box]");
  if (send) send.click();
});
const SIDE_THING_ENDED = { done: "Done", closed: "Closed - not done" };
/* WHAT IT WAITS ON, FROM WHOM, UNTIL WHEN - and that its coming wakes the work (agent/work_stage/waits.py). */
function sideWaitingOnHtml(wait) {
  if (!wait || !(wait.for || (wait.parts || []).length)) return "";
  const next = wait.next_check ? ` ${sideWords("Next look")}: ${notesAt(wait.next_check)}.` : "";
  return `${sideWaitPartsHtml(wait)}
    <div class="muted side-waiting-on-note">${escapeHtml(sideWords("It carries on by itself when this comes.") + next)}</div>`;
}
/* WHAT A WAIT IS FOR, EACH PART SAID SHORT (the user, 2026-12-01: "waiting on others, 是不是应该就写waiting on 什么，而不是整个
   的描述"; several at once on one card, under Waiting for you while any is theirs): a line a part - whose it is and its
   label, the user's first - then until when; the work's own words for it folded under Details. */
function sideWaitPartsHtml(wait) {
  const parts = (wait.parts || []).length ? wait.parts
    : [{ label: wait.for || "", for: wait.for || "", from: wait.from || "", on: wait.on || "" }];
  const lines = parts.map((one) => `<div class="chat-message side-wait-part" data-on="${escapeHtml(String(one.on || ""))}"><strong>${
    escapeHtml(sideWords(one.on === "you" ? "Waiting for you" : "Waiting on others"))}:</strong> ${escapeHtml(one.label || one.for || "")}</div>`).join("");
  const until = wait.until ? `<div class="muted side-wait-until">${escapeHtml(`${sideWords("until")} ${notesAt(wait.until)}`)}</div>` : "";
  const said = parts.filter((one) => one.for && one.for !== one.label)
    .map((one) => `<li>${escapeHtml([one.for, one.from && `${sideWords("from")} ${one.from}`].filter(Boolean).join(" · "))}</li>`).join("");
  return `<div class="side-waiting-on">${lines}${until}${said ? `<details class="side-wait-said"><summary>${
    escapeHtml(sideWords("Details"))}</summary><ul class="chat-message">${said}</ul></details>` : ""}</div>`;
}
/* A TASK THAT WAITS, WITH NO CARD OF ITS OWN (chat_work.waiting_list; the user, 2026-11-26: "现在你所有waiting task, 要显示
   在work 里（这个不能手动关掉，只能让agent关掉)") - no ×: it leaves when the agent ends the wait. */
function sideWaitingCardHtml(one) {
  const project = one.project_title && one.project_title !== one.work ? one.project_title : "";
  return `<div class="side-ongoing-work side-waiting-card" data-waiting="${escapeHtml(String(one.id))}">
      <div class="side-ongoing-head"><span class="chat-message">${escapeHtml(one.work || "")}</span>
        <span class="muted">${escapeHtml(notesAt(one.at))}</span></div>
      ${project ? `<div class="muted chat-message">${escapeHtml(project)}</div>` : ""}
      <div><span class="side-ongoing-state" data-state="waiting">${escapeHtml(sideWords(
        one.waiting_on && one.waiting_on.on === "you" ? "Waiting for you" : "Waiting on someone else"))}</span></div>
      ${sideWaitingOnHtml(one.waiting_on)}
      <div class="side-ongoing-buttons side-activity-acts">${sideChatAboutHtml({ kind: "thing", id: String(one.id || ""),
        title: String(one.work || "").slice(0, 160) })}</div></div>`;
}
function sideActivityHtml(one) {
  const needs = String(one.needs || "done");
  const thing = one.thing && SIDE_THING_ENDED[one.thing.status]
    ? ` <span class="side-thing-ended" data-ended="${escapeHtml(one.thing.status)}">${escapeHtml(sideWords(SIDE_THING_ENDED[one.thing.status]))}</span>` : "";
  const made = (one.deliverables || []).length ? sideOngoingMade({ run: one.run, deliverables: one.deliverables }) : "";
  const project = one.project_title && one.project_title !== one.work ? one.project_title : "";
  return `<div class="side-ongoing-work side-activity" data-activity="${escapeHtml(String(one.id))}">
      <div class="side-ongoing-head"><span class="chat-message">${escapeHtml(one.work || one.title || "")}${
        typeof instrHelpHtml === "function" ? instrHelpHtml("work-cards") : ""}</span>
        <span class="muted">${escapeHtml(notesAt(one.at))}</span>${one.held ? "" : sideOngoingRemoveHtml(one.id)}</div>
      ${project ? `<div class="muted chat-message">${escapeHtml(project)}</div>` : ""}
      <div><span class="side-ongoing-state" data-state="${escapeHtml(["done", "answered", "accepted"].includes(needs) ? "done"
        : ["stopped", "closed", "unanswered", "declined", "expired"].includes(needs) ? "stopped"   // ended: drawn as stopped
        : needs === "running" || needs === "replied" ? "running" : "waiting")}">${
        escapeHtml(sideWords(SIDE_ACTIVITY_NEEDS[needs] || needs))}</span>${thing}</div>
      <div>${sideActivityToldHtml(one)}</div>${sideWaitingOnHtml(one.waiting_on)}
      ${one.title && one.title !== one.work ? `<div class="chat-message side-activity-said">${escapeHtml(one.title)}</div>` : ""}
      ${one.replied && one.replied.words ? `<div class="chat-message side-activity-chose">${escapeHtml(sideWords("You replied"))}: ${
        escapeHtml(sideWords(one.replied.words))} <span class="muted">· ${escapeHtml(notesAt(one.replied.at))}</span></div>`
        : one.chose ? `<div class="chat-message side-activity-chose">${escapeHtml(sideWords("You chose"))}: ${escapeHtml(one.chose)}</div>` : ""}
      ${one.handed_failed ? `<div class="chat-message side-activity-failed">${escapeHtml(sideWords("Not handed over - press again"))}: ${
        escapeHtml(sideWords(one.handed_failed.chose || ""))} <span class="muted">(${escapeHtml(one.handed_failed.said || "")})</span></div>` : ""}
      ${sideActivityActsHtml(one)}
      ${made ? `<ul class="side-delivered">${made}</ul>` : ""}${sideRoutineHtml(one)}</div>`;
}
/* WHICH PART OF WORK A THING STANDS IN, BY ITS STATE (the user, 2026-11-26): waiting for you - an answer, a review, a
   Resume, a press; running; finished; stopped. A routine is in the routines' part (sideOngoingList). */
/* "Waiting on others" LAST, AND DIM (the user, 2026-11-26: "放到最后，用暗色吧") - nothing in it is the user's to do. */
const SIDE_WORK_STATES = [["waiting", "Waiting for you"], ["running", "Running"], ["routines", "Routines"],
  ["finished", "Finished"], ["stopped", "Stopped"], ["closed", "Closed"], ["others", "Waiting on others"]];
function sideWorkStateOf(one) {
  // ON WHOM, AS THE WORK SAID IT (the user, 2026-11-30: "agent可以说是waiting for 谁" - "按这个改"): on the user - Waiting for you
  if (one.waiting) return one.waiting_on && one.waiting_on.on === "you" ? "waiting" : "others";
  if (one.activity) return { answer: "waiting", review: "waiting", resume: "waiting", yours: "waiting", stopped: "stopped", others: "others",
    running: "running", replied: "running", closed: "closed", unanswered: "closed", declined: "closed", expired: "closed",
    withdrawn: "closed" }[one.needs] || "finished";
  if (one.one_click) return one.state === "waiting" ? "waiting" : "finished";
  return { waiting: "waiting", done: "finished", stopped: "stopped" }[one.state] || "running";
}
function sideWorkSubHtml(key, label, count, inner, fresh = false) {
  const folded = sideWorkFolded();
  const cat = `work-${key}`;
  return `<details class="side-work-sub" data-work-cat="${cat}" data-open-first="1"${folded.has(cat) ? "" : " open"}><summary>
      <span>${escapeHtml(sideWords(label))}</span> <span class="muted">${escapeHtml(String(count))}</span>${
      fresh ? (key === "waiting" ? sideNewCount(fresh) : sideUnreadHtml(fresh)) : ""}</summary>${inner}</details>`;
}
/* NOT READ YET, QUIETLY (the user, 2026-12-01: "closed, finished, stopped 可以用绿色的字显示多少个还没读之类（读了之后XX unread就
   消失)"): green words, no red - gone once seen, as the red is. */
function sideUnreadHtml(n) {
  const many = Math.max(1, Number(n) || 0);
  return ` <span class="side-unread">${escapeHtml(`${many} ${sideWords("unread")}`)}</span>`;
}
/* A ROUTINE IN ITS PART: its card of results - or, none yet, the routine itself: how often, its next time. */
function sideRoutineCardHtml(one) {
  if (one.id) return sideActivityHtml(one);
  return `<div class="side-ongoing-work side-activity side-routine-bare">
      <div class="side-ongoing-head"><span class="chat-message">${escapeHtml(one.work || "")}</span></div>
      ${sideRoutineHtml(one)}<div class="muted side-routine-line">${escapeHtml(sideWords("No result yet"))}</div></div>`;
}
/* A ROUTINE'S RESULTS ON ONE CARD (agent/work/chat_work.py _one_card_a_routine; the user, 2026-11-26: "定期任务所有的汇报
   collapose在一个work下，只是不同时间有不同的结果"): how often it runs - paused, removed, running now - and its earlier
   results under the newest, each by its time, folded till opened. */
function sideRoutineHtml(one) {
  if (!one.routine) return "";
  const state = one.routine_going ? sideWords("Running now") : one.routine_state === "paused" ? sideWords("Paused")
    : one.routine_state === "removed" ? sideWords("Removed") : "";
  const line = `<div class="side-routine-line muted"><span>${escapeHtml(sideWords("Routine"))}</span>${
    one.routine_repeats ? ` · <span class="chat-message">${escapeHtml(one.routine_repeats)}</span>` : ""}${
    state ? ` · <span>${escapeHtml(state)}</span>` : ""}${one.routine_next && one.routine_state !== "paused"
    ? ` · <span>${escapeHtml(sideWords("Next"))} ${escapeHtml(one.routine_next)}</span>` : ""}</div>`;
  const runs = one.runs || [];
  if (!runs.length) return line;
  const rows = runs.map((run) => `<li><span class="muted">${escapeHtml(notesAt(run.at))}</span>
      <span class="chat-message">${escapeHtml(run.title || run.status || "")}</span>${
      run.say ? `<div class="chat-message side-routine-say">${escapeHtml(String(run.say).slice(0, 400))}</div>` : ""}</li>`).join("");
  return `${line}<details class="side-routine-runs"><summary>${escapeHtml(sideWords("Earlier results ({0})").replace("{0}", String(runs.length)))}</summary>
    <ol class="side-routine-list">${rows}</ol></details>`;
}
/* APPROVALS AND WORK, ONE DRAWER UNDER ONE BUTTON, EACH ITS OWN CATEGORY THAT FOLDS (the user, 2026-11-26: "approves和work放
   一起吧，显示的时候是不同类(每个category可以collapose, 但是都是一个按钮触发)"). Which are folded: this viewer's own, kept. */
const SIDE_WORK_FOLDED = "side-work-folded";
function sideWorkFolded() {
  try { return new Set(JSON.parse(localStorage.getItem(SIDE_WORK_FOLDED) || "[]")); } catch (_err) { return new Set(); }
}
function sideTrashHtml(one) {
  return `<div class="side-ongoing-work side-trash-one">
      <div class="side-ongoing-head"><span class="chat-message">${escapeHtml(one.title || "")}</span>
        <button type="button" class="side-delivered-open" data-ongoing-restore="${escapeHtml(String(one.id))}">${escapeHtml(sideWords("Put back"))}</button></div>
      ${one.project ? `<div class="muted chat-message">${escapeHtml(one.project)}</div>` : ""}
      <div class="muted">${escapeHtml(sideWords("Removed"))} ${escapeHtml(notesAt(one.removed_at))}</div></div>`;
}
document.addEventListener("click", async (event) => {
  const at = event.target.closest && event.target.closest("[data-ongoing-restore]");
  if (!at) return;
  at.disabled = true;
  try {
    await api.post("/api/work/ongoing/restore", { id: at.dataset.ongoingRestore });
    const box = sideOngoingBox();
    if (box) box.innerHTML = "";
    sideOngoingList();
  } catch (err) {
    at.disabled = false;
    if (typeof toast === "function") toast(err.message, "error");
  }
});
// `open`: open unless folded by this viewer - or, false, folded unless opened (the trash).
function sideWorkCatHtml(cat, label, count, inner, open = true, fresh = false, unread = 0) {
  const folded = sideWorkFolded();
  const shown = open ? !folded.has(cat) : folded.has(`${cat}:open`);
  // A RED DOT WHERE SOMETHING IS NEW (the user, 2026-11-27: "我展开之后你的side panel也要有红点notification (告诉我在哪里有
  // new addition)" - in place of 2026-11-26's "这个work里面就不用红点了"): on the category, its part and the card - red only
  // for what waits for the user (2026-12-01), the rest not read yet in green (`unread`).
  return `<details class="side-work-cat" data-work-cat="${cat}" data-open-first="${open ? "1" : "0"}"${shown ? " open" : ""}><summary>
      <span>${escapeHtml(sideWords(label))}</span>${fresh ? sideNewCount(fresh) : ""}${unread ? sideUnreadHtml(unread) : ""}</summary>${inner}</details>`;
}
/* WHAT WAS NEW WHEN THE WORK DRAWER WAS OPENED: marked till it is opened again (sidePick) - counted seen at once. */
const sideWorkNew = new Set();
const SIDE_NEW_DOT = '<i class="side-new-dot" aria-label="new"></i>';
/* HOW MANY ARE NEW, IN RED, AS THE RAIL'S COUNT (the user, 2026-11-30: "这个弹出的红点，可以再明显一点，和那个work panel上
   显示的红色的1一样，显示红色数字"): on a category and its part - a card keeps its dot. `n`: a number, or true for one. */
function sideNewCount(n) {
  const many = n === true ? 1 : Math.max(1, Number(n) || 0);
  const shown = many > 9 ? "9+" : String(many);
  return `<i class="side-new-dot side-new-count" aria-label="${escapeHtml(`${many} ${sideWords("new")}`)}">${shown}</i>`;
}
function sideWorkKey(one) {
  return `${one.activity ? "a" : one.one_click ? "c" : one.waiting ? "o" : "w"}:${one.id}`;
}
/* NOT SEEN YET, AS THE SERVER SAYS IT - nothing kept (sideWorkIsNew keeps it marked till the drawer opens again). */
function sideWorkUnseen(one) {
  return one.activity ? !one.seen || one.seen === "False" : one.new === true;
}
function sideWorkIsNew(one) {
  const key = sideWorkKey(one);
  if (sideWorkUnseen(one)) sideWorkNew.add(key);
  return sideWorkNew.has(key);
}
document.addEventListener("toggle", (event) => {
  const cat = event.target && event.target.dataset && event.target.dataset.workCat;
  if (!cat) return;
  // opened by a search, or anything while it searches: not the user's fold (sideWorkSearchApply)
  if (event.target.dataset.searchOpened || sideWorkWords().length) return;
  const folded = sideWorkFolded();
  if (event.target.dataset.openFirst === "0") {                  // the trash: remembered when opened
    if (event.target.open) folded.add(`${cat}:open`); else folded.delete(`${cat}:open`);
  } else if (event.target.open) folded.delete(cat); else folded.add(cat);
  try { localStorage.setItem(SIDE_WORK_FOLDED, JSON.stringify([...folded])); } catch (_err) { /* kept this time only */ }
}, true);
document.addEventListener("click", async (event) => {
  const at = event.target.closest && event.target.closest("[data-ongoing-remove]");
  if (!at) return;
  event.stopPropagation();
  at.disabled = true;
  try {
    await api.post("/api/work/ongoing/remove", { id: at.dataset.ongoingRemove });
    const box = sideOngoingBox();
    if (box) box.innerHTML = "";
    sideOngoingList();
  } catch (err) {
    at.disabled = false;
    if (typeof toast === "function") toast(err.message, "error");
  }
}, true);
/* OPENED AGAIN, NEVER EMPTIED FIRST (the user, 2026-11-30: "这个work打开的时候，他的这些waiting on others之类的panel会闪一下"):
   the list stays as it was till the new one is read - emptied only when one work's own view is open in its place. */
/* THE WORK DRAWER'S SEARCH BY WORD (the user, 2026-12-08: "那个work panel 也有search bar (根据keyword search)"), as the
   Collections' (sideCollectionsDraw): in what is drawn, nothing asked of the server - each card kept only with every word
   typed in it, any case; a part with none of them put away; a part folded and holding one opened while it searches -
   folded again once the search is emptied, the folds kept as the user left them (the toggle below keeps none meanwhile). */
function sideWorkSearchHtml() {
  const words = sideWords("Search by word");
  return `<div class="side-collected-search side-work-search">
      <input type="search" data-work-words placeholder="${escapeHtml(words)}" aria-label="${escapeHtml(words)}">
    </div>
    <p class="side-drawer-empty side-work-search-none" hidden>${escapeHtml(sideWords("Nothing found"))}</p>`;
}
function sideWorkWords() {
  const input = document.querySelector("#side-drawer-ongoing [data-work-words]");
  return input ? input.value.toLowerCase().split(/\s+/).filter(Boolean) : [];
}
const SIDE_WORK_CARDS = ".side-ongoing-work, .side-action, .side-approved-row";
function sideWorkSearchApply() {
  const box = document.getElementById("side-drawer-ongoing");
  if (!box || !box.querySelector("[data-work-words]")) return;
  const words = sideWorkWords();
  let found = 0;
  box.querySelectorAll(SIDE_WORK_CARDS).forEach((card) => {
    const text = card.textContent.toLowerCase();
    const miss = words.length > 0 && !words.every((word) => text.includes(word));
    card.classList.toggle("side-search-miss", miss);
    if (!miss) found += 1;
  });
  box.querySelectorAll("details.side-work-cat, details.side-work-sub").forEach((part) => {
    if (!words.length) {
      part.classList.remove("side-search-miss");
      if (part.dataset.searchOpened) { delete part.dataset.searchOpened; part.open = false; }
      return;
    }
    const holds = [...part.querySelectorAll(SIDE_WORK_CARDS)].some((card) => !card.classList.contains("side-search-miss"));
    part.classList.toggle("side-search-miss", !holds);
    if (holds && !part.open) { part.dataset.searchOpened = "1"; part.open = true; }
  });
  const none = box.querySelector(".side-work-search-none");
  if (none) none.hidden = !words.length || found > 0;
}
document.addEventListener("input", (event) => {
  if (event.target && event.target.matches && event.target.matches("[data-work-words]")) sideWorkSearchApply();
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape" || !(event.target && event.target.matches && event.target.matches("[data-work-words]"))) return;
  if (!event.target.value) return;                 // empty: Esc as ever (the drawer shut)
  event.preventDefault();
  event.stopPropagation();
  event.target.value = "";
  sideWorkSearchApply();
}, true);
/* THE WORK LIST TIMED, ONE LINE IN THE TRAIL (the user, 2026-12-08: "为什么这个panel点击，加载个work 这么慢" - "先量"): from
   the press of the rail's button (when this open came of one), the list asked, its answer back - the server's own time
   in it, each part (api/routes.py work_ongoing) - put in the page, and on the screen (a frame drawn after). */
function sideOngoingTimed(clicked, asked, answered, redrawn, server) {
  const put = Date.now();
  requestAnimationFrame(() => requestAnimationFrame(() => {
    const shown = Date.now();
    const parts = server && typeof server === "object"
      ? Object.entries(server).map(([key, value]) => `${key} ${value}`).join(", ") : "none said";
    sideTrail(`work list timed: ${clicked ? `press -> asked ${asked - clicked} ms, ` : ""}asked -> answer ${answered - asked} ms, `
      + `put in the page ${put - answered} ms (${redrawn ? "drawn anew" : "the same, left"}), on screen ${shown - put} ms`
      + `${clicked ? `; press -> on screen ${shown - clicked} ms` : ""} | the server: ${parts}`);
  }));
}
function sideOngoingFresh() {
  const box = sideOngoingBox();
  if (box && box.querySelector(".side-ongoing-one")) { box.innerHTML = ""; box._drawn = ""; }
}
async function sideOngoingList(clicked = 0) {
  const box = sideOngoingBox();
  if (!box) return;
  // HOW LONG, EACH STEP (the user, 2026-12-08: "加载个work 这么慢" - "先量"): a Debugger build's trail only.
  const timed = SIDE_TRAIL_ON !== false;
  const asked = timed ? Date.now() : 0;
  if (!box.children.length) box.innerHTML = `<p class="side-drawer-empty">${escapeHtml(sideWords("Loading…"))}</p>`;
  const said = await sideOngoingLoad();
  const answered = timed ? Date.now() : 0;
  if (box.querySelector(".side-ongoing-one")) return;          // one opened meanwhile
  // ITS ONE-CLICK ITEMS WITH THEM (agent/work/waiting_items.py; the user, 2026-11-24): those waiting first, then by time.
  const { works, activity, routines, all } = sideWorkAll(said);
  // EACH STATE A PART OF ITS OWN, THE ROUTINES ONE TOO (the user, 2026-11-26: "你的routinue task 单独有一个subsection (在work
  // 之下吧)。除了routinue之外，不同states (waiting for you, finished 这都是分单独的category)"): each folds, as this viewer left it.
  const parts = { waiting: [], others: [], running: [], routines: routines, finished: [], stopped: [], closed: [] };
  all.forEach((one) => parts[sideWorkStateOf(one)].push(one));
  const card = (one) => (one.routine ? sideRoutineCardHtml(one) : one.waiting ? sideWaitingCardHtml(one)
    : one.activity ? sideActivityHtml(one)
    : one.one_click ? sideOngoingClickHtml(one) : sideOngoingItemHtml(one));
  // A NEW ONE MARKED, ITS PART AND THE WORK TOO (the user, 2026-11-27) - in red only where it waits for the user, in
  // green elsewhere (2026-12-01).
  const drawn = (key) => (one) => (sideWorkIsNew(one)
    ? card(one).replace('class="side-ongoing-work', `class="side-ongoing-work ${key === "waiting" ? "side-new" : "side-new side-unread-card"}`)
    : card(one));
  const freshIn = (list) => list.filter(sideWorkIsNew).length;     // how many (sideNewCount)
  const work = all.length || routines.length ? SIDE_WORK_STATES.filter(([key]) => parts[key].length)
    .map(([key, label]) => sideWorkSubHtml(key, label, parts[key].length,
      `<div class="side-ongoing-list">${parts[key].map(drawn(key)).join("")}</div>`, freshIn(parts[key]))).join("")
    : `<p class="side-drawer-empty">${escapeHtml(sideWords("No work yet - what the agent works on for you, and each time it needs you, is followed here."))}</p>`;
  // EACH ITS OWN CATEGORY (the user, 2026-11-26); the approvals drawn into theirs.
  // THE TRASH, LAST AND FOLDED: what was removed, kept three days to put back (the user, 2026-11-26: "work 要有一个垃圾箱，
  // 清掉的东西保存3天，这样可以误删了resume").
  const trash = (said && said.trash) || [];
  // THE WORK FIRST, THEN THE APPROVALS (the user, 2026-11-26: "approvals 放在work 后面").
  const html = sideWorkCatHtml("work", "Work", all.length + routines.length, work, true,
    freshIn(parts.waiting), freshIn([...all, ...routines]) - freshIn(parts.waiting))
    // THE QUESTIONS APART FROM THE APPROVALS (the user, 2026-11-29: "approve不都是什么给权限这种东西吗" - "审批面板只放审批 ...
    // 后台工作：问题只在工作会话里显示"): a work paused for an answer, its own category; the approvals, clicks alone.
    + sideWorkCatHtml("questions", "Questions for you", sideActions.asked || 0, '<div id="side-drawer-questions" class="side-drawer-actions"></div>',
      true, false)
    + sideWorkCatHtml("approvals", "Approvals", sideActions.left, '<div id="side-drawer-actions" class="side-drawer-actions"></div>',
      true, sideActions.newAtOpen.size)
    + (trash.length ? sideWorkCatHtml("trash", "Trash", 0, `<p class="side-drawer-note">${escapeHtml(sideWords("Removed in the last 3 days - put back what you need."))}</p>
      <div class="side-ongoing-list">${trash.map(sideTrashHtml).join("")}</div>`, false) : "");
  // THE SAME AS SHOWN: LEFT AS IT IS - read again on each open and each change, drawn again only when it differs
  const redrawn = box._drawn !== html || !box.querySelector(".side-work-cat");
  if (redrawn) {
    // ITS SEARCH ABOVE, DRAWN ONCE (sideWorkSearchApply): what is typed in it stays as the lists under it are drawn again.
    let lists = box.querySelector(":scope > .side-work-lists");
    if (!lists) {
      box.innerHTML = `${sideWorkSearchHtml()}<div class="side-work-lists"></div>`;
      lists = box.querySelector(":scope > .side-work-lists");
    }
    lists.innerHTML = html;
    box._drawn = html;
  }
  sideWorkSearchApply();
  if (timed) sideOngoingTimed(clicked, asked, answered, redrawn, said && said.timing);
  sideActionsLoad();
  // Seen: what is done counted as seen, the count gone - here and on the panel's rail (the drawer's own window tells it).
  if (works.some((one) => one.state === "done") || [...activity, ...routines].some((one) => !one.seen)) {
    api.post("/api/work/ongoing/seen", {}).then(() => {
      sideOngoingCount(0);                                         // seen: nothing new left
      if (SIDE_DRAWER_PAGE) sideApartSay({ again: "ongoing" });
    }).catch(() => {});
  }
}
/* A ONE-CLICK ITEM (agent/work/waiting_items.py; the user, 2026-11-24: "这里你应该把这个放到ongong work里，然后变成一个one click
   checker, 让我点（或者给我什么操作让我做)"): its title, one line of what it does and what it changes, where it stands - and,
   while it waits, its button (Approve / its answers -> /api/approvals/decide, or an action request's own approve route) or
   the user's own steps, numbered, each command copyable, with Done. */
const SIDE_ONGOING_CLICK_STATES = { waiting: "Waiting for you", done: "Done", settled: "Settled" };
function sideOngoingClickHtml(one) {
  const state = String(one.state || "");
  return `<div class="side-ongoing-work side-ongoing-click" role="button" tabindex="0" data-ongoing-open="${escapeHtml(String(one.id))}">
      <div class="side-ongoing-head"><span class="chat-message">${escapeHtml(one.title || "")}</span>
        <span class="muted">${escapeHtml(notesAt(one.began))}</span></div>
      ${one.does ? `<div class="chat-message side-ongoing-does">${escapeHtml(one.does)}</div>` : ""}
      <div><span class="side-ongoing-state" data-state="${escapeHtml(state)}">${escapeHtml(sideWords(SIDE_ONGOING_CLICK_STATES[state] || state))}</span></div>
      ${state === "waiting" ? sideOngoingButtonsHtml(one) : ""}</div>`;
}
function sideOngoingButtonsHtml(one) {
  const id = escapeHtml(String(one.id || ""));
  const button = one.button || {};
  const press = (route, yes, label, more = "") => `<button type="button" class="small" data-ongoing-press="${id}" data-route="${route}"
    data-yes="${yes ? "1" : "0"}"${more}>${escapeHtml(label)}</button>`;
  if (one.kind === "steps") {
    return `${sideOngoingStepsHtml(one.steps)}<div class="side-ongoing-buttons">${press("done", true, sideWords("Done"))}</div>`;
  }
  if (button.route === "action") {
    const at = ` data-request="${escapeHtml(String(button.id || ""))}"`;
    return `<div class="side-ongoing-buttons">${press("action", true, sideWords(button.yes || "Approve"), at)}${press("action", false, sideWords(button.no || "Decline"), at)}</div>`;
  }
  const key = ` data-key="${escapeHtml(String(button.key || ""))}"`;
  const choices = (button.choices || []).map((choice) => press("approvals", true, String(choice), `${key} data-text="${escapeHtml(String(choice))}"`)).join("");
  const answer = "";                                       // in words: Chat about this (sideOngoingChatHtml)
  const yes = button.answer ? "" : press("approvals", true, sideWords(button.yes || "Approve"), key);
  return `<div class="side-ongoing-buttons">${choices}${yes}${press("approvals", false, sideWords(button.no || "Decline"), key)}</div>${answer}`;
}
function sideOngoingStepsHtml(steps) {
  const items = (steps || []).map((step) => `<li><span class="chat-message">${escapeHtml(step.do || "")}</span>${step.command
    ? `<div class="side-ongoing-command"><code class="chat-message">${escapeHtml(step.command)}</code>
        <button type="button" class="small side-ongoing-copy" data-copy="${escapeHtml(step.command)}">${escapeHtml(sideWords("Copy"))}</button></div>` : ""}</li>`).join("");
  return items ? `<ol class="side-ongoing-steps side-ongoing-todo">${items}</ol>` : "";
}
/* ITS STRUCTURED EXPLANATION (the user, 2026-11-24: "ongoing work 要解释清楚context和前因后果，并且我这步的目的和影响（structured
   explanation)"): a headline, then each part under its heading - background, where it stands now, what you do, its purpose,
   its effect - each point's head in bold. In the display language already (the server's). */
function sideOngoingExplainedHtml(explained) {
  const parts = ((explained || {}).parts || []).filter((part) => (part.points || []).length);
  if (!parts.length) return "";
  return `<div class="side-ongoing-explained">${explained.headline ? `<p class="chat-message side-ongoing-headline">${escapeHtml(explained.headline)}</p>` : ""}${
    parts.map((part) => `<h4 class="chat-message">${escapeHtml(part.label || "")}</h4><ul class="side-ongoing-points">${
      (part.points || []).map((point) => `<li class="chat-message">${point.head ? `<b>${escapeHtml(point.head)}</b>${point.text ? " " : ""}` : ""}${
        escapeHtml(point.text || "")}</li>`).join("")}</ul>`).join("")}</div>`;
}
/* ITS OWN CHAT AT ITS FOOT (the user, 2026-11-24: "我在ongoing work 里, 也有一个chat我是可以问的，agent可以解释这个work相关的东西";
   "本质上这个explanation也是有full 权限的chat"): the main chat's own turn, in this work's conversation - what was said in it kept
   and drawn again on reopening. */
function sideOngoingChatHtml(ref, messages) {
  const said = (messages || []).map((m) => {
    const who = m.role === "user" ? "you" : "agent";
    return `<div class="side-msg ${who} chat-message side-thread-msg" data-who="${who}"${m.id ? ` data-message="${escapeHtml(String(m.id))}"` : ""}>${linkify(escapeHtml(m.text || ""))}</div>`;
  }).join("");
  // WHAT WAS SAID IN ITS OWN CHAT BEFORE, KEPT; what is said now goes in the one chat (Chat about this, 2026-11-28).
  return `${said ? `<h4>${escapeHtml(sideWords("Ask about this work"))}</h4>
      <div class="side-thread side-ongoing-thread" data-ongoing-ref="${escapeHtml(String(ref || ""))}">${said}</div>` : ""}
      ${sideChatAboutHtml({ kind: "ongoing", ref: String(ref || "") })}`;
}
function sideOngoingClickOneHtml(one) {
  const state = String(one.state || "");
  return `<div class="side-ongoing-one" data-ongoing-id="${escapeHtml(String(one.id))}">
      <div class="side-ongoing-head"><button type="button" class="side-handed-back side-ongoing-back" aria-label="${escapeHtml(sideWords("Back"))}"
        title="${escapeHtml(sideWords("Back"))}">←</button><span class="chat-message">${escapeHtml(one.title || "")}</span>
        <span class="muted">${escapeHtml(notesAt(one.began))}</span></div>
      ${one.does ? `<div class="chat-message side-ongoing-does">${escapeHtml(one.does)}</div>` : ""}
      <div><span class="side-ongoing-state" data-state="${escapeHtml(state)}">${escapeHtml(sideWords(SIDE_ONGOING_CLICK_STATES[state] || state))}</span></div>
      ${sideOngoingExplainedHtml(one.explained)}
      ${state === "waiting" ? sideOngoingButtonsHtml(one) : one.kind === "steps" ? sideOngoingStepsHtml(one.steps) : ""}
      ${sideOngoingChatHtml(one.id, one.chat)}</div>`;
}
async function sideOngoingOpen(id) {
  const box = sideOngoingBox();
  if (!box || !id) return;
  // In the drawer's own window, where there is one (2026-11-24): its work opened there.
  if (!SIDE_DRAWER_PAGE && sideApartChannel()) {
    sidePick("ongoing");
    if (await sideOpenAside({ ongoing: String(id) })) return;
  }
  if (sideDrawerNow !== "ongoing" || $("#side-visual")?.hidden) {
    sidePick("ongoing");
    sideOpenAside();
  }
  let one = null;
  try { one = await api.get(`/api/work/ongoing/one?id=${encodeURIComponent(id)}`); }
  catch (err) { if (typeof toast === "function") toast(err.message, "error"); return; }
  if (one.one_click) { box.innerHTML = sideOngoingClickOneHtml(one); return; }     // a one-click item's panel
  const steps = (one.messages || []).filter((m) => m.role === "assistant").map((m) => `<li class="chat-message">${escapeHtml(m.text || "")}</li>`).join("");
  const judged = ((one.references || {}).judged || []).map((r) => `<li class="chat-message">${escapeHtml(`${r.verdict}: ${r.title || r.url || r.where || ""} - ${r.why || ""}`)}</li>`).join("");
  const made = sideOngoingMade(one);
  box.innerHTML = `<div class="side-ongoing-one" data-ongoing-id="${escapeHtml(String(one.id))}">
      <div class="side-ongoing-head"><button type="button" class="side-handed-back side-ongoing-back" aria-label="${escapeHtml(sideWords("Back"))}"
        title="${escapeHtml(sideWords("Back"))}">←</button><span class="chat-message">${escapeHtml(one.title || "")}</span>
        <span class="muted">${escapeHtml(notesAt(one.began))}</span></div>
      ${one.project ? `<div class="muted chat-message">${escapeHtml(one.project)}</div>` : ""}
      <div>${sideOngoingStateHtml(one)}</div>
      ${sideOngoingResumeHtml(one)}
      ${sideOngoingExplainedHtml(one.explained)}
      <h4>${escapeHtml(sideWords("What was asked"))}</h4><div class="chat-message">${escapeHtml(one.asked || "")}</div>
      <h4>${escapeHtml(sideWords("Its steps"))}</h4>${steps ? `<ol class="side-ongoing-steps">${steps}</ol>` : `<p class="muted">${escapeHtml(sideWords("None yet"))}</p>`}
      <h4>${escapeHtml(sideWords("Its references"))}</h4>${judged ? `<ul class="side-ongoing-steps">${judged}</ul>` : `<p class="muted">${escapeHtml(sideWords("None judged yet"))}</p>`}
      ${made ? `<h4>${escapeHtml(sideWords("What it made"))}</h4><ul class="side-delivered">${made}</ul>` : ""}
      ${sideOngoingChatHtml(one.id, one.chat)}</div>`;
}
/* ITS LINK UNDER A MESSAGE IN THE CHAT IT WAS STARTED FROM ("<title> is done" - agent/work/chat_work.py): its progress,
   read only (sideTaskOpen) - a task asked in the chat is not in Work (2026-11-29). */
function sideOngoingLink(line, id, opens = null) {
  // A TASK'S ALONE (cw_...): an old one-click item's line (oc_...) opened an empty panel (the user, 2026-11-30).
  if (!line || !id || !String(id).startsWith("cw_") || line.querySelector(".side-ongoing-link")) return;
  // WHAT IT HANDED, A PRESS AWAY (the user, 2026-11-30: "这个说it made, 为什么没有给我open instruction panel"): its
  // instructions panel, every thing it handed listed there.
  const instructions = opens && opens.run ? `<button type="button" class="side-delivered-open" data-side-deliver="${
    escapeHtml(String(opens.run))}" data-n="${escapeHtml(String(opens.n || 0))}"${opens.thing ? ` data-side-thing="${
    escapeHtml(String(opens.thing))}"` : ""}>${escapeHtml(sideWords("Open what it handed you"))}</button>` : "";
  // CHAT ABOUT IT TOO (the user, 2026-12-04: "为什么这个不能chat about this" - "加上"): the work referred to by its id - its
  // thing, what it waits for now and what it handed given to the chat with what they say (agent/chat_about.py `_task`).
  const whole = String(line.textContent || "").trim();
  const said = whole.split("\n")[0].slice(0, 160);
  line.insertAdjacentHTML("beforeend", `<div class="side-ongoing-link">${instructions}<button type="button" class="side-delivered-open"
    data-task-open="${escapeHtml(String(id))}">${escapeHtml(sideWords("See its progress"))}</button>${
    sideChatAboutHtml({ kind: "task", id: String(id), title: said })}</div>`);
  line.dataset.workLine = String(id);
  // Its words whole, as they were said - never as far as they were written word by word yet.
  line._workSaid = String((line._json && line._json.content) || line._workSaid || whole).trim();
  sideWorkGroup(String(id));
}
/* ONE WORK'S WORDS, ONE CARD AT THE NEWEST (the user, 2026-12-04: "这个同一个task一次性会出好几个activity。能不能这样，类似于
   那个collapse的item，同一个事件下的不同activity都放在一起，每次update了放到最新消息"): of a work's lines in the chat only the
   newest is shown, at its own time - so at the end when it is the newest said - its earlier ones folded under it, the
   newest first, each with its time. The earlier lines stay in the chat hidden (what they were drawn from kept for the
   rest), read with the one shown. The newest put away far above the view (sideUnload) keeps its place as the newest. */
function sideWorkGroup(id) {
  if (!SIDE_LOG || !id) return;
  const lines = [...SIDE_LOG.querySelectorAll(`:scope > [data-work-line="${CSS.escape(id)}"]`)];
  const drawn = new Set(lines.map((one) => String(one.dataset.id || "")));
  const held = [...SIDE_LOG.querySelectorAll(`:scope > .side-unloaded[data-work-line="${CSS.escape(id)}"]`)]
    .filter((one) => !drawn.has(String(one.dataset.unloadedId || "")));
  const when = (node) => Date.parse(node.dataset.at || "") || 0;
  const all = [...lines, ...held].sort((a, b) => when(a) - when(b)
    || (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
  const head = all[all.length - 1];
  const open = lines.some((one) => { const box = one.querySelector(".side-work-earlier"); return Boolean(box && box.open); });
  lines.forEach((one) => {
    const box = one.querySelector(".side-work-earlier");
    if (box) box.remove();
    one._workOlder = [];
    one.classList.toggle("side-work-older", one !== head);
  });
  if (!head || !lines.includes(head)) return;
  // THE NEWEST FIRST BY WHEN EACH WAS SAID, never by where it stands in the page (the user, 2026-12-04: "应该是最新消息在上"
  // - history drawn out of time order folded them so)
  const older = all.filter((one) => one !== head && lines.includes(one)).reverse();
  head._workOlder = older;
  if (!older.length) return;
  const items = older.map((one) => `<li><span class="side-work-earlier-at">${
    escapeHtml(notesAt(one.dataset.at))}</span><div class="chat-message">${
    linkify(escapeHtml(String(one._workSaid || "")))}</div></li>`).join("");
  const box = document.createElement("details");
  box.className = "side-work-earlier";
  box.open = open;
  box.innerHTML = `<summary>${escapeHtml(sideWords("Earlier updates"))} <span class="side-report-n">${older.length}</span></summary>
    <ol>${items}</ol>`;
  const link = head.querySelector(".side-ongoing-link");
  if (link) link.before(box); else head.appendChild(box);
}

/* -- A TASK ASKED IN THE CHAT (agent/work/chat_work.py `tasks`; the user, 2026-11-29: "这个如果是chat开始的任务，不要放到work
   里。而是在那个collapose button 下面，每有一个任务就有一个button, logo里有任务的前几个字 ... 打开之后弹出一个panel (在左侧)，
   是类似于CLI一样的任务运行progress,（每个stage都有step的记录）... 这个panel只能看进度，用户是不能说话的"): while it goes, a
   button under the collapse tab - its few words and a dot of where it stands; pressed, its progress at the panel's left
   (the drawer "task"), its run's own lines stage by stage as they come - nothing to type there, the chat is where it is
   talked about. Done or stopped, its button is gone, and that is said in the chat. -- */
const SIDE_TASK_LOOK_MS = 2000, SIDE_TASKS_LOOK_MS = 20000;
const sideTask = { id: "", last: 0, timer: null, list: [], seen: new Set(), busy: false, again: null };
const SIDE_TASK_WHO = { reviewer: "review", monitor: "monitor", you: "you" };
function sideTaskTabs() {
  if (SIDE_DRAWER_PAGE) return null;
  let box = $("#side-task-tabs");
  if (box) return box;
  box = document.createElement("div");
  box.id = "side-task-tabs";
  box.className = "side-task-tabs";
  box.hidden = true;
  document.body.appendChild(box);
  return box;
}
async function sideTasksLoad() {
  if (!sideTaskTabs()) return;
  let said = null;
  try { said = await api.get("/api/work/tasks"); } catch (_err) { return; }
  sideTask.list = (said && said.tasks) || [];
  sideTasksDraw();
}
function sideTasksDraw() {
  const box = sideTaskTabs();
  if (!box) return;
  const open = sideDrawerNow === "task" ? sideTask.id : "";
  box.innerHTML = sideTask.list.map((one) => {
    const state = sideWords(SIDE_ONGOING_STATES[one.state] || one.state || "");
    // NO TIP ON HOVERING (the user, 2026-12-01: "我不需要你鼠标点上去显示详情") - said to a screen reader alone.
    const tip = `${one.title || ""} · ${state}${one.now ? ` - ${one.now}` : ""}`;
    // ITS ×, AT THE BUTTON'S FOOT (the user, 2026-11-29: "这个侧边的下边部分有一个叉叉，可以让我关掉"): its progress
    // closed from here - the work goes on.
    // HELD TWO SECONDS TO CLOSE (sideTaskHold; the user, 2026-11-30): still held while redrawn - its ring goes on.
    const held = sideTaskHold.id === String(one.id)
      ? ` holding" style="--side-hold-from:-${Math.min(SIDE_TASK_HOLD_MS, Date.now() - sideTaskHold.at)}ms` : "";
    const close = one.closable ? `<button type="button" class="side-task-tab-close${held}" data-task-close="${escapeHtml(String(one.id))}"
      title="${escapeHtml(sideWords("Hold 2 seconds to close its progress - the work goes on"))}" aria-label="${escapeHtml(sideWords("Hold 2 seconds to close its progress - the work goes on"))}">×</button>` : "";
    return `<div class="side-task-item${close ? " closable" : ""}" data-task-item="${escapeHtml(String(one.id))}" data-state="${escapeHtml(String(one.state || ""))}"><button type="button" class="side-task-tab" data-task-open="${escapeHtml(String(one.id))}"
      data-state="${escapeHtml(String(one.state || ""))}" aria-pressed="${String(open === String(one.id))}"
      aria-label="${escapeHtml(tip)}"><span class="side-task-dot" aria-hidden="true"></span><span
      class="side-task-words chat-message">${escapeHtml(one.label || one.title || "")}</span></button>${close}</div>`;
  }).join("");
  box.hidden = !sideTask.list.length;
  sideTasksStack(box);
}
/* LAID ONE OVER ANOTHER (the user, 2026-12-01: "能不能做成层层叠叠的感觉，就是每个task重叠的时候压在下面的只有上面几个字露出来。
   然后我鼠标放到上面后会把它们的内容显示"; "露出来的字太多了，基本上扩展两个字就行了"; "鼠标放到压在下面的一张里，就把下面的移到
   上面显示（这样我可以点击），鼠标拿走了就移开"; "就刚好露出前两个中文就行"; "一旦被放到前面之后，只有我鼠标完全移开才会放下面"):
   each tab drawn over the one before it, which shows its dot and its first SIDE_TASK_PEEK_WORDS characters alone - where
   they end measured on the page; the pointer on one, or the keys, and it comes to the top where it is, whole - and stays
   there (`sideTask.raised`, drawn again so) till the pointer leaves the tabs, or comes onto another. */
const SIDE_TASK_PEEK_WORDS = 2;
function sideTaskPeek(item) {
  // From the tab's top to the end of its first words, as drawn
  const words = item.querySelector(".side-task-words");
  const text = words && words.firstChild;
  if (!text || text.nodeType !== Node.TEXT_NODE || !text.length) return 40;
  const range = document.createRange();
  range.setStart(text, 0);
  range.setEnd(text, Math.min(SIDE_TASK_PEEK_WORDS, text.length));
  const end = range.getBoundingClientRect().bottom;
  return Math.max(16, Math.ceil(end - item.getBoundingClientRect().top) + 2);
}
function sideTasksStack(box) {
  const items = [...box.querySelectorAll(".side-task-item")];
  box.classList.toggle("stacked", items.length > 1);
  items.forEach((item, n) => {
    item.style.zIndex = String(n + 1);
    item.classList.toggle("raised", item.dataset.taskItem === sideTask.raised);
  });
  items.forEach((item, n) => {
    const before = items[n - 1];
    // How far it reaches over the one before: all of that one but its top.
    item.style.setProperty("--side-task-over", before ? `${-Math.max(0, before.offsetHeight - sideTaskPeek(before))}px` : "0px");
  });
  if (!box._raising) {
    box._raising = true;
    // THE ONE UNDER THE POINTER COMES UP AT ONCE - its words or its × (the user, 2026-12-01: "我已经把鼠标放到下面这张的叉叉了，
    // 按理来说应该重新把下面这张浮起来了"; "不需要那个0.25的延时").
    const raise = (item) => {
      sideTask.raised = item ? item.dataset.taskItem || "" : "";
      box.querySelectorAll(".side-task-item").forEach((one) => one.classList.toggle("raised", one === item));
    };
    box.addEventListener("pointerover", (event) => {
      const item = event.target.closest && event.target.closest(".side-task-item");
      if (!item || item.dataset.taskItem === sideTask.raised) return;
      raise(item);
    });
    box.addEventListener("pointerleave", () => {
      if (sideTaskHold.id) return;                               // still held to close: kept on top
      raise(null);
    });
  }
}
function sideTaskBox() {
  let box = $("#side-drawer-task");
  if (box) return box;
  const column = $("#side-visual");
  if (!column) return null;
  box = document.createElement("div");
  box.id = "side-drawer-task";
  box.className = "side-visual-body side-drawer-task";
  box.dataset.drawer = "task";
  box.hidden = true;
  column.appendChild(box);
  return box;
}
/* Pressed: its progress out at the panel's left - in the drawer's own window where there is one; pressed again, shut. */
async function sideTaskOpen(id) {
  id = String(id || "");
  if (!id) return;
  const column = $("#side-visual");
  let shut = !SIDE_DRAWER_PAGE && sideDrawerNow === "task" && sideTask.id === id && (sideApart.on || (column && !column.hidden));
  // NOT WHEN ITS WINDOW IS OUT OF SIGHT (the user, 2026-12-12: "为什么很多时候我点了work progress panel, 他没有直接弹出来，
  // 而是我要再点击一下" - behind another program's window, the press shut it): the desktop asked first - under another,
  // brought to the front; not shown at all, opened again; seen, shut as before.
  if (shut && sideApart.on) {
    let said = null;
    try { said = await api.post("/api/side/drawer_front", {}); } catch (_err) { said = null; }
    if (said && said.in_sight === false) {
      sideTrail(`a task's button pressed: its window out of sight (${said.why || ""}) - ${said.brought ? "brought to the front" : "opened again"}`, { id });
      if (said.brought) return;
      shut = false;
    }
  }
  sideTrail(`a task's button pressed: ${shut ? "shut it" : "open it"}`, { id });
  if (shut) {
    sideHideView();
    sideTasksDraw();
    return;
  }
  if ($("#notes-close")?.textContent === "«") {     // put away to its tab: brought back first
    try { await api.post("/api/notifications/panel_toggle", {}); sidePeeking(false); } catch (_err) { /* as it is */ }
  }
  // CLOSED BY THE USER, OPENED FROM ITS LINK IN THE CHAT: its button back (closing never stopped its work).
  if (!SIDE_DRAWER_PAGE && !sideTask.list.some((one) => String(one.id) === id)) {
    api.post("/api/work/tasks/show", { id }).then(() => sideTasksLoad()).catch(() => {});
  }
  sideTask.id = id;
  sideTaskBox();
  sidePick("task");
  sideTasksDraw();
  if (!SIDE_DRAWER_PAGE && await sideOpenAside({ task: id })) return;     // in the drawer's own window
  sideTaskShow(id);
}
function sideTaskShow(id) {
  const box = sideTaskBox();
  if (!box) return;
  // THE SAME ONE OPENED AGAIN - NOT BUILT ANEW (the user, 2026-12-01: every line twice - its "open" said twice, once
  // more when its window was shown, and each built it again, two looks running side by side): looked at, as it is.
  if (String(sideTask.id) === String(id) && box.querySelector(`.side-task[data-task="${CSS.escape(String(id))}"]`)) {
    sideTaskLookSoon(0);
    return;
  }
  clearTimeout(sideTask.timer);
  sideTask.id = String(id);
  sideTask.last = 0;
  sideTask.said = 0;
  sideTask.seen = new Set();
  sideTask.nowAt = 0;
  sideTask.nowLine = "";
  sideTask.turnFrom = 0;
  sideTask.going = false;
  sideTask.asksFolded = false;
  // TYPED HERE, AS INTO A CLAUDE CLI SESSION (the user, 2026-11-30: "用户可以直接回复打字，可以随时中断，有什么waiting的用户直接在
  // 内部chat里回"): its words to the work - an answer when it waits for one. "Chat about it" gone.
  // AS A CLAUDE CLI SHOWS IT (the user, 2026-12-09: "能不能做成一个类似claude cli的显示界面，就是会不断的update当前的具体进度。
  // 然后用户可以用和cli说话一样的方式打断，并且说话" - "ctrl C 或者ESC打断，不保留按钮"): its lines filling the panel, newest at
  // the foot, a live line under them of what it does now and for how long, and the prompt; Esc or Ctrl+C stops it
  // (its keydown, below). What waits for the user on top of its lines, folded at a press ("面板顶部，可以collapse"; "waiting for
  // you 可以只在chat框展开，就是给更多的resources的空间" - in that column alone). At the left of it all, ITS RESOURCES ("在交流框左边，有一个resource panel" - "剩下可以用户自己添加 ... 拉进去"): the links the user dropped in,
  // its work directory fixed last.
  const ident = escapeHtml(String(id));
  box.innerHTML = `<div class="side-task" data-task="${ident}">
      <div class="side-task-head"><span class="chat-message side-task-title"></span><span class="side-ongoing-state side-task-state"></span></div>
      <div class="side-task-made"></div>
      <div class="side-task-body">
        <aside class="side-task-res" data-task-res="${ident}" aria-label="${escapeHtml(sideWords("Resources"))}">
          <div class="side-task-res-head">${escapeHtml(sideWords("Resources"))}</div>
          <div class="side-task-res-drop muted">${escapeHtml(sideWords("Drag files, folders or links here"))}</div>
          <ul class="side-task-res-list"></ul>
          <button type="button" class="side-task-workdir" data-task-workdir="${ident}"
            title="${escapeHtml(sideWords("Its work has no folder yet"))}"><span class="side-task-workdir-icon" aria-hidden="true">📁</span><span
            class="side-task-workdir-name">${escapeHtml(sideWords("Work directory"))}</span></button>
        </aside>
        <div class="side-task-cli">
          <div class="side-task-asks"></div>
          <div class="side-task-asks-grip" role="separator" aria-orientation="horizontal"
            title="${escapeHtml(sideWords("Drag to make it taller or shorter"))}"></div>
          <div class="side-task-log" role="log"></div>
          <div class="side-task-end"></div>
          <div class="chat-message side-task-now" aria-live="polite"></div>
          <div class="side-task-todos"></div>
          <form class="side-task-say" data-task-say="${ident}" autocomplete="off">
            <span class="side-task-prompt" aria-hidden="true">&gt;</span>
            <textarea rows="1" placeholder="${escapeHtml(sideWords("Reply, or tell it more - Enter sends"))}"></textarea>
          </form>
        </div>
      </div></div>`;
  sideActionsLoad();
  sideTaskLook(String(id));
}
/* WHAT IT WAITS FOR, WITH ITS BUTTONS (the user, 2026-11-29: "要显示waiting什么，超链接去按钮之类的"): a click it asked -
   Approve and Decline here (an account: in Approvals, its form there); a question - answered in the chat; waiting on
   others - what, from whom, until when; done as it says - what it made, to open. */
/* ITS RUN'S OWN REQUEST (2026-12-09: "work ask me to approve, 但是没有改状态"): a command outside the sandbox, packages,
   its model to try again - what exactly, where, why, the ways it tried, and its two buttons (POST /api/work/approve). */
function sideTaskRunRequestHtml(one) {
  const command = one.request_kind === "action";
  const tried = (one.tried || []).filter(Boolean);
  return `<div class="side-task-card side-task-run-request" data-run-request="${escapeHtml(String(one.id || ""))}">
    <strong class="chat-message">${escapeHtml(sideWords(one.title || "Its run asks you"))}</strong>
    ${command ? `<pre class="side-task-run-command">${escapeHtml(one.what || "")}</pre>`
      : `<span class="chat-message side-task-ask-what">${escapeHtml(one.what || "")}</span>`}
    ${one.cwd ? `<span class="muted side-task-run-where" title="${escapeHtml(one.cwd)}">${escapeHtml(sideWords("Runs in {0}").replace("{0}", one.cwd))}</span>` : ""}
    ${one.why ? `<span class="chat-message">${escapeHtml(one.why)}</span>` : ""}
    ${tried.length ? `<details><summary>${escapeHtml(sideWords("Ways it tried first"))} · ${tried.length}</summary><ul>${
      tried.map((way) => `<li class="chat-message">${escapeHtml(way)}</li>`).join("")}</ul></details>` : ""}
    ${one.note ? `<span class="muted">${escapeHtml(one.note)}</span>` : ""}
    <span class="side-task-ask-buttons"><button type="button" class="small" data-task-run-request="${escapeHtml(String(one.id || ""))}"
      data-run="${escapeHtml(String(one.run || ""))}" data-yes="1">${escapeHtml(sideWords(one.yes || "Approve"))}</button>
      <button type="button" class="small secondary" data-task-run-request="${escapeHtml(String(one.id || ""))}"
      data-run="${escapeHtml(String(one.run || ""))}" data-yes="0">${escapeHtml(sideWords(one.no || "Decline"))}</button></span>
  </div>`;
}
function sideTaskAsksHtml(said) {
  // DECIDED HERE, GONE AT ONCE (the user, 2026-12-01: "我已经点了approve, 你应该马上让他消失"): a card approved or declined
  // is left out now, not at the panel's next look.
  const asks = (said.asks || []).filter((one) => !((one.kind === "request" || one.kind === "run_request")
    && sideActions.decided.has(one.id)));
  if (said.state === "waiting" && asks.length) {
    // WHAT IT SENDS, AND ITS CARD A PRESS AWAY (the user, 2026-11-29: "能不能也让我看release note ... 要有一个go to approve
    // panel的按钮，让我切换到approve内容的细节").
    // EACH ONE A BOX OF ITS OWN, COUNTED (the user, 2026-12-01: "我很难分清楚有几张卡（和instruction什么也都混在一起）。很难分清楚
    // 每个卡的边界在哪里"): a line saying how many wait, each in its own bordered box marked "1 / 2" - a card that says
    // its own words and details not said again above it.
    const carded = (one) => one.kind === "request" && sideActions.pending.some((row) => row.id === one.id);
    return `<button type="button" class="side-task-asks-head" aria-expanded="true">${escapeHtml(sideWords("Waiting for you"))} · ${asks.length}</button>
      <ol class="side-task-ask-list">${asks.map((one, n) => `<li class="side-task-ask" data-kind="${escapeHtml(String(one.kind || ""))}"><span
      class="side-task-ask-no">${n + 1} / ${asks.length}</span>${sideTaskAskWhenHtml(one)}${carded(one) || one.kind === "run_request" ? ""
      : one.kind === "question" ? `<div class="chat-message side-handed-md">${sideMdHtml(one.what)}</div>`
      : `<span class="chat-message side-task-ask-what">${escapeHtml(one.what || "")}</span>${one.shows ? sideShowsHtml(one.shows) : ""}`}${
      // A CLICK ASKED: ITS WHOLE CARD HERE, its details and its buttons - in no Approvals beside it (the user,
      // 2026-11-30: "这个是work的session, 全部放在work progress里就行"). Only its button approves.
      one.kind === "run_request"
        ? sideTaskRunRequestHtml(one)
        : carded(one)
        ? `<div class="side-task-card">${sideActionHtml(sideActions.pending.find((row) => row.id === one.id))}</div>`
        : one.kind === "request"
          ? `<span class="muted">${escapeHtml(sideWords("Loading its card…"))}</span>`
        : one.kind === "question" && one.key
          ? `${one.why ? `<span class="muted chat-message">${escapeHtml(one.why)}</span>` : ""}<span class="side-task-ask-buttons">${
              (one.choices || []).map((choice) => `<button type="button" class="small" data-task-answer="${escapeHtml(one.key)}"
                data-text="${escapeHtml(String(choice))}"><span class="chat-message">${escapeHtml(String(choice))}</span></button>`).join("")}
              <button type="button" class="small secondary" data-task-answer="${escapeHtml(one.key)}" data-skip="1">${escapeHtml(sideWords("Not needed"))}</button></span>
              <span class="muted side-task-or-type">${escapeHtml(sideWords("Or type your answer below."))}</span>`
          : `<button type="button" class="small" data-task-chat="${escapeHtml(String(said.id))}">${escapeHtml(sideWords("Answer in the chat"))}</button>`}${
      // CHAT ABOUT THIS (the user, 2026-12-12: "waiting for you或者各种approval的card, 也有chat about this 按钮，我可以在
      // 主界面问"): talked of in the side panel's chat, the work and what it waits for given with it (agent/chat_about.py).
      carded(one) ? "" : sideChatAboutHtml({ kind: "task", id: String(said.id || ""),
        title: (one.kind === "question" ? sideMdPlain(one.what || "") : String(one.title || one.what || "")).slice(0, 160) })}</li>`).join("")}</ol>`;
  }
  // WAITING, AS ITS WORK SAID: each part a short line, the user's first (sideWaitPartsHtml; 2026-12-01)
  if ((said.state === "waiting" && said.waiting_on && !asks.length) || (said.state === "others" && said.waiting_on)) {
    return `<div class="side-task-waiting-on">${sideWaitPartsHtml(said.waiting_on)}</div>`;
  }
  if (said.state === "done") {
    // (what it made: its one Open what it handed you, above - .side-task-made)
    return `<p class="muted side-task-done-note">${escapeHtml(sideWords("Done, as it says - close this when you are satisfied, or say in the chat what to change."))}</p>`;
  }
  return "";
}
/* ONE LOOK AT A TIME (the user, 2026-12-01: two looks side by side each added the same lines): asked while one is on
   its way, it goes the moment that one is back. */
async function sideTaskLook(id) {
  if (sideTask.busy) { sideTask.again = id; return; }
  sideTask.busy = true;
  try { await sideTaskLookOnce(id); }
  finally {
    sideTask.busy = false;
    const again = sideTask.again;
    sideTask.again = null;
    if (again && again === sideTask.id) sideTaskLookSoon(0);
  }
}
/* EVERY "LOOK AGAIN SOON" ON THE ONE TIMER - never a second round of looks beside the first. */
function sideTaskLookSoon(ms) {
  if (!sideTask.id) return;
  const id = sideTask.id;
  clearTimeout(sideTask.timer);
  sideTask.timer = setTimeout(() => sideTaskLook(id), ms);
}
async function sideTaskLookOnce(id) {
  if (sideTask.id !== id || sideDrawerNow !== "task") return;
  let said = null;
  let gone = false;
  try { said = await api.get(`/api/work/tasks/one?id=${encodeURIComponent(id)}&since=${sideTask.last}`); }
  catch (err) { said = null; gone = String((err && err.message) || "") === "no such task"; }
  if (sideTask.id !== id || sideDrawerNow !== "task") return;
  const box = document.querySelector(`#side-drawer-task .side-task[data-task="${CSS.escape(id)}"]`);
  if (!box) return;
  if (!said && !gone) {
    // A LOOK THAT FAILED - the application busy a moment: looked again, never left as it was (the user, 2026-11-30:
    // "你现在load card和自动消失，都需要我关闭再打开panel才行").
    sideTask.timer = setTimeout(() => sideTaskLook(id), SIDE_TASK_LOOK_MS * 2);
    return;
  }
  if (!said) {
    // NOT A TASK (an old link's id): said so, not an empty panel (the user, 2026-11-30: "点开 ... 是全空的").
    box.querySelector(".side-task-title").textContent = sideWords("This task could not be found");
    box.querySelector(".side-task-say")?.remove();
    return;
  }
  if (said) {
    sideTask.lastSaid = said;                                    // its asks drawn again at a press (sideTaskAsksAgain)
    // ITS SHORT NAME on top (the user, 2026-11-29: "标题用短的"); the whole asking on hovering it.
    const head = box.querySelector(".side-task-title");
    head.textContent = said.label || said.title || "";
    head.title = said.title || "";
    const state = box.querySelector(".side-task-state");
    state.dataset.state = String(said.state || "");
    state.textContent = sideWords(sideWaitingWords(said) || SIDE_ONGOING_STATES[said.state] || said.state || "");
    box.dataset.state = String(said.state || "");
    sideTask.going = ["starting", "running"].includes(said.state);
    // A CARD ASKED SINCE THE PANEL OPENED - its whole card read now, not when the panel is opened again (the user,
    // 2026-11-30); at most one read a few seconds.
    const unread = (said.asks || []).some((one) => one.kind === "request" && !sideActions.pending.some((row) => row.id === one.id));
    if (unread && Date.now() - (sideTask.cardsReadAt || 0) > SIDE_TASK_LOOK_MS) {
      sideTask.cardsReadAt = Date.now();
      sideActionsLoad();
    }
    const asks = box.querySelector(".side-task-asks");
    const asksHtml = sideTaskAsksHtml(said);
    if (asks && asks.dataset.drawn !== asksHtml) { sideRedrawKeepingOpen(asks, asksHtml); asks.dataset.drawn = asksHtml; }
    sideTaskAsksFold(asks);
    sideTaskAsksSqueezed(asks);
    // OPEN THE INSTRUCTIONS - ONE BUTTON, ALWAYS THERE ONCE IT HANDED SOMETHING, WHATEVER ITS STATE (the user, 2026-11-30:
    // "有deliverable之后就一直有open the instructions ... 一直是用的一个"): in its own place under its state; what it
    // opens follows what was handed last (the run's, read again each look).
    const madeBox = box.querySelector(".side-task-made");
    const madeHtml = sideOngoingMade(said);
    const madeShown = madeHtml ? `<ul class="side-delivered">${madeHtml}</ul>` : "";
    if (madeBox && madeBox.dataset.drawn !== madeShown) { madeBox.innerHTML = madeShown; madeBox.dataset.drawn = madeShown; }
    sideTaskLines(box, said.lines || [], String(said.run || ""));
    sideTaskSaid(box, said.said_here || []);
    sideTaskResDraw(box, said);
    sideTaskTodosDraw(box, said.todos);
    sideTaskNowDraw(box, said);
    sideTask.last = Math.max(sideTask.last, Number(said.last) || 0);
    const log = box.querySelector(".side-task-log");
    log.dataset.going = String(["starting", "running", "waiting"].includes(said.state));
    if (!log.children.length) {
      log.innerHTML = `<p class="muted side-task-none">${escapeHtml(sideWords("Starting"))}…</p>`;
    } else log.querySelector(".side-task-none")?.remove();
    box.querySelector(".side-task-end").innerHTML = sideOngoingResumeHtml(said);
    // ITS RUN CARRIED ON BY ANY NEWS (a thing's one run): looked at still, only less often once it stopped.
    if ((said.state === "done" || said.state === "stopped") && !said.closable) return;
    if (["done", "stopped", "others", "waiting"].includes(said.state)) {
      sideTask.timer = setTimeout(() => sideTaskLook(id), SIDE_TASK_LOOK_MS * 5);
      return;
    }
  }
  sideTask.timer = setTimeout(() => sideTaskLook(id), SIDE_TASK_LOOK_MS);
}
/* DRAWN AGAIN, WHAT WAS OPENED STAYS OPEN (the user, 2026-12-01: "刚刚我打开release notes的时候，好像被重新刷新了，自动collapse了"):
   each <details> open before - known by its card and its summary's words, the nth of the same - opened again after. */
function sideRedrawKeepingOpen(box, html) {
  const keyOf = (one) => {
    const card = one.closest("[data-action-request]");
    const summary = one.querySelector(":scope > summary");
    return `${card ? card.dataset.actionRequest : ""}|${summary ? summary.textContent.replace(/\s+/g, " ").trim() : ""}`;
  };
  const counted = (list) => {
    const seen = new Map();
    return list.map((one) => { const key = keyOf(one); const n = seen.get(key) || 0; seen.set(key, n + 1); return [`${key}#${n}`, one]; });
  };
  const opened = new Set(counted([...box.querySelectorAll("details")]).filter(([, one]) => one.open).map(([key]) => key));
  box.innerHTML = html;
  if (opened.size) counted([...box.querySelectorAll("details")]).forEach(([key, one]) => { if (opened.has(key)) one.open = true; });
}
/* ITS ASKS DRAWN AGAIN NOW, from what it last said - a card decided in it gone at once; and looked at again soon. */
function sideTaskAsksAgain(soon = false) {
  const said = sideTask.lastSaid;
  const asks = document.querySelector(`#side-drawer-task .side-task[data-task="${CSS.escape(String(sideTask.id || ""))}"] .side-task-asks`);
  if (said && asks && String(said.id || "") === String(sideTask.id || "")) {
    const html = sideTaskAsksHtml(said);
    if (asks.dataset.drawn !== html) { sideRedrawKeepingOpen(asks, html); asks.dataset.drawn = html; }
    sideTaskAsksFold(asks);
  }
  if (soon && sideTask.id && sideDrawerNow === "task") {
    clearTimeout(sideTask.timer);
    const id = sideTask.id;
    sideTask.timer = setTimeout(() => sideTaskLook(id), 600);
  }
}
/* ITS LINES, AS THE WORK'S LIVE SESSION SHOWS THEM (the user, 2026-11-29: "用之前work session的那种，多个短行的显示方法，不要
   一个turn 一个turn"): one short line each - its time, who, what in a line - newest last; a line pressed opens whole. */
const SIDE_TASK_ROW_WHO = { worker: "worker", reviewer: "reviewer", run: "run", you: "you", monitor: "monitor" };
/* WHAT WAS SAID IN ITS PANEL - the user's lines, and the chat's instructions shown as said for them, marked the agent's
   (the user, 2026-11-30: "这个在cli的display看起来和用户说了个话一样，只是显示是agent加的"): each once, as it comes. */
function sideTaskSaid(box, said) {
  const log = box.querySelector(".side-task-log");
  if (!log) return;
  const fresh = said.slice(sideTask.said || 0);
  sideTask.said = said.length;
  fresh.forEach((one) => sideTaskSaidRow(log, one));
}
function sideTaskSaidRow(log, one) {
  log.querySelector(".side-task-none")?.remove();
  const row = document.createElement("div");
  row.className = `side-task-row side-task-said side-task-said-${one.who === "chat" ? "chat" : "you"}`;
  row.tabIndex = 0;
  const at = new Date(one.at || Date.now());
  row.innerHTML = `<span class="side-task-time"></span><span class="side-task-who"></span><span class="side-task-text chat-message"></span>`;
  row.querySelector(".side-task-time").textContent = Number.isNaN(at.getTime()) ? "" : at.toLocaleTimeString([], { hour12: false });
  row.querySelector(".side-task-who").textContent = sideWords(one.who === "chat" ? "you, via the agent" : "you");
  row.querySelector(".side-task-text").textContent = String(one.text || "");
  sideTaskPlace(log, row, at.getTime());
  log.scrollTop = log.scrollHeight;
  if (!Number.isNaN(at.getTime())) sideTask.turnFrom = Math.max(sideTask.turnFrom || 0, at.getTime());   // a turn of theirs
}
/* EACH LINE IN ITS PLACE BY ITS TIME (the user, 2026-11-30: "这里这个时间，为什么跳的这么大" - "改"): what the user said
   here and the run's own lines are two records, drawn one after the other - an answer of 16:00 stood after the run's
   lines of 21:18. Put before the first line later than it; none later (as nearly always): at the end. */
function sideTaskPlace(log, row, ms) {
  const when = Number.isFinite(ms) ? ms : Date.now();
  row.dataset.at = String(when);
  const last = log.lastElementChild;
  if (!last || !last.dataset.at || Number(last.dataset.at) <= when) { log.appendChild(row); return; }
  const later = Array.from(log.children).find((one) => one.dataset.at && Number(one.dataset.at) > when);
  log.insertBefore(row, later || null);
}
document.addEventListener("submit", async (event) => {
  const form = event.target.closest && event.target.closest("[data-task-say]");
  if (!form) return;
  event.preventDefault();
  if (!event.isTrusted) return;                       // a person's typing only
  const box = form.querySelector("textarea");
  const words = (box.value || "").trim();
  if (!words) return;
  const send = form.querySelector('button[type="submit"]');
  send.disabled = true;
  try {
    await api.post("/api/work/tasks/say", { id: form.dataset.taskSay, words });
    box.value = "";
    sideTaskLookSoon(300);
  } catch (err) { toast(err.message, "error"); }
  send.disabled = false;
  box.focus();
});
document.addEventListener("keydown", (event) => {
  const box = event.target.closest && event.target.closest("[data-task-say] textarea");
  if (!box || event.key !== "Enter" || event.shiftKey || event.isComposing) return;
  event.preventDefault();
  box.form.requestSubmit();
});
/* STOPPED AS A CLAUDE CLI IS (the user, 2026-12-09: "ctrl C 或者ESC打断，不保留按钮"): Esc, or Ctrl+C with nothing selected
   (words selected, Ctrl+C copies them), while its panel is shown and it runs - before the drawer's own Esc, which shuts
   it; not running, Esc shuts the panel as before. */
let sideTaskStopping = false;
window.addEventListener("keydown", async (event) => {
  const stop = event.key === "Escape" || (event.key.toLowerCase() === "c" && event.ctrlKey && !event.shiftKey && !event.altKey);
  if (!stop || event.isComposing || !event.isTrusted || sideDrawerNow !== "task" || !sideTask.id || !sideTask.going) return;
  const shown = document.querySelector(`#side-drawer-task:not([hidden]) .side-task[data-task="${CSS.escape(String(sideTask.id))}"]`);
  if (!shown) return;
  const typing = document.activeElement;                       // another box of the page's: its keys its own
  if (typing && /^(TEXTAREA|INPUT|SELECT)$/.test(typing.tagName) && !shown.contains(typing)) return;
  if (typing && typing.classList && typing.classList.contains("side-task-rename")) return;   // a name being typed: its Esc
  if (event.key !== "Escape") {
    const field = document.activeElement;
    const picked = field && /^(TEXTAREA|INPUT)$/.test(field.tagName) ? field.selectionStart !== field.selectionEnd
      : String(window.getSelection && window.getSelection()) !== "";
    if (picked) return;                                         // a copy
  } else if ($("#side-larger") && !$("#side-larger").hidden) return;   // a picture made larger: Esc puts it away first
  event.preventDefault();
  event.stopImmediatePropagation();
  if (sideTaskStopping) return;
  sideTaskStopping = true;
  const id = String(sideTask.id);
  try {
    await api.post("/api/work/tasks/interrupt", { id });
    sideTask.going = false;
    sideTaskLookSoon(300);
  } catch (err) { toast(err.message, "error"); }
  sideTaskStopping = false;
}, true);
/* ITS LIVE LINE (the user, 2026-12-09: "会不断的update当前的具体进度"): running - a turning mark, what it does now (its
   newest step), how long this turn has gone (from its last stage or the user's last word) and how to stop it, the time
   counted each second; else its word queued, its first step, why it stopped. */
const SIDE_TASK_SPIN = ["✻", "✳", "✶", "✢", "·", "✢", "✶", "✳"];
function sideTaskLong(ms) {
  const s = Math.max(0, Math.round(ms / 1000));
  return s < 60 ? `${s}s` : s < 3600 ? `${Math.floor(s / 60)}m ${s % 60}s` : `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
}
function sideTaskNowDraw(box, said) {
  const now = box.querySelector(".side-task-now");
  if (!now) return;
  clearInterval(sideTask.ticking);
  now.classList.toggle("side-task-live", sideTask.going);
  if (!sideTask.going) {
    now.textContent = said.queued
      ? sideWords("Your new word waits to be taken up: {0}").replace("{0}", String(said.queued))
      : String((said.state === "stopped" ? said.why : "") || "");
    return;
  }
  const began = Date.parse(String(said.began || "")) || Date.now();
  const from = sideTask.turnFrom || began;
  // WHAT IT IS ON, BY ITS OWN LIST (runner.todos_view): the one it said it is doing, else its newest step
  const on = ((said.todos || {}).items || []).find((one) => one && one.status === "in_progress");
  const doing = said.queued ? sideWords("Your new word waits to be taken up: {0}").replace("{0}", String(said.queued))
    : String((said.state === "starting" ? said.step : "") || (on ? on.text : "") || sideTask.nowLine || sideWords("Working"));
  now.innerHTML = `<span class="side-task-spin" aria-hidden="true"></span> <span class="side-task-doing"></span>
    <span class="side-task-for muted"></span>`;
  now.querySelector(".side-task-doing").textContent = doing;
  let turn = 0;
  const tick = () => {
    if (!now.isConnected) { clearInterval(sideTask.ticking); return; }
    now.querySelector(".side-task-spin").textContent = SIDE_TASK_SPIN[turn++ % SIDE_TASK_SPIN.length];
    now.querySelector(".side-task-for").textContent = `(${sideTaskLong(Date.now() - from)} · ${sideWords("esc to interrupt")})`;
  };
  tick();
  sideTask.ticking = setInterval(tick, 1000);
}
/* WHEN IT WAS ASKED, AND SAID AGAIN LAST (the user, 2026-12-12: "这个卡也要写最近一次更新或者提出是什么时候"): beside its
   number - its day and its time, always ("你的时间要显示日期和几点"). */
function sideTaskAskWhen(at) {
  const when = new Date(String(at || ""));
  if (Number.isNaN(when.getTime())) return "";
  const time = when.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
  return `${when.getMonth() + 1}-${String(when.getDate()).padStart(2, "0")} ${time}`;
}
function sideTaskAskWhenHtml(one) {
  // a click asked again keeps its first time apart (`first_at`); its newest is `asked_at`
  const first = one.first_at || one.asked_at;
  const asked = sideTaskAskWhen(first);
  const updated = sideTaskAskWhen(one.updated_at || (one.first_at && one.asked_at !== one.first_at ? one.asked_at : ""));
  if (!asked && !updated) return "";
  const parts = [asked ? sideWords("asked {0}").replace("{0}", asked) : "",
    updated && updated !== asked ? sideWords("updated {0}").replace("{0}", updated) : ""].filter(Boolean);
  return ` <span class="side-task-ask-when muted">${escapeHtml(parts.join(" · "))}</span>`;
}
/* ITS TO-DO LIST, AS ITS STATUS (runner.todos_view; the user, 2026-12-12: "能不能维持一个状态栏，让我知道他现在在做什么，
   还有什么to do" - "好"): under what it does now, as a Claude CLI shows its to-dos - ☒ done, ◐ doing, ☐ left, struck out
   what it dropped (why beside it); what the user handed it since its list was given, on it as new till its next. */
const SIDE_TODO_MARK = { completed: "☒", in_progress: "◐", pending: "☐", dropped: "☒" };
function sideTaskTodosHtml(todos) {
  const items = (todos && Array.isArray(todos.items)) ? todos.items : [];
  const told = (todos && Array.isArray(todos.told)) ? todos.told : [];
  if (!items.length && !told.length) return "";
  const rows = items.map((one) => {
    const status = String(one.status || "pending");
    return `<li class="side-todo side-todo-${escapeHtml(status)}"><span class="side-todo-mark">${SIDE_TODO_MARK[status] || "☐"}</span><span class="side-todo-text">${
      escapeHtml(String(one.text || ""))}</span>${one.why ? ` <span class="side-todo-why muted">- ${escapeHtml(String(one.why))}</span>` : ""}</li>`;
  });
  told.forEach((one) => {
    const time = sideTaskAskWhen(one.at);                  // its day and its time, as the cards' (the user, 2026-12-12)
    rows.push(`<li class="side-todo side-todo-told"><span class="side-todo-mark">☐</span><span class="side-todo-text">${
      escapeHtml(String(one.text || ""))}</span> <span class="side-todo-why muted">- ${escapeHtml(sideWords("handed to it at {0}, not on its list yet").replace("{0}", time))}</span></li>`);
  });
  const left = items.filter((one) => one.status === "pending" || one.status === "in_progress").length + told.length;
  return `<div class="side-todos-head muted">${escapeHtml(sideWords("To do"))} · ${escapeHtml(sideWords("{0} left").replace("{0}", String(left)))}</div><ul class="side-todos">${rows.join("")}</ul>`;
}
function sideTaskTodosDraw(box, todos) {
  const at = box.querySelector(".side-task-todos");
  if (!at) return;
  const html = sideTaskTodosHtml(todos);
  if (at.dataset.drawn === html) return;
  at.innerHTML = html;
  at.dataset.drawn = html;
}
/* ITS RESOURCES (the user, 2026-12-09): each link the user dropped in - a folder, a file, a page - opened at a press, taken
   out by its ×; its work directory fixed last, there once its work has a folder. */
const SIDE_TASK_RES_ICON = { folder: "📁", file: "📄", url: "🔗" };
/* ITS OWN ICON, AS ON THE DESKTOP (the user, 2026-12-10: "显示的不是和桌面图标一样的东西"; platform_layer/file_icons.py): asked for
   by its place in the list, what it is said too, so that another in its place is asked for anew. A page has the sign
   alone; none to be had - a Mac, a file gone - the sign in its place. */
function sideTaskResIcon(id, n, kind, target) {
  const sign = SIDE_TASK_RES_ICON[kind] || "🔗";
  if (kind === "url") return sign;
  return `<img alt="" draggable="false" data-sign="${sign}" src="/api/work/tasks/resources/icon?id=${
    encodeURIComponent(id)}&amp;n=${n}&amp;of=${encodeURIComponent(sideTaskResOfWhat(target))}">`;
}
function sideTaskResOfWhat(target) {
  let sum = 7;
  for (const one of String(target || "")) sum = (sum * 31 + one.codePointAt(0)) % 4294967291;
  return sum.toString(36);
}
document.addEventListener("error", (event) => {
  const picture = event.target;
  if (picture && picture.matches && picture.matches("img[data-sign]")) picture.replaceWith(picture.dataset.sign);
}, true);
const sideTaskResHtml = (id, items) => items.map((one, n) => `<li><button type="button" class="side-task-res-item" data-task-res-open="${n}"
      title="${escapeHtml(String(one.target || ""))}"><span class="side-task-res-icon" aria-hidden="true">${sideTaskResIcon(id, n, one.kind, one.target)}</span><span
      class="side-task-res-name">${escapeHtml(String(one.name || one.target || ""))}</span></button><button type="button"
      class="side-task-res-out" data-task-res-out="${n}" title="${escapeHtml(sideWords("Take this link out"))}"
      aria-label="${escapeHtml(sideWords("Take this link out"))}">×</button></li>`).join("");
function sideTaskResDraw(box, said) {
  const list = box.querySelector(".side-task-res-list");
  if (!list) return;
  const id = String(box.dataset.task || "");
  const items = Array.isArray(said.resources) ? said.resources : [];
  const html = sideTaskResHtml(id, items);
  // (never while one is being renamed: what is typed kept - nor while one is being moved)
  if (list.dataset.drawn !== html && !list.dataset.moving && !list.querySelector(".side-task-rename")) {
    list.innerHTML = html;
    list.dataset.drawn = html;
  }
  if (!list.dataset.moving) [...list.children].forEach((one, n) => { one.dataset.slot = String(items[n] && items[n].slot !== undefined ? items[n].slot : n); });
  sideTaskResFit(list);
  // ITS WORK DIRECTORY AN ICON (the user, 2026-12-09: "work directory应该是个图标" - "工作目录可以是work directory ...
  // 鼠标放在上面久了会显示具体directory"): "Work directory" under it, or the name the user gave it; its whole path on
  // hovering it; none yet - greyed.
  const workdir = box.querySelector("[data-task-workdir]");
  if (workdir && said.workdir !== undefined && !workdir.querySelector(".side-task-rename")) {
    const path = String(said.workdir || "");
    workdir.classList.toggle("side-task-none-yet", !path);    // greyed, renamed still - never disabled (no press at all)
    workdir.querySelector(".side-task-workdir-name").textContent = String(said.workdir_name || "") || sideWords("Work directory");
    workdir.title = path || sideWords("Its work has no folder yet");
    if (workdir.dataset.drawn !== path) {
      workdir.dataset.drawn = path;
      workdir.querySelector(".side-task-workdir-icon").innerHTML = path ? sideTaskResIcon(id, -1, "folder", path)
        : SIDE_TASK_RES_ICON.folder;
    }
  }
}
/* EACH AN ICON, SMALLER AS THEY GROW MANY (the user, 2026-12-09: "每个文件加入之后都是一个图标。另外图标是会随着数量增多
   变小，比如变成2列，3列这种"): one column of large icons while they all fit, else two, else three - smaller each time;
   three and still too many, scrolled. Fitted again whenever its column is resized.
   ITS ROOM DIVIDED INTO PLACES, AS A DESKTOP IS (2026-12-10: "根据当前的slot数，每个slot都有一个位置，可以拖动到中间的slot放下"): so
   many rows as it holds, counted from the foot up, left to right; each thing at its own, a free one between them free. */
const SIDE_TASK_RES_COLS = [{ cols: 1, icon: 40 }, { cols: 2, icon: 30 }, { cols: 3, icon: 22 }];
const SIDE_TASK_RES_GAP = 4;
function sideTaskResTileHigh(icon) { return icon + 2 * 15 + 14; }   // its icon, two lines of name, its padding and gap
/* ITS WHOLE ROOM MADE PLACES (the user, 2026-12-10, of most of a place left over at its top: "感觉这里还可以再放一个位置"): one row
   more where each is then only a little lower - its icon no smaller than 7/10 - else the rows that fit, a little higher. */
const SIDE_TASK_RES_LEAST = 0.7;
function sideTaskResRows(room, icon) {
  const gap = SIDE_TASK_RES_GAP, whole = sideTaskResTileHigh(icon);
  const highOf = (rows) => Math.floor((room + gap) / rows - gap);
  const fit = Math.max(1, Math.floor((room + gap) / (whole + gap)));
  const rows = highOf(fit + 1) >= whole - icon * (1 - SIDE_TASK_RES_LEAST) ? fit + 1 : fit;
  const high = Math.max(highOf(rows), sideTaskResTileHigh(icon * SIDE_TASK_RES_LEAST));
  return { rows, high, icon: Math.round(Math.min(icon, icon + high - whole)) };
}
function sideTaskResFit(list) {
  const res = list.closest(".side-task-res");
  if (!res || list.dataset.moving) return;
  const count = list.children.length;
  const ways = SIDE_TASK_RES_COLS.map((one) => ({ cols: one.cols, ...sideTaskResRows(list.clientHeight, one.icon) }));
  const pick = ways.find((one) => one.rows * one.cols >= count) || ways[ways.length - 1];
  const rows = Math.max(pick.rows, Math.ceil(count / pick.cols));
  list.style.setProperty("--res-cols", String(pick.cols));
  list.style.setProperty("--res-icon", `${pick.icon}px`);
  list.style.gridTemplateRows = `repeat(${rows}, ${pick.high}px)`;
  list.dataset.cols = String(pick.cols);
  list.dataset.rows = String(rows);
  const tiles = [...list.children];
  sideTaskResSeat(list, tiles, sideTaskResSeats(tiles.map((one) => Number(one.dataset.slot)), rows * pick.cols));
  // more than its room: shown from its foot
  if (list.dataset.seated !== `${count}/${rows}`) { list.dataset.seated = `${count}/${rows}`; list.scrollTop = list.scrollHeight; }
  if (!res.dataset.fitted && typeof ResizeObserver === "function") {
    res.dataset.fitted = "1";
    new ResizeObserver(() => sideTaskResFit(list)).observe(res);
  }
}
/* Where each is seen among so many places: at its own - or, its own past them (a window made lower), at the highest free. */
function sideTaskResSeats(slots, places) {
  const taken = new Set(slots.filter((one) => one < places));
  return slots.map((one) => {
    if (one < places) return one;
    let free = places - 1;
    while (free > 0 && taken.has(free)) free -= 1;
    taken.add(free);
    return free;
  });
}
function sideTaskResSeat(list, tiles, seats) {
  const cols = Number(list.dataset.cols) || 1, rows = Number(list.dataset.rows) || 1;
  tiles.forEach((one, n) => {
    one.dataset.seat = String(seats[n]);
    one.style.gridRow = String(rows - Math.floor(seats[n] / cols));
    one.style.gridColumn = String((seats[n] % cols) + 1);
  });
}
async function sideTaskResAdd(items) {
  const id = String(sideTask.id || "");
  if (!id || !items.length) return;
  try {
    const said = await api.post("/api/work/tasks/resources/add", { id, items });
    const box = document.querySelector(`#side-drawer-task .side-task[data-task="${CSS.escape(id)}"]`);
    if (box) sideTaskResDraw(box, { ...(sideTask.lastSaid || {}), resources: said.resources });
    if (!said.added) toast(sideWords("Already among its resources, or not there."));
  } catch (err) { toast(err.message, "error"); }
}
/* DROPPED ON ITS RESOURCES: a page's links at once; files and folders by their paths, which only the app's own window
   knows - handed back by its host (platform_layer/panel_host.py take_dropped_paths -> sideResourcesDropped), taken
   only just after a drop here. */
let sideTaskDrop = { at: 0, files: 0 };
/* THE FILES THEMSELVES, AND NOTHING ELSE, SENT TO THE HOST (2026-12-10: "非常慢" - pywebview sent a copy of the whole page with
   them): only where the host said it listens (panel_host.py take_dropped_files); elsewhere its older way. */
function sideDropSent(files) {
  const host = window.chrome && window.chrome.webview;
  if (!window.sideDropNative || !host || !host.postMessageWithAdditionalObjects) return false;
  host.postMessageWithAdditionalObjects("FilesDropped", files);
  return true;
}
window.sideResourcesDropped = (paths) => {
  if (!Array.isArray(paths) || !paths.length || Date.now() - sideTaskDrop.at > 4000) return;
  sideTaskDrop = { at: 0, files: 0 };
  sideTaskResAdd(paths.map((path) => ({ path: String(path) })));
};
document.addEventListener("dragover", (event) => {
  const zone = event.target.closest && event.target.closest("[data-task-res]");
  if (!zone) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = "link";
  zone.classList.add("side-task-res-over");
});
document.addEventListener("dragleave", (event) => {
  const zone = event.target.closest && event.target.closest("[data-task-res]");
  if (zone && !zone.contains(event.relatedTarget)) zone.classList.remove("side-task-res-over");
});
document.addEventListener("drop", (event) => {
  const zone = event.target.closest && event.target.closest("[data-task-res]");
  if (!zone) return;
  event.preventDefault();
  zone.classList.remove("side-task-res-over");
  const data = event.dataTransfer;
  const files = data && data.files ? data.files.length : 0;
  if (files) {
    sideTaskDrop = { at: Date.now(), files };
    sideDropSent(data.files);
    // NONE HANDED BACK SOON (the panel in a browser, no host): said so.
    setTimeout(() => {
      if (sideTaskDrop.at && Date.now() - sideTaskDrop.at >= 2500) {
        sideTaskDrop = { at: 0, files: 0 };
        toast(sideWords("Files and folders can be put in only in the app's own window."));
      }
    }, 2600);
    return;
  }
  const links = String((data && (data.getData("text/uri-list") || data.getData("text/plain"))) || "")
    .split(/\r?\n/).map((one) => one.trim()).filter((one) => /^https?:\/\//i.test(one));
  const name = links.length === 1 ? String(data.getData("text/plain") || "").trim() : "";
  sideTaskResAdd(links.map((url) => ({ url, name: name && name !== url ? name : "" })));
});
document.addEventListener("click", async (event) => {
  const out = event.target.closest && event.target.closest("[data-task-res-out]");
  if (!out || !event.isTrusted) return;
  const id = String(sideTask.id || "");
  try {
    const said = await api.post("/api/work/tasks/resources/remove", { id, n: Number(out.dataset.taskResOut) });
    const box = out.closest(".side-task");
    if (box) sideTaskResDraw(box, { ...(sideTask.lastSaid || {}), resources: said.resources });
  } catch (err) { toast(err.message, "error"); }
});
/* MOVED WITH THE MOUSE TO ANY PLACE (the user, 2026-12-10: "要能够鼠标移动东西的位置选择放在哪里" - "可以拖动到中间的slot放下"): held
   and drawn a little way, it comes along under the pointer, every place outlined, the nearest one its own when let go -
   kept; one with something there, the two change places. Let go outside its resources, or Esc: back where it was. A
   press that moves less opens it, as ever. Its work directory stays at the foot. */
const SIDE_TASK_RES_MOVES = 5;
/* The place nearest the pointer, of the places' boxes as they are seen. */
function sideTaskResNearest(rects, x, y) {
  let best = 0, least = Infinity;
  rects.forEach((r, n) => {
    const far = Math.hypot(x - (r.left + r.right) / 2, y - (r.top + r.bottom) / 2);
    if (far < least) { least = far; best = n; }
  });
  return best;
}
document.addEventListener("pointerdown", (down) => {
  if (down.button !== 0 || down.pointerType === "touch" || !down.target.closest) return;
  const item = down.target.closest("[data-task-res-open]");
  const list = item && item.closest(".side-task-res-list");
  if (!list || list.dataset.moving || down.target.closest(".side-task-rename")) return;
  const tile = item.closest("li"), tiles = [...list.children], mine = tiles.indexOf(tile);
  const was = tiles.map((one) => Number(one.dataset.seat));
  let now = was, ghost = null, places = [], scale = 1, held = { x: 0, y: 0 };
  const begin = () => {
    const seen = tile.getBoundingClientRect();
    list.dataset.moving = "1";
    try { list.setPointerCapture(down.pointerId); } catch { /* let go already */ }
    ghost = document.createElement("div");
    ghost.className = "side-task-res-ghost";
    ghost.innerHTML = tile.innerHTML;
    ghost.style.cssText = `left:0;top:0;width:${tile.offsetWidth}px;--res-icon:${list.style.getPropertyValue("--res-icon")}`;
    list.parentElement.appendChild(ghost);
    // (measured where it is put: right under any zoom of the page)
    const zero = ghost.getBoundingClientRect();
    scale = zero.width / (ghost.offsetWidth || 1) || 1;
    held = { x: down.clientX - seen.left + zero.left, y: down.clientY - seen.top + zero.top };
    tile.classList.add("side-task-res-moving");
    const scrolled = list.scrollTop;
    places = Array.from({ length: Number(list.dataset.rows) * Number(list.dataset.cols) }, () => {
      const one = document.createElement("li");
      one.className = "side-task-res-slot";
      one.setAttribute("aria-hidden", "true");
      list.prepend(one);                                       // under what is put there
      return one;
    });
    sideTaskResSeat(list, places, places.map((_one, n) => n));
    list.scrollTop = scrolled;                                 // seen as it was: the places put in move nothing
  };
  const move = (event) => {
    if (event.pointerId !== down.pointerId) return;
    if (!ghost) {
      if (Math.hypot(event.clientX - down.clientX, event.clientY - down.clientY) < SIDE_TASK_RES_MOVES) return;
      if (!tile.isConnected) { end(false); return; }           // drawn anew under the press
      begin();
    }
    ghost.style.left = `${(event.clientX - held.x) / scale}px`;
    ghost.style.top = `${(event.clientY - held.y) / scale}px`;
    const room = list.getBoundingClientRect(), all = list.parentElement.getBoundingClientRect();
    if (event.clientY < room.top + 16) list.scrollTop -= 8; else if (event.clientY > room.bottom - 16) list.scrollTop += 8;
    const inside = event.clientX >= all.left && event.clientX <= all.right && event.clientY >= all.top && event.clientY <= all.bottom;
    const to = inside ? sideTaskResNearest(places.map((one) => one.getBoundingClientRect()), event.clientX, event.clientY) : was[mine];
    if (to === now[mine]) return;
    // (what is there goes to where this one came from)
    now = was.map((one, n) => (n === mine ? to : one === to ? was[mine] : one));
    sideTaskResSeat(list, tiles, now);
  };
  const end = async (keep) => {
    document.removeEventListener("pointermove", move);
    document.removeEventListener("pointerup", up);
    document.removeEventListener("pointercancel", off);
    document.removeEventListener("keydown", esc, true);
    if (!ghost) return;
    ghost.remove();
    places.forEach((one) => one.remove());
    tile.classList.remove("side-task-res-moving");
    // THE PRESS THAT MOVED IT OPENS NOTHING
    const none = (event) => { event.preventDefault(); event.stopPropagation(); };
    document.addEventListener("click", none, true);
    setTimeout(() => document.removeEventListener("click", none, true), 0);
    if (keep && now[mine] !== was[mine]) {
      const id = String(list.closest(".side-task").dataset.task || "");
      try {
        const said = await api.post("/api/work/tasks/resources/place", { id, slots: now });
        if (sideTask.lastSaid && String(sideTask.id || "") === id) sideTask.lastSaid.resources = said.resources;
        tiles.forEach((one, n) => { one.dataset.slot = String(now[n]); });
      } catch (err) { toast(err.message, "error"); }
    }
    delete list.dataset.moving;
    sideTaskResFit(list);                                      // where each is kept: back, when it was not
  };
  const up = (event) => { if (event.pointerId === down.pointerId) end(true); };
  const off = (event) => { if (event.pointerId === down.pointerId) end(false); };
  const esc = (event) => {
    if (event.key !== "Escape" || !ghost) return;
    event.preventDefault();
    event.stopPropagation();
    end(false);
  };
  document.addEventListener("pointermove", move);
  document.addEventListener("pointerup", up);
  document.addEventListener("pointercancel", off);
  document.addEventListener("keydown", esc, true);
});
/* EACH ONE OPENED AT ONE PRESS, RENAMED BY F2 ALONE (the user, 2026-12-10: "还是改成单击打开，重命名只是f2"): the one under
   the pointer, else the one the keys are on. Renamed in its panel only: the file, the folder, the page left as they are. */
function sideTaskResOf(target) {
  const item = target && target.closest && target.closest("[data-task-res-open], [data-task-workdir]");
  if (!item) return null;
  return { item, n: item.dataset.taskWorkdir !== undefined ? -1 : Number(item.dataset.taskResOpen) };
}
async function sideTaskResOpen(at) {
  const id = String(sideTask.id || "");
  if (at.item.classList.contains("side-task-none-yet") || at.item.querySelector(".side-task-res-busy")) return;
  const opened = sideTaskResOpening(at.item);
  try {
    const said = at.n === -1 ? await api.post("/api/work/tasks/workdir", { id })
      : await api.post("/api/work/tasks/resources/open", { id, n: at.n });
    opened.asked(Boolean(said && said.program));
  } catch (err) { opened.done(); toast(err.message, "error"); }
}
/* "OPENING…" ON IT FROM THE PRESS ON (the user, 2026-12-10: "点击一个resources之后要有openning的提示，现在反应有点延迟"): a
   program takes seconds to show its window. Gone once another window has come in front of this one - what was opened -
   or, none seen to, after a while (longer for a program); at once when it could not be opened. Pressed again
   meanwhile, nothing: never started twice. */
const SIDE_TASK_RES_BUSY = { least: 600, file: 4000, program: 12000 };
function sideTaskResOpening(item) {
  const busy = document.createElement("span");
  busy.className = "side-task-res-busy";
  busy.setAttribute("role", "status");
  busy.innerHTML = `<span class="side-task-res-turn" aria-hidden="true"></span><span>${escapeHtml(sideWords("Opening…"))}</span>`;
  item.appendChild(busy);
  const began = Date.now();
  let asked = false, left = false, timer = 0;
  const done = () => { clearTimeout(timer); window.removeEventListener("blur", away); busy.remove(); };
  const soon = (ms) => { clearTimeout(timer); timer = setTimeout(done, ms); };
  const away = () => { left = true; if (asked) soon(Math.max(0, SIDE_TASK_RES_BUSY.least - (Date.now() - began))); };
  window.addEventListener("blur", away);
  return { done, asked: (program) => {
    asked = true;
    if (left) away(); else soon(program ? SIDE_TASK_RES_BUSY.program : SIDE_TASK_RES_BUSY.file);
  } };
}
function sideTaskResRename(at) {
  const name = at.item.querySelector(".side-task-res-name, .side-task-workdir-name");
  if (!name || at.item.querySelector(".side-task-rename")) return;
  const was = name.textContent;
  const field = document.createElement("input");
  field.className = "side-task-rename";
  field.value = was;
  field.setAttribute("aria-label", sideWords("Its name in this panel"));
  name.hidden = true;
  name.after(field);
  field.focus();
  field.select();
  let done = false;
  const end = async (keep) => {
    if (done) return;
    done = true;
    const typed = field.value.trim();
    field.remove();
    name.hidden = false;
    if (!keep || typed === was) return;
    name.textContent = typed || was;
    try {
      const said = await api.post("/api/work/tasks/resources/rename", { id: String(sideTask.id || ""), n: at.n, name: typed });
      const box = at.item.closest(".side-task");
      if (box && sideTask.lastSaid) {
        if (at.n === -1) sideTask.lastSaid.workdir_name = said.workdir_name;
        else sideTask.lastSaid.resources = said.resources;
        sideTaskResDraw(box, sideTask.lastSaid);
      }
    } catch (err) { name.textContent = was; toast(err.message, "error"); }
  };
  field.addEventListener("keydown", (event) => {
    event.stopPropagation();                                  // its own keys: never the panel's Esc, nor an Enter that opens
    if (event.key === "Enter") { event.preventDefault(); end(true); }
    else if (event.key === "Escape") { event.preventDefault(); end(false); }
  });
  field.addEventListener("blur", () => end(true));
  field.addEventListener("click", (event) => event.stopPropagation());
}
document.addEventListener("click", (event) => {
  if (event.target.closest && event.target.closest(".side-task-rename, [data-task-res-out]")) return;
  const at = sideTaskResOf(event.target);
  if (!at || !event.isTrusted) return;
  event.preventDefault();
  if (event.detail > 1) return;                              // the second of two presses: opened by the first
  sideTaskResOpen(at);
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "F2" || event.altKey || event.shiftKey || event.ctrlKey || event.metaKey) return;
  const at = sideTaskResOf(document.querySelector("[data-task-res-open]:hover, [data-task-workdir]:hover") || document.activeElement);
  if (!at) return;
  event.preventDefault();
  sideTaskResRename(at);
});
/* WHAT WAITS FOR THE USER, FOLDED AT A PRESS ON ITS HEAD (the user, 2026-12-09: "面板顶部，可以collapse"), kept so while its
   panel is open. */
/* SQUEEZED TO ITS HEAD, SAID (the user, 2026-12-12: "waiting for you的卡，不能expand" - open, but as tall as its head,
   a scroll bar beside it; not seen again here with the page's own rules): how tall the window, the page's zoom, the box
   and what it holds, once a while it stands so - the trail only (a build with the Debugger). */
/* WHAT WAITS, AS TALL AS THE USER DRAGS IT (the user, 2026-12-12: "waiting for you 这个界面也可以resize"): the line under
   it pulled up or down; how tall kept for every task's panel (this viewer's own), at most as tall as what it holds -
   never so tall that the lines, the live line and the prompt under it are pushed out, never under a few lines. */
const SIDE_TASK_ASKS_HEIGHT = "side-task-asks-height";
const SIDE_TASK_ASKS_LEAST = 60, SIDE_TASK_ASKS_ROOM = 110;
function sideTaskAsksKept() {
  let kept = 0;
  try { kept = Number(localStorage.getItem(SIDE_TASK_ASKS_HEIGHT)) || 0; } catch (_err) { kept = 0; }
  return kept >= SIDE_TASK_ASKS_LEAST ? kept : 0;
}
/* How tall it may be dragged: its column less the room for the lines, the live line and the prompt - in the page's own
   pixels (zoomed, as the page is). */
function sideTaskAsksMost(asks) {
  const z = sideZoomNow();
  const cli = asks.closest(".side-task-cli");
  return Math.max(SIDE_TASK_ASKS_LEAST,
    (cli ? cli.getBoundingClientRect().height / z : window.innerHeight / z) - SIDE_TASK_ASKS_ROOM);
}
function sideTaskAsksHeight(asks) {
  if (!asks || !document.documentElement.classList.contains("side-drawer-page")) return;
  // AS THE USER LEFT IT, DRAWN AGAIN (the user, 2026-12-12: "如果我resize了这个card, 好像会自动刷新回原size" - a cap by the
  // window's height in CSS, which a zoomed page reads otherwise, took it back at the next look): the same bound as the drag.
  const kept = sideTaskAsksKept();
  asks.style.maxHeight = kept ? `${Math.round(Math.min(kept, sideTaskAsksMost(asks)))}px` : "";
}
document.addEventListener("pointerdown", (event) => {
  const grip = event.button === 0 && event.target.closest && event.target.closest(".side-task-asks-grip");
  const asks = grip && grip.previousElementSibling;
  if (!asks || !asks.classList.contains("side-task-asks")) return;
  event.preventDefault();
  const z = sideZoomNow();
  const from = { y: event.clientY, tall: asks.getBoundingClientRect().height / z };
  const most = sideTaskAsksMost(asks);
  let tall = Math.round(from.tall);
  grip.classList.add("moving");
  try { grip.setPointerCapture(event.pointerId); } catch (_err) { /* let go meanwhile */ }
  const move = (moved) => {
    tall = Math.round(Math.max(SIDE_TASK_ASKS_LEAST, Math.min(most, from.tall + (moved.clientY - from.y) / z)));
    asks.style.maxHeight = `${tall}px`;
  };
  const end = () => {
    grip.classList.remove("moving");
    grip.removeEventListener("pointermove", move);
    grip.removeEventListener("pointerup", end);
    grip.removeEventListener("pointercancel", end);
    try { localStorage.setItem(SIDE_TASK_ASKS_HEIGHT, String(tall)); } catch (_err) { /* kept for now only */ }
  };
  grip.addEventListener("pointermove", move);
  grip.addEventListener("pointerup", end);
  grip.addEventListener("pointercancel", end);
});
function sideTaskAsksSqueezed(asks) {
  if (!asks || sideTask.asksFolded || sideTaskAsksKept() || !asks.querySelector(".side-task-ask-list")) return;
  requestAnimationFrame(() => {
    const shown = asks.clientHeight, whole = asks.scrollHeight;
    if (!shown || shown >= 120 || whole <= shown + 4) return;
    if (Date.now() - (sideTask.squeezedSaidAt || 0) < 60000) return;
    sideTask.squeezedSaidAt = Date.now();
    const cli = asks.closest(".side-task-cli");
    sideTrail("the task's waiting box squeezed", { window: [innerWidth, innerHeight], zoom: sideZoomNow(),
      box: shown, holds: whole, max: getComputedStyle(asks).maxHeight, column: cli ? cli.clientHeight : null,
      page: document.documentElement.className });
  });
}
function sideTaskAsksFold(asks) {
  if (!asks) return;
  sideTaskAsksHeight(asks);
  asks.classList.toggle("folded", Boolean(sideTask.asksFolded));
  asks.querySelector(".side-task-asks-head")?.setAttribute("aria-expanded", String(!sideTask.asksFolded));
}
document.addEventListener("click", (event) => {
  const head = event.target.closest && event.target.closest(".side-task-asks-head");
  if (!head) return;
  sideTask.asksFolded = !sideTask.asksFolded;
  sideTaskAsksFold(head.closest(".side-task-asks"));
});
function sideTaskLines(box, lines, run = "") {
  const log = box.querySelector(".side-task-log");
  if (!log || !lines.length) return;
  const follow = log.scrollHeight - log.scrollTop - log.clientHeight < 32;
  log.querySelector(".side-task-none")?.remove();
  if (!(sideTask.seen instanceof Set)) sideTask.seen = new Set();
  lines.forEach((line) => {
    // EACH LINE ONCE, BY ITS RUN AND ITS NUMBER IN IT - whatever asked for it twice
    const key = `${run}:${line.seq}`;
    if (line.seq !== undefined && sideTask.seen.has(key)) return;
    if (line.seq !== undefined) sideTask.seen.add(key);
    const row = document.createElement("div");
    const who = SIDE_TASK_ROW_WHO[line.who] || String(line.who || "");
    row.className = `side-task-row side-task-who-${who}${line.stage ? " side-task-row-stage" : ""}`;
    row.dataset.kind = String(line.kind || "");
    row.tabIndex = 0;
    const at = new Date(line.at);
    const time = Number.isNaN(at.getTime()) ? String(line.at || "").slice(11, 19) : at.toLocaleTimeString([], { hour12: false });
    row.innerHTML = `<span class="side-task-time"></span><span class="side-task-who"></span><span class="side-task-text chat-message"></span>`;
    row.querySelector(".side-task-time").textContent = time;
    row.querySelector(".side-task-who").textContent = sideWords(who);
    row.querySelector(".side-task-text").textContent = String(line.text || "");
    // A TOOL AS THE CLI SHOWS IT (runner._cli_view; the user, 2026-12-12: "能不能用类似claude cli显示的工作步骤" - "做第一
    // 步和第二部"): its name and what it ran, under it what came of it and the lines an edit changed.
    if (line.cli && typeof line.cli === "object") {
      row._cliHtml = sideTaskCliHtml(line.cli);
      // OPENED, THE WHOLE OF IT IN THE SAME LOOK (the user, 2026-12-12: "点击之后显示的内容也太难看了")
      if (line.cli.whole && typeof line.cli.whole === "object") row._cliWholeHtml = sideTaskCliHtml(line.cli.whole);
      row.classList.add("side-task-row-cli");
      row.querySelector(".side-task-text").innerHTML = row._cliHtml;
    }
    // ITS WHOLE, SHOWN OPENED - the instruction given to the agent among them (the user, 2026-11-30)
    if (line.full) { row.dataset.full = String(line.full); row.dataset.short = String(line.text || ""); row.classList.add("side-task-row-more"); }
    sideTaskPlace(log, row, at.getTime());
    // WHAT IT DOES NOW, AND SINCE WHEN THIS TURN (its live line - sideTaskNowDraw): its newest step; a stage begun
    if (!Number.isNaN(at.getTime()) && at.getTime() >= (sideTask.nowAt || 0)) {
      sideTask.nowAt = at.getTime();
      sideTask.nowLine = String(line.text || "");
    }
    if (line.stage && !Number.isNaN(at.getTime())) sideTask.turnFrom = Math.max(sideTask.turnFrom || 0, at.getTime());
  });
  while (log.children.length > 400) log.firstElementChild.remove();
  if (follow) log.scrollTop = log.scrollHeight;
}
document.addEventListener("click", (event) => {
  const row = event.target.closest && event.target.closest(".side-task-row");
  if (!row) return;
  row.classList.toggle("open");
  const text = row.querySelector(".side-task-text");
  if (!text || !row.dataset.full) return;
  if (row.classList.contains("open")) {
    if (row._cliWholeHtml) text.innerHTML = row._cliWholeHtml;
    else text.textContent = row.dataset.full;
  } else if (row._cliHtml) text.innerHTML = row._cliHtml;
  else text.textContent = row.dataset.short;
});
/* ONE TOOL'S LINE, AS A CLAUDE CLI SHOWS IT: "⏺ Bash(the command)", and hooked under it "⎿" its output's first lines (how
   many more), an edit's lines taken out and put in - each word escaped. */
function sideTaskCliHtml(cli) {
  const out = Array.isArray(cli.out) ? cli.out : [];
  const diff = Array.isArray(cli.diff) ? cli.diff : [];
  const head = `<span class="side-cli-head"><span class="side-cli-dot${cli.ok === false ? " bad" : ""}">⏺</span> <span class="side-cli-name">${
    escapeHtml(String(cli.name || ""))}</span>${cli.target ? `(<span class="side-cli-target">${escapeHtml(String(cli.target))}</span>)` : ""}</span>`;
  const lines = out.map((one, n) => `<span class="side-cli-line"><span class="side-cli-hook">${n ? "" : "⎿"}</span>${escapeHtml(String(one))}</span>`);
  if (Number(cli.more) > 0) lines.push(`<span class="side-cli-line side-cli-more"><span class="side-cli-hook"></span>… +${escapeHtml(String(cli.more))} ${escapeHtml(sideWords("lines"))}</span>`);
  const changed = diff.map((one) => {
    const sign = String((one || [])[0] || "");
    const kind = sign === "+" ? "add" : sign === "-" ? "del" : "more";
    return `<span class="side-cli-diff side-cli-${kind}"><span class="side-cli-sign">${escapeHtml(sign)}</span>${escapeHtml(String((one || [])[1] || ""))}</span>`;
  });
  return head + (lines.length || changed.length ? `<span class="side-cli-body">${lines.join("")}${changed.join("")}</span>` : "");
}
document.addEventListener("click", async (event) => {
  const at = event.target.closest && event.target.closest("[data-task-open]");
  if (at) { sideTaskOpen(at.dataset.taskOpen); return; }
  // A QUESTION OF THE TASK'S, ANSWERED IN ITS PANEL (POST /api/approvals/decide, as the drawer's cards are).
  const answer = event.target.closest && event.target.closest("[data-task-answer]");
  if (answer && event.isTrusted) {
    const row = answer.closest("li");
    row?.querySelectorAll("button").forEach((one) => { one.disabled = true; });
    try {
      const done = await api.post("/api/approvals/decide", answer.dataset.skip ? { key: answer.dataset.taskAnswer, yes: false }
        : { key: answer.dataset.taskAnswer, yes: true, text: answer.dataset.text || "" });
      if (done && done.done === false) throw new Error(String(done.said || "Not answered"));
      sideTaskLookSoon(400);
    } catch (err) {
      row?.querySelectorAll("button").forEach((one) => { one.disabled = false; });
      toast(err.message, "error");
    }
    return;
  }
  const request = event.target.closest && event.target.closest("[data-task-request]");
  if (request && event.isTrusted) {                 // the user's own press, as in Approvals
    request.disabled = true;
    const yes = request.dataset.yes === "1";
    try {
      await api.post(`/api/action-requests/${encodeURIComponent(request.dataset.taskRequest)}/${yes ? "approve" : "decline"}`, {});
      sideActionsLoad();
      sideTaskLookSoon(400);
    } catch (err) { request.disabled = false; toast(err.message, "error"); }
    return;
  }
  // ITS RUN'S OWN REQUEST, ANSWERED HERE as in its session (POST /api/work/approve) - only by the user's own press;
  // gone from the panel at once (sideActions.decided), its state looked at again.
  const runRequest = event.target.closest && event.target.closest("[data-task-run-request]");
  if (runRequest && event.isTrusted) {
    const card = runRequest.closest(".side-task-run-request");
    card?.querySelectorAll("button").forEach((one) => { one.disabled = true; });
    try {
      await api.post("/api/work/approve", { run: runRequest.dataset.run, request: runRequest.dataset.taskRunRequest,
        allow: runRequest.dataset.yes === "1" });
      sideActions.decided.add(runRequest.dataset.taskRunRequest);
      sideTaskAsksAgain(true);
    } catch (err) {
      card?.querySelectorAll("button").forEach((one) => { one.disabled = false; });
      toast(err.message, "error");
    }
    return;
  }
  const close = event.target.closest && event.target.closest("[data-task-close]");
  // A PRESS OF THE MOUSE ALONE CLOSES NOTHING - it is held (sideTaskHoldBegin); a key's press (Enter, Space) still does
  if (close && event.isTrusted && event.detail === 0) {
    sideTaskClose(close.dataset.taskClose);
    return;
  }
  if (close) return;
  const chat = event.target.closest && event.target.closest("[data-task-chat]");
  if (chat) {
    // CHAT ABOUT IT IN THE MAIN CHAT (the user, 2026-11-29: "用户可以在主chat里chat about it"): what is said there goes
    // into this work's same run.
    const title = document.querySelector(`.side-task[data-task="${CSS.escape(chat.dataset.taskChat)}"] .side-task-title`)?.textContent || "";
    const about = { kind: "ongoing", ref: chat.dataset.taskChat, title };
    if (SIDE_DRAWER_PAGE) sideApartSay({ chatAbout: about }); else sideChatAbout(about);
    return;
  }
  const toCard = event.target.closest && event.target.closest("[data-task-approvals]");
  if (toCard) {
    const focus = toCard.dataset.taskApprovals !== "1" ? toCard.dataset.taskApprovals : "";
    if (SIDE_DRAWER_PAGE) sideApartSay({ openDrawer: "ongoing", focus });
    else Promise.resolve(sideDrawer("ongoing")).then(() => sideActionFocus(focus));
  }
});
/* A TASK'S PROGRESS CLOSED BY ITS ×, HELD TWO SECONDS (the user, 2026-11-30: "这个progress bar的叉叉，用延时功能。我点击之后
   叉叉开始转圈，一直按住2秒钟才删除"): pressed, a ring turns round it; let go or left before, nothing is closed. */
const SIDE_TASK_HOLD_MS = 2000;
const sideTaskHold = { id: "", at: 0, timer: null };
function sideTaskHoldEnd() {
  clearTimeout(sideTaskHold.timer);
  sideTaskHold.id = "";
  document.querySelectorAll(".side-task-tab-close.holding").forEach((one) => {
    one.classList.remove("holding");
    one.style.removeProperty("--side-hold-from");
  });
}
document.addEventListener("pointerdown", (event) => {
  const close = event.button === 0 && event.isTrusted && event.target.closest && event.target.closest("[data-task-close]");
  if (!close) return;
  event.preventDefault();
  sideTaskHoldEnd();
  sideTaskHold.id = close.dataset.taskClose;
  sideTaskHold.at = Date.now();
  close.classList.add("holding");
  sideTaskHold.timer = setTimeout(() => {
    const id = sideTaskHold.id;
    sideTaskHoldEnd();
    if (id) sideTaskClose(id);
  }, SIDE_TASK_HOLD_MS);
});
// LET GO, OR MOVED OFF IT, BEFORE: nothing closed
for (const kind of ["pointerup", "pointercancel"]) document.addEventListener(kind, () => sideTaskHoldEnd());
document.addEventListener("pointerout", (event) => {
  const close = event.target.closest && event.target.closest("[data-task-close]");
  if (close && sideTaskHold.id && !(event.relatedTarget && close.contains(event.relatedTarget))) sideTaskHoldEnd();
});
async function sideTaskClose(id) {
  if (!id) return;
  {
    try { await api.post("/api/work/tasks/close", { id }); } catch (err) { toast(err.message, "error"); return; }
    // Its own panel open: shut too; another drawer open (from its foot's ×): left as it is.
    if (SIDE_DRAWER_PAGE || (sideDrawerNow === "task" && sideTask.id === id)) {
      sideTask.id = "";
      sideHideView();
    }
    if (SIDE_DRAWER_PAGE) sideApartSay({ again: "tasks" }); else sideTasksLoad();
  }
}
document.addEventListener("click", (event) => {
  if (event.target.closest && event.target.closest("[data-side-deliver]")) return;     // its Open, not its panel
  // A one-click item's own button, copy, answer box: pressed, not its panel opened (below).
  if (event.target.closest && event.target.closest("[data-ongoing-press], .side-ongoing-copy, .side-ongoing-answer, .side-ongoing-buttons, [data-ongoing-remove]")) return;
  const back = event.target.closest && event.target.closest(".side-ongoing-back");
  if (back) { const box = sideOngoingBox(); if (box) box.innerHTML = ""; sideOngoingList(); return; }
  const at = event.target.closest && event.target.closest("[data-ongoing-open]");
  if (at) sideOngoingOpen(at.dataset.ongoingOpen);
});
/* A ONE-CLICK ITEM PRESSED: its step's command copied; Done (/api/work/ongoing/done); an action request's own approve or
   decline (only the user's click approves one - common/action_requests.py); else the approvals' decide, as the
   approvals view's own press - the work carries on from there. Its state drawn again. */
document.addEventListener("click", async (event) => {
  const copy = event.target.closest && event.target.closest(".side-ongoing-copy");
  if (copy) {
    try { await navigator.clipboard.writeText(copy.dataset.copy || ""); if (typeof toast === "function") toast(sideWords("Copied"), "success"); }
    catch (_err) { /* nothing to copy into */ }
    return;
  }
  const press = event.target.closest && event.target.closest("[data-ongoing-press]");
  if (!press) return;
  const id = press.dataset.ongoingPress, route = press.dataset.route, yes = press.dataset.yes === "1";
  let text = press.dataset.text || "";
  if (press.dataset.answerBox) {
    const input = press.parentElement && press.parentElement.querySelector("input");
    text = (input && input.value.trim()) || "";
    if (!text) { if (input) input.focus(); return; }
  }
  press.disabled = true;
  try {
    if (route === "done") await api.post("/api/work/ongoing/done", { id });
    else if (route === "action") await api.post(`/api/action-requests/${encodeURIComponent(press.dataset.request || "")}/${yes ? "approve" : "decline"}`, {});
    else {
      const said = await api.post("/api/approvals/decide", { key: press.dataset.key || "", yes, text });
      if (said && said.done === false && said.said && typeof toast === "function") toast(said.said, "error");
    }
  } catch (err) {
    press.disabled = false;
    if (typeof toast === "function") toast(err.message, "error");
    return;
  }
  const opened = press.closest(".side-ongoing-one");
  if (opened) sideOngoingOpen(opened.dataset.ongoingId); else sideOngoingList();
});
/* WORDS IN AN ITEM'S OWN CHAT (POST /api/work/ongoing/chat): the main chat's turn - its quick answer at once, the full
   agent's as it comes (sideTurn), as a card's thread is answered (sideReplyOnly). */
document.addEventListener("submit", async (event) => {
  const form = event.target.closest && event.target.closest(".side-ongoing-chat");
  if (!form) return;
  event.preventDefault();
  const input = form.querySelector("input");
  const text = input ? input.value.trim() : "";
  if (!text) return;
  input.value = "";
  const thread = form.previousElementSibling && form.previousElementSibling.classList.contains("side-ongoing-thread")
    ? form.previousElementSibling : null;
  if (!thread) return;
  const mine = document.createElement("div");
  mine.className = "side-msg you chat-message side-thread-msg";
  mine.dataset.who = "you";
  mine.textContent = text;
  const answer = document.createElement("div");
  answer.className = "side-msg agent working side-thread-msg";
  answer.dataset.who = "agent";
  answer.textContent = "Thinking…";
  thread.append(mine, answer);
  sideThinking(answer);
  let said = null;
  try { said = await api.post("/api/work/ongoing/chat", { ref: form.dataset.ongoingRef || "", message: text }); }
  catch (err) { answer.className = "side-msg agent side-thread-msg"; answer.textContent = String((err && err.message) || "It could not be sent."); return; }
  if (said.answer) {
    sideWrite(answer, said.answer, "quick");
    answer.dataset.message = said.message_id || "";
    if (!said.turn) sideTook(answer, said.took_seconds);
  }
  if (said.turn) {
    const full = said.answer ? (() => { const one = document.createElement("div"); one.dataset.who = "agent";
      one.className = "side-msg agent working side-thread-msg"; one.textContent = "Looking into it…"; thread.appendChild(one); return one; })() : answer;
    if (said.answer) full.dataset.afterQuick = "1";
    sideChat.turns.set(said.turn, full);
    sideChat.own.add(said.turn);
    sideTurn(said.turn);
  }
});
/* AN ANSWER SAID FIRST, DONE AFTER A COUNT (agent/work/waiting_items.py; the user, 2026-11-24: "这种有一个特殊机制，就是agent会
   说，然后倒计时5s, 不回应就动手，user喊停就停止（有停的快捷键button, 点了就停止，不需要调用模型反应)"): its line names the thing and
   its answer; under it 5…4…3…2…1 and Stop - pressed, or Esc while it counts, it is stopped by the server at once
   (POST /api/work/ongoing/stop), no model asked. Carried out or stopped, the server's word replaces the line. */
function sideHeldCountdownHtml(held, left) {
  return `<div class="side-held" data-held-id="${escapeHtml(String(held.id || ""))}" data-running="1">
      <span class="side-held-count" aria-live="polite">${escapeHtml(String(left))}</span>
      <button type="button" class="small side-held-stop" data-held-stop="${escapeHtml(String(held.id || ""))}"
        title="${escapeHtml(sideWords("Stop (Esc)"))}">${escapeHtml(sideWords("Stop"))}</button></div>`;
}
function sideHeldLeft(held, now = Date.now()) {
  return Math.max(0, Math.ceil((Number(held.due || 0) * 1000 - now) / 1000));
}
function sideHeldCountdown(line, held) {
  if (!line || !held || held.status !== "pending" || line.querySelector(".side-held")) return;
  if (sideHeldLeft(held) <= 0) return;                         // its count was over before this was drawn
  line.insertAdjacentHTML("beforeend", sideHeldCountdownHtml(held, sideHeldLeft(held)));
  const box = line.querySelector(".side-held");
  const tick = setInterval(() => {
    if (!box.isConnected || box.dataset.running !== "1") { clearInterval(tick); return; }
    const left = sideHeldLeft(held);
    box.querySelector(".side-held-count").textContent = left > 0 ? String(left) : "…";
    if (left <= 0) { box.dataset.running = "0"; clearInterval(tick); }
  }, 200);
}
function sideHeldLine(said) {
  const id = String(said.message || "");
  if (!id) return null;
  const found = document.querySelector(`.side-msg[data-id="${CSS.escape(id)}"], .side-msg[data-message="${CSS.escape(id)}"]`);
  if (found || said.status !== "pending") return found;
  if (said.ongoing_ref) {
    const thread = document.querySelector(`.side-ongoing-thread[data-ongoing-ref="${CSS.escape(String(said.ongoing_ref))}"]`);
    if (!thread) return null;
    const one = document.createElement("div");
    one.className = "side-msg agent chat-message side-thread-msg";
    one.dataset.who = "agent";
    one.dataset.id = id;
    one.textContent = String(said.said || "");
    thread.appendChild(one);
    return one;
  }
  if (said.conversation && said.conversation !== sideChat.id) return null;
  const told = sideSay("agent", String(said.said || ""));
  if (told) told.dataset.id = id;
  return told;
}
function sideHeldTold(said) {
  const line = sideHeldLine(said);
  if (!line) return;
  if (said.status === "pending") { sideHeldCountdown(line, said); return; }
  const box = line.querySelector(".side-held");
  if (box) box.dataset.running = "0";
  line.textContent = String(said.said || "");                  // its end, in the server's words
}
async function sideHeldStop(ids) {
  ids = (ids || []).filter(Boolean);
  if (!ids.length) return;
  document.querySelectorAll(".side-held").forEach((box) => {
    if (ids.includes(box.dataset.heldId)) { box.dataset.running = "0"; box.querySelector(".side-held-count").textContent = "…"; }
  });
  for (const id of ids) {
    try { await api.post("/api/work/ongoing/stop", { id }); } catch (err) { if (typeof toast === "function") toast(err.message, "error"); }
  }
}
document.addEventListener("click", (event) => {
  const stop = event.target.closest && event.target.closest("[data-held-stop]");
  if (stop) sideHeldStop([stop.dataset.heldStop]);
});
function sideHeldEsc(event) {
  if (event.key !== "Escape") return;
  const running = [...document.querySelectorAll('.side-held[data-running="1"]')].map((box) => box.dataset.heldId);
  if (!running.length) return;
  event.preventDefault();
  event.stopPropagation();
  sideHeldStop(running);
}
document.addEventListener("keydown", sideHeldEsc, true);

/* -- THE CALENDAR THE AGENT KEEPS, A TAB OF ITS OWN (GET /api/calendar/agenda - the events the chat's calendar_read sees,
   scheduler/core/agent_calendar.py; the user, 2026-11-24: "这排按钮加一个calender 按钮，显示agent现在manage的calender (只有
   calender 页，不要是overview panel里那个calender, 单独一个页面，快速打开关闭的那种)"): NOT the Overview's calendar, but
   A CALENDAR AS ITS CALENDAR PANEL IS (the user, 2026-11-24: "这个弹出来的calender要和calender panel里一样用日历"): a month's
   grid in the look of the main window's (app.js renderMonth - its .cal-grid, .cal-day, .cal-chip, from styles.css, which
   this page loads too), Monday first, six weeks; today marked; each event a small chip on its day - a closed one struck
   through; ‹ › for the month before and after. A day pressed - today at first - its events under the grid: each its
   time, title, project, who and where, and its state, with how a closed one was closed. Pressed, its details under it:
   what it is, why, who added it; a closed one can be opened again (POST /api/tasks/action reopen). The grid's six weeks
   read each time the tab opens or the month changes (GET /api/calendar/agenda?from=&to=), and again while it is open
   when the panel is told of a notification. -- */
const SIDE_CAL_CLOSED = { cancelled: "Cancelled", done: "Done", "no longer so": "No longer so" };
const SIDE_CAL_STATES = { disabled: "Paused - not reminded", completed: "Reminded already", running: "Reminding now",
  failed: "Failed" };
const SIDE_CAL_BY = { user: "Added by you", agent: "Added by the agent", heartbeat: "Added by the agent heartbeat",
  scheduler: "Added by the scheduler" };
//: As many chips on a day as the main window's month shows (app.js MONTH_CHIPS); the rest a "+n".
const SIDE_CAL_CHIPS = 3;
// `month` the one shown ("YYYY-MM"), `day` the one pressed ("YYYY-MM-DD"); `asked` the last read, a late answer dropped.
// `editing` the event whose edit form is open, `sure` the one asked "delete it?" - neither redrawn away by a refresh.
const sideCal = { said: null, byId: new Map(), opened: new Set(), month: "", day: "", asked: 0, editing: "", sure: "",
  editScope: "this" };
function sideCalendarBox() {
  let box = $("#side-drawer-calendar");
  if (box) return box;
  const column = $("#side-visual");
  if (!column) return null;
  box = document.createElement("div");
  box.id = "side-drawer-calendar";
  box.className = "side-visual-body side-drawer-calendar";
  box.dataset.drawer = "calendar";
  box.hidden = true;
  column.appendChild(box);
  return box;
}
/* "Today", "Tomorrow", "Yesterday" - and every day its date, in the page's language (Intl). */
function sideCalDayName(day, today) {
  const noon = (text) => new Date(`${text}T12:00:00`);
  const shift = (text, by) => { const at = noon(text); at.setDate(at.getDate() + by); return at; };
  const ymd = (at) => `${at.getFullYear()}-${String(at.getMonth() + 1).padStart(2, "0")}-${String(at.getDate()).padStart(2, "0")}`;
  const word = day === today ? "Today" : day === ymd(shift(today, 1)) ? "Tomorrow"
    : day === ymd(shift(today, -1)) ? "Yesterday" : "";
  let date = day;
  try {
    const lang = (typeof document !== "undefined" && document.documentElement && document.documentElement.lang) || undefined;
    date = noon(day).toLocaleDateString(lang, { weekday: "short", month: "short", day: "numeric" });
  } catch (_err) { date = day; }
  return `${word ? `<span class="side-cal-word">${escapeHtml(sideWords(word))}</span> ` : ""}<span class="side-cal-date">${escapeHtml(date)}</span>`;
}
function sideCalEventHtml(one, opened) {
  const closed = one.closed && typeof one.closed === "object" ? one.closed : null;
  const state = closed ? (SIDE_CAL_CLOSED[closed.how] || "Closed") : (SIDE_CAL_STATES[one.status] || "");
  const who = [one.people, one.where].filter(Boolean).join(" · ");
  const id = escapeHtml(String(one.id || ""));
  const line = (label, words) => (words ? `<p class="side-cal-line"><span class="side-cal-label">${escapeHtml(sideWords(label))}</span>
    <span class="chat-message">${linkify(escapeHtml(String(words)))}</span></p>` : "");
  // ITS OWN TIME, ITS REMINDER'S BESIDE IT (the user, 2026-12-11: "会议和提醒时间就分开就行"): an end the agent worked out
  // from events like it is said to be a guess, what it rests on under its details. Reminded of more than once, it is
  // here once: its other reminders among its details, each with its own buttons.
  const others = Array.isArray(one.others) ? one.others : [];
  const until = one.time_to ? (one.ends_guess ? sideWords(`–about ${one.time_to}`) : `–${one.time_to}`) : "";
  const reminds = one.starts ? sideWords(`Reminder at ${one.remind || ""}`) : "";
  const details = opened ? `<div class="side-cal-details">
      ${line("What it is:", one.description || sideWords("No detail was written for this task, so there is nothing here saying what it will do."))}
      ${line("Why:", one.why)}
      <p class="side-cal-line side-cal-by"><span>${escapeHtml(sideWords(SIDE_CAL_BY[one.by] || "Added by the agent"))}</span>${
        one.by_words ? ` <span class="chat-message muted">(${escapeHtml(String(one.by_words))})</span>` : ""}</p>
      ${line("Ends:", one.end)}
      ${one.ends_guess ? line("End estimated:", one.ends_why || sideWords("its source does not say when it ends")) : ""}
      ${line("Repeats:", one.repeats)}
      ${closed ? line("Why closed:", closed.why) : ""}
      ${closed ? line("Closed by:", [closed.by, closed.at].filter(Boolean).join(", ")) : ""}
      ${sideCalButtonsHtml(one, closed, id)}
      ${others.length ? `<p class="side-cal-line side-cal-label">${escapeHtml(sideWords("Its other reminders"))}</p>
        ${others.map((other) => sideCalEventHtml(sideCal.byId.get(String(other.id)) || other, sideCal.opened.has(other.id))).join("")}` : ""}</div>` : "";
  return `<div class="side-cal-event${closed ? " closed" : ""}${one.past ? " past" : ""}${opened ? " opened" : ""}" data-cal-event="${id}">
    <button type="button" class="side-cal-head" data-cal-toggle="${id}" aria-expanded="${opened ? "true" : "false"}">
      <span class="side-cal-time">${escapeHtml(String((one.nested ? one.remind : one.time) || ""))}${
        until && !one.nested ? `<span class="side-cal-until">${escapeHtml(until)}</span>` : ""}</span>
      <span class="side-cal-title chat-message">${escapeHtml(String(one.title || ""))}</span>
      ${state ? `<span class="side-cal-state" data-state="${escapeHtml(closed ? "closed" : String(one.status || ""))}">${escapeHtml(sideWords(state))}</span>` : ""}
      ${one.project || who || (reminds && !one.nested) ? `<span class="side-cal-sub">${
        reminds && !one.nested ? `<span class="side-cal-reminds">${escapeHtml(reminds)}</span>` : ""}${one.project ? `<span class="side-cal-project chat-message">${escapeHtml(String(one.project))}</span>` : ""}${
        who ? `<span class="chat-message">${escapeHtml(who)}</span>` : ""}</span>` : ""}
    </button>${sideCalLinkHtml(one)}${details}</div>`;
}
/* ITS LINK, PRESSED TO GO IN (the user, 2026-12-11: "有url, 也是要显示超链接可以直接进去的那种"): a meeting's address
   (api/routes.py `_calendar_event` "link") under its title, shut or open - outside the head's button, so a press on
   it opens the page and does not open the event. Shown as its address without "https://". */
function sideCalLinkHtml(one) {
  const url = String(one.link || "");
  if (!/^https?:\/\//i.test(url)) return "";
  let words = url.replace(/^https?:\/\//i, "");
  try { const at = new URL(url); words = `${at.host}${at.pathname === "/" ? "" : at.pathname}`; } catch (_err) { /* as written */ }
  return `<a class="side-cal-link" href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer" title="${escapeHtml(url)}">${escapeHtml(words)}</a>`;
}
/* AN EVENT EDITED, PAUSED OR DELETED HERE (the user, 2026-12-03: "侧边栏的日历也要能edit" - the Calendar tab and its card
   gone): what the card did, under the event's details - Edit (its title, message, time and repeat, and why, for the
   agent to learn from), Pause and Turn on again, Delete after "are you sure", Open again for a closed one - each POST
   /api/tasks/action, by the user's own press only.
   A REPEATING EVENT AS GOOGLE CALENDAR HAS IT (the user, 2026-12-03: "重复事件相当于很多都写，然后删的时候可以选是什么"):
   each of its times is a block of its own ("<event>#<index>", api/routes.py `_calendar_blocks`), and Edit and Delete
   ask which - only this one, this and the ones after, or all of them. Only this one changes its time, title or words,
   never how it repeats. Pause and Turn on again are for all of them. */
const SIDE_CAL_EDITABLE = ["pending", "disabled", "scheduled"];
const SIDE_CAL_UNITS = [["weeks", 604800], ["days", 86400], ["hours", 3600], ["minutes", 60]];
const SIDE_CAL_SCOPES = [["this", "Only this one"], ["following", "This and the ones after"], ["all", "All of them"]];
function sideCalScopeHtml(one, chosen, legend) {
  if (!one.series) return "";
  const words = (text) => escapeHtml(sideWords(text));
  return `<fieldset class="side-cal-scope"><legend>${words(legend)}</legend>${SIDE_CAL_SCOPES.map(([value, label]) =>
    `<label><input type="radio" name="scope" value="${value}"${value === chosen ? " checked" : ""}> ${words(label)}${
      value === "this" ? ` <span class="muted">(${escapeHtml(String(one.day || ""))} ${escapeHtml(String(one.time || ""))})</span>` : ""}</label>`).join("")}</fieldset>`;
}
function sideCalButtonsHtml(one, closed, id) {
  const words = (text) => escapeHtml(sideWords(text));
  if (one.told) return "";       // a time of a repeating event already told: past, the event is acted on at those to come
  if (closed) {
    return `<div class="side-cal-buttons"><button type="button" class="small secondary" data-cal-reopen="${id}">${
      words("Open again")}</button></div>`;
  }
  if (sideCal.editing === String(one.id)) return sideCalEditHtml(one);
  if (sideCal.sure === String(one.id)) {
    return `<div class="side-cal-buttons side-cal-sure">
      <span>${words(one.series ? "Delete which? It will not remind you of what is deleted."
        : "Delete it from the calendar? It will not remind you again.")}</span>
      ${sideCalScopeHtml(one, "this", "Delete which?")}
      <textarea class="side-cal-why" rows="2" maxlength="2000" placeholder="${
        words("Why? (optional - it helps the agent learn which notifications you want)")}"></textarea>
      <span class="side-cal-row"><button type="button" class="small danger" data-cal-act="delete" data-cal-id="${id}">${
        words("Yes, delete it")}</button>
      <button type="button" class="small secondary" data-cal-act="keep" data-cal-id="${id}">${words("No, keep it")}</button></span></div>`;
  }
  const status = String(one.status || "");
  const button = (act, label, extra = "") => `<button type="button" class="small secondary${extra}" data-cal-act="${act}" data-cal-id="${id}"${
    one.series && (act === "disable" || act === "enable") ? ` title="${words("For every time it comes")}"` : ""}>${words(label)}</button>`;
  return `<div class="side-cal-buttons side-cal-row">
    ${SIDE_CAL_EDITABLE.includes(status) ? button("edit", "Edit") : ""}
    ${status === "disabled" ? button("enable", "Turn on again") : button("disable", "Pause")}
    ${button("delete", "Delete", " danger")}</div>`;
}
/* "YYYY-MM-DDTHH:MM" in the user's own time, and back as ISO with their offset - the time they chose, in their zone. */
function sideCalLocalInput(date) {
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}
function sideCalIso(date) {
  const pad = (n) => String(Math.floor(Math.abs(n))).padStart(2, "0");
  const offset = -date.getTimezoneOffset();
  return `${sideCalLocalInput(date)}:00${offset >= 0 ? "+" : "-"}${pad(offset / 60)}:${pad(offset % 60)}`;
}
/* How it repeats, as the form shows it; a count is of the runs still to come from `from` (the run waiting, or the
   time chosen for "this and the ones after"). */
function sideCalRepeatOf(one, from) {
  const rule = one.recurrence || {};
  const every = Number(rule.every_seconds || 0);
  if (!every) return { kind: "none", amount: 1, unit: "days", end: "never" };
  const [unit, size] = SIDE_CAL_UNITS.find(([, s]) => every % s === 0) || ["minutes", 60];
  const out = { kind: "every", amount: Math.max(1, Math.round(every / size)), unit, end: "never" };
  const start = from === undefined ? Number(one.runs || 0) : Number(from);
  if (rule.count) { out.end = "after"; out.count = Math.max(1, Number(rule.count) - start); }
  else if (rule.until) { out.end = "on"; out.until = sideCalLocalInput(new Date(rule.until)).slice(0, 10); }
  return out;
}
function sideCalRepeatValue(form) {
  const value = (name) => form.querySelector(`[name=${name}]`).value;
  if (value("repeat") !== "every") return null;
  const repeat = { every: Number(value("every")), unit: value("unit") };
  if (value("end") === "after") repeat.count = Number(value("count"));
  if (value("end") === "on" && value("until")) {
    const [y, m, d] = value("until").split("-").map(Number);
    repeat.until = sideCalIso(new Date(y, m - 1, d, 23, 59));
  }
  return repeat;
}
/* What the form starts from, for the scope chosen: this one's own (its time, its title or words if it has its own);
   this and the ones after - the series' words from this one's time; all - the series' words from its next run. */
function sideCalBase(one, scope) {
  const local = (at) => (at ? sideCalLocalInput(new Date(at)) : "");
  if (!one.series || scope === "this") {
    return { title: String(one.title || ""), message: String(one.message || ""), at: local(one.at),
      starts: local(one.starts), ends: local(one.ends), from: Number(one.runs || 0), repeat: !one.series };
  }
  return { title: String(one.series_title || one.title || ""), message: String(one.series_message || one.message || ""),
    at: local(scope === "following" ? one.at : (one.series_at || one.at)),
    starts: local(scope === "following" ? one.starts : (one.series_starts || one.starts)),
    ends: local(scope === "following" ? one.ends : (one.series_starts ? one.series_ends : one.ends)),
    from: scope === "following" ? Number(one.index || 0) : Number(one.runs || 0), repeat: true };
}
/* How long before its event the reminder comes, as the form says it under the two times - neither moves the other. */
function sideCalGap(at, starts) {
  const minutes = Math.round((new Date(starts) - new Date(at)) / 60000);
  if (!Number.isFinite(minutes)) return "";
  if (minutes === 0) return sideWords("Reminds you as it starts");
  if (minutes < 0) return sideWords("The reminder comes after it starts");
  const days = Math.floor(minutes / 1440), hours = Math.floor((minutes % 1440) / 60), left = minutes % 60;
  const said = [[days, "day"], [hours, "hour"], [left, "min"]].filter(([n]) => n)
    .map(([n, unit]) => sideWords(`${n} ${unit}${n > 1 && unit !== "min" ? "s" : ""}`)).join(" ");
  return sideWords(`Reminds you ${said} before it starts`);
}
function sideCalEditHtml(one) {
  const words = (text) => escapeHtml(sideWords(text));
  const scope = one.series ? (sideCal.editScope || "this") : "";
  const base = sideCalBase(one, scope);
  const repeat = sideCalRepeatOf(one, base.from);
  const zone = (Intl.DateTimeFormat().resolvedOptions() || {}).timeZone || "";
  const option = (value, label, chosen) => `<option value="${value}"${value === chosen ? " selected" : ""}>${words(label)}</option>`;
  const when = `<span class="muted">(${words("your time")}${zone ? `, ${escapeHtml(zone)}` : ""})</span>`;
  return `<form class="side-cal-edit" data-cal-form="${escapeHtml(String(one.id))}" data-at="${base.at}" data-scope="${scope}"
    data-starts="${base.starts || ""}" data-ends="${base.ends || ""}">
    ${sideCalScopeHtml(one, scope, "Change which?")}
    <label>${words("Title")} <input name="title" maxlength="200" value="${escapeHtml(base.title)}"></label>
    <label>${words("Message")} <textarea name="message" rows="3" maxlength="4000">${escapeHtml(base.message)}</textarea></label>
    ${base.starts ? `<label>${words("Starts")} ${when}
      <input type="datetime-local" name="starts" value="${base.starts}" required></label>
    <label>${words(one.ends_guess ? "Ends (estimated)" : "Ends")}
      <input type="datetime-local" name="ends" value="${base.ends || ""}"></label>
    <label>${words("Remind me at")}
      <input type="datetime-local" name="at" value="${base.at}" required></label>
    <p class="side-cal-note side-cal-gap" aria-live="polite">${escapeHtml(sideCalGap(base.at, base.starts))}</p>`
    : `<label>${words(scope === "all" ? "Next run" : "When")} ${when}
      <input type="datetime-local" name="at" value="${base.at}"></label>`}
    <span class="side-cal-repeat"${base.repeat ? "" : " hidden"}>
    <label>${words("Repeats")} <select name="repeat">${option("none", "Does not repeat", repeat.kind)}${option("every", "Every", repeat.kind)}</select></label>
    <span class="side-cal-every side-cal-row"${repeat.kind === "every" ? "" : " hidden"}>
      <input type="number" name="every" min="1" step="1" value="${repeat.amount}" aria-label="${words("How many")}">
      <select name="unit" aria-label="${words("Unit")}">${SIDE_CAL_UNITS.map(([unit]) => option(unit, unit, repeat.unit)).join("")}</select>
      <select name="end" aria-label="${words("Ends")}">${option("never", "no end", repeat.end)}${option("on", "until a date", repeat.end)}${
        option("after", "a number of times", repeat.end)}</select>
      <input type="date" name="until" value="${repeat.until || ""}" aria-label="${words("Last day")}"${repeat.end === "on" ? "" : " hidden"}>
      <input type="number" name="count" min="1" step="1" value="${repeat.count || 1}" aria-label="${words("How many times")}"${
        repeat.end === "after" ? "" : " hidden"}></span></span>
    <textarea class="side-cal-why" name="why" rows="2" maxlength="2000" placeholder="${
      words("Why? (optional - it helps the agent learn which notifications you want)")}"></textarea>
    <span class="side-cal-row"><button type="submit" class="small">${words("Save")}</button>
      <button type="button" class="small secondary" data-cal-act="cancel" data-cal-id="${escapeHtml(String(one.id))}">${words("Cancel")}</button></span>
  </form>`;
}
/* Its form drawn again (opened, or another scope chosen): what its repeat was is kept on it, to tell a change. */
function sideCalRedraw(id) {
  const one = sideCal.byId.get(String(id));
  const row = one && $(`#side-drawer-calendar [data-cal-event="${CSS.escape(String(id))}"]`);
  if (row) row.outerHTML = sideCalEventHtml(one, true);
  const form = $(`#side-drawer-calendar [data-cal-form="${CSS.escape(String(id))}"]`);
  if (form) form.dataset.repeat = JSON.stringify(sideCalRepeatValue(form));
  return form;
}
function sideCalSaid(words, kind) {
  if (typeof toast === "function") toast(sideWords(words), kind);
}
async function sideCalAct(id, action, why, scope) {
  try { await api.post("/api/tasks/action", { id, action, ...(why ? { why } : {}), ...(scope ? { scope } : {}) }); }
  catch (err) { sideCalSaid(err.message, "error"); return false; }
  sideCal.editing = sideCal.sure = "";
  sideCalendarList();
  return true;
}
function sideCalDayHtml(group, today) {
  const events = group.events || [];
  return `<section class="side-cal-day${group.day === today ? " today" : ""}" data-cal-day="${escapeHtml(String(group.day || ""))}">
    <h4 class="side-cal-day-head">${sideCalDayName(group.day, today)}</h4>
    ${events.length ? events.map((one) => sideCalEventHtml(one, sideCal.opened.has(one.id))).join("")
      : `<p class="side-cal-none">${escapeHtml(sideWords("Nothing on the calendar"))}</p>`}</section>`;
}
/* The month's grid (as app.js renderMonth): its six weeks from the Monday on or before its first, each day by the
   local clock, "YYYY-MM-DD"; at noon, so a clock put back or on never moves a day. */
function sideCalYmd(at) {
  return `${at.getFullYear()}-${String(at.getMonth() + 1).padStart(2, "0")}-${String(at.getDate()).padStart(2, "0")}`;
}
function sideCalGrid(month) {
  const first = new Date(`${month}-01T12:00:00`);
  const start = new Date(first);
  start.setDate(1 - ((first.getDay() + 6) % 7));
  return Array.from({ length: 42 }, (_, n) => { const at = new Date(start); at.setDate(start.getDate() + n); return sideCalYmd(at); });
}
function sideCalMonthStep(month, by) {
  const at = new Date(`${month}-01T12:00:00`);
  at.setMonth(at.getMonth() + by);
  return sideCalYmd(at).slice(0, 7);
}
function sideCalLang() {
  return (typeof document !== "undefined" && document.documentElement && document.documentElement.lang) || undefined;
}
function sideCalMonthName(month) {
  try { return new Date(`${month}-01T12:00:00`).toLocaleDateString(sideCalLang(), { month: "long", year: "numeric" }); }
  catch (_err) { return month; }
}
function sideCalWeekdays() {
  // 2024-01-01 was a Monday: the week's days in the page's language, Monday first as the main window's.
  return Array.from({ length: 7 }, (_, n) => {
    try { return new Date(2024, 0, 1 + n, 12).toLocaleDateString(sideCalLang(), { weekday: "short" }); }
    catch (_err) { return ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][n]; }
  });
}
/* An event on its day, small (as app.js taskChip): its time and title - a closed one struck through (.status-closed). */
function sideCalChipHtml(one) {
  const closed = one.closed && typeof one.closed === "object";
  const status = closed ? "closed" : String(one.status || "pending");
  const title = String(one.title || "");
  return `<span class="cal-chip status-${escapeHtml(status)}" data-cal-chip="${escapeHtml(String(one.id || ""))}"
    title="${escapeHtml([one.time, title].filter(Boolean).join(" "))}">${one.time
      ? `<span class="cal-chip-time">${escapeHtml(String(one.time))}</span>` : ""}<span class="cal-chip-title chat-message">${
      escapeHtml(title)}</span></span>`;
}
function sideCalMonthHtml(said, month, chosen) {
  const today = String((said && said.today) || "");
  const byDay = new Map(((said && said.days) || []).map((group) => [group.day, group.events || []]));
  const days = sideCalGrid(month);
  const weeks = [];
  for (let week = 0; week < 6; week += 1) {
    weeks.push(`<div class="cal-week">${days.slice(week * 7, week * 7 + 7).map((day) => {
      const events = byDay.get(day) || [];
      const more = events.length - SIDE_CAL_CHIPS;
      let words = day;
      try { words = new Date(`${day}T12:00:00`).toLocaleDateString(sideCalLang(), { weekday: "long", month: "long", day: "numeric" }); }
      catch (_err) { words = day; }
      return `<div class="cal-day${day.slice(0, 7) !== month ? " outside" : ""}${day === today ? " today" : ""}${
        day === chosen ? " selected" : ""}" data-cal-date="${day}" role="button" tabindex="0" aria-pressed="${
        day === chosen ? "true" : "false"}" aria-label="${escapeHtml(words)}"${day === today ? ' aria-current="date"' : ""}>
        <div class="cal-date">${Number(day.slice(8))}</div>
        <div class="cal-chips">${events.slice(0, SIDE_CAL_CHIPS).map(sideCalChipHtml).join("")}${
          more > 0 ? `<span class="cal-more">+${more}</span>` : ""}</div></div>`;
    }).join("")}</div>`);
  }
  const before = sideWords("Previous month"), after = sideWords("Next month");
  return `<div class="side-cal-bar">
      <button type="button" class="small secondary side-cal-step" data-cal-step="-1" title="${escapeHtml(before)}" aria-label="${escapeHtml(before)}">‹</button>
      <h4 class="side-cal-period">${escapeHtml(sideCalMonthName(month))}</h4>
      <button type="button" class="small secondary side-cal-step" data-cal-step="1" title="${escapeHtml(after)}" aria-label="${escapeHtml(after)}">›</button>
      <button type="button" class="small secondary" data-cal-today>${escapeHtml(sideWords("Today"))}</button></div>
    <div class="cal-grid month side-cal-grid">
      <div class="cal-weekdays">${sideCalWeekdays().map((name) => `<div>${escapeHtml(name)}</div>`).join("")}</div>
      ${weeks.join("")}</div>`;
}
function sideCalendarHtml(said) {
  const today = String((said && said.today) || "");
  const month = sideCal.month || today.slice(0, 7);
  const chosen = sideCal.day || today;
  const days = (said && said.days) || [];
  const group = days.find((one) => one.day === chosen) || { day: chosen, events: [] };
  const count = days.filter((one) => String(one.day || "").slice(0, 7) === month)
    .reduce((n, one) => n + (one.events || []).length, 0);
  return `<p class="side-drawer-note">${escapeHtml(sideWords("The calendar your agent keeps - the one its reminders come from. A closed event stays, struck through."))}</p>
    ${sideCalMonthHtml(said, month, chosen)}
    ${count ? "" : `<p class="side-drawer-empty">${escapeHtml(sideWords("Nothing on the calendar this month."))}</p>`}
    <div class="side-cal-list">${sideCalDayHtml(group, today)}</div>`;
}
async function sideCalendarList() {
  const box = sideCalendarBox();
  if (!box) return;
  if (!sideCal.month) sideCal.month = sideCalYmd(new Date()).slice(0, 7);
  const grid = sideCalGrid(sideCal.month);
  if (!box.children.length) box.innerHTML = `<p class="side-drawer-empty">${escapeHtml(sideWords("Loading…"))}</p>`;
  const asked = ++sideCal.asked;
  let said = null;
  try { said = await api.get(`/api/calendar/agenda?from=${grid[0]}&to=${grid[grid.length - 1]}`); }
  catch (_err) {
    if (asked !== sideCal.asked) return;
    box.innerHTML = `<p class="side-drawer-empty">${escapeHtml(sideWords("The calendar could not be read."))}</p>`;
    return;
  }
  if (asked !== sideCal.asked) return;              // another month asked for since
  if (!sideCal.day) sideCal.day = String(said.today || sideCalYmd(new Date()));
  sideCal.said = said;
  sideCal.byId = new Map();
  [...(said.days || []), ...(said.earlier || [])].forEach((group) =>
    (group.events || []).forEach((one) => {
      sideCal.byId.set(String(one.id), one);
      (one.others || []).forEach((other) => sideCal.byId.set(String(other.id), { ...other, nested: true }));
    }));
  box.innerHTML = sideCalendarHtml(said);
}
/* While it is the one open: read again (a reminder told, an event closed). */
function sideCalendarAgain() {
  if (!SIDE_DRAWER_PAGE && sideApart.on) {          // in its own window: read again there
    if (sideDrawerNow === "calendar") sideApartSay({ again: "calendar" });
    return;
  }
  if (sideCal.editing || sideCal.sure) return;      // a form being filled or a delete being asked: left as it is
  if (sideDrawerNow === "calendar" && !($("#side-visual") || {}).hidden && $("#side-drawer-calendar")) sideCalendarList();
}
/* A day pressed: its events under the grid - an event's chip pressed, that one opened too; ‹ › the month before or
   after, read; Today back to this month and today. */
function sideCalChoose(day, chip) {
  if (!day || !sideCal.said) return;
  if (day !== sideCal.day) sideCal.editing = sideCal.sure = "";   // another day: what was being edited is let go
  sideCal.day = day;
  if (chip) sideCal.opened.add(String(chip));
  const box = sideCalendarBox();
  if (!box) return;
  box.innerHTML = sideCalendarHtml(sideCal.said);
  const at = box.querySelector(`[data-cal-date="${day}"]`);
  if (at) at.focus({ preventScroll: true });
  const row = chip && box.querySelector(`[data-cal-event="${CSS.escape(String(chip))}"]`);
  if (row) row.scrollIntoView({ block: "nearest" });
}
document.addEventListener("keydown", (event) => {
  if (event.key !== "Enter" && event.key !== " ") return;
  const day = event.target.closest && event.target.closest("#side-drawer-calendar [data-cal-date]");
  if (!day) return;
  event.preventDefault();
  sideCalChoose(day.dataset.calDate);
});
document.addEventListener("click", async (event) => {
  const step = event.target.closest && event.target.closest("#side-drawer-calendar [data-cal-step], #side-drawer-calendar [data-cal-today]");
  if (step) {
    const today = String((sideCal.said && sideCal.said.today) || sideCalYmd(new Date()));
    sideCal.editing = sideCal.sure = "";
    if (step.hasAttribute("data-cal-today")) { sideCal.month = today.slice(0, 7); sideCal.day = today; }
    else {
      sideCal.month = sideCalMonthStep(sideCal.month || today.slice(0, 7), Number(step.dataset.calStep) || 0);
      sideCal.day = sideCal.month === today.slice(0, 7) ? today : `${sideCal.month}-01`;
    }
    sideCalendarList();
    return;
  }
  const cell = event.target.closest && event.target.closest("#side-drawer-calendar [data-cal-date]");
  if (cell) {
    const chip = event.target.closest("[data-cal-chip]");
    sideCalChoose(cell.dataset.calDate, chip ? chip.dataset.calChip : "");
    return;
  }
  const reopen = event.target.closest && event.target.closest("#side-drawer-calendar [data-cal-reopen]");
  if (reopen) {
    if (!event.isTrusted) return;                  // the user's own press only
    reopen.disabled = true;
    try { await api.post("/api/tasks/action", { id: reopen.dataset.calReopen, action: "reopen" }); }
    catch (err) { reopen.disabled = false; if (typeof toast === "function") toast(err.message, "error"); return; }
    sideCalendarList();
    return;
  }
  const head = event.target.closest && event.target.closest("#side-drawer-calendar [data-cal-toggle]");
  if (!head) return;
  const id = head.dataset.calToggle;
  const one = sideCal.byId.get(String(id));
  const row = head.closest("[data-cal-event]");
  if (!one || !row) return;
  if (sideCal.opened.has(id)) sideCal.opened.delete(id); else sideCal.opened.add(id);
  if (!sideCal.opened.has(id) && (sideCal.editing === id || sideCal.sure === id)) sideCal.editing = sideCal.sure = "";
  row.outerHTML = sideCalEventHtml(one, sideCal.opened.has(id));
  $(`#side-drawer-calendar [data-cal-toggle="${CSS.escape(String(id))}"]`)?.focus();
});
// The side calendar's Edit / Pause / Delete and its edit form (sideCalButtonsHtml above).
document.addEventListener("change", (event) => {
  const form = event.target.closest && event.target.closest("#side-drawer-calendar form.side-cal-edit");
  if (!form) return;
  if (event.target.name === "scope") {              // another scope: the form from what that one starts from
    sideCal.editScope = event.target.value;
    const again = sideCalRedraw(form.dataset.calForm);
    again?.querySelector(`[name=scope][value="${CSS.escape(event.target.value)}"]`)?.focus();
    return;
  }
  const field = (name) => form.querySelector(`[name=${name}]`);
  const gap = form.querySelector(".side-cal-gap");
  if (gap) { gap.textContent = sideCalGap(field("at").value, field("starts").value); delete form.dataset.late; }
  form.querySelector(".side-cal-every").hidden = field("repeat").value !== "every";
  field("until").hidden = field("end").value !== "on";
  field("count").hidden = field("end").value !== "after";
});
document.addEventListener("submit", async (event) => {
  const form = event.target.closest && event.target.closest("#side-drawer-calendar form.side-cal-edit");
  if (!form) return;
  event.preventDefault();
  if (!event.isTrusted) return;                    // the user's own press only
  const id = form.dataset.calForm;
  const one = sideCal.byId.get(String(id)) || {};
  const scope = form.dataset.scope || "";
  const base = sideCalBase(one, scope);
  const field = (name) => form.querySelector(`[name=${name}]`);
  const body = { id, action: "edit", ...(scope ? { scope } : {}) };
  const title = field("title").value.trim();
  const message = field("message").value.trim();
  if (!title) { sideCalSaid("The title cannot be empty", "error"); return; }
  if (!message) { sideCalSaid("The message cannot be empty", "error"); return; }
  if (title !== base.title.trim()) body.title = title;
  if (message !== base.message.trim()) body.message = message;
  if (field("at").value && field("at").value !== form.dataset.at) body.at = sideCalIso(new Date(field("at").value));
  if (field("starts")) {
    // ITS OWN TIME AND ITS REMINDER'S, each sent only if it was changed: neither moves the other. Its start moved and its
    // end not: the end goes along with it (scheduler/core/event_times.py `edited`).
    const starts = field("starts").value, ends = field("ends").value;
    if (starts !== form.dataset.starts) body.event_starts = sideCalIso(new Date(starts));
    if (ends !== form.dataset.ends) body.event_ends = ends ? sideCalIso(new Date(ends)) : "";
    if ((body.at || body.event_starts) && new Date(field("at").value) > new Date(starts) && !form.dataset.late) {
      form.dataset.late = "1";                      // said once, before it is saved; Save pressed again keeps it so
      sideCalSaid("The reminder comes after the event starts - press Save again to keep it so", "error");
      return;
    }
  }
  if (base.repeat) {
    const repeat = sideCalRepeatValue(form);
    if (JSON.stringify(repeat) !== form.dataset.repeat) body.repeat = repeat;
  }
  if (Object.keys(body).filter((key) => !["id", "action", "scope"].includes(key)).length === 0) {
    sideCalSaid("Nothing was changed"); sideCal.editing = ""; sideCalRedraw(id); return;
  }
  const why = field("why").value.trim();
  if (why) body.why = why;
  const save = form.querySelector("[type=submit]");
  save.disabled = true;
  try { await api.post("/api/tasks/action", body); }
  catch (err) { save.disabled = false; sideCalSaid(err.message, "error"); return; }
  sideCal.editing = "";
  sideCalSaid("Saved");
  sideCalendarList();
});
document.addEventListener("click", async (event) => {
  const button = event.target.closest && event.target.closest("#side-drawer-calendar [data-cal-act]");
  if (!button) return;
  if (!event.isTrusted) return;                    // the user's own press only
  const id = button.dataset.calId;
  const act = button.dataset.calAct;
  if (act === "edit") {
    sideCal.editing = id; sideCal.sure = ""; sideCal.editScope = "this";
    sideCalRedraw(id)?.querySelector("[name=title]")?.focus();
    return;
  }
  if (act === "cancel") { sideCal.editing = ""; sideCalRedraw(id); return; }
  if (act === "keep") { sideCal.sure = ""; sideCalRedraw(id); return; }
  if (act === "delete" && sideCal.sure !== id) { sideCal.sure = id; sideCal.editing = ""; sideCalRedraw(id); return; }
  button.disabled = true;
  const sure = button.closest(".side-cal-sure");
  const why = (sure?.querySelector(".side-cal-why")?.value || "").trim();
  const scope = act === "delete" && sideCal.byId.get(String(id))?.series
    ? (sure?.querySelector("[name=scope]:checked")?.value || "this") : "";
  if (!(await sideCalAct(id, act, why, scope))) button.disabled = false;
});
function sideDeliveredCard(row, kind) {
  const run = String(row.delivered.run || "");
  const made = row.delivered.items || [];
  // SEVERAL THINGS MADE: ONE BUTTON, THEIR ONE PANEL (the user, 2026-11-25: "这个按钮不修吗，变成一个project instruction按钮") -
  // every one listed in the Instructions panel, shown there one at a time.
  const items = sideMadeOpenHtml(run, made);
  return `<div class="side-note-head"><i class="side-note-dot" aria-hidden="true"></i><span class="notes-kind">${escapeHtml(kind)}</span>
      <span class="notes-when">${escapeHtml(notesAt(row.at))}</span></div>
    ${typeof sideContextHead === "function" ? sideContextHead(row) : ""}
    <div class="side-note-title chat-message">${escapeHtml(row.title || "")}</div>
    ${items ? `<ul class="side-delivered">${items}</ul>` : `<p class="chat-message">${escapeHtml(row.detail || "")}</p>`}
    ${typeof sideContextOpens === "function" ? sideContextOpens(row) : ""}
    ${sideCardQuickHtml(row, "delivered")}
    ${sideChatAboutHtml({ kind: "card", note: String(row.id || ""), title: String(row.title || "").slice(0, 160) })}
    ${sideExtras([{ key: "details", label: "More details", html: typeof sideContextDetails === "function" ? sideContextDetails(row) : "" }])}
    ${typeof sideReactHtml === "function" ? sideReactHtml(row.reactions || [], row.bad, row.good) : ""}`;
}
document.addEventListener("click", async (event) => {
  const at = event.target.closest("[data-side-deliver]");
  if (!at) return;
  // ITS INSTRUCTIONS, NOTHING OPENED (the user, 2026-11-25: "切换到某个deliverable的时候，不要自动打开file，而是给我button
  // 打开"): the panel's own "Open it" opens the file.
  try {
    await api.post("/api/work/handed/note", { run: at.dataset.sideDeliver, n: Number(at.dataset.n || 0),
      ...(at.dataset.sideThing ? { thing: at.dataset.sideThing } : {}) });
  }
  catch (err) { if (typeof toast === "function") toast(err.message, "error"); }
});

/* WHERE AN EVENT CAME FROM, AND WHAT THE AGENT MADE FOR IT, IN THE CHAT (the user, 2026-11-22: "这些你有准备什么材料吗，我怎么
   打开（在chat里打开，不要让我去overview)"; "内容，context, 人物一个都没有，我怎么知道是什么"): its own words folded under it; a
   message's words to read and copy, anything else opened where it is. */
function sideReportExtras(one) {
  const made = (one.made || []).map((item) => {
    const words = String(item.text || "");
    const when = item.made ? `<span class="side-report-made-when">${escapeHtml(item.made)}</span>` : "";
    return `<li class="side-report-made-item">
        <div class="side-report-made-head"><span class="chat-message">${escapeHtml(item.title || item.kind || "")}</span>${when}
          ${item.to ? `<span class="side-report-made-to chat-message">${escapeHtml(item.to)}</span>` : ""}</div>
        ${words ? `<div class="side-report-made-text chat-message">${escapeHtml(words)}</div>` : ""}
        <div class="side-report-made-actions">
          ${words ? `<button type="button" class="side-delivered-open" data-side-copy="${escapeHtml(words)}">${escapeHtml("Copy")}</button>` : ""}
          <button type="button" class="side-delivered-open" data-side-deliver="${escapeHtml(item.run)}" data-n="${escapeHtml(String(item.n || 0))}">${escapeHtml("Open what it handed you")}</button>
        </div></li>`;
  }).join("");
  const asks = (one.asks || []).map((ask) => {
    const said = (how, words, quiet) => `<button type="button" class="side-delivered-open${quiet ? " quiet" : ""}"
        data-side-answer="${escapeHtml(how)}" data-ref="${escapeHtml(ask.ref)}" data-event="${escapeHtml(one.id)}"
        data-issue="${escapeHtml(one.issue || "")}">${escapeHtml(words)}</button>`;
    const buttons = ask.answer
      ? ""                                                    // answered in words: Chat about this
      : ask.kind === "mine"
      ? said("already", "I already did this") + said("do", "Do it for me", true)
      : said("yes", ask.yes || "Approve") + said("already", "Already done", true) + said("no", ask.no || "Not right", true);
    // ITS OWN CHAT, THIS THING ONLY (the user, 2026-11-22: "每个item都要有个chat的地方 ... 然后模型做对应的操作和回复").
    const chat = sideChatAboutHtml({ kind: "report_ask", event: String(one.id || ""), ref: String(ask.ref || ""),
                                     key: String(ask.key || ""), issue: String(one.issue || ""), title: String(ask.title || "").slice(0, 160) });
    return `<li class="side-report-ask"><span class="chat-message">${escapeHtml(ask.title)}</span>
        <span class="side-report-ask-buttons">${buttons}</span>${chat}</li>`;
  }).join("");
  const opens = (one.made || []).length
    ? `<button type="button" class="side-delivered-open" data-side-deliver="${escapeHtml(one.made[0].run)}" data-n="${escapeHtml(String(one.made[0].n || 0))}">${escapeHtml("Open what it handed you")}</button>` : "";
  const quick = asks || opens ? `<ul class="side-report-asks">${asks}${opens ? `<li class="side-report-ask">${opens}</li>` : ""}</ul>` : "";
  const did = (one.activity || []).map((line) => `<li><span class="side-report-made-when">${escapeHtml(line.at)}</span>
      <span class="chat-message">${escapeHtml(line.title)}</span></li>`).join("");
  if (did) one = Object.assign({}, one, { context: one.context || "" });
  if (!one.context && !made && !did) return quick;
  return quick + `<details class="side-report-extras"><summary>${escapeHtml(made ? "Where it came from, and what I made" : "Where it came from")}</summary>
      ${one.context ? `<p class="side-report-context chat-message">${escapeHtml(one.context)}</p>` : ""}
      ${made ? `<ul class="side-report-made">${made}</ul>` : ""}
      ${did ? `<p class="side-report-activity-head">${escapeHtml("What you did on it")}</p><ul class="side-report-activity">${did}</ul>` : ""}</details>`;
}
document.addEventListener("click", async (event) => {
  const at = event.target.closest("[data-side-answer]");
  if (!at || at.disabled) return;
  const row = at.closest(".side-report-ask");
  const typed = row.querySelector(".side-report-answer");
  if (at.dataset.sideAnswer === "text" && !(typed && typed.value.trim())) { typed?.focus(); return; }
  // ANSWERED AT ONCE, DONE BEHIND (the user, 2026-11-22: "我点快速的按钮，会卡一下，你可以让按钮先反应再处理后台的东西"): the
  // button shows it is taken before the answer goes; put back, with why, only if it could not be done.
  const holder = row.querySelector(".side-report-ask-buttons");
  const before = holder.innerHTML;
  const words = at.textContent.trim();
  const text = typed ? typed.value.trim() : "";
  row.classList.add("answered", "side-answer-going");
  holder.textContent = `✓ ${words}`;
  try {
    const said = await api.post("/api/report/event/answer", { id: at.dataset.event, ref: at.dataset.ref,
      how: at.dataset.sideAnswer, issue: at.dataset.issue || "", text });
    if (said && said.done === false) throw new Error(said.said || "It could not be done");
    row.classList.remove("side-answer-going");
  } catch (err) {
    row.classList.remove("answered", "side-answer-going");
    holder.innerHTML = before;
    if (typeof toast === "function") toast(err.message, "error");
  }
});
document.addEventListener("submit", async (event) => {
  const form = event.target.closest && event.target.closest(".side-report-ask-chat");
  if (!form) return;
  event.preventDefault();
  const input = form.querySelector("input");
  const text = input.value.trim();
  if (!text) return;
  input.value = "";
  const thread = form.nextElementSibling;
  const mine = document.createElement("div");
  mine.className = "side-msg you chat-message side-thread-msg";
  mine.dataset.who = "you";
  mine.textContent = text;
  const answer = document.createElement("div");
  answer.className = "side-msg agent working side-thread-msg";
  answer.dataset.who = "agent";
  answer.textContent = "Thinking…";
  thread.append(mine, answer);
  const id = form.dataset.event, item = form.dataset.key;
  try {
    await api.post("/api/report/event/reply", { id, ref: form.dataset.ref, item, issue: form.dataset.issue || "",
      text, chat: true });
  } catch (err) { answer.textContent = String((err && err.message) || "It could not be sent."); return; }
  // Its answer read from the thing's own thread once the agent is done (agent/events.py reply).
  const started = Date.now();
  const look = async () => {
    let said = null;
    try { said = await api.get(`/api/report/event?id=${encodeURIComponent(id)}&item=${encodeURIComponent(item)}`); }
    catch (_err) { said = null; }
    if (said && !said.going) {
      const last = [...(said.messages || [])].reverse().find((one) => one.who === "agent");
      answer.classList.remove("working");
      sideWrite(answer, last ? last.text : "Done.", "quick");
      return;
    }
    if (Date.now() - started < 10 * 60 * 1000) setTimeout(look, 1500);
    else answer.textContent = "Still working on it - the answer comes in this item's thread.";
  };
  setTimeout(look, 1200);
});
document.addEventListener("click", async (event) => {
  const at = event.target.closest("[data-side-copy]");
  if (!at) return;
  // ✓ FOR A MOMENT, EACH PRESS (the user, 2026-12-12: "copy, 点一次之后变成√，后面再copy就不会变了"): its word back after,
  // so a press again shows it again.
  if (!at.dataset.copyLabel) at.dataset.copyLabel = at.textContent;
  try { await navigator.clipboard.writeText(at.dataset.sideCopy); }
  catch (_err) { return; }                     /* the page may not be allowed to - the words are there to select */
  at.textContent = "✓";
  clearTimeout(at.copiedTimer);
  at.copiedTimer = setTimeout(() => { at.textContent = at.dataset.copyLabel || sideWords("Copy"); }, SIDE_COPIED_MS);
});
const SIDE_COPIED_MS = 1500;

/* THE REPORT, EVERY EVENT OF IT IN THE CHAT (the user, 2026-11-19: "这个report, 我觉得是不是应该在chat里就显示所有need
   your look, done, yours to do 的东西是什么，不需要去panel里找（panel里只有要看细节才算）。你display的时候想想怎么展示好"):
   a group to each tab, what asks something of them first - its name and how many, then each event on its own line,
   its title the link to its details in the report, a short line of where it is under it, a new one marked. What
   needs their look and what is theirs open; what was done folded, a press away. */
function sideReportCard(row, kind) {
  const groups = row.report.map((group) => {
    const open = !["done", "unconfirmed", "waiting"].includes(group.tab);     // what was done, and what was never answered: folded
    const events = (group.events || []).map((one) => `<li class="side-report-event${one.new ? " fresh" : ""}">
        ${one.new ? `<span class="side-report-new">${escapeHtml("New")}</span>` : ""}
        ${one.url ? `<a href="${escapeHtml(one.url)}" target="_blank" rel="noopener noreferrer" class="chat-message">${escapeHtml(one.title)}</a>`
                  : `<span class="chat-message">${escapeHtml(one.title)}</span>`}
        ${one.things > 1 ? `<span class="side-report-things">${escapeHtml(String(one.things))}</span>` : ""}
        ${one.note ? `<span class="side-report-note chat-message">${escapeHtml(one.note)}</span>` : ""}
        ${sideReportExtras(one)}</li>`).join("");
    const more = group.more ? `<li class="side-report-more">${escapeHtml("and {0} more in the report").replace("{0}", String(group.more))}</li>` : "";
    return `<details class="side-report-group tab-${escapeHtml(group.tab)}"${open ? " open" : ""}>
        <summary><span class="side-report-label">${escapeHtml(group.label)}</span><span class="side-report-count">${escapeHtml(String(group.count))}</span></summary>
        <ul class="side-report-events">${events}${more}</ul></details>`;
  }).join("");
  return `<div class="side-note-head"><i class="side-note-dot" aria-hidden="true"></i><span class="notes-kind">${escapeHtml(kind)}</span>
      <span class="notes-when">${escapeHtml(notesAt(row.at))}</span></div>
    ${row.title ? `<div class="side-note-title chat-message">${escapeHtml(row.title)}</div>` : ""}
    <div class="side-report">${groups}</div>
    ${sideOpenThePage("", row.goes ? row.id : "")}
    ${sideChatAboutHtml({ kind: "card", note: String(row.id || ""), title: String(row.title || "").slice(0, 160) })}
    ${typeof sideReactHtml === "function" ? sideReactHtml(row.reactions || [], row.bad, row.good) : ""}`;
}

/* (A LEARNING QUESTION'S OPTIONS WENT WITH THE LEARNING QUESTIONS - deleted with the Monitor, 2026-11-23.) */

/* What was told, as it was made: its title, its words (not when they only say the title again) and its link, the
   address itself - else, its place in the report. */
/* A CARD'S WORDS AS STRUCTURED TEXT (the user, 2026-11-25: "要给text的话可以用structured text(加高亮什么的)"): **bold** for
   what matters most; the lines to copy or send - each starting "> " - one block, with Copy; the rest as written. */
function sideSaidHtml(text) {
  const inline = (line) => linkify(escapeHtml(line)).replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  const out = [];
  let plain = [], quote = [];
  const flush = () => {
    if (plain.length) { out.push(plain.map(inline).join("\n")); plain = []; }
    if (quote.length) {
      const words = quote.join("\n");
      out.push(`<div class="side-copy-block"><div class="side-copy-text">${quote.map(inline).join("\n")}</div>`
        + `<button type="button" class="side-ongoing-copy side-copy-button" data-copy="${escapeHtml(words)}">${escapeHtml(sideWords("Copy"))}</button></div>`);
      quote = [];
    }
  };
  for (const line of String(text || "").replace(/\r\n/g, "\n").split("\n")) {
    const said = line.match(/^>\s?(.*)$/);
    if (said) { if (plain.length) flush(); quote.push(said[1]); continue; }
    if (quote.length) flush();
    plain.push(line);
  }
  flush();
  return out.join("");
}
function sideContentHtml(row) {
  const title = String(row.title || "").trim();
  const words = String(row.detail || "").trim();
  const url = String(row.url || "").trim();
  return `${title ? `<div class="side-note-title chat-message">${linkify(escapeHtml(title))}</div>` : ""}
    ${words && words !== title ? `<div class="notes-text chat-message">${linkify(escapeHtml(words))}</div>` : ""}
    ${url ? `<p class="side-note-url chat-message"><a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(url)}</a></p>`
      : sideOpenThePage("", row.goes ? row.id : "")}`;
}

/* UNDER EACH MESSAGE, ITS MARKS (the user, 2026-11-17: "Rules used 这个是可以collapse的（每个message下有多个logo，显示不同
   collapse的content, 包括rules used, more details等)"): a small mark for each part there is, its part shown under it
   when pressed, put away when pressed again - one at a time. */
const SIDE_EXTRA_MARKS = {
  rules: `<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M8 2v12M4.5 14h7M3 5h10M3 5l-2 4.5h4zM13 5l-2 4.5h4z" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  details: `<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><circle cx="8" cy="8" r="6.2" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M8 7.2v4M8 4.9v.1" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>`,
};
/* NOT LIKE THE REACTIONS UNDER IT (the user, 2026-11-17: "这个两行的label太像了 ... 想办法区分开"): its parts are the
   message's own - on the left, each named, with the arrow that opens it; what the user answers with is theirs - on
   the right, in one rounded box (sideReactHtml). */
const SIDE_EXTRA_OPENS = `<svg class="side-extra-opens" viewBox="0 0 16 16" width="10" height="10" aria-hidden="true"><path d="M6 4l4 4-4 4" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
function sideExtras(parts) {
  const shown = (parts || []).filter((one) => one && one.html);
  if (!shown.length) return "";
  return `<div class="side-extras"><div class="side-extra-bar">${shown.map((one) => `<button type="button"
      class="side-extra" data-extra="${escapeHtml(one.key)}" aria-expanded="false" title="${escapeHtml(one.label)}"
      aria-label="${escapeHtml(one.label)}">${SIDE_EXTRA_MARKS[one.key] || ""}<span class="side-extra-label">${escapeHtml(one.label)}</span>${SIDE_EXTRA_OPENS}</button>`).join("")}</div>
    ${shown.map((one) => `<div class="side-extra-body" data-extra-body="${escapeHtml(one.key)}" hidden>
      <div class="side-extra-title">${escapeHtml(one.label)}</div><div class="chat-message">${one.html}</div></div>`).join("")}</div>`;
}
function sideExtraPressed(mark) {
  const box = mark.closest(".side-extras");
  if (!box) return;
  const opening = mark.getAttribute("aria-expanded") !== "true";
  box.querySelectorAll(".side-extra").forEach((one) => one.setAttribute("aria-expanded", "false"));
  box.querySelectorAll(".side-extra-body").forEach((one) => { one.hidden = true; });
  if (!opening) return;
  mark.setAttribute("aria-expanded", "true");
  const body = box.querySelector(`.side-extra-body[data-extra-body="${mark.dataset.extra}"]`);
  if (body) body.hidden = false;
}
function sideRulesList(rules) {
  const list = (rules || []).filter(Boolean).slice(0, 3);
  return list.length ? `<ul>${list.map((one) => `<li>${escapeHtml(one)}</li>`).join("")}</ul>` : "";
}

/* THE LEARNED RULES IT FOLLOWED, at most three, small under it - for the user to judge (the user, 2026-11-16:
   "model 可以在chat里列出某个decision用到了哪些规则（选最重要的，不超过3条），方便我evaluate"). */
function sideRulesHtml(rules) {
  const list = (rules || []).filter(Boolean).slice(0, 3);
  if (!list.length) return "";
  return `<div class="side-rules"><span>${escapeHtml("Rules used:")}</span>
    <ul class="chat-message">${list.map((one) => `<li>${escapeHtml(one)}</li>`).join("")}</ul></div>`;
}

/* A reply's own "Rules used:" block at its end, taken out of its words and drawn small (agent: RULES_USED_NOTE). */
const SIDE_RULES_HEAD = /\n\s*(?:\*\*)?(Rules used|用到的规则)\s*[:：](?:\*\*)?\s*\n((?:\s*[-•*]\s*.+\n?){1,5})\s*$/;
function sideRulesOf(words) {
  const found = String(words || "").match(SIDE_RULES_HEAD);
  if (!found) return { words, rules: [] };
  const rules = found[2].split("\n").map((one) => one.replace(/^\s*[-•*]\s*/, "").trim()).filter(Boolean).slice(0, 3);
  return { words: String(words).slice(0, found.index).trimEnd(), rules };
}

/* OPEN THE PAGE, ALWAYS WHERE THERE IS ONE (the user, 2026-11-16: "现在notification 不用快速回复了，content里只要always 有
   open the page就行"): its own page; else where its thing is in the report. */
function sideOpenThePage(url, goes) {
  if (url) return `<p><a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml("Open the page")}</a></p>`;
  if (goes) return `<p><button type="button" class="small secondary" data-notes-go="${escapeHtml(goes)}">${escapeHtml("Open the page")}</button></p>`;
  return "";
}

/* The one the quick replies answer: the one pressed on, while it waits - else the newest that waits. */
function sideTarget() {
  const waiting = sideInLogs(".side-note:not(.answered)");
  const chosen = waiting.find((one) => one.dataset.note === sideChat.target);
  return chosen || waiting[waiting.length - 1] || null;
}

/* The quick replies drawn for it - none when nothing waits. */
function sideQuickDraw() {
  const quick = $("#side-quick");
  if (!quick) return;
  // NO QUICK REPLIES NOW (the user, 2026-11-16: "现在notification 不用快速回复了"): what the agent tells is said; the
  // user answers it in the chat, if at all.
  quick.hidden = true;
  quick.innerHTML = "";
  if (quick) return;
  const target = sideTarget();
  sideInLogs(".side-note.targeted").forEach((one) => one.classList.remove("targeted"));
  const row = target ? notesRow(target.dataset.note) : null;
  if (!row) { quick.hidden = true; quick.innerHTML = ""; return; }
  target.classList.add("targeted");
  quick.innerHTML = sideQuickHtml(row);
  quick.hidden = !quick.innerHTML;
}

/* A quick reply given: said in the chat in the user's words - the button's - and done. */
function sideQuickAnswer(id, key) {
  const row = notesRow(id);
  const action = row && (row.actions || []).find((one) => one.key === key);
  if (!action) return;
  sideChat.used = true;
  sideSay("you", String(action.label || ""));
  if (sideChat.target === id) sideChat.target = "";
  notesAnswer(row.id, action);
}

/* Replying to one that waits: the chat's box says to which; what is sent goes to it, not to the chat. */
function sideReplyTo(id) {
  const row = notesRow(id);
  const action = row && (row.actions || []).find((one) => one.writes);
  const chip = $("#side-replying");
  sideChat.replyTo = action ? { id, action } : null;
  if (chip) {
    chip.hidden = !action;
    const title = chip.querySelector(".side-replying-title");
    if (title) title.textContent = action ? String(row.title || "") : "";
  }
  if (action) $("#side-input")?.focus();
}

/* Whether the panel is pinned - asked when it is drawn; `pinned` given, made so. */
async function sidePinned(pinned) {
  let said = null;
  try { said = await api.post("/api/notifications/panel_pin", pinned === undefined ? {} : { pinned }); }
  catch (_err) { said = null; }
  const pin = $("#side-pin");
  if (pin && said) pin.setAttribute("aria-pressed", String(Boolean(said.pinned)));
}

/* THE WHOLE SCREEN, OR BACK (the user, 2026-11-20: "加一个全屏图标，是可以让整个sidebar最大化，再点一下恢复"): asked when it
   is drawn - shown only where the desktop can - and `full` given, made so. Never kept as where it is attached. */
async function sideFull(full) {
  let said = null;
  // A drawer out at the panel's left shut first (2026-11-24): the whole screen is the chat's, and back it is as narrow.
  if (full !== undefined && typeof sideLeftOn === "function" && (sideLeftOn() || sideApart.on)) await sideHideView();
  try { said = await api.post("/api/notifications/panel_full", full === undefined ? {} : { full }); }
  catch (_err) { said = null; }
  const button = $("#side-full");
  if (!button || !said) return;
  button.hidden = !said.can;
  const on = Boolean(said.full);
  button.setAttribute("aria-pressed", String(on));
  const words = on ? "Restore" : "Full screen";
  button.title = words;
  button.setAttribute("aria-label", words);
}

/* A line put in the chat by when it was said: before the first that was said after it. */
function sideInsert(line, at) {
  const log = sideLogFor(line);                    // a notification's line in the pull-down's own log
  if (!log) return;
  line.dataset.at = String(at || new Date().toISOString());
  // DRAWN AGAIN WHERE IT WAS LET GO OF (sideRedraw, 2026-11-24): just before its placeholder - never moved by its time.
  if (sideChat.redrawAt && sideChat.redrawAt.parentNode === log) { log.insertBefore(line, sideChat.redrawAt); return; }
  const when = Date.parse(line.dataset.at) || Date.now();
  const after = [...log.children].find((one) => (Date.parse(one.dataset.at || "") || 0) > when);
  if (after) log.insertBefore(line, after); else log.appendChild(line);
}

/* Answered - here, beside the avatar or in the report: it stays, as said. */
function sideNoteAnswered(node) {
  node.classList.add("answered");                 // told: it stays in the chat, as said
  node.classList.remove("targeted");
}

/* A work's file linked in the chat (linkify), opened in its own program - one that would run as a program is shown in its
   folder instead (api/routes.py /api/work/reveal). */
document.addEventListener("click", async (event) => {
  const at = event.target.closest && event.target.closest("[data-file-run]");
  if (!at) return;
  event.preventDefault();
  try { await api.post("/api/work/reveal", { run: at.dataset.fileRun, path: at.dataset.filePath, open: true }); }
  catch (err) { toast(err.message, "error"); }
});
/* Links in what was said: a bare address, or [words](address) shown as its words (the report's events, the user,
   2026-11-17: "这个需要加link, 跳到panel里的细节"). */
function linkify(html) {
  // A WORK'S INSTRUCTIONS PANEL, LINKED BY THE CHAT (agent/things/works.py; the user, 2026-11-27: "把这个open instruction
  // 的链接放在外面"): the Work panel's own button - its press handled where every one of them is (data-side-deliver).
  html = html.replace(/\[([^\]\n]+)\]\(agent:\/\/instructions\/(run_[0-9a-f]{6,40})\/(\d{1,3})\)/g,
    (_whole, words, run, n) => `<button type="button" class="side-delivered-open side-instructions-link" data-side-deliver="${run}" data-n="${n}">${words}</button>`);
  // A WORK'S FILE, LINKED BY THE CHAT (agent/core/agent_core.py rule 5; the user, 2026-11-29: "这种文本什么的，都要用超链接
  // 显示"): opened with a click (/api/work/reveal - only a file of that run's folders).
  html = html.replace(/\[([^\]\n]+)\]\(agent:\/\/file\/(run_[0-9a-f]{6,40})\/([^)\n<]+)\)/g, (_whole, words, run, path) => {
    let plain = path;
    try { plain = decodeURIComponent(path); } catch (_err) { plain = path; }
    return `<button type="button" class="side-file-link" data-file-run="${run}" data-file-path="${escapeHtml(plain)}" title="${escapeHtml(plain)}">${words}</button>`;
  });
  html = html.replace(/\[([^\]\n]+)\]\((https?:\/\/[^\s)<]+)\)|https?:\/\/[^\s<]+/g, (whole, words, address) => {
    const url = address || whole;
    return `<a href="${url}" target="_blank" rel="noopener noreferrer">${words || url}</a>`;
  });
  // A PLACE OF THE APP NAMED - "Settings > General > Models" - opened with a press (goto.js; the user, 2026-12-03).
  html = sideLinkBare(html);
  return typeof gotoLinkify === "function" ? gotoLinkify(html) : html;
}
/* A FOLDER OR FILE ON THIS COMPUTER, PRESSED TO OPEN (the user, 2026-11-30: "为什么这个地方有地址，但是不是超链接"): a whole
   path in the words (C:\..., /Users/..., /home/...) - never inside a link or a button already made - opened as a
   work's file is (/api/work/reveal: only that run's own folders and those it was granted; a program shown, never run). */
/* IN THE CHAT TOO, ITS RUN NOT KNOWN (the user, 2026-12-02: "agent_work\..." in backticks could not be pressed - "这个要改"):
   a path from the works' folder ("agent_work\..." / "agent_work/..."), and one in backticks or a code span taken whole,
   spaces and brackets and all; with no run the server finds it in the works' own folder (/api/work/reveal). */
const SIDE_LOCAL_PATH = /`((?:(?:[A-Za-z]:\\|\/Users\/|\/home\/)|agent_work[\\/])[^`<>|*?\n]+)`|(^|[\s(（"'`:：])((?:(?:[A-Za-z]:\\|\/Users\/|\/home\/)|agent_work[\\/])[^\s<>"'`|*?（）。，；、]+)/g;
const SIDE_CODE_PATH = /^\s*((?:(?:[A-Za-z]:\\|\/Users\/|\/home\/)|agent_work[\\/])[^<>|*?\n]+?)\s*$/;
function sideLinkPaths(html, run = "") {
  let inside = 0, code = false;
  const button = (path) => `<button type="button" class="side-file-link" data-file-run="${escapeHtml(String(run || ""))}" data-file-path="${
    path}" title="${path}">${path}</button>`;
  return html.split(/(<[^>]+>)/).map((part) => {
    if (part.startsWith("<")) {
      if (/^<(a|button|pre)\b/i.test(part)) inside += 1;
      else if (/^<\/(a|button|pre)>/i.test(part)) inside = Math.max(0, inside - 1);
      code = /^<code\b/i.test(part);
      return part;
    }
    if (inside) return part;
    const whole = code && part.match(SIDE_CODE_PATH);
    if (whole) return part.replace(whole[1], button(whole[1]));
    return part.replace(SIDE_LOCAL_PATH, (_whole, quoted, before, path) => {
      if (quoted) return button(quoted.trim());
      const kept = path.replace(/[.,;:!?)\]，。；：]+$/, "");
      return `${before}${button(kept)}${path.slice(kept.length)}`;
    });
  }).join("");
}
/* AN ADDRESS WITHOUT ITS https:// (the user, 2026-11-29: "chrome.google.com/webstore/devconsole" - "这种能不能用超链接呀"):
   a host ending in a common domain, with or without its path, linked as https - in the words alone, never inside a link or
   a button already made, never a mail address nor a file's name (app.py, Safari.app). */
const SIDE_BARE_ADDRESS = /(^|[^@\w./:-])((?:www\.)?[a-z0-9][a-z0-9-]*(?:\.[a-z0-9-]+)*\.(?:com|org|net|io|dev|gov|edu|co|cn|me|info|ai|uk|de|jp)(?:\/[^\s<>"'()（）\[\]，。、；]*)?)(?![\w@-])/gi;
function sideLinkBare(html) {
  let inside = 0;
  return html.split(/(<[^>]+>)/).map((part) => {
    if (part.startsWith("<")) {
      if (/^<(a|button)\b/i.test(part)) inside += 1;
      else if (/^<\/(a|button)>/i.test(part)) inside = Math.max(0, inside - 1);
      return part;
    }
    if (inside) return part;
    return part.replace(SIDE_BARE_ADDRESS, (_whole, before, address) => {
      const kept = address.replace(/[.,;:!?]+$/, "");
      return `${before}<a href="https://${kept}" target="_blank" rel="noopener noreferrer">${kept}</a>${address.slice(kept.length)}`;
    });
  }).join("");
}

/* THE SIDE PANEL, ONE CHAT (the user, 2026-11-16): its head drawn once - with the button that puts it away, off
   the screen ("notification要有collapse按键，点击之后会collapse到屏幕外") - and each waiting one a message of the
   agent's, put in among what was said by when it came; drawn again only when it changed, and never while its
   reply is being written. One no longer waiting stays, answered. */
function renderNotes(force = false) {
  const page = $("#notes-page");
  if (!page || !SIDE_LOG) return;
  if (!page.querySelector(".notes-scroll")) {
    // ITS PIN (the user, 2026-11-16: "只有user主动选择固定在右边，才是缩放的view"): pressed, the right of the screen is
    // the panel's and the other windows stand beside it; not, it opens over them.
    page.innerHTML = `<header class="notes-head side-head">
        <div><h2 class="notes-heading">${escapeHtml("Your agent")}</h2><span class="muted" id="side-count"></span></div>
        <div class="side-head-buttons">
          <button type="button" class="side-collapse side-private-mode" id="side-private-mode" aria-pressed="false"
            aria-label="${escapeHtml("Private mode - only titles and addresses are kept")}"
            title="${escapeHtml("Private mode - only titles and addresses are kept")}"><span class="side-private-p"
            aria-hidden="true">P</span></button>
          <button type="button" class="side-collapse" id="side-play-open" aria-pressed="false"
            aria-label="${escapeHtml("Play - your world")}" title="${escapeHtml("Play - your world")}"><svg viewBox="0 0 24 24"
            width="18" height="18" aria-hidden="true"><path d="M7 7h10a5 5 0 0 1 0 10c-1.6 0-2.4-1-3.3-2h-3.4c-.9 1-1.7 2-3.3 2a5 5 0 0 1 0-10z"
            fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M7.5 10.5v3M6 12h3" stroke="currentColor"
            stroke-width="1.8" stroke-linecap="round"/><circle cx="15.5" cy="11" r="1.1" fill="currentColor"/><circle cx="17.5" cy="13.2"
            r="1.1" fill="currentColor"/></svg></button>
          <button type="button" class="side-collapse" id="side-search-open" aria-pressed="false"
            aria-label="${escapeHtml("Search")}" title="${escapeHtml("Search")}"><svg viewBox="0 0 24 24" width="18"
            height="18" aria-hidden="true"><circle cx="11" cy="11" r="6.5" fill="none" stroke="currentColor"
            stroke-width="1.8"/><path d="M16 16l5 5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg></button>
          <button type="button" class="side-collapse" id="side-full" aria-pressed="false" hidden
            aria-label="${escapeHtml("Full screen")}" title="${escapeHtml("Full screen")}"><svg viewBox="0 0 24 24"
            width="18" height="18" aria-hidden="true"><path class="side-full-out" d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"
            fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/><path
            class="side-full-in" d="M9 4v5H4M20 9h-5V4M15 20v-5h5M4 15h5v5" fill="none" stroke="currentColor"
            stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg></button>
          <button type="button" class="side-collapse side-pin" id="side-pin" aria-pressed="false"
            aria-label="${escapeHtml("Pin to the right")}" title="${escapeHtml("Pin to the right")}"><svg viewBox="0 0 24 24"
            width="18" height="18" aria-hidden="true"><path d="M14 3l7 7-3 1-4 4 1 5-2 1-4-4-5 5-1-1 5-5-4-4 1-2 5 1 4-4z"
            fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg></button>
        </div>
      </header>
      <div class="side-search" id="side-search" hidden>
        <input type="search" id="side-search-input" autocomplete="off"
          placeholder="${escapeHtml("Search the chat and notifications")}" aria-label="${escapeHtml("Search the chat and notifications")}">
        <div class="side-search-hits" id="side-search-hits"></div>
      </div>
      <div class="side-notes-slot" id="side-notes-slot"><div class="side-notes-drop" id="side-notes-drop">
        <div class="side-notes-body" id="side-notes-body" hidden></div>
        <div class="side-notes-bar">
          <button type="button" class="side-notes-handle" id="side-notes-handle" aria-expanded="false" aria-controls="side-notes-body"
            title="${escapeHtml(sideWords("Show notifications"))}"><svg class="side-notes-arrow" viewBox="0 0 24 24" width="16" height="16"
            aria-hidden="true"><path d="M6 9l6 6 6-6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"
            stroke-linejoin="round"/></svg><span>${escapeHtml(sideWords("Notifications"))}</span><span class="side-notes-new"
            id="side-notes-new" hidden></span></button>
          <button type="button" class="side-notes-auto" id="side-notes-auto" aria-pressed="true"><svg viewBox="0 0 24 24"
            width="15" height="15" aria-hidden="true"><circle cx="12" cy="13" r="7.5" fill="none" stroke="currentColor"
            stroke-width="1.8"/><path d="M12 9v4l2.6 1.8M9.5 2.8h5" fill="none" stroke="currentColor" stroke-width="1.8"
            stroke-linecap="round" stroke-linejoin="round"/><path class="side-notes-auto-off" d="M4 4l16 16" stroke="currentColor"
            stroke-width="1.8" stroke-linecap="round"/></svg></button>
        </div>
        <div class="side-notes-grip" id="side-notes-grip" role="separator" aria-orientation="horizontal"
          title="${escapeHtml(sideWords("Drag to change how far they come down; a double click puts it back"))}"></div>
      </div></div>
      <div class="notes-scroll"></div>`;
    page.querySelector(".notes-scroll").appendChild(SIDE_LOG);
    // THOSE WAITING THEIR TURN, AT THE CHAT'S END (sideQueueDraw): under its last line, scrolled with it.
    if ($("#side-queue")) page.querySelector(".notes-scroll").appendChild($("#side-queue"));
    if (SIDE_NOTES_LOG) $("#side-notes-body").appendChild(SIDE_NOTES_LOG);
    sideNotesDropStart();
    const scroller = page.querySelector(".notes-scroll");
    scroller.addEventListener("scroll", () => {
      if (scroller.scrollTop < 80) sideLoadEarlier();
      sideFarSoon();                                 // what is far above let go of, what comes near drawn again
    }, { passive: true });
    // The cards beside what they ask, again as the chat or the panel changes size.
    window.addEventListener("resize", sideLayoutAskedSoon);
    if (typeof ResizeObserver !== "undefined") new ResizeObserver(sideLayoutAskedSoon).observe(SIDE_LOG);
    $("#side-search-open").onclick = () => sideSearchOpen($("#side-search").hidden);
    // PRIVATE MODE ON OR OFF, HERE (sidePrivate; the user, 2026-11-23: "要有一个P按钮").
    $("#side-private-mode").onclick = () => sidePrivateToggle();
    // THE PLAY VIEW (play.js): the agent's world of the user's days - a view of its own, over the chat.
    $("#side-play-open").onclick = () => { if (typeof playToggle === "function") playToggle(); };
    $("#side-full").onclick = () => sideFull($("#side-full").getAttribute("aria-pressed") !== "true");
    sideFull();
    $("#side-search-input").addEventListener("input", sideSearchTyped);
    $("#side-search-input").addEventListener("keydown", (event) => { if (event.key === "Escape") sideSearchOpen(false); });
    // CTRL+F (⌘F) OPENS THE SEARCH (the user, 2026-12-08: "side panel 也是ctrl + F 弹出搜索框") - in the drawer's own
    // window, the Work list's search when it shows (sideWorkSearchHtml); open already, its words chosen to type over.
    document.addEventListener("keydown", (event) => {
      if (!(event.ctrlKey || event.metaKey) || event.altKey || event.shiftKey) return;
      if (String(event.key || "").toLowerCase() !== "f") return;
      const work = document.querySelector(".side-work-search input");
      const box = SIDE_DRAWER_PAGE ? (work && work.getClientRects().length ? work : null) : $("#side-search-input");
      if (!box) return;
      event.preventDefault();
      // PRESSED AGAIN, IT SHUTS (the user, 2026-12-08: "ctrl + F 打开搜索框，再一次要关闭"); the Work list's box, always
      // there, is let go of.
      if (!SIDE_DRAWER_PAGE && !$("#side-search").hidden) { sideSearchOpen(false); return; }
      if (SIDE_DRAWER_PAGE && document.activeElement === box) { box.blur(); return; }
      if (!SIDE_DRAWER_PAGE) sideSearchOpen(true);
      box.focus();
      box.select();
    }, true);
    $("#side-search-hits").addEventListener("click", (event) => {
      const hit = event.target.closest("[data-hit]");
      if (hit && hit.dataset.hitView === "notes") sideJumpToNote(hit.dataset.hit);
      else if (hit) sideJumpTo(hit.dataset.hit);
    });
    sidePinned();
  }
  const rows = notesState.sections.flatMap((part) => (part.rows || []).map((row) => ({ row, kind: part.name,
    ink: ["notifications", "summaries", "recommendations", "headsup"].includes(part.kind) ? part.kind : "notifications" })));
  const count = $("#side-count");
  if (count) count.textContent = "";
  const here = new Set(rows.map((one) => one.row.id));
  const notesLog = SIDE_NOTES_LOG || SIDE_LOG;
  notesLog.querySelectorAll(".side-note:not(.answered)").forEach((node) => {
    if (!here.has(node.dataset.note)) sideNoteAnswered(node);
  });
  let added = false;
  rows.forEach(({ row, kind, ink }) => {
    const drawn = JSON.stringify([row, kind, ink]);
    const node = [...notesLog.querySelectorAll(".side-note")].find((one) => one.dataset.note === row.id);
    if (node && !force && node.dataset.drawn === drawn) return;
    if (node && node.querySelector(".notes-reply textarea:focus")) return;     // a reply being written
    const line = document.createElement("div");
    line.className = `side-msg agent side-note ink-${ink}`;       // its kind's colour, as beside the avatar
    line.dataset.note = row.id;
    line.dataset.time = notesAt(row.at);        // under it, as every other message's
    line.dataset.who = "agent";
    line.dataset.drawn = drawn;
    line.innerHTML = notesCard(row, kind);
    sideFoldHead(line, row);
    // ADD TO COLLECTION, ON EVERY ONE (agent/collection.py; the user, 2026-11-22): its words as it was told.
    sideCollectAdd(line, { id: row.id, title: row.title, detail: row.said || row.detail || "", url: row.url });
    line._reactions = [...(row.reactions || [])];
    line._bad = Boolean(row.bad);
    line._good = Boolean(row.good);
    if (node) { line.dataset.at = node.dataset.at; node.replaceWith(line); }
    else {
      sideInsert(line, row.at);
      added = true;
      if (sideNotesDrawn) sideTypeOut(line);        // come now, of itself: said as if spoken
    }
  });
  // Something new: followed to the end only when the user is at it already - never pulled away from what they read.
  if (added && sideNotesNearEnd()) sideNotesToEnd();
  sideNotesDrawn = true;
  sideQuickDraw();
  sideSeen(rows.map((one) => one.row.id));
}

/* READ ONLY ONCE THE USER HAS SEEN IT (the user, 2026-11-16: "只有你真的点过、看过侧边栏才算已读"): shown here, it waits
   until they press, type or scroll in the panel, or open it themselves - not when a notification slid it out while
   they were away. Waiting, a dot on its tab says so. No answer to learn from. */
const sideSeenSent = new Set();
const sidePending = new Set();
let sideLookedAt = 0;
/* Whether the notes were drawn once: those there when the panel opened are not said again as if spoken. */
let sideNotesDrawn = false;
function sideSeen(ids) {
  ids.filter((id) => !sideSeenSent.has(id)).forEach((id) => sidePending.add(id));
  [...sidePending].forEach((id) => { if (!ids.includes(id)) sidePending.delete(id); });   // read elsewhere
  if (Date.now() - sideLookedAt < 60000 && !document.hidden) sideSeenFlush();
  sideUnreadDraw();
}
function sideLooked() {
  sideLookedAt = Date.now();
  sideSeenFlush();
}
function sideSeenFlush() {
  const fresh = [...sidePending].filter((id) => !sideSeenSent.has(id));
  sidePending.clear();
  sideUnreadDraw();
  if (!fresh.length) return;
  fresh.forEach((id) => sideSeenSent.add(id));
  api.post("/api/notifications/seen", { ids: fresh }).catch(() => fresh.forEach((id) => {
    sideSeenSent.delete(id);
    sidePending.add(id);
  }));
}
function sideUnreadDraw() {
  $("#notes-close")?.classList.toggle("has-unread", sidePending.size > 0);
}

async function loadNotes(force = false) {
  let said;
  try { said = await api.get("/api/notifications/waiting_list"); }
  catch (_err) { return; }
  notesState.sections = said.sections || [];
  notesState.private = Boolean(said.private);
  const here = new Set(notesState.sections.flatMap((part) => (part.rows || []).map((row) => row.id)));
  notesState.leaving.forEach((id) => { if (!here.has(id)) notesState.leaving.delete(id); });
  renderNotes(force);
  sidePrivate(notesState.private);
  // THE LAST ONE ANSWERED, IT GOES (the user, 2026-11-13: "waiting notification没有内容了之后不会自动关闭了") -
  // opened with nothing in it, it stays.
  // ITS LAST ONE GONE, HOWEVER IT WENT (the user, 2026-11-13: "这个好像消息结束了没有自动关闭窗口" - one answered
  // beside the avatar or in the report left it open, empty): opened empty, it stays.
  // NOT PUT AWAY WHEN ITS LIST EMPTIES ANY MORE (2026-11-16): it is the chat - what is told is read once seen. Opened
  // by a notification alone and never touched, the desktop puts it away (desktop.py `_put_away_untouched`).
}

/* PUT AWAY, NOT CLOSED: slid out to the edge by the desktop and kept, to slide back in at once next
   time; where it cannot be, closed. */
async function closeNotes() {
  notesState.open.clear();
  let said = null;
  try { said = await api.post("/api/notifications/panel_hide", {}); } catch (_err) { said = null; }
  if (!said || !said.hidden) window.close();
}

function notesRow(id) {
  for (const part of notesState.sections) {
    const row = (part.rows || []).find((one) => one.id === id);
    if (row) return row;
  }
  return null;
}

async function notesAnswer(id, action, extra = {}) {
  notesState.leaving.add(id);                     // folded away on the press; back if it failed
  renderNotes(true);
  try {
    await api.post(action.path, Object.assign({}, action.body || {}, extra));
    notesState.answered = true;
    setTimeout(() => loadNotes(true), 260);
  } catch (err) {
    notesState.leaving.delete(id);
    toast(err.message, "error");
    renderNotes(true);
  }
}

/* -- THE CHAT IN THE SIDE PANEL (the user, 2026-11-16: "用户可以和agent chat"): under what waits, what is said,
   and a box at the bottom - the quick reply at once, the full agent's when it comes, told down the line
   (no asking every 300 ms). Its own conversation, carried on when the panel opens again. -- */
const SIDE_LOG = document.getElementById("side-chat-log");
/* THE NOTIFICATIONS, PULLED DOWN (the user, 2026-12-06: "你把notification和instruction panel取消，就留一个chat。然后是这样，
   notification作为sidepanel上一个下拉框，就是有一个上面向下的箭头，拉下来之后会占据一大步的display位置，可以收起来，然后也有
   自动展开功能（可以关掉）"): their cards and what was said of them in a log of their own, in the part under the panel's
   head - its own scroller; the chat below it. Answered in the chat: no box of their own. */
const SIDE_NOTES_LOG = document.getElementById("side-notes-log");
function sideLogs() { return [SIDE_LOG, SIDE_NOTES_LOG].filter(Boolean); }
function sideLogFor(line) { return SIDE_NOTES_LOG && sideViewOfLine(line) === "notes" ? SIDE_NOTES_LOG : SIDE_LOG; }
function sideInLogs(selector) { return sideLogs().flatMap((log) => [...log.querySelectorAll(selector)]); }

/* WHO SAID IT, AT A GLANCE (the user, 2026-11-17: "你现在的display 方式不能明确区分哪些是agent哪些是我说的"): the user's
   words in a filled bubble on the right; the agent's on the left, each run of them under its face and its name. */
const sideAgent = { name: "" };
function sideMarkSpeakers() {
  sideLogs().forEach(sideMarkSpeakersIn);
}
function sideMarkSpeakersIn(log) {
  let last = "";
  [...log.children].forEach((one) => {
    if (!one.classList.contains("side-msg")) return;
    const who = one.dataset.who === "you" || one.classList.contains("you") ? "you" : "agent";
    if (who === "agent" && last !== "agent") {
      one.dataset.starts = "1";
      one.dataset.name = sideAgent.name || "Agent";
    } else delete one.dataset.starts;
    last = who;
  });
}
async function sideAgentFace() {
  try {
    const said = await api.get("/api/avatar/icon?size=40");
    sideAgent.name = String(said.name || "");
    if (said.png) document.documentElement.style.setProperty("--side-agent-face", `url("${said.png}")`);
  } catch (_err) { /* its name alone */ }
  sideMarkSpeakers();
}
if (SIDE_LOG) {
  // THE NOTIFICATIONS' OWN LOG (the pull-down) the same: its cards' buttons, faces and names as the chat's.
  sideLogs().forEach((log) => new MutationObserver(() => sideMarkSpeakers()).observe(log, { childList: true }));
  sideLogs().forEach((log) => log.addEventListener("click", (event) => {
    const reply = event.target.closest && event.target.closest(".side-quick-reply");
    if (reply) {
      event.stopPropagation();
      // THE CHAT'S OWN ANSWER: ITS QUICK REPLY SAID IN THE CHAT (the user, 2026-11-23: "chat里的quick response, 是直接在
      // chat里的") - shown as rows, one a line (styles.css), apart from a card's or a thread's small ones, said in it.
      const own = reply.closest(".side-msg");
      if (own && !own.classList.contains("side-note") && !own.classList.contains("side-thread-msg")
          && !reply.closest(".side-thread, .side-report-thread") && typeof sideSend === "function") {
        sideSend(reply.dataset.reply || reply.textContent || "");
        return;
      }
      // In a report thing's own thread (the user, 2026-11-23: "我chat之后你给我的消息自动回复按钮不能点" - said in the
      // card's thread at its foot, out of sight): said about that thing, under it.
      const itsThread = reply.closest(".side-report-thread");
      const answers = itsThread && itsThread.previousElementSibling;
      if (answers && answers.classList.contains("side-report-answers")) {
        sideReportSay(answers, reply.dataset.reply || reply.textContent || "");
        return;
      }
      // In a card's conversation: said to the card's conversation, not to one answer in it.
      const line = (reply.closest(".side-thread") && reply.closest(".side-thread").closest(".side-msg"))
        || reply.closest(".side-msg:not(.side-thread-msg)") || reply.closest(".side-msg");
      if (line) sideReplyOnly(line, reply.dataset.reply || reply.textContent || "");
      return;
    }
    const opener = event.target.closest && event.target.closest(".side-reply-open");
    if (opener) {
      event.stopPropagation();
      const line = opener.closest(".side-msg");
      if (line) sideReplyBox(line);
      return;
    }
    if (event.target.closest && event.target.closest(".side-reply-box")) { event.stopPropagation(); return; }
    const good = event.target.closest && event.target.closest(".side-good");
    if (good) {
      event.stopPropagation();
      const line = good.closest(".side-msg");
      if (line) sideGood(line, good.getAttribute("aria-pressed") !== "true");
      return;
    }
    const bad = event.target.closest && event.target.closest(".side-bad");
    if (bad) {
      event.stopPropagation();
      const line = bad.closest(".side-msg");
      if (line) sideBad(line, bad.getAttribute("aria-pressed") !== "true");
      return;
    }
    const add = event.target.closest && event.target.closest(".side-react-add");
    const chip = event.target.closest && event.target.closest(".side-react-chip");
    if (add) { event.stopPropagation(); sideReactPick(add); return; }
    if (chip) {
      event.stopPropagation();
      const line = chip.closest(".side-msg");
      if (line) sideReact(line, chip.dataset.react, false);
      return;
    }
    const mark = event.target.closest && event.target.closest(".side-extra");
    if (!mark) return;
    event.stopPropagation();                      // a mark, not the message it is under
    sideExtraPressed(mark);
  }));
  document.addEventListener("click", (event) => {
    if (!event.target.closest || !event.target.closest(".side-react-pick, .side-react-add")) {
      document.querySelector(".side-react-pick")?.remove();
    }
  });
  sideAgentFace();
}
const SIDE_KEPT = "side.conversation";
const SIDE_SHOWN = 30;
const sideChat = { id: "", used: false, sending: 0, turns: new Map(), target: "", replyTo: null, about: null,
  oldest: "", earlier: false, loadingEarlier: false,
  // A message being drawn again in its placeholder's place (sideRedraw).
  redrawAt: null,
  // The turns this page began, and those told while a message was being sent (sideSend looks at them after).
  own: new Set(), later: new Set(),
  // Sent while what is above them is not answered yet, each by its key (sideQueueDraw); every line's picture by its key.
  queue: new Map(), byKey: new Map() };

/* WHERE THE KEYS GO WHEN THE PANEL COMES IN: the chat's box - or, while the Play view is open, the world (the user,
   2026-11-18: "还是刚刚的问题，一开始不能移动" - the panel slid in gave its box the keys over the open world, and the arrows
   moved its caret, not the walker). */
function sideKeysHome() {
  if (typeof sideAskFocus === "function" && sideAskFocus()) return;   // the agent's question waits: its keys first
  const world = typeof play !== "undefined" && play.on && play.canvas ? play.canvas : null;
  (world || $("#side-input"))?.focus({ preventScroll: true });
}

function sideKept() { try { return localStorage.getItem(SIDE_KEPT) || ""; } catch (_err) { return ""; } }
function sideKeep(id) { try { localStorage.setItem(SIDE_KEPT, id); } catch (_err) { /* kept for this time only */ } }

function sideNearEnd() {
  const scroll = document.querySelector("#notes-page .notes-scroll");
  return !scroll || scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 160;
}
function sideToEnd() {
  const scroll = document.querySelector("#notes-page .notes-scroll");
  // TAKEN TO ITS END FROM FAR UP, WHO DID IT - in a Debugger build's trail only (the user, 2026-12-04: "unread 变成read
  // 之后会重新刷新到底部" - the whole chat, the moment the blue goes, while reading old messages; not found by reading).
  if (scroll && SIDE_TRAIL_ON === true && scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight > 300) {
    sideTrail(`chat taken to its end from ${Math.round(scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight)} px up`,
      { readAgo: SIDE_READ.lastAt ? Date.now() - SIDE_READ.lastAt : null });
  }
  sideFoldRoom(0);                                 // the room a fold left (sideFoldKept): the end is the chat's own
  if (scroll) scroll.scrollTop = scroll.scrollHeight;
  sideChat.atEnd = true;
  sideStickToEnd();
}
/* A FOLD CLOSED STAYS UNDER THE POINTER (the user, 2026-12-04: "我点recommended for you, 不是collapose content, 而是直接拉到
   了chat view的最底下"): a part folded near the chat's end left less below it than the view holds, and the browser
   pulled the view down to the end - what was pressed gone from under the pointer. Its heading kept where it was pressed,
   blank room left under the chat for it, cut back as the user scrolls up (never pulling the view) and gone at the next
   time the chat is taken to its end. */
const SIDE_FOLD_KEEP = { node: null, top: 0, room: 0 };
function sideFoldRoom(room) {
  SIDE_FOLD_KEEP.room = Math.max(0, Math.round(room));
  if (SIDE_LOG) SIDE_LOG.style.paddingBottom = SIDE_FOLD_KEEP.room ? `${4 + SIDE_FOLD_KEEP.room}px` : "";
}
document.addEventListener("pointerdown", (event) => {
  const head = event.target.closest && event.target.closest("summary, .side-note-head, [data-cal-toggle]");
  const scroll = sideScroller();
  SIDE_FOLD_KEEP.node = head && scroll && scroll.contains(head) ? head : null;
  if (SIDE_FOLD_KEEP.node) SIDE_FOLD_KEEP.top = head.getBoundingClientRect().top;
}, { capture: true, passive: true });
document.addEventListener("click", (event) => {
  // A PART'S HEADING (<summary>): folded here and now, not by the browser - the room under the chat given first, so
  // nothing is pulled; its heading put back where it was pressed in the same moment, before anything is drawn (the
  // user, 2026-12-04, after the first fix: "你能不能固定这个collapose按钮在我电脑上的位置，这样我不会有一个位置突变").
  const summary = event.target.closest && event.target.closest("summary");
  const details = summary && summary.parentElement;
  const scroll = sideScroller();
  const control = event.target.closest && event.target.closest("a, button, input, textarea, select");
  if (summary && details && details.tagName === "DETAILS" && details.querySelector(":scope > summary") === summary
      && scroll && scroll.contains(summary) && !event.defaultPrevented && !control) {
    event.preventDefault();
    SIDE_FOLD_KEEP.node = null;
    // THE BROWSER'S OWN SCROLL ANCHORING OFF FOR IT (seen in the Debugger trail 2026-12-04: "moved 108", the view
    // pulled 288 px up as the part closed): it held what is under the part where it was - the chat's end - and moved
    // the heading pressed. Here the heading is what stays; the end comes up, blank room under it.
    scroll.style.overflowAnchor = "none";
    const top = summary.getBoundingClientRect().top, from = scroll.scrollTop;
    // THE PANEL'S ZOOM (sideZoomTo): what is measured is zoomed, the scroll and the room are not - each divided by it.
    const zoom = typeof sideZoomNow === "function" ? sideZoomNow() : 1;
    if (details.open) sideFoldRoom(SIDE_FOLD_KEEP.room + details.getBoundingClientRect().height / zoom);
    details.open = !details.open;                  // its "toggle" as ever: the fold kept (sideFoldedKeep)
    const moved = summary.getBoundingClientRect().top - top;
    if (Math.abs(moved) >= 1) scroll.scrollTop += moved / zoom;
    sideFoldRoomTrim();
    // NO LONGER AT THE END IF IT OPENED BELOW (the user, 2026-12-04, a work's "Earlier updates" opened at the chat's
    // end: "还是那个会换焦点的问题"): the chat was kept at its end (sideStickToEnd) and pulled what opened up under the
    // pointer - where it stands now said at once, before that is drawn
    sideChat.atEnd = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 48;
    requestAnimationFrame(() => requestAnimationFrame(() => { scroll.style.overflowAnchor = ""; }));
    if (SIDE_TRAIL_ON === true) {
      sideTrail("a part folded in place", { open: details.open, moved: Math.round(moved), from: Math.round(from),
        now: Math.round(scroll.scrollTop), room: SIDE_FOLD_KEEP.room,
        after: Math.round(summary.getBoundingClientRect().top - top) });
    }
    return;
  }
  if (SIDE_FOLD_KEEP.node) requestAnimationFrame(sideFoldKept);
}, true);
function sideFoldKept() {
  const node = SIDE_FOLD_KEEP.node;
  SIDE_FOLD_KEEP.node = null;
  const scroll = sideScroller();
  if (!node || !node.isConnected || !scroll) return;
  const moved = node.getBoundingClientRect().top - SIDE_FOLD_KEEP.top;
  if (Math.abs(moved) < 1) return;
  const want = scroll.scrollTop + moved / (typeof sideZoomNow === "function" ? sideZoomNow() : 1);   // zoomed: as above
  const most = scroll.scrollHeight - scroll.clientHeight;
  if (want > most) sideFoldRoom(SIDE_FOLD_KEEP.room + want - most);
  scroll.scrollTop = want;
}
function sideFoldRoomTrim() {
  const scroll = sideScroller();
  if (!SIDE_FOLD_KEEP.room || !scroll) return;
  const below = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight;   // out of view under it: let go
  if (below > 0) sideFoldRoom(SIDE_FOLD_KEEP.room - below);
}
/* KEPT AT THE END WHILE IT IS READ THERE (the user, 2026-11-18: "你这个现在chat没有拉到很底下，刚刚那个looking into it都没有
   显示出来"): what grows after the chat was taken to its end - a reply written into its line, its time and its
   buttons, a picture come in, a line under it - keeps it at its end; scrolled up by the user, it is left where it is
   read. */
function sideStickToEnd() {
  const scroll = document.querySelector("#notes-page .notes-scroll");
  if (!scroll || !SIDE_LOG || sideChat.sticking || typeof ResizeObserver === "undefined") return;
  sideChat.sticking = true;
  scroll.addEventListener("scroll", () => {
    sideFoldRoomTrim();
    sideChat.atEnd = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 48;
  }, { passive: true });
  const keep = new ResizeObserver(() => {
    if (sideChat.atEnd) scroll.scrollTop = scroll.scrollHeight;
  });
  keep.observe(SIDE_LOG);
  keep.observe(scroll);                            // the chat's own box grown or shrunk (its input dragged taller)
}

/* QUICK REPLIES AND A REPLY TO THIS ONE ONLY (the user, 2026-11-20: "agent的每个话都自带几个快速回复选项（我也可以点）和chat
   bar, 可以不带context的给agent回复（就只针对这个信息）也没有图片input什么的"): the replies its answer ended with as buttons,
   and a box under it - what is sent from either goes to this message alone (/api/chat/reply_only), answered under it. */
function sideRepliesOf(words) {
  const text = String(words || "");
  const found = text.match(/\n?[ \t]*(?:quick replies|快速回复)[ \t]*[:：][ \t]*([^\n]+)[ \t]*$/i);
  if (!found) return { words: text, replies: [] };
  const replies = found[1].split(/[|｜]/).map((one) => one.trim()).filter(Boolean).slice(0, 4);
  return { words: text.slice(0, found.index).trimEnd(), replies };
}
function sideReplyHtml(replies, inline = false, bare = false) {
  // A CARD'S BOX SHOWN AT ONCE, NO ARROW TO PRESS FIRST (the user, 2026-11-22: "为什么要点一下箭头，你那个chat框直接弹出不行吗").
  // NO ARROW (the user, 2026-11-23: "你这个小箭头是什么意思，不需要这个"): a card's box and a thread's are there already;
  // the chat's own answers are answered in the chat.
  const opener = "";
  const box = inline ? `<form class="side-reply-box" data-inline="1"><input type="text" class="side-reply-input"
      placeholder="${escapeHtml("Reply to this message only")}"><button type="submit" class="small">${escapeHtml("Send")}</button></form>` : "";
  return `<div class="side-reply-only">${(replies || []).map((one) => `<button type="button" class="side-quick-reply"
      data-reply="${escapeHtml(one)}">${escapeHtml(one)}</button>`).join("")}${opener}</div>${box}`;
}
/* CHAT ABOUT THIS (the user, 2026-11-28: "所有agent给的消息，除了快速按钮，不给chat bar, 所有需要chat的，有个chat about this
   按钮"): no card has a box of its own; its button puts it in the chat's one box as a reference ("About: its title"), and
   what is said next goes to the main chat with that card beside it (agent/chat_about.py) - which acts on it with its
   tools. `about`: the card's kind and ids; what the page does not give, the card's own line does (its note, its title). */
function sideChatAboutHtml(about, label = "Chat about this") {
  return `<button type="button" class="small secondary side-chat-about" data-chat-about="${escapeHtml(JSON.stringify(about || {}))}">${
    escapeHtml(sideWords(label))}</button>`;
}
function sideChatAbout(about) {
  sideChat.about = about && (about.note || about.id || about.key || about.ref || about.event || about.message) ? about : null;
  if (sideChat.about) sideChat.replyTo = null;
  // TALKED OF IN THE CHAT, WHATEVER IT IS (the user, 2026-12-06: "统一在 Chat 回复"): a notification's card too.
  const chip = $("#side-replying");
  if (chip) {
    chip.hidden = !sideChat.about;
    const label = chip.querySelector("span");
    if (label && sideChat.about) label.textContent = sideWords("About:");
    const title = chip.querySelector(".side-replying-title");
    if (title) title.textContent = sideChat.about ? String(sideChat.about.title || sideWords("this card")).slice(0, 160) : "";
  }
  if (sideChat.about) $("#side-input")?.focus();
}
document.addEventListener("click", (event) => {
  const button = event.target.closest && event.target.closest(".side-chat-about");
  if (!button) return;
  event.preventDefault();
  event.stopPropagation();
  let about = {};
  try { about = JSON.parse(button.dataset.chatAbout || "{}"); } catch (_err) { about = {}; }
  const line = button.closest(".side-msg:not(.side-thread-msg)") || button.closest(".side-msg");
  if (line && ["card", "report_item"].includes(about.kind || "card") && !about.note && line.dataset.note) about.note = line.dataset.note;
  if (!about.kind) about.kind = "card";
  // ONE OF THE CHAT'S OWN ANSWERS (sideAboutAdd): its id and its first line, as the line has them now.
  if (about.kind === "message" && line) {
    about.message = about.message || line.dataset.message || "";
    if (!about.title) {
      about.title = (String(line._said || line.textContent || "").split("\n").map((one) => one.trim()).find(Boolean) || "").slice(0, 160);
    }
  }
  if (!about.title && line) {
    const head = line.querySelector(".side-note-title, .side-context-title, .notes-text");
    about.title = head ? head.textContent.trim().slice(0, 160) : "";
  }
  // IN A DRAWER'S OWN WINDOW, THE PANEL'S CHAT (the user, 2026-12-12: "我可以在主界面问"): told to the side panel's page.
  if (SIDE_DRAWER_PAGE) sideApartSay({ chatAbout: about }); else sideChatAbout(about);
});
/* Over a message said about a card: which card. */
function sideAboutLabel(line, about) {
  if (!line || !about || line.querySelector(":scope > .side-about-label")) return;
  const label = document.createElement("div");
  label.className = "side-about-label";
  label.textContent = `${sideWords("About:")} ${String(about.title || sideWords("this card")).slice(0, 120)}`;
  line.prepend(label);
}
document.addEventListener("submit", (event) => {
  const box = event.target.closest && event.target.closest(".side-reply-box[data-inline]");
  if (!box) return;
  event.preventDefault();
  const input = box.querySelector("input");
  const text = input.value.trim();
  const line = box.closest(".side-msg");
  if (!text || !line) return;
  input.value = "";
  sideReplyOnly(line, text);
});
// `into`: where its thread is shown (one thing of a report: under that thing); `shown`: the words shown as the user's
// when what is sent says more (which thing it is about).
async function sideReplyOnly(line, text, into = null, shown = "") {
  const id = line.dataset.message || line.dataset.id || "";
  const note = line.dataset.note || "";
  if ((!id && !note) || !text) return;
  let thread = into || line.querySelector(":scope > .side-thread");
  if (!thread) { thread = document.createElement("div"); thread.className = "side-thread"; line.appendChild(thread); }
  const mine = document.createElement("div");
  mine.className = "side-msg you chat-message side-thread-msg";
  mine.dataset.who = "you";
  mine.textContent = shown || text;
  const answer = document.createElement("div");
  answer.className = "side-msg agent working side-thread-msg";
  answer.dataset.who = "agent";
  answer.textContent = "Thinking…";
  sideThreadHead(thread, line);
  thread.append(mine, answer);
  sideThreadBox(thread);
  sideThinking(answer);
  let said = null;
  try { said = await api.post("/api/chat/reply_only", { message_id: id, note, message: text }); }
  catch (err) { answer.className = "side-msg agent side-thread-msg"; answer.textContent = String((err && err.message) || "It could not be sent."); return; }
  if (said.answer) {
    sideWrite(answer, said.answer, "quick");
    answer.dataset.message = said.message_id || "";
    if (!said.turn) sideTook(answer, said.took_seconds);
  }
  if (said.turn) {
    const full = said.answer ? (() => { const one = document.createElement("div"); one.dataset.who = "agent";
      one.className = "side-msg agent working side-thread-msg"; one.textContent = "Looking into it…"; thread.appendChild(one); return one; })() : answer;
    if (said.answer) full.dataset.afterQuick = "1";
    sideChat.turns.set(said.turn, full);
    sideChat.own.add(said.turn);
    sideTurn(said.turn);
  }
}
/* A THREAD HEADED BY WHAT IT IS ABOUT (the user, 2026-11-23: "你这个格式写的好点，让我一眼就能看出chat是在哪个statement
   下的"): "About: <the thing>" over a report thing's thread, "About this card: <its title>" over a card's - pressed, the
   thing itself is brought into view; the thread set apart under it (.side-thread, .side-report-thread). */
function sideThreadHead(thread, card) {
  if (!thread || thread.querySelector(":scope > .side-thread-head")) return;
  let words = "", target = null;
  const answers = thread.classList.contains("side-report-thread") ? thread.previousElementSibling : null;
  if (answers && answers.dataset.reportAbout) {
    let about = {};
    try { about = JSON.parse(answers.dataset.reportAbout); } catch (_err) { about = {}; }
    words = `${sideWords("About:")} ${about.title || ""}`;
    target = answers.closest("li");
  } else {
    const named = card && card.querySelector(".side-ov-title, .side-report-title, .notes-text, .side-note-title");
    const title = named ? named.textContent.trim().replace(/\s+/g, " ") : "";
    words = `${sideWords("About this card")}${title ? `: ${title.length > 70 ? `${title.slice(0, 69)}…` : title}` : ""}`;
    target = card;
  }
  const head = document.createElement("button");
  head.type = "button";
  head.className = "side-thread-head";
  head.textContent = `↳ ${words}`;
  head.addEventListener("click", (event) => {
    event.stopPropagation();
    if (target) target.scrollIntoView({ block: "nearest", behavior: "smooth" });
  });
  thread.prepend(head);
}
/* A CARD'S THREAD DRAWN AGAIN (2026-11-23: what was said under a report thing was gone after a reload): read from its
   own conversation (GET /api/conversation), each of the user's words put back where it was said - about a thing of
   the report under that thing (its words as sent say which: sideQuickOrder, sideReportSay), else under the card - and
   each answer after the words it answers. The report's things are laid out a moment after the card: waited for. */
const SIDE_THING_TYPED = /^About this thing of the report \([^)]*\): "([\s\S]+?)" - ([\s\S]*)$/;
const SIDE_THING_PRESSED = /^The user pressed the quick reply "([\s\S]*?)" on this thing of the report \([^)]*\): "([\s\S]+?)"\. Do what/;
const SIDE_CARD_PRESSED = /^The user pressed the quick reply "([\s\S]*?)" on this card\./;
function sideThreadParse(words) {
  let found = words.match(SIDE_THING_PRESSED);
  if (found) return { title: found[2], shown: found[1] };
  found = words.match(SIDE_THING_TYPED);
  if (found) return { title: found[1], shown: found[2] };
  found = words.match(SIDE_CARD_PRESSED);
  if (found) return { title: "", shown: found[1] };
  return { title: "", shown: words };
}
function sideThreadPlace(card, title) {
  if (title) {
    for (const answers of card.querySelectorAll(".side-report-answers")) {
      let about = {};
      try { about = JSON.parse(answers.dataset.reportAbout || "{}"); } catch (_err) { about = {}; }
      const next = answers.nextElementSibling;
      if (about.title === title && next && next.classList.contains("side-report-thread")) return next;
    }
  }
  let thread = card.querySelector(":scope > .side-thread");
  if (!thread) { thread = document.createElement("div"); thread.className = "side-thread"; card.appendChild(thread); }
  return thread;
}
async function sideThreadRestore(card, threadId, tries = 0) {
  if (!card || !threadId || card.dataset.threadRestored) return;
  // The report's things first (sideReportFill): a few looks, then drawn where it can be.
  if (card.querySelector("[data-report-load]") && tries < 12) {
    setTimeout(() => sideThreadRestore(card, threadId, tries + 1), 300);
    return;
  }
  card.dataset.threadRestored = "1";
  let said = null;
  try { said = await api.get(`/api/conversation?id=${encodeURIComponent(threadId)}`); } catch (_err) { return; }
  let where = null;
  for (const message of (said && said.messages) || []) {
    if ((message.metadata || {}).origin === "thread_of") continue;       // the card itself, as the thread began
    const words = String(message.content || "");
    if (message.role === "user") {
      const parsed = sideThreadParse(words);
      where = sideThreadPlace(card, parsed.title);
      sideThreadHead(where, card);
      const mine = document.createElement("div");
      mine.className = "side-msg you chat-message side-thread-msg";
      mine.dataset.who = "you";
      mine.textContent = parsed.shown;
      where.appendChild(mine);
      sideThreadBox(where);
    } else if (message.role === "assistant" && where && words.trim()) {
      const answer = document.createElement("div");
      answer.dataset.who = "agent";
      answer.className = "side-msg agent side-thread-msg";
      where.appendChild(answer);
      sideWrite(answer, words, "", false);
      answer.dataset.message = message.id || "";
    }
  }
}
/* A BOX AT THE FOOT OF EVERY THREAD (the user, 2026-11-23: "这里要时刻支持chat, 我可能说其它话"): right under it,
   always there - what is said in it goes on in that thread (a report thing's about that thing). */
function sideThreadBox(thread) {
  // NO BOX OF ITS OWN (Chat about this, 2026-11-28): the thread is shown as it was; what is said next goes in the chat.
  return;
  // eslint-disable-next-line no-unreachable
  if (!thread || !thread.parentNode) return;
  const next = thread.nextElementSibling;
  if (next && next.classList.contains("side-thread-box")) return;
  const box = document.createElement("form");
  box.className = "side-thread-box";
  box.innerHTML = `<input type="text" class="side-reply-input" placeholder="${escapeHtml("Reply to this message only")}">
    <button type="submit" class="small">${escapeHtml("Send")}</button>`;
  thread.after(box);
}
document.addEventListener("submit", (event) => {
  const box = event.target.closest && event.target.closest(".side-thread-box");
  if (!box) return;
  event.preventDefault();
  const input = box.querySelector("input");
  const said = input.value.trim();
  if (!said) return;
  input.value = "";
  const thread = box.previousElementSibling;
  const answers = thread && thread.classList.contains("side-report-thread") ? thread.previousElementSibling : null;
  if (answers && answers.classList.contains("side-report-answers")) { sideReportSay(answers, said); return; }
  const card = box.closest(".side-msg:not(.side-thread-msg)") || box.closest(".side-msg");
  if (card) sideReplyOnly(card, said);
});
function sideReplyBox(line) {
  if (line.querySelector(":scope > .side-reply-box")) return;
  const box = document.createElement("form");
  box.className = "side-reply-box";
  box.innerHTML = `<input type="text" class="side-reply-input" placeholder="${escapeHtml("Reply to this message only")}">
    <button type="submit" class="small">${escapeHtml("Send")}</button>`;
  box.addEventListener("submit", (event) => {
    event.preventDefault();
    const input = box.querySelector("input");
    const text = input.value.trim();
    if (!text) return;
    input.value = "";
    sideReplyOnly(line, text);
  });
  line.appendChild(box);
  box.querySelector("input").focus();
}

/* One line said: by "you" or the "agent"; its words the user's or the model's - never looked up to be translated
   (.chat-message, i18n.js) - unless it is the panel's own "Thinking…" while it waits. */
function sideWrite(line, words, kind = "", fresh = true) {
  const inThread = line.classList.contains("side-thread-msg") || Boolean(line.closest && line.closest(".side-thread"));
  line.className = `side-msg ${line.dataset.who}${kind ? ` ${kind}` : ""}${kind === "working" ? "" : " chat-message"}${inThread ? " side-thread-msg" : ""}`;
  if (kind === "working") { line.textContent = words; return; }
  // ITS PICTURE, IF IT HAS ONE (side-visual.js): taken out of the words, drawn beside them - at once when the
  // answer is new, on a press of its mark when it is from before.
  const { words: said, view } = line.dataset.who === "agent" && typeof sideViewOf === "function"
    ? sideViewOf(words) : { words, view: null };
  const { words: ruled, rules } = line.dataset.who === "agent" ? sideRulesOf(said) : { words: said, rules: [] };
  // ITS QUICK REPLIES, AS BUTTONS (agent/two_speed.py REPLIES_NOTE; the user, 2026-11-20): taken off its last line.
  const { words: told, replies } = line.dataset.who === "agent" && kind !== "working" ? sideRepliesOf(ruled) : { words: ruled, replies: [] };
  // ITS PATHS PRESSED TO OPEN (the user, 2026-12-02: "这个要改") - a work's file, found by the server without its run.
  line.innerHTML = sideLinkPaths(linkify(escapeHtml(told))) + sideExtras([{ key: "rules", label: "Rules used", html: sideRulesList(rules) }])
    // IN A CARD'S CONVERSATION, NO ARROW UNDER EACH ANSWER (the user, 2026-11-22: "为什么你每次都要我点一下那个箭头才会出来
    // chat"): the card's own box is there already; its quick replies still are.
    + (line.dataset.who === "agent" ? sideReplyHtml(replies, false, Boolean(line.closest(".side-thread")))
       + sideReactHtml(line._reactions || [], line._bad, line._good) : "");
  // ADD TO COLLECTION UNDER EVERY REPLY TOO (agent/collection.py; the user, 2026-11-22): its words as they stand.
  if (line.dataset.who === "agent" && kind !== "failed" && !line.classList.contains("side-note")) {
    line._said = told;
    sideCollectAdd(line);
    sideAboutAdd(line);
  }
  line._view = view;
  // THE AGENT'S PICTURE IN THE CHAT ITSELF (the user, 2026-11-22: "现在模型的图片就直接在chat里输出"): drawn under its words;
  // marks on a picture of the small screen still go there.
  if (view && !["marks", "name"].includes(view.kind) && typeof sideDraw === "function") {
    const box = document.createElement("div");
    box.className = "side-msg-viz";
    line.appendChild(box);
    requestAnimationFrame(() => { if (!sideDraw(box, view)) box.remove(); });
  } else if (view) {
    // Beside the line, not in it: its word is the panel's, translated (the line's are not).
    const mark = line._mark || document.createElement("button");
    mark.type = "button";
    mark.className = "small secondary side-msg-view";
    mark.textContent = "Picture";
    mark.onclick = () => sideShowView(view);
    if (!line._mark) { line._mark = mark; line.after(mark); }
    if (fresh) sideShowView(view);
  }
}

/* DRAGGED BY ITS LEFT EDGE (the user, 2026-11-16: "那个side bar 要允许我鼠标拖动size"): as wide as it is dragged -
   the desktop told at most every SIDE_GRIP_MS, only the panel itself moving; let go, the width kept and the
   other windows moved for it, once. With its picture beside the chat, the chat's half is what is kept. */
const SIDE_GRIP_MS = 40;
/* How far the edge is moved before it is a drag - a press alone is not one. */
const SIDE_GRIP_FROM = 4;

/* ZOOMED IN AND OUT (the user, 2026-11-16: "那个sidebar 也需要能够zoom in/out"): Ctrl (or Command) with the wheel, or
   with + and -, and 0 for as it was - the page's own zoom, kept for the next time; the browser's own is not used,
   which would change the width the edge is dragged from. */
// Down to 40 % (the user, 2026-11-17: "zoom in out的大小，最小要变小" - 70 % was the least).
const SIDE_ZOOM = { least: 0.4, most: 2, step: 0.1, key: "side-zoom" };
/* ZOOMED ABOUT THE POINTER (the user, 2026-11-17: "我要的缩放是我鼠标点的位置的view大体不变"): what is under the pointer
   stays where it is on the screen - the chat scrolled after the zoom by as much as it moved. `at`: where the pointer
   is (the last place it was, for the keys). */
const sidePointer = { x: 0, y: 0 };
window.addEventListener("mousemove", (event) => { sidePointer.x = event.clientX; sidePointer.y = event.clientY; },
  { passive: true });
function sideZoomAbout(level, at = sidePointer) {
  const scroll = document.querySelector("#notes-page .notes-scroll");
  const under = scroll && at && document.elementFromPoint(at.x, at.y);
  const kept = under && scroll.contains(under) ? under : null;
  const before = kept ? kept.getBoundingClientRect().top : 0;
  const zoom = sideZoomTo(level);
  if (!kept) return zoom;
  for (let again = 0; again < 2; again += 1) {      // the scroll's units are the zoomed page's: set, then set right
    const moved = kept.getBoundingClientRect().top - before;
    if (Math.abs(moved) < 1) break;
    scroll.scrollTop += moved / zoom;
  }
  return zoom;
}
function sideZoomTo(level, say = true) {
  const zoom = Math.min(SIDE_ZOOM.most, Math.max(SIDE_ZOOM.least, Math.round(Number(level || 1) * 10) / 10));
  document.documentElement.style.zoom = zoom === 1 ? "" : String(zoom);
  document.documentElement.style.setProperty("--side-zoom", String(zoom));   // the page as tall as the window
  try { localStorage.setItem(SIDE_ZOOM.key, String(zoom)); } catch (_err) { /* this time only */ }
  // No "80%" said each step (the user, 2026-11-17: "你会弹出 X%这个消息框，不用弹出来"): the page itself shows it.
  return zoom;
}
function sideZoomNow() {
  return Number(document.documentElement.style.zoom || 1) || 1;
}
function sideZoom() {
  let kept = 1;
  try { kept = Number(localStorage.getItem(SIDE_ZOOM.key) || 1) || 1; } catch (_err) { kept = 1; }
  sideZoomTo(kept, false);
  window.addEventListener("wheel", (event) => {
    if (!(event.ctrlKey || event.metaKey) || sideViewOpen()) return;     // the picture's box zooms the picture
    event.preventDefault();
    sideZoomAbout(sideZoomNow() + (event.deltaY < 0 ? SIDE_ZOOM.step : -SIDE_ZOOM.step),
      { x: event.clientX, y: event.clientY });
  }, { passive: false });
  window.addEventListener("keydown", (event) => {
    if (sideViewOpen()) {                        // the picture's box: its own zoom, never the panel's
      if (["+", "="].includes(event.key)) { event.preventDefault(); sideViewZoom(1.25); }
      else if (["-", "_"].includes(event.key)) { event.preventDefault(); sideViewZoom(1 / 1.25); }
      else if (event.key === "0") { event.preventDefault(); sideViewFit(); }
      return;
    }
    if (!(event.ctrlKey || event.metaKey) || event.altKey) return;
    const by = ["+", "="].includes(event.key) ? SIDE_ZOOM.step : ["-", "_"].includes(event.key) ? -SIDE_ZOOM.step
      : event.key === "0" ? 0 : null;
    if (by === null) return;
    event.preventDefault();
    sideZoomAbout(by === 0 ? 1 : sideZoomNow() + by);
  });
}

/* THE BOX'S HEIGHT FOLLOWS ITS WORDS (the user, 2026-11-23: "不需要支持手动拉伸，根据长度自动缩放就行了"): one line
   empty, taller as the message grows, to `grows` - a bar only past that. No grip; a height dragged before is let go. */
const SIDE_INPUT = { key: "side-input-height", least: 36, grows: 240 };
function sideInputFit(box, fit) {
  try { localStorage.removeItem(SIDE_INPUT.key); } catch (_err) { /* nothing kept */ }
  if (box) fit();
}

/* IN PRIVATE MODE, SAID AT ITS TOP (the user, 2026-11-16: "如果现在是private mode, 这个sidebar上面会显示 you are on
   private mode之类的"): under its head, while it lasts. */
/* THE P BUTTON AND ITS LINE (the user, 2026-11-23: "在chat的上方，要有一个P按钮，代表进入private mode (只记录title/网址，不记录
   具体内容，extension获得的信息也discard)。进入的时候上面会有一个栏（和low token一个格式），提示在private mode (注意low token和
   private可能同时出现，这样会有2个栏，一个在上一个在下)"): the line in the token line's own format (.side-usage-line), its own
   tint - FIRST under the head, the token line under it (sideUsageLine); the button pressed while it is on. Both follow
   the setting wherever it is changed (the avatar's menu too): told by the side events ("notes", loadNotes). */
function sidePrivate(on) {
  const head = document.querySelector("#notes-page .side-head");
  if (!head) return;
  let line = $("#side-private");
  if (!line) {
    line = document.createElement("div");
    line.id = "side-private";
    line.className = "side-usage-line side-private-line";
    line.dataset.level = "private";
    line.setAttribute("role", "status");
    line.innerHTML = `<strong>${escapeHtml(sideWords("Private mode"))}</strong> · ${escapeHtml(sideWords("only titles and addresses are kept, no content"))}`;
    head.after(line);                                // first under the head: the token line goes under it
  }
  line.hidden = !on;
  const button = $("#side-private-mode");
  if (button) {
    button.setAttribute("aria-pressed", String(Boolean(on)));
    button.classList.toggle("on", Boolean(on));
  }
}
async function sidePrivateToggle() {
  const button = $("#side-private-mode");
  const on = !(button && button.getAttribute("aria-pressed") === "true");
  if (button) button.disabled = true;
  try {
    await api.post("/api/settings", { values: { listener_private_mode: on } });
    notesState.private = on;
    sidePrivate(on);
  } catch (err) { if (typeof toast === "function") toast(err.message, "error"); }
  finally { if (button) button.disabled = false; }
}

function sideGrip() {
  const grip = document.createElement("div");
  grip.className = "side-grip";
  grip.setAttribute("aria-hidden", "true");
  document.body.appendChild(grip);
  // COLLAPSE, IN THE MIDDLE OF ITS LEFT EDGE (the user, 2026-11-16: "collapse sidebar的按钮，放在sidebar的左侧中间"):
  // pressed, the panel goes off the screen; over the edge that is dragged, never dragged itself.
  const away = document.createElement("button");
  away.type = "button";
  away.id = "notes-close";
  away.className = "side-collapse-tab";
  away.setAttribute("aria-label", "Collapse");
  away.title = "Collapse";
  away.textContent = "»";
  // PRESSED: put away to this tab at the screen's edge, or back (the user, 2026-11-16: "collapse的时候这个凸起还是在边框
  // 外（这样我可以点击展开)"); where the desktop cannot, put away as before.
  // ITS TABS, ON THE LEFT EDGE NEAR THE TOP (the user, 2026-11-16): each opens a layer left of the chat.
  const rail = document.createElement("div");
  rail.className = "side-rail";
  const icons = {
    // A picture with a pen on it: the small screen, to draw on (side-board.js).
    picture: '<rect x="2.5" y="3.5" width="15" height="13" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M2.5 13.5l4-4 3 3 2-2 2 2" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M13.5 21.5l1-3.5 6-6 2.5 2.5-6 6z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/>',
    images: '<rect x="3" y="4" width="18" height="16" rx="2" fill="none" stroke="currentColor" stroke-width="2.2"/><path d="M3 17l5-5 4 4 3-3 6 6" fill="none" stroke="currentColor" stroke-width="2.2"/>',
    told: '<path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linejoin="round"/>',
    // A shield with a tick: what waits for the user's click (sideActionsDraw).
    actions: '<path d="M12 3l7 3v5c0 4.6-3 8.3-7 10-4-1.7-7-5.4-7-10V6z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M8.5 12.2l2.4 2.4 4.6-4.9" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>',
    // A bookmark: what was collected (sideCollectionsDraw).
    collections: SIDE_COLLECT_MARK_PATH,
    // A clipboard with lines: the instructions handed over to check (sideHandedPane) - it had none (the user,
    // 2026-11-23: "instructions 没有图标").
    handed: '<rect x="5" y="4" width="14" height="17" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M9 3h6v3H9z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M8.5 11h7M8.5 15h5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
    // A briefcase: the work, and what it waits for you on (sideOngoingList; the user, 2026-11-26: "work 按钮的标志换一下").
    ongoing: '<rect x="3" y="7" width="18" height="13" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M9 7V5.5A1.5 1.5 0 0 1 10.5 4h3A1.5 1.5 0 0 1 15 5.5V7M3 12.5h18M11 12.5v2h2v-2" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
    // A page of a calendar, its two rings and its days: the calendar the agent keeps (sideCalendarList; the user,
    // 2026-11-24: "这排按钮加一个calender 按钮").
    calendar: '<rect x="3.5" y="5" width="17" height="15.5" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M3.5 10h17M8 3v4M16 3v4" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><path d="M7.5 14h2M11 14h2M14.5 14h2M7.5 17.2h2M11 17.2h2" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>',
  };
  Object.keys(SIDE_DRAWERS).filter((which) => !SIDE_RAIL_LEFT_OUT.has(which)).forEach((which) => {
    const tab = document.createElement("button");
    tab.type = "button";
    tab.dataset.drawer = which;
    tab.title = SIDE_DRAWERS[which];
    tab.setAttribute("aria-label", SIDE_DRAWERS[which]);
    tab.setAttribute("aria-pressed", "false");
    tab.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${icons[which]}</svg>`
      + (which === "actions" ? '<span class="side-rail-count" id="side-actions-count" hidden></span>' : "")
      + (which === "ongoing" ? '<span class="side-rail-count" id="side-ongoing-count" hidden></span>' : "");
    tab.addEventListener("click", () => sideDrawer(which));
    rail.appendChild(tab);
  });
  // THE MAIN PANEL, WHERE THE REPORT WAS (the user, 2026-12-03: "你把report 做成一个panel, 然后本来打开report的地方变成
  // 打开panel (右键logo只有exit, 没有main panel了)"): the app's window at its Overview - the report a panel in it.
  const main = document.createElement("button");
  main.type = "button";
  main.setAttribute("data-main-panel", "");                 // the manual's place of it (24-calendar-and-collections)
  main.title = "Main panel";
  main.setAttribute("aria-label", "Main panel");
  main.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="M3 9h18M9 9v11" fill="none" stroke="currentColor" stroke-width="2"/></svg>';
  main.addEventListener("click", () => {
    api.post("/api/instruction/open", { tab: "overview" })
      .catch((err) => { if (typeof toast === "function") toast(err.message, "error"); });
  });
  rail.appendChild(main);
  document.body.appendChild(rail);
  away.addEventListener("click", async () => {
    let said = null;
    try { said = await api.post("/api/notifications/panel_toggle", {}); } catch (_err) { said = null; }
    if (!said || !said.done) { closeNotes(); return; }
    sidePeeking(said.peeking);
  });
  document.body.appendChild(away);
  // EACH TASK ASKED IN THE CHAT, A BUTTON UNDER IT (sideTaskOpen; the user, 2026-11-29) - looked at again as the side
  // events tell ("ongoing"), and now and then besides.
  sideTaskTabs();
  sideTasksLoad();
  sideEvery(() => { if (!document.hidden) sideTasksLoad(); }, SIDE_TASKS_LOOK_MS, true);
  let start = null, told = 0, waiting = null;
  const width = (event) => {
    const total = start.total + (start.x - event.screenX);
    return Math.round(start.wide ? total / 2 : total);
  };
  const tell = (chat, final) => api.post("/api/notifications/panel_wide",
    { width: chat, final, wide: start.wide }).catch(() => {});
  grip.addEventListener("pointerdown", (event) => {
    try { grip.setPointerCapture(event.pointerId); } catch (_err) { /* followed as it goes */ }
    const wide = document.body.classList.contains("side-wide");
    start = { x: event.screenX, total: window.innerWidth, wide, moved: false, asking: true, grabbed: false };
    grip.classList.add("dragging");
    event.preventDefault();
    // ON WINDOWS THE DESKTOP FOLLOWS IT, from where the pointer really is (the user, 2026-11-16: "还是没法移动
    // sidebar" - this page's idea of where the pointer is went stale as its window was moved): asked first; where
    // it cannot (a Mac), followed here.
    const asked = start;
    api.post("/api/notifications/panel_wide", { grab: true, wide })
      .then((said) => { asked.grabbed = Boolean(said && said.grabbed); })
      .catch(() => { asked.grabbed = false; })
      .finally(() => { asked.asking = false; });
  });
  grip.addEventListener("pointermove", (event) => {
    if (!start || start.asking || start.grabbed) return;
    // ONLY ONCE IT IS DRAGGED (the user, 2026-11-16: "点击sidebar 左边，本来想拖动，但是发现他突然变了位置"): a press
    // alone sizes nothing, moves nothing.
    if (!start.moved && Math.abs(event.screenX - start.x) < SIDE_GRIP_FROM) return;
    start.moved = true;
    const chat = width(event);
    clearTimeout(waiting);
    const due = SIDE_GRIP_MS - (Date.now() - told);
    if (due <= 0) { told = Date.now(); tell(chat, false); }
    else waiting = setTimeout(() => { told = Date.now(); tell(chat, false); }, due);
  });
  const end = (event) => {
    if (!start) return;
    clearTimeout(waiting);
    if (start.moved && !start.grabbed && !start.asking) tell(width(event), true);
    start = null;
    grip.classList.remove("dragging");
  };
  grip.addEventListener("pointerup", end);
  grip.addEventListener("pointercancel", end);
}

/* Put away to its tab or not: the tab's arrow points the way a press will take it. */
function sidePeeking(peeking) {
  // Put away, the drawer's own window was hidden with it (ui/desktop.py hide_notes_panel, 2026-11-24): shut here too.
  if (peeking && typeof sideApart !== "undefined" && sideApart.on) {
    sideApart.on = false;
    sideDrawerNow = "";
    sideApartSay({ close: true, by: "the panel put away to its tab (sidePeeking)" });
    document.querySelectorAll(".side-rail button, .side-task-tab").forEach((one) => one.setAttribute("aria-pressed", "false"));
  }
  if (!SIDE_DRAWER_PAGE) sideSleep(peeking);
  const tab = $("#notes-close");
  if (!tab) return;
  if (typeof sideUnusedSettle === "function") sideUnusedSettle();   // the time out counted, before it is put away
  tab.textContent = peeking ? "«" : "»";
  if (typeof sideUnusedSettle === "function") sideUnusedSettle();   // and from now, as it now stands
  tab.title = peeking ? "Open" : "Collapse";
  tab.setAttribute("aria-label", tab.title);
}

/* Words still coming: a picture's block not yet whole is not shown as words. */
/* How much of a reply must have come before it takes the place of "Looking into it…". */
const SIDE_COMING_LEAST = 24;
function sideComing(words) {
  const at = String(words || "").lastIndexOf("```view");
  return at >= 0 ? String(words).slice(0, at).trimEnd() : String(words || "");
}

/* The picture's column: drawn, and the panel made wide for it - or, where the desktop cannot widen it, put
   above the chat. Closed, the panel is as narrow as before. */
async function sideShowView(view) {
  // In the small screen, for the user to draw on (side-board.js).
  if (typeof sideBoardShowView === "function") { sideBoardShowView(view); return; }
  const body = $("#side-visual-body");
  if (!body) return;
  sidePick("picture");
  await sideOpenColumn();
  // Drawn now, its width read from the layout just set - not at the next frame, which a panel put away
  // never has.
  if (!sideDraw(body, view)) sideHideView();
}

/* THE SECOND LAYER OPENED, LEFT OF THE CHAT: the panel made wide for it - or, where the desktop cannot widen it, put
   above the chat. */
// The calendar too, quick to open and shut (the user, 2026-11-24: "快速打开关闭的那种").
const SIDE_POP_DRAWERS = new Set(["handed", "actions", "collections", "ongoing", "calendar", "task"]);
/* -- OUT TO THE LEFT OF THE PANEL, OUTSIDE IT (the user, 2026-11-24: "我觉得所有这些弹出来的instruction什么的，不要弹在
   sidebar里，弹在sidebar左边" - "弹在sidebar左边空间更大"): every drawer of the rail (SIDE_POP_DRAWERS) opens as a roomy
   column - as wide as the panel at least (SIDE_LEFT), as tall as it - on the desktop left of the panel, the chat whole
   beside it. The panel's own window is made wider leftwards, its right edge where it is: on Windows ONE MOVE OF THIS
   WINDOW ALONE, not waited for (POST /api/notifications/panel_drawer - app_window.drawer_out_titled). No strip taken
   again, no other window moved: that was the wait of the old column (2026-11-23: "每次展开都很卡" - panel_wide took the
   pinned strip again at the new width, the shell fitted every maximised window to the new work area and the windows
   under it were moved; and all of it again on closing). The chat keeps its width at the right (body.side-left,
   --side-chat-w: the page's width before it opened) - so the drawer is just as wide as what the window gains, nothing
   at first, never a frame of the chat stretched. Closed (its ×, Esc, its rail button again), the window narrow again at
   once, the drawer gone with it (sideLeftShut). Narrowed by anything else meanwhile (put away to its tab, pinned, its
   screen changed), shut too; Play or the small screen opened, shut. Where the desktop cannot (a Mac, Linux, the panel
   over the whole screen, no room left of it): the small panel over the chat, as before (sideOpenPop). -- */
const SIDE_LEFT = { least: 600, most: 960, room: 4, shutMs: 400 };
const sideLeft = { chat: 0, seenWide: false, closing: null };
function sideLeftOn() { return document.body.classList.contains("side-left"); }
/* -- IN A WINDOW OF ITS OWN, SO NOTHING FLASHES (the user, 2026-11-24: "你这些按钮弹出左边的sidebar, 还是要先闪一下，似乎
   是把chat先放在左边再放在右边，能不能有不闪的方法"): the panel's window made wider from its left showed its last picture at
   the window's new left edge - the chat there - for a frame or two before WebView2 drew the page again at the new
   width (no page can draw before its window is the new size: the page's layout was right at every step, the frame
   shown was the old one). So first the drawer's own window (POST panel_drawer {apart: true} - ui/desktop.py
   drawer_apart_notes_panel, app_window.drawer_apart_titled): this same page in its drawer's form (SIDE_DRAWER_PAGE),
   made hidden with the panel, told by a BroadcastChannel which drawer to show - before its window is shown - and shown
   against the panel's left edge, as tall as it. This page and its window are not touched at all: the chat never
   moves. Shut from either (its ×, Esc, the rail button again, another opened in its place); only where there is no
   such window (the panel in a browser) the panel is widened as above, and where that cannot be, the small panel. -- */
const sideApart = { on: false, channel: undefined };
/* THE DRAWER'S TRAIL (the user, 2026-11-29, the sixth empty drawer: "这个你好好记（上次你和我说你每个都记了，怎么没用）" - the
   log was told only when a page found itself empty, and that never came): EACH STEP that opens, shuts, hides or fills a
   drawer, in this page and in the drawer's own, sent to the log AS IT HAPPENS (api/routes.py /api/side/drawer_trail) -
   what, who called it, and how this page stood: its drawer counted out in its own window, which drawer, which task, its
   column shown or hidden, anything in it, the page seen. The desktop says the same of the window (ui/desktop.py
   `_drawer_watch`): the two read side by side. */
const sideTrailQueue = [];
let sideTrailTimer = 0;
/* ONLY IN A BUILD WITH THE DEBUGGER (the user, 2026-12-03: "你现在这些log都是debugger版才有的吧，安装版没有log, 也不会运行代码
   （不然会卡）"): null till the server says (/api/side/trail_on) - what is said meanwhile kept; false, none of the trail
   runs (no listener, no beat, nothing read of the page). */
let SIDE_TRAIL_ON = null;
function sideTrailState() {
  try {
    const column = $("#side-visual");
    const which = typeof sideDrawerNow === "string" ? sideDrawerNow : "";
    const box = which ? document.querySelector(`#side-visual [data-drawer="${which}"]`) : null;
    return { page: SIDE_DRAWER_PAGE ? "drawer" : "panel", apart: Boolean(sideApart.on), now: which,
      task: sideTask.id || "", column: column ? (column.hidden ? "hidden" : "shown") : "none",
      filled: box ? Boolean(box.textContent.trim() || box.querySelector("img, canvas, svg, textarea, iframe")) : false,
      seen: document.visibilityState, selfHidden: typeof sideDrawerSelfHidden === "boolean" ? sideDrawerSelfHidden : null };
  } catch (_err) {
    return { page: SIDE_DRAWER_PAGE ? "drawer" : "panel", broken: String(_err && _err.message || _err) };
  }
}
function sideTrail(what, extra) {
  if (SIDE_TRAIL_ON === false) return;
  sideTrailQueue.push({ at: new Date().toISOString().slice(11, 23), what: String(what).slice(0, 200), by: sideCaller(),
    state: sideTrailState(), ...(extra ? { extra } : {}) });
  if (sideTrailQueue.length > 60) sideTrailQueue.shift();
  clearTimeout(sideTrailTimer);
  sideTrailTimer = setTimeout(sideTrailSend, 250);
}
function sideTrailSend() {
  if (SIDE_TRAIL_ON !== true) return;
  const lines = sideTrailQueue.splice(0);
  if (lines.length) api.post("/api/side/drawer_trail", { lines }).catch(() => {});
}
/* What of the two pages' words opens, shuts or asks for a drawer - the rest (counts drawn again) left out of the trail. */
function sideTrailWorth(said) {
  return Boolean(said && (said.open || said.close || said.closed || said.hello || said.openDrawer));
}
/* Each change of its column, shown or hidden, whatever made it; and the page seen or not - both pages. */
async function sideTrailWatch() {
  let said = null;
  try { said = await api.get("/api/side/trail_on"); } catch (_err) { said = null; }
  SIDE_TRAIL_ON = Boolean(said && said.on);
  if (!SIDE_TRAIL_ON) { sideTrailQueue.length = 0; clearTimeout(sideTrailTimer); return; }
  sideTrailSend();
  const column = $("#side-visual");
  if (column && typeof MutationObserver === "function") {
    new MutationObserver(() => sideTrail(`its column now ${column.hidden ? "hidden" : "shown"}`))
      .observe(column, { attributes: true, attributeFilter: ["hidden"] });
  }
  document.addEventListener("visibilitychange", () => {
    sideTrail(`the page now ${document.visibilityState}`);
    if (!document.hidden) sidePaintPing("shown");
  });
  sideTrail(SIDE_DRAWER_PAGE ? "the drawer's own page loaded" : "the side panel's page loaded");
  sideAliveWatch();
}

/* THE PANEL ALL BLACK, NOTHING IN THE LOG TO SAY WHY (the user, 2026-12-03, 14:40: "panel现在全黑的", then "你要先找原因，
   别急着改" and, of these, "加记录"): the page's script errors; a frame truly drawn once it is shown; and, while it is
   seen, a word every SIDE_ALIVE_EVERY - how late it came (the script held up) and whether a frame was drawn since the
   word before. The words stop: its script stood still. They go on, no frame drawn: WebView2 drew nothing of it. */
const SIDE_ALIVE_EVERY = 30000;
const SIDE_ERRORS_MOST = 20;
const sideAlive = { errors: 0, drawn: null, last: 0 };
function sideErrorSaid(what) {
  sideAlive.errors += 1;
  if (sideAlive.errors <= SIDE_ERRORS_MOST) sideTrail(String(what).slice(0, 190));
}
function sidePaintPing(why) {
  const asked = performance.now();
  requestAnimationFrame(() => requestAnimationFrame(() =>
    sideTrail(`a frame drawn (${why}), ${Math.round(performance.now() - asked)} ms after`)));
}
function sideAliveWatch() {
  window.addEventListener("error", (event) => sideErrorSaid(`a script error: ${event.message || "?"} at ${
    String(event.filename || "").split("/").pop()}:${event.lineno || 0}:${event.colno || 0}`));
  window.addEventListener("unhandledrejection", (event) => {
    const reason = event.reason;
    sideErrorSaid(`a promise refused: ${reason && (reason.stack || reason.message) || reason}`.replace(/\s+/g, " "));
  });
  sidePaintPing("loaded");
  sideAlive.last = performance.now();
  sideEvery(() => {
    const now = performance.now();
    const late = Math.round(now - sideAlive.last - SIDE_ALIVE_EVERY);
    sideAlive.last = now;
    if (document.hidden) { sideAlive.drawn = null; return; }
    const drawn = sideAlive.drawn === null ? "first word since seen" : sideAlive.drawn ? "a frame drawn since" : "NO FRAME DRAWN since";
    sideTrail(`still here, seen: ${drawn}; ${late > 1000 ? `${late} ms late` : "on time"}`);
    sideAlive.drawn = false;
    requestAnimationFrame(() => { sideAlive.drawn = true; });
  }, SIDE_ALIVE_EVERY);
}
function sideApartChannel() {
  if (sideApart.channel !== undefined) return sideApart.channel;
  try { sideApart.channel = typeof BroadcastChannel === "function" ? new BroadcastChannel("side-drawer") : null; }
  catch (_err) { sideApart.channel = null; }
  if (sideApart.channel) sideApart.channel.onmessage = (event) => sideApartHeard((event && event.data) || {});
  return sideApart.channel;
}
/* WHEN THE RAIL'S BUTTON WAS PRESSED (the user, 2026-12-08: "加载个work 这么慢" - "先量"): told to the drawer's page with
   "open", which times its list from it (sideOngoingList) - a Debugger build's trail only. */
let sideClickedAt = 0;
const SIDE_CLICK_FRESH_MS = 15000;
function sideApartSay(said) {
  if (said && said.open && SIDE_TRAIL_ON !== false && sideClickedAt && Date.now() - sideClickedAt < SIDE_CLICK_FRESH_MS) {
    said = { ...said, clicked: sideClickedAt };
  }
  if (sideTrailWorth(said)) sideTrail("told the other page", { said });
  try { const channel = sideApartChannel(); if (channel) channel.postMessage(said); } catch (_err) { /* not said */ }
}
function sideApartHeard(said) {
  if (sideTrailWorth(said)) sideTrail("heard from the other page", { said });
  if (SIDE_DRAWER_PAGE) {
    if (said.open) sideDrawerPageOpen(String(said.open), said);
    else if (said.close) sideDrawerPageShut(said.by);
    else if (said.again === "calendar") sideCalendarAgain();
    return;
  }
  if (said.closed) {                                 // shut from its own window (its ×, Esc)
    sideApart.on = false;
    sideDrawerNow = "";
    document.querySelectorAll(".side-rail button, .side-task-tab").forEach((one) => one.setAttribute("aria-pressed", "false"));
  } else if (said.hello && sideApart.on && sideDrawerNow) sideApartSay({ open: sideDrawerNow });   // its page new
  else if (said.again === "actions") sideActionsLoad();          // pressed there: the rail's count here
  else if (said.again === "ongoing") sideOngoingLoad();          // its work seen there: the rail's count here
  else if (said.again === "tasks") sideTasksLoad();              // a task's progress closed there
  else if (said.chatAbout) sideChatAbout(said.chatAbout);        // its "Chat about it", in the chat here
  else if (said.openDrawer) Promise.resolve(sideDrawer(String(said.openDrawer))).then(() => sideActionFocus(said.focus));
}
/* Its window shown at the panel's left with `which` in it - told first, so it is drawn before it is seen. */
/* Its window being made: asked again so often, so many times (~3 s) before the panel is widened instead. */
const SIDE_APART_WAITS = 8, SIDE_APART_WAIT_MS = 400;
async function sideApartOpen(which, width, extra) {
  if (SIDE_DRAWER_PAGE || !which || !sideApartChannel()) return false;
  // NEVER SHOWN EMPTY (the user, 2026-11-24: a black, empty drawer at the panel's left - "这个左边的那个框"; "可以"): its
  // page may still be loading after a start, and what it is told then is lost. So it is counted open BEFORE it is shown
  // (its page's "hello" is answered meanwhile), and told which again once it is shown.
  sideApart.on = true;
  sideApartSay({ open: which, ...(extra || {}) });
  let said = null;
  // Which, and what opened it - for the log (2026-11-25: a black drawer seen while typing).
  const by = String((new Error().stack || "").split(/\n/).slice(2, 5).map((one) => one.trim().split(" ")[1] || "").join(" < "));
  // AS TALL AS IT WAS LEFT, from the start - never full and then smaller (sideDrawerSizeSet)
  const size = sideDrawerSizeKept(which);
  try { said = await api.post("/api/notifications/panel_drawer", { width, apart: true, which, by, size }); } catch (_err) { said = null; }
  // ITS WINDOW STILL BEING MADE - a start just now (the user, 2026-11-30: the panel widened instead, and made smaller
  // there the rest stood black): waited for, a little, and asked again - never the panel widened meanwhile.
  for (let again = 0; said && !said.apart && said.making && again < SIDE_APART_WAITS; again += 1) {
    await new Promise((done) => setTimeout(done, SIDE_APART_WAIT_MS));
    if (sideDrawerNow !== which) break;              // shut, or another asked, meanwhile
    try { said = await api.post("/api/notifications/panel_drawer", { width, apart: true, which, by, size }); } catch (_err) { said = null; }
  }
  sideTrail(`its own window asked of the desktop: ${said && said.apart ? "shown" : "NOT shown"}`, { which, extra });
  if (said && said.apart) {
    if (sideDrawerNow) sideApartSay({ open: sideDrawerNow, ...(extra || {}) });
    return true;
  }
  sideApart.on = false;
  sideApartSay({ close: true, by: "its window could not be shown (sideApartOpen)" });
  return false;
}
/* Opened as a rail's drawer is: in its own window (true), or the panel widened, or the small panel (false). */
async function sideOpenAside(extra) {
  sideTrail("open a drawer at the panel's left", extra || null);
  const column = $("#side-visual");
  if (!column) return false;
  if (SIDE_DRAWER_PAGE) { column.hidden = false; return false; }        // the drawer's own window: it is the drawer
  if (sideLeft.closing) await sideLeft.closing;
  const body = document.body;
  if (sideApart.on) { sideApartSay({ open: sideDrawerNow, ...(extra || {}) }); return true; }   // another in its window
  if (sideLeftOn() || body.classList.contains("side-pop")) { column.hidden = false; return false; }   // in its place
  if (body.classList.contains("side-wide") || body.classList.contains("side-stacked")
      || body.classList.contains("side-playing")) { sideOpenPop(); return false; }
  const chat = window.innerWidth;
  const width = Math.round(Math.min(SIDE_LEFT.most, Math.max(SIDE_LEFT.least, chat)));
  if (await sideApartOpen(sideDrawerNow, width, extra)) return true;
  if (!sideDrawerNow) return false;                  // shut while it was asked
  document.documentElement.style.setProperty("--side-chat-w", `${chat / (sideZoomNow() || 1)}px`);
  sideLeft.chat = chat;
  sideLeft.seenWide = false;
  body.classList.add("side-left");
  column.hidden = false;
  let out = false;
  try { out = Boolean((await api.post("/api/notifications/panel_drawer", { width })).out); } catch (_err) { out = false; }
  if (out) return false;
  body.classList.remove("side-left");
  if (sideDrawerNow) sideOpenPop(); else column.hidden = true;
  return false;
}
/* THE DRAWER'S OWN WINDOW'S PAGE (notes.html?drawer=1): the drawer alone, filling it - told by the panel which. */
function sideDrawerPageBoot() {
  document.documentElement.classList.add("side-drawer-page");
  document.body.classList.add("side-drawer-page");
  // The agent's name in it: the desktop and the listener know the agent's own windows by it (ui/desktop.py DRAWER_TITLE).
  document.title = "Side drawer - Personal Agent WaterMelon";
  sideZoom();
  $("#side-visual-close")?.addEventListener("click", () => sideHideView());
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || event.defaultPrevented) return;
    if ($("#side-larger") && !$("#side-larger").hidden) { $("#side-larger").hidden = true; return; }
    sideHideView();
  });
  sideApartChannel();
  sideApartSay({ hello: true });                    // made after the panel opened one: told which
  // ITS LEFT EDGE SIZES IT (the user, 2026-11-26: "这个work panel也要可以鼠标resize"): pressed, the desktop follows the
  // pointer till it is let go (ui/desktop.py window_drag), and keeps its width for the next time; a strip just outside
  // the edge does the same - the edge taken on both sides of its line ("中轴线左右两边都有一些余量").
  const edge = document.createElement("div");
  edge.className = "side-drawer-edge";
  edge.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    event.preventDefault();
    api.post("/api/side/window_drag", { which: "drawer", sides: "w" }).catch(() => {});
  });
  document.body.appendChild(edge);
  // FLOATING, ITS RIGHT EDGE TOO (2026-12-09: "你可以把那些弹出框都变成浮动的").
  const right = document.createElement("div");
  right.className = "side-drawer-edge side-drawer-edge-e";
  right.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    event.preventDefault();
    api.post("/api/side/window_drag", { which: "drawer", sides: "e" }).catch(() => {});
  });
  document.body.appendChild(right);
  // ITS LOWER EDGE SIZES IT (the user, 2026-11-30: "在小窗口延展的时候，可以在下面用鼠标resize, resize的大小保持"; whole too
  // since it floats): the desktop follows the pointer and keeps the height for the next time.
  const lower = document.createElement("div");
  lower.className = "side-drawer-edge side-drawer-edge-s";
  lower.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    event.preventDefault();
    api.post("/api/side/window_drag", { which: "drawer", sides: "s" }).catch(() => {});
  });
  document.body.appendChild(lower);
  // ITS UPPER EDGE TOO (the user, 2026-12-12: "这些progress panel 什么的，上界也是允许resize的"): its top pulled up or down,
  // its bottom left where it is - the desktop follows the pointer and keeps where it stands, as for the lower edge.
  const upper = document.createElement("div");
  upper.className = "side-drawer-edge side-drawer-edge-n";
  upper.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    event.preventDefault();
    api.post("/api/side/window_drag", { which: "drawer", sides: "n" }).catch(() => {});
  });
  document.body.appendChild(upper);
  // SHOWN WITH NOTHING IN IT (2026-11-24, "可以"): it asks the panel again; still nothing, it hides itself.
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) sideDrawerLookAwhile("seen");
    if (document.hidden || sideDrawerSelfHidden || !sideDrawerPageEmpty()) return;
    sideApartSay({ hello: true });
    setTimeout(() => { if (!document.hidden && sideDrawerPageEmpty()) sideHideView(); }, SIDE_DRAWER_EMPTY_WAIT);
  });
  // AND WHILE IT STANDS SHOWN (the user, 2026-11-26: "又出现这个bug了，我和它聊了个天就弹出这个，已经第三次了"): a page
  // loaded again while its window was shown - or emptied with its window left out - had no change of being seen to
  // look at, and stood there empty. Looked at every little while: shown and empty twice running, it hides itself, and
  // the log is told.
  // NOT ONCE IT HID ITSELF, NOR WHILE ITS WINDOW IS HIDDEN (the user, 2026-11-27: the desktop hides its window, and its
  // browser still says "visible" - it took itself for shown and empty, hid itself and told the log every 3 s, all day):
  // looked at again once it is opened, or once the screen shows its window again (asked now and then meanwhile), and only
  // while the screen shows its window.
  // NOT ALL DAY (the user, 2026-12-11: "电脑上也要考虑耗电问题"; how it stands "放到debugger里"): looked at every
  // SIDE_DRAWER_EMPTY_WAIT for SIDE_DRAWER_LOOKS looks once something may have left it shown and empty - loaded, opened,
  // emptied, seen again, found empty (sideDrawerLookAwhile) - and every SIDE_DRAWER_QUIET_MS besides, which also asks,
  // once it hid itself, whether its window is shown again. In a Debugger build, all the time as before, how it stands
  // said to the trail.
  let emptyLooks = 0;
  let quietLooks = 0;
  let stood = "";
  const look = async (quiet) => {
    // HOW IT STANDS, told each time it changes - which drawer, its column, anything in it (the trail).
    if (SIDE_TRAIL_ON === true) {
      const now = sideTrailState();
      const standing = `${now.now}|${now.column}|${now.filled}|${now.seen}|${now.selfHidden}`;
      if (standing !== stood) { stood = standing; sideTrail("the drawer page stands so"); }
    }
    if (document.visibilityState !== "visible" || !sideDrawerPageEmpty()) { emptyLooks = 0; return; }
    if (sideDrawerSelfHidden) {
      if (!quiet) {
        quietLooks += 1;
        if (quietLooks % SIDE_DRAWER_HIDDEN_ASK_EVERY) return;
      }
      if (!(await sideDrawerWindowShown())) return;
      sideDrawerSelfHidden = false;                 // shown again, by whatever showed it: looked at as before
    }
    if (!(await sideDrawerWindowShown())) { emptyLooks = 0; return; }
    emptyLooks += 1;
    sideTrail(`shown and empty, look ${emptyLooks}`);
    if (emptyLooks === 1) { sideApartSay({ hello: true }); sideDrawerLookAwhile("found empty"); return; }
    emptyLooks = 0;
    api.post("/api/side/drawer_empty", { which: sideDrawerNow || "none",
      told: `standing shown and empty; ${sideDrawerEmptiedSaid()}` }).catch(() => {});
    sideHideView();
  };
  let left = 0;
  let every = null;
  sideDrawerLookAwhile = (why) => {
    left = SIDE_DRAWER_LOOKS;
    if (every) return;
    sideTrail(`looked at a while: ${why}`);
    every = setInterval(async () => {
      if (SIDE_TRAIL_ON !== true) left -= 1;
      if (left < 0) { clearInterval(every); every = null; return; }
      await look(false);
    }, SIDE_DRAWER_EMPTY_WAIT);
  };
  sideDrawerLookAwhile("loaded");
  setInterval(() => { if (!every) look(true); }, SIDE_DRAWER_QUIET_MS);
}
/* Looked at a while (sideDrawerPageBoot sets it; nothing on the panel's own page). */
var sideDrawerLookAwhile = () => {};
/* So many looks, once something may have left the drawer shown and empty; and once in so long besides (ms). */
const SIDE_DRAWER_LOOKS = 8, SIDE_DRAWER_QUIET_MS = 60000;
/* How long the drawer's own window may stand shown and empty before it hides itself. */
const SIDE_DRAWER_EMPTY_WAIT = 1500;
/* It hid itself: not looked at again till it is opened (sideDrawerPageOpen). */
var sideDrawerSelfHidden = false;   // var: read by handlers set up above it
/* Hidden by itself, the screen asked whether its window is shown again every this many looks (about 10 s). */
const SIDE_DRAWER_HIDDEN_ASK_EVERY = 7;
/* Whether the screen shows the drawer's own window (api/routes.py drawer_window) - shown, when it cannot be told. */
async function sideDrawerWindowShown() {
  try { const said = await api.get("/api/side/drawer_window"); return !said || said.shown !== false; }
  catch (_err) { return true; }
}
function sideDrawerPageEmpty() {
  const column = $("#side-visual");
  return !sideDrawerNow || !column || column.hidden;
}
/* NEVER LEFT SHOWN EMPTY (the user, 2026-11-25: asked the model to do something, and an empty black drawer came out at the
   panel's left): a drawer still with nothing in it a few seconds after it was opened is shut, and the log told which and
   what it was told - what left it empty is found there. */
const SIDE_DRAWER_EMPTY_MS = 3000;
function sideDrawerPageWatchEmpty(which, said) {
  setTimeout(() => {
    if (sideDrawerNow !== which) return;
    const box = document.querySelector(`#side-visual [data-drawer="${which}"]`);
    const empty = !box || (!box.textContent.trim() && !box.querySelector("img, canvas, svg, textarea, iframe"));
    if (!empty) return;
    api.post("/api/side/drawer_empty", { which, told: `${Object.keys(said || {}).join(",")}; ${sideDrawerEmptiedSaid()}` }).catch(() => {});
    sideHideView();
  }, SIDE_DRAWER_EMPTY_MS);
}
/* The Work list an open is reading, till it is drawn (sideDrawerPageOpen). */
let sideOngoingOpening = null;
function sideDrawerPageOpen(which, said) {
  sideTrail(`the drawer page opens: ${which}`, { said });
  sideDrawerSelfHidden = false;                     // opened: looked at again
  sideSleep(false);
  sideDrawerLookAwhile("opened");
  if (which === "actions") which = "ongoing";       // the approvals are a category of the Work drawer (2026-11-26)
  if (!SIDE_DRAWERS[which]) { if (sideDrawerPageEmpty()) sideHideView(); return; }   // nothing it knows: not shown empty
  sideDrawerPageWatchEmpty(which, said);
  if (which === "ongoing") sideOngoingBox();
  if (which === "calendar") sideCalendarBox();
  if (which === "task") sideTaskBox();
  if (which === "handed") sideHandedCameFrom();          // back goes where it was opened from
  sidePick(which);
  const column = $("#side-visual");
  if (column) column.hidden = false;
  if (which === "actions") sideActionsLoad();
  if (which === "handed") {
    if (said && said.note) sideHandedPane(said.note);
    else if (!$("#side-drawer-handed .side-handed")) sideHandedList();
  }
  if (which === "collections") sideCollectionsLoad(true);
  if (which === "ongoing") {
    if (said && said.ongoing) sideOngoingOpen(String(said.ongoing));
    // TOLD AGAIN WHILE ITS LIST IS STILL BEING READ - the panel says "open" once more as the window is shown
    // (sideApartOpen) - that one reading stands (the user, 2026-12-08: asked twice, the second answer 2.5 s - "3个都改").
    else if (!sideOngoingOpening) {
      sideOngoingFresh();
      sideOngoingOpening = sideOngoingList(Number((said && said.clicked) || 0))
        .finally(() => { sideOngoingOpening = null; });
    }
  }
  if (which === "calendar") sideCalendarList();
  if (which === "task") { const id = String((said && said.task) || sideTask.id || ""); if (id) sideTaskShow(id); }
}
/* Emptied as its window is hidden: shown again, its first picture is no old drawer. */
function sideDrawerPageShut(by) {
  sideTrail("the drawer page is told to shut", { by });
  sideDrawerEmptiedBy(`told to close by the panel (${by || "?"})`);
  const column = $("#side-visual");
  if (column) column.hidden = true;
  sideDrawerNow = "";
  sideSleep(true);
  sideDrawerLookAwhile("emptied");                  // its window left out empty, it is caught
}
/* WHAT EMPTIED IT LAST, AND WHEN (the user, 2026-11-26: "你居然这么久了都还没加日志吗"): told to the log with an empty drawer
   shut, so what left it empty is read there, not guessed. */
const sideDrawerEmptied = { why: "the page loaded", at: Date.now() };
function sideCaller() {
  return String((new Error().stack || "").split(/\n/).slice(3, 6).map((one) => one.trim().split(" ")[1] || "").join(" < "));
}
function sideDrawerEmptiedBy(why) {
  sideDrawerEmptied.why = `${why} - ${sideCaller()}`;
  sideDrawerEmptied.at = Date.now();
}
function sideDrawerEmptiedSaid() {
  return `emptied ${Math.round((Date.now() - sideDrawerEmptied.at) / 1000)} s ago: ${sideDrawerEmptied.why}`;
}
/* The window narrow again, then the drawer gone - when the page is as narrow as the chat (its resize), at most
   SIDE_LEFT.shutMs after: the drawer seen till then, never the chat stretched over where it was. */
function sideLeftShut() {
  if (!sideLeftOn()) return Promise.resolve();
  if (sideLeft.closing) return sideLeft.closing;
  sideLeft.closing = new Promise((resolve) => {
    let timer = 0, over = false;
    const done = () => {
      if (over) return;
      over = true;
      window.removeEventListener("resize", look);
      clearTimeout(timer);
      document.body.classList.remove("side-left");
      const column = $("#side-visual");
      if (column && !sideDrawerNow) column.hidden = true;
      sideLeft.closing = null;
      resolve();
    };
    const look = () => { if (window.innerWidth <= sideLeft.chat + SIDE_LEFT.room) done(); };
    window.addEventListener("resize", look);
    timer = setTimeout(done, SIDE_LEFT.shutMs);
    api.post("/api/notifications/panel_drawer", { out: false })
      .then((said) => { if (!said || !said.in) done(); else look(); }).catch(done);
  });
  return sideLeft.closing;
}
/* Narrowed by anything else while it is out - put away to its tab, pinned again, its screen changed: shut with it. */
function sideLeftWatch() {
  window.addEventListener("resize", () => {
    if (!sideLeftOn() || sideLeft.closing) return;
    if (window.innerWidth > sideLeft.chat + SIDE_LEFT.room) { sideLeft.seenWide = true; return; }
    if (sideLeft.seenWide) sideHideView();
  });
  // PLAY OPENED, THE DRAWERS HIDDEN AS THE RAIL IS (body.side-playing; 2026-11-23: "play的时候按钮不用显示").
  new MutationObserver(() => {
    if (document.body.classList.contains("side-playing") && sideDrawerNow
        && (sideApart.on || sideLeftOn() || document.body.classList.contains("side-pop"))) sideHideView();
  }).observe(document.body, { attributes: true, attributeFilter: ["class"] });
  sideApartChannel();                                // the drawer's own window heard from (its × pressed there)
}
function sideOpenPop() {
  const column = $("#side-visual");
  if (!column) return;
  column.hidden = false;
  document.body.classList.add("side-pop");
}
async function sideOpenColumn() {
  const column = $("#side-visual");
  if (!column) return;
  column.hidden = false;
  let wide = false;
  if (!document.body.classList.contains("side-wide")) {
    try { wide = Boolean((await api.post("/api/notifications/panel_wide", { wide: true })).wide); }
    catch (_err) { wide = false; }
  } else wide = true;
  document.body.classList.toggle("side-wide", wide);
  document.body.classList.toggle("side-stacked", !wide);
}

/* ITS LAYERS (the user, 2026-11-16: "再展开一层sidebar（放在原先sidebar的左边)。里面有各种功能，包括刚刚的image"): one
   shown at a time, by its tab on the panel's left edge. */
// ONE BUTTON (the user, 2026-11-17: "所以你现在3个按钮，本质上只需要一个按钮"): the small screen (side-board.js) - the
// conversation's pictures are put in it from its own bar; what was told is in the chat.
// WHAT WAITS FOR THE USER'S CLICK, A TAB OF ITS OWN BELOW THEM (the user, 2026-11-22: "sidebar上专门有个小panel (在collection
// 旁边), 里面是pending的按钮请求 (给出context和原因)"); and WHAT WAS COLLECTED, beside it (the user, 2026-11-22: "侧边栏有个
// collections按钮") - read only, the newest first (sideCollectionsDraw). And THE CALENDAR THE AGENT KEEPS, last (the user,
// 2026-11-24: "这排按钮加一个calender 按钮，显示agent现在manage的calender") - sideCalendarList.
const SIDE_DRAWERS = { picture: "Draw on screen", handed: "Handed to you", actions: "Approvals", collections: "Collections",
  // "Work" (the user, 2026-11-25: "ongiong work变成work").
  ongoing: "Work", calendar: "Calendar",
  // A TASK ASKED IN THE CHAT, ITS PROGRESS (sideTaskOpen): opened from its own button under the collapse tab, not the rail.
  task: "Progress" };
/* NO INSTRUCTIONS BUTTON ON THE RAIL (the user, 2026-11-25: "这个instructions可以删掉。不需要存Instructions, 如果instructions是从
   chat里打开直接弹出来就行了，我可以关掉"): what is handed over still comes out at the panel's left when opened from the
   chat, and is closed there - no list of them kept to go back to. */
const SIDE_RAIL_LEFT_OUT = new Set(["handed", "actions", "task"]);     // the approvals: in the Work drawer (2026-11-26)
let sideDrawerNow = "";
/* Each drawer's section of the manual (resources/manual/), for its "?". */
const SIDE_DRAWER_HELP = { picture: "small-screen", handed: "handed-panel", actions: "approvals-and-questions",
  collections: "side-calendar-collections", ongoing: "work-panel", calendar: "side-calendar-collections", task: "chat-tasks" };
function sidePick(which) {
  // OPENED AFRESH: what is new is marked anew (sideWorkNew) - kept marked while it stays open, though counted seen.
  if (which === "ongoing" && sideDrawerNow !== "ongoing") { sideWorkNew.clear(); sideActions.newAtOpen.clear(); }
  sideDrawerNow = which;
  const column = $("#side-visual");
  if (!column) return;
  column.querySelectorAll("[data-drawer]").forEach((one) => { one.hidden = one.dataset.drawer !== which; });
  column.dataset.now = which;                     // the instructions bring their own head (sideHandedPane)
  sideDrawerSizeSet(sideDrawerSizeKept(), false);   // as tall as it was left, each its own (2026-12-11)
  const title = $("#side-drawer-title");
  if (title) title.textContent = SIDE_DRAWERS[which] || "";
  // ITS "?" (instruction.js; the user, 2026-12-03): the manual's section of this drawer - described, and talked of.
  const help = SIDE_DRAWER_HELP[which];
  if (title && help && typeof instrHelpHtml === "function") title.insertAdjacentHTML("beforeend", instrHelpHtml(help));
  // THE INSTRUCTIONS OPENED FROM A TAB KEEP THAT TAB LIT (the user, 2026-11-26: "我点open the instructions之后就没有标蓝了，
  // 再返回还是没有标蓝"): the tab it came from, not the instructions' own.
  if (which !== "handed") sideHandedFrom = "";
  const lit = which === "handed" && sideHandedFrom ? sideHandedFrom : which;
  document.querySelectorAll(".side-rail button").forEach((one) =>
    one.setAttribute("aria-pressed", String(one.dataset.drawer === lit)));
}
async function sideDrawer(which) {
  sideTrail(`a drawer asked: ${which}`);
  if (SIDE_TRAIL_ON !== false) sideClickedAt = Date.now();    // its list timed from here (sideApartSay)
  if (which === "actions") which = "ongoing";       // the approvals are a category of the Work drawer (2026-11-26)
  const column = $("#side-visual");
  if (!column) return;
  // THE SMALL SCREEN, OVER THE TOP OF THE CHAT (side-board.js) - the panel not made wider.
  if (which === "picture" && typeof sideBoardToggle === "function") {
    if ($("#notes-close")?.textContent === "«") {
      try { await api.post("/api/notifications/panel_toggle", {}); sidePeeking(false); } catch (_err) { /* as it is */ }
    }
    if (sideLeftOn() && sideDrawerNow) await sideHideView();   // over the chat alone: the drawer at its left shut first
    sideBoardToggle();
    return;
  }
  if (sideDrawerNow === which && (sideApart.on || !column.hidden)) { sideHideView(); return; }
  if (sideLeft.closing) await sideLeft.closing;      // one shutting: shut first, then this one opened
  // Put away to its tab: brought back first.
  if ($("#notes-close")?.textContent === "«") {
    try { await api.post("/api/notifications/panel_toggle", {}); sidePeeking(false); } catch (_err) { /* as it is */ }
  }
  if (which === "ongoing") sideOngoingBox();         // its box made before it is picked
  if (which === "calendar") sideCalendarBox();
  sidePick(which);
  if (which === "picture" && !$("#side-visual-body").children.length) {
    $("#side-visual-body").innerHTML = `<p class="side-drawer-empty">${escapeHtml("No picture yet - the agent draws one beside an answer when it helps.")}</p>`;
  }
  if (which === "images") sideDrawImages();
  // OUT TO THE PANEL'S LEFT, THE CHAT WHOLE BESIDE IT (the user, 2026-11-24: "弹在sidebar左边"), quickly - not the old
  // widening (2026-11-23: "每次展开都很卡") - and with nothing flashing ("能不能有不闪的方法"): in the drawer's own window,
  // which reads what goes in it itself; where there is none, the panel widened, or the small panel (sideOpenAside).
  if (SIDE_POP_DRAWERS.has(which)) { if (await sideOpenAside()) return; }
  else await sideOpenColumn();
  if (which === "told") sideDrawTold();
  if (which === "actions") sideActionsLoad();
  if (which === "handed" && !$("#side-drawer-handed .side-handed")) sideHandedList();
  if (which === "collections") sideCollectionsLoad(true);
  if (which === "ongoing") { sideOngoingFresh(); sideOngoingList(); }
  if (which === "calendar") sideCalendarList();     // read again each time it opens (the user, 2026-11-24)
}

/* -- WHAT WAITS FOR THE USER'S CLICK (common/action_requests.py; the user, 2026-11-22: "每次有网站登录请求，购买请求等，全部
   都需要我按钮点击（在sidebar里，agent是不能操作sidebar的按钮的)"): each sign-in, message, invitation, deletion or publishing
   the agent asks - what, why, for which work, what approving it does - with Approve and Decline. Never a payment: paying
   is never the agent's (2026-11-22: "算了，你把所有信用卡功能都撤销"). A press counts at once here, then goes to the agent (POST /api/action-requests/<id>/approve or /decline):
   nothing else approves one - no tool, no words in a chat or on a page. The agent's own words are its own
   (.chat-message), never looked up to be translated. -- */
const SIDE_ACTION_KINDS = { login: "Sign-in", send: "Send", invite: "Invitation", delete: "Delete", publish: "Publish",
  other: "Something else", account: "Add an account", command: "Run as you", screen: "Use your screen",
  more: "More for an account", run: "Run a command", outside: "Run a command" };
/* A card of one command, run once as it shows: the chat's, in the background; a work's, outside its sandbox (2026-12-10). */
const sideRunsOne = (one) => one.kind === "run" || one.kind === "outside";
// pressed here: id -> { row, how }; a paused work's question answered here: its key -> { row, said }
const sideActions = { pending: [], pressed: new Map(), decided: new Set(), waiting: [], answered: new Map(), left: 0, fresh: 0,
  newAtOpen: new Set() };   // not seen when the drawer showed them: marked new till it is opened again (sidePick)
const SIDE_APPROVALS_SEEN = "side-approvals-seen";
async function sideActionsLoad() {
  let said;
  try { said = await api.get("/api/action-requests"); } catch (_err) { return; }
  sideActions.pending = said.pending || [];
  // RUN AS YOU, WHAT CAME OF IT (the user, 2026-11-29: "为什么没有一个side panel给我看他的progress"): each card of
  // commands run lately, kept in sight with each step's end.
  sideActions.ran = (said.recent || []).filter((one) => one.kind === "command" && one.status === "used"
    && Date.now() - Date.parse(one.used_at || one.answered_at || 0) < 30 * 60 * 1000);
  sideActions.waiting = Array.isArray(said.waiting) ? said.waiting : [];
  sideActions.approved = Array.isArray(said.approved) ? said.approved : [];
  sideActions.screenHeld = String(said.screen_held || "");
  sideActionsDraw();
}
document.addEventListener("click", async (event) => {
  const at = event.target.closest && event.target.closest("[data-action-takeback]");
  if (!at || !event.isTrusted) return;
  at.disabled = true;
  try { await api.post(`/api/action-requests/${encodeURIComponent(at.dataset.actionTakeback)}/take-back`, {}); }
  catch (err) { toast(err.message, "error"); }
  sideActionsLoad();
});
function sideActionsCount() {
  // ITS COUNT: the clicks asked and the works paused for an answer (the user, 2026-11-24: "变成waiting for you").
  const left = sideActions.pending.filter((one) => !one.task && !sideActions.pressed.has(one.id)).length;
  sideActions.left = left;
  sideActions.asked = sideActions.waiting.filter((one) => !sideActions.answered.has(one.key)).length;
  // ON THE ONE BUTTON, ONLY THE APPROVALS NOT SEEN YET (the user, 2026-11-26): seen once the drawer shows them - this
  // viewer's own, kept.
  const keys = [...sideActions.pending.filter((one) => !one.task && !sideActions.pressed.has(one.id)).map((one) => `r:${one.id}`),
    ...sideActions.waiting.filter((one) => !sideActions.answered.has(one.key)).map((one) => `w:${one.key}`)];
  let seen = [];
  try { seen = JSON.parse(localStorage.getItem(SIDE_APPROVALS_SEEN) || "[]"); } catch (_err) { seen = []; }
  if ($("#side-drawer-actions") && sideDrawerNow === "ongoing" && !document.hidden) {
    const before = new Set(seen);
    keys.filter((key) => !before.has(key)).forEach((key) => sideActions.newAtOpen.add(key));
    seen = [...new Set([...seen, ...keys])].slice(-400);
    try { localStorage.setItem(SIDE_APPROVALS_SEEN, JSON.stringify(seen)); } catch (_err) { /* counted again next time */ }
  }
  const known = new Set(seen);
  sideActions.fresh = keys.filter((key) => !known.has(key)).length;
  sideOngoingCount(sideOngoingCount.last || 0);
}
/* -- AN ACCOUNT ASKED FOR, ADDED HERE (common/action_requests.py request_account; the user, 2026-11-29: "模型应该直接有一个
   request (在approval里）告诉我是什么账号，什么网站 让我approve login"): the site it will be bound to, what it is for and what it
   may do; "Add it here" opens its form in the card - the password or key typed here goes to the app alone (POST
   /api/action-requests/<id>/account, behind the key), never to an agent - a Chrome Web Store account by signing in to
   Google. Added: said back here, plainly. -- */
const SIDE_ACCOUNT_KINDS = { password: "A website's sign-in", chrome_web_store: "Chrome Web Store",
  firefox_addons: "Firefox Add-ons", api_token: "An API token" };
const SIDE_ACCOUNT_MAY = { login: "Sign in and look - no click needed", submit: "Send, upload and publish - each time with your click" };
function sideAccountField(label, name, { value = "", secret = false, optional = false } = {}) {
  return `<label class="side-account-field"><span>${escapeHtml(label)}</span>${optional ? ` <span class="muted">${escapeHtml("(optional)")}</span>` : ""}
    <input name="${escapeHtml(name)}"${secret ? ' type="password" autocomplete="new-password"' : ' autocomplete="off"'} value="${escapeHtml(value)}"></label>`;
}
function sideAccountHtml(one) {
  const kept = sideActions.pressed.get(one.id) || {};
  const asks = one.asks || {};
  const kind = asks.account_kind || "password";
  const hints = asks.hints || {};
  const line = (label, html) => (html ? `<p class="side-action-line"><span class="side-action-label">${escapeHtml(label)}</span> ${html}</p>` : "");
  const words = (text) => (text ? `<span class="chat-message">${linkify(escapeHtml(text))}</span>` : "");
  const work = one.project_title || one.project || "";
  const forWork = work && one.run ? `<button type="button" class="side-action-link chat-message" data-action-open="${escapeHtml(one.run)}"
      title="${escapeHtml("Open its work's logs")}">${escapeHtml(work)}</button>` : words(work);
  const may = (asks.actions || []).map((a) => `<span>${escapeHtml(SIDE_ACCOUNT_MAY[a] || a)}</span>`).join("<br>");
  let fields = sideAccountField("Name", "name", { value: asks.name || "" });
  if (kind === "password") {
    fields += sideAccountField("User name or email", "username", { value: hints.username || "" })
      + sideAccountField("Password", "password", { secret: true })
      + sideAccountField("Authenticator secret", "totp", { secret: true, optional: true });
  } else if (kind === "firefox_addons") {
    fields += sideAccountField("Add-on id (its guid or slug)", "addon_id", { value: hints.addon_id || "" })
      + sideAccountField("JWT issuer", "jwt_issuer") + sideAccountField("JWT secret", "jwt_secret", { secret: true })
      + `<p class="side-account-note"><a href="https://addons.mozilla.org/developers/addon/api/key/" target="_blank" rel="noopener">${
        escapeHtml("Get the two keys: Developer Hub > Manage API Keys")}</a></p>`;
  } else if (kind === "chrome_web_store") {
    fields += sideAccountField("Extension item id", "item_id", { value: hints.item_id || "" });
    // ITS PUBLISHER'S OWN ID (the user, 2026-11-29: "添加账号的卡上加一栏"发布者 ID"，附上去哪里找它的说明").
    fields += sideAccountField("Publisher ID (Developer Dashboard > Account)", "publisher_id", { value: hints.publisher_id || "" })
      + `<p class="side-account-note"><a href="https://chrome.google.com/webstore/devconsole/" target="_blank" rel="noopener">${
        escapeHtml("Find it: Chrome Web Store Developer Dashboard > Account")}</a></p>`;
    fields += asks.google_client
      ? `<p class="side-account-note">${escapeHtml("Google's own page opens in your browser: sign in and press Allow. Only the Chrome Web Store is allowed - nothing else of your Google account, and no password is kept.")}</p>`
      : sideAccountField("OAuth client id (Google Cloud > Credentials)", "client_id")
        + sideAccountField("OAuth client secret", "client_secret", { secret: true });
  } else {
    fields += sideAccountField("Header (default Authorization)", "header", { optional: true })
      + sideAccountField("Token", "token", { secret: true });
  }
  const said = kept.how === "added"
    ? `<p class="side-action-said">✓ <span>${escapeHtml("Added")}</span> - <span class="chat-message">${escapeHtml(kept.said || "")}</span></p>`
    : kept.how === "declined" ? `<span class="side-action-said">${escapeHtml("Declined")}</span>` : "";
  return `<div class="side-action side-account${kept.how ? ` pressed ${kept.how === "added" ? "approved" : kept.how}` : ""}" data-action-request="${escapeHtml(one.id)}">
    <div class="side-action-head"><span class="side-action-kind">${escapeHtml(SIDE_ACTION_KINDS.account)}</span>
      <span class="muted"><span>${escapeHtml("Expires")}</span> ${escapeHtml(notesAt(one.expires_at))}</span></div>
    <div class="side-action-what chat-message">${escapeHtml(one.what)}</div>
    ${line("Why:", words(one.why))}
    ${line("For:", forWork)}
    ${line("Site:", one.site ? `<code>${escapeHtml(one.site)}</code>` : "")}
    ${line("Kind:", `<span>${escapeHtml(SIDE_ACCOUNT_KINDS[kind] || kind)}</span>`)}
    ${line("It may:", may)}
    ${line("If you add it:", words(one.does))}
    ${said || `<div class="side-action-buttons">
        <button type="button" class="small" data-account-open="${escapeHtml(one.id)}">${escapeHtml("Add it here")}</button>
        <button type="button" class="small secondary" data-action-decline="${escapeHtml(one.id)}">${escapeHtml("Decline")}</button></div>
      <form class="side-account-form" data-account-ask="${escapeHtml(one.id)}" data-kind="${escapeHtml(kind)}" autocomplete="off" hidden>
        ${fields}
        <button type="submit" class="small">${escapeHtml(kind === "chrome_web_store" ? "Sign in with Google and add" : "Add the account")}</button>
        <p class="side-account-error" hidden></p>
      </form>`}
  </div>`;
}
document.addEventListener("click", (event) => {
  const at = event.target.closest && event.target.closest("#side-drawer-actions [data-account-open], #side-drawer-task [data-account-open]");
  if (!at || !event.isTrusted) return;               // a person's press only
  const form = at.closest(".side-account").querySelector(".side-account-form");
  if (!form) return;
  form.hidden = !form.hidden;
  if (!form.hidden) (form.querySelector('input[name="password"], input[name="jwt_issuer"], input[name="item_id"], input[name="token"]') || form.querySelector("input"))?.focus();
});
document.addEventListener("submit", async (event) => {
  const form = event.target.closest && event.target.closest("#side-drawer-actions .side-account-form, #side-drawer-task .side-account-form");
  if (!form) return;
  event.preventDefault();
  if (!event.isTrusted) return;                      // a person's press only
  const id = form.dataset.accountAsk;
  const row = sideActions.pending.find((one) => one.id === id);
  if (!row || sideActions.pressed.has(id)) return;
  const v = (name) => (form.elements[name] ? form.elements[name].value.trim() : "");
  const kind = form.dataset.kind;
  const body = { name: v("name"), username: v("username"),
    secrets: kind === "password" ? { password: v("password"), totp: v("totp") }
      : kind === "firefox_addons" ? { jwt_issuer: v("jwt_issuer"), jwt_secret: v("jwt_secret") }
      : kind === "api_token" ? { token: v("token") } : {},
    extra: { item_id: v("item_id"), publisher_id: v("publisher_id"), addon_id: v("addon_id"), header: v("header") },
    client_id: v("client_id"), client_secret: v("client_secret") };
  const error = form.querySelector(".side-account-error");
  const button = form.querySelector('button[type="submit"]');
  error.hidden = true;
  button.disabled = true;
  if (kind === "chrome_web_store") button.textContent = sideWords("Waiting for Google - sign in and press Allow there");
  try {
    const said = await api.post(`/api/action-requests/${encodeURIComponent(id)}/account`, body);
    form.reset();
    sideActions.pressed.set(id, { row, how: "added", said: said.said || "" });
    sideActionsDraw();
    toast(sideWords("Account added"));
    setTimeout(() => { sideActions.pressed.delete(id); sideActionsLoad(); }, 15000);
  } catch (err) {
    error.textContent = err.message;
    error.hidden = false;
    button.disabled = false;
    button.textContent = sideWords(kind === "chrome_web_store" ? "Sign in with Google and add" : "Add the account");
  }
});
/* WHAT A REQUEST SENDS, WHOLE AND READABLE (the user, 2026-11-29: "我不能看到他的release note"): its body as kept
   (common/action_requests.py `shows`) - each text in it under its name, its lines kept; the rest as JSON - folded. */
/* A CARD'S ITEMS, [title, detail] each: those its asker gave, else made of what it sends - each field of it, and a
   field written as a list, each of its points (its first words the title, the whole its detail). */
function sideCardItems(one) {
  const asks = one.asks || {};
  if (Array.isArray(asks.items) && asks.items.length) return asks.items.map((item) => [String(item.title || ""), String(item.detail || "")]);
  if (!asks.shows) return [];
  let data = null;
  try { data = JSON.parse(asks.shows); } catch (_err) { data = null; }
  const fields = [];
  const walk = (value, name) => {
    if (typeof value === "string") fields.push([name, value]);
    else if (value && typeof value === "object" && !Array.isArray(value)) Object.keys(value).forEach((key) => walk(value[key], name ? `${name} · ${key}` : key));
    else fields.push([name, JSON.stringify(value, null, 2)]);
  };
  if (data !== null && typeof data === "object") walk(data, ""); else fields.push(["", String(asks.shows)]);
  const head = (text) => {
    const flat = String(text).replace(/^\s*(?:[-*•]|\d+[.)])\s+/, "").replace(/\s+/g, " ").trim();
    const stop = flat.search(/[.。!?！？](\s|$)/);
    const first = stop > 0 && stop < 100 ? flat.slice(0, stop + 1) : flat;
    return first.length > 100 ? `${first.slice(0, 97)}…` : first;
  };
  const out = [];
  fields.forEach(([name, text]) => {
    const parts = String(text).split(/\n\s*\n|\n(?=\s*(?:[-*•]|\d+[.)])\s)/).map((part) => part.trim()).filter(Boolean);
    const listed = parts.filter((part) => /^(?:[-*•]|\d+[.)])\s/.test(part)).length >= 2;
    if (listed) parts.forEach((part) => out.push([head(part), part]));
    else out.push([name || head(text), String(text)]);
  });
  return out;
}
/* WHAT GOES OUT, READ BY THE CODE (common/sent_package.py; the user, 2026-12-01: "你起码得列出来你传的zip的位置什么的，这样我
   可以自己查看吧"): each file sent - a press shows it in its folder - with its size and sha256; what is in the package,
   beside what was sent to the same place last, a permission or a site added or taken away marked; the place's own page. */
/* WHAT CHANGED SINCE THE TEXT LAST SENT TO THE SAME PLACE (common/action_requests.py `_changes`; the user, 2026-12-01:
   "文字的'和上次比'"): the lines taken away and those added - or that it is the same. */
function sideChangesHtml(changes) {
  if (!changes || !changes.since) return "";
  const when = escapeHtml(notesAt(changes.since));
  if (changes.same) return `<p class="side-action-line muted">${escapeHtml(sideWords("The same as what was sent there last"))} (${when}).</p>`;
  const lines = [...(changes.removed || []).map((line) => `<li class="side-change-gone chat-message">− ${escapeHtml(line)}</li>`),
    ...(changes.added || []).map((line) => `<li class="side-change-new chat-message">+ ${escapeHtml(line)}</li>`)];
  return `<div class="side-action-changes"><div class="side-action-label">${escapeHtml(sideWords("Changed since what was sent there last"))} (${when})</div>
    <ul class="side-change-list">${lines.join("")}</ul></div>`;
}
function sideSentSize(bytes) {
  const n = Number(bytes) || 0;
  return n >= 1048576 ? `${(n / 1048576).toFixed(1)} MB` : n >= 1024 ? `${Math.round(n / 1024)} KB` : `${n} B`;
}
/* WHERE IT GOES, IN SIGHT (common/account_web.py `_target`; the user, 2026-12-04: a card went to the old Chrome item kept
   with the account - the agent named none - its overview naming the new one; "可以的"): the store's item or add-on, and,
   when it is the id kept with the account, said so to be checked before approving. */
function sideTargetHtml(asks) {
  if (!asks || !asks.target) return "";
  const kept = asks.target_kept ? ` <span class="side-action-match differs">${escapeHtml(sideWords(
    "The id kept with the account - the agent named none. Check it is the right one."))}</span>` : "";
  return `<p class="side-action-line"><span class="side-action-label">${escapeHtml(sideWords("Goes to:"))}</span> <code>${
    escapeHtml(asks.target)}</code>${kept}</p>`;
}
function sideSentHtml(one) {
  const asks = one.asks || {};
  const sent = (asks.sent || []).filter((file) => file && file.path);
  const lines = asks.package || [];
  if (!sent.length && !lines.length && !asks.page) return "";
  const files = sent.map((file) => `<div class="side-sent-file">${one.run
    ? `<button type="button" class="side-file-link" data-file-run="${escapeHtml(one.run)}" data-file-path="${escapeHtml(file.path)}"
        title="${escapeHtml(file.path)}">${escapeHtml(String(file.path).split(/[\\/]/).pop())}</button>`
    : `<span class="chat-message" title="${escapeHtml(file.path)}">${escapeHtml(String(file.path).split(/[\\/]/).pop())}</span>`}
    <span class="muted">${escapeHtml(sideSentSize(file.size))} · sha256 <code title="${escapeHtml(file.sha256 || "")}">${
      escapeHtml(String(file.sha256 || "").slice(0, 12))}</code></span>
    <div class="muted side-sent-path">${escapeHtml(file.path)}</div></div>`).join("");
  const listed = lines.length ? `<ol class="side-sent-package">${lines.map((line) => line.detail
    ? `<li class="${line.changed ? "side-sent-changed" : ""}"><details><summary class="chat-message">${escapeHtml(line.title || "")}</summary>
        <div class="side-action-item-detail chat-message">${escapeHtml(line.detail)}</div></details></li>`
    : `<li class="${line.changed ? "side-sent-changed" : ""}"><span class="chat-message">${escapeHtml(line.title || "")}</span></li>`).join("")}</ol>` : "";
  const page = asks.page ? `<p class="side-action-line"><span class="side-action-label">${escapeHtml(sideWords("On the store:"))}</span>
    <a href="${escapeHtml(asks.page)}">${escapeHtml(sideWords("its page there"))}</a></p>` : "";
  return `<div class="side-action-sent"><div class="side-action-label">${escapeHtml(sideWords("What is sent"))}</div>${files}${
    listed ? `<div class="side-action-label">${escapeHtml(sideWords("What is in the package"))} (${lines.length})</div>${listed}` : ""}${page}</div>`;
}
function sideShowsHtml(shows) {
  let data = null;
  try { data = JSON.parse(shows); } catch (_err) { data = null; }
  const parts = [];
  const walk = (value, name) => {
    if (typeof value === "string") parts.push([name, value]);
    else if (value && typeof value === "object" && !Array.isArray(value)) Object.keys(value).forEach((key) => walk(value[key], name ? `${name} · ${key}` : key));
    else parts.push([name, JSON.stringify(value, null, 2)]);
  };
  if (data !== null && typeof data === "object") walk(data, ""); else parts.push(["", String(shows)]);
  return `<details class="side-action-shows"><summary>${escapeHtml(sideWords("What it sends"))}</summary>${parts.map(([name, text]) =>
    `${name ? `<div class="side-action-shows-name">${escapeHtml(name)}</div>` : ""}<div class="side-action-shows-text chat-message">${escapeHtml(text)}</div>`).join("")}</details>`;
}
/* A REQUEST'S CARD IN APPROVALS, SHOWN (from a task's "See it in Approvals"): its category opened, it scrolled to and
   marked a moment - drawn a little after the drawer opens, so looked for a while. */
function sideActionFocus(id, tries = 0) {
  if (!id) return;
  const card = document.querySelector(`#side-drawer-actions [data-action-request="${CSS.escape(String(id))}"]`);
  if (!card) { if (tries < 20) setTimeout(() => sideActionFocus(id, tries + 1), 150); return; }
  const cat = card.closest("details");
  if (cat) cat.open = true;
  card.scrollIntoView({ block: "center", behavior: "smooth" });
  card.classList.add("side-action-focus");
  setTimeout(() => card.classList.remove("side-action-focus"), 2400);
}
function sideActionHtml(one) {
  if (one.kind === "account") return sideAccountHtml(one);
  const pressed = (sideActions.pressed.get(one.id) || {}).how || "";
  const line = (label, html) => (html ? `<p class="side-action-line"><span class="side-action-label">${escapeHtml(label)}</span> ${html}</p>` : "");
  const words = (text) => (text ? `<span class="chat-message">${linkify(escapeHtml(text))}</span>` : "");
  // FOR: ITS TASK BY NAME, ITS PANEL A PRESS AWAY (the user, 2026-12-01: "For只显示任务名（...），点了打开这个任务的进度面板
  // ... 不再开日志文件夹" - "这个可以的"); a work that is no task: its name, no logs opened.
  const work = one.project_title || one.project || "";
  const forWork = one.task ? `<button type="button" class="side-action-link chat-message" data-task-open="${escapeHtml(one.task)}"
      title="${escapeHtml(sideWords("See its progress"))}">${escapeHtml(one.task_label || work)}</button>`
    : words(work.length > 80 ? `${work.slice(0, 77)}…` : work);
  // ONE CARD, ONE SHAPE (the user, 2026-11-30: "你的卡同一结构，改成概述+条目+细节，其中有类似现在这样的draft要加附录";
  // "附录里面都是本地超链接类型的"): its OVERVIEW first - the asker's words, else what it is and what approving does;
  // its ITEMS, each a line opened to its detail; its APPENDIX, local links, each said the same as what is sent or not;
  // the rest - how it goes, where, with which account - small at its end.
  const asks = one.asks || {};
  const overview = asks.overview || "";
  const items = sideCardItems(one);
  const files = (asks.files || []).filter(Boolean);
  const matches = asks.appendix_matches || {};
  return `<div class="side-action${pressed ? ` pressed ${pressed}` : ""}${one.kind === "screen" ? " side-action-screen" : ""}" data-action-request="${escapeHtml(one.id)}">
    <div class="side-action-head"><span class="side-action-kind">${escapeHtml(SIDE_ACTION_KINDS[one.kind] || one.kind)}</span>
      ${one.kind === "outside" || one.kind === "screen" ? ""        /* waits till answered: no time to say */
        : `<span class="muted"><span>${escapeHtml("Expires")}</span> ${escapeHtml(notesAt(one.expires_at))}</span>`}</div>
    <div class="side-action-overview chat-message">${linkify(escapeHtml(overview || one.what))}</div>
    ${overview ? "" : line("If you approve:", words(one.does))}
    ${line("Why:", words(one.why))}
    ${line("For:", forWork)}
    ${sideTargetHtml(asks)}
    ${sideSentHtml(one)}
    ${sideChangesHtml(asks.changes)}
    ${items.length ? `<div class="side-action-items"><div class="side-action-label">${escapeHtml(sideWords("What is in it"))} (${items.length})</div>
      <ol>${items.map(([title, detail]) => detail && detail !== title
        ? `<li><details><summary class="chat-message">${escapeHtml(title)}</summary><div class="side-action-item-detail chat-message">${escapeHtml(detail)}</div></details></li>`
        : `<li><span class="chat-message">${escapeHtml(title)}</span></li>`).join("")}</ol></div>` : ""}
    ${files.length && one.run ? `<div class="side-action-appendix"><div class="side-action-label">${escapeHtml(sideWords("Appendix"))}</div>${files.map((path) =>
      `<div><button type="button" class="side-file-link" data-file-run="${escapeHtml(one.run)}" data-file-path="${escapeHtml(path)}"
        title="${escapeHtml(path)}">${escapeHtml(String(path).split(/[\\/]/).pop())}</button>${path in matches
        ? ` <span class="side-action-match ${matches[path] ? "same" : "differs"}">${escapeHtml(sideWords(matches[path]
          ? "the same as what is sent" : "NOT the same as what is sent"))}</span>` : ""}</div>`).join("")}</div>` : ""}
    ${one.kind === "command" ? sideCommandsHtml(one) : sideRunsOne(one) ? sideRunHtml(one) : ""}
    <details class="side-action-more"><summary>${escapeHtml(sideWords("How it goes"))}</summary>
      ${overview ? `<div class="side-action-what chat-message">${linkify(escapeHtml(one.what))}</div>` : ""}
      ${overview ? line("If you approve:", words(one.does)) : ""}
      ${line("Site:", one.site ? `<code>${escapeHtml(one.site)}</code>` : "")}
      ${line("Account:", words(one.account))}
      ${asks.shows && !sideRunsOne(one) ? sideShowsHtml(asks.shows) : ""}</details>
    <div class="side-action-buttons">${pressed
      ? `<span class="side-action-said">${escapeHtml(pressed === "approved" ? (one.kind === "command" ? "Approved - running them now" : sideRunsOne(one) ? "Approved - running it now" : sideWords("Approved - good once")) : "Declined")}</span>`
      : `<button type="button" class="small" data-action-approve="${escapeHtml(one.id)}">${escapeHtml(one.kind === "command" || sideRunsOne(one) ? "Approve and run" : "Approve")}</button>
        <button type="button" class="small secondary" data-action-decline="${escapeHtml(one.id)}">${escapeHtml("Decline")}</button>
        ${sideChatAboutHtml({ kind: "approval", id: String(one.id || ""),
          title: String((one.asks || {}).overview || one.what || "").slice(0, 160) })}`}</div>
  </div>`;
}
/* COMMANDS RUN AS YOU (common/local_commands.py; the user, 2026-11-29: "新审批'用你的登录替你执行' ... 可以的"; "允许用户把这个
   命令添加进permanent allow"): each exact command, whole, and the folder it runs in - what Approve runs, once; ALWAYS ALLOW
   these exact commands there (Settings > Accounts takes one away) - never offered for one that deletes. */
function sideCommandsRanHtml(one) {
  const result = (one.asks || {}).result || {};
  const steps = (result.steps || []).map((step) => `<li class="${step.code === 0 ? "ok" : "failed"}"><span aria-hidden="true">${
    step.code === 0 ? "✓" : "✗"}</span> <code class="chat-message">${escapeHtml(step.command || "")}</code>${
    step.code === 0 ? "" : `<pre class="chat-message">${escapeHtml(String(step.out || "").slice(0, 600))}</pre>`}</li>`).join("");
  return `<div class="side-action side-commands-ran" data-action-request="${escapeHtml(one.id)}">
    <div class="side-action-head"><span class="side-action-kind">${escapeHtml(sideWords("Ran as you"))}</span>
      <span class="muted">${escapeHtml(notesAt(one.used_at || one.answered_at))}</span></div>
    <div class="side-action-what chat-message">${escapeHtml(one.what || "")}</div>
    <p class="side-action-line">${escapeHtml(sideWords(result.ok ? "All ran." : "Stopped at a step that failed."))}${
      (one.asks || {}).by_rule ? ` <span class="muted">${escapeHtml(sideWords("(you always allow these)"))}</span>` : ""}</p>
    <ol class="side-commands-list side-commands-steps">${steps}</ol></div>`;
}
/* WHAT A PUSH CARRIES, READ BY THE CODE (common/local_commands.py push_summary; the user, 2026-12-01: "git 改动摘要"):
   its commits and the files they change, as this computer last knew the remote; a new branch said so. */
function sidePushesHtml(pushes) {
  return pushes.map((push) => {
    const commits = push.commits || [];
    const stat = push.stat || [];
    const head = push.new_branch
      ? sideWords("A new branch there - its commits not on any remote:")
      : `${sideWords("Pushes onto")} ${push.base}:`;
    return `<div class="side-action-pushes"><div class="side-action-label">${escapeHtml(head)} ${escapeHtml(String(commits.length + (push.more_commits || 0)))} ${escapeHtml(sideWords("commit(s)"))}</div>
      ${commits.length ? `<ol class="side-sent-package">${commits.map((line) => `<li><code class="chat-message">${escapeHtml(line)}</code></li>`).join("")}${
        push.more_commits ? `<li class="muted">${escapeHtml(`… ${push.more_commits} more`)}</li>` : ""}</ol>` : `<p class="muted">${escapeHtml(sideWords("Nothing new to push."))}</p>`}
      ${stat.length ? `<details><summary>${escapeHtml(sideWords("Files changed"))}: ${escapeHtml(stat[stat.length - 1])}</summary>
        <div class="side-action-item-detail chat-message">${escapeHtml(stat.slice(0, -1).join("\n"))}</div></details>` : ""}</div>`;
  }).join("");
}
function sideCommandsHtml(one) {
  const asks = one.asks || {};
  const list = (asks.shown || []).map((command) => `<li><code class="chat-message">${escapeHtml(command)}</code></li>`).join("");
  return `<div class="side-commands"><p class="side-action-line"><span class="side-action-label">${escapeHtml("Runs, as you, in:")}</span>
      <code class="chat-message">${escapeHtml(asks.folder || "")}</code></p>
    <ol class="side-commands-list">${list}</ol>
    ${sidePushesHtml(asks.pushes || [])}
    ${asks.deletes ? `<p class="side-action-line muted">${escapeHtml("One of them deletes something - asked each time, never always allowed.")}</p>`
      : `<label class="side-commands-always"><input type="checkbox" data-action-always="${escapeHtml(one.id)}"> <span>${escapeHtml("Always allow these exact commands here")}</span></label>`}</div>`;
}
/* A COMMAND THE CHAT RUNS IN THE BACKGROUND (agent/chat_commands.py; the user, 2026-12-10: "聊天 agent 也能直接在后台跑命令"):
   whole, where it runs, and why it was not run without a click - what Approve runs, once. */
function sideRunHtml(one) {
  const asks = one.asks || {};
  return `<pre class="side-run-command chat-message">${escapeHtml(asks.shows || "")}</pre>
    <p class="side-action-line"><span class="side-action-label">${escapeHtml(sideWords("Runs in:"))}</span>
      <code class="chat-message">${escapeHtml(asks.cwd || "")}</code> <span class="muted">(${escapeHtml(asks.shell || "")})</span></p>
    ${asks.judged ? `<p class="side-action-line"><span class="side-action-label">${escapeHtml(sideWords("Why it asks:"))}</span>
      <span class="chat-message">${escapeHtml(asks.judged)}</span></p>` : ""}
    ${(asks.tried || []).length ? `<details><summary>${escapeHtml(sideWords("Ways it tried first"))} · ${asks.tried.length}</summary><ul>${
      asks.tried.map((way) => `<li class="chat-message">${escapeHtml(way)}</li>`).join("")}</ul></details>` : ""}`;
}
/* THE SCREEN'S CARD IN THE CHAT (the user, 2026-11-29: "agent可以自己调用，但是会有一个approve按钮，我点了之后进入倒计时"):
   asked by the agent's own turn (app.py `_screen_approval`) - shown at the chat's end, under the turn that waits for it,
   with Approve and Decline; pressed, it says so and goes when it is no longer waited for. The same card is in Approvals. */
function sideScreenAsksDraw() {
  if (SIDE_DRAWER_PAGE || !SIDE_LOG) return;
  const waiting = sideActions.pending.filter((one) => one.kind === "screen" || one.kind === "run");
  const ids = new Set(waiting.map((one) => one.id));
  SIDE_LOG.querySelectorAll(".side-screen-ask").forEach((card) => {
    if (!ids.has(card.dataset.screenAsk) && !card.dataset.pressed) card.remove();
  });
  waiting.forEach((one) => {
    if (SIDE_LOG.querySelector(`.side-screen-ask[data-screen-ask="${CSS.escape(one.id)}"]`)) return;
    const card = document.createElement("div");
    const run = one.kind === "run";
    card.className = `side-screen-ask${run ? " side-run-ask" : ""}`;
    card.dataset.screenAsk = one.id;
    card.innerHTML = run ? `<p class="side-screen-ask-head">${escapeHtml(sideWords("Run this command?"))}</p>
      <p class="chat-message">${escapeHtml(one.why || "")}</p>
      ${sideRunHtml(one)}
      <p class="muted side-screen-ask-note">${escapeHtml(sideWords("It runs in the background, once - your mouse and keyboard stay yours."))}</p>
      <label class="side-commands-always"><input type="checkbox" data-run-always="${escapeHtml(one.id)}"> <span>${escapeHtml(sideWords("Always allow this exact command in this folder"))}</span></label>
      <div class="side-action-buttons"><button type="button" class="small" data-screen-approve="${escapeHtml(one.id)}">${escapeHtml(sideWords("Approve and run"))}</button>
        <button type="button" class="small secondary" data-screen-decline="${escapeHtml(one.id)}">${escapeHtml(sideWords("Decline"))}</button></div>` : `<p class="side-screen-ask-head">${escapeHtml(sideWords("Use your screen?"))}</p>
      <p class="chat-message">${escapeHtml(one.why || one.what || "")}</p>
      <p class="muted side-screen-ask-note">${escapeHtml(sideWords("After you approve: 2 seconds to let go of the mouse and keyboard - Esc or Stop calls it off."))}</p>
      <div class="side-action-buttons"><button type="button" class="small" data-screen-approve="${escapeHtml(one.id)}">${escapeHtml(sideWords("Approve"))}</button>
        <button type="button" class="small secondary" data-screen-decline="${escapeHtml(one.id)}">${escapeHtml(sideWords("Decline"))}</button></div>`;
    SIDE_LOG.appendChild(card);
    card.scrollIntoView({ block: "end" });
  });
}
document.addEventListener("click", async (event) => {
  const at = event.target.closest && event.target.closest("[data-screen-approve], [data-screen-decline]");
  if (!at || !event.isTrusted) return;               // a person's press only
  const approve = Boolean(at.dataset.screenApprove);
  const id = at.dataset.screenApprove || at.dataset.screenDecline;
  const card = at.closest(".side-screen-ask");
  const run = card.classList.contains("side-run-ask");            // a command's card: no screen to hold
  card.querySelectorAll("button").forEach((one) => { one.disabled = true; });
  try {
    if (approve && !run) document.body.classList.add("side-screen-held");    // held at once: one screen approval at a time
    // ALWAYS ALLOW IT HERE (agent/chat_commands.py; the user, 2026-12-12): ticked on a command's card, sent with the press
    const always = approve && run && Boolean(card.querySelector("[data-run-always]")?.checked);
    await api.post(`/api/action-requests/${encodeURIComponent(id)}/${approve ? "approve" : "decline"}`, always ? { always } : {});
    card.dataset.pressed = "1";
    card.querySelector(".side-action-buttons").innerHTML = `<span class="side-action-said">${escapeHtml(sideWords(approve
      ? (run ? "Approved - running it now" : "Approved - let go of the mouse and keyboard") : "Declined"))}</span>`;
    card.querySelector(".side-commands-always")?.remove();
    setTimeout(() => card.remove(), approve ? 6000 : 3000);
    sideActionsLoad();
  } catch (err) {
    sideScreenHeld();
    card.querySelectorAll("button").forEach((one) => { one.disabled = false; });
    toast(err.message, "error");
  }
});
/* ONE SCREEN APPROVAL AT A TIME (the user, 2026-11-30: "我点下批准的时候，所有屏幕按钮就不能再用，直到批准screen control被取消或者
   批准被cancle之类"): while the server holds one (GET /api/action-requests "screen_held" - from the press till the screen
   is given back, the approval taken back, or its turn ended without taking it) - and while the agent has the screen
   (body.side-controlling) - no other SCREEN card's buttons can be pressed. The chat's box stays: a key takes the
   screen back anyway. */
function sideScreenHeld() {
  const held = Boolean(sideActions.screenHeld);
  document.body.classList.toggle("side-screen-held", held);
}
function sideActionsDraw() {
  sideScreenHeld();
  sideActionsCount();
  sideScreenAsksDraw();
  // A chat task's cards, in its own panel: drawn there again now.
  const taskAsks = document.querySelector("#side-drawer-task .side-task-asks");
  // and a card drawn there no longer waiting - approved or declined - taken off at once (the user, 2026-11-30: "我卡已经点
  // approve了，这个卡没有自动消失").
  const drawnGone = taskAsks && [...taskAsks.querySelectorAll("[data-action-request]")]
    .some((one) => !sideActions.pending.some((row) => row.id === one.dataset.actionRequest));
  if (taskAsks && sideTask.id && (drawnGone || sideActions.pending.some((one) => one.task === sideTask.id))) {
    taskAsks.dataset.drawn = "";
    clearTimeout(sideTask.timer);
    sideTask.timer = setTimeout(() => sideTaskLook(sideTask.id), 200);
  }
  if (SIDE_DRAWER_PAGE) sideApartSay({ again: "actions" });   // drawn in the drawer's own window: the rail's count there
  const box = $("#side-drawer-actions");
  if (!box) return;
  // NOT A WORK'S OWN CARD - drawn in its task's progress alone (the user, 2026-11-30: "全部放在work progress里就行").
  const rows = sideActions.pending.filter((one) => !one.task);
  sideActions.pressed.forEach((kept, id) => { if (!rows.some((one) => one.id === id) && !kept.row.task) rows.push(kept.row); });
  const waiting = [...sideActions.waiting];
  sideActions.answered.forEach((kept, key) => { if (!waiting.some((one) => one.key === key)) waiting.push(kept.row); });
  // WHAT THE USER TICKED, KEPT through the card drawn again: Always allow.
  const ticked = new Set([...box.querySelectorAll("[data-action-always]:checked")].map((one) => one.dataset.actionAlways));
  // The questions in their own category, hidden while none waits.
  const questions = $("#side-drawer-questions");
  if (questions) {
    questions.innerHTML = waiting.map(sideWaitingHtml).join("");
    const cat = questions.closest(".side-work-cat");
    if (cat) cat.hidden = !waiting.length;
  }
  // THE APPROVALS NOT YET USED, each its card's with no time - one press takes it back (the user, 2026-11-30).
  const approved = (sideActions.approved || []).filter((one) => !rows.some((row) => row.id === one.id));
  sideRedrawKeepingOpen(box, `<p class="side-drawer-note">${escapeHtml(sideWords("Only your press here approves - never words in a chat or on a page. An approval is good once, for exactly what its card says; one not answered in 24 hours is taken as a no."))}</p>`
    + (rows.length ? rows.map(sideActionHtml).join("")
      : `<p class="side-drawer-empty">${escapeHtml("Nothing waits for your click.")}</p>`)
    + (approved.length ? `<div class="side-approved-unused"><div class="side-action-label">${escapeHtml(sideWords("Approved, not used yet"))} (${approved.length})</div>${
      approved.map((one) => `<div class="side-approved-row" data-action-request="${escapeHtml(one.id)}">
        <span class="chat-message">${escapeHtml((one.asks || {}).overview || one.why || one.what || "")}</span>
        <span class="muted">${escapeHtml(notesAt(one.answered_at))}</span>
        <button type="button" class="small secondary" data-action-takeback="${escapeHtml(one.id)}">${escapeHtml(sideWords("Take back"))}</button></div>`).join("")}</div>` : "")
    + (sideActions.ran || []).filter((one) => !rows.some((row) => row.id === one.id)).map(sideCommandsRanHtml).join(""));
  box.querySelectorAll("[data-action-always]").forEach((one) => { one.checked = ticked.has(one.dataset.actionAlways); });
  // WHAT WAS NEW, MARKED - each card and the Approvals category (the user, 2026-11-27).
  sideActions.newAtOpen.forEach((key) => {
    const [kind, ident] = [key.slice(0, 1), key.slice(2)];
    const at = box.querySelector(kind === "r" ? `[data-action-request="${CSS.escape(ident)}"]`
      : `.side-waiting[data-waiting="${CSS.escape(ident)}"]`);
    if (at) at.classList.add("side-new");
  });
  const head = document.querySelector('[data-work-cat="approvals"] > summary');
  if (head && sideActions.newAtOpen.size && !head.querySelector(".side-new-dot")) {
    head.insertAdjacentHTML("beforeend", sideNewCount(sideActions.newAtOpen.size));
  }
  sideWorkSearchApply();                             // drawn again while the Work drawer searches: searched as the rest
}
/* -- A WORK PAUSED FOR THE USER'S ANSWER, HERE AS "WAITING FOR YOU" (agent/approvals.py waiting_works; the user,
   2026-11-24: "在等我回答的工作要放到approval panel里（变成waiting for you)"): one per request - the work's name (its logs a
   press away), its question whole, its choices as buttons, "Not needed", the box for an answer in words and "Same as the
   answered one - close" where it applies. Answered as its cards are (POST /api/approvals/decide "held:<id>"): the work
   goes on with the answer; "Not needed" carries it on told it is not needed. It stays here till then - never let go of as
   unconfirmed - and is never popped up again for it. The question's words are the work's own (.chat-message). -- */
/* A QUESTION WHOLE - its first lines, the rest a press away when it is long (the user, 2026-11-29: "问题正文完整显示，太长就
   折叠，点开看全文"). */
const SIDE_QUESTION_SHOWN = 320;
/* LAID OUT AS ITS WORK WROTE IT (the user, 2026-12-10: "这个的内容能不能更structured一点，比如md格式之类"): steps, commands in a
   block with its Copy, points - drawn as "How to use it" is; its first lines, when folded, in words alone. */
const sideMdPlain = (md) => String(md || "").replace(/^\s*```.*$/gm, "").replace(/^#{1,4}\s+/gm, "").replace(/\*\*([^*]+)\*\*/g, "$1")
  .replace(/`([^`]+)`/g, "$1").replace(/\s+/g, " ").trim();
function sideQuestionHtml(question) {
  const whole = `<div class="chat-message side-handed-md">${sideMdHtml(question)}</div>`;
  const text = sideMdPlain(question);
  if (text.length <= SIDE_QUESTION_SHOWN) return whole;
  const cut = text.lastIndexOf(" ", SIDE_QUESTION_SHOWN) > SIDE_QUESTION_SHOWN * 0.6 ? text.lastIndexOf(" ", SIDE_QUESTION_SHOWN) : SIDE_QUESTION_SHOWN;
  return `<details class="side-question-whole"><summary><span class="side-action-what chat-message">${linkify(escapeHtml(text.slice(0, cut)))}…</span>
      <span class="side-question-more">${escapeHtml(sideWords("Show all"))}</span></summary>
    ${whole}</details>`;
}
function sideWaitingHtml(one) {
  const done = sideActions.answered.get(one.key);
  const line = (label, html) => (html ? `<p class="side-action-line"><span class="side-action-label">${escapeHtml(label)}</span> ${html}</p>` : "");
  // ITS WORK BY A SHORT NAME (the user, 2026-11-29: "卡上的工作名改用短标题"): the whole on hovering it.
  const work = String(one.work || "");
  const short = work.length > 48 ? `${work.slice(0, 47)}…` : work;
  const forWork = work && one.run ? `<button type="button" class="side-action-link chat-message" data-action-open="${escapeHtml(one.run)}"
      title="${escapeHtml(work)}">${escapeHtml(short)}</button>` : (work ? `<span class="chat-message" title="${escapeHtml(work)}">${escapeHtml(short)}</span>` : "");
  const answers = done
    ? `<span class="side-action-said">✓ <span class="chat-message">${escapeHtml(done.said)}</span></span>`
    : `${(one.choices || []).map((choice) => `<button type="button" class="small" data-waiting-key="${escapeHtml(one.key)}"
        data-waiting-text="${escapeHtml(String(choice))}"><span class="chat-message">${escapeHtml(String(choice))}</span></button>`).join("")}
      <button type="button" class="small secondary" data-waiting-key="${escapeHtml(one.key)}" data-waiting-skip="1">${escapeHtml("Not needed")}</button>
      ${one.run ? `<button type="button" class="small secondary" data-action-open="${escapeHtml(one.run)}"><span>${escapeHtml("Open")}</span>
        <span>${escapeHtml("The work's logs")}</span></button>` : ""}`;
  return `<div class="side-action side-waiting${done ? " pressed approved" : ""}" data-waiting="${escapeHtml(one.key)}">
    <div class="side-action-head"><span class="side-action-kind">${escapeHtml("Waiting for you")}</span>
      <span class="muted"><span>${escapeHtml("Asked")}</span> ${escapeHtml(notesAt(one.at))}</span></div>
    <p class="side-waiting-state">${escapeHtml("Work paused - waiting for your answer")}</p>
    ${line("Work:", forWork)}
    ${sideQuestionHtml(one.question)}
    ${line("Why:", one.why ? `<span class="chat-message">${escapeHtml(one.why)}</span>` : "")}
    <div class="side-action-buttons side-waiting-answers">${answers}</div>
    ${done ? "" : sideSameAsHtml(one.same_as_answered, String(one.key || "").replace(/^held:/, ""))}
    ${done ? "" : sideChatAboutHtml({ kind: "waiting", key: String(one.key || ""), title: sideMdPlain(one.question).slice(0, 160) })}
  </div>`;
}
/* Answered here: shown at once, then told (back as it was, and said, if it did not go through). */
async function sideWaitingDecide(key, body, said) {
  const row = sideActions.waiting.find((one) => one.key === key);
  if (!row || sideActions.answered.has(key)) return;
  sideActions.answered.set(key, { row, said });
  sideActionsDraw();
  try {
    const done = await api.post("/api/approvals/decide", { key, ...body });
    if (done && done.done === false) throw new Error(String(done.said || "Not answered"));
    if (typeof SIDE_REPORT_CARDS !== "undefined") SIDE_REPORT_CARDS.clear();    // the report's: read again, it waits no more
    setTimeout(() => { sideActions.answered.delete(key); sideActionsLoad(); }, 4000);
  } catch (err) {
    sideActions.answered.delete(key);
    sideActionsDraw();
    toast(err.message, "error");
  }
}
document.addEventListener("click", (event) => {
  const at = event.target.closest && event.target.closest("#side-drawer-questions [data-waiting-key]:not(form), #side-drawer-actions [data-waiting-key]:not(form)");
  if (!at || !event.isTrusted) return;                // a person's press only
  if (at.dataset.waitingSkip) sideWaitingDecide(at.dataset.waitingKey, { yes: false }, sideWords("Not needed"));
  else sideWaitingDecide(at.dataset.waitingKey, { yes: true, text: at.dataset.waitingText || "" }, at.dataset.waitingText || "");
});
document.addEventListener("submit", (event) => {
  const box = event.target.closest && event.target.closest("#side-drawer-questions .side-waiting-box, #side-drawer-actions .side-waiting-box");
  if (!box) return;
  event.preventDefault();
  const said = (box.querySelector("input")?.value || "").trim();
  if (said && event.isTrusted) sideWaitingDecide(box.dataset.waitingKey, { yes: true, text: said }, said);
});
document.addEventListener("click", async (event) => {
  const at = event.target.closest && event.target.closest("#side-drawer-actions [data-action-approve], #side-drawer-actions [data-action-decline], #side-drawer-actions [data-action-open], #side-drawer-questions [data-action-open], #side-drawer-task [data-action-approve], #side-drawer-task [data-action-decline], #side-drawer-task [data-action-open]");
  // A PERSON'S PRESS ONLY: a click a script makes is not one.
  if (!at || !event.isTrusted) return;
  if (at.dataset.actionOpen) {
    api.post("/api/work/open_logs", { run: at.dataset.actionOpen }).catch((err) => toast(err.message, "error"));
    return;
  }
  const approve = Boolean(at.dataset.actionApprove);
  const id = at.dataset.actionApprove || at.dataset.actionDecline;
  const row = sideActions.pending.find((one) => one.id === id);
  if (!row || sideActions.pressed.has(id)) return;
  // AT ONCE, then told (the user, 2026-11-22): back as it was, and said, if it did not go through.
  // ALWAYS ALLOW - read before the card is drawn again. A decline carries nothing more: the work that asked thinks out
  // why, and acts on it (the user, 2026-11-29: "让模型先自己分析是什么情况，act accordingly").
  const card = at.closest("[data-action-request]") || document;
  const body = approve ? { always: Boolean(card.querySelector(`[data-action-always="${CSS.escape(id)}"]`)?.checked) } : {};
  sideActions.pressed.set(id, { row, how: approve ? "approved" : "declined" });
  sideActions.decided.add(id);
  sideActionsDraw();
  sideTaskAsksAgain();
  try {
    await api.post(`/api/action-requests/${encodeURIComponent(id)}/${approve ? "approve" : "decline"}`, body);
    sideTaskAsksAgain(true);                                     // its panel looked at again now, not in ten seconds
    setTimeout(() => { sideActions.pressed.delete(id); sideActionsLoad(); }, 4000);
  } catch (err) {
    sideActions.pressed.delete(id);
    sideActions.decided.delete(id);
    sideActionsDraw();
    sideTaskAsksAgain();
    toast(err.message, "error");
  }
});

/* -- ADD TO COLLECTION ON EVERY MESSAGE, AND WHAT WAS COLLECTED (agent/collection.py; the user, 2026-11-22: "add to
   collection要保留, 每个message都可以add to collection, 侧边栏有个collections按钮"): a bookmark under each thing the agent
   says here - a notification's card and a reply alike - kept with its words, its link and why it was said (POST
   /api/recommend/collection, one kept already is kept again as it was); the Collections tab beside Approvals lists
   them, the newest first, each with its link (GET /api/collection). THE APP'S COLLECTIONS TAB GONE (item 13; the user,
   2026-11-22, the redesign's section 9: "Collections tab (side panel)"), what it let the user do is here: searched by
   its words and the day it was added, each one removed, and its groups - renamed, deleted, added, an item moved. -- */
const SIDE_COLLECT_MARK_PATH = '<path d="M7 3.5h10a1 1 0 0 1 1 1V21l-6-4-6 4V4.5a1 1 0 0 1 1-1z" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/>';
const sideCollection = { kept: new Set(), loaded: false, items: [], groups: null, again: 0, folded: new Set(),
                         moving: "", renaming: "", adding: false };
function sideCollectHash(text) {
  let hash = 5381;
  for (const one of String(text || "")) hash = ((hash * 33) ^ one.codePointAt(0)) >>> 0;
  return hash.toString(36);
}
/* CHAT ABOUT THIS UNDER EACH OF THE CHAT'S OWN ANSWERS (the user, 2026-12-13: "每个chat都可以refer (chat about this), 会给
   chat的内容，时间等做为context"): beside its bookmark; its id taken when pressed - the answer's words, its time and what it
   answered given to the chat with what is said next (agent/chat_about.py "message"). Not in a card's own thread.
   A BAR ACROSS THE FOOT OF THE MESSAGE, ITS WORDS ON IT (the user, 2026-12-13: "message下面有一个横档，按钮写chat about
   this" - as a card's): over its time and bookmark. */
function sideAboutAdd(line) {
  if (!line || line.closest(".side-thread")) return;
  line.querySelector(":scope > .side-msg-about")?.remove();
  line.insertAdjacentHTML("beforeend", `<button type="button" class="small secondary side-chat-about side-msg-about"
    data-chat-about="${escapeHtml(JSON.stringify({ kind: "message" }))}">${escapeHtml(sideWords("Chat about this"))}</button>`);
}
/* What a press keeps of a line: a card's own parts, or a reply's words - its first line its title, its first link. */
function sideCollectItem(line) {
  const given = line._collect || {};
  const words = String(given.detail || line._said || "").trim();
  const title = String(given.title || "").trim() || words.split("\n").map((one) => one.trim()).find(Boolean) || "";
  const url = String(given.url || "").trim() || ((words.match(/https?:\/\/[^\s<>"')\]]+/) || [])[0] || "");
  const id = String(given.id || line.dataset.note || line.dataset.message || line.dataset.id || "")
    || (words ? `said:${sideCollectHash(words)}` : "");
  return { id, title: title.slice(0, 160), detail: words.slice(0, 4000), url };
}
/* What a bookmark keeps: its own thing when it is one of a card's things (data-collect-item), else its line's. */
function sideCollectOf(button, line) {
  if (button && button.dataset.collectItem) {
    try { return JSON.parse(button.dataset.collectItem); } catch (_err) { /* its line's */ }
  }
  return sideCollectItem(line);
}
/* `item`: a thing of a card alone (sideItemAnswersHtml, a report's thing) - kept with its own words and link. */
function sideCollectHtml(kept, item = null) {
  const label = kept ? "Remove from collection" : "Add to collection";
  return `<button type="button" class="side-collect${item ? " side-collect-item" : ""}"${item ? ` data-collect-item="${escapeHtml(JSON.stringify(item))}"` : ""}
    aria-pressed="${kept ? "true" : "false"}" title="${escapeHtml(label)}"
    aria-label="${escapeHtml(label)}"><svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">${SIDE_COLLECT_MARK_PATH}</svg></button>`;
}
/* Its bookmark put under a line the agent said (`item`: a card's id, title, words and link; none for a reply). */
function sideCollectAdd(line, item) {
  if (!line) return;
  if (item) line._collect = item;
  line.querySelector(":scope > .side-collect")?.remove();
  const ident = sideCollectItem(line).id;
  if (!ident) return;
  line.insertAdjacentHTML("beforeend", sideCollectHtml(sideCollection.kept.has(ident)));
  if (!sideCollection.loaded) sideCollectionsLoad(false);
}
function sideCollectMarks() {
  if (!SIDE_LOG) return;
  sideInLogs(".side-collect").forEach((button) => {
    const line = button.closest(".side-msg");
    if (!line) return;
    const kept = sideCollection.kept.has(sideCollectOf(button, line).id);
    button.setAttribute("aria-pressed", kept ? "true" : "false");
    const label = kept ? "Remove from collection" : "Add to collection";
    button.title = label;
    button.setAttribute("aria-label", label);
  });
}
async function sideCollectionsLoad(draw) {
  sideCollection.loaded = true;
  let said;
  try { said = await api.get("/api/collection"); } catch (_err) { sideCollection.loaded = false; return; }
  sideCollection.items = (said.items || []).slice().sort((a, b) => String(b.at || "").localeCompare(String(a.at || "")));
  sideCollection.kept = new Set(sideCollection.items.map((one) => String(one.id)));
  // ITS GROUPS (agent/feedback/list_groups.py), as the Collections tab had them - asked again while a grouping goes on.
  sideCollection.groups = said.groups || null;
  sideCollectMarks();
  if (draw || sideDrawerNow === "collections") sideCollectionsDraw();
  clearTimeout(sideCollection.again);
  if (sideCollection.groups && sideCollection.groups.grouping && sideDrawerNow === "collections") {
    sideCollection.again = setTimeout(() => sideCollectionsLoad(false), 3000);
  }
}
/* By its words alone (no dates since 2026-11-23): every word asked is in it. */
function sideCollectedFound(items, words) {
  const asked = String(words || "").toLowerCase().split(/\s+/).filter(Boolean);
  return items.filter((one) => {
    const said = [one.text, one.detail, one.because, one.page, one.url].join(" ").toLowerCase();
    return asked.every((word) => said.includes(word));
  });
}
function sideCollectionsDraw() {
  const box = $("#side-drawer-collections");
  if (!box) return;
  // ITS SEARCH, DRAWN ONCE: what is typed in it stays as the list under it is drawn again.
  if (!box.querySelector(".side-collected-list")) {
    box.innerHTML = `<p class="side-drawer-note">${escapeHtml("What you kept of what the agent told you, the newest first.")}</p>
      <div class="side-collected-search">
        <input type="search" data-collected-words placeholder="${escapeHtml("Search by word")}" aria-label="${escapeHtml("Search by word")}">
      </div>
      <div class="side-collected-list"></div>`;
  }
  const list = box.querySelector(".side-collected-list");
  // Not under a group's name or a choice being made in it.
  if (list.contains(document.activeElement) && document.activeElement.matches("input, select")) return;
  box.querySelector(".side-collected-search").hidden = !sideCollection.items.length;
  // BY WORD ALONE (the user, 2026-11-23: "collections 只用search by keyword就行") - no days to pick, nothing to clear.
  const words = box.querySelector("[data-collected-words]").value;
  const searching = Boolean(words.trim());
  const items = searching ? sideCollectedFound(sideCollection.items, words) : sideCollection.items;
  if (!sideCollection.items.length) {
    list.innerHTML = `<p class="side-drawer-empty">${escapeHtml("Nothing collected yet. \"Add to collection\" under anything the agent says keeps it here.")}</p>`;
  } else if (!items.length) {
    list.innerHTML = `<p class="side-drawer-empty">${escapeHtml("Nothing found.")}</p>`;
  } else {
    // SEARCHED, FLAT: what was found, whatever its group.
    list.innerHTML = searching ? items.map(sideCollectedRow).join("") : sideCollectedGrouped(items);
  }
}
/* One kept: when, its words, its link - and Remove; Move, where the collection is grouped. */
function sideCollectedRow(one) {
  const words = (text) => `<span class="chat-message">${escapeHtml(text)}</span>`;
  const detail = String(one.detail || "").trim();
  const shown = detail.length > 320 ? `${detail.slice(0, 320).trimEnd()}…` : detail;
  const url = String(one.url || "").trim();
  const id = String(one.id);
  const grouped = Boolean(sideCollection.groups);
  return `<div class="side-collected" data-collected="${escapeHtml(id)}">
    <div class="side-collected-head muted">${escapeHtml(notesAt(one.at))}</div>
    ${one.text ? `<div class="side-collected-title">${words(one.text)}</div>` : ""}
    ${shown && shown !== one.text ? `<div class="side-collected-detail">${words(shown)}</div>` : ""}
    ${url ? `<p class="side-collected-link chat-message"><a href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(url)}</a></p>` : ""}
    <div class="side-collected-actions"><button type="button" class="small secondary" data-collected-remove="${escapeHtml(id)}">${
      escapeHtml("Remove")}</button>${grouped ? ` <button type="button" class="small secondary" data-collected-move="${
      escapeHtml(id)}">${escapeHtml("Move")}</button>` : ""}</div>
    ${grouped && sideCollection.moving === id ? sideCollectedMover(id) : ""}
  </div>`;
}
/* IN ITS GROUPS (the user, 2026-11-04: grouped as To do is): a heading for each - its name, renamed in place, the group
   deleted - then its kept ones, the newest first; the new ones, not grouped yet; "Others" last; "+ Add group". Any one
   no group names is with the new ones, never left out. */
function sideCollectedGrouped(items) {
  const grouped = sideCollection.groups;
  const names = ((grouped && grouped.groups) || []).filter((one) => !one.others).map((one) => one.name);
  if (!grouped || (!names.length && !grouped.grouping)) {
    return items.map(sideCollectedRow).join("") + (grouped ? sideCollectedAdder() : "");
  }
  const byId = new Map(items.map((one) => [String(one.id), one]));
  const placed = new Set();
  const newest = (ids) => ids.map((id) => byId.get(String(id))).filter(Boolean)
    .sort((a, b) => String(b.at || "").localeCompare(String(a.at || "")));
  const out = [];
  const section = (name, kind, here) => {
    here.forEach((one) => placed.add(String(one.id)));
    const folded = sideCollection.folded.has(`${kind}:${name}`);
    out.push(sideCollectedHead(name, kind, here.length, folded));
    if (folded) return;
    if (here.length) out.push(here.map(sideCollectedRow).join(""));
    else if (kind === "group") {
      out.push(`<p class="side-drawer-empty ov-group-empty">${escapeHtml("Nothing in it yet - use Move on one kept.")}</p>`);
    }
  };
  let rest = [];
  for (const group of grouped.groups || []) {
    const here = newest(group.items || []);
    if (group.others) rest = here;
    else section(group.name, "group", here);
  }
  rest.forEach((one) => placed.add(String(one.id)));
  // The new ones - and any no group names - the newest first, as `items` are.
  const fresh = items.filter((one) => !placed.has(String(one.id)));
  if (fresh.length) section("", "new", fresh);
  if (rest.length || names.length) section("", "others", rest);
  out.push(sideCollectedAdder());
  return out.join("");
}
function sideCollectedHead(name, kind, count, folded) {
  if (kind === "group" && sideCollection.renaming === name) {
    return `<div class="ov-group-head"><input type="text" class="ov-group-name" data-collected-rename-text maxlength="60"
        value="${escapeHtml(name)}">
      <button type="button" class="small" data-collected-rename-save="${escapeHtml(name)}">${escapeHtml("Save")}</button>
      <button type="button" class="small secondary" data-collected-rename-cancel>${escapeHtml("Cancel")}</button></div>`;
  }
  const grouping = Boolean(sideCollection.groups && sideCollection.groups.grouping);
  // A group's name is the user's or the model's: never looked up to be translated (.chat-message).
  const title = kind === "new" ? escapeHtml(grouping ? "New - being grouped…" : "Not grouped yet")
    : kind === "others" ? escapeHtml("Others") : `<span class="chat-message">${escapeHtml(name)}</span>`;
  const says = folded ? "Show this group" : "Hide this group";
  const tools = kind === "group"
    ? ` <button type="button" class="ov-group-rename" data-collected-rename="${escapeHtml(name)}"
        title="${escapeHtml("Rename this group")}" aria-label="${escapeHtml("Rename this group")}">&#9998;</button>
      <button type="button" class="ov-group-rename ov-group-delete" data-collected-delete="${escapeHtml(name)}"
        title="${escapeHtml(count ? "Delete this group - its items go to Others" : "Delete this group")}"
        aria-label="${escapeHtml("Delete this group")}">&#128465;</button>` : "";
  return `<div class="ov-group-head${kind === "group" ? "" : " ov-group-other"}${folded ? " ov-group-folded" : ""}">
    <button type="button" class="ov-group-fold" data-collected-fold="${escapeHtml(`${kind}:${name}`)}"
      aria-expanded="${folded ? "false" : "true"}" title="${escapeHtml(says)}"><span class="ov-group-caret"
      aria-hidden="true">${folded ? "&#9656;" : "&#9662;"}</span><span class="ov-group-title">${title}</span>
      <span class="ov-group-count">${count}</span></button>${tools}</div>`;
}
function sideCollectedMover(id) {
  const grouped = sideCollection.groups || {};
  const names = (grouped.groups || []).filter((one) => !one.others).map((one) => one.name);
  const others = grouped.others || "Others";
  return `<span class="ov-group-mover" data-collected-mover="${escapeHtml(id)}">
    <select data-collected-mover-to aria-label="${escapeHtml("Move it to")}">
      ${names.map((name) => `<option value="g:${escapeHtml(name)}">${escapeHtml(name)}</option>`).join("")}
      <option value="g:${escapeHtml(others)}">${escapeHtml("Others")}</option>
      <option value="new">${escapeHtml("A new group…")}</option></select>
    <input type="text" data-collected-mover-new maxlength="60" placeholder="${escapeHtml("The new group's name")}" hidden>
    <button type="button" class="small" data-collected-mover-go>${escapeHtml("Move")}</button>
    <button type="button" class="small secondary" data-collected-mover-cancel>${escapeHtml("Cancel")}</button></span>`;
}
function sideCollectedAdder() {
  if (sideCollection.adding) {
    return `<div class="ov-group-add"><span class="ov-group-new-name">
      <input type="text" data-collected-add-text maxlength="60" placeholder="${escapeHtml("The new group's name")}">
      <button type="button" class="small" data-collected-add-save>${escapeHtml("Add")}</button>
      <button type="button" class="small secondary" data-collected-add-cancel>${escapeHtml("Cancel")}</button></span></div>`;
  }
  return `<div class="ov-group-add"><button type="button" class="small secondary" data-collected-add>${
    escapeHtml("+ Add group")}</button></div>`;
}
document.addEventListener("input", (event) => {
  if (event.target.closest && event.target.closest("#side-drawer-collections .side-collected-search")) sideCollectionsDraw();
});
document.addEventListener("change", (event) => {
  const chosen = event.target.closest && event.target.closest("#side-drawer-collections [data-collected-mover-to]");
  if (!chosen) return;
  const name = chosen.closest("[data-collected-mover]").querySelector("[data-collected-mover-new]");
  name.hidden = chosen.value !== "new";
  if (!name.hidden) name.focus();
});
/* What the Collections tab's buttons did, here: Clear the search; Remove one (POST /api/recommend/collection, keep
   false - as the tab did); its groups changed (POST /api/lists/groups/..., the list "collection"). */
document.addEventListener("click", async (event) => {
  const at = event.target.closest && event.target.closest("#side-drawer-collections button");
  if (!at || at.disabled) return;
  const said = at.dataset;
  // A press is done with what was typed for it: drawn again, not held back as if a name were still being typed.
  const redraw = () => {
    const now = document.activeElement;
    if (now && now.closest && now.closest("#side-drawer-collections")) now.blur();
    sideCollectionsDraw();
  };
  const groups = async (path, body) => {
    try {
      const done = await api.post(path, Object.assign({ list: "collection" }, body));
      sideCollection.groups = done.groups || sideCollection.groups;
      return true;
    } catch (err) {
      toast(err.message, "error");
      return false;
    }
  };
  if (said.collectedRemove) {
    at.disabled = true;
    try {
      await api.post("/api/recommend/collection", { story: said.collectedRemove, keep: false });
    } catch (err) {
      toast(err.message, "error");
    }
    if (sideCollection.moving === said.collectedRemove) sideCollection.moving = "";
    await sideCollectionsLoad(true);
  } else if (said.collectedMove) {
    sideCollection.moving = sideCollection.moving === said.collectedMove ? "" : said.collectedMove;
    redraw();
  } else if (said.collectedMoverGo !== undefined) {
    const mover = at.closest("[data-collected-mover]");
    const chosen = mover.querySelector("[data-collected-mover-to]").value;
    const name = mover.querySelector("[data-collected-mover-new]").value.trim();
    if (chosen === "new" && !name) { mover.querySelector("[data-collected-mover-new]").focus(); return; }
    if (await groups("/api/lists/groups/move", { item: mover.dataset.collectedMover,
                                                  to: chosen === "new" ? name : chosen.slice(2) })) {
      sideCollection.moving = "";
    }
    redraw();
  } else if (said.collectedMoverCancel !== undefined) {
    sideCollection.moving = "";
    redraw();
  } else if (said.collectedFold) {
    if (sideCollection.folded.has(said.collectedFold)) sideCollection.folded.delete(said.collectedFold);
    else sideCollection.folded.add(said.collectedFold);
    redraw();
  } else if (said.collectedRename) {
    sideCollection.renaming = said.collectedRename;
    redraw();
    const box = $("#side-drawer-collections [data-collected-rename-text]");
    if (box) { box.focus(); box.select(); }
  } else if (said.collectedRenameSave) {
    const to = ($("#side-drawer-collections [data-collected-rename-text]") || {}).value || "";
    if (await groups("/api/lists/groups/rename", { from: said.collectedRenameSave, to })) sideCollection.renaming = "";
    redraw();
  } else if (said.collectedRenameCancel !== undefined) {
    sideCollection.renaming = "";
    redraw();
  } else if (said.collectedDelete) {
    await groups("/api/lists/groups/delete", { name: said.collectedDelete });
    redraw();
  } else if (said.collectedAdd !== undefined) {
    sideCollection.adding = true;
    redraw();
    $("#side-drawer-collections [data-collected-add-text]")?.focus();
  } else if (said.collectedAddSave !== undefined) {
    const box = $("#side-drawer-collections [data-collected-add-text]");
    const name = ((box || {}).value || "").trim();
    if (!name) { box?.focus(); return; }
    if (await groups("/api/lists/groups/add", { name })) sideCollection.adding = false;
    redraw();
  } else if (said.collectedAddCancel !== undefined) {
    sideCollection.adding = false;
    redraw();
  }
});
document.addEventListener("click", async (event) => {
  const at = event.target.closest && event.target.closest(".side-collect");
  if (!at || at.disabled) return;
  const line = at.closest(".side-msg");
  if (!line) return;
  const item = sideCollectOf(at, line);
  if (!item.id || !item.title) return;
  // PRESSED AGAIN: TAKEN OUT (the user, 2026-11-25: "第二次点击本来就是单独的remove from collection") - not the panel.
  const kept = sideCollection.kept.has(item.id);
  at.disabled = true;
  try {
    if (kept) {
      await api.post("/api/recommend/collection", { story: item.id, keep: false });
      sideCollection.kept.delete(item.id);
    } else {
      await api.post("/api/recommend/collection", { story: item.id, title: item.title, detail: item.detail, url: item.url });
      sideCollection.kept.add(item.id);
    }
    sideCollectMarks();
    sideCollectionsLoad(false);
  } catch (err) {
    toast(err.message, "error");
  } finally {
    at.disabled = false;
  }
});
/* THE PICTURES OF THIS CONVERSATION: those sent with messages and those of the screen that went with them. */
function sideDrawImages() {
  const box = $("#side-drawer-images");
  if (!box || !SIDE_LOG) return;
  // Those not read yet (sideLazyPicture) and those of messages let go of far above (sideFarTidy) too, in order.
  const found = [...new Set([...sideUnloadedPictures(), ...sideInLogs(".side-msg-files img, .side-shot img")
    .map((one) => one.getAttribute("src") || one.dataset.src)].filter(Boolean))];
  box.innerHTML = found.length ? "" : `<p class="side-drawer-empty">${escapeHtml("No pictures in this conversation yet.")}</p>`;
  found.reverse().forEach((address) => {
    const picture = document.createElement("img");
    picture.loading = "lazy"; picture.decoding = "async";      // only drawn when scrolled to (2026-11-20, memory)
    picture.src = address;
    picture.alt = "";
    picture.onclick = () => sideLarger(address);
    box.appendChild(picture);
  });
}
/* WHAT THE AGENT TOLD LATELY, read or not - each as it was said, and where to open it. */
async function sideDrawTold() {
  const box = $("#side-drawer-told");
  if (!box) return;
  let said;
  try { said = await api.get("/api/side/told"); } catch (_err) { return; }
  const ink = { "Summaries": "summaries", "Overview": "summaries", "Report": "summaries", "Recommended content": "recommendations", "Heads up": "headsup", "Needs you": "needs" };
  box.innerHTML = (said.told || []).map((one) => `<div class="side-told ink-${ink[one.kind] || "notifications"}">
      <div class="side-told-head">${escapeHtml(one.kind)} · ${escapeHtml(notesAt(one.at))}</div>
      ${one.said ? `<div class="chat-message">${linkify(escapeHtml(one.said))}</div>${one.url && !one.said.includes(one.url) ? sideContentHtml({ url: one.url }) : ""}`
        : sideContentHtml({ title: one.title, detail: one.words, url: one.url })}
      ${sideRulesHtml(one.rules)}</div>`).join("")
    || `<p class="side-drawer-empty">${escapeHtml("Nothing told in the last two days.")}</p>`;
}

async function sideHideView() {
  sideTrail("hide the drawer");
  if (SIDE_DRAWER_PAGE) sideDrawerEmptiedBy("shut by this page");
  const column = $("#side-visual");
  const left = sideLeftOn();                        // out at the panel's left: seen till the window is narrow again
  if (column && !left) column.hidden = true;
  sideDrawerNow = "";
  document.querySelectorAll(".side-rail button, .side-task-tab").forEach((one) => one.setAttribute("aria-pressed", "false"));
  // IN ITS OWN WINDOW (sideApartOpen, 2026-11-24): that window hidden, emptied first - from it, the panel told.
  if (SIDE_DRAWER_PAGE) {
    sideDrawerSelfHidden = true;                    // not looked at again till it is opened
    sideSleep(true);
    sideApartSay({ closed: true });
    api.post("/api/notifications/panel_drawer", { out: false }).catch(() => {});
    return;
  }
  if (sideApart.on) {
    sideApart.on = false;
    sideApartSay({ close: true, by: `the panel's sideHideView < ${sideCaller()}` });
    api.post("/api/notifications/panel_drawer", { out: false }).catch(() => {});
  }
  const was = document.body.classList.contains("side-wide");
  document.body.classList.remove("side-wide", "side-stacked", "side-pop");
  if (typeof sideTipHide === "function") sideTipHide();
  if (left) await sideLeftShut();
  if (was) { try { await api.post("/api/notifications/panel_wide", { wide: false }); } catch (_err) { /* left wide */ } }
}

/* ONE CHAT (the user, 2026-12-06: "就留一个chat"): what is typed is said in the chat. A notification's lines are marked
   theirs (data-view, a card by its class) and kept in the pull-down's own log (sideLogFor). */
const SIDE_VIEW = "chat";
let sideLineView = "";                             // set while a line of the notifications is drawn
function sideViewOfLine(node) {
  return node && node.nodeType === 1 && (node.classList.contains("side-note") || node.dataset.view === "notes")
    ? "notes" : "chat";
}
/* THE NOTIFICATIONS' HISTORY, ONCE, the first time they are pulled down - SIDE_NOTES_MOST cards, the newest. */
async function sideNotesLoad() {
  if (sideChat.notesLoaded) return;
  // being loaded: the same load waited for (a search's hit among them, sideJumpToNote)
  if (sideChat.notesLoading) return sideNotesLoad.now;
  sideNotesLoad.now = sideNotesLoadNow();
  return sideNotesLoad.now;
}
async function sideNotesLoadNow() {
  sideChat.notesLoading = true;
  let notes = null;
  try { notes = await api.get("/api/side/conversation?view=notes"); } catch (_err) { notes = null; }
  sideChat.notesLoading = false;
  if (!notes) return;
  sideChat.notesLoaded = true;
  sideChat.notesId = notes.conversation_id || "";
  sideChat.loadingPast = true;
  sideLineView = "notes";
  try { sideShowPast(notes); } finally { sideLineView = ""; sideChat.loadingPast = false; }
  if (notes.unread) sideUnreadApply(notes.unread);   // its cards not read yet marked
  sideChat.notesOldest = notes.from || "";
  sideChat.notesEarlier = Boolean(notes.earlier);
  if (sideNotesDrop.open) sideNotesPin();
}
/* THE PULL-DOWN: a bar under the panel's head with an arrow pointing down; pressed, the notifications take the larger
   part of the panel above the chat, the bar at their foot with the arrow up - pressed again, put up. Kept as it was
   left. OPENS BY ITSELF after SIDE_UNUSED_MS of the chat unused (sideUnusedTick) unless its box is unticked. */
const sideNotesDrop = { open: false, auto: true };
try {
  sideNotesDrop.open = localStorage.getItem("pa.sideNotesOpen") === "1";
  sideNotesDrop.auto = localStorage.getItem("pa.sideNotesAuto") !== "0";
} catch (_err) { /* put up, opening by itself */ }
function sideNotesScroller() { return document.getElementById("side-notes-body"); }
function sideNotesNearEnd() {
  const scroll = sideNotesScroller();
  return !scroll || scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 160;
}
function sideNotesToEnd() {
  const scroll = sideNotesScroller();
  if (scroll && !scroll.hidden) scroll.scrollTop = scroll.scrollHeight;
}
/* AT THEIR END AS THEY OPEN, AND KEPT THERE WHILE THEY ARE STILL BEING DRAWN (the user, 2026-12-06: "notifications自动展开
   的时候，没有自动跳到最下面"): the cards loaded, their pictures and follow-ups drawn after the first scroll made them
   taller, so for SIDE_NOTES_PIN_MS each growth is followed to the end - unless the user scrolls them meanwhile. */
const SIDE_NOTES_PIN_MS = 2500;
let sideNotesPinUntil = 0;
function sideNotesPin() {
  sideNotesPinUntil = Date.now() + SIDE_NOTES_PIN_MS;
  sideNotesToEnd();
  requestAnimationFrame(sideNotesToEnd);
}
function sideNotesFollow() { if (Date.now() < sideNotesPinUntil) sideNotesToEnd(); }
function sideNotesOpen(open, why = "", keep = false) {
  if (typeof sideUnusedSettle === "function") sideUnusedSettle();   // the time before, counted as it was
  sideNotesDrop.open = Boolean(open);
  if (typeof sideUnusedSettle === "function") sideUnusedSettle();
  const drop = document.getElementById("side-notes-drop");
  const body = sideNotesScroller();
  const handle = document.getElementById("side-notes-handle");
  const slot = document.getElementById("side-notes-slot");
  const bar = drop && drop.querySelector(".side-notes-bar");
  if (slot && bar && bar.offsetHeight > 0) slot.style.setProperty("--side-notes-closed-h", `${bar.offsetHeight + 2}px`);
  if (slot) slot.classList.toggle("open", sideNotesDrop.open);
  if (drop) drop.classList.toggle("open", sideNotesDrop.open);
  if (body) body.hidden = !sideNotesDrop.open;
  sideNotesHeightApply();
  if (handle) {
    handle.setAttribute("aria-expanded", String(sideNotesDrop.open));
    handle.title = sideWords(sideNotesDrop.open ? "Hide notifications" : "Show notifications");
  }
  if (!keep) { try { localStorage.setItem("pa.sideNotesOpen", sideNotesDrop.open ? "1" : "0"); } catch (_err) { /* this time */ } }
  if (sideNotesDrop.open) {
    sideNotesPin();
    sideNotesLoad();
  }
  if (typeof sideLayoutAskedSoon === "function") sideLayoutAskedSoon();
  if (why && typeof sideTrail === "function") sideTrail(`notifications ${sideNotesDrop.open ? "pulled down" : "put up"} by ${why}`);
}
/* HOW FAR THEY COME DOWN, DRAGGED (the user, 2026-12-06: "这个notifications 下拉到哪里，鼠标是可以resize的"): the line at
   their foot alone dragged up or down, kept for next time; a double click back to the share it
   has (SIDE_NOTES_SHARE of the panel under the head). Never less than SIDE_NOTES_LEAST, nor over the panel's last
   SIDE_NOTES_CHAT_ROOM.
   OVER THE CHAT, NOT PUSHING IT DOWN (the user, 2026-12-06: "notification expand的时候，应该正常是把之前chat挡住，而不是直接
   把chat的内容下移"): opened, they lie over the chat (styles.css .side-notes-slot.open) - the closed bar's room kept where
   it was, so the chat under them never moves. */
const SIDE_NOTES_LEAST = 120, SIDE_NOTES_CHAT_ROOM = 48, SIDE_NOTES_SHARE = 0.62, SIDE_NOTES_HEIGHT_KEY = "pa.sideNotesHeight";
let sideNotesHeight = 0;
try { sideNotesHeight = Number(localStorage.getItem(SIDE_NOTES_HEIGHT_KEY)) || 0; } catch (_err) { /* the share it has */ }
function sideNotesZoom() { return parseFloat(getComputedStyle(document.documentElement).zoom) || 1; }
/* The room under the bar's top down to the panel's foot (its page's own pixels). */
function sideNotesRoom() {
  const slot = document.getElementById("side-notes-slot");
  const page = slot && slot.parentElement;
  return slot && page ? page.clientHeight - (slot.offsetTop - page.offsetTop) : 0;
}
function sideNotesHeightFit(height) {
  const room = sideNotesRoom();
  const most = room > 0 ? Math.max(SIDE_NOTES_LEAST, room - SIDE_NOTES_CHAT_ROOM) : height;
  return Math.round(Math.max(SIDE_NOTES_LEAST, Math.min(most, height)));
}
function sideNotesHeightApply() {
  const slot = document.getElementById("side-notes-slot");
  if (!slot) return;
  if (!sideNotesDrop.open) { slot.style.removeProperty("--side-notes-open-h"); return; }
  const wanted = sideNotesHeight > 0 ? sideNotesHeight : sideNotesRoom() * SIDE_NOTES_SHARE;
  slot.style.setProperty("--side-notes-open-h", `${sideNotesHeightFit(wanted)}px`);
}
function sideNotesGripStart() {
  const drop = document.getElementById("side-notes-drop");
  const grip = document.getElementById("side-notes-grip");
  if (!drop || !grip) return;
  let start = null;
  const press = (event) => {
    if (!sideNotesDrop.open || event.button !== 0 || event.target.closest("button")) return;
    try { event.currentTarget.setPointerCapture(event.pointerId); } catch (_err) { /* followed as it goes */ }
    start = { y: event.clientY, height: drop.offsetHeight, moved: false };
    event.preventDefault();
  };
  const move = (event) => {
    if (!start) return;
    const by = (event.clientY - start.y) / sideNotesZoom();
    if (!start.moved && Math.abs(by) < 3) return;
    start.moved = true;
    document.body.classList.add("side-notes-sizing");
    sideNotesHeight = sideNotesHeightFit(start.height + by);
    sideNotesHeightApply();
    sideNotesFollow();
  };
  const done = () => {
    if (!start) return;
    const moved = start.moved;
    start = null;
    document.body.classList.remove("side-notes-sizing");
    if (!moved) return;
    try { localStorage.setItem(SIDE_NOTES_HEIGHT_KEY, String(sideNotesHeight)); } catch (_err) { /* this time only */ }
    if (typeof sideLayoutAskedSoon === "function") sideLayoutAskedSoon();
  };
  const back = (event) => {
    if (event.target.closest("button")) return;
    sideNotesHeight = 0;
    try { localStorage.removeItem(SIDE_NOTES_HEIGHT_KEY); } catch (_err) { /* this time only */ }
    sideNotesHeightApply();
  };
  // only the line at its foot (the user, 2026-12-06: "resize的生效区域只有最下面的那个线，而不是整个notifications这个bar都有")
  for (const one of [grip]) {
    if (!one) continue;
    one.addEventListener("pointerdown", press);
    one.addEventListener("pointermove", move);
    one.addEventListener("pointerup", done);
    one.addEventListener("pointercancel", done);
    one.addEventListener("dblclick", back);
  }
  // The panel made smaller: never so far down the chat's box has no room.
  window.addEventListener("resize", sideNotesHeightApply);
}
/* Its bar's buttons, once the panel's page is drawn (renderNotes). */
function sideNotesDropStart() {
  const handle = document.getElementById("side-notes-handle");
  const auto = document.getElementById("side-notes-auto");
  const body = sideNotesScroller();
  if (handle) handle.onclick = () => sideNotesOpen(!sideNotesDrop.open, "the user");
  // THE WHOLE BAR PUTS THEM UP OR DOWN (the user, 2026-12-08: "整个bar都可以，不只是Notification那几个字"): a press
  // anywhere on it but its auto-open button is the Notifications button's.
  const bar = handle && handle.closest(".side-notes-bar");
  if (bar) bar.onclick = (event) => {
    if (event.target.closest("button")) return;
    sideNotesOpen(!sideNotesDrop.open, "the user");
  };
  // OPENING BY ITSELF, ON OR OFF - A BUTTON BESIDE IT (the user, 2026-12-06: "notification是按钮放在中间，另外旁边有一个按钮，
  // 点击之后会开启/关闭auto-expand"): a clock, struck through while off; what it does said as the pointer rests on it.
  const autoShow = () => {
    if (!auto) return;
    auto.setAttribute("aria-pressed", String(sideNotesDrop.auto));
    const words = sideWords(sideNotesDrop.auto ? "Opens by itself after 20 minutes of the chat unused - press to turn off"
      : "Opening by itself is off - press to turn on");
    auto.title = words;
    auto.setAttribute("aria-label", words);
  };
  if (auto) {
    autoShow();
    auto.onclick = () => {
      sideNotesDrop.auto = !sideNotesDrop.auto;
      try { localStorage.setItem("pa.sideNotesAuto", sideNotesDrop.auto ? "1" : "0"); } catch (_err) { /* this time */ }
      if (typeof sideUnusedSettle === "function") sideUnusedSettle();
      autoShow();
    };
  }
  if (body) body.addEventListener("scroll", () => { if (body.scrollTop < 80) sideLoadEarlier(true); }, { passive: true });
  // Scrolled by the user: left where they put it.
  if (body) ["wheel", "touchstart", "keydown", "pointerdown"].forEach((kind) =>
    body.addEventListener(kind, () => { sideNotesPinUntil = 0; }, { passive: true }));
  if (SIDE_NOTES_LOG && typeof ResizeObserver !== "undefined") {
    new ResizeObserver(() => { sideNotesFollow(); sideLayoutAskedSoon(); }).observe(SIDE_NOTES_LOG);
  }
  // A card added or changed is followed at once too, frame or none (a picture's own load is the ResizeObserver's).
  if (SIDE_NOTES_LOG && typeof MutationObserver !== "undefined") {
    new MutationObserver(sideNotesFollow).observe(SIDE_NOTES_LOG, { childList: true, subtree: true });
  }
  sideNotesGripStart();
  sideNotesOpen(sideNotesDrop.open, "", true);
}
/* SOMETHING NEW AMONG THE NOTIFICATIONS: the bar's dot, never pulled down by itself for it. */
sideLogs().forEach((log) => {
  new MutationObserver((changes) => {
    changes.forEach((change) => change.addedNodes.forEach((node) => {
      if (node.nodeType !== 1) return;
      // WHAT HANGS UNDER A LINE - its time, its follow-ups, its view - MARKED AS THAT LINE IS
      if (!node.dataset.view && !node.classList.contains("side-note") && (node.classList.contains("side-did")
          || node.classList.contains("side-msg-view") || node.classList.contains("side-followup"))) {
        const owner = node._line || node.previousElementSibling;
        if (owner && sideViewOfLine(owner) === "notes") node.dataset.view = "notes";
      }
      // NOT A GUESS FROM WHAT IS DRAWN (the user, 2026-12-03: "你现在对什么算已读的判断好像有问题"): what the agent said and
      // is not read yet is asked of the application (sideUnreadLook).
      if (node.dataset.who === "agent") sideUnreadLookSoon();
    }));
  }).observe(log, { childList: true });
});

/* NOT READ YET (agent/side_reads.py; the user, 2026-12-03: "滚到眼前，加一个兜底是鼠标点一下。另外所有unread的消息要有特殊
   标识，很容易看出来（历史记录就算全部read了，从现在开始算)"): what the agent said - an answer, a card - is unread until it
   has stood in view a moment (SIDE_READ_STAY_MS), or is pressed; each unread one marked (.side-unread-line), and a view's
   tab dotted while it has any. Kept by the application, never by this page. */
const SIDE_READ = { ids: new Set(), notes: new Set(), counts: { chat: 0, notes: 0 }, seen: new Map(), long: new Map(),
  asking: false, again: false, timer: 0, hover: false, present: false, idleAt: 0 };
/* READ ONLY WHEN LOOKED AT (the user, 2026-12-03: "可以多条件，比如侧边栏有焦点，鼠标在上面，或者是在工作，且这个内容在展开的地方
   显示超过10s之类" - the panel stands open at the screen's edge while they work elsewhere): in view SIDE_READ_STAY_MS with
   the panel focused or the pointer over it; or in view SIDE_READ_SHOWN_MS while they are at the computer (a key or a move
   of the mouse in the last SIDE_READ_IDLE_S, /api/side/idle); or pressed. */
const SIDE_READ_STAY_MS = 1000, SIDE_READ_SHOWN_MS = 10000, SIDE_READ_IDLE_S = 60, SIDE_READ_TICK_MS = 500,
  SIDE_READ_IDLE_EVERY_MS = 5000;
document.addEventListener("pointermove", () => { SIDE_READ.hover = true; }, { passive: true });
document.addEventListener("pointerover", () => { SIDE_READ.hover = true; }, { passive: true });
document.documentElement.addEventListener("mouseleave", () => { SIDE_READ.hover = false; });
window.addEventListener("blur", () => { if (!document.hasFocus()) SIDE_READ.seen.clear(); });
function sideReadLooking() { return document.hasFocus() || SIDE_READ.hover; }
/* At the computer: asked now and then, only while something unread stands in view. */
async function sideReadPresent() {
  if (Date.now() - SIDE_READ.idleAt < SIDE_READ_IDLE_EVERY_MS) return;
  SIDE_READ.idleAt = Date.now();
  try {
    const said = await api.get("/api/side/idle");
    SIDE_READ.present = said.idle !== null && said.idle !== undefined && Number(said.idle) < SIDE_READ_IDLE_S;
  } catch (_err) { SIDE_READ.present = false; }
}
function sideReadIds(node) {
  return { id: String(node.dataset.message || node.dataset.id || ""), note: String(node.dataset.note || "") };
}
function sideUnreadApply(said) {
  if (said && typeof said === "object") {
    SIDE_READ.ids = new Set([...(said.chat || []), ...(said.notes || [])].map(String));
    SIDE_READ.notes = new Set((said.note_ids || []).map(String));
    SIDE_READ.counts = { chat: (said.chat || []).length, notes: (said.notes || []).length };
  }
  sideInLogs(':scope > [data-who="agent"]').forEach((node) => {
    const { id, note } = sideReadIds(node);
    const on = Boolean((id && SIDE_READ.ids.has(id)) || (note && SIDE_READ.notes.has(note)));
    if (on !== node.classList.contains("side-unread-line")) node.classList.toggle("side-unread-line", on);
  });
  // THE PULL-DOWN'S BAR: how many of the notifications are not read yet - its dot stays while any is.
  const fresh = SIDE_READ.counts.notes || 0;
  document.getElementById("side-notes-handle")?.classList.toggle("side-view-new", fresh > 0);
  const count = document.getElementById("side-notes-new");
  if (count) { count.hidden = !fresh; count.textContent = fresh ? String(fresh) : ""; }
}
async function sideUnreadLook() {
  if (SIDE_READ.asking) { SIDE_READ.again = true; return; }
  SIDE_READ.asking = true;
  try { sideUnreadApply(await api.get("/api/side/unread")); } catch (_err) { /* as it was */ }
  finally { SIDE_READ.asking = false; }
  if (SIDE_READ.again) { SIDE_READ.again = false; sideUnreadLookSoon(); }
}
function sideUnreadLookSoon() {
  clearTimeout(SIDE_READ.timer);
  SIDE_READ.timer = setTimeout(sideUnreadLook, 400);
}
/* One read here: its mark gone at once, said to the application with the rest. */
function sideReadNode(node, ids, notes) {
  const { id, note } = sideReadIds(node);
  if (!id && !note) return;
  SIDE_READ.lastAt = Date.now();                   // for the trail of a jump (sideToEnd, sideJumpWatch)
  if (id) { ids.push(id); SIDE_READ.ids.delete(id); }
  if (note) { notes.push(note); SIDE_READ.notes.delete(note); }
  if (node._json) node._json.unread = false;
  node.classList.remove("side-unread-line");
  // A WORK'S EARLIER WORDS, FOLDED UNDER ITS NEWEST (sideWorkGroup): read with it - never seen alone.
  (node._workOlder || []).forEach((one) => {
    if (one.classList.contains("side-unread-line")) sideReadNode(one, ids, notes);
  });
  SIDE_READ.seen.delete(node);
  SIDE_READ.long.delete(node);
  if (typeof sideUsed === "function" && sideViewOfLine(node) === "chat") sideUsed("read");   // read in the chat: in use
  const view = sideViewOfLine(node);
  SIDE_READ.counts[view] = Math.max(0, (SIDE_READ.counts[view] || 0) - 1);
}
function sideReadSay(ids, notes) {
  sideUnreadApply();
  api.post("/api/side/read", { ids, notes }).then(sideUnreadApply).catch(() => {});
}
function sidePanelAway() {
  const tab = document.getElementById("notes-close");
  return document.hidden || Boolean(tab && tab.textContent === "«");
}
/* SCROLLED INTO VIEW AND STAYED: all of it in view (or, taller than the view, most of the view), in the view shown, the
   panel out - SIDE_READ_STAY_MS of it. */
function sideReadSweep() {
  if (!SIDE_LOG) return;
  sideUnreadApply();                               // an id given to a line since (an answer finished)
  if (sidePanelAway()) { SIDE_READ.seen.clear(); SIDE_READ.long.clear(); return; }
  const now = Date.now();
  const looking = sideReadLooking();
  const ids = [], notes = [], near = new Set(), shownLong = new Set();
  let any = false;
  const places = [[SIDE_LOG, sideScroller()]];
  if (SIDE_NOTES_LOG && sideNotesDrop.open) places.push([SIDE_NOTES_LOG, sideNotesScroller()]);
  places.forEach(([log, scroll]) => {
  const box = scroll ? scroll.getBoundingClientRect() : null;
  if (!box || !(box.height > 0)) return;
  log.querySelectorAll(":scope > .side-unread-line").forEach((node) => {
    const at = node.getBoundingClientRect();
    if (!(at.height > 0)) return;
    const shown = Math.min(at.bottom, box.bottom) - Math.max(at.top, box.top);
    if (shown < Math.min(at.height, box.height) * 0.6) return;
    any = true;
    // LOOKED AT: the panel focused, or the pointer over it - a moment.
    if (looking) {
      near.add(node);
      if (!SIDE_READ.seen.has(node)) SIDE_READ.seen.set(node, now);
      if (now - SIDE_READ.seen.get(node) >= SIDE_READ_STAY_MS) { sideReadNode(node, ids, notes); return; }
    }
    // AT THE COMPUTER, THE PANEL OUT: shown a good while.
    if (SIDE_READ.present) {
      shownLong.add(node);
      if (!SIDE_READ.long.has(node)) SIDE_READ.long.set(node, now);
      if (now - SIDE_READ.long.get(node) >= SIDE_READ_SHOWN_MS) sideReadNode(node, ids, notes);
    }
  });
  });
  [...SIDE_READ.seen.keys()].forEach((node) => { if (!near.has(node)) SIDE_READ.seen.delete(node); });
  [...SIDE_READ.long.keys()].forEach((node) => { if (!shownLong.has(node)) SIDE_READ.long.delete(node); });
  if (any) sideReadPresent();
  else { SIDE_READ.present = false; SIDE_READ.idleAt = 0; }
  if (ids.length || notes.length) sideReadSay(ids, notes);
}
sideEvery(sideReadSweep, SIDE_READ_TICK_MS, true);
/* THE CHAT JUMPING DOWN BY ITSELF, HOWEVER IT WAS DONE (sideToEnd or not) - a Debugger build's trail only (2026-12-04: the
   whole chat to its end the moment a message's blue goes): down far, with no wheel, key or press of the user's just before. */
const SIDE_JUMP = { top: null, handAt: 0 };
["wheel", "keydown", "pointerdown"].forEach((kind) => document.addEventListener(kind, () => { SIDE_JUMP.handAt = Date.now(); },
  { passive: true, capture: true }));
function sideJumpWatch() {
  const scroll = sideScroller();
  if (!scroll || scroll._jumpWatched) return;
  scroll._jumpWatched = true;
  scroll.addEventListener("scroll", () => {
    const top = scroll.scrollTop, before = SIDE_JUMP.top;
    SIDE_JUMP.top = top;
    if (SIDE_TRAIL_ON !== true || before === null || top - before < 400 || Date.now() - SIDE_JUMP.handAt < 600) return;
    sideTrail(`chat jumped down ${Math.round(top - before)} px by itself`,
      { readAgo: SIDE_READ.lastAt ? Date.now() - SIDE_READ.lastAt : null,
        fromEnd: Math.round(scroll.scrollHeight - top - scroll.clientHeight) });
  }, { passive: true });
}
setTimeout(sideJumpWatch, 1000);
/* BACK TO NOTIFICATIONS WHEN THE CHAT IS LEFT (the user, 2026-12-03: "如果我在用电脑，连续20min不用chat/instruction (包括没有
   读/移动chat/instruction的东西), 自动把显示panel切回notification。这个只对side panel expand的时候生效，如果side panel是
   collapose状态是不生效的"): Chat or Instruction shown and the panel out - SIDE_UNUSED_MS of that with nothing done in
   it (no press, wheel, key or words typed, nothing read; the pointer only passing over it is not use) and it turns to
   Notifications. Counted only while that holds: put away, it waits; anything done in it, it starts again. Never with
   words in the box not sent. (At the computer or not no longer asked - see sideUnusedTick.) */
const SIDE_UNUSED_MS = 20 * 60 * 1000, SIDE_UNUSED_TICK_MS = 30 * 1000;
const SIDE_UNUSED = { left: 0, at: Date.now() };
function sideUsed(why = "") {
  if (SIDE_UNUSED.left > 0) sideUnusedSay(`set back to 0 by ${why || "?"} in ${SIDE_VIEW}, ${Math.round(SIDE_UNUSED.left / 1000)} s counted`);
  SIDE_UNUSED.left = 0;
}
/* WHAT SET IT BACK, AND WHEN IT TURNED - IN THE LOG, IN A DEBUGGER BUILD ONLY (the user, 2026-12-03: "想确认到底是哪一下清零
   的...这个可以的"): each time counted time is set back to 0, why and how much; each turn. Only where the side pages keep
   their trail (SIDE_TRAIL_ON, /api/side/trail_on) - a released build sends and runs none of it. */
function sideUnusedSay(what) {
  if (typeof SIDE_TRAIL_ON === "undefined" || SIDE_TRAIL_ON !== true) return;
  api.post("/api/side/unused_trail", { what: String(what).slice(0, 200) }).catch(() => {});
}
// NOT THE POINTER PASSING OVER IT (the user, 2026-12-03: "仅仅是鼠标移动到sidebar上不停止自动切换notification计时"): the panel
// stands at the screen's edge, crossed on the way to anything there - a move over it set the count back each time, and
// it never turned. A press, the wheel, a key or words typed are its use.
// PUTTING IT AWAY OR BRINGING IT BACK IS NOT ITS USE (the user, 2026-12-03: "collapose/extend 侧边栏，不取消计时，只是collapose
// 状态的时间不计入计时"): a press on its » / « tab leaves the count as it is.
["pointerdown", "wheel", "keydown", "input"].forEach((kind) => document.addEventListener(kind, (event) => {
  if (event.target && event.target.closest && event.target.closest("#notes-close")) return;
  sideUsed(kind);
}, { passive: true, capture: true }));
// (No "scroll": the panel scrolls itself as something comes - the wheel and the scroll bar pressed are the user's.)
// COUNTED AT THE COMPUTER OR NOT (the user, 2026-12-03: "这个是不是太严格了。要不不要这个设定吧"): a minute without a key
// or a move, reading, stopped the count - it is counted whenever the panel is out on Chat or Instruction.
// THE TIME OUT, AND ONLY IT (sideUnusedSettle): the time since the count was last brought up to date is added only if the
// panel stood out on Chat or Instruction then - brought up to date at each tick and whenever it is put away or brought
// back (sidePeeking) or hidden or shown, so a stretch put away is never counted and the count is kept across it.
let sideUnusedCounting = null;
function sideUnusedNow() {
  // NOT WHILE THEY ARE PULLED DOWN, NOR WITH OPENING BY ITSELF TURNED OFF (the bar's box; 2026-12-06: "可以关掉").
  return Boolean(SIDE_LOG) && sideNotesDrop.auto && !sideNotesDrop.open && !sidePanelAway();
}
function sideUnusedSettle() {
  try {
    const now = Date.now();
    if (sideUnusedCounting) SIDE_UNUSED.left += now - SIDE_UNUSED.at;
    SIDE_UNUSED.at = now;
    sideUnusedCounting = sideUnusedNow();
  } catch (_err) { /* called while the page is still being read, before the count stands: nothing to settle */ }
}
document.addEventListener("visibilitychange", sideUnusedSettle);
async function sideUnusedTick() {
  sideUnusedSettle();
  if (!sideUnusedCounting) return;
  if (SIDE_UNUSED.left < SIDE_UNUSED_MS) return;
  if (String(document.getElementById("side-input")?.value || "").trim()) return;   // words not sent: left as it is
  sideUnusedSay(`turned to Notifications (pulled down) from ${SIDE_VIEW} after ${Math.round(SIDE_UNUSED.left / 60000)} min unused`);
  SIDE_UNUSED.left = 0;
  sideAutoTurn();
}
/* TURNED, SEEN TO TURN (the user, 2026-12-03: "自动切回要加个动画好了"): the notifications pulled down, sliding in from
   the bar - at once where motion is turned down. */
function sideAutoTurn() {
  sideNotesOpen(true, "the chat unused");
  const drop = document.getElementById("side-notes-drop");
  if (!drop || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  drop.classList.add("side-notes-dropping");
  setTimeout(() => drop.classList.remove("side-notes-dropping"), 1200);
}
sideEvery(sideUnusedTick, SIDE_UNUSED_TICK_MS);

/* PRESSED, READ - however it stands. */
document.addEventListener("pointerdown", (event) => {
  const node = event.target.closest && event.target.closest("#side-chat-log > .side-unread-line, #side-notes-log > .side-unread-line");
  if (!node) return;
  const ids = [], notes = [];
  sideReadNode(node, ids, notes);
  if (ids.length || notes.length) sideReadSay(ids, notes);
}, true);

function sideSay(who, words, kind = "", fresh = true, at = "", toEnd = true) {
  if (!SIDE_LOG) return null;
  const line = document.createElement("div");
  line.dataset.who = who;
  const view = sideLineView || SIDE_VIEW;
  if (view === "notes") line.dataset.view = "notes";
  // WHEN, UNDER EACH (the user, 2026-11-16: "每个message要显示时间").
  line.dataset.time = notesAt(at || new Date().toISOString());
  sideInsert(line, at || new Date().toISOString());  // in its place first, by when: what goes beside it goes there
  sideWrite(line, words, kind, fresh);
  if (toEnd) { if (sideViewOfLine(line) === "notes") sideNotesToEnd(); else sideToEnd(); }
  return line;
}

async function sideLoad() {
  // THE SIDE PANEL'S ONE CONVERSATION (the user, 2026-11-16: "所有agent的话，所有我的话都在一个session里"): what the
  // agent told and what was said here, as the agent reads it - kept by the agent, not by this page. A STRETCH AT A
  // TIME (2026-11-17: "默认显示的是到上上个summary point 为止的history, 如果用户继续上翻会继续load之前的"): the rest
  // as the user scrolls up (sideLoadEarlier).
  sideAskControl();                                // the agent may have the screen already
  let said;
  try { said = await api.get("/api/side/conversation"); } catch (_err) { return; }
  sideChat.id = said.conversation_id || "";
  sideChat.notesId = said.notes_conversation_id || sideChat.notesId || "";
  sideQueueRead(said.queue || []);                 // those still waiting: dimmed at the chat's end, not lines yet
  sideChat.loadingPast = true;
  // THE CHAT'S OWN LINES, whichever view is shown (the user, 2026-12-03: "为什么chat刚打开是这样的，没有历史消息" - the
  // panel left on Notifications, the chat's history was drawn as that view's and hidden in the chat).
  sideLineView = "chat";
  try { sideShowPast(said); } finally { sideLineView = ""; sideChat.loadingPast = false; }
  sideChat.oldest = said.from || "";
  sideChat.earlier = Boolean(said.earlier);
  // THE NOTIFICATIONS' OWN CONVERSATION - drawn when that view is first shown, not at the start (the user, 2026-11-30:
  // "notifications panel 现在加载很卡"): the chat open, its cards never drawn behind it.
  if (sideNotesDrop.open) sideNotesLoad();
  if (said.unread) sideUnreadApply(said.unread);   // each not read yet marked, the tabs dotted by them
  else sideUnreadLookSoon();
  sideToEndOnceDrawn();
  setTimeout(sideFarSoon, 400);                    // once at its end: what is far above it let go of
}

/* At the chat's end - now, and again once what is still coming in (its notes, pictures, cards) is drawn. */
function sideToEndOnceDrawn() {
  sideToEnd();
  requestAnimationFrame(() => sideToEnd());
  setTimeout(sideToEnd, 350);
}

/* A stretch from before, drawn in its place - never moving the chat to its end. Each line drawn keeps what it was
   drawn from (`_json`, `_followups`): let go of far above the view, it is drawn again from them (sideFarTidy). */
function sideShowPast(said) {
  const asked = new Map();
  (said.followups || []).forEach((one) => {
    if (!asked.has(one.message_id)) asked.set(one.message_id, []);
    asked.get(one.message_id).push(one);
  });
  let run = null;                                  // the screen's steps one after another, in one folded block
  for (const one of said.messages || []) {
    const meta = one.metadata || {};
    if (meta.origin === "notification_answer") continue;   // the agent's to read, not a line said
    // Let go of already (its placeholder holds it): drawn again only there, never twice.
    if (!sideChat.redrawAt && SIDE_LOG && one.id
        && SIDE_LOG.querySelector(`.side-unloaded[data-unloaded-id="${CSS.escape(String(one.id))}"]`)) continue;
    if (meta.kind === "screen_control") {
      if (document.querySelector(`[data-message-id="${CSS.escape(String(one.id))}"]`)) continue;
      if (!run) run = sideControlRun(one.created_at, false);
      sideControlStep(run, String(one.content || ""), one.created_at, String(one.id || ""), String(meta.output || ""));
      continue;
    }
    run = null;
    if (meta.origin === "notification") {
      const card = sidePastNote(one);
      if (card) { card._json = one; card._followups = asked.get(one.id) || []; }
      // Its follow-ups under it - on its live card when it is still waiting (that took its place).
      const theirs = SIDE_NOTES_LOG || SIDE_LOG;
      const told = theirs.querySelector(`[data-id="${CSS.escape(String(one.id))}"]`)
        || theirs.querySelector(`[data-note="${CSS.escape(String(meta.notification_id || ""))}"]`);
      if (told) (asked.get(one.id) || []).forEach((fu) => sideFollowUpCard(told, fu.about, fu.question, fu.answer, fu.id));
      continue;
    }
    if (meta.origin === "compacted") { sideCompacted(one); continue; }
    // SAID BY THE APPLICATION IN THE USER'S PLACE - a work's hand-over, a screen card approved later: one grey line,
    // never their own blue (the user, 2026-11-30: "是不是用暗色gray, 说收到XX什么的，就一个message就行").
    if (["work_handover", "screen_approved", "command_approved"].includes(meta.origin)) { sideAppLine(one); continue; }
    if (!(one.role === "user" || one.role === "assistant") || !String(one.content || "").trim()) continue;
    if (meta.queued && [...sideChat.queue.values()].some((held) => held.id === one.id)) continue;   // over the box
    sideChat.used = true;
    // From before: their pictures a press away, none opened by themselves. One that waited its turn stands where it was
    // taken up, after the answers given meanwhile - with the time it was sent.
    const line = sideSay(one.role === "user" ? "you" : "agent", one.content, "", false, meta.taken_at || one.created_at, false);
    if (!line) continue;
    if (meta.taken_at) line.dataset.time = notesAt(one.created_at);
    line.dataset.id = one.id;
    line._json = one;
    line._followups = asked.get(one.id) || [];
    if (one.role === "assistant" && ((meta.reactions || []).length || meta.bad_content || meta.good_content)) {
      sideReactDraw(line, meta.reactions || [], Boolean(meta.bad_content), Boolean(meta.good_content));
    }
    if (one.role === "assistant") line.dataset.message = one.id;
    if (one.role === "user") sideFilesShown(line, meta.attachments || [], true);   // its pictures once near the view
    if (one.role === "user" && meta.about) sideAboutLabel(line, meta.about);      // the card it was said about
    (asked.get(one.id) || []).forEach((fu) => sideFollowUpCard(line, fu.about, fu.question, fu.answer, fu.id));
    if (one.role === "assistant") sideNoted(one.id, meta.noted || []);   // what it wrote where it belongs (chat_writes)
    if (one.role === "assistant") sideTook(line, meta.took_seconds);   // the time it took, as when it came
    if (one.role === "assistant" && meta.chat_work) sideOngoingLink(line, meta.chat_work, meta.opens);   // a work's word: its panel
    if (one.role === "assistant" && meta.held_answer) sideHeldCountdown(line, meta.held_answer);   // still counting: its Stop
  }
}

/* SCROLLED TO THE TOP, THE STRETCH BEFORE IT - the chat kept where it was read. */
async function sideLoadEarlier(notes = false) {
  // EACH ITS OWN HISTORY: the notifications' back from their oldest (their pull-down scrolled up), the chat's from its.
  const oldest = notes ? sideChat.notesOldest : sideChat.oldest;
  const earlier = notes ? sideChat.notesEarlier : sideChat.earlier;
  if (sideChat.loadingEarlier || !earlier || !oldest) return;
  sideChat.loadingEarlier = true;
  const scroll = notes ? sideNotesScroller() : document.querySelector("#notes-page .notes-scroll");
  const fromEnd = scroll ? scroll.scrollHeight - scroll.scrollTop : 0;
  try {
    const said = await api.get(`/api/side/conversation?before=${encodeURIComponent(oldest)}${notes ? "&view=notes" : ""}`);
    sideChat.loadingPast = true;
    sideLineView = notes ? "notes" : "chat";       // whose history was asked for
    try { sideShowPast(said); } finally { sideLineView = ""; sideChat.loadingPast = false; }
    if (notes) {
      sideChat.notesOldest = said.from || sideChat.notesOldest;
      sideChat.notesEarlier = Boolean(said.earlier);
    } else {
      sideChat.oldest = said.from || sideChat.oldest;
      sideChat.earlier = Boolean(said.earlier);
    }
    if (scroll) scroll.scrollTop = scroll.scrollHeight - fromEnd;
  } catch (_err) { /* tried again at the next scroll */ }
  finally { sideChat.loadingEarlier = false; }
}

/* LET GO OF FAR ABOVE THE VIEW, DRAWN AGAIN AS IT COMES NEAR (the user, 2026-11-24: "1-4都做" - after Play closed the
   side panel's page held ~250 MB, the chat the biggest part: every message loaded stayed drawn, its pictures with it).
   A message from before (drawn by sideShowPast, so kept as `_json`) more than SIDE_FAR_SCREENS screens above what is
   seen is put away: its line and what goes with it (its small grey lines, its Picture mark, its follow-up cards)
   replaced by one empty placeholder as tall, the view kept where it was; its pictures let go of (src taken off -
   never set to "", which would ask for the page itself), its drawings emptied. Back within SIDE_NEAR_SCREENS of the
   view, it is drawn again from what it was drawn from, in its place. Never one still in use (sideKeepDrawn). */
const SIDE_FAR_SCREENS = 2;
const SIDE_NEAR_SCREENS = 1;
const SIDE_FAR_MS = 200;
let sideFarTimer = 0;
function sideScroller() { return document.querySelector("#notes-page .notes-scroll"); }
/* HOW WIDE THE CHAT'S SCROLLBAR IS, as --side-bar-w (the user, 2026-12-08: "还在输入框上面，只是不要像之前一样挡住右侧的
   拉动条"): the chat window's tab above the box stands left of it (styles.css .side-chat-pop). Measured on a scroller of its
   own, always scrolling, so the width is the same whether the chat scrolls yet or not; inside #notes-page, as the panel
   hides any other child of the body. */
function sideBarWidth() {
  const home = document.getElementById("notes-page");
  if (!home) return;
  const probe = document.createElement("div");
  probe.className = "notes-scroll";
  probe.style.cssText = "position:absolute;visibility:hidden;pointer-events:none;top:0;left:0;width:100px;height:50px;"
    + "overflow-y:scroll;padding:0;flex:none";
  home.appendChild(probe);
  const laid = probe.offsetWidth > 0;              // a page not drawn (hidden) says nothing: the CSS's own width stays
  const width = Math.max(0, probe.offsetWidth - probe.clientWidth);
  probe.remove();
  if (laid) document.documentElement.style.setProperty("--side-bar-w", `${width}px`);
}
function sideFarSoon() {
  if (sideFarTimer) return;                        // at most once in SIDE_FAR_MS, however fast it scrolls
  sideFarTimer = setTimeout(() => { sideFarTimer = 0; sideFarTidy(); }, SIDE_FAR_MS);
}
/* A message's line and what goes after it in the chat: its small grey lines (sideTook, sideDid, sideNoted) and its
   Picture mark (sideWrite) - and its follow-up cards (sideFollowUpCard), wherever they stand. */
function sideUnitOf(line) {
  const unit = [line];
  for (let next = line.nextElementSibling; next && !next.dataset.at
       && (next.classList.contains("side-did") || next.classList.contains("side-msg-view")); next = next.nextElementSibling) {
    unit.push(next);
  }
  return unit;
}
function sideCardsOf(unit) {
  return SIDE_LOG ? [...SIDE_LOG.querySelectorAll(":scope > .side-followup")].filter((card) => unit.includes(card._line)) : [];
}
/* STILL IN USE, NEVER LET GO OF: one being replied to; a box in it with the caret or with words typed; a countdown
   still running (sideHeldCountdown); an answer being written or said word by word; a card still waiting (its live
   one, renderNotes); a thread begun here, not kept with what it was drawn from; a follow-up asked here, open or
   still answered; one just found. */
function sideKeepDrawn(unit) {
  const active = document.activeElement;
  const turns = [...sideChat.turns.values()];
  const replying = sideChat.replyTo ? String(sideChat.replyTo.id || "") : "";
  const cards = sideCardsOf(unit);
  if (cards.length !== (unit[0]._followups || []).length) return true;
  if (cards.some((card) => card.classList.contains("open") || !card.dataset.id || card.contains(active))) return true;
  return unit.some((node) => (active && active !== document.body && node.contains(active))
    || node.classList.contains("working") || node.classList.contains("side-typing") || node.classList.contains("side-found")
    || Boolean(node.querySelector(".side-held[data-running='1'], .working, .side-typing"))
    || turns.some((line) => line && (line === node || node.contains(line)))
    || Boolean(replying && node.dataset.note === replying)
    || (node.classList.contains("side-note") && !node.classList.contains("answered"))
    || Boolean(node.dataset.note && typeof notesRow === "function" && notesRow(node.dataset.note))
    || [...node.querySelectorAll("input, textarea")].some((box) => String(box.value || "").trim())
    || Boolean(node.querySelector(".side-thread .side-msg, .side-report-thread .side-msg")
               && !((node._json && node._json.metadata) || {}).thread));
}
/* Its pictures and drawings let go of, before it goes. */
function sideLetGo(node) {
  node.querySelectorAll("img").forEach((picture) => {
    if (sideLazySeen) sideLazySeen.unobserve(picture);
    picture.removeAttribute("src");
  });
  node.querySelectorAll("canvas").forEach((canvas) => { canvas.width = 0; canvas.height = 0; });
}
function sideUnload(units) {
  const scroll = sideScroller();
  const before = scroll ? scroll.scrollHeight : 0;
  const gap = parseFloat(getComputedStyle(SIDE_LOG).rowGap) || 0;      // the chat's grid: a gap between each two
  units.forEach((unit) => {
    const line = unit[0];
    let tall = gap * (unit.length - 1);
    unit.forEach((node) => {
      const style = getComputedStyle(node);
      tall += node.offsetHeight + (parseFloat(style.marginTop) || 0) + (parseFloat(style.marginBottom) || 0);
    });
    const holder = document.createElement("div");
    holder.className = "side-unloaded";
    if (sideInView(line, "notes")) holder.dataset.view = "notes";     // kept in its own view (two views)
    holder.dataset.at = line.dataset.at || "";
    holder.dataset.unloadedId = String(line._json.id || "");
    if (line.dataset.workLine) holder.dataset.workLine = line.dataset.workLine;   // still its work's newest (sideWorkGroup)
    holder.setAttribute("aria-hidden", "true");
    holder.style.height = `${Math.max(0, Math.round(tall))}px`;
    holder._kept = { messages: [line._json], followups: line._followups || [] };
    line.before(holder);
    sideCardsOf(unit).forEach((card) => { card._anchor = null; card.remove(); });
    unit.forEach((node) => { sideLetGo(node); node.remove(); });
  });
  // AS TALL AS IT WAS: what is above the view changed by what the placeholders missed (margins run together) - the view
  // moved back by as much, so what is read stays where it is.
  const moved = scroll ? scroll.scrollHeight - before : 0;
  if (scroll && moved) scroll.scrollTop += moved;
  if (typeof sideLayoutAskedSoon === "function") sideLayoutAskedSoon();
}
/* Whether a line is of the view shown (or of `view`) - every line, where there are no views (a page without them). */
function sideInView(node, view = "") {
  if (typeof sideViewOfLine !== "function") return !view;
  return sideViewOfLine(node) === (view || (typeof SIDE_VIEW === "undefined" ? "chat" : SIDE_VIEW));
}
function sideRedraw(holder) {
  if (!holder || !holder.isConnected || !holder._kept) return;
  const scroll = sideScroller();
  const before = scroll ? scroll.scrollHeight : 0;
  const above = scroll ? holder.getBoundingClientRect().bottom <= scroll.getBoundingClientRect().top : false;
  sideChat.redrawAt = holder;
  sideLineView = holder.dataset.view === "notes" ? "notes" : "chat";
  try { sideShowPast(holder._kept); } finally { sideChat.redrawAt = null; sideLineView = ""; }
  holder.remove();
  const moved = scroll ? scroll.scrollHeight - before : 0;
  if (scroll && above && moved) scroll.scrollTop += moved;
}
function sideFarTidy() {
  const scroll = sideScroller();
  if (!scroll || !SIDE_LOG) return;
  const view = scroll.getBoundingClientRect();
  const screen = view.height;
  if (!(screen > 0)) return;                        // not shown (the panel put away, the Play view over it)
  // ONLY THE VIEW SHOWN (two views, 2026-11-30: "现在notification 为什么不能拉到最下面呀" - the other view's lines, hidden,
  // stand nowhere: taken as near, drawn again at every scroll, the page moved under the user's hand).
  // Near the view again: drawn again.
  [...SIDE_LOG.querySelectorAll(":scope > .side-unloaded")].forEach((holder) => {
    if (!sideInView(holder)) return;
    const at = holder.getBoundingClientRect();
    if (at.bottom > view.top - SIDE_NEAR_SCREENS * screen && at.top < view.bottom + SIDE_NEAR_SCREENS * screen) sideRedraw(holder);
  });
  // Far above it: let go of - in order from the top, until one is not far.
  const far = view.top - SIDE_FAR_SCREENS * screen;
  const units = [];
  for (const node of [...SIDE_LOG.children]) {
    if (!node._json || !node.isConnected) continue;
    if (!sideInView(node)) continue;     // the other view's: hidden, let be
    if (node.classList.contains("side-work-older")) continue;   // folded under its work's newest: stands nowhere
    if (node.getBoundingClientRect().top >= far) break;
    const unit = sideUnitOf(node);
    if (unit[unit.length - 1].getBoundingClientRect().bottom >= far) break;
    if (!sideKeepDrawn(unit)) units.push(unit);
  }
  if (units.length) sideUnload(units);
}
/* What the messages let go of held of pictures, in order (the drawer's pictures, sideDrawImages). */
function sideUnloadedPictures() {
  if (!SIDE_LOG) return [];
  return [...SIDE_LOG.querySelectorAll(":scope > .side-unloaded")].flatMap((holder) =>
    ((holder._kept && holder._kept.messages) || []).flatMap((one) => ((one.metadata || {}).attachments || [])
      .filter((file) => file.picture).map((file) => `/api/chat/file?id=${encodeURIComponent(file.id)}`)));
}

/* PICTURES READ ONLY NEAR THE VIEW (the user, 2026-11-24): every one lazy and decoded off the page's way; one of a
   message from before (`later`) is not even asked for until it comes within SIDE_PICTURE_NEAR of the chat's view -
   its address kept in data-src till then. Without IntersectionObserver, at once. */
const SIDE_PICTURE_NEAR = "800px 0px";
let sideLazySeen = null;
function sideLazyPicture(picture, address, later = false) {
  picture.loading = "lazy";
  picture.decoding = "async";
  const scroll = later && typeof IntersectionObserver !== "undefined" ? sideScroller() : null;
  if (!scroll) { picture.src = address; return; }
  picture.dataset.src = address;
  if (!sideLazySeen) {
    sideLazySeen = new IntersectionObserver((seen) => seen.forEach((one) => {
      if (!one.isIntersecting) return;
      sideLazySeen.unobserve(one.target);
      if (one.target.dataset.src) one.target.src = one.target.dataset.src;
    }), { root: scroll, rootMargin: SIDE_PICTURE_NEAR });
  }
  sideLazySeen.observe(picture);
}

/* SEARCHED, AS WECHAT SEARCHES A CHAT (the user, 2026-11-17: "要支持搜索功能，可以做exact match找到之前的聊天内容并且
   display in chat context"): the messages with the words, exactly, the newest first; pressed, the chat goes to it,
   what was said round it drawn - from before it on, scrolled either way. */
let sideSearchTimer = 0;
function sideSearchOpen(open) {
  const box = $("#side-search");
  if (!box) return;
  box.hidden = !open;
  $("#side-search-open")?.setAttribute("aria-pressed", String(open));
  if (open) $("#side-search-input")?.focus();
  else { const hits = $("#side-search-hits"); if (hits) hits.innerHTML = ""; }
}
function sideSearchTyped() {
  clearTimeout(sideSearchTimer);
  sideSearchTimer = setTimeout(async () => {
    const words = String($("#side-search-input")?.value || "").trim();
    const hits = $("#side-search-hits");
    if (!hits) return;
    if (!words) { hits.innerHTML = ""; return; }
    let said;
    try { said = await api.get(`/api/side/search?q=${encodeURIComponent(words)}`); } catch (_err) { return; }
    // THE NOTIFICATIONS' TOO, EACH SAID TO BE ONE (the user, 2026-12-08: "能不能都有效"): pressed, they are pulled down at it.
    hits.innerHTML = (said.hits || []).map((one) => `<button type="button" class="side-search-hit" data-hit="${escapeHtml(one.id)}"
        data-hit-view="${one.view === "notes" ? "notes" : "chat"}">
        <span class="side-search-who">${one.view === "notes" ? `<span class="side-search-where">${escapeHtml(sideWords("Notifications"))}</span> · ` : ""}${
          escapeHtml(one.role === "user" ? "You" : (sideAgent.name || "Agent"))} · ${escapeHtml(notesAt(one.created_at))}</span>
        <span class="side-search-words chat-message">${escapeHtml(one.before)}<mark>${escapeHtml(one.found)}</mark>${escapeHtml(one.after)}</span></button>`).join("")
      || `<p class="side-search-none">${escapeHtml("Nothing found")}</p>`;
  }, 250);
}
async function sideJumpTo(id) {
  if (!SIDE_LOG || !id) return;
  const find = () => SIDE_LOG.querySelector(`[data-id="${CSS.escape(String(id))}"]`);
  // LET GO OF, FAR ABOVE (sideFarTidy): drawn again where it was, first.
  const held = SIDE_LOG.querySelector(`.side-unloaded[data-unloaded-id="${CSS.escape(String(id))}"]`);
  if (held) sideRedraw(held);
  let line = find();
  if (!line) {
    try {
      const said = await api.get(`/api/side/conversation?around=${encodeURIComponent(id)}`
        + (sideChat.oldest ? `&before=${encodeURIComponent(sideChat.oldest)}` : ""));
      sideShowPast(said);
      if (said.from) sideChat.oldest = said.from;
      sideChat.earlier = Boolean(said.earlier);
    } catch (_err) { return; }
    line = find();
  }
  if (!line) return;
  line.scrollIntoView({ block: "center" });
  // The small screen over the top of the chat (side-board.js): the hit in the middle of what is left below it.
  const board = document.getElementById("side-board");
  const scroller = line.closest(".notes-scroll");
  if (board && !board.hidden && scroller) {
    const zoom = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
    const below = board.getBoundingClientRect().bottom, end = scroller.getBoundingClientRect().bottom;
    const at = line.getBoundingClientRect();
    scroller.scrollTop += ((at.top + at.height / 2) - (below + end) / 2) / zoom;
  }
  line.classList.add("side-found");
  setTimeout(() => line.classList.remove("side-found"), 2400);
}
/* A SEARCH'S HIT AMONG THE NOTIFICATIONS (the user, 2026-12-08: "能不能都有效"): they are pulled down, their history
   loaded, the stretch around it brought in when it is further back, and it is shown in the middle of them, marked as a
   hit of the chat is (sideJumpTo) - never taken to their end meanwhile (sideNotesPin let go). */
async function sideJumpToNote(id) {
  if (!SIDE_NOTES_LOG || !id) return;
  if (!sideNotesDrop.open) sideNotesOpen(true, "a search's hit");
  await sideNotesLoad();
  const find = () => SIDE_NOTES_LOG.querySelector(`[data-id="${CSS.escape(String(id))}"]`);
  const held = SIDE_NOTES_LOG.querySelector(`.side-unloaded[data-unloaded-id="${CSS.escape(String(id))}"]`);
  if (held) sideRedraw(held);
  let line = find();
  if (!line) {
    try {
      const said = await api.get(`/api/side/conversation?view=notes&around=${encodeURIComponent(id)}`
        + (sideChat.notesOldest ? `&before=${encodeURIComponent(sideChat.notesOldest)}` : ""));
      sideChat.loadingPast = true;
      sideLineView = "notes";
      try { sideShowPast(said); } finally { sideLineView = ""; sideChat.loadingPast = false; }
      if (said.from) sideChat.notesOldest = said.from;
      sideChat.notesEarlier = Boolean(said.earlier);
    } catch (_err) { return; }
    line = find();
  }
  if (!line) return;
  sideNotesPinUntil = 0;                             // not taken to their end as they are drawn
  // in the middle of their own scroller - only it moved, never the chat under them
  const scroll = sideNotesScroller();
  if (scroll) {
    const zoom = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
    const at = line.getBoundingClientRect(), box = scroll.getBoundingClientRect();
    scroll.scrollTop += ((at.top + at.height / 2) - (box.top + box.height / 2)) / zoom;
  }
  line.classList.add("side-found");
  setTimeout(() => line.classList.remove("side-found"), 2400);
}

/* SAID AS IF SPOKEN (the user, 2026-11-17: "凡是agent被自己trigger 弹出消息的（不是用户说他回答的），这个输出用比较慢的word by
   word, 有一种在说话的感觉"): what the agent tells of itself shown a word at a time (a character at a time in Chinese
   and Japanese) - its marks and its head at once. Not where the user asked for less motion. */
const SIDE_WORD_MS = 90;
const SIDE_HAN_MS = 55;
function sideTypeOut(line) {
  if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const walker = document.createTreeWalker(line, NodeFilter.SHOW_TEXT, { acceptNode: (node) =>
    node.parentElement && node.parentElement.closest(".side-extras, .side-note-head, .side-react-row, button")
      ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT });
  const parts = [];
  while (walker.nextNode()) parts.push(walker.currentNode);
  const han = /[\u3000-\u9fff\uac00-\ud7af\uff00-\uffef]/;
  const queue = parts.map((node) => {
    const bits = String(node.textContent || "").match(/[\u3000-\u9fff\uac00-\ud7af\uff00-\uffef]|[^\s\u3000-\u9fff\uac00-\ud7af\uff00-\uffef]+\s*|\s+/g) || [];
    node.textContent = "";
    return { node, bits };
  });
  line.classList.add("side-typing");
  let at = 0;
  let bit = 0;
  const scroll = document.querySelector("#notes-page .notes-scroll");
  const step = () => {
    while (at < queue.length && bit >= queue[at].bits.length) { at += 1; bit = 0; }
    if (at >= queue.length) { line.classList.remove("side-typing"); return; }
    const said = queue[at].bits[bit];
    queue[at].node.textContent += said;
    bit += 1;
    if (scroll && scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 120) sideToEnd();
    setTimeout(step, han.test(said) ? SIDE_HAN_MS : SIDE_WORD_MS);
  };
  step();
}

/* QUICK REACTIONS, AS SLACK HAS THEM (the user, 2026-11-17: "agent的每个回复，有一个快速emoji功能，代表用户对这个的反应（里面有
   emoji代表good content和bad content)"): under each thing the agent said, those given, and a face to add one. */
// Expressions only ("emoji 只是用户的expression"); whether it was good or bad content is its own pair of thumbs beside
// them (the user, 2026-11-20: "所有content, good 和bad 都放在快速栏，(大拇指和倒拇指)， 其它的是emoji").
const SIDE_REACTIONS = [["\u2764\uFE0F", "Heart"], ["\u{1F602}", "Laughing"],
  ["\u{1F62E}", "Surprised"], ["\u{1F622}", "Sad"], ["\u{1F914}", "Thinking"], ["\u{1F389}", "Celebrating"]];
const SIDE_REACT_FACE = `<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><circle cx="8" cy="8" r="6.2" fill="none" stroke="currentColor" stroke-width="1.3"/><path d="M5.4 9.4c.7 1 1.6 1.5 2.6 1.5s1.9-.5 2.6-1.5" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"/><circle cx="6" cy="6.6" r=".8" fill="currentColor"/><circle cx="10" cy="6.6" r=".8" fill="currentColor"/></svg>`;
/* BAD CONTENT AS A MARK, NOT WORDS (the user, 2026-11-17: "bad content也用一个logo"): a thumb down, said by its title. */
const SIDE_BAD_MARK = `<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M6.2 9.6H3.4a1.2 1.2 0 0 1-1.2-1.4l.8-4.3A1.3 1.3 0 0 1 4.3 2.8h5.5v6.6L7.6 13.4a1 1 0 0 1-1.8-.5zM9.8 2.8h2.6a1 1 0 0 1 1 1v4.6a1 1 0 0 1-1 1H9.8" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>`;
/* GOOD CONTENT, ITS THUMB UP (the user, 2026-11-20: "good 和bad是代表好推送和坏推送"). */
const SIDE_GOOD_MARK = `<svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true"><path d="M9.8 6.4h2.8a1.2 1.2 0 0 1 1.2 1.4l-.8 4.3a1.3 1.3 0 0 1-1.3 1.1H6.2V6.6l2.2-4a1 1 0 0 1 1.8.5zM6.2 13.2H3.6a1 1 0 0 1-1-1V7.6a1 1 0 0 1 1-1h2.6" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linejoin="round"/></svg>`;
function sideReactHtml(given, bad = false, good = false) {
  // TAKEN AWAY (the user, 2026-11-22: "你那个emoji, thum up and down 取消"): quick replies say it instead (sideCardQuickHtml).
  if (!SIDE_REACTIONS_SHOWN) return "";
  const named = new Map(SIDE_REACTIONS);
  // A thumbs up given before the thumbs had their own buttons: good content.
  good = good || (given || []).includes("\u{1F44D}");
  return `<div class="side-react-row">${(given || []).filter((one) => named.has(one)).map((one) => `<button type="button"
      class="side-react-chip" data-react="${escapeHtml(one)}" aria-pressed="true" title="${escapeHtml(named.get(one))}">${one}</button>`).join("")}
    <span class="side-react-tools"><button type="button" class="side-react-add" aria-label="${escapeHtml("React")}"
      title="${escapeHtml("React")}">${SIDE_REACT_FACE}</button><button type="button" class="side-good"
      aria-pressed="${good && !bad ? "true" : "false"}" title="${escapeHtml("Good content")}"
      aria-label="${escapeHtml("Good content")}">${SIDE_GOOD_MARK}</button><button type="button" class="side-bad"
      aria-pressed="${bad ? "true" : "false"}" title="${escapeHtml("Bad content")}" aria-label="${escapeHtml("Bad content")}">${SIDE_BAD_MARK}</button></span></div>`;
}
const SIDE_REACTIONS_SHOWN = false;
function sideReactDraw(line, given, bad = line._bad, good = line._good) {
  if (!SIDE_REACTIONS_SHOWN) { line.querySelector(":scope > .side-react-row")?.remove(); return; }
  line._reactions = [...(given || [])];
  line._bad = Boolean(bad);
  line._good = Boolean(good) && !line._bad;
  const row = line.querySelector(":scope > .side-react-row");
  if (row) row.outerHTML = sideReactHtml(line._reactions, line._bad, line._good);
  else line.insertAdjacentHTML("beforeend", sideReactHtml(line._reactions, line._bad, line._good));
}
function sideReactPick(button) {
  document.querySelector(".side-react-pick")?.remove();
  const line = button.closest(".side-msg");
  if (!line) return;
  const pick = document.createElement("div");
  pick.className = "side-react-pick";
  pick.innerHTML = SIDE_REACTIONS.map(([one, what]) => `<button type="button" data-pick="${escapeHtml(one)}"
    title="${escapeHtml(what)}" aria-label="${escapeHtml(what)}">${one}</button>`).join("");
  button.closest(".side-react-row").appendChild(pick);
  pick.addEventListener("click", (event) => {
    const chosen = event.target.closest("[data-pick]");
    if (!chosen) return;
    event.stopPropagation();
    pick.remove();
    sideReact(line, chosen.dataset.pick, !(line._reactions || []).includes(chosen.dataset.pick));
  });
}
/* BAD CONTENT, A PRESS (the user, 2026-11-17: "要在emoji旁边加一个快速的bad content"): learned from, as the emoji are. */
async function sideBad(line, on) {
  sideReactDraw(line, line._reactions || [], on, on ? false : line._good);
  try {
    await api.post("/api/side/react", { id: line.dataset.id || line.dataset.message || "", note: line.dataset.note || "",
      bad: true, on });
  } catch (_err) { /* shown; kept the next time */ }
}
/* GOOD CONTENT, A PRESS (2026-11-20): the thumb up - the thumb down taken off, as the desktop keeps them. */
async function sideGood(line, on) {
  sideReactDraw(line, (line._reactions || []).filter((one) => one !== "\u{1F44D}"), on ? false : line._bad, on);
  try {
    await api.post("/api/side/react", { id: line.dataset.id || line.dataset.message || "", note: line.dataset.note || "",
      good: true, on });
    if (!on && (line._reactions || []).length !== (line._reactions || []).filter((one) => one !== "\u{1F44D}").length) {
      await api.post("/api/side/react", { id: line.dataset.id || line.dataset.message || "", note: line.dataset.note || "",
        emoji: "\u{1F44D}", on: false });
    }
  } catch (_err) { /* shown; kept the next time */ }
}
async function sideReact(line, emoji, on) {
  const now = (line._reactions || []).filter((one) => one !== emoji);
  sideReactDraw(line, on ? [...now, emoji] : now);
  try {
    await api.post("/api/side/react", { id: line.dataset.id || line.dataset.message || "", note: line.dataset.note || "",
      emoji, on });
  } catch (_err) { /* shown; kept the next time */ }
}

/* SUMMARISED, AS CLAUDE'S CLI SAYS IT (the user, 2026-11-17: "总结这个用claude cli 一样的显示，不作为一个notification提醒用户，
   只是能看到"): a quiet line where what was summarised ends, the summary under it a press away. */
function sideCompacted(one) {
  if (!SIDE_LOG || SIDE_LOG.querySelector(`[data-compacted="${CSS.escape(String(one.id))}"]`)) return;
  const meta = one.metadata || {};
  const line = document.createElement("div");
  line.className = "side-compacted";
  line.dataset.compacted = String(one.id);
  if (sideLineView === "notes") line.dataset.view = "notes";
  line.innerHTML = `<button type="button" class="side-compacted-head" aria-expanded="false">
      <span>${escapeHtml("Earlier conversation summarized")}</span></button>
    <div class="side-compacted-body chat-message" hidden>${escapeHtml(String(meta.summary || ""))}</div>`;
  const head = line.querySelector(".side-compacted-head");
  head.onclick = () => {
    const body = line.querySelector(".side-compacted-body");
    body.hidden = !body.hidden;
    head.setAttribute("aria-expanded", String(!body.hidden));
  };
  sideInsert(line, meta.at || one.created_at);
}
function sideAppLine(one) {
  if (!SIDE_LOG || SIDE_LOG.querySelector(`[data-app-line="${CSS.escape(String(one.id))}"]`)) return;
  const line = document.createElement("div");
  line.className = "side-app-line chat-message";
  line.dataset.appLine = String(one.id);
  line.dataset.id = String(one.id);
  line.textContent = String(one.content || "");
  sideInsert(line, one.created_at);
}
async function sideCompactedNow() {
  let said;
  try { said = await api.get("/api/side/conversation"); } catch (_err) { return; }
  (said.messages || []).filter((one) => (one.metadata || {}).origin === "compacted").forEach(sideCompacted);
}

/* A notification told before, as the agent said it then - in its place by when; its live card, if it still waits,
   takes its place (renderNotes). */
function sidePastNote(one) {
  const meta = one.metadata || {};
  if (!SIDE_LOG || !meta.notification_id) return;
  if (sideInLogs(".side-note").some((node) => node.dataset.note === meta.notification_id)) return;
  const ink = { "Summaries": "summaries", "Overview": "summaries", "Report": "summaries", "Recommended content": "recommendations", "Heads up": "headsup", "Needs you": "needs" }[meta.category]
    || "notifications";
  // KEPT BEFORE ITS PARTS WERE (2026-11-16: "recommendation content怎么都变成untitled了"): its words as they were said
  // then - the message itself, its first line (for the model) left out.
  const bare = !(meta.title || meta.words || meta.said);
  const spoken = bare ? String(one.content || "").replace(/^\(Sent to the user as a notification:[^)]*\)\s*/, "").trim() : "";
  const line = document.createElement("div");
  line.className = `side-msg agent side-note answered ink-${ink}`;
  line.dataset.note = meta.notification_id;
  line.dataset.who = "agent";
  line.dataset.id = one.id;
  line.dataset.time = notesAt(one.created_at);   // under it, as every other message's
  line.innerHTML = notesCard({ id: meta.notification_id, at: one.created_at, why: meta.why || "",
    title: meta.title || "", detail: meta.words || "", url: meta.url || "", said: meta.said || spoken,
    rules: meta.rules || [], reactions: meta.reactions || [], bad: Boolean(meta.bad_content),
    // ITS QUICK REPLIES STAY UNTIL IT IS ANSWERED (the user, 2026-11-23: "所有reminder, recommendation都有快速回复按钮"):
    // answered = a reply in its own thread (routes.py chat_reply_only keeps "thread" on the message).
    good: Boolean(meta.good_content), answered: Boolean(meta.thread),
    // answered on another card, or asked again in a newer one (2026-11-24): said so, no buttons (sideAnsweredElsewhere)
    answered_elsewhere: meta.answered_elsewhere || null, folded_under: meta.folded_under || null, ended: meta.ended || null,
    report: Array.isArray(meta.report_groups) ? meta.report_groups : null,
    delivered: meta.delivered && typeof meta.delivered === "object" ? meta.delivered : null,
    // The daily report's issue and this card's follow-ups (agent/notify_model/).
    daily_report: meta.daily_report && typeof meta.daily_report === "object" ? meta.daily_report : null,
    structured: meta.structured && typeof meta.structured === "object" ? meta.structured : null,
    // What it is about, as it was told (agent/notify_model/context.py): its head line and More details.
    context: meta.context && typeof meta.context === "object" ? meta.context : null,
    // Its own answers, as the waiting list's card has them (app.ask_from_work, the notification model's asks).
    // A work's question told before it had answers of its own (2026-11-24: "还是之前的quick response button呀"): none -
    // the box takes the answer, never "Got it".
    quick: Array.isArray(meta.quick) ? meta.quick : meta.work_question ? [] : undefined,
    follow_ups: Array.isArray(meta.follow_ups) ? meta.follow_ups : [] },
    meta.category || "");
  sideFoldHead(line, { id: meta.notification_id, title: meta.title || "", said: meta.said || spoken, detail: meta.words || "",
                       structured: meta.structured && typeof meta.structured === "object" ? meta.structured : null });
  // Told before, it may be kept all the same (agent/collection.py; the user, 2026-11-22: "每个message都可以add to collection").
  sideCollectAdd(line, { id: meta.notification_id, title: meta.title || "", detail: meta.said || meta.words || spoken,
    url: meta.url || "" });
  line._reactions = [...(meta.reactions || [])];
  line._bad = Boolean(meta.bad_content);
  line._good = Boolean(meta.good_content);
  sideInsert(line, one.created_at);
  // ITS THREAD AS IT WAS (sideThreadRestore): what was said about it, and about each thing of it.
  if (meta.thread) sideThreadRestore(line, String(meta.thread));
  return line;
}

/* SENT WHILE WHAT IS ABOVE IT IS NOT ANSWERED YET, IT WAITS ITS TURN (agent/chat_queue.py; the user, 2026-12-11:
   "类似claude cli的queue机制，先回上面的"): over the box, marked so, with a x that takes it back - and into the chat when it is
   taken up: with what it goes with, or after the answer above it. The box is never held meanwhile. */
function sideChatBusy() {
  return sideChat.sending > 0 || sideChat.queue.size > 0
    || [...sideChat.turns.values()].some((line) => line && line.isConnected && !sideInThread(line)
      && line.dataset.view !== "notes");
}
function sideQueueDraw() {
  const box = $("#side-queue");
  if (!box) return;
  box.hidden = !sideChat.queue.size;
  const mark = sideWords("Queued"), off = sideWords("Take it back");
  // SENT, DIMMED TILL ITS TURN COMES (the user, 2026-12-11: "像claude cli一样，是显示发出去了，只是在queue(比如暗色)。 然后queue
  // 的可以叉掉"): each as its line in the chat will be, its words whole, and its x.
  box.innerHTML = [...sideChat.queue.values()].map((one) => {
    const files = (one.files || []).map((file) => file.name || "").filter(Boolean).join(", ");
    return `<div class="side-queue-one" data-key="${escapeHtml(one.key)}">
    <button type="button" class="side-queue-off" title="${escapeHtml(off)}" aria-label="${escapeHtml(off)}">×</button>
    ${one.about ? `<div class="side-queue-about">${escapeHtml(one.about.title || "")}</div>` : ""}
    <div class="side-queue-words chat-message">${escapeHtml(one.text.trim())}</div>
    ${files ? `<div class="side-queue-files">${escapeHtml(files)}</div>` : ""}
    <div class="side-queue-mark">${escapeHtml(mark)}</div></div>`;
  }).join("");
}
/* Those waiting as the page is drawn again (GET /api/side/conversation "queue"). */
function sideQueueRead(rows) {
  rows.forEach((one) => {
    const key = one.key || one.turn;
    if (sideChat.queue.has(key)) return;
    sideChat.queue.set(key, { key, turn: one.turn, id: one.id, text: String(one.text || ""), at: one.at, files: one.files || [],
      about: one.about && Object.keys(one.about).length ? one.about : null });
  });
  sideQueueDraw();
}
async function sideQueueBack(key) {
  const one = sideChat.queue.get(key);
  if (!one) return;
  let said = null;
  try { said = await api.post("/api/chat/stop", { key, turn: one.turn || "" }); }
  catch (err) { said = { stopped: false, why: err.message }; }
  if (!said || !said.stopped) {
    if (sideChat.queue.has(key)) toast(`${sideWords("It could not be stopped")}: ${(said && said.why) || ""}`, "error");
    return;
  }
  one.stopped = true;
  sideTakenBack(said.keys || [key]);
}
/* Taken back, as if never said: each of these messages' line, or its place over the box. */
function sideTakenBack(keys) {
  keys.forEach((key) => {
    const one = sideChat.byKey.get(key);
    if (one && one.mine) one.mine.remove();
    if (one) one.stopped = true;
    sideChat.byKey.delete(key);
    sideChat.queue.delete(key);
  });
  sideQueueDraw();
}
document.addEventListener("click", (event) => {
  const button = event.target.closest && event.target.closest(".side-queue-off");
  const row = button && button.closest(".side-queue-one");
  if (row) { event.preventDefault(); button.disabled = true; sideQueueBack(row.dataset.key).finally(() => { button.disabled = false; }); }
});
/* Its line in the chat, with what went with it. The latest SIDE_KEYS_MOST known by their keys. */
const SIDE_KEYS_MOST = 40;
function sideSentLine(one) {
  one.mine = sideSay("you", one.text || " ");
  if (one.at) one.mine.dataset.time = notesAt(one.at);
  if (one.about) sideAboutLabel(one.mine, one.about);
  sideFilesShown(one.mine, one.files);
  if (one.picture) sideShot(one.mine, one.picture);
  sideChat.byKey.set(one.key, one);
  if (sideChat.byKey.size > SIDE_KEYS_MOST) sideChat.byKey.delete(sideChat.byKey.keys().next().value);
  return one.mine;
}
/* Under it, the line that thinks. */
function sideSentThinks(one, since) {
  one.line = sideSay("agent", "Thinking…", "working");
  // ITS X (sideStopMark): known by a key of its own till its turn is known.
  one.line.dataset.stopKey = one.key;
  one.line._mine = one.mine;
  sideThinking(one.line, since);
  return one.line;
}
/* TAKEN UP: these out of those waiting and into the chat, in their order - the last with the line that thinks. */
function sideQueueOut(ones, since) {
  const last = ones[ones.length - 1];
  sideLineView = "chat";
  try {
    ones.forEach((one) => { sideChat.queue.delete(one.key); sideSentLine(one); });
    if (since !== null) sideSentThinks(last, since);
  } finally { sideLineView = ""; }
  sideQueueDraw();
  return last.line;
}

async function sideSend(text) {
  const files = sideFilesSent();
  // WHAT THE SMALL SCREEN HOLDS, DRAWN ON, goes with it (side-board.js) - not with a reply to one that waits.
  let board = { ids: [], shown: [], words: "" };
  if (!sideChat.replyTo && typeof sideBoardForMessage === "function") {
    try { board = await sideBoardForMessage(); } catch (err) { toast(err.message, "error"); }
  }
  files.ids.push(...board.ids);
  files.shown.push(...board.shown);
  if (board.words) text = text ? `${text}

${board.words}` : board.words;
  if (!text && !files.ids.length) return;
  // A REPLY TO ONE THAT WAITS (its Reply pressed): said in the chat, and given to it - as its own box gave it.
  if (sideChat.replyTo && text) {
    const { id, action } = sideChat.replyTo;
    sideReplyTo("");
    sideChat.used = true;
    sideSay("you", text);
    notesAnswer(id, action, { text });
    return;
  }
  sideChat.used = true;
  // WHAT THE USER MARKED ON THE PICTURE goes with what they say (side-visual.js) - shown with it, so what
  // the agent is told is what they see; the marks then cleared.
  const marked = typeof sideMarksSaid === "function" ? sideMarksSaid() : "";
  if (marked) {
    text = text ? `${text}\n\n${marked}` : marked;
    sideMarksClear();
  }
  // ABOUT A CARD (Chat about this): sent with it, shown over the message, the reference let go.
  const about = sideChat.about;
  if (about) sideChatAbout(null);
  const stopKey = `stop_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 10)}`;
  const inNotes = (sideLineView || SIDE_VIEW) === "notes";
  const one = { key: stopKey, turn: "", id: "", text: text || " ", at: new Date().toISOString(), files: files.shown, about };
  let mine = null, waiting = null;
  if (!inNotes && sideChatBusy()) {                       // what is above it first
    sideChat.queue.set(stopKey, one);
    sideChat.byKey.set(stopKey, one);
    sideQueueDraw();
    sideToEnd();
  } else {
    mine = sideSentLine(one);                             // why no picture went said at once ("sent_picture")
    waiting = sideSentThinks(one);
  }
  sideChat.sending += 1;
  try {
    // From the side panel: the window in front and its picture go with it; Quick or Slow as chosen; the full
    // agent may add a picture (agent/two_speed.py VISUAL_NOTE).
    // SAID IN THE VIEW SHOWN (the user, 2026-11-30: "当前焦点是哪个就在那里聊").
    const said = await api.post("/api/chat/turn", { message: text,
      conversation_id: (inNotes ? sideChat.notesId : sideChat.id) || null,
      panel: "side", attachments: files.ids, stop_key: stopKey, ...(about ? { about } : {}) });
    if (said.conversation_id && !inNotes) sideChat.id = said.conversation_id;
    // TAKEN BACK MEANWHILE (its X): nothing of it shown.
    if (said.stopped || one.stopped || (waiting && waiting.dataset.stopped)) {
      if (waiting) waiting.remove();
      sideTakenBack([stopKey]);
      return;
    }
    if (said.picture && (said.picture.url || said.picture.how || said.picture.withheld)) one.picture = said.picture;
    one.turn = said.turn || "";
    if (sideChat.queue.has(stopKey)) {
      if (said.queued) {                                  // it waits: its turn says when it is taken up (sideQueueTurn)
        sideTurn(said.turn);
        if (typeof EventSource === "undefined") sideAskAgain(said.turn);
        return;
      }
      sideQueueOut([one]);                                // nothing above it any more: answered at once
    }
    mine = one.mine; waiting = one.line;
    if (said.merged) { waiting.remove(); return; }        // what was sent after it goes with it: answered there, as one
    sideShot(mine, said.picture || {});
    // THE QUICK VOICE ANSWERED ALONE, NEVER LOOKING (the user, 2026-11-26: "这里应该没有读图？没有的画图片不应该继续显示在
    // 记录里"): the picture shown as it was taken ("sent_picture") taken off - and not put back by one told late.
    if (said.picture_dropped) sideShotDropped(mine);
    if (said.answer) {
      sideWrite(waiting, said.answer, "quick");
      waiting.dataset.message = said.message_id || "";
      if (!said.turn) sideTook(waiting, said.took_seconds);
    }
    if (said.turn) {
      // ONE ANSWER (the user, 2026-11-22: "快慢两个同时开始"): the full agent's, on the line that is thinking.
      const full = said.answer ? sideSay("agent", "Looking into it…", "working") : waiting;
      if (said.answer) full.dataset.afterQuick = "1";
      full.dataset.turn = said.turn;
      if (!said.answer) full._mine = mine;               // after a quick answer: only its own line goes
      sideStopMark(full);
      sideChat.turns.set(said.turn, full);
      sideChat.own.add(said.turn);
      sideChat.mine = sideChat.mine || new Map();   // the user's own line, for a picture the full agent looks at later
      sideChat.mine.set(said.turn, mine);
      sideTurn(said.turn);                         // done already, it may be
      if (typeof EventSource === "undefined") sideAskAgain(said.turn);
    } else if (!said.answer) {
      waiting.remove();
    }
  } catch (err) {
    if (sideChat.queue.has(stopKey)) sideQueueOut([one]);
    sideWrite(one.line, err.message, "failed");
  } finally {
    sideChat.sending -= 1;
    if (sideChat.sending) return;
    // Turns of this chat told while it was being sent: each looked at now, unless it was this one.
    const later = [...sideChat.later];
    sideChat.later.clear();
    later.filter((one) => !sideChat.own.has(one)).forEach((one) => sideTurn(one));
  }
}

/* WHILE NOTHING IS SHOWN, IT IS THINKING - AND FOR HOW LONG (the user, 2026-11-22: "快慢两个同时开始"): the seconds
   since the message was sent, on its line, until words come in its place. */
/* A TOOL AS THE THINKING LINE SAYS IT: what it does, and what about ("Looking for a file: SOP"). */
const SIDE_STEP_WORDS = {
  find_user_files: "Looking for a file", find_files: "Looking for files", read_file: "Reading", list_workspace:
  "Looking through the workspace", look_at_screen: "Looking at the screen", search_conversations: "Searching past chats",
  search_work: "Searching your work", web_search: "Searching the web", web_fetch: "Reading a page", fetch_page:
  "Reading a page", memory_read: "Reading its notes", memory_write: "Writing its notes", schedule_task:
  "Setting a reminder", run_command: "Running a command", read_video: "Watching a video", assign_work: "Handing over work",
  search_messages: "Searching messages", extension_link: "Finding the extension's link",
  // NOT ITS TOOL'S NAME (the user, 2026-11-27: the line said "waiting for user", read as the chat waiting for them).
  waiting_for_user: "Checking what waits for you", search_context: "Searching what it saw",
};
function sideStepWords(step) {
  const tool = String((step && step.tool) || "");
  const said = sideWords(SIDE_STEP_WORDS[tool] || tool.replace(/^mcp__[^_]+__/, "").replace(/_/g, " "));
  const about = String((step && step.about) || "").trim();
  return about ? `${said}: ${about.length > 40 ? `${about.slice(0, 39)}…` : about}` : said;
}
function sideThinking(line, since = Date.now()) {
  if (!line) return;
  const at = Number(since) || Date.now();
  let every = null;
  const say = () => {
    if (!line.isConnected || !line.classList.contains("working")) { clearInterval(every); return; }
    const doing = line.dataset.doing ? ` · ${line.dataset.doing}` : "";
    let words = line.querySelector(":scope > .side-thinking-words");
    if (!words) {
      line.textContent = "";
      words = document.createElement("span");
      words.className = "side-thinking-words";
      line.appendChild(words);
    }
    words.textContent = `${sideWords("Thinking…")} ${Math.max(0, Math.floor((Date.now() - at) / 1000))}s${doing}`;
    sideStopMark(line);
  };
  every = setInterval(say, 1000);
  say();
}

/* ITS X WHILE IT THINKS (POST /api/chat/stop - agent/two_speed.py `stop`; the user, 2026-11-29: "每次模型在think的时候，
   你都可以有一个按钮（比如叉叉），可以停止模型的思考（等于没说话）"): on the line that thinks, once it is known by its key
   or its turn. Pressed: the message taken back - its line and the user's gone from the chat, as if never said; where it
   has already done something, it goes on and says why. */
function sideStopMark(line) {
  if (!line || !(line.dataset.stopKey || line.dataset.turn) || line.querySelector(":scope > .side-stop")) return;
  const label = sideWords("Stop - as if not said");
  line.insertAdjacentHTML("beforeend", `<button type="button" class="side-stop" title="${escapeHtml(label)}"
    aria-label="${escapeHtml(label)}"><svg viewBox="0 0 10 10" aria-hidden="true"><path d="M2.5 2.5l5 5M7.5 2.5l-5 5"/></svg></button>`);
}
async function sideStopPressed(line) {
  const button = line.querySelector(":scope > .side-stop");
  if (button) button.disabled = true;
  let said = null;
  try { said = await api.post("/api/chat/stop", { key: line.dataset.stopKey || "", turn: line.dataset.turn || "" }); }
  catch (err) { said = { stopped: false, why: err.message }; }
  if (!said || !said.stopped) {
    if (button) button.remove();
    if (typeof toast === "function") toast(`${sideWords("It could not be stopped")}: ${(said && said.why) || ""}`, "error");
    return;
  }
  line.dataset.stopped = "1";
  if (line.dataset.turn) { sideChat.turns.delete(line.dataset.turn); sideChat.own.delete(line.dataset.turn); }
  sideTakenBack(said.keys || []);                  // several answered together: each of them
  const mine = line._mine;
  if (mine && mine.isConnected) mine.remove();
  line.remove();
}
document.addEventListener("click", (event) => {
  const button = event.target.closest && event.target.closest(".side-stop");
  const line = button && button.closest(".side-msg");
  if (line) { event.preventDefault(); sideStopPressed(line); }
});

/* EVERY ANSWER WITH THE TIME IT TOOK (the user, 2026-11-22: "每个回答都显示总用时"): from the message sent to the answer
   whole, a small grey line under it - after what it did. */
function sideTook(line, seconds) {
  if (!line || seconds === undefined || seconds === null || seconds === "") return;
  const n = Math.max(0, Number(seconds) || 0);
  const took = document.createElement("div");
  took.className = "side-did side-took";
  took.textContent = `Took ${n < 10 ? n.toFixed(1) : String(Math.round(n))} s`;
  let after = line;
  while (after.nextElementSibling && after.nextElementSibling.classList.contains("side-did")) {
    after = after.nextElementSibling;
  }
  after.after(took);
}

/* ONE THAT WAITED, ITS TURN MOVED: still waiting - nothing; taken up - it and those taken up with it into the chat, in the
   order they were sent, the line that thinks under the last. Gone into a later one: that one's line thinks for both. */
function sideQueueTurn(held, state) {
  if (state.state === "running" && state.queued) return null;
  if (state.state === "cancelled") { sideTakenBack([held.key]); return null; }
  if (state.picture_dropped) held.picture = null;
  if (state.state === "merged" || state.state === "unknown") { sideQueueOut([held], null); return null; }
  const together = (state.keys || []).map((key) => sideChat.queue.get(key)).filter(Boolean);
  if (!together.includes(held)) together.push(held);
  const line = sideQueueOut(together, state.started ? state.started * 1000 : Date.now());
  line.dataset.turn = held.turn;
  sideStopMark(line);
  sideChat.own.add(held.turn);
  sideChat.turns.set(held.turn, line);
  sideChat.mine = sideChat.mine || new Map();
  sideChat.mine.set(held.turn, held.mine);
  return line;
}

/* A full turn told to have moved: how it stands, read once. */
async function sideTurn(turn) {
  let line = sideChat.turns.get(turn);
  let state;
  const waits = () => [...sideChat.queue.values()].find((one) => one.turn === turn);
  if (!line && waits()) {
    try { state = await api.get(`/api/chat/turn?id=${encodeURIComponent(turn)}`); } catch (_err) { return; }
    const held = waits();
    if (!held) return;                             // taken up meanwhile
    line = sideQueueTurn(held, state);
    if (!line) return;
  }
  if (!line) {
    if (sideChat.own.has(turn)) return;            // this page's own, drawn already
    // Told while a message is being sent: its own, it may be - looked at once the send is answered (sideSend).
    if (sideChat.sending) { sideChat.later.add(turn); return; }
    // ONE THIS PAGE DID NOT START - a message left unanswered when the app closed, answered now (agent/two_speed.py
    // resume_unanswered): its answer drawn at the end of this chat, when it is this chat's.
    sideChat.foreign = sideChat.foreign || new Set();
    if (sideChat.foreign.has(turn)) return;
    try { state = await api.get(`/api/chat/turn?id=${encodeURIComponent(turn)}`); } catch (_err) { return; }
    if (!state || !state.conversation_id
        || (state.conversation_id !== sideChat.id && state.conversation_id !== sideChat.notesId)
        || ["unknown", "cancelled", "merged"].includes(state.state)) return;
    sideChat.foreign.add(turn);
    sideLineView = state.conversation_id === sideChat.notesId ? "notes" : "chat";
    try { line = sideSay("agent", "Looking into it…", "working"); } finally { sideLineView = ""; }
    if (state.state === "running") sideThinking(line, state.started ? state.started * 1000 : Date.now());
    sideChat.turns.set(turn, line);
  }
  if (!state) {
    try { state = await api.get(`/api/chat/turn?id=${encodeURIComponent(turn)}`); } catch (_err) { return; }
  }
  if (!sideChat.turns.has(turn)) return;
  // THE SCREEN, ONCE THE FULL AGENT LOOKED AT IT (agent/two_speed.py look_at_screen; the user, 2026-11-20: "agent如果看了，
  // 我的input会显示有截图给他，没看就不显示"): shown with the user's line then, once.
  const mine = sideChat.mine && sideChat.mine.get(turn);
  if (state.picture && mine && !mine.querySelector(".side-shot")) sideShot(mine, state.picture);
  // SHOWN AT ONCE, TAKEN OFF IF UNUSED (the user, 2026-11-23: "你每次先发出的时候带着screenshot(显示在你的屏幕上), 如果agent没用
  // 就在历史记录里删掉这个图片"): the turn done and the picture never looked at - off the line (and out of the history).
  if (state.picture_dropped && mine) sideShotDropped(mine);
  // WHAT IT IS DOING, ON ITS THINKING LINE (sideThinking; the user, 2026-11-23: "chat里的这个thinking, 能给更多的信息吗").
  if (state.state === "running" && Array.isArray(state.steps) && state.steps.length) {
    line.dataset.doing = sideStepWords(state.steps[state.steps.length - 1]);
  }
  if (state.state === "running") {
    // ITS FIRST WORDS ONCE THEY MAKE SENSE (2026-11-18: a reply shown as its first letter alone, "I", under its
    // buttons): "Looking into it…" until a few words have come, then the reply as it is written.
    const coming = sideComing(state.text || "");
    if (coming.trim().length >= SIDE_COMING_LEAST || /[.!?。！？\n]/.test(coming)) {
      sideWrite(line, coming, "", false);
      // STILL THINKING UNDER ITS FIRST WORDS (the user, 2026-12-09: "你现在操控完屏幕，还在思考的时候，chat上没有显示"):
      // its words in place of "Thinking…" stopped the count - it went on, and nothing said so.
      sideThinkingTail(line, state.started ? state.started * 1000 : Date.now());
      if (!sideInThread(line)) sideToEnd();
    }
    sideRunningToEnd(line);
    return;
  }
  sideChat.turns.delete(turn);
  if (state.state === "done" && state.error) sideWrite(line, state.error, "failed");
  else if (state.state === "done" && state.answer) {
    sideAnswerInItsPlace(line);
    sideWrite(line, state.answer);
    line.dataset.message = state.message_id || "";
    if (line.dataset.afterQuick) sideFold(line, state);
    sideDid(line, state);
    sideNoted(state.message_id, state.noted || []);
    if (!line.dataset.afterQuick) sideTook(line, state.took_seconds);
  } else if (sideInThread(line) && line.isConnected) {
    // NOTHING TO ADD, IN A THREAD: a mark that it was taken - not gone as if never sent (the user, 2026-11-23: two
    // "ok"s with no sign either was heard).
    line.className = "side-msg agent side-thread-msg side-taken";
    line.textContent = "✓";
  } else line.remove();                            // nothing to add, or taken up with the next message
  if (!sideInThread(line)) sideToEnd();
}
/* STILL THINKING, SAID UNDER ITS WORDS: "Thinking… 42s · what it does" - the same count as before its words came
   (sideThinking), gone with the line's words once its answer is whole (sideWrite writes it anew). */
function sideThinkingTail(line, since) {
  if (!line || !line.isConnected) return;
  if (!line._thinkingSince) line._thinkingSince = Number(since) || Date.now();
  let tail = line.querySelector(":scope > .side-thinking-tail");
  if (!tail) {
    tail = document.createElement("div");
    tail.className = "side-thinking-tail side-thinking-words";
    line.appendChild(tail);
  }
  const say = () => {
    if (!tail.isConnected) { clearInterval(line._thinkingEvery); line._thinkingEvery = null; return false; }
    const doing = line.dataset.doing ? ` · ${line.dataset.doing}` : "";
    tail.textContent = `${sideWords("Thinking…")} ${Math.max(0, Math.floor((Date.now() - line._thinkingSince) / 1000))}s${doing}`;
    return true;
  };
  clearInterval(line._thinkingEvery);
  if (say()) line._thinkingEvery = setInterval(say, 1000);
}
/* STILL THINKING, AT THE END (the user, 2026-12-09: "你现在操控完屏幕，还在思考的时候，chat上没有显示"): a line still at work
   with something come under it since - the screen's steps, a notification - taken to the end, where the user is
   looking, as its answer would be once whole (sideAnswerInItsPlace). Lines in a card's thread stay. */
function sideRunningToEnd(line) {
  if (!line || !line.isConnected || sideInThread(line)) return;
  const next = line.nextElementSibling;
  if (!next || next.classList.contains("side-did")) return;
  const atEnd = typeof sideNearEnd === "function" ? sideNearEnd() : true;
  sideAnswerInItsPlace(line);
  if (atEnd) sideToEnd();
}
/* THE ANSWER WHERE IT CAME, NOT WHERE IT WAS AWAITED (the user, 2026-12-03: "这个为什么是在我的screen operation 的那个红框
   之前的"): its thinking line was put under the user's message when it was sent; what came while it thought - the
   screen's steps, a notification - went under that line, and the answer written into it stood above them, with the
   time it was asked. With anything under it, it goes to the end, at the time it came - as the chat is drawn again. */
function sideAnswerInItsPlace(line) {
  if (!line || !SIDE_LOG || line.parentNode !== SIDE_LOG || sideInThread(line) || !line.nextElementSibling) return;
  const now = new Date().toISOString();
  line.dataset.time = notesAt(now);
  sideInsert(line, now);
}

/* AN ANSWER IN A CARD'S OWN THREAD (or a report thing's): the view stays where the user is (the user, 2026-11-23:
   "我回复之后他为什么会自动刷新到chat最底下（应该保持view)"). */
function sideInThread(line) {
  return Boolean(line && line.closest && line.closest(".side-thread, .side-report-thread"));
}

/* THE FULL AGENT'S ANSWER UNDER A QUICK ONE, AS IN THE BUBBLE: under its line - "More detail" or "A correction",
   and "Questions to answer" when it asks - open (what it tells, a notification among it, is not hidden), folded
   by a press on its line. */
function sideFold(line, state) {
  const body = document.createElement("div");
  body.className = "side-fold-body";
  while (line.firstChild) body.appendChild(line.firstChild);
  const head = document.createElement("button");
  head.type = "button";
  head.className = "side-fold-head";
  // Its words each their own, so that each is translated (i18n.js reads whole words, not a line made of them).
  // (the user, 2026-11-17: "More detail ... 应该写成full model response (或者其它表达)" - "或者改成answer from deeper look")
  const title = state.kind === "correction" ? "A correction" : "Answer from a deeper look";
  head.innerHTML = `<span class="side-fold-mark">▾</span> <span>${escapeHtml(title)}</span>`
    + (state.asks ? ` · <span>${escapeHtml("Questions to answer")}</span>` : "");
  head.setAttribute("aria-expanded", "true");
  head.onclick = () => {
    body.hidden = !body.hidden;
    head.setAttribute("aria-expanded", String(!body.hidden));
    head.querySelector(".side-fold-mark").textContent = body.hidden ? "▸" : "▾";
  };
  line.append(head, body);
}

/* WHAT IT DID, a small grey line each under its answer (the bubble's `_write_said`). */
function sideDid(line, state) {
  const did = state.did || {};
  const said = [...(state.actions || []).map(String)];
  if (did.remembered) said.push("Remembered");
  if (did.quiet) said.push("Blocker added");
  if (did.rules === 1) said.push("1 rule changed");
  else if (did.rules) said.push("{0} rules changed".replace("{0}", String(did.rules)));
  let after = line;
  said.forEach((words) => {
    const one = document.createElement("div");
    one.className = "side-did";
    one.textContent = words;
    after.after(one);
    after = one;
  });
}

/* WHAT THE USER SAID, WRITTEN WHERE IT BELONGS (agent/chat_writes.py; the user, 2026-11-22: the reply shows "updated
   work.md"): a small grey line each under that answer - after what it did, each once - written in the display language
   by the server. Told after the answer (it is looked at in the background), and kept with it for when it is drawn again. */
function sideNoted(message, lines) {
  if (!SIDE_LOG || !message || !(lines || []).length) return;
  const line = SIDE_LOG.querySelector(`[data-message="${CSS.escape(String(message))}"]`);
  if (!line) return;
  let after = line;
  while (after.nextElementSibling && after.nextElementSibling.classList.contains("side-did")
         && !after.nextElementSibling.classList.contains("side-took")) {
    after = after.nextElementSibling;
  }
  const drawn = new Set();
  for (let at = line.nextElementSibling; at && at.classList.contains("side-did"); at = at.nextElementSibling) {
    if (at.dataset.noted) drawn.add(at.dataset.noted);
  }
  lines.map(String).filter((words) => words && !drawn.has(words)).forEach((words) => {
    const one = document.createElement("div");
    one.className = "side-did side-noted";
    one.dataset.noted = words;
    one.textContent = words;
    after.after(one);
    after = one;
  });
}

/* No line to be told down (a browser without it): asked each second instead, until it is done. */
function sideAskAgain(turn) {
  const again = setInterval(async () => {
    await sideTurn(turn);
    if (!sideChat.turns.has(turn)) clearInterval(again);
  }, 1000);
}

/* What the panel is told as it happens (api/side_events.py): "notes", the list again; "turn", a chat turn.
   The browser keeps the line up by itself, and says the last it had when it comes back. */
const NOTES_LOOK_MS = 60000;
function notesListen() {
  if (typeof EventSource === "undefined") return null;
  const line = new EventSource("/api/side/stream");
  // A notification moves the calendar too (a reminder told): its tab read again while open (sideCalendarAgain).
  line.addEventListener("notes", () => { loadNotes(); sideCalendarAgain(); });
  // WHAT WAITS FOR THE USER'S CLICK CHANGED (app.py `_action_requested`, the watch on what is pending): the tab's count.
  line.addEventListener("actions", () => sideActionsLoad());
  // AN ACHIEVEMENT MET (agent/achievements.py; the user, 2026-12-03: "会解锁成就（变亮），并且会弹框"): its popup, once
  // (achievements.js) - and those waiting while the panel was put away, as it is opened.
  line.addEventListener("achievements", () => { if (typeof achievementsPopups === "function") achievementsPopups(); });
  line.addEventListener("panel", () => { if (typeof achievementsPopups === "function") setTimeout(achievementsPopups, 600); });
  // A WORK FROM THE CHAT MOVED (agent/work/chat_work.py): the tab's count, its list if open - and, done or waiting, its
  // word in this chat with a link to its panel.
  line.addEventListener("ongoing", (event) => {
    let said = {};
    try { said = JSON.parse(event.data); } catch (_err) { said = {}; }
    if ($("#side-drawer-ongoing .side-ongoing-list") && sideDrawerNow === "ongoing") sideOngoingList();
    else sideOngoingLoad();
    sideTasksLoad();                               // a task's button: its dot, or gone once it ended
    if (said.said && said.message && (!said.conversation || said.conversation === sideChat.id)
        && !SIDE_LOG.querySelector(`[data-id="${CSS.escape(String(said.message))}"]`)) {
      const told = sideSay("agent", String(said.said));
      if (told) { told.dataset.id = said.message; told._workSaid = String(said.said); sideOngoingLink(told, said.work, said.opens); }
    }
  });
  // AN ANSWER SAID, COUNTING DOWN - OR DONE, OR STOPPED (agent/work/waiting_items.py; the user, 2026-11-24).
  line.addEventListener("held_answer", (event) => {
    let said = {};
    try { said = JSON.parse(event.data); } catch (_err) { said = {}; }
    sideHeldTold(said);
  });
  // A WORK'S QUESTION ANSWERED ON ANOTHER CARD, OR ASKED AGAIN IN A NEWER ONE (app.py `_fold_cards`; 2026-11-24).
  line.addEventListener("card_answered", (event) => {
    let said = {};
    try { said = JSON.parse(event.data); } catch (_err) { said = {}; }
    sideCardsAnswered(said);
  });
  line.addEventListener("compacted", () => sideCompactedNow());
  // THE LANGUAGE CHANGED IN SETTINGS (api/routes.py; the user, 2026-11-19: "中英文切换的setting好像没做"): the panel
  // drawn again in it - its words, and the Play world's (play.js playInLanguage) - the walker kept where it stood.
  // THE WORLD'S WORDS PUT INTO THE LANGUAGE, A BATCH AT A TIME (agent/playworld.py translate_all): shown as they come.
  line.addEventListener("world", () => {
    if (typeof play !== "undefined" && play.on && typeof playLoadWorld === "function") playLoadWorld().then(playDraw);
  });
  line.addEventListener("language", () => {
    try {
      if (typeof play !== "undefined" && play.on) {
        if (typeof playKeepWhere === "function") playKeepWhere();
        sessionStorage.setItem("playOpenAgain", "1");     // opened again once drawn (sideReopenPlay)
      }
    } catch (_err) { /* drawn again all the same */ }
    setTimeout(() => window.location.reload(), 200);
  });
  line.addEventListener("panel", (event) => {
    let said = {};
    try { said = JSON.parse(event.data); } catch (_err) { said = {}; }
    sidePeeking(Boolean(said.peeking));
    // OPENED BY THE USER, AT ITS END (the user, 2026-11-17: "每次打开sidebar, 一开始应该是会放到最下面的") - not when
    // anything else moves it ("不需要自动刷新").
    if (!said.peeking && said.by_user) sideToEndOnceDrawn();
    if (said.peeking) sideLookedAt = 0;          // put away: what comes now waits to be seen
    else if (said.by_user) sideLooked();         // opened by the user: what it shows is seen
    // Its keys pressed while it is pinned: the keys to the chat's box (ui/desktop.py _keys_to_the_side_chat).
    if (said.focus) setTimeout(() => sideKeysHome(), 0);
  });
  // THE SCREEN MARKED UP, SENT FROM THE OVERLAY (ui/annotate.py): its picture with the words, as a message of the user's.
  line.addEventListener("annotated", (event) => {
    let said = {};
    try { said = JSON.parse(event.data); } catch (_err) { said = {}; }
    if (!said.file || !said.file.id) return;
    sideFiles.push(Object.assign({ picture: true }, said.file));
    if (typeof sideFilesDraw === "function") sideFilesDraw();
    sideSend(String(said.text || "").trim() || "Look at what I marked on the screen.");
  });
  // THE INSTRUCTIONS OF WHAT WAS HANDED OVER, HERE AS A PAGE (ui/desktop.py _show_handed_note; the user, 2026-11-22).
  // WHY NO PICTURE WENT, WITH THE LINE AT ONCE (2026-11-25: it came seconds after the line). The picture itself is told
  // only once the agent looked at it (the user, 2026-12-12: "发出时不显示截图，只在 agent 看了以后才补上" - api/routes.py).
  line.addEventListener("sent_picture", (event) => {
    let said = {};
    try { said = JSON.parse(event.data); } catch (_err) { said = {}; }
    const one = sideChat.byKey.get(said.key || "");
    if (one && said.picture) { one.picture = said.picture; if (one.mine) sideShot(one.mine, said.picture); }
  });
  line.addEventListener("handed", (event) => {
    let said = {};
    try { said = JSON.parse(event.data); } catch (_err) { said = {}; }
    // NOT ONE TOLD LONG AGO (the user, 2026-11-25: a drawer came out as the panel was opened - the line, back, told
    // again what it had kept): only one told in the last few seconds opens.
    if (said.at && Date.now() / 1000 - Number(said.at) > 15) return;
    if (said.note) sideHandedPane(said.note);
  });
  // A PART OF THE SCREEN CUT OUT FOR THE SMALL SCREEN (ui/desktop.py _snip_into_the_board): taken in, or why not said.
  line.addEventListener("board", (event) => {
    let said = {};
    try { said = JSON.parse(event.data); } catch (_err) { said = {}; }
    if (said.error) { toast(said.error, "error"); return; }
    if (typeof sideBoardInbox === "function") sideBoardInbox();
  });
  // THE AGENT HAS THE SCREEN (agent/screen_control.py; the user, 2026-11-18: "sidebar边框红色不断闪烁"): the panel's edge
  // flashing red while it does, a line across its top saying how to take it back; each step it says, a message of its
  // own, at once.
  line.addEventListener("control", (event) => {
    let said = {};
    try { said = JSON.parse(event.data); } catch (_err) { said = {}; }
    // HEARD, IN THE LOG (the user, 2026-12-01: the screen taken, no red edge shown): once each time it is taken or given
    // back - not for each count
    if (said.on !== sideControlHeard) {
      const taken = Boolean(said.on) && sideControlHeard !== true;
      sideControlHeard = Boolean(said.on);
      sideTrail(`heard: the agent ${said.on ? "has" : "gave back"} the screen (event ${event.lastEventId || "?"})`);
      if (taken) sideControlClear();
    }
    sideControlling(Boolean(said.on), said.count === undefined ? null : Number(said.count) || 0, said.bar || "");
    if (!said.on) sideAskDraw(null);                  // given back: no question waits
    // EVERY STEP IN ONE FOLDING BLOCK (the user, 2026-11-18: "因为文字很多，所有输出是在一个可以collapse的session里"):
    // open while the agent has the screen, folded when it is given back.
    if (said.said && !(said.id && document.querySelector(`[data-message-id="${CSS.escape(said.id)}"]`))) {
      // THE SCREEN GIVEN BACK, TOLD AFTER ITS BLOCK FOLDED: its last step, not a block of its own (2026-11-29).
      const last = !said.on && sideChat.lastControlRun && sideChat.lastControlRun.isConnected ? sideChat.lastControlRun : null;
      const run = sideChat.controlRun && sideChat.controlRun.isConnected ? sideChat.controlRun
        : last || sideControlRun(said.at || "", true);
      sideChat.controlRun = run;
      sideControlStep(run, String(said.said), said.at || "", said.id || "", String(said.output || ""));
      sideToEnd();
    }
    if (!said.on && sideChat.controlRun) {
      const box = sideChat.controlRun.querySelector("details");
      if (box) box.open = false;
      sideChat.lastControlRun = sideChat.controlRun;
      sideChat.controlRun = null;
      // GIVEN BACK, IT THINKS ON: its line under the steps, where the user looks (sideRunningToEnd) - at once, no
      // other word of it may come for a while.
      sideChat.turns.forEach((running) => sideRunningToEnd(running));
    } else if (said.on && !sideChat.controlRun) sideChat.lastControlRun = null;   // a new time: its own block
  });
  // THE AGENT'S QUESTION WHILE IT HAS THE SCREEN (sideAskDraw): shown in place of the box, or taken off.
  line.addEventListener("control_ask", (event) => {
    let said = {};
    try { said = JSON.parse(event.data); } catch (_err) { said = {}; }
    sideAskDraw(said.asking || null);
  });
  line.addEventListener("turn", (event) => {
    try { sideTurn(JSON.parse(event.data).id); } catch (_err) { /* asked at the next */ }
  });
  // WHAT THE USER SAID, WRITTEN WHERE IT BELONGS AFTER THE ANSWER (agent/chat_writes.py): its lines under that answer.
  line.addEventListener("noted", (event) => {
    try { const said = JSON.parse(event.data); sideNoted(said.message, said.lines || []); } catch (_err) { /* kept */ }
  });
  // Back after the line dropped: whatever turn was waiting, read again - and whether the agent has the screen.
  line.addEventListener("hello", () => {
    sideChat.turns.forEach((_line, turn) => sideTurn(turn));
    [...sideChat.queue.values()].forEach((one) => { if (one.turn) sideTurn(one.turn); });
    sideAskControl();
  });
  return line;
}

/* ONE TIME THE AGENT HAD THE SCREEN, FOLDED (the user, 2026-11-18: "因为文字很多，所有输出是在一个可以collapse的session里"):
   a block in the chat in its place by time - its head what it was for and how many steps, its steps inside, each
   with its time; open while it goes on, folded once done (and when drawn from before). */
function sideWords(words) {
  try { return (window.interfaceLanguage && window.interfaceLanguage.lookUp(words)) || words; } catch (_err) { return words; }
}
/* A MAC'S PERMISSION MISSING, SAID AT THE PANEL'S TOP (the user, 2026-11-21: "要让其它窗口让开，作为一个required
   permission(会提醒user的那种)"; "你现在mac setting没有让我打开权限的地方呀"): what is missing and why, a button to the very
   pane of System Settings (platform_layer/macos_permissions.py) - Accessibility first, which moves the windows out of the
   panel's way. Looked at again whenever the panel comes back (back from System Settings). Nothing off a Mac. */
const SIDE_MAC_PERMISSIONS = {
  accessibility: "Accessibility - needed: the side panel moves the windows it would cover out of its way",
  full_disk: "Full Disk Access - your Desktop, Documents and Downloads folders",
  automation: "Automation: System Events - which application is in front",
  screen: "Screen Recording - pictures of the window in front",
};
/* A PERMISSION MISSING, ON EVERY SYSTEM (the user, 2026-11-21: "Mac 或者windows 缺权限会在sidebar上有一个提示(提供go to
   settings按钮)"): on a Mac its own list (Accessibility always needed: platform_layer/macos_permissions.py); on Windows
   and Linux what the switches turned on need (platform_layer/permissions.py: notifications; an X session) - the first
   missing said at the panel's top, and "Go to Settings" opening the very place in the system's settings. */
const SIDE_OTHER_PERMISSIONS = {
  notifications: "Notifications - turned off for the app in the system's settings, so nothing it tells you shows",
  x11_session: "An X session - Wayland does not let the app see which window is in front",
};
// DISMISSED FOR THIS RUN (the user, 2026-11-21: "按钮统一为"去设置" （或者dismiss, dismiss 之后就不在侧边栏显示)"; "这个会在sidebar
// 消失，但是打开overview显示的通知不会随着dismiss消失（只是单词消失，下次启动又会回来）"): kept in the panel's session store - gone
// from the side panel till the app starts again; the Overview's notice stays; another one missing is still said.
const SIDE_PERM_DISMISSED = "side-permissions-dismissed";
let sidePermDismissedNow = [];                      // where the session store cannot be had
function sidePermDismissed() {
  try { return JSON.parse(sessionStorage.getItem(SIDE_PERM_DISMISSED) || "[]"); } catch (_err) { return sidePermDismissedNow; }
}
async function sideMacPermissions() {
  const bar = $("#side-macperm");
  if (!bar) return;
  let said = null, open = "macperm";
  try { said = await api.get("/api/permissions/macos"); } catch (_err) { said = null; }
  let missing = (said && said.applies && said.missing) || [];
  if (!(said && said.applies)) {                    // not a Mac: the system's own
    try { said = await api.get("/api/permissions"); } catch (_err) { return; }
    missing = ((said && said.missing) || []).filter((key) => ((said.items || []).find((one) => one.key === key) || {}).can_open !== false);
    open = "sysperm";
  }
  const dismissed = sidePermDismissed();
  missing = missing.filter((one) => !dismissed.includes(one));
  if (!missing.length) { bar.hidden = true; bar.innerHTML = ""; return; }
  const key = missing.includes("accessibility") ? "accessibility" : missing[0];
  const words = open === "macperm" ? SIDE_MAC_PERMISSIONS[key] : SIDE_OTHER_PERMISSIONS[key];
  bar.innerHTML = `<span class="side-macperm-words"><strong>${escapeHtml(sideWords("Permission needed"))}</strong>
    ${escapeHtml(sideWords(words || key))}${missing.length > 1 ? ` (+${missing.length - 1})` : ""}</span>
    <button type="button" class="side-macperm-open" data-${open}="${escapeHtml(key)}">${escapeHtml(sideWords("Go to Settings"))}</button>
    <button type="button" class="link side-macperm-dismiss" data-perm-dismiss="${escapeHtml(key)}">${escapeHtml(sideWords("Dismiss"))}</button>`;
  bar.hidden = false;
}
document.addEventListener("click", (event) => {
  const button = event.target.closest && event.target.closest("[data-perm-dismiss]");
  if (!button) return;
  const kept = sidePermDismissed();
  if (!kept.includes(button.dataset.permDismiss)) kept.push(button.dataset.permDismiss);
  sidePermDismissedNow = kept;
  try { sessionStorage.setItem(SIDE_PERM_DISMISSED, JSON.stringify(kept)); } catch (_err) { /* kept in memory, this page */ }
  sideMacPermissions();
});
document.addEventListener("click", async (event) => {
  const button = event.target.closest && event.target.closest("[data-macperm], [data-sysperm]");
  if (!button) return;
  button.disabled = true;
  try {
    if (button.dataset.macperm) await api.post("/api/permissions/macos/open", { key: button.dataset.macperm });
    else await api.post("/api/permissions/open", { key: button.dataset.sysperm });
  } catch (_err) { /* looked at again below */ }
  button.disabled = false;
  sideMacPermissions();
});
/* NO MODEL THAT CAN ANSWER, SAID AT THE TOP TOO (the user, 2026-11-21: "你那个mac, claude cli 没有登录，你要给一个登录的位
   置"): the Claude client first on the list and not signed in - a button that opens its own sign-in in a terminal
   (api/routes.py /api/models/claude/sign_in); none at all - where to choose one. Looked at again as the panel comes back. */
async function sideModelAttention() {
  const bar = $("#side-model");
  if (!bar) return;
  let said = null;
  try { said = await api.get("/api/models/attention"); } catch (_err) { return; }
  const claudeOut = said && said.first === "claude_code" && said.claude_signed_in === false;
  // GOOGLE ANTIGRAVITY FIRST ON THE LIST (models/providers/antigravity_provider.py): its agy not installed, or not signed in.
  const agy = (said && said.first === "antigravity" && said.antigravity) || null;
  const agyOut = Boolean(agy && (agy.installed === false || agy.signed_in === false));
  // ANOTHER CLIENT FIRST ON THE LIST (Kimi Code, Qwen Code, Codex - "client"): installed, not signed in.
  const client = (said && said.client) || null;
  const clientOut = Boolean(client && client.installed && client.signed_in === false && !claudeOut && !agyOut);
  // NO SUBSCRIPTION, SAID APART (the user, 2026-11-22: "token不够的时候和没有subscription处理的情况应该分开"): the first model
  // refused for its plan, till it answers again - never a usage limit, which is the token bar's (sideUsageBar).
  const planOut = Boolean(said && said.plan && !claudeOut && !agyOut && !clientOut && !said.offline);
  if (!said || (!said.offline && !claudeOut && !agyOut && !clientOut && !planOut)) { bar.hidden = true; bar.innerHTML = ""; return; }
  if (planOut) {
    bar.innerHTML = `<span class="side-macperm-words" title="${escapeHtml(said.plan.reason || "")}"><strong>${escapeHtml(sideWords("No subscription for the model"))}</strong>
      ${escapeHtml(sideWords("{0} says this account's plan does not include it, or there is no credit left.").replace("{0}", said.plan.name || said.plan.provider || ""))}</span>
      <button type="button" class="side-macperm-open" data-goto="models">${escapeHtml(sideWords("Settings > General > Models"))}</button>`;
    bar.hidden = false;
    return;
  }
  const words = claudeOut ? "Claude Code is not signed in - nothing that needs a model runs till it is"
    : agyOut ? (agy.installed === false ? "Google Antigravity's agy is not installed - nothing that needs a model runs till it is"
      : "Google Antigravity is not signed in - nothing that needs a model runs till it is")
      : clientOut ? "{0} is not signed in - nothing that needs a model runs till it is"
        : "No language model is set - nothing that needs one runs till it is";
  const button = !agyOut && !clientOut && said.claude_installed
    ? `<button type="button" class="side-macperm-open" data-model-signin="1">${escapeHtml(sideWords("Sign in to Claude Code"))}</button>`
    // NONE SET, OR ANOTHER CLIENT: one press opens Add a model in the main window (the user, 2026-12-03: "一开始那个add
    // model的提示，最好有链接直接弹add model的那个panel").
    : `<button type="button" class="side-macperm-open" data-goto="models">${escapeHtml(sideWords(
      said.first ? "Settings > General > Models" : "Add a model"))}</button>`;
  const saidWords = sideWords(words).replace("{0}", clientOut ? String(client.name || client.provider || "") : "");
  bar.innerHTML = `<span class="side-macperm-words"><strong>${escapeHtml(sideWords("Model not signed in"))}</strong>
    ${escapeHtml(saidWords)}</span>${button}`;
  bar.hidden = false;
}
/* NOT ENOUGH TOKENS, SO WHAT WAITS - AT THE PANEL'S TOP, APART FROM THE MODEL'S LINE (the user, 2026-11-22: "pause的时候
   sidebar上面可以有一个条显示当前token比较低，所以什么什么暂停（根据不同的level显示的内容不一样)"): from the subscription's
   room (/api/usage/budget, models/usage_budget.py) - SAVE, optional features wait; PAUSE, background work too; BLOCKED,
   a limit reached and everything waits till it resets; normal, nothing shown. What waits is the features whose calls
   wait at that level (its "levels", read off the tiers), never a list of its own; when it should come back, the reset
   of the window that holds it. Looked at again as the panel comes back, and every minute while it is shown. */
const SIDE_USAGE_LEVELS = {
  save: ["Used fast", "Optional features wait; chat, the heartbeat and work go on."],
  pause: ["Tokens low", "Background work waits too; chat and the heartbeat go on."],
  blocked: ["Not enough tokens", ""],
};
const SIDE_USAGE_LIMITS = { "5h": "The 5-hour limit is reached", "7d": "The weekly limit is reached",
  balance: "The account's balance is used up", "": "The usage limit is reached" };
/* SAVE IS A PACE, NOT A SHORTAGE (the user, 2026-11-28: "not enough tokens" of a week a third used - "本周用得偏快，可选功能暂停"):
   used faster than its window's time goes, said by the window; it ends once the pace eases, by the reset at the latest. */
const SIDE_USAGE_FAST = { "5h": "Used fast in these 5 hours", "7d": "Used fast this week",
  balance: "The balance is getting low", "": "Used fast" };
/* SAVE BY THE CLIENT'S OWN WARNING, SAID SO - not "used fast" (the user, 2026-12-01: "第 3 种：'Claude 提示本周用量偏高'"). */
const SIDE_USAGE_WARNED = { "5h": "Claude says use is high in these 5 hours", "7d": "Claude says use is high this week",
  "": "Claude says use is high" };
function sideUsageWhen(iso) {
  const at = new Date(iso || "");
  if (!iso || Number.isNaN(at.getTime())) return "";
  const now = new Date();
  const lang = document.documentElement.lang || undefined;
  const clock = at.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
  if (at.toDateString() === now.toDateString()) return clock;
  if (at - now < 6 * 86400000) return `${at.toLocaleDateString(lang, { weekday: "short" })} ${clock}`;
  return `${at.toLocaleDateString(lang, { month: "numeric", day: "numeric" })} ${clock}`;
}
function sideUsageWords(said) {
  const level = said.level;
  const when = sideUsageWhen(said.back_at);
  const [plain, words] = SIDE_USAGE_LEVELS[level];
  const saving = said.why === "warning" ? SIDE_USAGE_WARNED : SIDE_USAGE_FAST;
  const title = level === "save" ? (saving[said.window] || saving[""]) : plain;
  let line = sideWords(words);
  if (level === "blocked") {
    const limit = sideWords(SIDE_USAGE_LIMITS[said.window] || SIDE_USAGE_LIMITS[""]);
    line = when ? sideWords("{0} - everything waits, back at {1}.").replace("{0}", limit).replace("{1}", when)
      : sideWords("{0} - everything waits till it resets.").replace("{0}", limit);
  } else if (when && level === "save") {
    line += ` ${sideWords("Back to normal by {0} at the latest.").replace("{0}", when)}`;
  } else if (when) {
    line += ` ${sideWords("Back to normal about {0}.").replace("{0}", when)}`;
  }
  const waits = ((said.levels || {})[level]) || {};
  const names = (list) => (list || []).map((one) => sideWords(one)).join(", ");
  const lists = level === "blocked" ? [] : [
    (waits.all || []).length ? sideWords("Waiting: {0}").replace("{0}", names(waits.all)) : "",
    (waits.some || []).length ? sideWords("Partly waiting: {0}").replace("{0}", names(waits.some)) : "",
  ].filter(Boolean);
  return { title: sideWords(title), line, lists };
}
/* A THIN STATUS LINE UNDER "YOUR AGENT" (the user, 2026-11-23: "我要的是一个状态栏，在your agents下面有一个有些透明的bar显示现在
   是low effort什么的"): one half-transparent line under the panel's head - the level and what goes on, when it comes
   back; what waits in its tooltip. Hidden at normal. (The old box at the panel's top, #side-usage, no longer used.) */
function sideUsageLine() {
  let line = $("#side-usage-line");
  if (line) return line;
  const head = document.querySelector("#notes-page .side-head");
  if (!head) return null;
  // UNDER THE PRIVATE MODE'S LINE when there is one (sidePrivate): one under the other, never over it.
  (($("#side-private") || head)).insertAdjacentHTML("afterend", '<div id="side-usage-line" class="side-usage-line" hidden></div>');
  return $("#side-usage-line");
}
async function sideUsageBar() {
  const old = $("#side-usage");
  if (old) { old.hidden = true; old.innerHTML = ""; }
  let said = null;
  try { said = await api.get("/api/usage/budget"); } catch (_err) { return; }
  const line = sideUsageLine();
  if (!line) { setTimeout(sideUsageBar, 2000); return; }      // the panel's head not drawn yet
  // WHAT IS RESUMED NOW THE ROOM IS BACK (the user, 2026-11-23: "你之前pause了之后，有token了要resume之前pause的activity"):
  // said briefly for a few minutes ("resumed", models/usage_budget.py), then gone as at normal.
  const resumed = (said && (said.resumed || {}).features) || [];
  const resuming = resumed.length && said.level !== "pause" && said.level !== "blocked"
    ? sideWords("Resuming: {0}").replace("{0}", resumed.map((one) => sideWords(one)).join(", ")) : "";
  if (resuming && said.applies !== false && !SIDE_USAGE_LEVELS[said.level]) {
    line.dataset.level = "resumed";
    line.innerHTML = `<strong>${escapeHtml(sideWords("Back to normal"))}</strong> · ${escapeHtml(resuming)}`;
    line.title = "";
    line.hidden = false;
    return;
  }
  // Held only for calls through Claude Code, first on the list ("applies"); normal - nothing to say.
  if (!said || said.applies === false || !SIDE_USAGE_LEVELS[said.level]) { line.hidden = true; line.textContent = ""; return; }
  const shown = sideUsageWords(said);
  if (resuming) shown.line += ` ${resuming}`;
  line.dataset.level = said.level;
  line.innerHTML = `<strong>${escapeHtml(shown.title)}</strong> · ${escapeHtml(shown.line)}`;
  line.title = shown.lists.join("\n");
  line.hidden = false;
}
sideEvery(() => { if (!document.hidden) sideUsageBar(); }, 60000, true);
document.addEventListener("click", async (event) => {
  const button = event.target.closest && event.target.closest("[data-model-signin]");
  if (!button) return;
  button.disabled = true;
  try { await api.post("/api/models/claude/sign_in", { provider: "claude_code" }); } catch (_err) { /* said below */ }
  button.disabled = false;
  button.textContent = sideWords("Signed in? Check again");
  button.removeAttribute("data-model-signin");
  button.dataset.modelRecheck = "1";
});
document.addEventListener("click", async (event) => {
  const button = event.target.closest && event.target.closest("[data-model-recheck]");
  if (!button) return;
  button.disabled = true;
  try { await api.post("/api/models/claude/recheck", { provider: "claude_code" }); } catch (_err) { /* looked at again */ }
  sideModelAttention();
});
document.addEventListener("visibilitychange", () => { if (!document.hidden) { sideMacPermissions(); sideModelAttention(); sideUsageBar(); } });
// THE RAIL'S COUNT READ BY THE PANEL ALONE - the drawer's own page has no rail, and its read at its start made the Work
// list asked twice as the app started (the user, 2026-12-08: "3个都改").
window.addEventListener("load", () => {
  sideMacPermissions(); sideModelAttention(); sideUsageBar();
  if (!SIDE_DRAWER_PAGE) sideOngoingLoad();
});
function sideControlRun(at, open) {
  const line = document.createElement("div");
  line.dataset.who = "agent";
  line.className = "side-control-run";
  line.dataset.time = notesAt(at || new Date().toISOString());
  line.innerHTML = `<details${open ? " open" : ""}><summary><span class="side-control-run-title"></span>
    <span class="side-control-run-count"></span></summary><ol class="side-control-steps"></ol></details>`;
  sideInsert(line, at || new Date().toISOString());
  return line;
}
function sideControlStep(run, words, at, id, output) {
  const steps = run.querySelector(".side-control-steps");
  const step = document.createElement("li");
  if (id) step.dataset.messageId = id;
  step.innerHTML = `<time>${escapeHtml(notesAt(at || new Date().toISOString()))}</time> <span class="chat-message"></span>`;
  step.querySelector(".chat-message").textContent = words;
  // A COMMAND RUN IN THE BACKGROUND (agent/screen_commands.py; the user, 2026-12-05: "跑完显示退出码和输出行数，点一下可以
  // 展开看全部输出"): what came of it, its whole output opened by a press.
  if (output) {
    const box = document.createElement("details");
    box.className = "side-control-output";
    box.innerHTML = "<summary></summary><pre></pre>";
    box.querySelector("summary").textContent = words;
    box.querySelector("pre").textContent = output;
    step.querySelector(".chat-message").replaceWith(box);
  }
  steps.appendChild(step);
  if (!run.dataset.title) {                       // its head: what the first step said it was for
    run.dataset.title = words.replace(/^I have your screen now:\s*/i, "").replace(/^我现在接管你的屏幕：/, "")
      .replace(/\.\s*(Move your mouse|Press any).*$/i, "").replace(/。(动一下鼠标|按任意键|按键盘上).*$/, "");
    run.querySelector(".side-control-run-title").textContent = `${sideWords("Using your screen")}: ${run.dataset.title}`;
  }
  const n = steps.children.length;
  run.querySelector(".side-control-run-count").textContent = `${n} ${sideWords(n === 1 ? "step" : "steps")}`;
}

/* THE AGENT'S QUESTION WHILE IT HAS THE SCREEN (agent/screen_control.py ask; the user, 2026-11-29: "如果一定要停，可以给我弹出
   一个问题 ... 我按了回车就继续"; "允许他给多个选择（类似claude的主动询问功能, 也允许我手动输入答案"; "可以临时开一个panel做这个，
   就和claude cli一样"; "不需要时间了吧，一直放着就行"): in place of the box while it waits, as Claude's CLI asks - the question,
   why, its choices (the recommended one marked, Enter takes the one marked: ↑ ↓ or 1-4 move it), the user's own words
   (Enter sends them), Esc skips the step, and STOP - a press of its own button alone ("固定按键or鼠标，有一个就行"), never
   reached by Enter. Meanwhile the user's hands are theirs. Answered here alone (POST /api/side/control/answer, a person's
   press); the question and the answer are steps of this time's folding block. -- */
const sideAsk = { now: null, pick: 0, shownAt: 0, sending: false };
function sideAskDraw(asking) {
  let panel = $("#side-control-ask");
  const compose = $("#side-compose");
  if (!asking) {
    if (panel) panel.remove();
    if (compose) compose.hidden = false;
    sideAsk.now = null;
    return;
  }
  if (sideAsk.now && sideAsk.now.id === asking.id && panel) return;
  sideAsk.now = asking;
  sideAsk.pick = Math.min(Math.max(0, Number(asking.recommended) || 0), Math.max(0, (asking.choices || []).length - 1));
  sideAsk.shownAt = Date.now();
  sideAsk.sending = false;
  if (!panel) {
    panel = document.createElement("section");
    panel.id = "side-control-ask";
    panel.className = "side-control-ask";
    panel.tabIndex = -1;
    panel.setAttribute("role", "dialog");
    panel.setAttribute("aria-live", "assertive");
    if (compose) compose.before(panel); else document.body.appendChild(panel);
  }
  if (compose) compose.hidden = true;
  if (asking.review) { sideReviewDraw(panel, asking); return; }
  const choices = (asking.choices || []).map((one, i) => `<button type="button" class="side-ask-choice" data-ask-choice="${i}">
      <span class="side-ask-key">${i + 1}</span><span class="side-ask-label"><span class="chat-message">${escapeHtml(one.label)}</span>${
        i === Number(asking.recommended || 0) ? ` <span class="side-ask-best">${escapeHtml("Recommended")}</span>` : ""}${
        one.means ? `<span class="side-ask-means chat-message">${escapeHtml(one.means)}</span>` : ""}</span></button>`).join("");
  // WHAT CAME MEANWHILE THAT IT ASKS ABOUT (agent/screen_control.py about; the user, 2026-11-29: "和这次操作有关的通知可以
  // 弹 ... 在操作session内类似confirm的形式"): its card here - an approval with its own buttons, the user's press alone.
  const about = asking.about || null;
  const request = about && about.request ? (sideActions.pending.find((one) => one.id === about.request) || { id: about.request }) : null;
  const aboutHtml = about ? `<div class="side-ask-about"><p class="side-ask-about-title chat-message">${escapeHtml(about.title || "")}</p>
      ${about.words && about.words !== about.title ? `<p class="chat-message">${escapeHtml(about.words)}</p>` : ""}
      ${request ? `<div class="side-ask-about-buttons">${request.kind === "account"
        ? `<span class="muted">${escapeHtml("Add it in Approvals once the screen is yours again")}</span>`
        : `<button type="button" class="small" data-ask-request="${escapeHtml(request.id)}" data-yes="1">${escapeHtml(request.kind === "command" ? "Approve and run" : "Approve")}</button>`}
        <button type="button" class="small secondary" data-ask-request="${escapeHtml(request.id)}" data-yes="0">${escapeHtml("Decline")}</button></div>` : ""}</div>` : "";
  panel.innerHTML = `<p class="side-ask-head">${escapeHtml("Your agent paused on your screen and asks")}</p>
    ${aboutHtml}
    <p class="side-ask-question chat-message">${escapeHtml(asking.question)}</p>
    ${asking.why ? `<p class="side-ask-why"><span>${escapeHtml("Why:")}</span> <span class="chat-message">${escapeHtml(asking.why)}</span></p>` : ""}
    ${choices ? `<div class="side-ask-choices" role="listbox">${choices}</div>` : ""}
    ${asking.words === false ? "" : `<textarea class="side-ask-words" rows="1" placeholder="${escapeHtml("Or write your own answer - Enter sends it")}"></textarea>`}
    <p class="side-ask-keys">${escapeHtml("Enter: the marked choice · ↑ ↓ or 1-4: choose · Esc: skip this step")}</p>
    <div class="side-ask-foot"><button type="button" class="small secondary" data-ask-skip>${escapeHtml("Skip this step")}</button>
      <button type="button" class="small side-ask-stop" data-ask-stop tabindex="-1">${escapeHtml("Stop - give me the screen back")}</button></div>`;
  sideAskMark();
  sideAskFocus();
}
/* WHAT THE EXTENSION FILLED, CHECKED BY THE USER (agent/screen_control.py `review`; the user, 2026-12-02: "从我不动开始
   计时，我动一下又重置。30-20s不显示在屏幕上 只计时 20s一下在approve next step的位置有刷新的倒计时"): what was filled, their
   own words, Continue and Stop. The count is kept by the app from their last move; fewer than `shown_from` seconds left,
   they are shown on Continue, asked again each second. */
let sideReviewTimer = null;
function sideReviewDraw(panel, asking) {
  const lines = (asking.lines || []).map((one) => `<li class="chat-message">${escapeHtml(one)}</li>`).join("");
  panel.innerHTML = `<p class="side-ask-head">${escapeHtml("Check what was filled")}</p>
    <p class="side-ask-question chat-message">${escapeHtml(asking.question || "")}</p>
    ${lines ? `<ul class="side-review-lines">${lines}</ul>` : ""}
    <textarea class="side-ask-words" rows="1" placeholder="${escapeHtml("Or tell the agent what to change - Enter sends it")}"></textarea>
    <p class="side-ask-keys">${escapeHtml("It goes on by itself once you leave it alone for a while.")}</p>
    <div class="side-ask-foot"><button type="button" class="small side-review-go" data-ask-choice="0">${escapeHtml("Continue")}<span class="side-review-left"></span></button>
      <button type="button" class="small side-ask-stop" data-ask-stop tabindex="-1">${escapeHtml("Stop - give me the screen back")}</button></div>`;
  sideReviewLeft(asking);
  if (sideReviewTimer) clearInterval(sideReviewTimer);
  sideReviewTimer = setInterval(async () => {
    if (!sideAsk.now || !sideAsk.now.review || !$("#side-control-ask")) { clearInterval(sideReviewTimer); sideReviewTimer = null; return; }
    try {
      const said = await api.get("/api/side/control");
      if (said.asking && said.asking.id === sideAsk.now.id) sideReviewLeft(said.asking);
    } catch (_err) { /* the next second */ }
  }, 1000);
  sideAskFocus();
}
function sideReviewLeft(asking) {
  const at = document.querySelector("#side-control-ask .side-review-left");
  if (!at) return;
  const left = Number(asking.left);
  const from = Number(asking.shown_from) || 20;
  at.textContent = Number.isFinite(left) && left < from ? ` · ${Math.max(0, left)}` : "";
}
function sideAskMark() {
  document.querySelectorAll("#side-control-ask [data-ask-choice]").forEach((one) => one.classList.toggle("marked", Number(one.dataset.askChoice) === sideAsk.pick));
}
function sideAskFocus() {
  const panel = $("#side-control-ask");
  if (!panel) return false;
  (panel.querySelector(".side-ask-words") || panel).focus({ preventScroll: true });
  return true;
}
async function sideAskAnswer(body) {
  const asking = sideAsk.now;
  if (!asking || sideAsk.sending) return;
  sideAsk.sending = true;
  try {
    await api.post("/api/side/control/answer", { id: asking.id, ...body });
    sideAskDraw(null);
  } catch (err) {
    sideAsk.sending = false;
    toast(err.message, "error");
  }
}
/* Its card's own Approve or Decline, pressed in the panel: the request answered as in Approvals, and the question
   answered with it - the agent told what the user did. */
document.addEventListener("click", async (event) => {
  const at = event.target.closest && event.target.closest("#side-control-ask [data-ask-request]");
  if (!at || !event.isTrusted || event.detail === 0 || sideAsk.sending) return;
  const yes = at.dataset.yes === "1";
  const title = (sideAsk.now && sideAsk.now.about && sideAsk.now.about.title) || "";
  at.disabled = true;
  try {
    await api.post(`/api/action-requests/${encodeURIComponent(at.dataset.askRequest)}/${yes ? "approve" : "decline"}`, {});
    sideActionsLoad();
    sideAskAnswer({ text: `${yes ? "I approved it" : "I declined it"}: ${title}` });
  } catch (err) {
    at.disabled = false;
    toast(err.message, "error");
  }
});
document.addEventListener("click", (event) => {
  const at = event.target.closest && event.target.closest("#side-control-ask [data-ask-choice], #side-control-ask [data-ask-skip], #side-control-ask [data-ask-stop]");
  if (!at || !event.isTrusted) return;                // a person's press only
  if (at.dataset.askStop !== undefined) {
    if (event.detail === 0) return;                   // STOP by its button alone - a key's "click" is not one
    sideAskAnswer({ stop: true });
  } else if (at.dataset.askSkip !== undefined) sideAskAnswer({ skip: true });
  else sideAskAnswer({ choice: Number(at.dataset.askChoice) });
});
document.addEventListener("keydown", (event) => {
  const panel = $("#side-control-ask");
  if (!panel || !event.isTrusted || !panel.contains(document.activeElement) && document.activeElement !== panel) return;
  if (event.isComposing || event.keyCode === 229) return;           // a Chinese word being made
  const words = panel.querySelector(".side-ask-words");
  const writing = words && document.activeElement === words && words.value.trim();
  const count = (sideAsk.now?.choices || []).length;
  const reviewing = Boolean(sideAsk.now && sideAsk.now.review);
  if (event.key === "Escape") { event.preventDefault(); if (!reviewing) sideAskAnswer({ skip: true }); return; }
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    if (Date.now() - sideAsk.shownAt < 500) return;                 // a key still down as it came: not an answer
    if (writing) sideAskAnswer({ text: words.value.trim() });
    else if (count) sideAskAnswer({ choice: sideAsk.pick });
    else if (reviewing) sideAskAnswer({ choice: 0 });               // Continue
    return;
  }
  if (writing) return;                                               // their own words: keys are theirs
  if (count && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
    event.preventDefault();
    sideAsk.pick = (sideAsk.pick + (event.key === "ArrowDown" ? 1 : count - 1)) % count;
    sideAskMark();
  } else if (count && /^[1-4]$/.test(event.key) && Number(event.key) <= count) {
    event.preventDefault();
    sideAsk.pick = Number(event.key) - 1;
    sideAskMark();
  }
});

/* THE RED BAR ACROSS THE SIDE PANEL'S TOP, WHICH THE AGENT NEVER TOUCHES (the user, 2026-11-18: "我说的那个红色提醒，是在
   sidebar上(注意agent是不能操作sidebar的)"; "你现在倒计时要显示出来，而且那个sidebar上面不是要有红色栏吗"): the count before
   it begins, large - "Screen control starts in 2…", "1…" - then how to take the screen back; its words the agent's
   (`words`, in the chat's language), else the page's own. `count` null: as it was. */
let sideControlHeard = null;                          // the last it heard of the screen (the log's, above)
/* THE SCREEN TAKEN, THE PANEL CLEARED FOR IT (the user, 2026-12-05: "你操作screen的时候，比如我在approval里说了approve,
   你自动把所有弹出panel (比如calender什么的）关闭，并且跳回chat, 这样给完整屏幕并且让用户可以看到screen 操作的记录"): once
   each time the agent takes the screen (its count before it too) - a drawer out (in its own window too), Play, a picture
   seen larger, a tip - shut, and the Chat shown, where its steps are told. Opened again meanwhile by the user, left so. */
function sideControlClear() {
  if (SIDE_DRAWER_PAGE) return;                       // the panel shuts the drawer's own window (sideHideView)
  const out = sideDrawerNow || (typeof sideApart !== "undefined" && sideApart.on) || sideLeftOn()
    || document.body.classList.contains("side-wide") || document.body.classList.contains("side-pop");
  if (out) sideHideView();
  if (typeof play !== "undefined" && play.on && typeof playClose === "function") playClose();
  const larger = $("#side-larger");
  if (larger) larger.hidden = true;
  if (typeof sideTipHide === "function") sideTipHide();
  if (sideNotesDrop.open) sideNotesOpen(false, "", true);
  sideTrail("the screen taken: the panel cleared for it", { drawer: Boolean(out) });
}
function sideControlling(on, count = null, words = "") {
  document.body.classList.toggle("side-controlling", on);
  let bar = document.getElementById("side-control-bar");
  if (!on) {
    if (bar) bar.remove();
    return;
  }
  if (!bar) {
    bar = document.createElement("div");
    bar.id = "side-control-bar";
    bar.setAttribute("role", "status");
    bar.setAttribute("aria-live", "assertive");
    const plain = "The agent is using your screen - move the mouse or press any one key on your keyboard to take it back";
    let shown = plain;
    try { shown = (window.interfaceLanguage && window.interfaceLanguage.lookUp(plain)) || plain; } catch (_err) { shown = plain; }
    // ITS WORDS, AND STOP WHILE IT COUNTS (the user, 2026-11-29: "倒计时期间反悔用停止按钮 ... 可以的").
    bar.innerHTML = `<span class="side-control-bar-words"></span><button type="button" class="side-control-bar-stop" hidden>${
      escapeHtml(sideWords("Stop"))}</button>`;
    bar.querySelector(".side-control-bar-words").textContent = shown;
    document.body.appendChild(bar);
  }
  if (words) bar.querySelector(".side-control-bar-words").textContent = words;
  if (count !== null) {
    bar.classList.toggle("counting", count > 0);
    bar.querySelector(".side-control-bar-stop").hidden = !(count > 0);
  }
}
document.addEventListener("click", (event) => {
  const stop = event.target.closest && event.target.closest(".side-control-bar-stop");
  if (!stop || !event.isTrusted) return;
  stop.disabled = true;
  api.post("/api/side/control/stop", {}).catch((err) => { stop.disabled = false; toast(err.message, "error"); });
});
/* Whether the agent has the screen now, asked - the panel opened, shown again, or its line back. */
async function sideAskControl() {
  try {
    const said = await api.get("/api/side/control");
    sideControlling(Boolean(said.on), Number(said.count) || 0, said.bar || "");
    sideAskDraw(said.on && said.asking ? said.asking : null);
  } catch (_err) { /* told at the next event */ }
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) sideAskControl(); });

/* FILES AND PICTURES WITH THE NEXT MESSAGE (the user, 2026-11-16: "chat也要输入我的图片"): "+", pasted, or dropped on
   the panel - kept by the agent (agent/chat_files.py) as the chat page's are, sent with the next message. */
const sideFiles = [];
function sideFilesDraw() {
  const row = $("#side-files");
  if (!row) return;
  row.innerHTML = "";
  sideFiles.forEach((one, n) => {
    const chip = document.createElement("div");
    chip.className = "side-file";
    chip.innerHTML = one.picture
      ? `<img loading="lazy" decoding="async" src="/api/chat/file?id=${encodeURIComponent(one.id)}" alt="">`
      : `<span>📄 ${escapeHtml(one.name)}</span>`;
    // PRESSED, SEEN LARGER - before it is sent too, in the picture's own box (the user, 2026-11-30: "允许我点击上传的
    // 图片，他会放大给我看详细")
    const small = chip.querySelector("img");
    if (small) {
      small.title = sideWords("See it larger");
      small.onclick = () => sideLarger(`/api/chat/file?id=${encodeURIComponent(one.id)}`);
    }
    const off = document.createElement("button");
    off.type = "button";
    off.className = "side-file-off";
    off.title = "Remove";
    off.textContent = "×";
    off.onclick = () => {
      sideFiles.splice(n, 1);
      api.post("/api/chat/file/remove", { id: one.id }).catch(() => {});
      sideFilesDraw();
    };
    chip.appendChild(off);
    row.appendChild(chip);
  });
  row.hidden = !sideFiles.length;
}
async function sideAttach(file) {
  if (!file) return;
  const data = await new Promise((done, fail) => {
    const reader = new FileReader();
    reader.onload = () => done(String(reader.result || "").split(",")[1] || "");
    reader.onerror = () => fail(reader.error);
    reader.readAsDataURL(file);
  });
  try {
    const kept = await api.post("/api/chat/upload", { name: file.name || "pasted.png", data });
    sideFiles.push(kept);
    sideFilesDraw();
  } catch (err) { toast(err.message, "error"); }
}
function sideFilesSent() {
  const shown = sideFiles.splice(0, sideFiles.length);
  sideFilesDraw();
  return { ids: shown.map((one) => one.id), shown };
}
/* The files sent with a line, under it - pictures small, pressed to be seen larger. `later`: a line from before - its
   pictures read only once near the view (sideLazyPicture). */
function sideFilesShown(line, files, later = false) {
  if (!line || !(files || []).length) return;
  const row = document.createElement("div");
  row.className = "side-msg-files";
  files.forEach((one) => {
    const address = `/api/chat/file?id=${encodeURIComponent(one.id)}`;
    if (one.picture) {
      const picture = document.createElement("img");
      sideLazyPicture(picture, address, later);               // only drawn when scrolled to (2026-11-20, memory)
      picture.alt = one.name || "";
      picture.onclick = () => sideLarger(address);
      row.appendChild(picture);
    } else {
      const link = document.createElement("a");
      link.href = address;
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = `📄 ${one.name || ""}`;
      row.appendChild(link);
    }
  });
  line.appendChild(row);
}

/* THE PICTURE OF THE SCREEN THAT WENT WITH IT, under the message - as the bubble showed it: whether it went, and
   why not; none taken, and why. Pressed, seen larger. */
function sideShotDropped(line) {
  line.dataset.pictureDropped = "1";
  line.querySelectorAll(".side-shot").forEach((one) => one.remove());
}
function sideShot(line, picture) {
  if (!line || !picture || !(picture.url || picture.how || picture.withheld)) return;
  if (line.dataset.pictureDropped) return;               // never looked at: not shown again
  if (line.querySelector(".side-shot")) return;          // shown already, as soon as it was taken ("sent_picture")
  const shot = document.createElement("div");
  shot.className = "side-shot";
  const words = picture.withheld
    ? `${"No picture of your screen went with it"} (${picture.withheld})`
    : picture.how === "sent" ? "Sent with it, a picture of your screen:"
      : picture.how === "words" ? "Sent with it, the words read in this picture of your screen (this model sees no pictures):"
        : `${"Not sent with it"}${picture.why ? ` (${picture.why})` : ""}`;
  const said = document.createElement("div");
  said.textContent = words;
  shot.appendChild(said);
  if (picture.url) {
    const small = document.createElement("img");
    // Only drawn when scrolled to (2026-11-20, memory); away from the chat's end, once near the view (2026-11-24).
    sideLazyPicture(small, picture.url, !sideNearEnd());
    small.alt = "";
    small.onclick = () => sideLarger(picture.url);
    shot.appendChild(small);
  }
  // IN THE MESSAGE IT WENT WITH (the user, 2026-11-17: "这个picture应该attach在那个chat旁边（包括如果我send with
  // file/attachment, 都应该attach在chat上)"): in its bubble, with its files - not a block of its own under it.
  line.appendChild(shot);
  sideToEnd();
}
/* A picture seen larger, over the panel - a press or Esc and it is gone. */
function sideLarger(address) {
  const over = $("#side-larger");
  if (!over) return;
  over.querySelector("img").src = address;
  sideView.scale = 1;
  sideView.x = 0;
  sideView.y = 0;
  sideViewApply();
  over.hidden = false;
}
/* THE PICTURE IN ITS OWN BOX, ZOOMED BY ITSELF (the user, 2026-11-17: "这个图片点击之后，要打开一个框，zoom in /out 只对图片
   生效"): the wheel (Ctrl or not), + and -, or its buttons zoom it about the pointer; dragged, it moves; 0 or ⤢ fits it
   again; Esc, ×, or a press beside it closes it. The panel's own zoom is not touched while it is open. */
const sideView = { scale: 1, x: 0, y: 0, drag: null, least: 0.2, most: 10 };
function sideViewOpen() {
  const over = $("#side-larger");
  return Boolean(over && !over.hidden);
}
function sideViewApply() {
  const over = $("#side-larger");
  if (!over) return;
  const picture = over.querySelector("img");
  picture.style.transform = `translate(${sideView.x}px, ${sideView.y}px) scale(${sideView.scale})`;
  const said = over.querySelector(".side-larger-scale");
  if (said) said.textContent = `${Math.round(sideView.scale * 100)}%`;
}
function sideViewZoom(by, at) {
  const over = $("#side-larger");
  if (!over) return;
  const picture = over.querySelector("img");
  const zoom = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
  const box = over.getBoundingClientRect();
  // About the pointer (else the middle): what is under it stays under it.
  const px = ((at ? at.x : box.left + box.width / 2) - box.left) / zoom;
  const py = ((at ? at.y : box.top + box.height / 2) - box.top) / zoom;
  const left = picture.offsetLeft;
  const top = picture.offsetTop;
  const next = Math.min(sideView.most, Math.max(sideView.least, sideView.scale * by));
  const ux = (px - left - sideView.x) / sideView.scale;
  const uy = (py - top - sideView.y) / sideView.scale;
  sideView.x = px - left - ux * next;
  sideView.y = py - top - uy * next;
  sideView.scale = next;
  sideViewApply();
}
function sideViewFit() {
  sideView.scale = 1;
  sideView.x = 0;
  sideView.y = 0;
  sideViewApply();
}
function sideViewSetUp() {
  const over = $("#side-larger");
  if (!over || over.dataset.ready) return;
  over.dataset.ready = "1";
  const picture = over.querySelector("img");
  picture.style.transformOrigin = "0 0";
  over.addEventListener("wheel", (event) => {
    event.preventDefault();
    event.stopPropagation();
    sideViewZoom(event.deltaY < 0 ? 1.15 : 1 / 1.15, { x: event.clientX, y: event.clientY });
  }, { passive: false });
  picture.addEventListener("pointerdown", (event) => {
    event.preventDefault();
    sideView.drag = { x: event.clientX, y: event.clientY, from: [sideView.x, sideView.y] };
    picture.setPointerCapture(event.pointerId);
  });
  picture.addEventListener("pointermove", (event) => {
    if (!sideView.drag) return;
    const zoom = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
    sideView.x = sideView.drag.from[0] + (event.clientX - sideView.drag.x) / zoom;
    sideView.y = sideView.drag.from[1] + (event.clientY - sideView.drag.y) / zoom;
    sideViewApply();
  });
  picture.addEventListener("pointerup", () => { sideView.drag = null; });
  picture.addEventListener("dblclick", sideViewFit);
  over.addEventListener("click", (event) => {
    const button = event.target.closest && event.target.closest("[data-view]");
    if (button) {
      const what = button.dataset.view;
      if (what === "in") sideViewZoom(1.25);
      else if (what === "out") sideViewZoom(1 / 1.25);
      else if (what === "fit") sideViewFit();
      else over.hidden = true;
      return;
    }
    if (event.target === over) over.hidden = true;     // a press beside the picture
  });
}

/* WHAT IS IN FRONT OF THE USER, GIVEN WITH WHAT IS SAID (the bubble's "On your screen, given as context:"): one line
   under the head, while the panel is seen. */
const SIDE_FRONT_MS = 3000;
async function sideFront() {
  if (document.hidden) return;
  let said;
  try { said = await api.get("/api/side/front"); } catch (_err) { return; }
  const head = document.querySelector("#notes-page .side-head");
  if (!head) return;
  let line = $("#side-front");
  if (!line) {
    line = document.createElement("div");
    line.id = "side-front";
    line.className = "side-front";
    ($("#side-private") || head).after(line);
  }
  const shown = String(said.line || "");
  // NOT SHOWN (the user, 2026-11-17: "On your screen, given as context: ... 这一行不用显示了"): what is in front still
  // goes with each message - only the line saying so is gone; kept, hidden, for its title.
  line.hidden = true;
  line.textContent = shown ? "On your screen, given as context: {0}".replace("{0}", shown) : "";
  line.title = line.textContent;
}

/* FOLLOW-UPS, THE CHAT'S "ASK ABOUT" (the user, 2026-11-16: "和你那个chat一样，我可以点击inside a chat, 然后会有sticker
   写在旁边"): words selected in an answer - or all of it - asked about on their own; the answer a card under it,
   closed to delete it. */
/* ASKED ABOUT, BESIDE WHAT WAS ASKED (the user, 2026-11-17: "这个问题的答案应该是可以collapose的 ... agent的回答的右边
   不是空一点吗，ask about 的位置拉出一根线对应具体的question ... 必须要到ask about的那个内容的位置, 而不是在整个message下"):
   each a small card in the empty room right of the reply, at the height of the words it asks about, a line drawn from
   those words to it; folded to its question, opened over the reply to its answer. */
function sideAskLines(log = SIDE_LOG) {
  let lines = log.querySelector(":scope > svg.side-fu-lines");
  if (!lines) {
    lines = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    lines.setAttribute("class", "side-fu-lines");
    lines.setAttribute("aria-hidden", "true");
    log.appendChild(lines);
  }
  return lines;
}
/* The words asked about, marked where they are - from what was picked, else found in the reply; none, the reply. */
function sideAnchor(line, about, range) {
  if (range) {
    try {
      const mark = document.createElement("mark");
      mark.className = "side-fu-anchor";
      range.surroundContents(mark);
      return mark;
    } catch (_err) { /* across its parts: found by its words below */ }
  }
  const words = String(about || "").trim();
  if (!words) return null;
  const walker = document.createTreeWalker(line, NodeFilter.SHOW_TEXT, { acceptNode: (node) =>
    node.parentElement && node.parentElement.closest(".side-extras, .side-react-row, .side-note-head, mark, button")
      ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT });
  const probe = words.slice(0, 80);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const at = node.textContent.indexOf(probe);
    if (at < 0) continue;
    const range2 = document.createRange();
    range2.setStart(node, at);
    range2.setEnd(node, at + probe.length);
    const mark = document.createElement("mark");
    mark.className = "side-fu-anchor";
    range2.surroundContents(mark);
    return mark;
  }
  return null;
}
let sideAskedFrame = 0;
function sideLayoutAskedSoon() {
  cancelAnimationFrame(sideAskedFrame);
  sideAskedFrame = requestAnimationFrame(sideLayoutAsked);
}
/* Each log its own: the chat's, and the notifications' in their pull-down (a card's follow-ups beside it there). */
function sideLayoutAsked() {
  sideLogs().forEach(sideLayoutAskedIn);
}
function sideLayoutAskedIn(log) {
  const cards = [...log.querySelectorAll(":scope > .side-followup")].filter((card) => card._line?.isConnected);
  if (!cards.length && !log.querySelector(":scope > svg.side-fu-lines")) return;
  const lines = sideAskLines(log);
  lines.innerHTML = "";
  if (!cards.length) return;
  const box = log.getBoundingClientRect();
  const zoom = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
  // As large as the chat (CSS), never sized by what it holds: sized by the chat's scroll height, it grew by the zoom
  // each time it was laid out, and the chat scrolled into blank room (the user, 2026-11-17: "view直接刷到最底下看不见
  // 东西的地方了").
  const placed = cards.map((card) => {
    const anchor = card._anchor && card._anchor.isConnected ? card._anchor : null;
    const parts = anchor ? [...anchor.getClientRects()] : [];
    const end = parts.length ? parts[parts.length - 1] : card._line.getBoundingClientRect();
    return { card, anchor, end, want: (end.top - box.top) / zoom };
  }).sort((a, b) => a.want - b.want);
  let below = 0;
  const width = box.width / zoom;
  placed.forEach(({ card, anchor, end, want }) => {
    const bubble = card._line.getBoundingClientRect();
    const room = Math.max(72, width - (bubble.right - box.left) / zoom - 18);
    const open = card.classList.contains("open");
    const wide = open ? Math.min(width * 0.82, 380) : room;
    const left = width - wide - 4;
    const top = Math.max(want - 4, below);
    card.style.left = `${Math.round(left)}px`;
    card.style.top = `${Math.round(top)}px`;
    card.style.width = `${Math.round(wide)}px`;
    // Stacked by their folded heads: one opened lies over the others, never pushing them away.
    below = top + (card.querySelector(".side-fu-head")?.offsetHeight || card.offsetHeight) + 6;
    // The line: under the words asked about, along their line to the reply's edge - never through the words after
    // them - and on to the card.
    const edge = (bubble.right - box.left) / zoom - 6;
    const x0 = anchor ? (end.left - box.left) / zoom : edge;
    const y0 = anchor ? (end.bottom - box.top) / zoom + 1 : (bubble.top - box.top) / zoom + 12;
    const x2 = left;
    const y2 = top + 12;
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    const bend = Math.max(10, (x2 - edge) / 2);
    path.setAttribute("d", `M ${x0} ${y0} L ${edge} ${y0} C ${edge + bend} ${y0}, ${x2 - bend} ${y2}, ${x2} ${y2}`);
    path.setAttribute("class", open ? "open" : "");
    lines.appendChild(path);
  });
}
function sideFollowUpCard(line, about, question, answer = "", ident = "", range = null) {
  const card = document.createElement("div");
  card.className = "side-followup";
  card.dataset.id = ident;
  card._line = line;
  card._anchor = sideAnchor(line, about, range);
  card.innerHTML = `<button type="button" class="side-fu-head" aria-expanded="false"><span class="side-fu-mark">?</span>
      <span class="side-fu-question chat-message"></span></button>
    <div class="side-fu-open" hidden><div class="side-fu-about chat-message"></div><div class="side-fu-body chat-message"></div>
      <button type="button" class="side-fu-delete" title="Delete this follow-up">×</button></div>`;
  card.querySelector(".side-fu-question").textContent = question;
  card.querySelector(".side-fu-about").textContent = about ? `“${about.slice(0, 80)}”` : "Whole reply";
  card.querySelector(".side-fu-body").textContent = answer || "thinking…";
  const head = card.querySelector(".side-fu-head");
  // Folded to its question; pressed, opened to its answer over the reply - pressed again, folded.
  head.onclick = (event) => {
    event.stopPropagation();
    const open = !card.classList.contains("open");
    card.classList.toggle("open", open);
    card.querySelector(".side-fu-open").hidden = !open;
    head.setAttribute("aria-expanded", String(open));
    card._anchor?.classList.toggle("lit", open);
    sideLayoutAsked();
  };
  card.querySelector(".side-fu-delete").onclick = (event) => {
    event.stopPropagation();
    card.remove();
    const mark = card._anchor;
    if (mark && mark.isConnected) mark.replaceWith(...mark.childNodes);
    sideLayoutAsked();
    if (card.dataset.id) api.post("/api/chat/followup/delete", { id: card.dataset.id }).catch(() => {});
  };
  (line.closest?.("#side-notes-log") || sideLogFor(line)).appendChild(card);   // in the log of what it asks about
  sideLayoutAskedSoon();
  return card;
}
function head_open(card) {
  const head = card.querySelector(".side-fu-head");
  if (head && !card.classList.contains("open")) head.click();
}
function sideAskForm(line, about) {
  line.querySelector(".side-fu-form")?.remove();
  const asked = `what is ${about || "this"}`;
  const form = document.createElement("form");
  form.className = "side-fu-form";
  form.innerHTML = `<input type="text" autocomplete="off"><button type="submit" class="small">Ask</button>
    <button type="button" class="small secondary" title="Cancel">×</button>`;
  const input = form.querySelector("input");
  input.placeholder = `${asked.slice(0, 60)}  (Tab to fill in)`;
  input.addEventListener("keydown", (event) => {
    if (event.key === "Tab" && !event.shiftKey && !input.value.trim()) { event.preventDefault(); input.value = asked; }
    if (event.key === "Escape") form.remove();
  });
  form.querySelector("button[type=button]").onclick = () => form.remove();
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const question = input.value.trim() || asked;
    form.remove();
    const card = sideFollowUpCard(line, about, question, "", "", line._askRange || null);
    line._askRange = null;
    head_open(card);                             // its answer, opened as it comes
    try {
      const said = await api.post("/api/chat/followup", { message_id: line.dataset.message || line.dataset.id || "",
        note: line.dataset.note || "", about, question });
      card.dataset.id = said.id || "";
      card.querySelector(".side-fu-body").textContent = said.answer || "";
    } catch (err) {
      card.querySelector(".side-fu-body").textContent = `Error: ${err.message}`;
    }
    sideLayoutAsked();
  });
  line.appendChild(form);
  input.focus({ preventScroll: true });
}
function sideAskPick() {
  document.querySelector(".side-ask")?.remove();
  const picked = window.getSelection();
  const text = picked ? picked.toString().trim() : "";
  if (!text || !picked.rangeCount) return;
  const range = picked.getRangeAt(0);
  const node = range.commonAncestorContainer;
  // WHAT THE AGENT TOLD OF ITSELF TOO (the user, 2026-11-17: "recommended content 好像不能ask about?"): a
  // notification, a summary, a recommendation - by its message, or by the notification it said.
  const line = (node.nodeType === 1 ? node : node.parentElement)?.closest(".side-msg.agent");
  if (!line || !(line.dataset.message || line.dataset.id || line.dataset.note)) return;
  const whole = text === line.textContent.trim();
  const at = range.getBoundingClientRect();
  const button = document.createElement("button");
  button.type = "button";
  button.className = "small side-ask";
  button.textContent = "Ask about";
  button.onmousedown = (event) => event.preventDefault();
  const asked = whole ? null : range.cloneRange();
  button.onclick = () => { button.remove(); line._askRange = asked; sideAskForm(line, whole ? "" : text.slice(0, 300)); };
  button.style.visibility = "hidden";
  document.body.appendChild(button);
  // RIGHT BY WHAT WAS PICKED (the user, 2026-11-17: "ask about 按钮离的和选中text不够近"): just above its first line,
  // by the button's own height - under its last where there is no room above; in the page's pixels, its zoom taken off.
  const room = button.getBoundingClientRect();
  const zoom = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
  const left = Math.max(4, Math.min(window.innerWidth - room.width - 4, at.left));
  const top = at.top - room.height - 4 >= 4 ? at.top - room.height - 4 : at.bottom + 4;
  button.style.left = `${left / zoom}px`;
  button.style.top = `${top / zoom}px`;
  button.style.visibility = "";
}

// The drawer's own window (2026-11-24): the drawer alone, never the chat.
if (SIDE_DRAWER_PAGE) sideDrawerPageBoot();
sideTrailWatch();
if (NOTES_SOLO) {
  document.documentElement.classList.add("notes-solo");
  document.body.classList.add("notes-solo");
  // The agent's name in it: the listener knows the agent's own windows by it.
  document.title = "Waiting notifications - Personal Agent WaterMelon";
  $("#notes-page").hidden = false;
  // DOWN THE WHOLE RIGHT SIDE OF THE SCREEN, measured by the page, in the window's own units - unless
  // the desktop put it there itself, before it was ever seen ("placed": moved here again, it jumped).
  if (!new URLSearchParams(location.search).get("placed")) try {
    const w = Math.min(460, screen.availWidth), h = screen.availHeight;
    window.resizeTo(w, h);
    window.moveTo((screen.availLeft || 0) + screen.availWidth - w, screen.availTop || 0);
  } catch (_err) { /* a browser that does not let it: left as it opened */ }
  renderNotes(true);
  loadNotes(true);
  sideLoad();
  sideGrip();
  sideActionsLoad();                               // the Approvals tab's count, at once
  // Play open when the panel was drawn again for a new language: open again, where the walker stood.
  try {
    if (sessionStorage.getItem("playOpenAgain")) {
      sessionStorage.removeItem("playOpenAgain");
      setTimeout(() => { if (typeof playOpen === "function" && !(typeof play !== "undefined" && play.on)) playOpen(); }, 400);
    }
  } catch (_err) { /* left closed */ }
  sideZoom();
  const box = $("#side-input");
  const fit = () => {
    if (!box) return;
    // As tall as its words, to the most it may be - a bar only past that.
    const top = box.scrollTop;
    box.style.height = "auto";
    const want = Math.max(SIDE_INPUT.least, Math.min(box.scrollHeight, SIDE_INPUT.grows));
    box.style.height = `${want}px`;
    box.style.overflowY = box.scrollHeight > want + 1 ? "auto" : "hidden";
    // THE LINE BEING WRITTEN KEPT IN SIGHT (the user, 2026-11-29: "用ctrl shift换行，没有自动跟随到我最底下的行"): its height set
    // again lost where the box was scrolled to - put back, and to the end when the caret is there.
    box.scrollTop = box.selectionEnd >= box.value.length ? box.scrollHeight : top;
  };
  sideInputFit(box, fit);
  $("#side-compose")?.addEventListener("submit", (event) => {
    event.preventDefault();
    const text = box.value.trim();
    if (!text && !sideFiles.length) return;
    box.value = "";
    fit();
    sideSend(text);
  });
  // A CHAT OF ITS OWN, IN A WINDOW OF ITS OWN (ui/desktop.py chat_pop; the user, 2026-12-06: "一个新的、分开的对话").
  $("#side-chat-pop")?.addEventListener("click", () => {
    api.post("/api/side/chat_pop", { show: true }).catch((err) => toast(err.message, "error"));
  });
  sideBarWidth();
  // FILES AND PICTURES: "+", pasted, dropped on the panel.
  $("#side-attach")?.addEventListener("click", () => $("#side-file")?.click());
  $("#side-file")?.addEventListener("change", (event) => {
    [...(event.target.files || [])].forEach((one) => sideAttach(one));
    event.target.value = "";
  });
  document.addEventListener("paste", (event) => {
    const files = [...((event.clipboardData && event.clipboardData.files) || [])];
    if (!files.length) return;                      // words pasted stay words
    event.preventDefault();
    files.forEach((one) => sideAttach(one));
  });
  document.addEventListener("dragover", (event) => {
    if ([...(event.dataTransfer?.types || [])].includes("Files")) {
      event.preventDefault();
      document.body.classList.add("side-dropping");
    }
  });
  document.addEventListener("dragleave", (event) => {
    if (!event.relatedTarget) document.body.classList.remove("side-dropping");
  });
  document.addEventListener("drop", (event) => {
    document.body.classList.remove("side-dropping");
    const files = [...(event.dataTransfer?.files || [])];
    if (!files.length) return;
    event.preventDefault();
    files.forEach((one) => sideAttach(one));
  });
  // QUICK, THEN SLOW - AS THE CHAT (the user, 2026-11-16: "我说的quick/slow是和chat一样的，quick mode, 可以支持slow mode慢慢弄"):
  // a short answer at once, the full agent's after it when it has more - no choosing between them.
  // A PICTURE SEEN LARGER: a press or Esc closes it.
  sideViewSetUp();
  // ASK ABOUT: words selected in an answer.
  document.addEventListener("mouseup", () => setTimeout(sideAskPick, 0));
  // WHAT IS IN FRONT, kept up while the panel is seen.
  sideFront();
  sideEvery(sideFront, SIDE_FRONT_MS, true);
  // TOUCHED: the desktop leaves a panel a notification opened where it is once the user has used it.
  let touchedAt = 0;
  const touched = () => {
    sideLooked();                                  // pressed or typed in: what it shows is seen
    if (Date.now() - touchedAt < 10000) return;
    touchedAt = Date.now();
    api.post("/api/side/touched", {}).catch(() => {});
  };
  document.addEventListener("pointerdown", touched, true);
  document.addEventListener("keydown", touched, true);
  document.addEventListener("wheel", () => sideLooked(), { capture: true, passive: true });
  box?.addEventListener("input", fit);
  $("#side-visual-close")?.addEventListener("click", () => sideHideView());
  sideLeftWatch();                                   // a drawer out at the panel's left, shut when it is narrowed
  $("#side-replying-off")?.addEventListener("click", () => { sideReplyTo(""); sideChatAbout(null); });
  box?.addEventListener("keydown", (event) => {
    // SHIFT+ENTER A NEW LINE, MADE HERE (the user, 2026-11-20: "sidebar的chat, 其实是可以的，只是mac不行"): the Mac's
    // panel did not put it in by itself - the line is put in at the caret by the page, the same on every system.
    if (event.key === "Enter" && event.shiftKey && !event.isComposing && event.keyCode !== 229) {
      event.preventDefault();
      // As typing puts it in: the caret's line scrolled into sight, and Undo takes it back (2026-11-29) - else put in here.
      if (!(document.execCommand && document.execCommand("insertText", false, "\n"))) {
        box.setRangeText("\n", box.selectionStart, box.selectionEnd, "end");
        box.dispatchEvent(new Event("input", { bubbles: true }));    // grown to it (fit), as typing would
      }
      return;
    }
    // Not while a Chinese word is being made - on a Mac, said by key code 229 (2026-11-20: "对mac也要支持").
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
      event.preventDefault();
      $("#side-compose").requestSubmit();
    }
  });
  // TOLD, NOT ASKING (api/side_events.py; the user, 2026-11-16: quick, and not slowing the computer): the
  // list drawn again the moment it changes; looked at besides only once a minute, should the line drop.
  notesListen();
  // THE ACHIEVEMENTS MET WHILE NO PANEL LISTENED (as the application started): popped once it is up (achievements.js).
  if (typeof achievementsPopups === "function") setTimeout(achievementsPopups, 4000);
  sideEvery(() => { if (!document.hidden) { loadNotes(); sideActionsLoad(); } }, NOTES_LOOK_MS, true);
  window.addEventListener("focus", () => { loadNotes(); sideActionsLoad(); });
  // THE KEYS IN THE BOX WHEN THE PANEL COMES TO THE FRONT (the user, 2026-11-17: "第一次按钮expand, 焦点会在search上"): its
  // host gives the page the keys as its window is activated, and with nothing chosen yet they went to the first
  // button, the search's - the box has them instead. Not when the user pressed something of the panel's.
  let sidePressedAt = 0;
  document.addEventListener("pointerdown", () => { sidePressedAt = Date.now(); }, true);
  window.addEventListener("focus", () => setTimeout(() => {
    if (Date.now() - sidePressedAt < 400) return;
    const now = document.activeElement;
    // ANY OF THE HEAD'S BUTTONS (the user, 2026-11-20: "打开sidebar之后焦点自动回到Play上（显示play这个字)" - the first button
    // is Play's now, and the keys went to it): the box has them, or the world while Play is open.
    if (!now || now === document.body || now.id === "side-search-open" || (now.closest && now.closest(".side-head-buttons"))) sideKeysHome();
  }, 30));
  // SLID BACK IN: what waits now, at once.
  // UNCOVERED AGAIN (another window over it, then not - WebView2 calls that hidden): what waits looked at, nothing drawn
  // again nor moved (the user, 2026-11-17: "现在好像会自动刷新view(chat的), 不需要自动刷新").
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { loadNotes(); sideFront(); } });
  // ITS LINKS IN THE USER'S OWN BROWSER, not a window of the panel's own (kept off the screen, signed in
  // nowhere: "open the page 弹出来的google chrome没法显示").
  document.addEventListener("click", async (event) => {
    const link = event.target.closest && event.target.closest("#notes-page a[href^='http']");
    if (!link) return;
    event.preventDefault();
    let said = null;
    try { said = await api.post("/api/notifications/open_link", { url: link.href }); } catch (_err) { said = null; }
    if (!said || !said.opened) window.open(link.href, "_blank", "noopener");
  });
  document.addEventListener("click", (event) => {
    const at = event.target.closest && event.target.closest("#notes-page button, #side-quick button");
    if (!at) return;
    if (at.id === "notes-close") { closeNotes(); return; }
    if (at.id === "side-pin") { sidePinned(at.getAttribute("aria-pressed") !== "true"); return; }
    if (at.dataset.notesReplyto) { sideReplyTo(at.dataset.notesReplyto); return; }
    if (at.dataset.notesOpen) {
      const id = at.dataset.notesOpen;
      if (notesState.open.has(id)) notesState.open.delete(id); else notesState.open.add(id);
      renderNotes(true);
      return;
    }
    if (at.dataset.notesGo) {
      api.post("/api/notifications/go_to", { id: at.dataset.notesGo })
        .then((said) => { if (!said.opened) toast("Open the report from the agent's window - it could not be opened from here.", "error"); })
        .catch((err) => toast(err.message, "error"));
      return;
    }
    if (at.dataset.notesAct) sideQuickAnswer(at.dataset.notesAct, at.dataset.key);
  });
  document.addEventListener("submit", (event) => {
    const form = event.target.closest && event.target.closest("[data-notes-reply]");
    if (!form) return;
    event.preventDefault();
    const text = form.querySelector("textarea").value.trim();
    const row = notesRow(form.dataset.notesReply);
    const action = row && (row.actions || []).find((one) => one.writes);
    if (text && action) notesAnswer(row.id, action, { text });
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && $("#side-larger") && !$("#side-larger").hidden) { $("#side-larger").hidden = true; return; }
    // A DRAWER OPEN: Esc shuts it, the panel stays (the user, 2026-11-24: drawers out at the panel's left).
    if (event.key === "Escape" && sideDrawerNow && SIDE_POP_DRAWERS.has(sideDrawerNow)
        && (sideApart.on || !($("#side-visual") || {}).hidden)) {
      sideHideView();
      return;
    }
    if (event.key === "Escape" && !event.target.closest(".notes-reply, .side-fu-form")) closeNotes();
    const box = event.target.closest && event.target.closest(".notes-reply textarea");
    if (box && event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
      event.preventDefault();
      box.form.requestSubmit();
    }
  });
  document.addEventListener("input", (event) => {
    if (event.target.id !== "notes-q") return;
    notesState.q = event.target.value.trim().toLowerCase();
    renderNotes(true);
  });
}
