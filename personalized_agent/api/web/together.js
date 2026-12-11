/* THE OVERVIEW (the user, 2026-12-03: "你做一个新的overview panel( 在那个打开的main panel里)。 里面是avatar的形象，然后有使用
   时长，和avatar的互动次数，等等"): the avatar alive (app.js drawAvatarStage - as Settings drew it), how long it has
   been with the user, how often they talked with it and what it did for them; THE AGENT'S PART ("这个要画整个电脑上的操作和
   有personal agent参与的操作，然后有个agent involvement rate的计算" - "显示参与率是最近30天的，然后每天的ratio有
   longitudional的"): each day's time at the computer and the part of it with the agent, its share over the 30 days and
   day by day; and THE AVATARS ("你setting里换avatar放到overview里，里面每个avatar有一个description"): each with what it is
   like, the one worn chosen here, and what it is called.
   DRAWN AS A MELON PATCH (the user, 2026-12-03, of the mockups: "我觉得V2最好"): a sign, a taped note and a wooden
   dial in the patch at dusk; seed packets for the parts; a ledger of tags; a raised bed and a vine for the 30 days.
   Read from /api/overview/together (agent/together.py) each time the tab is opened. Counted, never recorded here. */

const togetherState = { loading: false, said: null, chosen: "", name: "" };

function togetherHours(minutes) {
  const whole = Math.max(0, Math.round(Number(minutes) || 0));
  const hours = Math.floor(whole / 60);
  const rest = whole % 60;
  if (!hours) return `${rest} min`;
  return `${hours} h ${rest} min`;          // (the minutes always said: "{0} h {1} min" is one of the words)
}

function togetherShare(rate) {
  return rate === null || rate === undefined ? "–" : `${Math.round(Number(rate) * 100)}%`;
}

function togetherDate(text) {
  const day = new Date(`${text}T12:00:00`);
  if (Number.isNaN(day.getTime())) return String(text || "");
  const locale = document.documentElement.lang && document.documentElement.lang.startsWith("zh") ? "zh-CN" : undefined;
  return day.toLocaleDateString(locale, { year: "numeric", month: "long", day: "numeric" });
}

function togetherSet(id, text) {
  const element = document.getElementById(id);
  if (element) element.textContent = text;
}

/* A TIP OVER A CHART, above the mark pointed at (or reached with the keys) - under it where there is no room above.
   The mark an element, or anything with a box (a day's point on the vine). */
function togetherTip(tip, mark, lines) {
  if (!tip || !mark) return;
  tip.innerHTML = lines.map((one) => `<div>${escapeHtml(one)}</div>`).join("");
  tip.hidden = false;
  const box = (tip.offsetParent || tip.parentElement).getBoundingClientRect();
  const at = mark.getBoundingClientRect();
  const width = tip.offsetWidth || 200;
  const height = tip.offsetHeight || 80;
  const above = at.top - box.top - height - 12;
  if (above >= 4) {
    tip.style.left = `${Math.min(box.width - width - 4, Math.max(4, at.left - box.left + at.width / 2 - width / 2))}px`;
    tip.style.top = `${above}px`;
    return;
  }
  // No room above (a tall plant, a day high on the vine): beside it, to the right where there is room, else the left.
  const right = at.right - box.left + 10;
  tip.style.left = `${right + width <= box.width - 4 ? right : Math.max(4, at.left - box.left - width - 10)}px`;
  tip.style.top = `${Math.min(Math.max(4, at.top - box.top), Math.max(4, box.height - height - 4))}px`;
}

function togetherLocale() {
  return document.documentElement.lang && document.documentElement.lang.startsWith("zh") ? "zh-CN" : undefined;
}

/* A day as the charts' feet write it: its month and day. */
function togetherShort(text) {
  const day = new Date(`${text}T12:00:00`);
  if (Number.isNaN(day.getTime())) return String(text || "");
  return day.toLocaleDateString(togetherLocale(), { month: "short", day: "numeric" });
}

function togetherKnown(value) {
  return value !== null && value !== undefined && value !== "" && !Number.isNaN(Number(value));
}

function togetherDayLines(one) {
  if (!one.minutes) return [togetherDate(one.day), "Not at the computer"];
  return [togetherDate(one.day), `At the computer: ${togetherHours(one.minutes)}`,
    `With the agent: ${togetherHours(one.with_agent)} (${togetherShare(one.with_agent / one.minutes)})`,
    `Talking with it: ${togetherHours(one.talking)}`, `Working for you: ${togetherHours(one.working)}`];
}

/* A DAY'S SHARE, WEIGHED: the share and its parts. */
function togetherRateLines(one) {
  if (one.rate === null || one.rate === undefined) return [togetherDate(one.day), "Nothing to count"];
  const parts = one.parts || {};
  const acts = one.activities || {};
  const matters = one.matters || {};
  return [togetherDate(one.day), `Share: ${togetherShare(one.rate)}`,
    `Time: ${togetherShare(parts.time)}`,
    `Activities: ${togetherShare(parts.activities)} (${acts.with_agent || 0} of ${acts.count || 0})`,
    `Matters: ${togetherShare(parts.matters)} (${matters.taken_up || 0} of ${matters.noticed || 0} taken on)`];
}

