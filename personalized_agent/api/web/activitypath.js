/* THE ACTIVITY PATH (the user, 2026-12-03: "activity path, 类似用游戏的树状图，画出你不同activity, 并且登记你的play给你设计的
   design 物件(大的物件图片也大)"): the Achievements tab's second view - a game's skill tree of the user's last weeks,
   left to right along time. A garden bed a line of their life (work, leisure, routine); a vine rising from its soil
   each thing they went on with; a knot on the vine each day it went on, as big as the time spent that day, lit gold where
   the agent took part; Play's keepsakes hung on the knot of their moment, framed - a great piece large, a small one
   small. Drag to move, the wheel to zoom, Tab and the arrow keys from knot to knot; a knot or a frame opens its card.
   Read from /api/achievements/path (agent/activitypath.py): laid out here, in code - no model call. */

const apState = {
  said: null, loading: false, weeks: 8, dayW: 0, panX: 0, panY: 0, width: 0, height: 0,
  layout: null, dragged: false, focus: "", frame: 0, paintings: {},
  drawnDayW: 0, settle: 0,
};
/* ZOOMED, DRAWN ONCE IT STOPS (the user, 2026-12-03: "activity path缩放很卡"): while the wheel turns, the drawing made
   is only stretched along the days; drawn anew this long after the last turn. */
const AP_SETTLE_MS = 160;
const AP_WEEKS = [4, 8, 12, 26];
const AP_PAD_L = 150, AP_PAD_R = 70, AP_AXIS = 40, AP_TOP = 18;
const AP_DAY_LEAST = 5, AP_DAY_MOST = 96;
const AP_FRAME = { small: 30, large: 70 };
const AP_TRUNK_WORDS = { work: "Work", leisure: "Leisure", routine: "Routine life" };

