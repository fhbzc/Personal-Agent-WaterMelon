/* THE ACHIEVEMENTS (the user, 2026-12-03: "再加一个panel，是成就系统，有2类（2个view)，一个是类似steam的，你和agent做的一些事，
   或者解锁什么新功能，会解锁成就（变亮），并且会弹框"): the main window's Achievements tab - two views, the badges (here)
   and the activity path (activitypath.js) - and the popup in the side panel when one is met, where the desktop pops none (it pops them at the top right of the screen: ui/popups.py).

   Read from /api/achievements (agent/achievements.py): each achievement met or not, counted by code from what the app
   keeps - lit and dated once met ("earlier" when it was found already met), grey with its progress till then, a hidden
   one "???" till met. The side panel asks /api/achievements/pending when it is told one was met (notes.js, the
   "achievements" event) and pops each once - those found already met as one summary - then says they were seen.
   Loaded by the main window (index.html) and by the side panel (notes.html): every name here begins "ach". */

/* Each badge's picture, drawn in lines (24 x 24). */
const ACH_ICONS = {
  sprout: '<path d="M12 21v-8"/><path d="M12 13c0-4-3-6-7-6 0 4 3 6 7 6z"/><path d="M12 11c0-3 2.5-5.5 7-5.5 0 3.5-2.5 5.5-7 5.5z"/>',
  calendar: '<rect x="3.5" y="5" width="17" height="15" rx="2"/><path d="M3.5 10h17M8 3v4M16 3v4M8 14h2M14 14h2M8 17h2"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5V5M12 19v2.5M2.5 12H5M19 12h2.5M5.3 5.3l1.8 1.8M16.9 16.9l1.8 1.8M5.3 18.7l1.8-1.8M16.9 7.1l1.8-1.8"/>',
  crown: '<path d="M3.5 8l4 4 4.5-6 4.5 6 4-4-1.5 10h-14z"/><path d="M5 20.5h14"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/>',
  moon: '<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
  chat: '<path d="M4 5.5h16v10H9l-4.5 3.5v-3.5H4z"/>',
  chats: '<path d="M3.5 4.5h12v8h-7l-3.5 3v-3h-1.5z"/><path d="M15.5 8.5h5v8H19v3l-3.5-3h-6V13"/>',
  heart: '<path d="M12 20s-7.5-4.6-7.5-10A4.3 4.3 0 0 1 12 7.2 4.3 4.3 0 0 1 19.5 10c0 5.4-7.5 10-7.5 10z"/>',
  check: '<circle cx="12" cy="12" r="8.5"/><path d="M8 12.5l2.7 2.7L16.5 9"/>',
  star: '<path d="M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.8L12 16.8l-5.2 2.8 1-5.8-4.3-4.1 5.9-.8z"/>',
  speech: '<path d="M5 5h14a1.5 1.5 0 0 1 1.5 1.5v8A1.5 1.5 0 0 1 19 16h-6l-4 3.5V16H5a1.5 1.5 0 0 1-1.5-1.5v-8A1.5 1.5 0 0 1 5 5z"/><path d="M8 9.5h8M8 12.5h5"/>',
  image: '<rect x="3.5" y="5" width="17" height="14" rx="2"/><circle cx="9" cy="10" r="1.7"/><path d="M4 17l5-4.5 3.5 3 3-2.5 4.5 4"/>',
  pencil: '<path d="M4 20l1-4.5L15.5 5a2 2 0 0 1 3 0l.5.5a2 2 0 0 1 0 3L8.5 19z"/><path d="M13.5 7l3.5 3.5"/>',
  paper: '<path d="M5 4.5h12v15H6.5A1.5 1.5 0 0 1 5 18z"/><path d="M17 8.5h2.5V18a1.5 1.5 0 0 1-3 0"/><path d="M8 8h6M8 11h6M8 14h4"/>',
  tools: '<path d="M14.5 4a4.5 4.5 0 0 0-4.2 6.1L4 16.4 7.6 20l6.3-6.3A4.5 4.5 0 0 0 20 9.5l-2.8 2.8-3.3-.8-.8-3.3 2.8-2.8A4.5 4.5 0 0 0 14.5 4z"/>',
  hammer: '<path d="M10.5 3.5l6 6-2.5 2.5-6-6z"/><path d="M11.5 10.5L4 18l2 2 7.5-7.5"/><path d="M14.5 5.5l2-2 4 4-2 2"/>',
  trophy: '<path d="M7.5 4h9v5a4.5 4.5 0 0 1-9 0z"/><path d="M7.5 6h-3a3 3 0 0 0 3 4M16.5 6h3a3 3 0 0 1-3 4"/><path d="M12 13.5V17M8.5 20.5h7M9.5 17h5v3.5h-5z"/>',
  hand: '<path d="M3.5 13.5h3l3.5 1.5h3.5a1.5 1.5 0 0 1 0 3H10"/><path d="M13.5 18h3.5l3.5-3a1.4 1.4 0 0 0-2-2l-2.5 2"/><path d="M3.5 20.5v-8"/><rect x="11" y="4" width="6.5" height="6" rx="1"/>',
  cursor: '<path d="M5 3.5l12.5 7-5.5 1.5-2.5 5.5z"/><path d="M12.5 12.5l5 6"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l8.5-8.5M16 7l2.5 2.5M14 9l2 2"/>',
  flag: '<path d="M5.5 21V4"/><path d="M5.5 4.5h11l-2.5 4 2.5 4h-11"/>',
  list: '<path d="M9.5 6.5H20M9.5 12H20M9.5 17.5H20"/><path d="M3.5 6.5l1.2 1.2L7 5.4M3.5 12l1.2 1.2L7 10.9M3.5 17.5l1.2 1.2L7 16.4"/>',
  broom: '<path d="M19.5 3.5l-7 7"/><path d="M12.5 10.5l2 2c-1 4.5-4 7-9.5 7.5.5-5 3-8 7.5-9.5z"/><path d="M8.5 15.5l-2.5 2.5"/>',
  basket: '<path d="M3.5 10h17l-2 9.5h-13z"/><path d="M8 10l3-5.5M16 10l-3-5.5"/><path d="M9 13.5v3M12 13.5v3M15 13.5v3"/>',
  handshake: '<path d="M2.5 10.5L6 7l4 1.5 2-1.5 4 .5 2-1.5 3.5 3.5"/><path d="M5 12.5l5 5a1.4 1.4 0 0 0 2-2"/><path d="M11 16.5l1 1a1.4 1.4 0 0 0 2-2"/><path d="M13.5 16l.5.5a1.4 1.4 0 0 0 2-2l-4.5-4.5-2 1.6a1.6 1.6 0 0 1-2.2-2.3L10 8.5"/><path d="M16 14.5l3-3"/>',
  flame: '<path d="M12 21c-3.8 0-6.5-2.6-6.5-6.2 0-3.4 2.6-5.3 3.8-8.8 1.8 1.3 2.4 3 2.4 4.6 1-.6 1.8-1.8 2-3.1 2.4 2 4.3 4.6 4.3 7.3 0 3.6-2.7 6.2-6 6.2z"/><path d="M12 21c-1.6 0-2.8-1.2-2.8-2.8 0-1.8 1.6-2.8 2.4-4.4 1.6 1.2 3.2 2.6 3.2 4.4 0 1.6-1.2 2.8-2.8 2.8z"/>',
  house: '<path d="M3.5 11L12 4l8.5 7"/><path d="M5.5 9.5V20h13V9.5"/><path d="M10 20v-5h4v5"/>',
  door: '<path d="M6 20.5v-16a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v16"/><path d="M3.5 20.5h17"/><circle cx="14.5" cy="12.5" r="1"/>',
  gem: '<path d="M6.5 4.5h11l3 5-8.5 10.5L3.5 9.5z"/><path d="M3.5 9.5h17M9.5 4.5L8 9.5l4 10.5 4-10.5-1.5-5"/>',
  chest: '<path d="M4 10.5h16V19a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1z"/><path d="M4 10.5V9a4 4 0 0 1 4-4h8a4 4 0 0 1 4 4v1.5"/><path d="M10.5 10.5v3h3v-3"/>',
  puzzle: '<path d="M5 8h3.5a2 2 0 1 1 4 0H16v3.5a2 2 0 1 1 0 4V19H5v-3.5a2 2 0 1 0 0-4z"/>',
  spark: '<path d="M12 3l1.8 5.4L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.6z"/><path d="M18.5 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z"/>',
  scales: '<path d="M12 4v16M7.5 20h9M5 7h14"/><path d="M5 7l-2.5 6a2.5 2.5 0 0 0 5 0z"/><path d="M19 7l-2.5 6a2.5 2.5 0 0 0 5 0z"/>',
  globe: '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.5 2.4 3.7 5.2 3.7 8.5s-1.2 6.1-3.7 8.5c-2.5-2.4-3.7-5.2-3.7-8.5s1.2-6.1 3.7-8.5z"/>',
  people: '<circle cx="9" cy="8.5" r="3"/><path d="M3.5 19.5a5.5 5.5 0 0 1 11 0"/><circle cx="16.5" cy="9.5" r="2.5"/><path d="M15.5 14.2a4.6 4.6 0 0 1 5 5.3"/>',
  letter: '<rect x="3.5" y="6" width="17" height="12.5" rx="1.5"/><path d="M4 7l8 6.5L20 7"/>',
  bookmark: '<path d="M6.5 3.5h11v17l-5.5-4-5.5 4z"/>',
  palette: '<path d="M12 3.5a8.5 8.5 0 0 0 0 17c1.2 0 1.8-.8 1.8-1.7 0-1.3-1.3-1.6-1.3-2.8 0-1 .8-1.6 1.8-1.6h2.2a4 4 0 0 0 4-4C20.5 6.6 16.7 3.5 12 3.5z"/><circle cx="7.8" cy="11" r="1.1"/><circle cx="10.5" cy="7.3" r="1.1"/><circle cx="15" cy="7.6" r="1.1"/>',
  lock: '<rect x="6" y="11" width="12" height="9" rx="1.5"/><path d="M8.5 11V8a3.5 3.5 0 0 1 7 0v3"/>',
};