/* HOW THE SHARE IS WEIGHED: each part - its name, the short name on the dial, its colour there, what it counts. */
const TOGETHER_PARTS = [
  ["time", "Time at the computer", "Time", "#f2b53c",
    "A quarter hour you talked with it or answered it counts whole; one it only worked for you in the background, half."],
  ["activities", "Your activities", "Activities", "#6fbf4a",
    "Those tied to a matter it took on, or that you talked with it during."],
  ["matters", "Your matters", "Matters", "#e5534b",
    "Of the matters it noticed, the share it took on; and of those over, the share done with its help."],
];

/* Each part's picture on its seed packet: a sunflower clock, a basket of sprouts, a slice of melon. */
const TOGETHER_ART = {
  time: `<svg width="84" height="84" viewBox="0 0 92 92" aria-hidden="true" focusable="false"><g transform="translate(46 46)">${
    Array.from({ length: 12 }, (_, i) => `<ellipse rx="7" ry="16" cy="-28" fill="#ffd66b" transform="rotate(${i * 30})"/>`).join("")
  }<circle r="25" fill="#7a4a22"/><circle r="19" fill="#fff4d6"/><path d="M0 0 v-13 M0 0 l9 5" stroke="#5e3a1f" stroke-width="3" stroke-linecap="round"/><circle r="2.5" fill="#5e3a1f"/></g></svg>`,
  activities: `<svg width="84" height="84" viewBox="0 0 92 92" aria-hidden="true" focusable="false"><path d="M30 44 q-10 -22 4 -30 q8 14 -4 30z" fill="#7cc354"/><path d="M46 42 q-4 -28 12 -32 q4 18 -12 32z" fill="#5fae4a"/><path d="M58 46 q8 -20 22 -16 q-6 14 -22 16z" fill="#8ed162"/><path d="M14 44 h64 l-7 36 h-50z" fill="#d49a58"/><path d="M16 54 h60 M18 64 h56 M20 73 h52" stroke="#9b6532" stroke-width="3"/><path d="M28 44 v36 M42 44 v36 M56 44 v36 M68 44 v36" stroke="#b37a40" stroke-width="2"/><rect x="10" y="40" width="72" height="8" rx="4" fill="#b37a40"/></svg>`,
  matters: `<svg width="84" height="84" viewBox="0 0 92 92" aria-hidden="true" focusable="false"><path d="M8 40 a38 38 0 0 0 76 0z" fill="#2f7430"/><path d="M13 40 a33 33 0 0 0 66 0z" fill="#b9e08a"/><path d="M17 40 a29 29 0 0 0 58 0z" fill="#ef5b52"/><g fill="#2a1a12"><ellipse cx="32" cy="52" rx="2" ry="3.4" transform="rotate(-20 32 52)"/><ellipse cx="46" cy="58" rx="2" ry="3.4"/><ellipse cx="60" cy="52" rx="2" ry="3.4" transform="rotate(20 60 52)"/><ellipse cx="39" cy="46" rx="2" ry="3.2" transform="rotate(-10 39 46)"/><ellipse cx="53" cy="46" rx="2" ry="3.2" transform="rotate(10 53 46)"/></g><path d="M46 24 q8 -16 22 -12 q-8 12 -22 12z" fill="#7cc354"/></svg>`,
};

/* Each part's weight as it counted: a part with nothing to count is left out and the others' weights taken as the
   whole (agent/together.py _weighed) - so what each adds sums to the share. */
function togetherWeighed(involved) {
  const parts = involved.parts || {};
  const weights = involved.weights || {};
  const whole = TOGETHER_PARTS.reduce((sum, [key]) => sum + (togetherKnown(parts[key]) ? Number(weights[key]) || 0 : 0), 0);
  const out = {};
  TOGETHER_PARTS.forEach(([key]) => {
    out[key] = whole && togetherKnown(parts[key]) ? (Number(weights[key]) || 0) / whole : null;
  });
  return out;
}

/* THE DAY ON THE PATCH'S CLOCK: the date, and the season and its day (seasons as the months fall: winter from
   December). */
const TOGETHER_SEASONS = [[11, "Winter"], [8, "Autumn"], [5, "Summer"], [2, "Spring"]];
function togetherHud(now = new Date()) {
  togetherSet("tg-hud-day", now.toLocaleDateString(togetherLocale(), { weekday: "short", month: "short", day: "numeric" }));
  const month = now.getMonth();
  const [from, name] = TOGETHER_SEASONS.find(([first]) => month >= first) || [11, "Winter"];
  const start = Date.UTC(month < 2 ? now.getFullYear() - 1 : now.getFullYear(), from, 1);
  const today = Date.UTC(now.getFullYear(), month, now.getDate());
  togetherSet("tg-hud-season", `${name}, day ${Math.round((today - start) / 86400000) + 1}`);
}

/* THE WOODEN DIAL: the 30 days' share as a ring from the top, each part's weighed piece in its own colour, a sprout
   where it has grown to; the parts' own shares on chips under it. */
