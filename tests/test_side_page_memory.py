"""THE SIDE PANEL'S PAGE KEPT SMALL (the user, 2026-11-24: "1-4都做" - after Play closed, the panel's page held ~250 MB,
the chat the biggest part): the first stretch and each one back at most SIDE_FIRST_MOST messages, by count; messages far
above the view let go of and drawn again as they come near; pictures read only near the view; and a summary point made
every ~40 messages while quiet, the model's own summary untouched. Everything here is made up."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

import support
from support import TemporaryAgent

from personalized_agent.api import routes as routes_module
from personalized_agent.api.routes import build_routes

WEB = support.ROOT / "personalized_agent" / "api" / "web"


def _asked(**said):
    return SimpleNamespace(get=lambda name, default=None: said.get(name, default), body=said, query={})


def _function(source: str, name: str) -> str:
    start = source.index(f"function {name}(")
    depth, at = 0, source.index("{", start)
    for i in range(at, len(source)):
        depth += {"{": 1, "}": -1}.get(source[i], 0)
        if depth == 0:
            return source[start:i + 1]
    raise ValueError(name)


class FirstLoadByCountTests(unittest.TestCase):
    """1. At most SIDE_FIRST_MOST at first and at each stretch back - by count when the summary points are far apart."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.routes = build_routes(self.app)
        self.side = self.app.side_conversation()
        self.said = []
        begun = datetime(2026, 11, 1, tzinfo=timezone.utc)
        self.n = 0

        def stamp() -> str:
            self.n += 1
            return (begun + timedelta(minutes=self.n)).isoformat()

        def add(role, words, metadata=None):
            one = self.app.conversations.add_message(self.side, role, words, metadata=metadata)
            at = stamp()
            self.app.db.execute("UPDATE messages SET created_at = ? WHERE id = ?", (at, one["id"]))
            return dict(one, created_at=at)
        for n in range(200):
            self.said.append(add("user" if n % 2 == 0 else "assistant", f"line {n}"))
            if n in (10, 20):          # two summary points, long ago: 179 messages after the one before last
                add("system", "", {"origin": "compacted", "at": self.said[n]["created_at"], "count": 10,
                                   "summary": f"to {n}"})
        self.follow = self.app.conversations.add_followup(self.said[195], "line", "what line?", "the 195th")

    def history(self, **said):
        return self.routes[("GET", "/api/side/conversation")](_asked(**said))

    @staticmethod
    def words(said):
        return [one["content"] for one in said["messages"] if one["role"] != "system"]

    def test_the_newest_80_then_80_more_back_to_the_point_then_the_rest(self) -> None:
        self.assertEqual(routes_module.SIDE_FIRST_MOST, 80)
        first = self.history()
        self.assertEqual(self.words(first), [f"line {n}" for n in range(120, 200)],
                         "the newest 80, not the 179 since the point before last")
        self.assertTrue(first["earlier"])
        self.assertEqual([one["message_id"] for one in first["followups"]], [self.said[195]["id"]],
                         "the follow-ups of what is shown")
        self.assertFalse([one for one in first["messages"] if one["role"] == "system"], "no mark among them")
        more = self.history(before=first["from"])
        self.assertEqual(self.words(more), [f"line {n}" for n in range(40, 120)], "80 more, by count")
        self.assertTrue(more["earlier"])
        rest = self.history(before=more["from"])
        self.assertEqual(self.words(rest), [f"line {n}" for n in range(11, 40)], "back to the point before last")
        self.assertEqual([one["metadata"]["summary"] for one in rest["messages"] if one["role"] == "system"],
                         ["to 20"], "its marks where they stand")
        last = self.history(before=rest["from"])
        self.assertEqual(self.words(last), [f"line {n}" for n in range(0, 11)])
        self.assertFalse(last["earlier"], "nothing said before it")

    def test_fewer_when_the_point_before_last_is_nearer(self) -> None:
        for n in (190, 196):
            mark = self.app.conversations.add_message(self.side, "system", "", metadata={
                "origin": "compacted", "at": self.said[n]["created_at"], "count": 3, "summary": f"to {n}"})
            self.app.db.execute("UPDATE messages SET created_at = ? WHERE id = ?",
                                (self.said[n]["created_at"] + "1", mark["id"]))
        self.assertEqual(self.words(self.history()), [f"line {n}" for n in range(191, 200)])

    def test_a_mark_alone_before_is_nothing_to_scroll_up_to(self) -> None:
        self.app.db.execute("DELETE FROM messages WHERE conversation_id = ? AND role != 'system' "
                            "AND created_at < ?", (self.side, self.said[120]["created_at"]))
        self.assertFalse(self.history()["earlier"], "only the marks are before it")


