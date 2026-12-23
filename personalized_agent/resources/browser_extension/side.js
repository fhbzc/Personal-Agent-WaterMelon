/* WHETHER THE AGENT'S SIDE PANEL IS PINNED AND SHOWN, FOR THIS PAGE'S FULL SCREEN (fullscreen.js; the user, 2026-11-16:
   "你可以在浏览器里做"). Asked of the agent on this computer (its line, background.js) while the page is in front -
   when it is opened, comes to the front, and every few seconds while it stays there - and written on the page's root
   as data-agent-side, where fullscreen.js reads it the moment a full screen is asked for. And when it gives one, the
   browser's window is made as large as the screen leaves it beside the panel, and as it was again after. Nothing of
   the page is read or sent. */
(() => {
  const ext = globalThis.browser || globalThis.chrome;
  if (window.top !== window || !ext || !ext.runtime) return;
  const root = document.documentElement;
  const ASK_EVERY_MS = 4000;

  // Firefox's `browser` answers by a promise, Chromium's `chrome` by a callback.
  const send = (message) => new Promise((resolve) => {
    try {
      if (globalThis.browser && globalThis.browser.runtime) {
        globalThis.browser.runtime.sendMessage(message).then(resolve, () => resolve(null));
        return;
      }
      globalThis.chrome.runtime.sendMessage(message, (said) => { void globalThis.chrome.runtime.lastError; resolve(said); });
    } catch (_err) { resolve(null); }   // the extension reloaded: as before
  });
  const ask = () => {
    if (document.hidden) return;
    send({ type: "side-docked" }).then((said) => {
      const docked = Boolean(said && said.docked);
      const was = root.getAttribute("data-agent-side") === "docked";
      if (docked) root.setAttribute("data-agent-side", "docked");
      else root.removeAttribute("data-agent-side");
      if (was !== docked) document.dispatchEvent(new Event("agent-side-changed"));
    });
  };
  ask();
  document.addEventListener("visibilitychange", ask);
  window.addEventListener("focus", ask);
  setInterval(ask, ASK_EVERY_MS);

  // THE PAGE FITTED BESIDE THE PINNED PANEL (the user, 2026-11-17: a page cut on its right in the window the panel
  // made narrower - bilibili's own least width - "扩展自动缩到放得下"): pinned, and the page wider than its window,
  // the extension makes this tab's zoom smaller till it fits (background.js "side-fit"); not pinned any more, the
  // zoom it was. Looked at when the panel is pinned or not, and when the window's own width changes - not when the
  // user zooms (the window stays as wide): their zoom is theirs. A few looks again as the page lays itself out anew.
  const FIT_WAIT_MS = 450;
  const FIT_LOOKS = 4;
  let fitTimer = 0;
  let looksLeft = 0;
  let outer = window.outerWidth;
  const over = () => {
    const page = document.documentElement;
    return page && page.scrollWidth > page.clientWidth + 2 ? page.scrollWidth / Math.max(1, page.clientWidth) : 0;
  };
  const fit = (again) => {
    if (!again) looksLeft = FIT_LOOKS;
    clearTimeout(fitTimer);
    fitTimer = setTimeout(() => {
      if (document.hidden || looksLeft <= 0) return;
      looksLeft -= 1;
      if (root.getAttribute("data-agent-side") !== "docked") { send({ type: "side-unfit" }); return; }
      const by = over();
      if (!by) return;
      send({ type: "side-fit", over: by }).then(() => fit(true));
    }, FIT_WAIT_MS);
  };
  document.addEventListener("agent-side-changed", () => fit(false));
  window.addEventListener("resize", () => {
    if (window.outerWidth === outer) return;          // the page zoomed, not the window made narrower
    outer = window.outerWidth;
    fit(false);
  });
  if (root.getAttribute("data-agent-side") === "docked") fit(false);

  // Its full screen given or ended (fullscreen.js): the window as large as the screen leaves it, or as it was.
  window.addEventListener("message", (event) => {
    if (event.source !== window || !event.data || typeof event.data.agentFullscreen !== "string") return;
    send({ type: "side-fullscreen", on: event.data.agentFullscreen === "on" });
  });
})();
