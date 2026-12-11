"""WHAT IS OVER WHAT, BY ONE TABLE (the user, 2026-11-21: "这种铁轨+水下，人应该在铁轨下" - "以后怎么防止出现这个问题" -
"都做"): Play draws every layer in the order of its height (play.js PLAY_LAYERS) and puts the walker in at its own
(playWalkerHeight). These tests hold the rules, so a change of order that breaks one fails here."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
PLAY = (WEB / "play.js").read_text(encoding="utf-8").replace("\r", "")


def _between(start: str, end: str) -> str:
    i = PLAY.index(start)
    return PLAY[i:PLAY.index(end, i)]


@unittest.skipUnless(shutil.which("node"), "node is needed to read the table")
class HeightsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        table = _between("const PLAY_HEIGHTS = ", "/* The walker: zoomed out")
        script = ("const play = {};\n" + table + "\n"
                  "const out = { layers: PLAY_LAYERS.map((one) => ({ name: one.name, h: one.h })), heights: PLAY_HEIGHTS,\n"
                  "  walker: {} };\n"
                  "play.swimming = true; out.walker.swimming = playWalkerHeight();\n"
                  "play.swimming = false; out.walker.onFoot = playWalkerHeight();\n"
                  "play.ride = {}; out.walker.riding = playWalkerHeight();\n"
                  "console.log(JSON.stringify(out));")
        said = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        if said.returncode:
            raise AssertionError(said.stderr)
        cls.out = json.loads(said.stdout)
        cls.h = {one["name"]: one["h"] for one in cls.out["layers"]}

    def test_every_layer_has_its_height_drawn_lowest_first_and_named_once(self) -> None:
        heights = [one["h"] for one in self.out["layers"]]
        self.assertEqual(heights, sorted(heights), "the table is in the order it is drawn")
        names = [one["name"] for one in self.out["layers"]]
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(all(isinstance(h, (int, float)) for h in heights))

    def test_a_swimmer_is_under_the_rails_and_what_runs_on_them(self) -> None:
        self.assertLess(self.out["walker"]["swimming"], self.h["acts"])
        self.assertLess(self.out["walker"]["swimming"], self.h["pieces"])
        self.assertGreater(self.out["walker"]["swimming"], self.h["motion"], "over the water's own motion")

    def test_on_foot_over_the_lines_under_the_bush_the_clouds_and_the_sky(self) -> None:
        on_foot = self.out["walker"]["onFoot"]
        self.assertGreater(on_foot, self.h["acts"])
        self.assertGreater(on_foot, self.h["signs"])
        for over in ("bush over feet", "clouds over", "sky", "said", "banner"):
            self.assertLess(on_foot, self.h[over], over)
        self.assertIsNone(self.out["walker"]["riding"], "riding, what it rides draws it")

    def test_the_sky_over_the_world_and_what_is_read_over_the_sky(self) -> None:
        world = [h for name, h in self.h.items() if name not in ("sky", "map", "said", "banner")]
        self.assertLess(max(world), self.h["sky"])
        for read in ("map", "said", "banner"):
            self.assertGreater(self.h[read], self.h["sky"])


class OnlyThroughTheTableTests(unittest.TestCase):
    def test_the_frame_draws_its_layers_only_from_the_table(self) -> None:
        frame = _between("function playDraw() {", "/* HEIGHTS: WHAT IS OVER WHAT")
        for call in ("playPiecesDraw(", "playActDraw(", "playSignsDraw(", "playSkyDraw(", "playCloudsOverDraw(",
                     "playBushesDraw(", "playFacadesDraw(", "playRoutesDraw(", "playBannerDraw("):
            self.assertNotIn(call, frame, f"{call} is drawn from PLAY_LAYERS, at its height")
        self.assertIn("for (const one of PLAY_LAYERS)", frame)
        self.assertEqual(len(re.findall(r'layer\("walker"', frame)), 2, "the walker put in at its height, or last")

    def test_no_hand_made_redraw_over_the_walker(self) -> None:
        act = (WEB / "play-act.js").read_text(encoding="utf-8")
        self.assertNotIn("playRailsOverTheWalker", act + PLAY)


class LetGoWhenShutTests(unittest.TestCase):
    def test_every_cache_of_pictures_is_let_go(self) -> None:
        """2026-11-23: the side panel at 2 GB after Play was shut - caches added after playUnload was written were kept."""
        web = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
        source = "".join((web / name).read_text(encoding="utf-8") for name in
                         ("play.js", "play-regions.js", "play-sky.js", "play-act.js", "play-sound.js"))
        start = source.index("function playUnload() {")
        unload = source[start:source.index("\nfunction ", start + 10)]
        caches = set(re.findall(r"play\.([A-Za-z]+) = play\.\1 \|\| new (?:Map|Set)\(\)", source))
        small = {"pan", "layerFailed", "miniKeptDirty"}          # no pictures in them
        self.assertIn("cloudPictures", caches)
        for name in sorted(caches - small):
            self.assertTrue(f"play.{name}" in unload or f'"{name}"' in unload,
                            f"play.{name} is not let go when Play is shut")
        for name in ("night", "weatherSmall", "nightSmall"):
            self.assertIn(f"playSky.{name}", unload)


def _part(start: str, end: str = "\n}\n") -> str:
    i = PLAY.index(start)
    return PLAY[i:PLAY.index(end, i) + len(end)]


def _node(script: str) -> dict:
    said = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    if said.returncode:
        raise AssertionError(said.stderr)
    return json.loads(said.stdout)


@unittest.skipUnless(shutil.which("node"), "node is needed")
class ANewWorldOpensCloseTests(unittest.TestCase):
    """The user, 2026-11-23: "为什么我一开始的view就可以很大，这是个新世界，一开始我的view应该是很小的"."""

    @classmethod
    def setUpClass(cls) -> None:
        consts = re.search(r"const PLAY_ZOOM_KEY = .*?const PLAY_ZOOM_ON_OPEN = \d+;", PLAY, re.S).group(0)
        cls.code = "\n".join([
            "const PLAY_TILE = 16;", consts, _part("const PLAY_ZOOM_ROOM = ", "\n"),
            _part("function playZoomKept("), _part("function playZoomKeep("), _part("function playDrawnBox("),
            _part("function playZoomFarthest("),
            "const store = {}; const localStorage = { getItem: (k) => (k in store ? store[k] : null),"
            " setItem: (k, v) => { store[k] = String(v); } };",
            "const play = { zoom: 0, world: null };",
        ])

    def test_the_zoom_kept_is_for_its_own_world_only(self) -> None:
        out = _node(self.code + """
