/* A RIGHT-CLICK MENU WHERE THE WINDOW HAS NONE (the user, 2026-11-16: "你现在那些summary, 要能选中并且右键，支持复制什么的"):
   the agent's own windows (the side panel, the report - pywebview's WebView2) have the browser's menu turned off, so a
   right-click did nothing. In them only - a page in the user's own browser keeps the browser's menu - one of the
   page's own: Copy what is selected, Copy the message pressed on, Select it, and - on an answer of the agent's in the
   side panel - Ask about what is selected (notes.js sideAskForm). */
(() => {
  let menu = null;
  const ours = () => Boolean(window.pywebview);           // the agent's own window, not the user's browser
  const close = () => { if (menu) { menu.remove(); menu = null; } };

  async function copy(text) {
    if (!text) return;
    try { await navigator.clipboard.writeText(text); return; } catch (_err) { /* the old way, then */ }
    const box = document.createElement("textarea");
    box.value = text;
    box.style.cssText = "position:fixed;left:-9999px;top:0";
    document.body.appendChild(box);
    box.select();
    try { document.execCommand("copy"); } catch (_err) { /* nothing more to try */ }
    box.remove();
  }

  // WHAT IS ON THE CLIPBOARD, AS WORDS: in the agent's own window read by the application (WebView2 would ask the user
  // for leave to read it), else by the page.
  async function clipboardWords() {
    try {
      const response = await fetch("/api/clipboard/text", { method: "POST", credentials: "same-origin",
        headers: { "Content-Type": "application/json" }, body: "{}" });
      if (response.ok) return String((await response.json()).text || "");
    } catch (_err) { /* the page's own way, then */ }
    try { return await navigator.clipboard.readText(); } catch (_err) { return ""; }
  }

  // A BOX TYPED IN (the user, 2026-12-06: "message you agent怎么右键没有copy/past什么的"): the window has no menu of its
  // own, so this one - Cut, Copy, Paste, Select all - on what is chosen in it, as a browser's would.
  function boxItems(box) {
    const field = /^(INPUT|TEXTAREA)$/.test(box.tagName);
    const chosen = () => field ? box.value.slice(box.selectionStart || 0, box.selectionEnd || 0)
      : String(window.getSelection ? window.getSelection() : "");
    const locked = Boolean(box.readOnly || box.disabled);
    const put = (text) => {
      box.focus();
      // As typed: the box's own undo and its input event (its height fitted, a mention looked up).
      if (!document.execCommand("insertText", false, text) && field) {
        const at = box.selectionStart || 0;
        box.setRangeText(text, at, box.selectionEnd || at, "end");
        box.dispatchEvent(new Event("input", { bubbles: true }));
      }
    };
    return [
      { label: "Cut", off: locked || !chosen(), run: async () => { await copy(chosen()); put(""); } },
      { label: "Copy", off: !chosen(), run: () => copy(chosen()) },
      { label: "Paste", off: locked, run: async () => { const text = await clipboardWords(); if (text) put(text); } },
      { label: "Select all", off: false, run: () => {
        box.focus();
        if (field) box.select(); else document.execCommand("selectAll");
      } },
    ];
  }

  // A PICTURE SHOWN IN AN ANSWER, COPIED (the user, 2026-12-21: "右键 ... 要有copy image和open in the directory的选项"):
  // drawn whole onto a canvas, put on the clipboard as a PNG - the kind every program takes - a drawing (svg) on white.
  const PICTURES = ".side-local-picture, .side-md-drawing img, .chat-local-picture, .chat-drawing";
  async function pictureCopied(picture) {
    const most = 4096;
    const wide = picture.naturalWidth || picture.width || 1;
    const tall = picture.naturalHeight || picture.height || 1;
    const scale = Math.min(1, most / Math.max(wide, tall));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(wide * scale));
    canvas.height = Math.max(1, Math.round(tall * scale));
    const paint = canvas.getContext("2d");
    if (/^data:image\/svg/.test(picture.src)) { paint.fillStyle = "#fff"; paint.fillRect(0, 0, canvas.width, canvas.height); }
    paint.drawImage(picture, 0, 0, canvas.width, canvas.height);
    const png = await new Promise((done) => canvas.toBlob(done, "image/png"));
    await navigator.clipboard.write([new ClipboardItem({ "image/png": png })]);
  }
  const told = (words, kind) => { if (typeof toast === "function") toast(words, kind); };
  // One on this computer, shown in its folder (routes.py /api/local/picture/open).
  async function pictureShown(path) {
    const response = await fetch("/api/local/picture/open", { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path, folder: true }) });
    if (!response.ok) throw new Error((await response.json().catch(() => ({}))).error || `${response.status}`);
  }
  function pictureItems(picture) {
    const said = (label) => (window.interfaceLanguage?.lookUp?.(label)) || label;
    const path = picture.dataset.picturePath || "";
    const items = [{ label: "Copy image", off: !picture.complete || !picture.naturalWidth, run: async () => {
      try { await pictureCopied(picture); told(said("Image copied")); } catch (err) { told(String(err.message || err), "error"); }
    } }];
    if (path) items.push({ label: "Show in folder", off: false, run: async () => {
      try { await pictureShown(path); } catch (err) { told(String(err.message || err), "error"); }
    } });
    return items;
  }

  // The piece of the page a right-click is on: a message, a card, a block of words.
  const pieceAt = (target) => target.closest && target.closest(
    ".side-msg, .side-followup, .side-told, .msg, .report-card, .card, .notes-text, p, li, td, pre") || null;

  document.addEventListener("contextmenu", (event) => {
    if (!ours()) return;
    // NONE OVER THE WORLD (the user, 2026-11-19: "在play view下不能右键弹出copy的panel"): a right-click in the Play view
    // opens nothing - neither this menu nor the browser's.
    if (event.target.closest && event.target.closest(".side-play")) { event.preventDefault(); close(); return; }
    const box = event.target.closest && event.target.closest(
      "textarea, input:not([type]), input[type='text'], input[type='search'], input[type='url'], input[type='email'], "
      + "input[type='number'], [contenteditable='true'], [contenteditable='']");
    event.preventDefault();
    close();
    if (box) { draw(boxItems(box), event); return; }
    const picture = event.target.closest && event.target.closest(PICTURES);
    if (picture) { draw(pictureItems(picture), event); return; }
    const picked = String(window.getSelection ? window.getSelection() : "").trim();
    const piece = pieceAt(event.target);
    const answer = piece && piece.matches && piece.matches(".side-msg.agent[data-message]:not(.side-note)") ? piece : null;
    const items = [
      { label: "Copy", off: !picked, run: () => copy(picked) },
      { label: "Copy this message", off: !piece, run: () => copy(piece ? piece.innerText.trim() : "") },
      { label: "Select it", off: !piece, run: () => {
        const range = document.createRange();
        range.selectNodeContents(piece);
        const chosen = window.getSelection();
        chosen.removeAllRanges();
        chosen.addRange(range);
      } },
    ];
    if (answer && typeof sideAskForm === "function") {
      items.push({ label: "Ask about", off: false, run: () => sideAskForm(answer, picked && picked !== answer.innerText.trim()
        ? picked.slice(0, 300) : "") });
    }
    draw(items, event);
  });

  function draw(items, event) {
    const said = (label) => (window.interfaceLanguage?.lookUp?.(label)) || label;
    menu = document.createElement("div");
    menu.className = "page-menu";
    menu.setAttribute("role", "menu");
    items.forEach((one) => {
      const button = document.createElement("button");
      button.type = "button";
      button.setAttribute("role", "menuitem");
      button.textContent = said(one.label);
      button.disabled = one.off;
      button.onmousedown = (press) => press.preventDefault();   // the selection kept
      button.onclick = () => { close(); one.run(); };
      menu.appendChild(button);
    });
    document.body.appendChild(menu);
    // ITS TOP LEFT CORNER WHERE IT WAS PRESSED (the user, 2026-11-17: "右键的位置是panel的左上角"): not pushed along to
    // fit - opened to the left of the pointer (its top right corner there) only where there is no room on its right,
    // above it where there is none below. In the page's own pixels: its zoom (the side panel's) taken off.
    const room = menu.getBoundingClientRect();
    const zoom = parseFloat(getComputedStyle(document.documentElement).zoom) || 1;
    let x = event.clientX;
    let y = event.clientY;
    if (x + room.width > window.innerWidth - 2) x = Math.max(2, x - room.width);
    if (y + room.height > window.innerHeight - 2) y = Math.max(2, y - room.height);
    menu.style.left = `${x / zoom}px`;
    menu.style.top = `${y / zoom}px`;
  }
  document.addEventListener("mousedown", (event) => { if (menu && !menu.contains(event.target)) close(); }, true);
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") close(); }, true);
  window.addEventListener("blur", close);
  document.addEventListener("scroll", close, true);
})();
