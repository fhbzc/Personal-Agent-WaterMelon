/* EVERY HINT THAT NAMES A PLACE OPENS IT (the user, 2026-12-03: "你所有的提示，尽可能能给链接弹出来的就弹出来。比如一开始那个
   add model的提示，最好有链接直接弹add model的那个panel").

   A place named in words - "Settings > General > Models", "设置 > 通用 > 模型", "Settings > Privacy" - wherever it is
   shown (the side panel's chat, notifications, cards and bars; the main window's chat) becomes a link; pressed, the
   main window opens at that tab and view, the part pressed open where there is one (Add a model's form), the place
   lit. From the side panel through /api/instruction/open (the main window opened signed in, app.js "#show="); in the
   main window, here. Loaded before app.js, notes.js and chat.js; their own functions called only when they are there. */

/* The places, the longest names first. `words`: each name as its parts (any of > › → ＞ » / between them, any case);
   `view`: the Settings view; `selector`: the place lit; `press`: what is pressed open first. */
const GOTO_PLACES = [
  { key: "models", tab: "settings", view: "general", selector: "#models-card", press: "#model-add-open",
    words: [["Settings", "General", "Models"], ["Settings", "Models"], ["设置", "通用", "模型"], ["设置", "常规", "模型"],
      ["设置", "模型"]] },
  { key: "play", tab: "settings", view: "modules", selector: '[data-module="module_play_world_enabled"]',
    words: [["Settings", "Functions", "Play"], ["Settings", "Modules", "Play world"], ["Settings", "Modules", "Play"],
      ["设置", "功能", "Play"], ["设置", "功能", "游戏"], ["设置", "模块", "Play world"]] },
  { key: "general", tab: "settings", view: "general", selector: "#models-card",
    words: [["Settings", "General"], ["设置", "通用"], ["设置", "常规"]] },
  { key: "display", tab: "settings", view: "display", selector: "#display-settings-card",
    words: [["Settings", "Display"], ["设置", "显示"]] },
  { key: "functions", tab: "settings", view: "modules", selector: "#modules-card",
    words: [["Settings", "Functions"], ["Settings", "Modules"], ["设置", "功能"], ["设置", "模块"]] },
  { key: "privacy", tab: "settings", view: "privacy", selector: "#privacy-card",
    words: [["Settings", "Privacy"], ["设置", "隐私"]] },
  { key: "accounts", tab: "settings", view: "accounts", selector: "#accounts-card",
    words: [["Settings", "Accounts"], ["设置", "账号"], ["设置", "帐号"]] },
  { key: "shortcuts", tab: "settings", view: "shortcuts", selector: "#shortcuts-card",
    words: [["Settings", "Shortcuts"], ["设置", "快捷键"]] },
  // ITS CHART, ON THE USAGE VIEW (the old Usage view deleted, its Functions named Usage - the user, 2026-12-22).
  { key: "usage", tab: "settings", view: "modules", selector: "#dbg-tokens",
    words: [["Settings", "Usage"], ["设置", "用量"]] },
];
const GOTO_BY_KEY = Object.fromEntries(GOTO_PLACES.map((one) => [one.key, one]));
/* Between the parts: > (escaped too), ›, →, ＞, », / - spaced or not. */
const GOTO_GAP = "\\s*(?:&gt;|>|›|→|＞|»|/)\\s*";
const GOTO_FIND = (() => {
  const names = [];
  GOTO_PLACES.forEach((one) => one.words.forEach((parts) => names.push({ key: one.key,
    source: parts.map((part) => part.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/ /g, "\\s+")).join(GOTO_GAP),
    length: parts.join(" ").length })));
  names.sort((a, b) => b.length - a.length);
  return { names, all: new RegExp(names.map((one) => `(${one.source})`).join("|"), "gi") };
})();