class _Core:
    def __init__(self) -> None:
        self.read = []

    def _summary_read(self, prior, older, task_id, debug=None):
        self.read.append((prior, [one["content"] for one in older]))
        return f"summary of {len(older)}", ""


class SummaryPointTests(unittest.TestCase):
    """4. None was made from 2026-11-22 to 11-24: the fold is made only past the 240,000-character window. A point now
    every POINT_MESSAGES messages while quiet - the model's summary (chat_summaries) untouched."""

    def setUp(self) -> None:
        from personalized_agent.agent import chat_digest as cd
        self.cd = cd
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.side = self.app.side_conversation()
        self.digest = cd.ChatDigest(self.app.conversations, _Core(), SimpleNamespace(invoke=lambda *a, **k: None),
                                    mock.Mock(), None, lambda: self.side, lambda: False)
        self.points = []

        def point(prior, said):
            self.points.append((prior, [one["content"] for one in said]))
            return f"point {len(self.points)}", ""
        self.digest.point_summary = point
        self.digest.on_summarised = self.app._side_compacted
        self.n = 0

    def say(self, n: int) -> None:
        for _one in range(n):
            self.app.conversations.add_message(self.side, "user" if self.n % 2 == 0 else "assistant",
                                               f"{self.n}: a short line")
            self.n += 1

    def marks(self):
        return [one for one in self.app.conversations.messages(self.side, limit=None)
                if (one["metadata"] or {}).get("origin") == "compacted"]

    def test_made_after_40_messages_merged_into_the_last_and_the_models_summary_left(self) -> None:
        self.say(self.cd.POINT_MESSAGES - 1)
        with mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)):
            self.digest.digest(self.side)
        self.assertEqual(self.marks(), [], "39 short messages: none yet")
        self.say(1)
        with mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)):
            self.assertTrue(self.digest.digest(self.side))
        [mark] = self.marks()
        said = [one for one in self.app.conversations.messages(self.side, limit=None) if one["role"] != "system"]
        self.assertEqual((mark["role"], mark["metadata"]["point"], mark["metadata"]["count"],
                          mark["metadata"]["summary"], mark["metadata"]["at"]),
                         ("system", True, 40, "point 1", said[-1]["created_at"]))
        self.assertEqual(self.points[0][0], "", "nothing before it")
        self.assertIsNone(self.app.conversations.summary(self.side), "the model's summary is the fold's alone")
        self.assertEqual(self.digest.agent.read, [], "inside the window: no fold")
        # The next only after 40 more - merged into this one's summary, with only what was said since.
        self.say(39)
        with mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)):
            self.digest.digest(self.side)
        self.assertEqual(len(self.marks()), 1)
        self.say(1)
        with mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)):
            self.digest.digest(self.side)
        self.assertEqual(len(self.marks()), 2)
        prior, read = self.points[-1]
        self.assertEqual((prior, len(read), read[0]), ("point 1", 40, "40: a short line"))

    def test_made_after_enough_characters_too(self) -> None:
        for one in range(4):
            self.app.conversations.add_message(self.side, "user" if one % 2 == 0 else "assistant", "w" * 10_001)
        with mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)):
            self.digest.digest(self.side)
        self.assertEqual(len(self.marks()), 1, "40,000 characters said, 4 messages")

    def test_not_made_tried_again_later_not_at_each_look(self) -> None:
        self.digest.point_summary = mock.Mock(return_value=("", "the room is held"))
        self.say(self.cd.POINT_MESSAGES)
        with mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)):
            self.digest.digest(self.side)
            self.digest.digest(self.side)
        self.assertEqual(self.digest.point_summary.call_count, 1, "not asked again at the next minute's look")
        self.assertEqual(self.marks(), [])
        later = self.cd.time.monotonic() + self.cd.POINT_RETRY_SECONDS + 1
        with mock.patch("personalized_agent.models.answers.read_text", return_value=("{}", False)), \
                mock.patch.object(self.cd.time, "monotonic", return_value=later):
            self.digest.digest(self.side)
        self.assertEqual(self.digest.point_summary.call_count, 2)

    def test_the_app_makes_it_a_background_call_and_its_pictures_stay(self) -> None:
        from personalized_agent.models.usage_budget import tier_of
        self.assertEqual(tier_of("chat_summary_point"), "background", "held from PAUSE")
        self.assertEqual(tier_of("chat_summary_point", from_chat=True), "background", "the chat's own background")
        with mock.patch.object(self.app.agent, "_summary_read", return_value=("s", "")) as read:
            self.assertEqual(self.app.chat_digest.point_summary("before", [{"content": "x"}]), ("s", ""))
        self.assertEqual(read.call_args.kwargs["task"], "chat_summary_point")
        from personalized_agent.common.modules import TASK_MODULE
        self.assertEqual(TASK_MODULE["chat_summary_point"], "manual_chat")
        pictures = (support.ROOT / "personalized_agent" / "agent" / "chat_pictures.py").read_text(encoding="utf-8")
        self.assertIn('and not (mark.get("metadata") or {}).get("point")]', pictures,
                      "a point alone lets no picture go: the model still reads those messages word for word")