function achIcon(name) {
  return `<svg class="ach-ico" viewBox="0 0 24 24" aria-hidden="true">${ACH_ICONS[name] || ACH_ICONS.star}</svg>`;
}

/* A badge: the medal - its rim by tier (bronze, silver, gold), its face by category; grey and a lock till met, "?"
   for a hidden one. */
function achBadge(item, size) {
  const lit = Boolean(item.unlocked);
  const hidden = !lit && item.hidden;
  const face = hidden ? '<span class="ach-q" aria-hidden="true">?</span>' : achIcon(item.icon);
  return `<span class="ach-badge ach-cat-${escapeHtml(item.category || "")} ach-tier-${Number(item.tier) || 1}${lit ? " is-lit" : ""}${size ? ` ach-badge-${size}` : ""}">`
    + `<span class="ach-badge-face">${face}</span>`
    + (lit || hidden ? "" : `<span class="ach-badge-lock">${achIcon("lock")}</span>`)
    + "</span>";
}

function achLocale() {
  return document.documentElement.lang && document.documentElement.lang.startsWith("zh") ? "zh-CN" : undefined;
}

function achDate(text) {
  const at = new Date(String(text || ""));
  if (Number.isNaN(at.getTime())) return "";
  return at.toLocaleDateString(achLocale(), { year: "numeric", month: "short", day: "numeric" });
}

