// The answer written into its thinking line goes after the screen's steps that came meanwhile, at the time it came.
const fs = require("fs");
const src = fs.readFileSync(process.argv[2], "utf-8");
function grab(name) {
  const at = src.indexOf(`function ${name}(`);
  let depth = 0, i = src.indexOf("{", at);
  for (let j = i; j < src.length; j += 1) {
    if (src[j] === "{") depth += 1;
    if (src[j] === "}") { depth -= 1; if (depth === 0) return src.slice(at, j + 1); }
  }
  throw new Error(name);
}
class El {
  constructor(name) { this.name = name; this.dataset = {}; this.parentNode = null; }
  get nextElementSibling() { const k = this.parentNode.children; return k[k.indexOf(this) + 1] || null; }
  closest() { return null; }
}
const SIDE_LOG = { children: [],
  insertBefore(node, before) { this.remove(node); node.parentNode = this; this.children.splice(this.children.indexOf(before), 0, node); },
  appendChild(node) { this.remove(node); node.parentNode = this; this.children.push(node); },
  remove(node) { const i = this.children.indexOf(node); if (i >= 0) this.children.splice(i, 1); } };
const sideChat = {};
const notesAt = (iso) => `t:${iso.slice(11, 19)}`;
// One log here: a notification's own log (the pull-down, 2026-12-06) not drawn.
const sideLogFor = () => SIDE_LOG;
eval(grab("sideInsert") + grab("sideInThread") + grab("sideAnswerInItsPlace"));
const add = (name, at) => { const el = new El(name); sideInsert(el, at); return el; };
add("you", "2026-12-04T00:51:18Z");
const answer = add("thinking", "2026-12-04T00:51:19Z");
add("screen steps", "2026-12-04T00:51:49Z");
sideAnswerInItsPlace(answer);
console.log(SIDE_LOG.children.map((one) => one.name).join(" > "), "|", answer.dataset.time !== "t:00:51:19");
// nothing under it: it stays
SIDE_LOG.children.length = 0;
add("you", "2026-12-04T00:51:18Z");
const alone = add("thinking", "2026-12-04T00:51:19Z");
sideAnswerInItsPlace(alone);
console.log(SIDE_LOG.children.map((one) => one.name).join(" > "), "|", alone.dataset.time === undefined);
// STILL THINKING (2026-12-09: "你现在操控完屏幕，还在思考的时候，chat上没有显示"): a line at work with the screen's steps
// come under it taken to the end at once; one with only its own "did" lines under it left.
El.prototype.isConnected = true;
El.prototype.classList = { contains: function () { return false; } };
let ended = 0;
const sideNearEnd = () => true;
const sideToEnd = () => { ended += 1; };
eval(grab("sideRunningToEnd"));
SIDE_LOG.children.length = 0;
add("you", "2026-12-04T00:51:18Z");
const running = add("thinking", "2026-12-04T00:51:19Z");
add("screen steps", "2026-12-04T00:51:49Z");
sideRunningToEnd(running);
console.log(SIDE_LOG.children.map((one) => one.name).join(" > "), "|", ended === 1);