# -- 2 and 3: the page ------------------------------------------------------------------------------------------------
DOM = r"""
const ROOT = { parentNode: null };
function attrOf(key) { return "data-" + String(key).replace(/[A-Z]/g, (c) => "-" + c.toLowerCase()); }
class El {
  constructor(tag) {
    this.tagName = String(tag).toUpperCase(); this.children = []; this.parentNode = null; this.attrs = {};
    this.style = {}; this.h = 0; this.value = ""; this._cls = new Set();
    const self = this;
    this.dataset = new Proxy({}, { get: (_t, k) => self.attrs[attrOf(k)], set: (_t, k, v) => { self.attrs[attrOf(k)] = String(v); return true; } });
    this.classList = { contains: (c) => self._cls.has(c), add: (c) => self._cls.add(c), remove: (c) => self._cls.delete(c),
      toggle: (c, on) => (on === undefined ? !self._cls.has(c) : on) ? self._cls.add(c) : self._cls.delete(c) };
  }
  set className(v) { this._cls = new Set(String(v).split(/\s+/).filter(Boolean)); }
  get className() { return [...this._cls].join(" "); }
  set src(v) { this.attrs.src = String(v); }
  get src() { return this.attrs.src || ""; }
  get isConnected() { let at = this; while (at.parentNode) at = at.parentNode; return at === ROOT; }
  get nextElementSibling() { const p = this.parentNode; return p ? p.children[p.children.indexOf(this) + 1] || null : null; }
  appendChild(x) { if (x.parentNode) x.remove(); x.parentNode = this; this.children.push(x); return x; }
  insertBefore(x, ref) { if (x.parentNode) x.remove(); x.parentNode = this; this.children.splice(this.children.indexOf(ref), 0, x); return x; }
  before(x) { this.parentNode.insertBefore(x, this); }
  remove() { if (this.parentNode) { const c = this.parentNode.children; c.splice(c.indexOf(this), 1); this.parentNode = null; } }
  contains(o) { for (let at = o; at; at = at.parentNode) if (at === this) return true; return false; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  getAttribute(k) { return this.attrs[k] === undefined ? null : this.attrs[k]; }
  removeAttribute(k) { delete this.attrs[k]; }
  get offsetHeight() { return this.style.height ? parseFloat(this.style.height) : this.h; }
  all() { return this.children.flatMap((one) => [one, ...one.all()]); }
  querySelectorAll(selector) {
    const scoped = selector.trim().startsWith(":scope >");
    const parts = selector.replace(":scope >", "").split(",").map((one) => one.trim().split(/\s+/));
    const pool = scoped ? this.children : this.all();
    return pool.filter((node) => parts.some((chain) => matches(node, chain[chain.length - 1])
      && (chain.length === 1 || ancestors(node, this).some((up) => matches(up, chain[0])))));
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] || null; }
  getBoundingClientRect() {
    if (this === scroller) return { top: 0, bottom: 600, height: 600 };
    if (this.parentNode !== LOG) return { top: 0, bottom: 0, height: 0 };
    let top = -scroller.scrollTop;
    for (const one of LOG.children) {
      if (one.classList.contains("side-followup")) continue;
      if (one === this) return { top, bottom: top + one.offsetHeight, height: one.offsetHeight };
      top += one.offsetHeight;
    }
  }
}
function ancestors(node, root) { const out = []; for (let at = node.parentNode; at && at !== root; at = at.parentNode) out.push(at); return out; }
function matches(node, simple) {
  const found = /^([a-z]*)((?:\.[\w-]+)*)((?:\[[\w-]+=['"][^'"]*['"]\])*)$/.exec(simple);
  if (!found) throw new Error("selector " + simple);
  if (found[1] && node.tagName !== found[1].toUpperCase()) return false;
  if (found[2] && !found[2].slice(1).split(".").every((c) => node._cls.has(c))) return false;
  for (const [, k, v] of found[3].matchAll(/\[([\w-]+)=['"]([^'"]*)['"]\]/g)) if (node.attrs[k] !== v) return false;
  return true;
}
const scroller = new El("div"); scroller.parentNode = ROOT; scroller.scrollTop = 0;
const LOG = new El("div"); scroller.appendChild(LOG);
Object.defineProperty(scroller, "scrollHeight", { get: () => LOG.children.filter((one) => !one.classList.contains("side-followup"))
  .reduce((sum, one) => sum + one.offsetHeight, 0) });
const body = new El("body"); body.parentNode = ROOT;
const document = { body, activeElement: body, createElement: (tag) => new El(tag),
  querySelector: (s) => (s === "#notes-page .notes-scroll" ? scroller : null) };
const getComputedStyle = () => ({ marginTop: "0px", marginBottom: "0px", rowGap: "0px" });
const CSS = { escape: (s) => s };
const SIDE_LOG = LOG;
const sideLogFor = () => SIDE_LOG;                 // the chat's lines only here (no notifications' pull-down)
const sideChat = { turns: new Map(), replyTo: null, redrawAt: null };
const notesRow = (id) => (id === "n-waiting" ? { id } : null);
const sideLayoutAskedSoon = () => {};
let seen = null; const observed = new Set();
class IntersectionObserver { constructor(told, options) { seen = { told, options }; } observe(x) { observed.add(x); } unobserve(x) { observed.delete(x); } }
/* What the chat was drawn from, drawn again (the real sideShowPast draws much more - here, a line, its time, its picture). */
function sideShowPast(said) {
  for (const one of said.messages) {
    const line = document.createElement("div");
    line.className = "side-msg";
    line.dataset.id = one.id; line.h = one.h; line._json = one; line._followups = said.followups || [];
    sideInsert(line, one.created_at);
    if (one.pic) { const picture = document.createElement("img"); sideLazyPicture(picture, one.pic, true); line.appendChild(picture); }
  }
}
function lineOf(n, h = 100) {
  const one = { id: "m" + n, h, created_at: new Date(Date.UTC(2026, 10, 1, 0, n)).toISOString(), metadata: {} };
  const line = document.createElement("div");
  line.className = "side-msg"; line.dataset.id = one.id; line.dataset.at = one.created_at; line.h = h;
  line._json = one; line._followups = [];
  LOG.appendChild(line);
  return line;
}
"""