/* -------------------------------------------------------------- the tab */
const achState = { loading: false, said: null, wired: false, view: "badges", at: 0 };
// A VIEW SHOWN AGAIN SOON IS NOT READ OR DRAWN AGAIN (the user, 2026-12-03: "achievement运行/点击都很卡").
const ACH_KEPT_MS = 60 * 1000;

/* The three views: the badges, the activity path (activitypath.js), the growth over time (growth.js; the user,
   2026-12-03: "这个要放到achievement里，关键是longitudinal 的growth") - one shown at a time. */
function achShowView(view) {
  achState.view = view === "path" || view === "growth" ? view : "badges";
  document.querySelectorAll("#achievements .ach-view-tab").forEach((tab) => {
    const on = tab.dataset.achView === achState.view;
    tab.classList.toggle("active", on);
    tab.setAttribute("aria-selected", on ? "true" : "false");
    tab.tabIndex = on ? 0 : -1;
  });
  document.querySelectorAll("#achievements .ach-pane").forEach((pane) => {
    pane.hidden = pane.dataset.achPane !== achState.view;
  });
  if (achState.view === "path") {
    if (typeof activityPathLoad === "function") activityPathLoad();
  } else if (achState.view === "growth") {
    if (typeof growthLoad === "function") growthLoad();
  } else {
    achBadgesLoad();
  }
}

