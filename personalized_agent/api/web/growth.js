/* HOW YOU ARE GROWING (the user, 2026-12-03: "能不能不断显示agent给你的评价，类似你的成长什么的。你有没有什么属性值，agent可以
   根据你的评价给你加上去之类" - "属性值每天评价一次，可以的"; moved from the Overview into the Achievements as its Growth view,
   2026-12-03: "这个要放到achievement里，关键是longitudinal 的growth"): THE GROWTH OVER TIME first - the six together as a
   tall curve over 30 days, 90, or all since the data begins, and each attribute its own small curve under it on the
   same scale; then where each stands today - the hexagon (the user's own data dashed, with the agent's part filled)
   and a row each with its points and level; and the agent's evaluations, the latest large, the earlier ones turning
   one after another (held while pointed at or focused; still for reduced motion), each with what it moved ("+2 Focus").
   Read from /api/growth?days= (agent/growth.py) as the view is opened - growthLoad(), called by achievements.js. Its
   look is the garden's (styles.css .gr-*). */

const growthState = { said: null, at: 0, timer: null, curveKey: "", loading: false, span: "all" };

/* Every few seconds the next earlier evaluation. */
const GROWTH_TURN_MS = 7000;

const GROWTH_ICONS = {
  focus: '<circle cx="10" cy="10" r="7.2" fill="none" stroke="currentColor" stroke-width="1.6"/><circle cx="10" cy="10" r="4" fill="none" stroke="currentColor" stroke-width="1.6"/><circle cx="10" cy="10" r="1.4" fill="currentColor"/>',
  output: '<path d="M3.5 8.5h13l-1.6 7.2a1.6 1.6 0 0 1-1.6 1.3H6.7a1.6 1.6 0 0 1-1.6-1.3z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/><path d="M6.5 8.5 9 3.5M13.5 8.5 11 3.5M7.5 11.5v3M10 11.5v3M12.5 11.5v3" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>',
  social: '<circle cx="7" cy="7" r="2.6" fill="none" stroke="currentColor" stroke-width="1.6"/><circle cx="13.6" cy="8" r="2.2" fill="none" stroke="currentColor" stroke-width="1.5"/><path d="M2.6 16.5c.6-3 2.4-4.6 4.4-4.6s3.8 1.6 4.4 4.6M11.4 12.3c.7-.4 1.4-.6 2.2-.6 1.8 0 3.2 1.4 3.7 4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/>',
  learning: '<path d="M10 5.5C8.2 4.2 5.8 3.8 3 4.2v10.6c2.8-.4 5.2 0 7 1.3 1.8-1.3 4.2-1.7 7-1.3V4.2c-2.8-.4-5.2 0-7 1.3z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/><path d="M10 5.5v10.6" stroke="currentColor" stroke-width="1.4"/>',
  creating: '<path d="M4 16l1-3.6 8.4-8.4a1.8 1.8 0 0 1 2.6 2.6L7.6 15z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/><path d="M12 5.4l2.6 2.6M4 16l3.6-1" stroke="currentColor" stroke-width="1.4" stroke-linecap="round"/>',
  rhythm: '<path d="M14.6 12.6A6.4 6.4 0 0 1 7.4 3.4a6.4 6.4 0 1 0 7.2 9.2z" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round"/><circle cx="15" cy="5" r="1" fill="currentColor"/><circle cx="12.4" cy="2.8" r=".7" fill="currentColor"/>',
};

