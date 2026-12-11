// The count of time unused: kept across putting the panel away and bringing it back, the time put away not counted,
// a press on the » / « tab not its use; a press elsewhere sets it back (test_side_reads.py).
const fs = require("fs");
const src = fs.readFileSync(process.argv[2], "utf-8");
const start = src.indexOf("const SIDE_UNUSED_MS");
const end = src.indexOf("/* TURNED, SEEN TO TURN");
let clock = 0;
const realNow = Date.now;
Date.now = () => clock;
const listeners = {};
const document = {
  addEventListener: (kind, fn) => { (listeners[kind] = listeners[kind] || []).push(fn); },
  getElementById: () => ({ value: "" }),
};
const SIDE_LOG = {};
let SIDE_VIEW = "chat", away = false, turned = 0;
const sideNotesDrop = { open: false, auto: true };
const SIDE_TRAIL_ON = false;
const sidePanelAway = () => away;
const sideAutoTurn = () => { turned += 1; };
const api = { post: () => Promise.resolve() };
eval(src.slice(start, end).replace(/setInterval\(sideUnusedTick[^;]*;/, ""));
const min = 60 * 1000;
async function run() {
  const tick = async (minutes) => { for (let i = 0; i < minutes * 2; i += 1) { clock += 30 * 1000; await sideUnusedTick(); } };
  const press = (onTab) => listeners.pointerdown.forEach((fn) => fn({ target: { closest: (sel) => (onTab && sel === "#notes-close" ? {} : null) } }));
  sideUnusedSettle();
  await tick(10);
  press(true); away = true; sideUnusedSettle();            // put away by its tab
  await tick(30);
  press(true); away = false; sideUnusedSettle();           // brought back by its tab
  await tick(9);
  const before = turned;
  await tick(1.5);
  console.log(`kept across: ${before === 0 && turned === 1}`);
  // a press inside sets it back
  turned = 0;
  await tick(15);
  press(false);
  await tick(10);
  console.log(`set back by a press: ${turned === 0}`);
}
run().then(() => { Date.now = realNow; });