function togetherDial(involved) {
  const rate = involved.rate;
  const big = document.getElementById("tg-rate");
  if (big) big.innerHTML = togetherKnown(rate) ? `${Math.round(Number(rate) * 100)}<small>%</small>` : "–";
  const parts = involved.parts || {};
  const weighed = togetherWeighed(involved);
  const svg = document.getElementById("tg-dial-svg");
  if (svg) {
    const c = 150;
    const r = 102;
    const around = 2 * Math.PI * r;
    let drawn = `<circle cx="${c}" cy="${c}" r="${r}" fill="none" stroke="#f1e0bb" stroke-opacity=".92" stroke-width="22"/>`;
    for (let i = 0; i < 20; i += 1) {
      const a = (i / 20) * 2 * Math.PI - Math.PI / 2;
      const big5 = i % 5 === 0;
      const r1 = r + 15;
      const r2 = r + (big5 ? 25 : 20);
      drawn += `<line x1="${(c + r1 * Math.cos(a)).toFixed(1)}" y1="${(c + r1 * Math.sin(a)).toFixed(1)}" `
        + `x2="${(c + r2 * Math.cos(a)).toFixed(1)}" y2="${(c + r2 * Math.sin(a)).toFixed(1)}" stroke="#f6dfb8" `
        + `stroke-opacity="${big5 ? 0.8 : 0.4}" stroke-width="${big5 ? 2.4 : 1.4}" stroke-linecap="round"/>`;
    }
    let at = 0;
    TOGETHER_PARTS.forEach(([key, , , colour]) => {
      if (weighed[key] === null) return;
      const piece = Math.max(0, Math.min(1, Number(parts[key]))) * weighed[key];
      const length = piece * around;
      if (length >= 1) {
        drawn += `<circle class="tg-dial-arc" cx="${c}" cy="${c}" r="${r}" fill="none" stroke="${colour}" stroke-width="22" `
          + `stroke-dasharray="${Math.max(1, length - 2).toFixed(1)} ${around.toFixed(1)}" `
          + `stroke-dashoffset="${(-at * around).toFixed(1)}" transform="rotate(-90 ${c} ${c})"/>`;
      }
      at += piece;
    });
    if (togetherKnown(rate)) {
      const a = Math.min(1, Number(rate)) * 2 * Math.PI - Math.PI / 2;
      drawn += `<g transform="translate(${(c + r * Math.cos(a)).toFixed(1)} ${(c + r * Math.sin(a)).toFixed(1)})">`
        + `<circle r="9" fill="#fff4dc" stroke="#5e3a1f" stroke-width="2"/><path d="M0 4 v-6 M0 -1 q-6 -6 -7 0 q5 3 7 0 `
        + `M0 -2 q5 -7 8 -1 q-5 3 -8 1" stroke="#2f7430" stroke-width="1.4" fill="#5fae4a"/></g>`;
    }
    drawn += `<text x="${c}" y="${c - r - 30}" text-anchor="middle" class="tg-dial-mark">0%</text>`
      + `<text x="${c}" y="${c + r + 40}" text-anchor="middle" class="tg-dial-mark">50%</text>`;
    svg.innerHTML = drawn;
  }
  const key = document.getElementById("tg-dial-key");
  if (key) {
    key.innerHTML = TOGETHER_PARTS.map(([part, , short, colour]) => `<span class="tg-chip"><i style="background:${colour}"></i>`
      + `<span>${escapeHtml(short)}</span> <b>${togetherShare(parts[part])}</b></span>`).join("");
  }
}

/* THE SEED PACKETS: a part each - its weight stamped on, its share and a furrow grown that far, what it is of, what it
   adds to the share and what it counts. */
function togetherParts(involved) {
  const host = document.getElementById("tg-parts");
  if (!host) return;
  const parts = involved.parts || {};
  const weights = involved.weights || {};
  const weighed = togetherWeighed(involved);
  const acts = involved.activities || {};
  const matters = involved.matters || {};
  const of = {
    time: `${togetherHours(involved.with_agent)} of ${togetherHours(involved.minutes)} at the computer`,
    activities: `${(acts.with_agent || 0).toLocaleString()} of ${(acts.count || 0).toLocaleString()} activities`,
    matters: `${matters.taken_up || 0} of ${matters.noticed || 0} taken on, ${matters.done || 0} of ${matters.ended || 0} over done with it`,
  };
  host.innerHTML = TOGETHER_PARTS.map(([key, name, , , about], index) => {
    const share = parts[key];
    const known = togetherKnown(share);
    const width = known ? Math.round(Math.max(0, Math.min(1, Number(share))) * 100) : 0;
    const adds = known && weighed[key] !== null
      ? `Adds ${(Number(share) * weighed[key] * 100).toFixed(1)} points` : "Nothing to count";
    return `<div class="tg-packet" data-part="${key}">`
      + `<div class="tg-crimp"></div>`
      + `<div class="tg-packet-art">${TOGETHER_ART[key]}<div class="tg-packet-label">`
      + `<small>${escapeHtml(`Seed no. ${index + 1}`)}</small><span>${escapeHtml(name)}</span></div></div>`
      + `<div class="tg-stamp"><small>Weight</small><b>${Math.round((Number(weights[key]) || 0) * 100)}%</b></div>`
      + `<div class="tg-packet-body">`
      + `<div class="tg-packet-share"><b>${togetherShare(share)}</b><span>with the agent</span></div>`
      + `<div class="tg-furrow" role="img" aria-label="${escapeHtml(name)} ${togetherShare(share)}">`
      + `<i style="width:${width}%"></i><span class="tg-furrow-sprout" style="left:clamp(12px, ${width}%, calc(100% - 12px))"></span></div>`
      + `<div class="tg-packet-adds"><span>${escapeHtml(of[key])}</span><span>${escapeHtml(adds)}</span></div>`
      + `<p>${escapeHtml(about)}</p></div></div>`;
  }).join("");
}