const said = {};
said.never = playZoomKept("w1");
play.world = { born: "w1" }; play.zoom = -3; playZoomKeep();
said.same = playZoomKept("w1");
said.other = playZoomKept("w2");
store.playZoom = "-3";                                     // kept before the rule: a bare number
said.bare = playZoomKept("w1");
console.log(JSON.stringify({ said, onOpen: PLAY_ZOOM_ON_OPEN }));""")
        on_open = out["onOpen"]
        self.assertEqual(out["said"], {"never": on_open, "same": -3, "other": on_open, "bare": on_open})

    def test_how_far_out_follows_what_is_drawn(self) -> None:
        out = _node(self.code + """
const W = 630, H = 1350, base = 3;                         // a side panel: about 13 tiles across at a tile's own
const house = { rect: [4, 1, 17, 13] };
const closed = { closed: true, zones: [house], landmarks: [], paths: new Map([["40,40", {}]]) };
const small = { zones: [house], landmarks: [], paths: new Map() };
const grown = { zones: [house, { rect: [60, 30, 75, 42] }], landmarks: [], paths: new Map([["30,20", {}]]) };
const huge = { zones: [house, { rect: [400, 300, 410, 310] }], landmarks: [], paths: new Map() };
const far = (map) => playZoomFarthest(base, W, H, playDrawnBox(map));
console.log(JSON.stringify({ closed: far(closed), closedBox: playDrawnBox(closed), small: far(small), grown: far(grown),
  huge: far(huge), none: playZoomFarthest(base, W, H, null), floor: 1 - base - PLAY_ZOOM_FAR }));""")
        self.assertEqual(out["closedBox"], [2, -1, 19, 15], "the house alone and a tile or two - not the road past it")
        self.assertEqual(out["closed"], -1, "one step out shows the house whole: no farther")
        self.assertGreaterEqual(out["small"], -2)
        self.assertLess(out["grown"], out["small"], "farther as the world grows")
        self.assertEqual(out["huge"], out["floor"], "never past PLAY_ZOOM_FAR")
        self.assertEqual(out["none"], out["floor"])
        for name in ("closed", "small", "grown", "huge"):
            self.assertLessEqual(out[name], 0, "a tile's own view always allowed")

    def test_the_fit_holds_it_and_the_climb_comes_back_to_where_it_was(self) -> None:
        fit = _between("function playFit() {", "\n}\n")
        self.assertIn("playZoomFarthest(base, play.canvas.width, play.canvas.height, playDrawnBox(play.map))", fit)
        self.assertNotIn("Math.max(1 - base - PLAY_ZOOM_FAR", fit)
        opened = _between("async function playOpen", "\n}\n")
        self.assertIn("play.zoom = playZoomKept(play.world && play.world.born);", opened)
        self.assertIn("play.zoom = before;", PLAY)
        self.assertNotIn("playZoom(2); }, 5000)", PLAY)


@unittest.skipUnless(shutil.which("node"), "node is needed")
class TheHouseAloneHasNoLandsEdgeTests(unittest.TestCase):
    """The user, 2026-11-23, of green bars with dots in a row by the new house, in the dark: "旁边这些东西是什么"."""

    def _rims(self, closed: bool) -> dict:
        script = "\n".join([
            "const PLAY_LAY_MARGIN = 4, PLAY_CHUNK = 8;",
            "function playHash(a, b, c) { return Math.abs((a * 73856093) ^ (b * 19349663) ^ (c * 83492791)) % 1000 / 1000; }",
            "function playNoise() { return 0.5; }",
            _part("const PLAY_RIMS_OF = {", "\n};\n"), _part("const PLAY_RIM_LOOKS = {", "\n};\n"),
            "const PLAY_RIM_FAR = 3, PLAY_RIM_STRETCH = 9;",
            _part("function playPixelDisc("), _part("function playRimsOf("), _part("function playRimMark("),
            _part("function playLandRims("),
            f"const play = {{ map: {{ closed: {str(closed).lower()}, regions: [{{ biome: 'meadow', rims: ['flowers'] }}] }} }};",
            """
