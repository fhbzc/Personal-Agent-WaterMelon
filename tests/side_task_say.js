// THE WORK PANEL'S BOX, AS IT IS IN notes.js: words typed and Enter pressed reach /api/work/tasks/say (2026-12-13: it
// sent nothing - its code looked for a Send button gone since 0.4.1). Run: node side_task_say.js <notes.js>
const fs = require("fs");
const notes = fs.readFileSync(process.argv[2], "utf8").replace(/\r\n/g, "\n");
const start = notes.indexOf('document.addEventListener("submit", async (event) => {\n  const form = event.target.closest && event.target.closest("[data-task-say]");');
const end = notes.indexOf("/* STOPPED AS A CLAUDE CLI IS", start);
if (start < 0 || end < 0) throw new Error("the box's code was not found");

const handlers = {};
const document = { addEventListener: (kind, fn) => { (handlers[kind] = handlers[kind] || []).push(fn); } };
const posted = [], toasts = [];
let answer = () => Promise.resolve({ ok: true });
const api = { post: (path, body) => { posted.push([path, body]); return answer(); } };
const toast = (words, kind) => toasts.push([words, kind]);
let looked = 0;
const sideTaskLookSoon = () => { looked += 1; };
new Function("document", "api", "toast", "sideTaskLookSoon", notes.slice(start, end))(document, api, toast, sideTaskLookSoon);

function boxWith(words) {
  const form = { dataset: { taskSay: "cw_abcitem" }, closest: (sel) => (sel === "[data-task-say]" ? form : null),
                 querySelector: (sel) => (sel === "textarea" ? box : null) };
  const box = { value: words, readOnly: false, form, focused: 0, focus() { this.focused += 1; },
                closest: (sel) => (sel === "[data-task-say] textarea" ? box : null) };
  form.requestSubmit = () => Promise.all(handlers.submit.map((fn) => fn({ target: form, isTrusted: true, preventDefault() {} })));
  return box;
}
function enter(box, extra = {}) {
  let stopped = false;
  handlers.keydown.forEach((fn) => fn({ target: box, key: "Enter", shiftKey: false, isComposing: false,
                                        preventDefault() { stopped = true; }, ...extra }));
  return stopped;
}
const wait = () => new Promise((done) => setTimeout(done, 0));

(async () => {
  const out = {};
  // typed and sent: posted once, the box emptied, open to typing again
  let box = boxWith("  Use the blue map, please  ");
  let release;
  answer = () => new Promise((done) => { release = done; });
  enter(box);
  out.heldWhileSending = box.readOnly;
  enter(box);                                              // Enter again before the answer: not sent twice
  release({ ok: true });
  await wait(); await wait();
  out.posted = posted.slice();
  out.after = [box.value, box.readOnly, box.focused > 0, looked];
  // Shift+Enter is a new line, not a send; an empty box sends nothing
  posted.length = 0;
  out.shiftEnterSends = enter(boxWith("two lines"), { shiftKey: true });
  boxWith("   ").form.requestSubmit();
  await wait();
  out.emptyPosted = posted.length;
  // refused: said so, the words kept to send again
  answer = () => Promise.reject(new Error("the work is not found"));
  box = boxWith("Carry on");
  enter(box);
  await wait(); await wait();
  out.refused = [toasts, box.value, box.readOnly];
  console.log(JSON.stringify(out));
})().catch((err) => { console.error(err && err.stack || err); process.exit(1); });
