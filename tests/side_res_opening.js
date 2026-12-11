/* A resource pressed, its "Opening…" (notes.js sideTaskResOpen, sideTaskResOpening) run as it is, its clock stood in for. */
const src = require("fs").readFileSync(process.argv[2], "utf8").replace(/\r\n/g, "\n");
const from = src.indexOf("async function sideTaskResOpen(at) {");
const code = src.slice(from, src.indexOf("function sideTaskResRename(at) {", from));
let now = 0, timers = [], blurs = new Set(), toasts = [], asked = 0, answer = async () => ({});
const RealDate = Date;
globalThis.Date = class extends RealDate { static now() { return now; } };
globalThis.setTimeout = (fn, ms) => { const one = { fn, at: now + ms }; timers.push(one); return one; };
globalThis.clearTimeout = (one) => { timers = timers.filter((each) => each !== one); };
const pass = (ms) => { now += ms; const due = timers.filter((one) => one.at <= now); timers = timers.filter((one) => one.at > now); due.forEach((one) => one.fn()); };
const window = { addEventListener: (_k, fn) => blurs.add(fn), removeEventListener: (_k, fn) => blurs.delete(fn) };
const sideTask = { id: "cw" }, escapeHtml = String, sideWords = String, toast = (words) => toasts.push(words);
const api = { post: async (...said) => { asked += 1; return answer(...said); } };
const document = { createElement: () => ({ setAttribute() {}, remove() { this.gone = true; } }) };
const tile = () => ({ kids: [], classList: { contains: () => false }, appendChild(one) { this.kids.push(one); },
  querySelector() { return this.kids.find((one) => !one.gone) || null; } });
const open = new Function("window", "sideTask", "escapeHtml", "sideWords", "toast", "api", "document", `${code}; return sideTaskResOpen;`)(
  window, sideTask, escapeHtml, sideWords, toast, api, document);
const busy = (item) => Boolean(item.querySelector());
(async () => {
  let item = tile();
  const first = open({ item, n: 0 });
  await open({ item, n: 0 });
  console.log(`pressed: ${busy(item) ? "busy" : "not"}, pressed again: asked ${asked}`);
  [...blurs].forEach((fn) => fn());
  await first;
  pass(100);
  console.log(`its window in front at once: ${busy(item) ? "still said" : "gone"}`);
  pass(600);
  console.log(`a moment later: ${busy(item) ? "still said" : "gone"}`);
  for (const [what, said, ms] of [["a file", {}, 4000], ["a program", { program: true }, 12000]]) {
    item = tile(); answer = async () => said;
    await open({ item, n: 0 });
    pass(ms - 1); const before = busy(item); pass(1);
    console.log(`${what}, no window seen: ${before && !busy(item) ? `gone after ${ms}` : "wrong"}`);
  }
  item = tile(); answer = async () => { throw new Error("it could not be opened"); };
  await open({ item, n: 0 });
  console.log(`not opened: ${busy(item) ? "still said" : "gone at once"}, said why: ${toasts.join()}`);
  if (blurs.size) throw new Error("still listening");
})();