const W = 16, none = [], ground = [], owner = [];
for (let y = 0; y < W; y += 1) for (let x = 0; x < W; x += 1) { const out = x >= 8; none.push(out ? 1 : 0); ground.push(out ? "none" : "floor"); owner.push(0); }
const marks = []; let colour = "";
const context = { set fillStyle(c) { colour = c; }, get fillStyle() { return colour; }, fillRect(x, y, w, h) { marks.push([colour, x, y, w, h]); } };
playLandRims(context, { W, ground, none, owner }, 0, 0);
const beds = {};                                         // the green under the flowers, tile by tile
for (const [c, x, y, w, h] of marks) if (c === "#5f9a43") { const k = Math.floor(x / 16) + "," + Math.floor(y / 16); (beds[k] = beds[k] || []).push([x % 16, y % 16, w, h]); }
console.log(JSON.stringify({ n: marks.length, beds: Object.values(beds).map((one) => JSON.stringify(one)) }));"""])
        return _node(script)

    def test_closed_nothing_drawn_round_the_house(self) -> None:
        self.assertEqual(self._rims(True)["n"], 0)

    def test_a_lands_flower_edge_a_ragged_bed_not_one_bar_repeated(self) -> None:
        out = self._rims(False)
        self.assertGreater(out["n"], 0)
        self.assertGreater(len(out["beds"]), 3)
        self.assertGreater(len(set(out["beds"])), len(out["beds"]) // 2, "each tile's bed its own")


@unittest.skipUnless(shutil.which("node"), "node is needed")
class TheCornerSaysTheLandTests(unittest.TestCase):
    """The user, 2026-11-23: "你这个月相东西没用，还不如显示当前地形/主题"."""

    def test_its_name_and_scene_the_house_alone_home(self) -> None:
        zh = {"Home": "家", "Launch site": "发射场"}
        script = "\n".join([
            f"const ZH = {json.dumps(zh, ensure_ascii=False)}; let lang = 'en';",
            "function playWords(t) { return lang === 'zh' && ZH[t] ? ZH[t] : t; }",
            _part("function playSceneWords("), _part("function playLandWords("),
            """
const land = { name: "秋光里的黎明发射场", scene: "launch_site" };
const out = { en: playLandWords(land, false), closedEn: playLandWords(land, true), none: playLandWords(null, false),
  noScene: playLandWords({ name: "Starting Village" }, false), named: playLandWords({ name: "Launch site", scene: "launch_site" }, false) };