/* THE SUM UNDER THE PACKETS: each part counted, times its weight, added up to the share. */
function togetherSum(involved) {
  const host = document.getElementById("tg-sum");
  if (!host) return;
  const parts = involved.parts || {};
  const weighed = togetherWeighed(involved);
  const terms = TOGETHER_PARTS.filter(([key]) => weighed[key] !== null).map(([key, , short]) =>
    `<span class="tg-term"><span>${escapeHtml(short)}</span> <b>${togetherShare(parts[key])}</b> × ${Math.round(weighed[key] * 100)}%</span>`);
  host.innerHTML = terms.length
    ? `${terms.join(" + ")} = <b>${togetherShare(involved.rate)}</b> <span>with the agent, last 30 days</span>`
    : `<span>${escapeHtml("Nothing to count yet")}</span>`;
}

/* THE RAISED BED - EACH DAY'S TIME AT THE COMPUTER: one plant a day, as tall as the day's time, the part with the
   agent the striped rind at its foot; the longest day flagged; a plant's own tip on the pointer or the keys. */
function togetherScale(most) {
  const hours = Math.max(1, Math.ceil(most / 60));
  const step = hours <= 4 ? 1 : hours <= 8 ? 2 : hours <= 12 ? 3 : hours <= 16 ? 4 : hours <= 24 ? 6 : 8;
  return { step, top: Math.ceil(hours / step) * step };
}

function togetherChart(daily) {
  const host = document.getElementById("tg-chart");
  const tip = document.getElementById("tg-tip");
  if (!host) return;
  if (tip) tip.hidden = true;
  const most = Math.max(0, ...daily.map((one) => one.minutes || 0));
  const { step, top } = togetherScale(most);
  const full = top * 60;
  host.innerHTML = "";
  const axis = document.createElement("div");
  axis.className = "tg-axis";
  const plot = document.createElement("div");
  plot.className = "tg-plot";
  for (let hour = step; hour <= top; hour += step) {
    const at = `${(hour / top) * 100}%`;
    axis.insertAdjacentHTML("beforeend", `<span style="bottom:${at}">${hour} h</span>`);
    plot.insertAdjacentHTML("beforeend", `<i class="tg-gridline" style="bottom:${at}"></i>`);
  }
  daily.forEach((one, index) => {
    const slot = document.createElement("button");
    slot.type = "button";
    slot.className = "tg-slot";
    slot.setAttribute("aria-label", togetherDayLines(one).join(", "));
    const bar = document.createElement("span");
    bar.className = one.minutes ? "tg-bar" : "tg-bar tg-bar-none";
    bar.style.height = one.minutes ? `${Math.max(3, (one.minutes / full) * 100)}%` : "0";
    bar.style.animationDelay = `${index * 16}ms`;
    const withAgent = document.createElement("span");
    withAgent.className = "tg-bar-with";
    const part = one.minutes ? Math.max(0, Math.min(1, (one.with_agent || 0) / one.minutes)) : 0;
    withAgent.style.height = `${part * 100}%`;
    if (part > 0) withAgent.style.minHeight = "4px";
    bar.appendChild(withAgent);
    slot.appendChild(bar);
    const show = () => {
      plot.querySelectorAll(".tg-slot.lit").forEach((other) => other.classList.remove("lit"));
      slot.classList.add("lit");
      togetherTip(tip, one.minutes ? bar : slot, togetherDayLines(one));
    };
    const hide = () => { if (tip) tip.hidden = true; slot.classList.remove("lit"); };
    slot.addEventListener("pointerenter", show);
    slot.addEventListener("focus", show);
    slot.addEventListener("pointerleave", hide);
    slot.addEventListener("blur", hide);
    if (index === daily.length - 1) slot.classList.add("today");
    plot.appendChild(slot);
  });
  if (most > 0 && daily.length) {
    const longest = daily.findIndex((one) => (one.minutes || 0) === most);
    const flag = document.createElement("div");
    flag.className = `tg-flag${longest > (daily.length - 1) * 0.6 ? " tg-flag-left" : ""}`;
    flag.style.left = `${((longest + 0.5) / daily.length) * 100}%`;
    flag.style.bottom = `${(most / full) * 100}%`;
    flag.setAttribute("aria-hidden", "true");
    flag.innerHTML = `<span>${escapeHtml(`Longest: ${togetherHours(most)}`)}</span>`;
    plot.appendChild(flag);
  }
  const soil = document.createElement("div");
  soil.className = "tg-soil";
  soil.setAttribute("aria-hidden", "true");
  soil.innerHTML = daily.map((one, i) => {
    const last = i === daily.length - 1;
    const shown = last || (i % 5 === 0 && daily.length - 1 - i >= 3);
    return `<span>${shown ? `<b>${escapeHtml(last ? "Today" : togetherShort(one.day))}</b>` : ""}</span>`;
  }).join("");
  host.append(axis, plot, soil);
  const total = daily.reduce((sum, one) => sum + (one.minutes || 0), 0);
  const withAgent = daily.reduce((sum, one) => sum + (one.with_agent || 0), 0);
  host.setAttribute("aria-label", `Time at the computer, last 30 days: ${togetherHours(total)}; `
    + `with the agent: ${togetherHours(withAgent)}`);
  togetherSet("tg-bed-facts", `Last 30 days: ${togetherHours(total)} at the computer, ${togetherHours(withAgent)} of it with the agent`);
}