function achWire() {
  if (achState.wired) return;
  achState.wired = true;
  const tabs = Array.from(document.querySelectorAll("#achievements .ach-view-tab"));
  tabs.forEach((tab, index) => {
    tab.addEventListener("click", () => achShowView(tab.dataset.achView));
    tab.addEventListener("keydown", (event) => {
      if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
      event.preventDefault();
      const next = tabs[(index + (event.key === "ArrowRight" ? 1 : tabs.length - 1)) % tabs.length];
      next.focus();
      achShowView(next.dataset.achView);
    });
  });
}

/* Opened (app.js, as the tab is): the view it was on, read afresh. */
function achievementsLoad() {
  achWire();
  achShowView(achState.view);
}

async function achBadgesLoad() {
  const pane = document.getElementById("ach-badges");
  if (!pane || achState.loading) return;
  if (achState.said && Date.now() - achState.at < ACH_KEPT_MS && pane.querySelector(".ach-card")) return;
  achState.loading = true;
  if (!achState.said) pane.innerHTML = `<p class="muted ach-loading">${escapeHtml("Loading…")}</p>`;
  try {
    achState.said = await api.get("/api/achievements");
    achState.at = Date.now();
    achDraw(pane, achState.said);
  } catch (err) {
    pane.innerHTML = `<p class="muted">${escapeHtml("The achievements could not be read.")}</p>`;
  } finally {
    achState.loading = false;
  }
}

function achBar(part, whole, label) {
  const share = whole ? Math.max(0, Math.min(1, part / whole)) : 0;
  return `<div class="ach-bar" role="progressbar" aria-valuemin="0" aria-valuemax="${whole}" aria-valuenow="${part}"`
    + ` aria-label="${escapeHtml(label)}"><span class="ach-bar-fill" style="width:${(share * 100).toFixed(1)}%">`
    + `${share > 0.02 ? '<i class="ach-bar-sprout" aria-hidden="true"></i>' : ""}</span></div>`;
}

