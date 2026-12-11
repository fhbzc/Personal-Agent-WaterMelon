/* FIND IN THE MAIN PANEL (the user, 2026-12-06: "你的main panel要支持搜索(ctrl + F弹出搜索框)"): Ctrl+F (Cmd+F on a Mac)
   opens a box at the top right; what is typed is found in the words shown now - the open tab, the report's frame too -
   letters of any case, every match marked and the one it is on marked more strongly and brought into view; Enter or F3
   the next, Shift+Enter or Shift+F3 the one before, Esc shuts it and the marks go. A box's own words are never searched,
   nor what is hidden. Marked with the CSS Custom Highlight API: the page itself is never changed. */
"use strict";

(function () {
  const said = (label) => (window.interfaceLanguage?.lookUp?.(label)) || label;
  const MOST = 2000;                                   // marks at most - more and the count says "2000+"
  const SKIP = new Set(["SCRIPT", "STYLE", "NOSCRIPT", "TEXTAREA", "INPUT", "SELECT", "OPTION", "TEMPLATE", "SVG"]);
  const marks = typeof CSS !== "undefined" && CSS.highlights && typeof Highlight === "function";

  const bar = document.createElement("div");
  bar.id = "find-bar";
  bar.className = "find-bar";
  bar.hidden = true;
  bar.setAttribute("role", "search");
  bar.innerHTML = `
    <input type="search" class="find-box" autocomplete="off" spellcheck="false">
    <span class="find-count muted" aria-live="polite"></span>
    <button type="button" class="find-step" data-find-step="-1" aria-label="">&#8593;</button>
    <button type="button" class="find-step" data-find-step="1" aria-label="">&#8595;</button>
    <button type="button" class="find-shut" aria-label="">&#10005;</button>`;
  const box = bar.querySelector(".find-box");
  const count = bar.querySelector(".find-count");
  const words = {
    box: "Find in this page", before: "The one before (Shift+Enter)", next: "The next (Enter)", shut: "Close (Esc)",
    none: "Not found",
  };
  function label() {
    box.placeholder = said(words.box);
    box.setAttribute("aria-label", said(words.box));
    for (const [selector, key] of [['[data-find-step="-1"]', "before"], ['[data-find-step="1"]', "next"],
      [".find-shut", "shut"]]) {
      const one = bar.querySelector(selector);
      one.title = said(words[key]);
      one.setAttribute("aria-label", said(words[key]));
    }
  }

  let found = [];                                      // [{range, doc}]
  let at = -1;
  let soon = 0;

  // The documents searched: the page, and each frame of the same origin shown in it (the report's).
  function documents() {
    const out = [document];
    for (const frame of document.querySelectorAll("iframe")) {
      try {
        if (frame.contentDocument && frame.contentDocument.body && shown(frame)) out.push(frame.contentDocument);
      } catch (_err) { /* another origin's: not ours to search */ }
    }
    return out;
  }
  function shown(element) {
    if (typeof element.checkVisibility === "function") {
      return element.checkVisibility({ checkOpacity: false, checkVisibilityCSS: true });
    }
    return element.getClientRects().length > 0;
  }
  function styled(doc) {
    if (doc.getElementById("find-marks")) return;
    const style = doc.createElement("style");
    style.id = "find-marks";
    style.textContent = "::highlight(pa-find){background:rgba(255,196,0,.45);color:inherit}"
      + "::highlight(pa-find-now){background:#ff8a00;color:#000}";
    (doc.head || doc.documentElement).appendChild(style);
  }
  function clear() {
    for (const doc of documents()) {
      const win = doc.defaultView;
      if (win && win.CSS && win.CSS.highlights) {
        win.CSS.highlights.delete("pa-find");
        win.CSS.highlights.delete("pa-find-now");
      }
    }
  }

  function search(keepPlace = false) {
    const wanted = box.value.trim().toLowerCase();
    const before = found[at] ? found[at].range : null;
    clear();
    found = [];
    at = -1;
    if (!wanted) {
      count.textContent = "";
      return;
    }
    for (const doc of documents()) {
      const walker = doc.createTreeWalker(doc.body, NodeFilter.SHOW_TEXT, {
        acceptNode(node) {
          const parent = node.parentElement;
          if (!parent || !node.nodeValue || !node.nodeValue.trim()) return NodeFilter.FILTER_REJECT;
          if (parent.closest("#find-bar")) return NodeFilter.FILTER_REJECT;
          for (let up = parent; up && up !== doc.body; up = up.parentElement) {
            if (SKIP.has(up.tagName.toUpperCase())) return NodeFilter.FILTER_REJECT;
          }
          return shown(parent) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT;
        },
      });
      for (let node = walker.nextNode(); node && found.length < MOST; node = walker.nextNode()) {
        const text = node.nodeValue.toLowerCase();
        for (let from = text.indexOf(wanted); from >= 0 && found.length < MOST; from = text.indexOf(wanted, from + wanted.length)) {
          const range = doc.createRange();
          range.setStart(node, from);
          range.setEnd(node, from + wanted.length);
          found.push({ range, doc });
        }
      }
    }
    if (marks) {
      for (const doc of documents()) {
        const win = doc.defaultView;
        if (!win || !win.CSS || !win.CSS.highlights) continue;
        const mine = found.filter((one) => one.doc === doc).map((one) => one.range);
        if (!mine.length) continue;
        styled(doc);
        win.CSS.highlights.set("pa-find", new win.Highlight(...mine));
      }
    }
    if (!found.length) {
      count.textContent = said(words.none);
      return;
    }
    // Typed on, or the page changed under it: the match where it was, else the first in view, else the first.
    let first = 0;
    if (keepPlace && before) {
      const same = found.findIndex((one) => one.range.startContainer === before.startContainer
        && one.range.startOffset === before.startOffset);
      if (same >= 0) first = same;
    } else {
      const inView = found.findIndex((one) => {
        const rect = one.range.getBoundingClientRect();
        return one.doc === document && rect.bottom > 0 && rect.top < window.innerHeight;
      });
      if (inView >= 0) first = inView;
    }
    go(first, !keepPlace);
  }

  function go(index, bring = true) {
    if (!found.length) return;
    at = (index + found.length) % found.length;
    const now = found[at];
    if (marks) {
      for (const doc of documents()) doc.defaultView?.CSS?.highlights?.delete("pa-find-now");
      const win = now.doc.defaultView;
      if (win && win.CSS && win.CSS.highlights) win.CSS.highlights.set("pa-find-now", new win.Highlight(now.range));
    }
    count.textContent = `${at + 1}/${found.length}${found.length >= MOST ? "+" : ""}`;
    if (bring) {
      const host = now.range.startContainer.parentElement;
      if (host) host.scrollIntoView({ block: "center", inline: "nearest" });
      if (now.doc !== document) {
        const frame = [...document.querySelectorAll("iframe")].find((one) => {
          try { return one.contentDocument === now.doc; } catch (_err) { return false; }
        });
        if (frame) frame.scrollIntoView({ block: "nearest" });
      }
    }
  }

  function open() {
    if (!bar.isConnected) document.body.appendChild(bar);
    label();
    const picked = String(window.getSelection?.() || "").trim();
    if (picked && picked.length <= 100 && !picked.includes("\n")) box.value = picked;
    bar.hidden = false;
    box.focus();
    box.select();
    search();
  }
  function shut() {
    bar.hidden = true;
    clearTimeout(soon);
    soon = 0;
    clear();
    found = [];
    at = -1;
  }

  box.addEventListener("input", () => {
    clearTimeout(soon);
    soon = setTimeout(() => { soon = 0; search(); }, 120);
  });
  box.addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      event.preventDefault();
      if (soon) { clearTimeout(soon); soon = 0; search(); }
      go(at + (event.shiftKey ? -1 : 1));
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      shut();
    }
  });
  bar.addEventListener("click", (event) => {
    const step = event.target.closest("[data-find-step]");
    if (step) go(at + Number(step.dataset.findStep));
    else if (event.target.closest(".find-shut")) shut();
  });

  // Ctrl+F / Cmd+F, and F3, anywhere in the page - the browser's own find never opens over it.
  function keys(event) {
    const find = (event.ctrlKey || event.metaKey) && !event.altKey && String(event.key).toLowerCase() === "f";
    if (find) {
      event.preventDefault();
      event.stopPropagation();
      // Pressed again, it shuts (the user, 2026-12-08: "ctrl + F 打开搜索框，再一次要关闭").
      if (bar.hidden || !bar.isConnected) open();
      else shut();
    } else if (event.key === "F3") {
      event.preventDefault();
      if (bar.hidden) open();
      else go(at + (event.shiftKey ? -1 : 1));
    } else if (event.key === "Escape" && !bar.hidden && event.target === document.body) {
      shut();
    }
  }
  document.addEventListener("keydown", keys, true);
  // The report's frame takes the keys while it is pressed in: Ctrl+F there too.
  function watchFrames() {
    for (const frame of document.querySelectorAll("iframe")) {
      if (frame.dataset.findKeys) continue;
      frame.dataset.findKeys = "1";
      const hook = () => {
        try { frame.contentDocument?.addEventListener("keydown", keys, true); } catch (_err) { /* another origin's */ }
      };
      frame.addEventListener("load", hook);
      hook();
    }
  }
  watchFrames();

  // Another tab opened, a list grown: found again where it was, while the box is out.
  new MutationObserver((records) => {
    if (records.every((one) => bar.contains(one.target))) return;    // its own count changing
    watchFrames();
    if (bar.hidden || !box.value.trim()) return;
    clearTimeout(soon);
    soon = setTimeout(() => { soon = 0; search(true); }, 300);
  }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ["hidden", "class"] });

  window.paFind = { open, shut, search, state: () => ({ count: found.length, at }) };
})();