function apEscape(text) {
  return typeof escapeHtml === "function" ? escapeHtml(text)
    : String(text == null ? "" : text).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function apLocale() {
  const lang = document.documentElement.lang || "";
  return lang.startsWith("zh") ? "zh-CN" : undefined;
}

function apDay(text) {
  return new Date(`${text}T12:00:00`);
}

function apDate(text, withYear) {
  const day = apDay(text);
  if (Number.isNaN(day.getTime())) return String(text || "");
  return day.toLocaleDateString(apLocale(), withYear ? { year: "numeric", month: "short", day: "numeric" }
    : { month: "short", day: "numeric" });
}

function apHours(minutes) {
  const whole = Math.max(0, Math.round(Number(minutes) || 0));
  const hours = Math.floor(whole / 60);
  const rest = whole % 60;
  if (!hours) return `${rest} min`;
  return `${hours} h ${rest} min`;
}

function apClock(text) {
  const at = new Date(text);
  if (Number.isNaN(at.getTime())) return "";
  return at.toLocaleTimeString(apLocale(), { hour: "2-digit", minute: "2-digit" });
}

function apDaysBetween(a, b) {
  return Math.round((apDay(b) - apDay(a)) / 86400000);
}

/* A WORD'S WIDTH, near enough, for cutting a label to the room it has: a wide character (Chinese) about twice a
   narrow one. */
function apTextWidth(text, size) {
  let width = 0;
  for (const ch of String(text || "")) width += /[⺀-鿿＀-￯]/.test(ch) ? size : size * 0.56;
  return width;
}

function apCut(text, room, size) {
  const said = String(text || "");
  if (room < size * 1.5) return "";
  if (apTextWidth(said, size) <= room) return said;
  let out = "";
  for (const ch of said) {
    if (apTextWidth(`${out}${ch}…`, size) > room) break;
    out += ch;
  }
  return out ? `${out.trimEnd()}…` : "";
}

/* A small number from words, the same each time: where a leaf grows, which way a vine waves. */
function apHash(text) {
  let h = 2166136261;
  for (let i = 0; i < text.length; i += 1) { h ^= text.charCodeAt(i); h = Math.imul(h, 16777619); }
  return (h >>> 0) / 4294967295;
}

function apBranchTitle(branch) {
  if (branch.merged) return branch.count ? `Smaller things (${branch.count})` : "Smaller things";
  return branch.title || "Untitled";
}

/* -- THE PAGE --------------------------------------------------------------------------------------------------- */
function apShell(pane) {
  if (pane.querySelector(".ap-root")) return;
  const weeks = AP_WEEKS.map((n) => `<option value="${n}"${n === apState.weeks ? " selected" : ""}>${n === 4 ? "Last 4 weeks" : n === 8 ? "Last 8 weeks" : n === 12 ? "Last 12 weeks" : "Last 26 weeks"}</option>`).join("");
  pane.innerHTML = `
    <div class="ap-root">
      <div class="ap-head">
        <div class="ap-title-block">
          <h2 class="ap-title">Activity path</h2>
          <p class="ap-sub">Each vine a thing you went on with, grown from its line of life; each knot a day on it, as big as the time it took. Gold where the agent took part. Play's keepsakes hang where their moment was.</p>
        </div>
        <div class="ap-controls">
          <label class="ap-weeks-label"><span class="ap-visually-hidden">Weeks shown</span>
            <select id="ap-weeks" class="ap-weeks" aria-label="Weeks shown">${weeks}</select></label>
          <div class="ap-zoom" role="group" aria-label="Zoom">
            <button type="button" class="ap-btn" data-ap-zoom="out" aria-label="Zoom out" title="Zoom out">−</button>
            <button type="button" class="ap-btn ap-btn-fit" data-ap-zoom="fit" title="Fit the whole path">Fit</button>
            <button type="button" class="ap-btn" data-ap-zoom="in" aria-label="Zoom in" title="Zoom in">+</button>
          </div>
        </div>
      </div>
      <div class="ap-chips" id="ap-chips" aria-live="polite"></div>
      <div class="ap-view" id="ap-view" tabindex="-1">
        <svg class="ap-svg" id="ap-svg" role="group" aria-label="Activity path"></svg>
        <svg class="ap-axis" id="ap-axis" aria-hidden="true"></svg>
        <div class="ap-empty" id="ap-empty" hidden></div>
        <aside class="ap-card" id="ap-card" hidden aria-live="polite"></aside>
      </div>
      <div class="ap-legend" aria-hidden="true">
        <span class="ap-key"><svg width="34" height="20"><circle cx="9" cy="10" r="4" class="ap-key-node"/><circle cx="24" cy="10" r="8" class="ap-key-node"/></svg>A day on it: the bigger, the more time</span>
        <span class="ap-key"><svg width="20" height="20"><circle cx="10" cy="10" r="8" class="ap-key-glow"/><circle cx="10" cy="10" r="6" class="ap-key-lit"/></svg>The agent took part</span>
        <span class="ap-key"><svg width="20" height="20"><rect x="3" y="3" width="14" height="14" rx="2" class="ap-key-frame"/></svg>A keepsake</span>
        <span class="ap-key"><svg width="30" height="26"><rect x="2" y="1" width="26" height="24" rx="3" class="ap-key-frame ap-key-great"/></svg>A great piece</span>
        <span class="ap-key" id="ap-key-unread" hidden><svg width="22" height="16"><rect x="2" y="3" width="18" height="10" class="ap-key-unread"/></svg>Not read by Play yet</span>
      </div>
      <p class="ap-rule muted">A day is gold when, of your activities that day on that thing, the agent took part in one - a matter in it became one of its things, or you wrote to it or answered it while it went on.
        <span id="ap-rule-source"></span></p>
    </div>`;
  pane.querySelector("#ap-weeks").addEventListener("change", (event) => {
    apState.weeks = Number(event.target.value) || 8;
    apState.dayW = 0;
    activityPathLoad(true);
  });
  pane.querySelectorAll("[data-ap-zoom]").forEach((button) => button.addEventListener("click", () => {
    const how = button.dataset.apZoom;
    if (how === "fit") {                     // every day in view, however small
      const said = apState.said;
      const view = document.getElementById("ap-view");
      if (!said || !view) return;
      const days = apDaysBetween(said.from, said.to) + 1;
      apState.dayW = Math.max(AP_DAY_LEAST, Math.min(AP_DAY_MOST, (view.clientWidth - AP_PAD_L - AP_PAD_R) / days));
      apState.panX = 0;
      apDraw();
      return;
    }
    apZoomAt(how === "in" ? 1.4 : 1 / 1.4, apState.width / 2);
  }));
  apWire(pane.querySelector("#ap-view"));
}

async function activityPathLoad(force) {
  const pane = document.getElementById("ach-path");
  if (!pane) return;
  apShell(pane);
  if (apState.loading) return;
  // Shown again: drawn again only if its width changed while away (the user, 2026-12-03: "很卡").
  if (apState.said && !force) {
    const view = document.getElementById("ap-view");
    if (!document.getElementById("ap-world") || !view || view.clientWidth !== apState.width) apDraw();
    return;
  }
  apState.loading = true;
  const empty = document.getElementById("ap-empty");
  if (!apState.said && empty) { empty.hidden = false; empty.textContent = "Loading…"; }
  try {
    apState.said = await api.get(`/api/achievements/path?weeks=${apState.weeks}`);
  } catch (_err) {
    if (empty) { empty.hidden = false; empty.textContent = "The activity path could not be read just now."; }
    return;
  } finally {
    apState.loading = false;
  }
  apState.panX = 0;
  apState.panY = 0;
  apState.dayW = 0;
  apCloseCard(false);
  apDraw();
}

function apChips(said) {
  const box = document.getElementById("ap-chips");
  if (!box) return;
  const counts = said.counts || {};
  const trunks = (said.trunks || []).map((one) =>
    `<span class="ap-chip ap-chip-${apEscape(one.id)}"><i></i>${apEscape(AP_TRUNK_WORDS[one.id] || one.id)} <b>${apEscape(apHours(one.minutes))}</b></span>`).join("");
  box.innerHTML = `${trunks}
    <span class="ap-chip ap-chip-lit"><i></i>${apEscape(`Days with the agent: ${counts.lit_days || 0}`)}</span>
    <span class="ap-chip ap-chip-keep"><i></i>${apEscape(`Keepsakes: ${counts.keepsakes || 0}`)}</span>
    ${counts.large ? `<span class="ap-chip ap-chip-keep"><i></i>${apEscape(`Great pieces: ${counts.large}`)}</span>` : ""}`;
  const play = said.source === "play";
  const unread = document.getElementById("ap-key-unread");
  if (unread) unread.hidden = !play;
  const rule = document.getElementById("ap-rule-source");
  if (rule) {
    rule.textContent = play
      ? "The vines are Play's threads, as it read your days; each activity of a day is on the thread Play put it on - on a day read before December 3, 2026, on the day's thread its words match best."
      : "The vines are the projects the heartbeat grouped your tasks into; each task keeps the activities it was made of.";
  }
  const weeks = document.getElementById("ap-weeks");
  if (weeks && AP_WEEKS.includes(Number(said.weeks))) weeks.value = String(said.weeks);
}

/* -- THE LAYOUT, IN CODE ------------------------------------------------------------------------------------------ */
/* THE VINES OF A TRUNK IN LANES OVER ITS GROUND, NO STEM CROSSING A VINE: each vine's stem rises from the ground just
   left of its first day and passes behind the vines below it. The biggest at the top, seen first: each, biggest
   first, in the highest lane free for its days and the room its name needs. Lanes top first. */
function apLanes(branches, xOf) {
  const items = branches.map((branch) => {
    const x0 = xOf(branch.first);
    return { branch, s0: x0 - 30,
      s1: Math.max(xOf(branch.last) + 16, x0 - 6 + Math.min(120, apTextWidth(apBranchTitle(branch), 12) + 10)) };
  });
  items.sort((a, b) => (a.branch.merged - b.branch.merged) || (b.branch.minutes - a.branch.minutes));
  const lanes = [];
  items.forEach((item) => {
    let lane = 0;
    while (lanes[lane] && lanes[lane].some((o) => !(item.s1 + 10 < o.s0 || item.s0 > o.s1 + 10))) lane += 1;
    (lanes[lane] = lanes[lane] || []).push(item);
  });
  return lanes.map((row) => row.map((item) => item.branch).sort((a, b) => (a.first < b.first ? -1 : 1)));
}

/* THE FRAMES OF A LANE: each over its knot, in one of two rows; where they would meet, a run of them set side by side
   and centred on the knots they hang from, so no string runs far. */
function apFrames(frames) {
  const GAP = 6;
  const rowEnd = [-Infinity, -Infinity];
  frames.sort((a, b) => a.x - b.x || b.size - a.size);
  frames.forEach((frame) => {
    const left = frame.x - frame.size / 2;
    let row = rowEnd.findIndex((end) => left >= end + GAP);
    if (row < 0) row = rowEnd[0] <= rowEnd[1] ? 0 : 1;
    frame.row = row;
    rowEnd[row] = Math.max(rowEnd[row], left + frame.size);
  });
  [0, 1].forEach((row) => {
    const blocks = [];
    frames.filter((f) => f.row === row).forEach((frame) => {
      blocks.push({ frames: [frame], width: frame.size, left: frame.x - frame.size / 2 });
      while (blocks.length > 1) {
        const prev = blocks[blocks.length - 2];
        const last = blocks[blocks.length - 1];
        if (prev.left + prev.width + GAP <= last.left) break;
        const all = prev.frames.concat(last.frames);
        let offset = 0;
        let sum = 0;
        all.forEach((f) => { sum += (f.x - f.size / 2) - offset; offset += f.size + GAP; });
        blocks.splice(blocks.length - 2, 2, { frames: all, width: offset - GAP, left: sum / all.length });
      }
    });
    blocks.forEach((block) => {
      let at = block.left;
      block.frames.forEach((f) => { f.left = at; at += f.size + GAP; });
    });
  });
  return frames;
}

function apLayout() {
  const said = apState.said;
  const first = said.from;
  const days = apDaysBetween(first, said.to) + 1;
  const dayW = apState.dayW;
  const xOf = (day) => AP_PAD_L + (apDaysBetween(first, day) + 0.5) * dayW;
  const keepsakes = {};
  (said.keepsakes || []).forEach((one) => { keepsakes[one.id] = one; });
  let most = 1;
  (said.branches || []).forEach((b) => b.nodes.forEach((n) => { most = Math.max(most, n.minutes); }));
  const rMost = Math.max(5, Math.min(13.5, dayW * 0.55));
  const rOf = (minutes) => 2.5 + (rMost - 2.5) * Math.sqrt(Math.max(0, minutes) / most);
  const bands = [];
  let y = AP_TOP;
  (said.trunks || []).forEach((trunk) => {
    const lanes = apLanes((said.branches || []).filter((b) => b.trunk === trunk.id), xOf);
    const top = y;
    y += 44;                                   // room for its sign
    const laid = [];
    // The top lane first; the ground under the last.
    for (let i = 0; i < lanes.length; i += 1) {
      const frames = [];
      lanes[i].forEach((branch) => branch.nodes.forEach((node) => (node.keepsakes || []).forEach((kid) => {
        const one = keepsakes[kid];
        if (one) frames.push({ one, node, branch, x: xOf(node.day), size: AP_FRAME[one.size] || AP_FRAME.small });
      })));
      apFrames(frames);
      const rowH = [0, 1].map((row) => frames.filter((f) => f.row === row).reduce((h, f) => Math.max(h, f.size), 0));
      const frameArea = rowH[0] ? rowH[0] + 12 + (rowH[1] ? rowH[1] + 8 : 0) : 0;
      const vineY = y + frameArea + 15;
      frames.forEach((frame) => {
        frame.top = frame.row === 0 ? vineY - 16 - frame.size : vineY - 16 - rowH[0] - 8 - frame.size;
      });
      laid.push({ branches: lanes[i], vineY, frames, top: y });
      y = vineY + 31;
    }
    const groundY = y + 6;
    bands.push({ trunk, top, groundY, lanes: laid, bottom: groundY + 16 });
    y = groundY + 40;
  });
  const width = AP_PAD_L + days * dayW + AP_PAD_R;
  const unread = new Set(said.unread || []);
  return { first, days, dayW, xOf, rOf, bands, width, height: y + 10, unread, keepsakes };
}

/* -- THE DRAWING ---------------------------------------------------------------------------------------------- */
function apVine(branch, vineY, layout) {
  const seed = apHash(branch.id) * 6.28;
  const wave = (x) => vineY + 2.6 * Math.sin(x / 31 + seed);
  const xs = branch.nodes.map((n) => layout.xOf(n.day));
  const x0 = xs[0];
  const x1 = xs[xs.length - 1];
  let d = `M ${x0.toFixed(1)} ${wave(x0).toFixed(1)}`;
  for (let x = x0 + 8; x < x1; x += 8) d += ` L ${x.toFixed(1)} ${wave(x).toFixed(1)}`;
  if (x1 > x0) d += ` L ${x1.toFixed(1)} ${wave(x1).toFixed(1)}`;
  return { d, wave, xs };
}

function apDraw() {
  const said = apState.said;
  const view = document.getElementById("ap-view");
  const svg = document.getElementById("ap-svg");
  const axis = document.getElementById("ap-axis");
  const empty = document.getElementById("ap-empty");
  if (!said || !view || !svg) return;
  apChips(said);
  apState.width = view.clientWidth || 900;
  apState.height = view.clientHeight || 560;
  const days = apDaysBetween(said.from, said.to) + 1;
  const fit = Math.max(AP_DAY_LEAST, Math.min(AP_DAY_MOST, (apState.width - AP_PAD_L - AP_PAD_R) / days));
  if (!apState.dayW) {
    apState.dayW = Math.max(fit, 12);
    apState.panX = Math.min(0, apState.width - (AP_PAD_L + days * apState.dayW + AP_PAD_R));    // today in view
    apState.panY = 0;
  }
  if (!(said.branches || []).length) {
    svg.innerHTML = "";
    axis.innerHTML = "";
    empty.hidden = false;
    empty.textContent = "Nothing to draw yet - the path grows from what the agent sees you do, a day at a time.";
    return;
  }
  empty.hidden = true;
  const layout = apLayout();
  apState.layout = layout;
  const parts = [];
  parts.push(`<defs>
      <radialGradient id="ap-halo"><stop offset="0.35" class="ap-halo-0"/><stop offset="1" class="ap-halo-1"/></radialGradient>
      <radialGradient id="ap-gold" cx="38%" cy="34%" r="70%"><stop offset="0" class="ap-gold-0"/><stop offset="1" class="ap-gold-1"/></radialGradient>
      <pattern id="ap-hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="7" height="7" class="ap-hatch-bg"/><line x1="0" y1="0" x2="0" y2="7" class="ap-hatch-line"/></pattern>
    </defs>`);
  parts.push(`<g class="ap-world" id="ap-world" transform="translate(${apState.panX} ${apState.panY})">`);
  // The ground: a band each week, days Play has not read hatched, today marked.
  const height = Math.max(layout.height, apState.height - AP_AXIS);
  for (let i = 0; i < layout.days; i += 1) {
    const day = new Date(apDay(said.from).getTime() + i * 86400000);
    const x = AP_PAD_L + i * layout.dayW;
    const text = `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
    if (Math.floor(i / 7) % 2 === 1 && i % 7 === 0) parts.push(`<rect class="ap-week" x="${x}" y="0" width="${Math.min(7, layout.days - i) * layout.dayW}" height="${height}"/>`);
    if (layout.unread.has(text)) {
      parts.push(`<rect class="ap-unread" x="${x}" y="0" width="${layout.dayW}" height="${height}"><title>${apEscape(`${apDate(text)}: not read by Play yet`)}</title></rect>`);
    }
  }
  const todayX = layout.xOf(said.to);
  parts.push(`<line class="ap-today" x1="${todayX}" y1="0" x2="${todayX}" y2="${height}"/>`);
  layout.bands.forEach((band) => {
    const trunk = band.trunk.id;
    const right = AP_PAD_L + layout.days * layout.dayW + 30;
    parts.push(`<rect class="ap-bed ap-t-${trunk}" x="${AP_PAD_L - 44}" y="${band.top}" width="${right - AP_PAD_L + 56}" height="${band.bottom - band.top}" rx="14"/>`);
    // The ground of the line of life: a bed of soil, grass along its edge, the vines rising from it.
    const gy = band.groundY;
    let grass = "";
    for (let gx = AP_PAD_L - 24; gx < right - 6; gx += 9 + 7 * apHash(`${trunk}${gx}`)) {
      const h = 3 + 4 * apHash(`${gx}${trunk}`);
      grass += `M ${gx.toFixed(1)} ${gy} l 1.6 ${-h.toFixed(1)} l 1.6 ${h.toFixed(1)} `;
    }
    // THE GLOWS OF THIS BED, ONE LAYER OVER ITS GROUND (the user, 2026-12-03: "很卡"): a soft halo each, no blur, the
    // layer breathing as one - filled in once its knots and frames are placed.
    const glows = [];
    const glowAt = parts.length + 1;
    parts.push(`<g class="ap-trunk ap-t-${trunk}">
        <rect class="ap-soil" x="${AP_PAD_L - 30}" y="${gy}" width="${right - AP_PAD_L + 30}" height="14" rx="7"/>
        <path class="ap-soil-grain" d="M ${AP_PAD_L - 20} ${gy + 8} H ${right - 10}"/>
        <path class="ap-grass" d="${grass}"/>
      </g>`);
    parts.push("");
    // The stems first: each rises from the ground behind the vines nearer it (a halo round each vine).
    band.lanes.forEach((lane) => lane.branches.forEach((branch) => {
      const { wave, xs } = apVine(branch, lane.vineY, layout);
      const x0 = xs[0];
      const sx = x0 - 26;
      parts.push(`<path class="ap-stem ap-t-${trunk}${branch.merged ? " ap-merged" : ""}" d="M ${sx} ${gy + 2} L ${sx} ${lane.vineY + 22} C ${sx} ${wave(x0) + 6}, ${x0 - 12} ${wave(x0)}, ${x0} ${wave(x0)}"/>`);
    }));
    band.lanes.forEach((lane) => {
      lane.branches.forEach((branch) => {
        const { d, wave, xs } = apVine(branch, lane.vineY, layout);
        const x0 = xs[0];
        parts.push(`<g class="ap-branch ap-t-${trunk}${branch.merged ? " ap-merged" : ""}" data-branch="${apEscape(branch.id)}">`);
        parts.push(`<path class="ap-vine-halo" d="${d}"/><path class="ap-vine" d="${d}"/>`);
        // Leaves along the vine, between its days.
        for (let i = 1; i < xs.length; i += 1) {
          if (xs[i] - xs[i - 1] < 22) continue;
          const lx = (xs[i] + xs[i - 1]) / 2;
          const up = apHash(`${branch.id}${i}`) > 0.5 ? -1 : 1;
          const ly = wave(lx);
          parts.push(`<path class="ap-leaf" d="M ${lx} ${ly} q ${4} ${up * 7} ${10} ${up * 6} q ${-3} ${-up * 6} ${-10} ${-up * 6} z"/>`);
        }
        // Its name, under the vine's start, cut to the room before the next vine of its lane.
        const next = lane.branches.filter((b) => b !== branch && layout.xOf(b.first) > x0)
          .reduce((m, b) => Math.min(m, layout.xOf(b.first) - 20), Infinity);
        const room = Math.min(next, AP_PAD_L + layout.days * layout.dayW + AP_PAD_R - 4) - (x0 - 6);
        const label = apCut(apBranchTitle(branch), room, 12);
        if (label) {
          const end = Math.min(next, AP_PAD_L + layout.days * layout.dayW + AP_PAD_R - 4) - apTextWidth(label, 12) - 4;
          parts.push(`<text class="ap-label" data-x0="${x0 - 6}" data-max="${Math.max(x0 - 6, Math.min(end, layout.xOf(branch.last) - 10)).toFixed(1)}" x="${x0 - 6}" y="${lane.vineY + 26}">${apEscape(label)}</text>`);
        }
        branch.nodes.forEach((node, k) => {
          const x = xs[k];
          const yy = wave(x);
          const r = layout.rOf(node.minutes);
          if (node.lit) glows.push(`<circle class="ap-node-glow" cx="${x.toFixed(1)}" cy="${yy.toFixed(1)}" r="${(r + 9).toFixed(1)}"/>`);
          const tip = `${apBranchTitle(branch)} · ${apDate(node.day)} · ${apHours(node.minutes)}${node.lit ? " · with the agent" : ""}`;
          parts.push(`<g class="ap-node${node.lit ? " ap-lit" : ""}${node.keepsakes ? " ap-has-keep" : ""}" tabindex="0" role="button" data-node="${apEscape(node.id)}" aria-label="${apEscape(tip)}" transform="translate(${x.toFixed(1)} ${yy.toFixed(1)})">`
            + `<circle class="ap-node-hit" r="${Math.max(r + 3, 9).toFixed(1)}"/>`
            + `<circle class="ap-node-dot" r="${r.toFixed(1)}"/>`
            + (r > 7 ? `<circle class="ap-node-shine" cx="${(-r * 0.32).toFixed(1)}" cy="${(-r * 0.34).toFixed(1)}" r="${(r * 0.28).toFixed(1)}"/>` : "")
            + `<title>${apEscape(tip)}</title></g>`);
        });
        parts.push("</g>");
      });
      // The frames, on their strings.
      lane.frames.forEach((frame) => {
        const one = frame.one;
        const node = frame.node;
        const x = layout.xOf(node.day);
        const r = layout.rOf(node.minutes);
        const cx = frame.left + frame.size / 2;
        const bottom = frame.top + frame.size;
        const ny = lane.vineY - r;
        const large = one.size === "large";
        const tip = `${one.name || "A keepsake"} · ${apDate(one.when)}`;
        if (large) glows.push(`<rect class="ap-keep-glow" x="${(frame.left - 14).toFixed(1)}" y="${(frame.top - 14).toFixed(1)}" width="${frame.size + 28}" height="${frame.size + 28}" rx="${(frame.size + 28) / 2}"/>`);
        parts.push(`<path class="ap-string" d="M ${x} ${ny} C ${x} ${ny - 8}, ${cx} ${bottom + 8}, ${cx} ${bottom}"/>`);
        parts.push(`<g class="ap-keep ap-keep-${large ? "large" : "small"}" tabindex="0" role="button" data-keep="${apEscape(one.id)}" aria-label="${apEscape(tip)}" transform="translate(${frame.left.toFixed(1)} ${frame.top.toFixed(1)})">`
          + `<rect class="ap-frame" width="${frame.size}" height="${frame.size}" rx="${large ? 5 : 3}"/>`
          + `<rect class="ap-frame-in" x="${large ? 5 : 3}" y="${large ? 5 : 3}" width="${frame.size - (large ? 10 : 6)}" height="${frame.size - (large ? 10 : 6)}" rx="2"/>`
          + (one.picture_url
            ? `<image href="${apEscape(one.picture_url)}" x="${large ? 6 : 4}" y="${large ? 6 : 4}" width="${frame.size - (large ? 12 : 8)}" height="${frame.size - (large ? 12 : 8)}" preserveAspectRatio="xMidYMid slice"/>`
            : `<path class="ap-frame-star" transform="translate(${frame.size / 2} ${frame.size / 2}) scale(${frame.size / 40})" d="M0 -9 L2.6 -2.8 L9 -2.8 L3.8 1.2 L5.8 7.6 L0 3.8 L-5.8 7.6 L-3.8 1.2 L-9 -2.8 L-2.6 -2.8 Z"/>`)
          + `<rect class="ap-frame-gilt" x="${large ? 4.5 : 2.5}" y="${large ? 4.5 : 2.5}" width="${frame.size - (large ? 9 : 5)}" height="${frame.size - (large ? 9 : 5)}" rx="2"/>`
          + `<circle class="ap-frame-pin" cx="${frame.size / 2}" cy="-1" r="${large ? 2.6 : 1.8}"/>`
          + `<title>${apEscape(tip)}</title></g>`);
      });
    });
    parts[glowAt] = glows.length ? `<g class="ap-glows">${glows.join("")}</g>` : "";
  });
  parts.push("</g>");
  // The trunks' signs, kept at the left as the path moves.
  parts.push(`<g class="ap-signs" id="ap-signs" transform="translate(0 ${apState.panY})">`);
  layout.bands.forEach((band) => {
    const trunk = band.trunk;
    parts.push(`<g class="ap-sign ap-t-${trunk.id}" transform="translate(10 ${band.top + 4})">
        <rect class="ap-sign-board" width="118" height="34" rx="6"/>
        <rect class="ap-sign-edge" x="3" y="3" width="112" height="28" rx="4"/>
        <circle class="ap-sign-dot" cx="15" cy="17" r="5"/>
        <text class="ap-sign-name" x="26" y="15">${apEscape(AP_TRUNK_WORDS[trunk.id] || trunk.id)}</text>
        <text class="ap-sign-time" x="26" y="28">${apEscape(apHours(trunk.minutes))}</text>
      </g>`);
  });
  parts.push("</g>");
  svg.setAttribute("width", apState.width);
  svg.setAttribute("height", Math.max(apState.height - AP_AXIS, 10));
  const hadFocus = svg.contains(document.activeElement);       // drawn again (a zoom): the knot reached kept
  svg.innerHTML = parts.join("");
  apState.drawnDayW = apState.dayW;
  apDrawAxis(layout);
  apClampPan();
  apPlace();
  if (hadFocus && apState.focus) {
    const back = svg.querySelector(`[data-node="${CSS.escape(apState.focus)}"], [data-keep="${CSS.escape(apState.focus)}"]`);
    if (back) back.focus({ preventScroll: true });
  }
  const card = document.getElementById("ap-card");                // the card's mark, drawn anew, marked again
  if (card && !card.hidden && card._from && card._from.dataset) {
    const id = card._from.dataset.node || card._from.dataset.keep;
    const again = id && svg.querySelector(`[data-node="${CSS.escape(id)}"], [data-keep="${CSS.escape(id)}"]`);
    if (again) { again.classList.add("ap-chosen"); card._from = again; }
  }
}

/* The dates along the top: a mark a day, a date where there is room, today named. */
function apDrawAxis(layout) {
  const axis = document.getElementById("ap-axis");
  const said = apState.said;
  if (!axis) return;
  const every = [1, 2, 7, 14, 28].find((n) => n * layout.dayW >= 58) || 28;
  const parts = [`<g id="ap-axis-g" transform="translate(${apState.panX} 0)">`];
  parts.push(`<rect class="ap-axis-bg" x="${-apState.panX}" y="0" width="${apState.width}" height="${AP_AXIS}"/>`);
  const start = apDay(said.from);
  for (let i = 0; i < layout.days; i += 1) {
    const day = new Date(start.getTime() + i * 86400000);
    const x = AP_PAD_L + (i + 0.5) * layout.dayW;
    const monday = day.getDay() === 1;
    parts.push(`<line class="ap-tick${monday ? " ap-tick-week" : ""}" x1="${x}" y1="${AP_AXIS - (monday ? 9 : 5)}" x2="${x}" y2="${AP_AXIS}"/>`);
    const fromEnd = layout.days - 1 - i;
    if (fromEnd % every === 0 && fromEnd !== 0 && fromEnd * layout.dayW > 46) {
      const text = `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, "0")}-${String(day.getDate()).padStart(2, "0")}`;
      parts.push(`<text class="ap-tick-label" x="${x}" y="${AP_AXIS - 14}">${apEscape(apDate(text))}</text>`);
    }
  }
  parts.push(`<text class="ap-tick-label ap-tick-today" x="${layout.xOf(said.to)}" y="${AP_AXIS - 14}">Today</text>`);
  parts.push("</g>");
  axis.setAttribute("width", apState.width);
  axis.setAttribute("height", AP_AXIS);
  axis.innerHTML = parts.join("");
}

/* -- MOVING AND ZOOMING ------------------------------------------------------------------------------------------- */
function apClampPan() {
  const layout = apState.layout;
  if (!layout) return;
  const viewH = apState.height - AP_AXIS;
  const least = Math.min(0, apState.width - (AP_PAD_L + (layout.width - AP_PAD_L) * apStretch()));
  apState.panX = Math.max(least - 20, Math.min(20, apState.panX));
  apState.panY = Math.max(Math.min(0, viewH - layout.height - 10), Math.min(0, apState.panY));
}

function apStretch() {
  return apState.drawnDayW ? apState.dayW / apState.drawnDayW : 1;
}

function apPlace() {
  const world = document.getElementById("ap-world");
  const signs = document.getElementById("ap-signs");
  const axisG = document.getElementById("ap-axis-g");
  // Stretched along the days while a zoom goes on (drawn anew when it stops): the days' left edge kept where it is.
  const k = apStretch();
  const tx = apState.panX + AP_PAD_L * (1 - k);
  const stretch = Math.abs(k - 1) > 0.001 ? ` scale(${k.toFixed(4)} 1)` : "";
  if (world) world.setAttribute("transform", `translate(${tx} ${apState.panY})${stretch}`);
  // A vine's name kept in view while the vine is: slid along it to the left edge when its start has gone by.
  const edge = (AP_PAD_L - 6 - tx) / k;
  if (world) world.querySelectorAll(".ap-label").forEach((label) => {
    const x0 = Number(label.dataset.x0);
    const most = Number(label.dataset.max);
    label.setAttribute("x", Math.min(most, Math.max(x0, edge)).toFixed(1));
  });
  if (signs) signs.setAttribute("transform", `translate(0 ${apState.panY})`);
  if (axisG) {
    axisG.setAttribute("transform", `translate(${tx} 0)${stretch}`);
    const bg = axisG.querySelector(".ap-axis-bg");
    if (bg) { bg.setAttribute("x", -tx / k); bg.setAttribute("width", apState.width / k); }
  }
}

function apZoomAt(factor, atX) {
  if (!apState.said) return;
  const before = apState.dayW;
  const after = Math.max(AP_DAY_LEAST, Math.min(AP_DAY_MOST, before * factor));
  if (Math.abs(after - before) < 0.01) return;
  const dayAt = (atX - apState.panX - AP_PAD_L) / before;
  apState.dayW = after;
  apState.panX = atX - AP_PAD_L - dayAt * after;
  if (!apState.frame) apState.frame = requestAnimationFrame(() => { apState.frame = 0; apClampPan(); apPlace(); });
  clearTimeout(apState.settle);
  const view = document.getElementById("ap-view");
  if (view) view.classList.add("ap-zooming");             // the glows held still till it settles
  apState.settle = setTimeout(() => {
    apState.settle = 0;
    apDraw();
    document.getElementById("ap-view")?.classList.remove("ap-zooming");
  }, AP_SETTLE_MS);
}

function apWire(view) {
  if (!view || view.dataset.apWired) return;
  view.dataset.apWired = "1";
  let down = null;
  view.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || event.target.closest(".ap-card")) return;
    down = { x: event.clientX, y: event.clientY, panX: apState.panX, panY: apState.panY, id: event.pointerId };
    apState.dragged = false;
  });
  view.addEventListener("pointermove", (event) => {
    if (!down || event.pointerId !== down.id) return;
    const dx = event.clientX - down.x;
    const dy = event.clientY - down.y;
    if (!apState.dragged && Math.hypot(dx, dy) < 4) return;
    if (!apState.dragged) {
      apState.dragged = true;
      view.classList.add("ap-dragging");
      try { view.setPointerCapture(event.pointerId); } catch (_err) { /* gone */ }
    }
    apState.panX = down.panX + dx;
    apState.panY = down.panY + dy;
    apClampPan();
    apPlace();
  });
  const up = () => {
    down = null;
    view.classList.remove("ap-dragging");
    setTimeout(() => { apState.dragged = false; }, 0);
  };
  view.addEventListener("pointerup", up);
  view.addEventListener("pointercancel", up);
  view.addEventListener("wheel", (event) => {
    if (event.target.closest(".ap-card")) return;
    event.preventDefault();
    if (Math.abs(event.deltaX) > Math.abs(event.deltaY) || event.shiftKey) {
      apState.panX -= event.shiftKey ? event.deltaY : event.deltaX;
      apClampPan();
      apPlace();
      return;
    }
    const box = view.getBoundingClientRect();
    apZoomAt(Math.exp(-event.deltaY * 0.0016), event.clientX - box.left);
  }, { passive: false });
  view.addEventListener("click", (event) => {
    // A PRESS IN THE CARD IS THE CARD'S (the user, 2026-12-04: a picture's × did nothing - the card, marked as the
    // keepsake it shows, was taken for its frame and opened again at once): its buttons answer on their own.
    if (apState.dragged || event.target.closest(".ap-card")) return;
    const keep = event.target.closest("[data-keep]");
    const node = event.target.closest("[data-node]");
    // PRESSED AGAIN, PUT AWAY (the user, 2026-12-03: "所有的item ... 都是再点击一次取消display").
    if ((keep || node) && apShownFor(keep ? keep.dataset.keep : node.dataset.node)) { apCloseCard(false); return; }
    if (keep) apOpenKeepsake(keep.dataset.keep, keep);
    else if (node) apOpenNode(node.dataset.node, node);
  });
  view.addEventListener("keydown", (event) => {
    if (event.key === "Escape") { apCloseCard(true); return; }
    const mark = event.target.closest("[data-node], [data-keep]");
    if (!mark) return;
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      if (apShownFor(mark.dataset.keep || mark.dataset.node)) { apCloseCard(false); return; }
      if (mark.dataset.keep) apOpenKeepsake(mark.dataset.keep, mark);
      else apOpenNode(mark.dataset.node, mark);
      return;
    }
    if (mark.dataset.node && /^Arrow/.test(event.key)) {
      event.preventDefault();
      apStep(mark.dataset.node, event.key);
    }
  });
  view.addEventListener("focusin", (event) => {
    const mark = event.target.closest("[data-node], [data-keep]");
    if (!mark) return;
    apState.focus = mark.dataset.node || mark.dataset.keep;
    apShow(mark);
  });
  window.addEventListener("resize", () => {
    const pane = document.getElementById("ach-path");
    if (pane && !pane.hidden && apState.said) apDraw();
  });
}

/* A mark brought into view when it is reached with the keys. */
function apShow(mark) {
  const view = document.getElementById("ap-view");
  if (!view || !mark.getBoundingClientRect) return;
  const box = view.getBoundingClientRect();
  const at = mark.getBoundingClientRect();
  let moved = false;
  if (at.left < box.left + AP_PAD_L) { apState.panX += box.left + AP_PAD_L + 20 - at.left; moved = true; }
  if (at.right > box.right - 20) { apState.panX -= at.right - box.right + 40; moved = true; }
  if (at.top < box.top + AP_AXIS) { apState.panY += box.top + AP_AXIS + 20 - at.top; moved = true; }
  if (at.bottom > box.bottom - 10) { apState.panY -= at.bottom - box.bottom + 30; moved = true; }
  if (moved) { apClampPan(); apPlace(); }
}

/* The arrow keys: along the vine left and right; up and down to the nearest day of the vine above or below. */
function apStep(nodeId, key) {
  const layout = apState.layout;
  if (!layout) return;
  const order = [];
  layout.bands.forEach((band) => band.lanes.forEach((lane) => lane.branches.forEach((branch) => order.push(branch))));
  const bi = order.findIndex((b) => b.nodes.some((n) => n.id === nodeId));
  if (bi < 0) return;
  const branch = order[bi];
  const ni = branch.nodes.findIndex((n) => n.id === nodeId);
  let target = null;
  if (key === "ArrowLeft") target = branch.nodes[Math.max(0, ni - 1)];
  else if (key === "ArrowRight") target = branch.nodes[Math.min(branch.nodes.length - 1, ni + 1)];
  else {
    const other = order[bi + (key === "ArrowDown" ? 1 : -1)];
    if (!other) return;
    const day = branch.nodes[ni].day;
    target = other.nodes.reduce((best, n) => (!best || Math.abs(apDaysBetween(day, n.day)) < Math.abs(apDaysBetween(day, best.day)) ? n : best), null);
  }
  if (!target) return;
  const mark = document.querySelector(`#ap-svg [data-node="${CSS.escape(target.id)}"]`);
  if (mark) mark.focus({ preventScroll: true });
}