lang = "zh"; out.zh = playLandWords(land, false); out.closedZh = playLandWords(land, true);
console.log(JSON.stringify(out));"""])
        out = _node(script)
        self.assertEqual(out["zh"], "秋光里的黎明发射场 · 发射场")
        self.assertEqual(out["en"], "秋光里的黎明发射场 · Launch site")
        self.assertEqual((out["closedEn"], out["closedZh"]), ("Home", "家"))
        self.assertEqual(out["none"], "")
        self.assertEqual(out["noScene"], "Starting Village")
        self.assertEqual(out["named"], "Launch site", "the scene not said twice")

    def test_no_moon_words_said_the_moon_still_drawn(self) -> None:
        status = _between("function playStatus() {", "\n}\n")
        self.assertNotIn("Moon", status)
        self.assertNotIn("PLAY_MOONS", PLAY)
        self.assertIn("playLandWords(region, Boolean(play.map && play.map.closed))", status)
        sky = (WEB / "play-sky.js").read_text(encoding="utf-8")
        self.assertIn("playMoonDraw(ctx, moon", sky)


_STEADY = r"""
const fs = require("fs"), vm = require("vm"), path = require("path");
const web = process.argv[1];
const stub = () => new Proxy(function () {}, {
  get: (t, k) => (k === Symbol.toPrimitive ? () => 0 : k === "then" || k === Symbol.iterator ? undefined : stub()),
  apply: () => stub(), construct: () => stub(), set: () => true,
});
const ctx = { console, setTimeout: () => 0, clearTimeout: () => {}, setInterval: () => 0, requestAnimationFrame: () => 0,
  setImmediate, stub, localStorage: { getItem: () => null, setItem: () => {} }, document: stub(), window: { addEventListener: () => {} },
  navigator: stub(), performance: { now: () => Date.now() }, api: stub(), toast: () => {}, escapeHtml: String,
  fetch: () => new Promise(() => {}), Image: function () { return stub(); }, ResizeObserver: function () { return stub(); },
  MutationObserver: function () { return stub(); }, getComputedStyle: () => stub(), addEventListener: () => {}, location: stub() };
ctx.globalThis = ctx;
vm.createContext(ctx);
const code = ["play.js", "play-regions.js", "play-sky.js", "play-act.js", "play-sound.js"]
  .map((n) => fs.readFileSync(path.join(web, n), "utf8")).join("\n;\n");