/* THE TRELLIS - THE AGENT'S SHARE, DAY BY DAY: a vine from 0 to 100%, broken where a day had nothing to count, a
   flower on each day and a melon on the best; the 30 days' share as dashed twine; a crosshair and a tip for the day
   pointed at or reached with the keys. */
function togetherRateChart(daily, overall) {
  const host = document.getElementById("tg-rate-chart");
  const tip = document.getElementById("tg-rate-tip");
  if (!host) return;
  if (tip) tip.hidden = true;
  // DRAWN AT ITS OWN WIDTH, one unit a pixel - not a picture stretched or shrunk to fit.
  const W = Math.max(320, Math.round(host.clientWidth || 600));
  const H = 250;
  const left = 44;
  const right = 16;
  const top = 16;
  const bottom = 30;
  const plotW = W - left - right;
  const plotH = H - top - bottom;
  const n = daily.length;
  const x = (i) => left + (n > 1 ? (i / (n - 1)) * plotW : plotW / 2);
  const y = (rate) => top + (1 - Math.max(0, Math.min(1, Number(rate)))) * plotH;
  const known = (one) => togetherKnown(one.rate);
  // The best day's label beside its melon - to its left where the right has no room, under it where above has none.
  const bestAt = (bx, by, width) => [bx + 18 + width > W - right ? bx - 18 - width : bx + 18, by - 34 >= 0 ? by - 34 : by + 14];
  let drawn = `<defs><pattern id="tg-lattice" width="46" height="46" patternUnits="userSpaceOnUse">`
    + `<path d="M-2 -2 L48 48 M48 -2 L-2 48" class="tg-lattice-wood"/></pattern></defs>`
    + `<rect x="${left}" y="${top}" width="${plotW}" height="${plotH}" fill="url(#tg-lattice)"/>`;
  [0, 0.25, 0.5, 0.75, 1].forEach((r) => {
    drawn += `<line class="tg-grid${r === 0 ? " tg-grid-floor" : ""}" x1="${left}" x2="${W - right}" y1="${y(r)}" y2="${y(r)}"/>`
      + `<text class="tg-tick" x="${left - 8}" y="${y(r) + 4}" text-anchor="end">${Math.round(r * 100)}%</text>`;
  });
  if (togetherKnown(overall)) {
    const at = y(overall);
    const label = `30 days' share ${togetherShare(overall)}`;
    const ly = at - 26 >= top ? at - 26 : at + 6;
    drawn += `<line class="tg-rate-mean" x1="${left}" x2="${W - right}" y1="${at}" y2="${at}"/>`
      + `<g data-tag="mean" transform="translate(${left + 8} ${ly})"><rect class="tg-mean-tag" width="${label.length * 6.4 + 16}" height="20" rx="4"/>`
      + `<text class="tg-mean-text" x="8" y="14">${escapeHtml(label)}</text></g>`;
  }
  // The vine: each run of days with a share, gently smoothed; a leaf between days, a tendril now and then.
  let path = "";
  let leaves = "";
  let run = [];
  const close = () => {
    if (run.length) {
      path += `M${run[0][0].toFixed(1)},${run[0][1].toFixed(1)} `;
      for (let k = 1; k < run.length; k += 1) {
        const [x0, y0] = run[k - 1];
        const [x1, y1] = run[k];
        const mid = (x0 + x1) / 2;
        path += `C${mid.toFixed(1)},${y0.toFixed(1)} ${mid.toFixed(1)},${y1.toFixed(1)} ${x1.toFixed(1)},${y1.toFixed(1)} `;
        const nx = mid;
        const ny = (y0 + y1) / 2;
        const up = (run[k - 1][2] % 2) ? 1 : -1;
        leaves += `<path class="tg-leaf" d="M${nx.toFixed(1)} ${ny.toFixed(1)} q-4 ${up * 12} 6 ${up * 16} q2 ${-up * 10} -6 ${-up * 16}z"/>`;
        if (run[k - 1][2] % 3 === 1) {
          leaves += `<path class="tg-tendril" d="M${nx.toFixed(1)} ${ny.toFixed(1)} q8 ${-up * 4} 6 ${-up * 12} q-4 -2 -2 3"/>`;
        }
      }
    }
    run = [];
  };
  daily.forEach((one, i) => {
    if (!known(one)) { close(); return; }
    run.push([x(i), y(one.rate), i]);
  });
  close();
  drawn += `<line class="tg-cross" x1="0" x2="0" y1="${top}" y2="${top + plotH}" visibility="hidden"/>`;
  if (path) {
    drawn += `<path class="tg-vine-shade" d="${path.trim()}" transform="translate(0 3)"/>`
      + `<path class="tg-rate-line" d="${path.trim()}"/><path class="tg-vine-light" d="${path.trim()}"/>${leaves}`;
  }
  // The best day (the first, of days alike) - a ripe melon; the others a flower.
  let best = -1;
  daily.forEach((one, i) => { if (known(one) && (best < 0 || Number(one.rate) > Number(daily[best].rate))) best = i; });
  const petals = [0, 72, 144, 216, 288].map((a) => `<ellipse rx="2.6" ry="4.2" cy="-3.6" transform="rotate(${a})"/>`).join("");
  daily.forEach((one, i) => {
    if (!known(one) || i === best) return;
    drawn += `<g transform="translate(${x(i).toFixed(1)} ${y(one.rate).toFixed(1)})"><g class="tg-bloom" data-at="${i}">`
      + `<g class="tg-petals">${petals}</g><circle r="2.4" class="tg-bloom-heart"/></g></g>`;
  });
  if (best >= 0) {
    const bx = x(best);
    const by = y(daily[best].rate);
    const label = `Best day: ${togetherShort(daily[best].day)}, ${togetherShare(daily[best].rate)}`;
    const width = label.length * 6.4 + 18;
    const [lx, ly] = bestAt(bx, by, width);
    drawn += `<g transform="translate(${bx.toFixed(1)} ${by.toFixed(1)})"><g class="tg-bloom tg-melon" data-at="${best}">`
      + `<ellipse rx="13" ry="10" fill="#4a9a3e" stroke="#1f4d22" stroke-width="1.5"/>`
      + `<path d="M-8 -7 q-2 7 0 14 M-2 -10 q-2 10 0 20 M4 -10 q-2 10 0 20 M9 -7 q-2 7 0 14" stroke="#24612a" stroke-width="2.2" fill="none"/>`
      + `<ellipse cx="-4" cy="-4" rx="4" ry="2" fill="#fff" opacity=".3"/></g></g>`
      + `<g data-tag="best" data-bx="${bx.toFixed(1)}" data-by="${by.toFixed(1)}" transform="translate(${lx.toFixed(1)} ${ly.toFixed(1)})">`
      + `<rect class="tg-best-tag" width="${width.toFixed(1)}" height="22" rx="4"/>`
      + `<text class="tg-best-text" x="9" y="15">${escapeHtml(label)}</text></g>`;
  }
  daily.forEach((one, i) => {
    const last = i === n - 1;
    if (!last && !(i % 5 === 0 && n - 1 - i >= 3)) return;
    const anchor = n === 1 ? "middle" : i === 0 ? "start" : last ? "end" : "middle";
    drawn += `<text class="tg-tick tg-day-tick" x="${x(i).toFixed(1)}" y="${H - 8}" text-anchor="${anchor}">`
      + `${escapeHtml(last ? "Today" : togetherShort(one.day))}</text>`;
  });
  const half = plotW / Math.max(1, n - 1) / 2;
  drawn += daily.map((one, i) => `<rect class="tg-rate-hit" data-at="${i}" x="${(x(i) - half).toFixed(1)}" y="${top}" `
    + `width="${(half * 2).toFixed(1)}" height="${plotH}" tabindex="0" focusable="true" `
    + `aria-label="${escapeHtml(togetherRateLines(one).join(", "))}"/>`).join("");
  host.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" class="tg-rate-svg">${drawn}</svg>`;
  host.setAttribute("aria-label", `The agent's share, day by day; over the 30 days ${togetherShare(overall)}`);
  togetherSet("tg-mean-label", togetherKnown(overall) ? `Dashed: the 30 days' share, ${togetherShare(overall)}`
    : "Dashed: the 30 days' share");
  const last = daily[n - 1];
  togetherSet("tg-vine-facts", `Today: ${togetherShare(last ? last.rate : null)} · Each flower is a day; point at one to read it`);
  const svg = host.querySelector("svg");
  const cross = host.querySelector(".tg-cross");
  // The labels' boards fitted to their words as written - in the display language, once it has put them in.
  requestAnimationFrame(() => {
    svg.querySelectorAll("g[data-tag]").forEach((tag) => {
      const text = tag.querySelector("text");
      const board = tag.querySelector("rect");
      if (!text || !board || !text.getComputedTextLength) return;
      const width = text.getComputedTextLength() + 2 * Number(text.getAttribute("x"));
      if (!(width > 0)) return;
      board.setAttribute("width", width.toFixed(1));
      if (tag.dataset.tag === "best") {
        const [lx, ly] = bestAt(Number(tag.dataset.bx), Number(tag.dataset.by), width);
        tag.setAttribute("transform", `translate(${lx.toFixed(1)} ${ly.toFixed(1)})`);
      }
    });
  });
  // The day's point as a box, for its tip: where its flower is, or the floor when it had nothing to count.
  const pointOf = (i) => ({
    getBoundingClientRect() {
      const box = svg.getBoundingClientRect();
      const scale = box.width / W;
      const px = box.left + x(i) * scale;
      const py = box.top + (known(daily[i]) ? y(daily[i].rate) : y(0)) * scale;
      return { left: px - 8, top: py - 8, width: 16, height: 16, right: px + 8, bottom: py + 8 };
    },
  });
  const show = (hit) => {
    const i = Number(hit.dataset.at);
    cross.setAttribute("x1", x(i));
    cross.setAttribute("x2", x(i));
    cross.setAttribute("visibility", "visible");
    svg.querySelectorAll(".tg-bloom").forEach((one) => one.classList.toggle("lit", Number(one.dataset.at) === i));
    togetherTip(tip, pointOf(i), togetherRateLines(daily[i]));
  };
  const hide = () => {
    cross.setAttribute("visibility", "hidden");
    svg.querySelectorAll(".tg-bloom.lit").forEach((one) => one.classList.remove("lit"));
    if (tip) tip.hidden = true;
  };
  svg.querySelectorAll(".tg-rate-hit").forEach((hit) => {
    hit.addEventListener("pointerenter", () => show(hit));
    hit.addEventListener("focus", () => show(hit));
    hit.addEventListener("pointerleave", hide);
    hit.addEventListener("blur", hide);
  });
}