/* -- THE CARDS ------------------------------------------------------------------------------------------------- */
function apFind(nodeId) {
  for (const branch of apState.said.branches || []) {
    const node = branch.nodes.find((n) => n.id === nodeId);
    if (node) return { branch, node };
  }
  return null;
}

function apCardOpen(html, from) {
  const card = document.getElementById("ap-card");
  if (!card) return;
  card.innerHTML = `<button type="button" class="ap-card-close" aria-label="Close" title="Close">×</button>${html}`;
  card.dataset.shownKeep = "";                  // not data-keep: that marks a frame on the vine
  card.hidden = false;
  card.scrollTop = 0;
  card._from = from || null;
  card.querySelector(".ap-card-close").addEventListener("click", () => apCloseCard(true));
  document.querySelectorAll("#ap-svg .ap-chosen").forEach((one) => one.classList.remove("ap-chosen"));
  if (from) from.classList.add("ap-chosen");
}

/* Whether the card shown is that knot's or that frame's. */
function apShownFor(id) {
  const card = document.getElementById("ap-card");
  const from = card && !card.hidden && card._from && card._from.dataset;
  return Boolean(id && from && (from.node || from.keep) === id);
}

function apCloseCard(refocus) {
  const card = document.getElementById("ap-card");
  if (!card || card.hidden) return;
  card.hidden = true;
  document.querySelectorAll("#ap-svg .ap-chosen").forEach((one) => one.classList.remove("ap-chosen"));
  if (refocus && card._from && document.contains(card._from)) card._from.focus({ preventScroll: true });
}