function achCard(item) {
  const lit = Boolean(item.unlocked);
  const hidden = !lit && item.hidden;
  let foot;
  if (lit) {
    const when = item.dated === false ? "" : achDate(item.unlocked_at);
    foot = `<div class="ach-when">${when ? `<span>${escapeHtml(`Unlocked ${when}`)}</span>` : ""}`
      + `${item.backfilled ? `<span class="ach-earlier">${escapeHtml("earlier")}</span>` : ""}`
      + (!when && !item.backfilled ? `<span>${escapeHtml("Unlocked")}</span>` : "") + "</div>";
  } else if (hidden) {
    foot = `<div class="ach-when ach-locked-note">${escapeHtml("Hidden - keep going to find it.")}</div>`;
  } else if (Number(item.target) > 1) {
    foot = `<div class="ach-progress">${achBar(Number(item.progress) || 0, Number(item.target), item.name)}`
      + `<span class="ach-count">${escapeHtml(`${Number(item.progress) || 0} / ${Number(item.target)}`)}</span></div>`;
  } else {
    foot = `<div class="ach-when ach-locked-note">${escapeHtml("Locked")}</div>`;
  }
  return `<li class="ach-card ach-cat-${escapeHtml(item.category || "")}${lit ? " is-lit" : " is-locked"}${hidden ? " is-hidden" : ""}"`
    + ` data-ach="${escapeHtml(item.id)}">`
    + achBadge(item)
    + `<div class="ach-card-text"><h4 class="ach-name">${escapeHtml(item.name || "???")}</h4>`
    + (item.description ? `<p class="ach-desc">${escapeHtml(item.description)}</p>` : "")
    + foot + "</div></li>";
}

function achDraw(pane, said) {
  const items = Array.isArray(said.achievements) ? said.achievements : [];
  const total = Number(said.total) || items.length;
  const met = Number(said.unlocked) || items.filter((one) => one.unlocked).length;
  // THE LATEST MET: those dated by when they really were first (one found met with no date is dated by its finding).
  const latest = items.filter((one) => one.unlocked)
    .sort((a, b) => (a.dated === false) - (b.dated === false)
      || String(b.unlocked_at || "").localeCompare(String(a.unlocked_at || ""))).slice(0, 3);
  const share = total ? Math.round((met / total) * 100) : 0;
  let html = '<div class="ach-page">';
  html += '<div class="ach-hero">'
    + '<div class="ach-sign"><span class="ach-sign-nail" aria-hidden="true"></span><span class="ach-sign-nail is-right" aria-hidden="true"></span>'
    + `<p class="ach-sign-over">${escapeHtml("Your garden of")}</p>`
    + `<h2 class="ach-title">${escapeHtml("Achievements")}</h2>`
    + `<p class="ach-sub">${escapeHtml("What you and your agent did together, and the features you opened.")}</p></div>`
    + '<div class="ach-tally">'
    + `<div class="ach-tally-big"><b>${met}</b><span>/ ${total}</span></div>`
    + `<div class="ach-tally-words"><span>${escapeHtml(`${met} of ${total} unlocked`)}</span><span class="ach-tally-share">${share}%</span></div>`
    + achBar(met, total, "Achievements unlocked")
    + (latest.length ? `<div class="ach-latest"><span class="ach-latest-label">${escapeHtml("Latest")}</span>`
      + latest.map((one) => `<span class="ach-latest-one" title="${escapeHtml(one.name)}">${achBadge(one, "small")}`
        + `<span>${escapeHtml(one.name)}</span></span>`).join("") + "</div>" : "")
    + "</div></div>";
  (said.categories || []).forEach((category) => {
    const mine = items.filter((one) => one.category === category.id);
    if (!mine.length) return;
    const lit = mine.filter((one) => one.unlocked).length;
    html += `<section class="ach-group ach-cat-${escapeHtml(category.id)}">`
      + `<h3 class="ach-plank"><span>${escapeHtml(category.name)}</span>`
      + `<small>${escapeHtml(`${lit} of ${mine.length}`)}</small></h3>`
      + `<ul class="ach-grid">${mine.map(achCard).join("")}</ul></section>`;
  });
  html += `<p class="muted ach-foot">${escapeHtml("Counted from what the app keeps already, after each heartbeat - no model is asked. Those found already met when this page came are marked earlier.")}</p>`;
  html += "</div>";
  pane.innerHTML = html;
}

/* -------------------------------------------------------------- the side panel's popup */
/* One at a time, at the panel's bottom right above the box; each shown once - said seen as it is shown. Pressed, the
   main window opens at the Achievements tab. Not while the panel is put away to its tab: shown when it is opened. */
const ACH_TOAST_MS = 6500;
const achToast = { queue: [], busy: false, shown: new Set(), asking: false, watching: false };