@unittest.skipUnless(shutil.which("node"), "node is not here")
class FarAboveTests(unittest.TestCase):
    """2. Far above the view: a placeholder as tall, the view kept; drawn again in its place as it comes near; never one
    still in use. 3. Pictures lazy, read only near the view."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.source = (WEB / "notes.js").read_text(encoding="utf-8")
        consts = "".join(re.search(rf"^(?:const|let) {name} = [^\n]*\n", cls.source, re.M).group(0)
                         for name in ("SIDE_FAR_SCREENS", "SIDE_NEAR_SCREENS", "SIDE_PICTURE_NEAR", "sideLazySeen"))
        cls.code = DOM + consts + "".join(_function(cls.source, name) + "\n" for name in (
            "sideInsert", "sideScroller", "sideUnitOf", "sideCardsOf", "sideKeepDrawn", "sideLetGo", "sideInView", "sideUnload",
            "sideRedraw", "sideFarTidy", "sideUnloadedPictures", "sideLazyPicture"))

    def _node(self, script: str):
        done = subprocess.run(["node", "-e", self.code + script], capture_output=True, text=True, encoding="utf-8",
                              timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_let_go_of_far_above_drawn_again_near_never_one_in_use(self) -> None:
        said = self._node(r"""
const lines = []; for (let n = 0; n < 30; n += 1) lines.push(lineOf(n));
// m1: a picture and its attachment; m9: a small grey line under it (its time), let go of with it.
const picture = document.createElement("img"); picture.src = "/api/chat/file?id=f1"; lines[1].appendChild(picture);
lines[1]._json.metadata = { attachments: [{ id: "f1", picture: true }] }; lines[1]._json.pic = "/api/chat/file?id=f1";
const did = document.createElement("div"); did.className = "side-did side-took"; did.h = 20; LOG.insertBefore(did, lines[10]);
lines[9]._json.h = 100;
// In use: the caret in a box; a countdown running; an answer coming; a card still waiting; words typed; a thread begun
// here; a follow-up asked here.
const box = document.createElement("input"); lines[2].appendChild(box); document.activeElement = box;
const held = document.createElement("div"); held.className = "side-held"; held.dataset.running = "1"; lines[3].appendChild(held);
sideChat.turns.set("turn1", lines[4]);
lines[5].className = "side-msg agent side-note"; lines[5].dataset.note = "n-waiting";
const typed = document.createElement("input"); typed.value = "half a reply"; lines[6].appendChild(typed);
const thread = document.createElement("div"); thread.className = "side-thread"; const said = document.createElement("div");
said.className = "side-msg you side-thread-msg"; thread.appendChild(said); lines[7].appendChild(thread);
const card = document.createElement("div"); card.className = "side-followup"; card._line = lines[8]; LOG.appendChild(card);
const before = { height: scroller.scrollHeight };
scroller.scrollTop = scroller.scrollHeight - 600;               // at the chat's end
before.top = scroller.scrollTop;
sideFarTidy();
const holders = LOG.querySelectorAll(":scope > .side-unloaded");
const out = { before, height: scroller.scrollHeight, top: scroller.scrollTop,
  holders: holders.map((one) => [one.dataset.unloadedId, one.style.height]),
  order: LOG.children.filter((one) => !one.classList.contains("side-followup")).map((one) => one.dataset.id || one.dataset.unloadedId || one.className),
  pictureLetGo: picture.getAttribute("src"), pictures: sideUnloadedPictures() };
