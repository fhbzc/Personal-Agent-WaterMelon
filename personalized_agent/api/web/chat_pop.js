/* A CHAT IN A WINDOW OF ITS OWN (chat_pop.html; ui/desktop.py chat_pop; the user, 2026-12-06: "一个新的、分开的对话"):
   how it asks the agent and says things - the conversation itself is chat.js's, the same as the main window's Chat tab,
   its sessions listed on its left (chat-navigation.js; the user, 2026-12-06: "我的意思是不同的session"): it starts as
   a new one (made by its first message), stays while the window is only hidden, and any other is a press away. Moved by its head, sized by its edges - followed by the desktop where the
   pointer really is, as the project's window (project_pop.js). */
"use strict";

const api = {
  async get(path) {
    const response = await fetch(path, { headers: { Accept: "application/json" } });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || response.statusText);
    return data;
  },
  async post(path, body) {
    const response = await fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body || {}) });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || response.statusText);
    return data;
  },
};

function toast(message, kind = "info") {
  const box = document.getElementById("toast");
  const one = document.createElement("div");
  one.className = "toast-item";
  one.textContent = message;
  if (kind === "error") one.style.borderLeftColor = "var(--err)";
  box.appendChild(one);
  setTimeout(() => one.remove(), 6000);
}

(function chatPop() {
  const words = (text) => {
    try { return (window.interfaceLanguage && window.interfaceLanguage.lookUp(text)) || text; } catch (_err) { return text; }
  };
  // In a Mac's own window or a browser's tab: their bar, not this one (ui/desktop.py CHAT_POP_OS_PATH).
  if (new URLSearchParams(location.search).get("frame") === "os") document.body.classList.add("chat-pop-os");
  const chat = window.createChat({ api, toast });
  if (chat) chat.activate();                     // its list of sessions

  // HIDDEN, NOT CLOSED: the desktop keeps the window, and its conversation, for the next press of the button.
  const shut = () => {
    api.post("/api/side/chat_pop", { show: false }).catch(() => {});
  };
  document.getElementById("chat-pop-close").addEventListener("click", shut);
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") shut(); });

  const pressed = (sides) => api.post("/api/side/window_drag", { which: "chat", sides }).catch(() => {});
  // ITS HEAD: HELD AND MOVED, THE WINDOW MOVES; PRESSED AND LET GO WHERE IT WAS, FOLDED TO ITS HEAD - AND BACK (the user,
  // 2026-12-15: "点击Header只切换最小化, 最大化有一个专门按钮"; before, 2026-12-06, a press made it as large as the screen).
  // Told apart on the screen's own coordinates (the window moves under the pointer while it is held, so the page's own
  // stay the same).
  let held = null;
  document.getElementById("chat-pop-head").addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || event.target.closest("button")) return;
    event.preventDefault();
    held = { x: event.screenX, y: event.screenY, at: Date.now() };
    pressed("move");
  });
  // The cross only once it moves (a hand till then).
  document.addEventListener("pointermove", (event) => {
    if (held && (Math.abs(event.screenX - held.x) > 4 || Math.abs(event.screenY - held.y) > 4)) {
      document.body.classList.add("chat-pop-moving");
    }
  });
  document.addEventListener("pointerup", (event) => {
    const was = held;
    held = null;
    document.body.classList.remove("chat-pop-moving");
    if (!was || event.button !== 0) return;
    if (Math.abs(event.screenX - was.x) > 4 || Math.abs(event.screenY - was.y) > 4 || Date.now() - was.at > 600) return;
    // In the screen's own pixels, as the page is drawn (its zoom and the screen's scaling both in devicePixelRatio): its
    // head, and the whole page - what the window is taller than that is its frame, kept under the head.
    const head = document.getElementById("chat-pop-head"), ratio = window.devicePixelRatio || 1;
    api.post("/api/side/chat_pop_fold", { head_px: (head.getBoundingClientRect().bottom + 1) * ratio,
                                          view_px: window.innerHeight * ratio }).then((said) => {
      document.body.classList.toggle("chat-pop-folded", Boolean(said && said.folded));
      if (said && said.folded) maxShown(false);
    }).catch(() => {});
  });
  // AS LARGE AS THE SCREEN, AND BACK: ITS OWN BUTTON (2026-12-15). Folded, it opens as it is made larger.
  const max = document.getElementById("chat-pop-max");
  const maxShown = (on) => {
    max.setAttribute("aria-pressed", String(Boolean(on)));
    max.textContent = on ? "\u2750" : "\u2610";
    const said = words(on ? "Restore" : "Maximize");
    max.title = said;
    max.setAttribute("aria-label", said);
  };
  max.addEventListener("click", () => {
    api.post("/api/side/chat_pop_max", {}).then((said) => {
      document.body.classList.remove("chat-pop-folded");
      maxShown(Boolean(said && said.max));
    }).catch(() => {});
  });
  maxShown(false);
  document.querySelectorAll("[data-pop-edge]").forEach((edge) => {
    edge.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      event.preventDefault();
      pressed(edge.dataset.popEdge);
    });
  });

  for (const [id, said] of [["#chat-pop-title", "Chat"]]) {
    const one = document.querySelector(id);
    if (one) one.textContent = words(said);
  }
  const close = document.getElementById("chat-pop-close");
  close.title = words("Close");
  close.setAttribute("aria-label", words("Close"));
  document.getElementById("chat-input").focus();
})();
