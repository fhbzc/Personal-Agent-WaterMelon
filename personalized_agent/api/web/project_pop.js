/* A CARD'S PROJECT IN A WINDOW OF ITS OWN (ui/desktop.py project_pop; the user, 2026-11-26: "那个panel允许拖到左边屏幕上" -
   drawn in the side panel's page it could go no further than the panel's edge). The side panel says which project
   (the "side-project" channel) before it is shown; its head MOVES the window, its edges and corners SIZE it - the desktop
   following the pointer ("鼠标拖动改变
   size之类的"), its words ZOOM ("你的panel要支持缩放") - Ctrl with the wheel, Ctrl +/−/0, kept; its × and Esc hide it,
   the desktop keeping where it was and how large - where it opens next. */
(function projectPopWindow() {
  const title = document.querySelector("#pop-title");
  const body = document.querySelector("#pop-body");
  const words = (text) => {
    try { return (window.interfaceLanguage && window.interfaceLanguage.lookUp(text)) || text; } catch (_err) { return text; }
  };
  const esc = (text) => String(text).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
  // Its picture laid out as the panel lays it (notes.js sideMdHtml): headings, lists, bold.
  // EACH "FIELD: WHAT" LINE A ROW, ITS FIELD PICKED OUT (the user, 2026-11-26: "你的输出structured item 能不能高亮"): a short
  // field name - a few words - then a colon; anything else as before.
  const FIELD = /^([A-Za-z\u4e00-\u9fff][A-Za-z\u4e00-\u9fff' -]{0,28}?)\s*[:：]\s+(.+)$/;
  function fieldRow(line, inline) {
    const found = line.match(FIELD);
    if (!found || found[1].trim().split(/\s+/).length > 4) return "";
    return `<div class="pop-row"><span class="pop-key">${esc(words(found[1].trim()))}</span><span class="pop-value">${inline(found[2])}</span></div>`;
  }
  function mdHtml(md) {
    const inline = (text) => esc(text).replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>").replace(/`([^`]+)`/g, "<code>$1</code>");
    const out = [];
    let list = null, para = [];
    const flush = () => {
      if (para.length) { out.push(`<p>${para.map(inline).join("<br>")}</p>`); para = []; }
      if (list) { out.push(`</${list}>`); list = null; }
    };
    for (const raw of String(md || "").replace(/\r\n/g, "\n").split("\n")) {
      const line = raw.trimEnd();
      const head = line.match(/^(#{1,4})\s+(.*)$/);
      const item = line.match(/^\s*(?:[-*+]|(\d+)[.)])\s+(.*)$/);
      if (!line.trim()) { flush(); continue; }
      if (head) { flush(); const level = Math.min(6, head[1].length + 3); out.push(`<h${level}>${inline(head[2])}</h${level}>`); continue; }
      if (item) {
        if (para.length) { out.push(`<p>${para.map(inline).join("<br>")}</p>`); para = []; }
        const kind = item[1] ? "ol" : "ul";
        if (list !== kind) { if (list) out.push(`</${list}>`); out.push(`<${kind}>`); list = kind; }
        out.push(`<li>${inline(item[2])}</li>`);
        continue;
      }
      if (list) { out.push(`</${list}>`); list = null; }
      const row = fieldRow(line.trim(), inline);
      if (row) {
        if (para.length) { out.push(`<p>${para.map(inline).join("<br>")}</p>`); para = []; }
        out.push(row);
        continue;
      }
      para.push(line.trim());
    }
    flush();
    return out.join("");
  }
  let now = "";
  async function show(id, name) {
    now = String(id || "");
    // ITS NAME ONCE, IN ITS BODY (the user, 2026-11-26: "你的标题显示了两次，你要不就最上面不显示标题 (就写project detail
    // 什么的)"): the head says what the window is.
    title.textContent = words("Project details");
    document.title = "Project - Personal Agent WaterMelon";
    body.textContent = words("Loading…");
    try {
      const response = await fetch(`/api/projects/picture?id=${encodeURIComponent(now)}`, { headers: { Accept: "application/json" } });
      const said = await response.json();
      if (now !== String(id || "")) return;            // another asked for meanwhile
      if (!response.ok) throw new Error(said.error || response.statusText);
      const md = String(said.md || said.summary || "");
      body.innerHTML = md ? mdHtml(md) : `<p>${esc(words("This project has no picture yet."))}</p>`;
    } catch (err) { body.textContent = String((err && err.message) || err); }
  }
  let channel = null;
  try { channel = typeof BroadcastChannel === "function" ? new BroadcastChannel("side-project") : null; } catch (_err) { channel = null; }
  function shut() {
    fetch("/api/side/project_pop", { method: "POST", headers: { "Content-Type": "application/json" },
                                     body: JSON.stringify({ show: false }) }).catch(() => {});
    if (channel) channel.postMessage({ closed: true });
  }
  if (channel) {
    channel.onmessage = (event) => { const said = (event && event.data) || {}; if (said.open) show(said.open, said.title); };
    channel.postMessage({ hello: true });             // made after the panel asked: told which
  }

  // MOVED AND SIZED WHERE THE POINTER REALLY IS (ui/desktop.py window_drag; the user, 2026-11-26: "我现在点击拖动他就会
  // 瞬移位置" - "resize应该是中轴线左右两边都有一些余量"): a press on its head or an edge only says so; the desktop follows
  // the pointer in the screen's own pixels till the button is let go - as the strips just outside its edges do.
  const pressed = (sides) => fetch("/api/side/window_drag", { method: "POST", headers: { "Content-Type": "application/json" },
                                                              body: JSON.stringify({ which: "project", sides }) }).catch(() => {});
  const head = document.querySelector("#pop-head");
  // A HAND ON ITS HEAD, THE CROSS ONLY ONCE IT MOVES (the user, 2026-12-09: "header只有在拖动的时候才会是十字，不然是手形") -
  // on the screen's own coordinates: the window moves under the pointer, the page's stay the same.
  let held = null;
  head.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || event.target.closest("button")) return;      // its ×
    event.preventDefault();
    held = { x: event.screenX, y: event.screenY };
    pressed("move");
  });
  document.addEventListener("pointermove", (event) => {
    if (held && (Math.abs(event.screenX - held.x) > 4 || Math.abs(event.screenY - held.y) > 4)) {
      document.body.classList.add("pop-moving");
    }
  });
  document.addEventListener("pointerup", () => { held = null; document.body.classList.remove("pop-moving"); });
  document.querySelectorAll("[data-pop-edge]").forEach((edge) => {
    edge.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      event.preventDefault();
      pressed(edge.dataset.popEdge);
    });
  });

  // ITS WORDS ZOOMED (the user, 2026-11-26: "你的panel要支持缩放" - "不需要 + - 按钮"): Ctrl with the wheel, Ctrl +/−/0 - kept.
  const ZOOM_KEY = "project-pop-zoom", ZOOM_LEAST = 0.6, ZOOM_MOST = 2.0;
  let zoom = 1;
  try { zoom = Number(localStorage.getItem(ZOOM_KEY)) || 1; } catch (_err) { zoom = 1; }
  const zoomTo = (level) => {
    zoom = Math.min(ZOOM_MOST, Math.max(ZOOM_LEAST, Math.round(level * 10) / 10));
    body.style.zoom = String(zoom);
    try { localStorage.setItem(ZOOM_KEY, String(zoom)); } catch (_err) { /* this time only */ }
  };
  zoomTo(zoom);
  window.addEventListener("wheel", (event) => {
    if (!event.ctrlKey) return;
    event.preventDefault();
    zoomTo(zoom + (event.deltaY < 0 ? 0.1 : -0.1));
  }, { passive: false });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") { shut(); return; }
    if (!event.ctrlKey) return;
    if (event.key === "+" || event.key === "=") { event.preventDefault(); zoomTo(zoom + 0.1); }
    else if (event.key === "-") { event.preventDefault(); zoomTo(zoom - 0.1); }
    else if (event.key === "0") { event.preventDefault(); zoomTo(1); }
  });

  document.querySelector("#pop-close").addEventListener("click", shut);
  for (const [id, said] of [["#pop-close", "Close"]]) {
    const button = document.querySelector(id);
    button.title = words(said);
    button.setAttribute("aria-label", words(said));
  }
})();