function togetherTable(daily) {
  const table = document.getElementById("tg-table");
  if (!table) return;
  const part = (one, key) => togetherShare((one.parts || {})[key]);
  table.innerHTML = `<thead><tr><th>Day</th><th>At the computer</th><th>With the agent</th><th>Time</th>`
    + `<th>Activities</th><th>Matters</th><th>Share</th></tr></thead>`
    + `<tbody>${daily.slice().reverse().map((one) => `<tr><td>${escapeHtml(togetherDate(one.day))}</td>`
      + `<td>${togetherHours(one.minutes)}</td><td>${togetherHours(one.with_agent)}</td>`
      + `<td>${part(one, "time")}</td><td>${part(one, "activities")}</td><td>${part(one, "matters")}</td>`
      + `<td>${togetherShare(one.rate)}</td></tr>`).join("")}</tbody>`;
}

/* THE AVATARS: each with its picture, its name and what it is like; the one worn marked, another worn at once on a
   press - as the list in Settings did (the user, 2026-11-10: "选中新的avatar之后切换"). */
function togetherAvatars() {
  const host = document.getElementById("tg-avatars");
  if (!host) return;
  const list = (typeof avatarStage !== "undefined" && avatarStage.list) || [];
  const chosen = togetherState.chosen || (typeof avatarStage !== "undefined" ? avatarStage.chosen : "");
  host.innerHTML = list.map((one) => {
    const worn = one.name === chosen;
    return `<button type="button" class="tg-avatar-pick${worn ? " worn" : ""}" role="listitem" `
      + `data-character="${escapeHtml(one.name)}" aria-pressed="${worn}">`
      + (one.preview ? `<img src="${escapeHtml(one.preview)}" alt="">` : `<span class="tg-avatar-blank"></span>`)
      + `<span class="tg-avatar-words"><b>${escapeHtml(one.label || one.display_name || one.name)}</b>`
      + `<span class="tg-avatar-about">${escapeHtml(one.description || "")}</span>`
      + `<span class="tg-avatar-state">${worn ? "In use" : "Use this one"}</span></span></button>`;
  }).join("") || `<p class="muted">Reading the avatars…</p>`;
  const named = document.getElementById("tg-agent-name");
  if (named) {
    const own = list.find((one) => one.name === chosen);
    named.placeholder = (own && own.display_name) || chosen || "";
  }
}