// Scrolled back to the top: drawn again, each in its place; its picture asked for once near.
scroller.scrollTop = 0;
sideFarTidy();
out.again = LOG.children.filter((one) => !one.classList.contains("side-followup")).map((one) => one.dataset.id || one.dataset.unloadedId || one.className);
const drawn = LOG.querySelector('[data-id="m1"]').querySelector("img");
out.lazy = [drawn.getAttribute("src"), drawn.dataset.src, observed.has(drawn), drawn.loading, drawn.decoding, seen.options.rootMargin];
seen.told([...observed].map((target) => ({ target, isIntersecting: true })));
out.lazy.push(drawn.getAttribute("src"));
process.stdout.write(JSON.stringify(out));
""")
        self.assertEqual(said["before"]["height"], 3020)
        self.assertEqual((said["height"], said["top"]), (3020, said["before"]["top"]),
                         "as tall as before, the view where it was")
        self.assertEqual(said["holders"], [["m0", "100px"], ["m1", "100px"], ["m9", "120px"], ["m10", "100px"]],
                         "only those more than two screens above, a placeholder each - with its small grey line")
        self.assertEqual(said["order"][:12], ["m0", "m1", "m2", "m3", "m4", "m5", "m6", "m7", "m8", "m9", "m10", "m11"])
        self.assertIsNone(said["pictureLetGo"], "its picture let go of")
        self.assertEqual(said["pictures"], ["/api/chat/file?id=f1"], "still in the drawer's pictures")
        self.assertEqual(said["again"][:12], ["m0", "m1", "m2", "m3", "m4", "m5", "m6", "m7", "m8", "m9", "m10", "m11"],
                         "drawn again, each where it was")
        self.assertNotIn("side-unloaded", " ".join(said["again"]))
        self.assertEqual(said["lazy"], [None, "/api/chat/file?id=f1", True, "lazy", "async", "800px 0px",
                                        "/api/chat/file?id=f1"], "read only once near the view")

    def test_a_picture_now_at_once_and_lazy(self) -> None:
        said = self._node(r"""
const picture = document.createElement("img"); sideLazyPicture(picture, "/api/chat/file?id=f2", false);
process.stdout.write(JSON.stringify([picture.getAttribute("src"), picture.loading, picture.decoding, observed.size]));
""")
        self.assertEqual(said, ["/api/chat/file?id=f2", "lazy", "async", 0])

    def test_wired_into_the_chat(self) -> None:
        source = self.source
        self.assertIn("if (one.role === \"user\") sideFilesShown(line, meta.attachments || [], true);", source)
        self.assertIn("sideLazyPicture(small, picture.url, !sideNearEnd());", source, "the screen's picture too")
        self.assertIn("sideFarSoon();", _function(source, "renderNotes"), "looked at as the chat scrolls")
        self.assertIn("if (held) sideRedraw(held);", _function(source, "sideJumpTo"), "a message found is drawn again")
        self.assertIn("line._json = one;", _function(source, "sideShowPast"))
        self.assertIn("card._json = one;", _function(source, "sideShowPast"), "a card told before, too")
        self.assertIn("return line;", _function(source, "sidePastNote"))
        styles = (WEB / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-chat-log > .side-unloaded {", styles)
        checked = subprocess.run(["node", "--check", str(WEB / "notes.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(checked.returncode, 0, checked.stderr)


if __name__ == "__main__":
    unittest.main()
