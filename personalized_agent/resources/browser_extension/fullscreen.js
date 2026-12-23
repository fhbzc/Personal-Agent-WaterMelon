/* FULL SCREEN BESIDE THE AGENT'S PINNED SIDE PANEL (the user, 2026-11-16: "没有办法让sidebar 在全屏的时候还是能缩小吗" -
   "你可以在浏览器里做").

   A browser's own full screen covers the whole of the screen, and no other program can make it smaller: the side panel
   pinned to the right was covered, or had to step aside. So while it is pinned and shown (the page is told so by
   side.js, as data-agent-side="docked" on its root), a page asking for full screen is given the next best: what it
   asked to show fills the browser's window - the window made as large as the screen leaves it, beside the panel
   (side.js asks the extension) - and the page is told it is full screen, as it would have been. Escape, or the page's
   own way out, ends it. The panel not pinned, or not shown: full screen as always.

   Run in the page's own world, so that the page's calls are the ones answered; it reads nothing of the page and
   sends nothing anywhere - only "on" and "off" to side.js, in this tab. */
(() => {
  if (window.top !== window) return;                 // the page itself; a frame's player asks as before
  const root = document.documentElement;
  const docked = () => root.getAttribute("data-agent-side") === "docked";
  const element = Element.prototype, page = Document.prototype;
  const real = {
    request: element.requestFullscreen,
    webkitRequest: element.webkitRequestFullscreen || element.webkitRequestFullScreen,
    mozRequest: element.mozRequestFullScreen,
    exit: page.exitFullscreen,
    webkitExit: page.webkitExitFullscreen || page.webkitCancelFullScreen,
    mozExit: page.mozCancelFullScreen,
  };
  const held = (name) => Object.getOwnPropertyDescriptor(page, name);
  const said = {
    fullscreenElement: held("fullscreenElement"),
    webkitFullscreenElement: held("webkitFullscreenElement"),
    webkitCurrentFullScreenElement: held("webkitCurrentFullScreenElement"),
    mozFullScreenElement: held("mozFullScreenElement"),
    fullscreen: held("fullscreen"),
    webkitIsFullScreen: held("webkitIsFullScreen"),
    mozFullScreen: held("mozFullScreen"),
  };
  let shown = null, before = null, rootBefore = null;
  // ITS CONTAINERS LET GO OF IT, THE PAGE'S OWN BARS HIDDEN (the user, 2026-12-01: Bilibili's top bar stayed over its
  // video - "起码这个不需要了"): a container with a transform, a filter or a layer of its own holds a "fixed" player
  // inside it, under a bar in a higher layer - each such style undone, and every bar fixed or stuck to the window that
  // is not the player's own hidden, while it shows; each put back as it was after.
  let lifted = [], hidden = [];

  // Told ONCE, as a browser tells it: at what is (or was) shown, rising to the page - a player that turns its state
  // over at each telling turned it twice. The prefixed name only where the browser has it.
  const names = ["fullscreenchange"].concat("onwebkitfullscreenchange" in document ? ["webkitfullscreenchange"] : []);
  const tell = (kind, at) => {
    for (const name of names) {
      try { (at || document).dispatchEvent(new Event(name, { bubbles: true })); } catch (_err) { /* the next */ }
    }
    // To this window itself, for side.js - "on" or "off", nothing of the page.
    try { window.postMessage({ agentFullscreen: kind }, "*"); } catch (_err) { /* the window left as it is */ }
  };

  function enter(target) {
    shown = target;
    before = target.getAttribute("style");
    rootBefore = root.getAttribute("style");
    target.style.cssText += ";position:fixed!important;inset:0!important;left:0!important;top:0!important;"
      + "width:100vw!important;height:100vh!important;max-width:none!important;max-height:none!important;"
      + "margin:0!important;z-index:2147483647!important;background:#000!important;";
    root.style.overflow = "hidden";
    for (let one = target.parentElement; one && one !== root; one = one.parentElement) {
      lifted.push([one, one.getAttribute("style")]);
      one.style.cssText += ";transform:none!important;filter:none!important;perspective:none!important;"
        + "contain:none!important;will-change:auto!important;z-index:2147483647!important;";
    }
    for (const one of document.body ? document.body.querySelectorAll("*") : []) {
      if (one === target || target.contains(one) || one.contains(target)) continue;
      let position = "";
      try { position = getComputedStyle(one).position; } catch (_err) { continue; }
      if (position !== "fixed" && position !== "sticky") continue;
      hidden.push([one, one.style.getPropertyValue("visibility"), one.style.getPropertyPriority("visibility")]);
      one.style.setProperty("visibility", "hidden", "important");
    }
    tell("on", target);
  }

  function leave() {
    if (!shown) return;
    const was = shown;
    if (before === null) was.removeAttribute("style"); else was.setAttribute("style", before);
    if (rootBefore === null) root.removeAttribute("style"); else root.setAttribute("style", rootBefore);
    for (const [one, style] of lifted.reverse()) {
      if (style === null) one.removeAttribute("style"); else one.setAttribute("style", style);
    }
    for (const [one, value, priority] of hidden) {
      if (value) one.style.setProperty("visibility", value, priority); else one.style.removeProperty("visibility");
    }
    lifted = [];
    hidden = [];
    shown = null;
    tell("off", was);
  }

  const asked = (realOne) => function (...args) {
    if (docked() && !shown && this instanceof Element) {
      enter(this);
      return Promise.resolve();
    }
    return realOne ? realOne.apply(this, args) : Promise.reject(new TypeError("full screen is not supported"));
  };
  if (real.request) element.requestFullscreen = asked(real.request);
  if (element.webkitRequestFullscreen) element.webkitRequestFullscreen = asked(real.webkitRequest);
  if (element.webkitRequestFullScreen) element.webkitRequestFullScreen = asked(real.webkitRequest);
  if (element.mozRequestFullScreen) element.mozRequestFullScreen = asked(real.mozRequest);

  const ended = (realOne) => function (...args) {
    if (shown) { leave(); return Promise.resolve(); }
    return realOne ? realOne.apply(this, args) : Promise.resolve();
  };
  if (real.exit) page.exitFullscreen = ended(real.exit);
  if (page.webkitExitFullscreen) page.webkitExitFullscreen = ended(real.webkitExit);
  if (page.webkitCancelFullScreen) page.webkitCancelFullScreen = ended(real.webkitExit);
  if (page.mozCancelFullScreen) page.mozCancelFullScreen = ended(real.mozExit);

  // What the page reads of it: the one shown, while it is - as it would read of a real full screen.
  for (const name of ["fullscreenElement", "webkitFullscreenElement", "webkitCurrentFullScreenElement",
    "mozFullScreenElement"]) {
    if (!said[name]) continue;
    Object.defineProperty(page, name, { configurable: true, enumerable: true,
      get() { return shown || said[name].get.call(this); } });
  }
  for (const name of ["fullscreen", "webkitIsFullScreen", "mozFullScreen"]) {
    if (!said[name]) continue;
    Object.defineProperty(page, name, { configurable: true, enumerable: true,
      get() { return Boolean(shown) || said[name].get.call(this); } });
  }

  // Escape ends it, as it ends a real one.
  document.addEventListener("keydown", (event) => {
    if (shown && event.key === "Escape") { event.stopImmediatePropagation(); leave(); }
  }, true);
  // The panel no longer pinned or shown: back to the page as it was.
  document.addEventListener("agent-side-changed", () => { if (shown && !docked()) leave(); });
})();