async function togetherWear(name) {
  if (!name || name === togetherState.chosen) return;
  try {
    await api.post("/api/settings", { values: { character: name } });
  } catch (err) {
    toast(err.message, "error");
    return;
  }
  togetherState.chosen = name;
  if (typeof avatarStage !== "undefined") {
    avatarStage.chosen = name;
    if (typeof drawAvatarStage === "function") drawAvatarStage();
  }
  togetherAvatars();
  toast("Avatar saved");
  togetherLoad();
}

async function togetherNameSave() {
  const named = document.getElementById("tg-agent-name");
  const button = document.getElementById("tg-name-save");
  if (!named) return;
  try {
    await api.post("/api/settings", { values: { agent_name: named.value.trim() } });
  } catch (err) {
    toast(err.message, "error");
    return;
  }
  togetherState.name = named.value.trim();
  if (button) button.disabled = true;
  toast("Avatar name saved");
  togetherLoad();
}

/* THE AVATAR'S NAME ON ONE LINE (the user, 2026-12-03: "这个avatar 名字都是一行的"): its letters made smaller till it
   fits the sign - down to 16 px, cut with an ellipsis past that. */
function togetherFitName() {
  const name = document.getElementById("tg-name");
  if (!name) return;
  name.style.fontSize = "";
  if (!name.clientWidth) return;
  let size = parseFloat(getComputedStyle(name).fontSize) || 40;
  while (name.scrollWidth > name.clientWidth + 1 && size > 16) {
    size -= 2;
    name.style.fontSize = `${size}px`;
  }
}