function achPanelAway() {
  const tab = document.getElementById("notes-close");
  return document.hidden || Boolean(tab && tab.textContent === "«");
}

async function achievementsPopups() {
  if (!achToast.watching) {
    achToast.watching = true;
    document.addEventListener("visibilitychange", () => { if (!document.hidden) achievementsPopups(); });
  }
  if (achToast.asking || achPanelAway()) return;
  achToast.asking = true;
  try {
    const said = await api.get("/api/achievements/pending");
    (said.popups || []).forEach((one) => {
      const key = (one.ids || []).join(",");
      if (!key || achToast.shown.has(key)) return;
      achToast.shown.add(key);
      achToast.queue.push(one);
    });
  } catch (_err) {
    return;
  } finally {
    achToast.asking = false;
  }
  achToastNext();
}

function achToastNext() {
  if (achToast.busy || !achToast.queue.length) return;
  if (achPanelAway()) return;
  const one = achToast.queue.shift();
  achToast.busy = true;
  const summary = one.kind === "summary";
  const box = document.createElement("div");
  box.className = `ach-toast${summary ? " is-summary" : ""} ach-cat-${summary ? "features" : (one.category || "")}`;
  box.setAttribute("role", "status");
  box.tabIndex = 0;
  box.title = "Open the Achievements tab";
  const badge = summary ? `<span class="ach-badge ach-tier-3 is-lit ach-cat-together"><span class="ach-badge-face">${achIcon("trophy")}</span></span>`
    : achBadge({ unlocked: true, icon: one.icon, category: one.category, tier: one.tier });
  const name = summary ? `${Number(one.count) || 0} achievements unlocked` : one.name;
  const line = summary ? "From your time together so far - see them all in the Achievements tab." : one.description;
  box.innerHTML = badge
    + `<div class="ach-toast-text"><span class="ach-toast-over">${escapeHtml(summary ? "Achievements unlocked" : "Achievement unlocked")}</span>`
    + `<strong class="ach-toast-name">${escapeHtml(name || "")}</strong>`
    + (line ? `<span class="ach-toast-line">${escapeHtml(line)}</span>` : "") + "</div>"
    + `<button type="button" class="ach-toast-close" aria-label="Close" title="Close">×</button>`;
  // ABOVE THE BOX, whatever its height.
  const tops = ["side-compose"].map((id) => document.getElementById(id))
    .filter((one) => one && one.getClientRects().length).map((one) => one.getBoundingClientRect().top);
  box.style.bottom = `${tops.length ? Math.max(14, window.innerHeight - Math.min(...tops) + 10) : 16}px`;
  let gone = false;
  const leave = () => {
    if (gone) return;
    gone = true;
    box.classList.add("is-leaving");
    setTimeout(() => { box.remove(); achToast.busy = false; achToastNext(); }, 320);
  };
  const open = () => {
    api.post("/api/instruction/open", { tab: "achievements" })
      .catch((err) => { if (typeof toast === "function") toast(err.message, "error"); });
    leave();
  };
  box.addEventListener("click", (event) => {
    if (event.target.closest(".ach-toast-close")) { leave(); return; }
    open();
  });
  box.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") { event.preventDefault(); open(); }
    if (event.key === "Escape") leave();
  });
  let timer = setTimeout(leave, ACH_TOAST_MS);
  box.addEventListener("mouseenter", () => clearTimeout(timer));
  box.addEventListener("mouseleave", () => { clearTimeout(timer); timer = setTimeout(leave, 2500); });
  // INTO THE PAGE'S OWN TOAST PLACE: the side panel shows only its own parts at the body's top level (styles.css
  // body.notes-solo > ...), #toast among them; fixed itself, it stands where it is put.
  (document.getElementById("toast") || document.body).appendChild(box);
  requestAnimationFrame(() => box.classList.add("is-in"));
  api.post("/api/achievements/seen", { ids: one.ids || [] }).catch(() => {});
}