function apOpenNode(nodeId, from) {
  const found = apFind(nodeId);
  if (!found) return;
  const { branch, node } = found;
  const said = apState.said;
  const trunk = AP_TRUNK_WORDS[branch.trunk] || branch.trunk;
  const marks = (node.marks || []).map((mark) => {
    const span = mark.starts_at ? [apClock(mark.starts_at), apClock(mark.ends_at)].filter(Boolean).join("–") : "";
    const meta = [mark.kind ? mark.kind : "", span, mark.minutes ? apHours(mark.minutes) : "", mark.of || ""].filter(Boolean).join(" · ");
    return `<li><b>${apEscape(mark.title || "")}</b>${meta ? ` <span class="ap-card-meta">${apEscape(meta)}</span>` : ""}${mark.what ? `<br><span class="ap-card-words">${apEscape(mark.what)}</span>` : ""}</li>`;
  }).join("");
  const keeps = (node.keepsakes || []).map((kid) => {
    const one = (said.keepsakes || []).find((k) => k.id === kid);
    if (!one) return "";
    return `<button type="button" class="ap-thumb ap-thumb-${one.size}" data-open-keep="${apEscape(kid)}" title="${apEscape(one.name || "")}">`
      + (one.picture_url ? `<img src="${apEscape(one.picture_url)}" alt="">` : "<span>★</span>")
      + `<span class="ap-thumb-name">${apEscape(one.name || "")}</span></button>`;
  }).join("");
  const of = branch.merged && (node.of || []).length ? `<p class="ap-card-words">${apEscape(node.of.join(" · "))}</p>` : "";
  apCardOpen(`
    <div class="ap-card-kicker ap-t-${apEscape(branch.trunk)}"><i></i>${apEscape(trunk)} · ${apEscape(apDate(node.day, true))}</div>
    <h3 class="ap-card-title">${apEscape(apBranchTitle(branch))}</h3>
    ${branch.summary ? `<p class="ap-card-words">${apEscape(branch.summary)}</p>` : ""}
    ${of}
    <dl class="ap-card-facts">
      <div><dt>That day</dt><dd>${apEscape(apHours(node.minutes))}</dd></div>
      <div><dt>The whole vine</dt><dd>${apEscape(`${apDate(branch.first)} – ${apDate(branch.last)}`)}<br>${apEscape(`${branch.days} days · ${apHours(branch.minutes)}`)}</dd></div>
      <div><dt>Your activities that day</dt><dd>${apEscape(node.activities ? `${node.activities}, ${node.with_agent} with the agent` : "None matched")}</dd></div>
    </dl>
    ${node.lit ? `<p class="ap-card-lit">The agent took part this day.</p>` : ""}
    ${marks ? `<h4>${said.source === "play" ? "What happened" : "What you did"}</h4><ul class="ap-card-marks">${marks}</ul>` : ""}
    ${keeps ? `<h4>Keepsakes</h4><div class="ap-thumbs">${keeps}</div>` : ""}`, from);
  document.querySelectorAll("#ap-card [data-open-keep]").forEach((button) => button.addEventListener("click", () => {
    const mark = document.querySelector(`#ap-svg [data-keep="${CSS.escape(button.dataset.openKeep)}"]`);
    apOpenKeepsake(button.dataset.openKeep, mark || from);
  }));
}