vm.runInContext(code + `
;globalThis.__steady = async () => {
  const tick = () => new Promise((done) => setImmediate(done));
  const world = { born: "2026-01-01T00:00:00+00:00", items: [],
    zones: [{ id: "z1", kind: "home", name: "Home", x: 4, y: 1, w: 11, h: 6, door: 10, region: "r1" }],
    regions: [{ id: "r1", name: "A made-up land", ox: 0, oy: 0, biome: "meadow", layout: "village", palette: "day", weather: "fair" }] };
  play.on = true; play.off = false; play.world = world; play.map = playLay(world, "a1");
  let sized = 0, relaid = 0, cleared = 0, drawn = [];
  const canvas = { get width() { return 640; }, set width(v) { sized += 1; }, get height() { return 480; }, set height(v) { sized += 1; } };
  play.canvas = canvas; play.scale = 1; play.me.x = 9.5; play.me.y = 10.5;
  play.ctx = new Proxy({}, { get: (t, k) => (k === "drawImage" ? (img) => drawn.push(img) : k in t ? t[k] : () => stub()),
                             set: (t, k, v) => { t[k] = v; return true; } });
  for (let k = 0; k < 120; k += 1) { drawn = []; playDraw(); await tick(); }
  // those in sight (standing, the ring round the view is drawn too - 2026-11-24, playPrepWanted)
  const laid = [...play.chunks.values()].filter((one) => drawn.includes(one));
  const shown = () => laid.filter((one) => drawn.includes(one)).length;
  const lay = playLay, fit = playFit, clear = playChunksClear;
  playLay = (...a) => { relaid += 1; return lay(...a); };
  playFit = (...a) => { sized += 100; return fit(...a); };
  playChunksClear = (...a) => { cleared += 1; return clear(...a); };
  play.keys.add("ArrowRight");                                   // walking
  const steps = [];
  for (let k = 0; k < 4; k += 1) { drawn = []; play.me.x += 0.1; playDraw(); await tick(); steps.push(shown()); }
  const stepCleared = cleared;
  // what a block shows comes in while walking (a floor's picture): the blocks drawn again - the old ones shown meanwhile
  clear();
  drawn = []; playDraw(); await tick();
  const meanwhile = shown();
  play.keys.clear();                                             // stopped: drawn again, the old let go
  for (let k = 0; k < 120; k += 1) { drawn = []; playDraw(); await tick(); }
  // THE CORNER (the user, 2026-11-23: "之前的时间和天气/夜晚要留着"): no step yet (play.region unknown) - the land, the
  // weather and the hour all the same; no moon in words
  const note = { innerHTML: "", hidden: true };
  play.el = { querySelector: () => note, querySelectorAll: () => [] };
  play.region = null; play.upTo = "2026-01-02";
  playStatus();
  return { blocks: laid.length, steps, meanwhile, sized, relaid, stepCleared, before: play.chunksBefore ? play.chunksBefore.size : 0,
           again: play.chunks.size, corner: note.innerHTML };
};`, ctx, { filename: "play-all.js" });
ctx.__steady().then((out) => console.log(JSON.stringify(out)), (err) => { console.error(err); process.exit(1); });
"""


@unittest.skipUnless(shutil.which("node"), "node is needed")
class WalkingDrawsSteadilyTests(unittest.TestCase):
    """The user, 2026-11-23: "而且你现在play走路的时候屏幕一闪一闪的" - every block was let go at once when a picture in
    one came in (or the world reloaded as it grew), and while walking none is laid: the view dark till the walk stopped."""

    def test_a_step_neither_resizes_nor_lays_again_and_the_old_blocks_stand_in(self) -> None:
        said = subprocess.run(["node", "-e", _STEADY, str(WEB)], capture_output=True, text=True, encoding="utf-8",
                              timeout=120)
        if said.returncode:
            raise AssertionError(said.stderr)
        out = json.loads(said.stdout)
        self.assertGreaterEqual(out["blocks"], 2)
        self.assertEqual(out["steps"], [out["blocks"]] * 4, "each step draws every block in sight")
        self.assertEqual(out["sized"], 0, "a step never sizes the canvas (that clears it)")
        self.assertEqual(out["relaid"], 0, "nor lays the world again")
        self.assertEqual(out["stepCleared"], 0, "nor lets go of the blocks drawn")
        self.assertEqual(out["meanwhile"], out["blocks"], "let go of while walking: the old pictures shown, not the dark")
        self.assertEqual(out["before"], 0, "stopped: drawn again and the old let go")
        self.assertGreaterEqual(out["again"], out["blocks"])
        corner = out["corner"]
        self.assertIn("A made-up land", corner)
        self.assertIn("☀", corner, "the weather")
        self.assertRegex(corner, r"(Night|Dawn|Dusk|Daytime) \d\d:\d\d", "the hour, day or night")
        self.assertNotIn("moon", corner.lower())


# Walking and running across land never drawn yet, on a clock of its own (60 frames a second) where each step of laying
# or painting a block costs STEP_MS (play-regions.js playLaySteps, play.js playChunkPaintSteps - ~1.4 ms each in node):
# each frame, is every block in sight drawn from its own picture (not the map's blur, not the dark), and how much of the
# frame went to laying and painting?
_RUNNING = _STEADY.split("vm.runInContext(code + `")[0] + r"""ctx.__args = process.argv.slice(2);
vm.runInContext(code + `
;globalThis.__running = async () => {
  const [mode, scale, frames] = [__args[0], Number(__args[1]), Number(__args[2])];
  const STEP_MS = 2, tick = () => new Promise((done) => setImmediate(done));
  let clock = 1e6, heavyNow = 0, wholeAtOnce = 0;
  performance.now = () => clock;
  const world = { born: "2026-01-01T00:00:00+00:00", items: [],
    zones: [{ id: "z1", kind: "home", name: "Home", x: 4, y: 1, w: 11, h: 6, door: 10, region: "r1" }],
    regions: [{ id: "r1", name: "A made-up land", ox: 0, oy: 0, biome: "meadow", layout: "village", palette: "day", weather: "fair" }] };
  play.el = stub(); play.on = true; play.off = false; play.world = world; play.map = playLay(world, "a1");
  let drawn = [];
  play.canvas = { width: 640, height: 480 }; play.scale = scale; play.me.x = 9.5; play.me.y = 10.5;
  play.ctx = new Proxy({}, { get: (t, k) => (k === "drawImage" ? (img) => drawn.push(img) : k in t ? t[k] : () => stub()),
                             set: (t, k, v) => { t[k] = v; return true; } });
  // each step of laying or painting takes STEP_MS of the clock
  const costly = (made) => function (...a) {
    const steps = made(...a);
    return { next: () => { clock += STEP_MS; heavyNow += STEP_MS; return steps.next(); }, [Symbol.iterator]() { return this; } };
  };
  playLaySteps = costly(playLaySteps); playChunkPaintSteps = costly(playChunkPaintSteps);
  let frameAt = clock;
  const frame = () => { frameAt += 1000 / 60; clock = Math.max(clock, frameAt); heavyNow = 0; drawn = []; };
  for (let k = 0; k < 240; k += 1) { frame(); playDraw(); await tick(); }    // stood: what is in sight drawn
  const stood = play.chunks.size;
  const lay = playLayBlock, paint = playChunkPaint;
  playLayBlock = (...a) => { wholeAtOnce += 1; return lay(...a); };            // a whole block in one go
  playChunkPaint = (...a) => { wholeAtOnce += 1; return paint(...a); };
  playBlocked = () => false;                                     // on and on, whatever stands there
  play.keys.add("right"); play.running = mode === "run"; playRunning = true;
  const chunkSize = PLAY_CHUNK * PLAY_TILE * play.scale, from = play.me.x;
  let notDrawn = 0, firstAt = null, heaviest = 0, laidOrPainted = 0;
  for (let k = 0; k < frames; k += 1) {
    frame(); playStep(1 / 60); playDraw(); await tick();
    heaviest = Math.max(heaviest, heavyNow);
    if (heavyNow) laidOrPainted += 1;
    const c0 = Math.floor(play.camera.x / chunkSize), c1 = Math.floor((play.camera.x + 640) / chunkSize);
    const r0 = Math.floor(play.camera.y / chunkSize), r1 = Math.floor((play.camera.y + 480) / chunkSize);
    let whole = true;
    for (let cy = r0; cy <= r1; cy += 1) for (let cx = c0; cx <= c1; cx += 1) {
      const one = play.chunks.get(playChunkKey(cx, cy, scale < 1));
      if (!one || !drawn.includes(one)) whole = false;
    }
    if (!whole) { notDrawn += 1; if (firstAt === null) firstAt = play.me.x; }
  }
  return { frames, stood, notDrawn, firstAt, ran: play.me.x - from, heaviest, laidOrPainted, wholeAtOnce, step: STEP_MS,
           budget: PLAY_PREP_MOVING_MS };
};`, ctx, { filename: "play-all.js" });
ctx.__running().then((out) => console.log(JSON.stringify(out)), (err) => { console.error(err); process.exit(1); });
"""


def _run_across(mode: str, scale: float, frames: int) -> dict:
    said = subprocess.run(["node", "-e", _RUNNING, str(WEB), mode, str(scale), str(frames)], capture_output=True, text=True,
                          encoding="utf-8", timeout=240)
    if said.returncode:
        raise AssertionError(said.stderr)
    return json.loads(said.stdout)


@unittest.skipUnless(shutil.which("node"), "node is needed")
class RunningDrawsTheBlocksAheadTests(unittest.TestCase):
    """The user, 2026-11-24: "你现在还是跑步的时候屏幕会一闪一闪的，是灯光的原因吗" - not the lights: while moving no block
    was laid or drawn, so land run into showed as the map's blur (or the dark) till each stop - blur, sharp, blur. Then
    "另外你那个play现在确实走路会一卡一卡的": a whole block laid or drawn in one frame every 250 ms (~100-200 ms each) - now
    a few milliseconds of each frame, the blocks ahead made ready before they come into sight."""

    def _holds(self, out: dict, tiles: int) -> None:
        self.assertGreater(out["stood"], 0, "standing, what is in sight drawn")
        self.assertGreater(out["ran"], tiles, "on into the sight of blocks never drawn")
        self.assertEqual(out["notDrawn"], 0, f"frames with a block in sight not drawn (first at x={out['firstAt']})")
        self.assertEqual(out["wholeAtOnce"], 0, "no block laid or painted whole in one frame")
        self.assertGreater(out["laidOrPainted"], 0, "the land ahead made ready on the way")
        self.assertLessEqual(out["heaviest"], out["budget"], "no frame spends more than its share laying and painting")

    def test_running_fifty_tiles_every_block_in_sight_drawn_and_no_frame_heavy(self) -> None:
        self._holds(_run_across("run", 3, 360), 50)

    def test_walking_close_up_the_same(self) -> None:
        self._holds(_run_across("walk", 2, 600), 40)

    def test_running_a_tiles_own_size_out_the_same(self) -> None:
        self._holds(_run_across("run", 1, 360), 50)


if __name__ == "__main__":
    unittest.main()