function growthEscape(text) {
  return String(text ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function growthIcon(key) {
  return `<svg class="gr-icon" viewBox="0 0 20 20" width="20" height="20" aria-hidden="true" focusable="false">${GROWTH_ICONS[key] || ""}</svg>`;
}

function growthLocale() {
  const lang = document.documentElement.lang || "";
  return lang.startsWith("zh") ? "zh-CN" : undefined;
}

function growthDate(text, short) {
  const day = new Date(`${text}T12:00:00`);
  if (Number.isNaN(day.getTime())) return String(text || "");
  return day.toLocaleDateString(growthLocale(), short ? { month: "short", day: "numeric" }
    : { weekday: "long", month: "long", day: "numeric" });
}

function growthReduced() {
  return Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
}

function growthName(said, key) {
  const one = (said.attributes || []).find((a) => a.key === key);
  return one ? one.name : key;
}

/* "+2 Focus" - a small chip for each attribute a day moved; none for a 0. */
function growthChips(said, deltas) {
  const moved = (said.attributes || []).map((a) => [a.key, Number((deltas || {})[a.key] || 0)]).filter(([, d]) => d);
  if (!moved.length) return '<div class="gr-chips"><span class="gr-chip gr-chip-still">Nothing moved</span></div>';
  return `<div class="gr-chips">${moved.map(([key, d]) => `<span class="gr-chip ${d > 0 ? "gr-up" : "gr-down"}">${
    growthIcon(key)}<b>${d > 0 ? "+" : "−"}${Math.abs(d)}</b> <span>${growthEscape(growthName(said, key))}</span></span>`).join("")}</div>`;
}

/* What the user's own data counted for an attribute, in a line. */
function growthMeasure(one) {
  const m = one.measure || {};
  switch (one.key) {
    case "focus": return `Focused work: ${m.minutes_a_day || 0} min a day`;
    case "output": return `Done in 30 days: ${m.things_done || 0} to-dos, ${m.works_done || 0} works`;
    case "social": return `With people: ${m.minutes_a_day || 0} min a day`;
    case "learning": return `Reading and learning: ${m.minutes_a_day || 0} min a day`;
    case "creating": return `Making things: ${m.minutes_a_day || 0} min a day`;
    case "rhythm": return m.too_few ? "Not enough days yet"
      : `Start and end vary by ${Math.round(((m.start_spread || 0) + (m.end_spread || 0)) * 10) / 10} h`;
    default: return "";
  }
}

/* THE HEXAGON: the six, the user's own data dashed, with the agent's part filled. */
function growthRadar(said) {
  const attrs = said.attributes || [];
  const size = 300;
  const cx = 150;
  const cy = 140;
  const r = 92;
  const angle = (i) => (-90 + i * 60) * Math.PI / 180;
  const point = (i, value) => [cx + Math.cos(angle(i)) * r * value / 100, cy + Math.sin(angle(i)) * r * value / 100];
  const poly = (values) => values.map((v, i) => point(i, v).map((n) => n.toFixed(1)).join(",")).join(" ");
  const rings = [25, 50, 75, 100].map((v) => `<polygon class="gr-ring${v === 100 ? " gr-ring-out" : ""}" points="${
    poly(attrs.map(() => v))}"/>`).join("");
  const spokes = attrs.map((_a, i) => {
    const [x, y] = point(i, 100);
    return `<line class="gr-spoke" x1="${cx}" y1="${cy}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}"/>`;
  }).join("");
  const labels = attrs.map((a, i) => {
    const [x, y] = point(i, 124);
    const anchor = Math.abs(x - cx) < 4 ? "middle" : x > cx ? "start" : "end";
    const dy = y < cy - 40 ? -2 : y > cy + 40 ? 12 : 4;
    return `<text class="gr-axis-name" x="${x.toFixed(1)}" y="${(y + dy).toFixed(1)}" text-anchor="${anchor}">${
      growthEscape(a.name)}</text><text class="gr-axis-value" x="${x.toFixed(1)}" y="${(y + dy + 15).toFixed(1)}" text-anchor="${
      anchor}">${a.value}</text>`;
  }).join("");
  const base = poly(attrs.map((a) => Math.max(0, Math.min(100, Number(a.base) || 0))));
  const total = poly(attrs.map((a) => a.value));
  const dots = attrs.map((a, i) => {
    const [x, y] = point(i, a.value);
    return `<circle class="gr-vertex" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="4.5"><title>${growthEscape(a.name)}: ${a.value}</title></circle>`;
  }).join("");
  const label = attrs.map((a) => `${a.name} ${a.value}`).join(", ");
  return `<svg class="gr-radar" viewBox="0 -8 ${size} ${size}" role="img" aria-label="${growthEscape(label)}">
    ${rings}${spokes}
    <polygon class="gr-shape-total" points="${total}"/>
    <polygon class="gr-shape-base" points="${base}"/>
    ${dots}${labels}</svg>`;
}

/* THE SIX, A ROW EACH: its points, its level, its bar - the user's own data and the agent's part told apart. */
function growthRows(said) {
  return (said.attributes || []).map((a) => {
    const base = Math.max(0, Math.min(100, Math.round(Number(a.base) || 0)));
    const part = Number(a.from_agent || 0);
    const value = Number(a.value || 0);
    const partSign = part > 0 ? "+" : part < 0 ? "−" : "±";
    return `<button type="button" class="gr-row" data-gr-key="${growthEscape(a.key)}" title="${growthEscape(a.what || "")}">
      <span class="gr-row-icon">${growthIcon(a.key)}</span>
      <span class="gr-row-main">
        <span class="gr-row-top"><span class="gr-row-name">${growthEscape(a.name)}</span>
          <span class="gr-level"><span>${growthEscape(a.level_name)}</span> · <span>Level</span> <b>${a.level}</b></span></span>
        <span class="gr-bar" aria-hidden="true"><span class="gr-bar-fill" style="width:${value}%"></span><span
          class="gr-bar-base" style="left:${base}%"></span><span class="gr-sprout" style="left:${value}%"></span></span>
        <span class="gr-row-from"><span>${growthEscape(growthMeasure(a))}</span>
          <span class="gr-row-agent"><span>From the agent</span> <b>${partSign}${Math.abs(part)}</b></span></span>
      </span>
      <span class="gr-row-value" aria-label="${growthEscape(`${a.name}: ${value}`)}">${value}<small>/100</small></span>
    </button>`;
  }).join("");
}

/* THE GROWTH OVER TIME, THE VIEW'S HEART (the user, 2026-12-03: "关键是longitudinal 的growth"): the six together (their
   average) as a tall curve over the span asked - 30 days, 90, or all since the data begins - the garden's levels
   faint across it; under it each attribute its own small curve on the same 0-100 scale (six lines in one plot
   cannot be told apart: a panel each). Pointing at a day shows it in all of them; choosing an attribute (its panel,
   or its row below) puts its curve in the large one. */
const GROWTH_SPANS = [["30", "30 days"], ["90", "90 days"], ["all", "All"]];
const GROWTH_LONG_BOX = { w: 900, h: 290, left: 34, right: 78, top: 14, bottom: 30 };
const GROWTH_MULTI_BOX = { w: 220, h: 64, left: 3, right: 3, top: 5, bottom: 3 };

function growthSeries(said, key) {
  return (said.history || []).map((d) => (key ? Number((d.values || {})[key] || 0) : Number(d.overall || 0)));
}

/* How many days the data goes back, the last day shown counted. */
function growthDataDays(said) {
  const span = said.span || {};
  const history = said.history || [];
  if (!span.first_day || !history.length) return history.length;
  const first = new Date(`${span.first_day}T12:00:00`);
  const last = new Date(`${history[history.length - 1].day}T12:00:00`);
  return Math.max(1, Math.round((last - first) / 86400000) + 1);
}

/* The change over the span shown: "+12", "−3", "±0". */
function growthChange(values) {
  if (!values.length) return "";
  const d = Math.round(values[values.length - 1] - values[0]);
  return d > 0 ? `+${d}` : d < 0 ? `−${Math.abs(d)}` : "±0";
}

function growthChangeClass(values) {
  const d = values.length ? Math.round(values[values.length - 1] - values[0]) : 0;
  return d > 0 ? "gr-up" : d < 0 ? "gr-down" : "gr-still";
}

/* A curve laid in its box: where a point and a value go, its line, its area. */
function growthPlot(values, box) {
  const { w, h, left, right, top, bottom } = box;
  const n = values.length;
  const x = (i) => left + (n <= 1 ? (w - left - right) / 2 : i * (w - left - right) / (n - 1));
  const y = (v) => top + (100 - Math.max(0, Math.min(100, v))) * (h - top - bottom) / 100;
  const line = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(" ");
  const area = n ? `${line} L${x(n - 1).toFixed(1)} ${y(0).toFixed(1)} L${x(0).toFixed(1)} ${y(0).toFixed(1)} Z` : "";
  return { x, y, line, area };
}

function growthStep(said) {
  return Math.max(1, Number((said.span || {}).step || 1));
}

/* A point's day: the day, or the week ending on it where a point is a week. */
function growthPointDay(said, i, short = true) {
  const d = (said.history || [])[i];
  if (!d) return "";
  return growthStep(said) > 1 ? `Week to ${growthDate(d.day, true)}` : growthDate(d.day, short);
}

/* The days the agent evaluated, each point's: a seed on it (a week's point: any day of its week). */
function growthSeeded(said) {
  const evaluated = (said.evaluations || []).map((e) => e.day);
  const step = growthStep(said);
  const history = said.history || [];
  return history.map((d, i) => {
    if (step === 1) return evaluated.includes(d.day);
    const end = new Date(`${d.day}T12:00:00`);
    const from = i ? new Date(`${history[i - 1].day}T12:00:00`) : new Date(end.getTime() - step * 86400000);
    return evaluated.some((day) => { const at = new Date(`${day}T12:00:00`); return at > from && at <= end; });
  });
}

/* THE LARGE CURVE. */
function growthLong(said) {
  const host = document.querySelector("#ach-growth .gr-long-plot");
  if (!host) return;
  const history = said.history || [];
  const key = growthState.curveKey;
  const values = growthSeries(said, key);
  const name = document.querySelector("#ach-growth .gr-long-name");
  if (name) name.textContent = key ? growthName(said, key) : "All six together";
  const back = document.querySelector("#ach-growth [data-gr-all]");
  if (back) back.hidden = !key;
  growthLongStats(said);
  if (!history.length) { host.innerHTML = `<p class="gr-card-note">${growthEscape("Nothing counted yet.")}</p>`; return; }
  const box = GROWTH_LONG_BOX;
  const { x, y, line, area } = growthPlot(values, box);
  const right = box.w - box.right;
  const levels = (said.levels || []).filter((one) => one.from > 0).map((one) => `<line class="gr-level-line" x1="${box.left}" x2="${right}"
    y1="${y(one.from).toFixed(1)}" y2="${y(one.from).toFixed(1)}"/><text class="gr-tick" x="${box.left - 8}" y="${(y(one.from) + 3.5).toFixed(1)}"
    text-anchor="end">${one.from}</text><text class="gr-level-name" x="${right + 8}" y="${(y(one.from) + 3.5).toFixed(1)}">${
    growthEscape(one.name)}</text>`).join("");
  const base = `<line class="gr-baseline" x1="${box.left}" x2="${right}" y1="${y(0)}" y2="${y(0)}"/>
    <text class="gr-tick" x="${box.left - 8}" y="${y(0) + 3.5}" text-anchor="end">0</text>`;
  const n = history.length;
  const marks = n <= 1 ? [0] : Array.from(new Set([0, ...[1, 2, 3, 4].map((k) => Math.round(k * (n - 1) / 5)), n - 1]));
  const ticks = marks.map((i) => `<text class="gr-tick" x="${x(i).toFixed(1)}" y="${box.h - 8}" text-anchor="${
    n > 1 && i === 0 ? "start" : i === n - 1 && n > 1 ? "end" : "middle"}">${
    growthEscape(i === n - 1 ? "Today" : growthDate(history[i].day, true))}</text>`).join("");
  const seeded = growthSeeded(said);
  const seeds = history.map((_d, i) => (seeded[i]
    ? `<ellipse class="gr-seed" cx="${x(i).toFixed(1)}" cy="${y(values[i]).toFixed(1)}" rx="3.2" ry="4.4"/>` : "")).join("");
  const last = values[n - 1];
  const end = `<circle class="gr-end" cx="${x(n - 1).toFixed(1)}" cy="${y(last).toFixed(1)}" r="5"/>`;
  const slot = (box.w - box.left - box.right) / Math.max(1, n);
  const hits = history.map((_d, i) => `<rect class="gr-hit" data-gr-day="${i}" x="${(x(i) - slot / 2).toFixed(1)}" y="${box.top}"
    width="${slot.toFixed(1)}" height="${box.h - box.top - box.bottom}"/>`).join("");
  host.innerHTML = `<svg class="gr-long-svg" viewBox="0 0 ${box.w} ${box.h}" role="img" aria-label="${growthEscape(
    `${key ? growthName(said, key) : "All six together"}: ${Math.round(values[0])} → ${Math.round(last)}`)}">
    <defs><linearGradient id="gr-long-fill" x1="0" y1="0" x2="0" y2="1"><stop offset="0" class="gr-fill-top"/><stop offset="1" class="gr-fill-bottom"/></linearGradient></defs>
    ${levels}${base}<path class="gr-long-area" d="${area}"/><path class="gr-long-line" d="${line}"/>${seeds}${end}
    <line class="gr-cross" x1="0" x2="0" y1="${box.top}" y2="${box.h - box.bottom}" hidden/>
    <circle class="gr-cross-dot" r="5" cx="0" cy="0" hidden/>
    ${ticks}${hits}</svg><div class="gr-tip" hidden></div>`;
  const svg = host.querySelector("svg");
  svg.addEventListener("pointermove", (event) => {
    const hit = event.target.closest && event.target.closest("[data-gr-day]");
    if (hit) growthHover(Number(hit.dataset.grDay));
  });
  svg.addEventListener("pointerleave", growthUnhover);
}

/* The number above the large curve: where it stands, how far it came over the span. */
function growthLongStats(said) {
  const host = document.querySelector("#ach-growth .gr-long-stats");
  if (!host) return;
  const key = growthState.curveKey;
  const values = growthSeries(said, key);
  const history = said.history || [];
  const now = key ? Number(((said.attributes || []).find((a) => a.key === key) || {}).value || 0) : growthOverall(said);
  const first = history.length ? history[0].day : "";
  host.innerHTML = `<span class="gr-long-now"><b>${Math.round(now)}</b><span class="gr-long-level">${
    growthEscape(growthLevelName(said, now))}</span></span>${values.length > 1 ? `<span class="gr-long-change ${growthChangeClass(values)}"><b>${
    growthChange(values)}</b> <span>${growthEscape(`since ${growthDate(first, true)}`)}</span></span>` : ""}`;
}

/* EACH ATTRIBUTE, ITS OWN SMALL CURVE - the same scale as the large one. */
function growthMultiples(said) {
  const box = GROWTH_MULTI_BOX;
  return (said.attributes || []).map((a) => {
    const values = growthSeries(said, a.key);
    const { y, line, area } = growthPlot(values, box);
    const on = growthState.curveKey === a.key;
    return `<button type="button" class="gr-multi${on ? " gr-on" : ""}" data-gr-key="${growthEscape(a.key)}" aria-pressed="${on}"
      title="${growthEscape(a.what || "")}">
      <span class="gr-multi-head"><span class="gr-multi-icon">${growthIcon(a.key)}</span><span class="gr-multi-name">${
        growthEscape(a.name)}</span><span class="gr-multi-value" data-gr-now="${growthEscape(a.key)}">${a.value}</span><span
        class="gr-multi-change ${growthChangeClass(values)}">${growthChange(values)}</span></span>
      <svg class="gr-multi-svg" viewBox="0 0 ${box.w} ${box.h}" preserveAspectRatio="none" aria-hidden="true" focusable="false">
        <line class="gr-multi-mid" x1="0" x2="${box.w}" y1="${y(50)}" y2="${y(50)}"/>
        <line class="gr-multi-base" x1="0" x2="${box.w}" y1="${y(0)}" y2="${y(0)}"/>
        <path class="gr-multi-area" d="${area}"/><path class="gr-multi-line" d="${line}"/>
        <line class="gr-multi-cross" x1="0" x2="0" y1="0" y2="${box.h}" hidden/></svg>
    </button>`;
  }).join("");
}

/* A DAY POINTED AT - in the large curve or a small one: shown in all of them. */
function growthHover(i) {
  const said = growthState.said;
  const history = (said || {}).history || [];
  const d = history[i];
  if (!d) return;
  const key = growthState.curveKey;
  const values = growthSeries(said, key);
  const { x, y } = growthPlot(values, GROWTH_LONG_BOX);
  const host = document.querySelector("#ach-growth .gr-long-plot");
  const svg = host && host.querySelector("svg");
  if (svg) {
    const cross = svg.querySelector(".gr-cross");
    const dot = svg.querySelector(".gr-cross-dot");
    cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.removeAttribute("hidden");
    dot.setAttribute("cx", x(i)); dot.setAttribute("cy", y(values[i])); dot.removeAttribute("hidden");
    const tip = host.querySelector(".gr-tip");
    const seeded = growthSeeded(said)[i];
    tip.innerHTML = `<div class="gr-tip-day">${growthEscape(growthPointDay(said, i))}</div>
      <div class="gr-tip-overall"><span>${growthEscape(key ? growthName(said, key) : "All six together")}</span> <b>${
        Math.round(values[i])}</b></div>
      <div class="gr-tip-six">${(said.attributes || []).map((a) => `<span${a.key === key ? ' class="gr-tip-on"' : ""}><span>${
        growthEscape(a.name)}</span> <b>${(d.values || {})[a.key] ?? ""}</b></span>`).join("")}</div>${
      seeded ? `<div class="gr-tip-note">${growthEscape("Evaluated by the agent")}</div>` : ""}`;
    tip.hidden = false;
    const box = svg.getBoundingClientRect();
    const scale = box.width / GROWTH_LONG_BOX.w;
    const px = x(i) * scale;
    tip.style.left = `${Math.min(box.width - tip.offsetWidth - 2, Math.max(2, px + (px > box.width / 2 ? -tip.offsetWidth - 14 : 14)))}px`;
    tip.style.top = `${Math.max(0, Math.min(box.height - tip.offsetHeight, y(values[i]) * scale - tip.offsetHeight / 2))}px`;
  }
  const small = growthPlot(history.map(() => 0), GROWTH_MULTI_BOX);
  document.querySelectorAll("#ach-growth .gr-multi").forEach((one) => {
    const cross = one.querySelector(".gr-multi-cross");
    if (cross) { cross.setAttribute("x1", small.x(i)); cross.setAttribute("x2", small.x(i)); cross.removeAttribute("hidden"); }
    const now = one.querySelector("[data-gr-now]");
    if (now) { now.textContent = String((d.values || {})[one.dataset.grKey] ?? ""); now.classList.add("gr-then"); }
  });
}

function growthUnhover() {
  const host = document.querySelector("#ach-growth .gr-long-plot");
  if (host) {
    host.querySelectorAll(".gr-cross, .gr-cross-dot").forEach((one) => one.setAttribute("hidden", ""));
    const tip = host.querySelector(".gr-tip");
    if (tip) tip.hidden = true;
  }
  const attrs = ((growthState.said || {}).attributes) || [];
  document.querySelectorAll("#ach-growth .gr-multi").forEach((one) => {
    one.querySelector(".gr-multi-cross")?.setAttribute("hidden", "");
    const now = one.querySelector("[data-gr-now]");
    const a = attrs.find((attr) => attr.key === one.dataset.grKey);
    if (now && a) { now.textContent = String(a.value); now.classList.remove("gr-then"); }
  });
}

/* An attribute chosen for the large curve - or, chosen again, all six together. */
function growthChoose(key) {
  if (!growthState.said) return;
  growthState.curveKey = growthState.curveKey === key ? "" : key;
  document.querySelectorAll("#ach-growth [data-gr-key]").forEach((one) => {
    const on = one.dataset.grKey === growthState.curveKey;
    one.classList.toggle("gr-on", on);
    if (one.classList.contains("gr-multi")) one.setAttribute("aria-pressed", on ? "true" : "false");
  });
  growthLong(growthState.said);
}

function growthTable(said) {
  const attrs = said.attributes || [];
  const rows = (said.history || []).slice().reverse().map((d, back, all) => `<tr><td>${
    growthEscape(growthPointDay(said, all.length - 1 - back))}</td><td>${Math.round(Number(d.overall || 0))}</td>${
    attrs.map((a) => `<td>${(d.values || {})[a.key] ?? ""}</td>`).join("")}</tr>`).join("");
  return `<details class="gr-table-view"><summary>As a table</summary><table><thead><tr><th>Day</th><th>Overall</th>${
    attrs.map((a) => `<th>${growthEscape(a.name)}</th>`).join("")}</tr></thead><tbody>${rows}</tbody></table></details>`;
}

/* The spans to choose from: those the data reaches past, and All. */
function growthSpans(said) {
  const days = growthDataDays(said);
  const asked = String(growthState.span);
  const shown = GROWTH_SPANS.filter(([value]) => value === "all" || Number(value) < days || value === asked);
  if (shown.length < 2) return "";
  return `<div class="gr-spans" role="group" aria-label="Span shown">${shown.map(([value, label]) => `<button type="button"
    class="gr-span${value === asked ? " gr-on" : ""}" data-gr-span="${value}" aria-pressed="${value === asked}">${
    growthEscape(label)}</button>`).join("")}</div>`;
}

/* THE EVALUATIONS: the latest, large; the earlier ones turning below it. */
function growthNotes(said) {
  const evaluations = said.evaluations || [];
  if (!evaluations.length) {
    const off = said.on === false;
    return `<div class="gr-note gr-note-empty">
      <div class="gr-note-pin" aria-hidden="true"></div>
      <div class="gr-note-label">The agent's evaluation</div>
      <p class="gr-note-text">${growthEscape(off ? "Growth is turned off." : "No evaluation yet.")}</p>
      <p class="gr-note-plain">${growthEscape(off
        ? "The agent no longer evaluates your days. Your attributes still show what your own data counts. Turn it on in Settings > Functions."
        : "After a day at the computer, the agent writes a few words on it the next morning, and moves your attributes a little.")}</p>
    </div>`;
  }
  const latest = evaluations[0];
  const earlier = evaluations.slice(1);
  return `<div class="gr-note">
      <div class="gr-note-pin" aria-hidden="true"></div>
      <div class="gr-note-label"><span>The agent's evaluation</span> · <span class="gr-note-day">${growthEscape(growthDate(latest.day))}</span></div>
      <p class="gr-note-text gr-said">${growthEscape(latest.text)}</p>
      ${growthChips(said, latest.deltas)}
      ${said.on === false ? `<p class="gr-note-plain">${growthEscape("Growth is turned off: no new evaluations. Turn it on in Settings > Functions.")}</p>` : ""}
    </div>
    ${earlier.length ? `<div class="gr-ticker" tabindex="0" aria-roledescription="ticker" aria-label="Earlier evaluations">
      <div class="gr-ticker-head"><span>Earlier evaluations</span>
        <span class="gr-ticker-nav"><button type="button" class="gr-ticker-btn" data-gr-turn="-1" aria-label="Previous">‹</button><span
          class="gr-ticker-count"></span><button type="button" class="gr-ticker-btn" data-gr-turn="1" aria-label="Next">›</button></span></div>
      <div class="gr-ticker-window" aria-live="off"><div class="gr-ticker-item"></div></div>
    </div>` : ""}`;
}

function growthTurn(step) {
  const said = growthState.said;
  const earlier = ((said || {}).evaluations || []).slice(1);
  const item = document.querySelector("#ach-growth .gr-ticker-item");
  const count = document.querySelector("#ach-growth .gr-ticker-count");
  if (!earlier.length || !item) return;
  growthState.at = (growthState.at + step + earlier.length) % earlier.length;
  const one = earlier[growthState.at];
  const fill = () => {
    item.innerHTML = `<div class="gr-ticker-day">${growthEscape(growthDate(one.day))}</div>
      <p class="gr-ticker-text gr-said">${growthEscape(one.text)}</p>${growthChips(said, one.deltas)}`;
    if (count) count.textContent = `${growthState.at + 1} / ${earlier.length}`;
  };
  if (growthReduced() || !step) { fill(); return; }
  item.classList.add("gr-leaving");
  setTimeout(() => {
    fill();
    item.classList.remove("gr-leaving");
    item.classList.add("gr-arriving");
    void item.offsetWidth;                 // laid out where it arrives from, then let go to slide in
    item.classList.remove("gr-arriving");
  }, 260);
}

function growthHeld() {
  const ticker = document.querySelector("#ach-growth .gr-ticker");
  if (!ticker || document.hidden || !ticker.offsetParent) return true;
  return ticker.matches(":hover") || ticker.contains(document.activeElement);
}

function growthStartTicker() {
  if (growthState.timer) clearInterval(growthState.timer);
  growthState.timer = null;
  growthState.at = 0;
  growthTurn(0);
  if (growthReduced()) return;
  growthState.timer = setInterval(() => {
    if (!document.querySelector("#ach-growth .gr-ticker")) { clearInterval(growthState.timer); growthState.timer = null; return; }
    if (!growthHeld()) growthTurn(1);
  }, GROWTH_TURN_MS);
}

function growthOverall(said) {
  const attrs = said.attributes || [];
  if (!attrs.length) return 0;
  return Math.round(attrs.reduce((sum, a) => sum + Number(a.value || 0), 0) / attrs.length);
}

function growthLevelName(said, value) {
  let name = "";
  (said.levels || []).forEach((one) => { if (value >= one.from) name = one.name; });
  return name;
}

function growthDraw(said) {
  const host = document.getElementById("ach-growth");
  if (!host) return;
  const overall = growthOverall(said);
  const step = growthStep(said);
  host.innerHTML = `<div class="gr-board">
    <div class="gr-card gr-long-card">
      <div class="gr-long-head">
        <div class="gr-long-titles">
          <h2 class="gr-long-title">How you are growing</h2>
          <div class="gr-long-sub"><span class="gr-long-name"></span><button type="button" class="gr-all" data-gr-all hidden>Show all six together</button></div>
        </div>
        <div class="gr-long-stats"></div>
        ${growthSpans(said)}
      </div>
      <div class="gr-long-plot"></div>
      <p class="gr-card-note">${growthEscape(step > 1 ? "A point a week, on its last day. Each is counted from the 30 days up to it."
        : "Each day's values, counted from the 30 days up to it.")} ${growthEscape("A seed marks a day the agent evaluated.")}</p>
      <div class="gr-multiples-head"><span class="gr-card-title">Each attribute over the same time</span>
        <span class="gr-card-note">Choose one to see it above</span></div>
      <div class="gr-multiples">${growthMultiples(said)}</div>
      ${growthTable(said)}
    </div>
    <div class="gr-top">
      <div class="gr-card gr-radar-card">
        <div class="gr-card-head"><span class="gr-card-title">Your six attributes</span>
          <span class="gr-overall"><span>Overall</span> <b>${overall}</b> · <span>${growthEscape(growthLevelName(said, overall))}</span></span></div>
        ${growthRadar(said)}
        <div class="gr-legend">
          <span><i class="gr-key gr-key-total"></i><span>With the agent's part</span></span>
          <span><i class="gr-key gr-key-base"></i><span>From your data</span></span>
        </div>
      </div>
      <div class="gr-card gr-rows-card">
        <div class="gr-card-head"><span class="gr-card-title">Where each stands</span>
          <span class="gr-card-note">Points out of 100</span></div>
        <div class="gr-rows">${growthRows(said)}</div>
      </div>
    </div>
    <div class="gr-notes">${growthNotes(said)}</div>
  </div>`;
  growthLong(said);
  growthStartTicker();
}

/* Read from /api/growth over the span chosen ("all" first: the growth over time is what this view is for). */
async function growthLoad(span) {
  const host = document.getElementById("ach-growth");
  if (!host || growthState.loading) return;
  // Shown again soon, on the same span: kept as drawn, not read again (the user, 2026-12-03: "很卡").
  if ((span === undefined || String(span) === growthState.span) && growthState.said
      && Date.now() - (growthState.readAt || 0) < 60 * 1000 && host.querySelector(".gr-board")) return;
  if (span !== undefined) growthState.span = String(span);
  growthState.loading = true;
  if (!growthState.said) host.innerHTML = `<div class="gr-board"><p class="gr-card-note gr-failed">${growthEscape("Loading…")}</p></div>`;
  try {
    const path = `/api/growth?days=${encodeURIComponent(growthState.span)}`;
    const said = typeof api !== "undefined" ? await api.get(path)
      : await (await fetch(path, { headers: { Accept: "application/json" } })).json();
    growthState.said = said;
    growthState.readAt = Date.now();
    growthDraw(said);
  } catch (_err) {
    host.innerHTML = `<div class="gr-board"><p class="gr-card-note gr-failed">${growthEscape("How you are growing could not be read just now.")}</p></div>`;
  } finally {
    growthState.loading = false;
  }
}

(() => {
  document.addEventListener("click", (event) => {
    if (!event.target.closest) return;
    const span = event.target.closest("#ach-growth [data-gr-span]");
    if (span) { if (span.dataset.grSpan !== growthState.span) growthLoad(span.dataset.grSpan); return; }
    if (event.target.closest("#ach-growth [data-gr-all]")) { growthChoose(growthState.curveKey); return; }
    const chosen = event.target.closest("#ach-growth [data-gr-key]");
    if (chosen) { growthChoose(chosen.dataset.grKey); return; }
    const turn = event.target.closest("#ach-growth [data-gr-turn]");
    if (turn) growthTurn(Number(turn.dataset.grTurn) || 1);
  });
  // A day pointed at in a small curve: shown in all of them.
  document.addEventListener("pointermove", (event) => {
    const svg = event.target.closest && event.target.closest("#ach-growth .gr-multi-svg");
    const n = ((growthState.said || {}).history || []).length;
    if (!svg || !n) return;
    const box = svg.getBoundingClientRect();
    const share = Math.max(0, Math.min(1, (event.clientX - box.left) / Math.max(1, box.width)));
    growthHover(Math.round(share * (n - 1)));
  });
  document.addEventListener("pointerout", (event) => {
    const svg = event.target.closest && event.target.closest("#ach-growth .gr-multi-svg");
    if (svg && !(event.relatedTarget && svg.contains(event.relatedTarget))) growthUnhover();
  });
  document.addEventListener("keydown", (event) => {
    const ticker = event.target.closest && event.target.closest("#ach-growth .gr-ticker");
    if (!ticker || (event.key !== "ArrowLeft" && event.key !== "ArrowRight")) return;
    event.preventDefault();
    growthTurn(event.key === "ArrowLeft" ? -1 : 1);
  });
  let again = null;
  window.addEventListener("resize", () => {
    clearTimeout(again);
    again = setTimeout(() => { if (growthState.said && document.querySelector("#ach-growth .gr-long-plot")) growthUnhover(); }, 150);
  });
})();