/* Where in `text` a place is named: [{ index, length, key }] - never one inside "System Settings" (the computer's own). */
function gotoFound(text) {
  const out = [];
  const plain = String(text || "");
  GOTO_FIND.all.lastIndex = 0;
  for (const found of plain.matchAll(GOTO_FIND.all)) {
    const which = found.slice(1).findIndex((part) => part !== undefined);
    if (which < 0) continue;
    const before = plain.slice(Math.max(0, found.index - 8), found.index);
    if (/system\s*$/i.test(before) || /系统\s*$/.test(before)) continue;
    out.push({ index: found.index, length: found[0].length, key: GOTO_FIND.names[which].key });
  }
  return out;
}

function gotoButtonHtml(key, wordsHtml) {
  return `<button type="button" class="link goto-link" data-goto="${key}">${wordsHtml}</button>`;
}

/* IN MADE HTML: each place named in its words (never inside a tag, a link or a button) a link. */
function gotoLinkify(html) {
  let inside = 0;
  return String(html || "").split(/(<[^>]+>)/).map((part) => {
    if (part.startsWith("<")) {
      if (/^<(a|button)\b/i.test(part)) inside += 1;
      else if (/^<\/(a|button)>/i.test(part)) inside = Math.max(0, inside - 1);
      return part;
    }
    if (inside || !part) return part;
    const found = gotoFound(part);
    if (!found.length) return part;
    let out = "", at = 0;
    for (const one of found) {
      out += part.slice(at, one.index) + gotoButtonHtml(one.key, part.slice(one.index, one.index + one.length));
      at = one.index + one.length;
    }
    return out + part.slice(at);
  }).join("");
}

/* IN AN ELEMENT ALREADY DRAWN (the main window's chat writes its words as text): its words' places made links. */
function gotoLinkifyElement(element) {
  if (!element) return;
  const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (!node.parentElement || node.parentElement.closest("a, button, textarea, input, code, pre")) continue;
    if (gotoFound(node.nodeValue).length) nodes.push(node);
  }
  nodes.forEach((node) => {
    const text = node.nodeValue;
    const made = document.createDocumentFragment();
    let at = 0;
    for (const one of gotoFound(text)) {
      if (one.index > at) made.append(document.createTextNode(text.slice(at, one.index)));
      const button = document.createElement("button");
      button.type = "button";
      button.className = "link goto-link";
      button.dataset.goto = one.key;
      button.textContent = text.slice(one.index, one.index + one.length);
      made.append(button);
      at = one.index + one.length;
    }
    if (at < text.length) made.append(document.createTextNode(text.slice(at)));
    node.replaceWith(made);
  });
}

/* A PLACE OPENED: here in the main window; from the side panel, the main window opened at it. */
function gotoOpen(key, words = "") {
  const place = GOTO_BY_KEY[key];
  if (!place) return;
  if (!document.getElementById("tabs")) {
    api.post("/api/instruction/open", { tab: place.tab, selector: place.selector, words, view: place.view || "",
      press: place.press || "" }).catch((err) => { if (typeof toast === "function") toast(err.message, "error"); });
    return;
  }
  gotoHere(place.tab, place.selector, words, place.view, place.press);
}
/* In the main window: the tab, its view, the part pressed open, the place lit. */
function gotoHere(tab, selector, words = "", view = "", press = "") {
  if (tab) document.querySelector(`#tabs button[data-tab="${CSS.escape(tab)}"]`)?.click();
  setTimeout(() => {
    if (view && typeof settingsView === "function") settingsView(view);
    if (press) {
      let pressed = null;
      try { pressed = document.querySelector(press); } catch (_err) { pressed = null; }
      if (pressed && !pressed.hidden && pressed.offsetParent) pressed.click();
    }
    setTimeout(() => {
      let element = null;
      try { element = selector ? document.querySelector(selector) : null; } catch (_err) { element = null; }
      if (element && /^(INPUT|SELECT)$/.test(element.tagName)) element = element.closest("label") || element;
      if (press === "#model-add-open") element = document.querySelector("#auth-form:not([hidden])") || element;
      if (element && typeof instrLight === "function") instrLight(element, words);
      else element?.scrollIntoView({ block: "center", behavior: "smooth" });
    }, 250);
  }, 350);
}
document.addEventListener("click", (event) => {
  const link = event.target.closest && event.target.closest("[data-goto]");
  if (!link) return;
  event.preventDefault();
  gotoOpen(link.dataset.goto);
});