function apOpenKeepsake(kid, from) {
  const said = apState.said;
  const one = (said.keepsakes || []).find((k) => k.id === kid);
  if (!one) return;
  const found = apFind(one.node);
  const where = found ? `${apBranchTitle(found.branch)} · ${apDate(found.node.day)}` : "";
  const kept = [one.project, apDate(one.when, true), one.moment].filter(Boolean).join(" · ");
  apCardOpen(`
    <div class="ap-card-picture ap-card-picture-${one.size}" id="ap-card-picture">
      ${one.picture_url ? `<img src="${apEscape(one.picture_url)}" alt="${apEscape(one.painting_title || one.name || "")}">` : ""}
    </div>
    <div class="ap-card-kicker ap-card-keep-kicker"><i></i>${one.size === "large" ? "A great piece" : "A keepsake"}</div>
    <h3 class="ap-card-title">${apEscape(one.name || "")}</h3>
    ${one.what ? `<p class="ap-card-words ap-card-what">${apEscape(one.what)}</p>` : ""}
    ${kept ? `<p class="ap-card-words"><b>The moment it keeps</b>: ${apEscape(kept)}</p>` : ""}
    ${one.why ? `<p class="ap-card-words ap-card-why">${apEscape(one.why)}</p>` : ""}
    ${one.idea ? `<p class="ap-card-words"><b>The idea</b>: ${apEscape(one.idea)}</p>` : ""}
    ${found ? `<button type="button" class="ap-btn ap-card-to-node" data-to-node="${apEscape(one.node)}">${apEscape(`On the vine: ${where}`)}</button>` : ""}`, from);
  const back = document.querySelector("#ap-card [data-to-node]");
  if (back) back.addEventListener("click", () => {
    const mark = document.querySelector(`#ap-svg [data-node="${CSS.escape(back.dataset.toNode)}"]`);
    if (mark) { mark.focus({ preventScroll: true }); apShow(mark); }
    apOpenNode(back.dataset.toNode, mark);
  });
  // ITS PAINTING AS PLAY'S CARD SHOWS IT: the SVG, in an <img> (nothing of it runs) - the kept picture until then.
  const card = document.getElementById("ap-card");
  if (card) card.dataset.shownKeep = kid;
  if (!one.painting) return;
  const put = (svg) => {
    const box = document.getElementById("ap-card-picture");
    if (!box || !svg || !card || card.hidden || card.dataset.shownKeep !== kid) return;
    box.innerHTML = `<img src="data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}" alt="${apEscape(one.painting_title || one.name || "")}">`;
  };
  if (apState.paintings[kid] !== undefined) { put(apState.paintings[kid]); return; }
  api.get(`/api/achievements/path/painting?id=${encodeURIComponent(kid)}`).then((got) => {
    apState.paintings[kid] = (got && got.svg) || "";
    put(apState.paintings[kid]);
  }).catch(() => { apState.paintings[kid] = ""; });
}