async function togetherLoad() {
  if (togetherState.loading) return;
  togetherState.loading = true;
  let said;
  try {
    [said] = await Promise.all([
      api.get("/api/overview/together"),
      typeof loadAvatars === "function" ? loadAvatars() : Promise.resolve(),
      api.get("/api/settings").then((settings) => {
        const values = (settings || {}).values || {};
        togetherState.name = String(values.agent_name || "");
        const named = document.getElementById("tg-agent-name");
        if (named && document.activeElement !== named) named.value = togetherState.name;
      }).catch(() => {}),
    ]);
  } catch (_err) {
    togetherSet("tg-today", "The overview could not be read just now.");
    return;
  } finally {
    togetherState.loading = false;
  }
  togetherState.said = said;
  const avatar = said.avatar || {};
  togetherState.chosen = avatar.character || togetherState.chosen;
  if (typeof avatarStage !== "undefined" && togetherState.chosen && avatarStage.chosen !== togetherState.chosen) {
    avatarStage.chosen = togetherState.chosen;
    if (typeof drawAvatarStage === "function") drawAvatarStage();
  }
  togetherSet("tg-name", avatar.name || "");
  togetherFitName();
  const together = said.together || {};
  togetherSet("tg-since", togetherDate(together.since));
  togetherSet("tg-day", String(together.days || 1));
  const time = said.time || {};
  togetherSet("tg-today", time.today ? "Today at the computer together" : "Not at the computer together yet today.");
  togetherSet("tg-today-time", time.today ? togetherHours(time.today) : "");
  togetherHud();
  togetherSet("tg-time-total", togetherHours(time.total));
  togetherSet("tg-time-week", togetherHours(time.week));
  togetherSet("tg-days-at", String(together.days_at_computer || 0));
  togetherSet("tg-time-from", time.from ? togetherDate(time.from) : "–");
  const involved = said.involvement || {};
  togetherDial(involved);
  togetherSum(involved);
  const acts = involved.activities || {};
  const matters = involved.matters || {};
  togetherSet("tg-acts-with", (acts.with_agent || 0).toLocaleString());
  togetherSet("tg-acts-all", (acts.count || 0).toLocaleString());
  togetherSet("tg-events", String(involved.events || 0));
  togetherSet("tg-taken", `${matters.taken_up || 0} / ${matters.noticed || 0}`);
  togetherSet("tg-done-help", String(involved.done_with_help || 0));
  togetherSet("tg-works", String(involved.works_done || 0));
  togetherSet("tg-things", String(involved.things_done || 0));
  togetherParts(involved);
  const talked = said.talked || {};
  togetherSet("tg-messages", String(talked.messages || 0));
  togetherSet("tg-conversations", String(talked.conversations || 0));
  togetherSet("tg-messages-today", String(talked.messages_today || 0));
  togetherSet("tg-answered", String(talked.answered || 0));
  const daily = time.daily || [];
  togetherChart(daily);
  togetherRateChart(daily, involved.rate);
  togetherTable(daily);
  togetherAvatars();
  // (How the user is growing is the Achievements' Growth view now - growth.js, achievements.js.)
}

(() => {
  document.getElementById("tg-avatars")?.addEventListener("click", (event) => {
    const pick = event.target.closest && event.target.closest("[data-character]");
    if (pick) togetherWear(pick.dataset.character);
  });
  const named = document.getElementById("tg-agent-name");
  const save = document.getElementById("tg-name-save");
  named?.addEventListener("input", () => { if (save) save.disabled = named.value.trim() === togetherState.name; });
  named?.addEventListener("keydown", (event) => { if (event.key === "Enter" && !save?.disabled) togetherNameSave(); });
  save?.addEventListener("click", togetherNameSave);
  // THE SHARE LINE AT THE WIDTH THERE IS NOW, the window resized.
  let again = null;
  window.addEventListener("resize", () => {
    clearTimeout(again);
    again = setTimeout(() => {
      const said = togetherState.said;
      if (!said || !document.getElementById("overview")?.classList.contains("active")) return;
      togetherFitName();
      togetherRateChart((said.time || {}).daily || [], (said.involvement || {}).rate);
    }, 150);
  });
  // Opened on it before this was read (an address naming #overview): read now.
  if (document.getElementById("overview")?.classList.contains("active")) togetherLoad();
})();
