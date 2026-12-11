"""THE MAP DRAWN AGAIN ONLY WHEN IT LOOKS OTHERWISE, AND NEVER FROM THE GPU (the user, 2026-11-24: "现在play 移动屏幕还是
会闪烁，而且走路也会一卡一卡的"): the page held 250-370 ms again and again while the map's blocks were drawn anew - each
block read the GPU's tiles back (play.js playSoftOf, playSoftContext), and every block was drawn anew each time a land's
days, feeling or music changed (playLandLooks) or the map grew a tile (playMiniBase's kept picture put where it lies).
These tests hold those."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
PLAY = (WEB / "play.js").read_text(encoding="utf-8").replace("\r", "")


def _part(start: str, end: str = "\n}\n") -> str:
    i = PLAY.index(start)
    return PLAY[i:PLAY.index(end, i) + len(end)]


def _node(script: str) -> dict:
    said = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    if said.returncode:
        raise AssertionError(said.stderr)
    return json.loads(said.stdout)


@unittest.skipUnless(shutil.which("node"), "node is needed")
class ALandsMarkTests(unittest.TestCase):
    def test_what_growth_changes_of_a_land_leaves_its_mark_and_how_it_looks_does_not(self) -> None:
        code = _part("const PLAY_LAND_UNSEEN = ", ");\n") + _part("function playLandLooks(")
        out = _node(code + """
const land = { id: "r1", biome: "meadow", palette: "day", layout: "village", ox: 0, oy: 0, edges: ["sea"],
               days: ["2026-11-01", "2026-11-02"], feeling: "calm", mood: "slow", music: { tempo: 80 }, weather: "rain",
               scene: "spring_meadow", name: "Home", why: "w", look: "l", to_them: "t", words: { zh: {} } };
const mark = (r) => JSON.stringify(playLandLooks(r));
const grown = { ...land, days: ["2026-11-01", "2026-11-09"], feeling: "glad", mood: "fast", music: { tempo: 120 },
                weather: "snow", scene: "winter", name: "Other", words: {} };
console.log(JSON.stringify({
  grownSame: mark(grown) === mark(land),
  paletteSeen: mark({ ...land, palette: "dusk" }) !== mark(land),
  biomeSeen: mark({ ...land, biome: "desert" }) !== mark(land),
  edgesSeen: mark({ ...land, edges: ["sky"] }) !== mark(land),
  newFieldSeen: mark({ ...land, something_new: 1 }) !== mark(land),
}));""")
        self.assertTrue(out["grownSame"], "its days, feeling, mood, music, weather and words draw nothing of its blocks")
        for key in ("paletteSeen", "biomeSeen", "edgesSeen", "newFieldSeen"):
            self.assertTrue(out[key], key)

    def test_the_mark_of_a_block_takes_the_land_as_it_looks(self) -> None:
        self.assertIn("index.miniLands = playMiniHash(JSON.stringify((play.world.regions || []).map(playLandLooks))).toString(36);",
                      PLAY)
        self.assertNotIn("JSON.stringify(play.world.regions || [])", PLAY)

    def test_what_the_page_draws_never_names_a_field_it_paints_with_as_unseen(self) -> None:
        unseen = _part("const PLAY_LAND_UNSEEN = ", ");\n")
        for painted in ("biome", "palette", "layout", "edges", "rims", "road", "landmark", "lights", "night", "theme",
                        "architecture", "shape", "ox", "oy", "from", "area", "closed", "laid"):
            self.assertNotIn(f'"{painted}"', unseen, painted)


@unittest.skipUnless(shutil.which("node"), "node is needed")
class NothingReadBackFromTheGpuTests(unittest.TestCase):
    def test_a_map_block_draws_the_twin_kept_in_the_pages_memory(self) -> None:
        code = "const PLAY_OFF_PAGE = { willReadFrequently: true };\n" + _part("const PLAY_SOFT_TWIN_MOST = ", ";\n") \
            + _part("function playSoftOf(") + _part("function playSoftContext(")
        out = _node("""
class HTMLCanvasElement { constructor() { this.width = 0; this.height = 0; } getContext(_t, o) { this.opts = o; return { drawImage() {} }; } }
const document = { createElement: () => new HTMLCanvasElement() };
""" + code + """
const drawn = [];
const context = playSoftContext({ drawImage(source) { drawn.push(source.name); } });
const twin = new HTMLCanvasElement(); twin.name = "twin";
const small = new HTMLCanvasElement(); small.name = "gpu-small"; small.width = small.height = 16; small.soft = twin;
const large = new HTMLCanvasElement(); large.name = "gpu-large"; large.width = large.height = 256; large.fine = true;
const image = { name: "sheet" };
context.drawImage(small, 0, 0); context.drawImage(large, 0, 0); context.drawImage(large, 0, 0); context.drawImage(image, 0, 0);
console.log(JSON.stringify({ drawn, largeTwinSoft: Boolean(large.soft && large.soft.opts && large.soft.opts.willReadFrequently),
                             sameTwin: drawn[1] === drawn[2] }));""")
        self.assertEqual(out["drawn"][0], "twin")
        self.assertNotIn("gpu-large", out["drawn"], "a large one copied once into the page's memory and drawn from there")
        self.assertTrue(out["largeTwinSoft"])
        self.assertEqual(out["drawn"][3], "sheet", "a sheet's picture as it is")

    def test_the_map_block_and_the_wall_tile_draw_from_the_twins(self) -> None:
        self.assertIn('const small = playSoftContext(canvas.getContext("2d", PLAY_OFF_PAGE));', PLAY)
        self.assertIn("c.drawImage(playSoftOf(tex), 0, 0);", PLAY)
        self.assertIn("shown.soft = soft;", _part("function playFinePixel("))
        self.assertIn("if (held.soft) { playFree(held.soft, depth + 1); held.soft = null; }", PLAY, "freed with it")


class TheMapKeptAsItWasTests(unittest.TestCase):
    def test_a_map_a_tile_larger_keeps_its_kept_picture_where_it_lies(self) -> None:
        base = _part("function playMiniBase(")
        self.assertIn("const dx = (was.left - left) * R, dy = (was.top - top) * R;", base)
        self.assertIn("tiles.getContext(\"2d\", PLAY_OFF_PAGE).drawImage(image, dx, dy);", base)
        self.assertIn("&& inside(todo[k][0], todo[k][1])", base, "a block only if all of it in the map was in the picture")
        self.assertNotIn("was.w !== tiles.width", base)

    def test_the_map_waits_while_it_is_looked_over_as_while_they_move(self) -> None:
        self.assertIn("if (playMoving() || playMiniLooking()) { setTimeout(step, 1000); return; }", _part("function playMiniBase("))

    def test_a_world_sent_again_keeps_the_map_shown_till_the_new_one_is_whole_even_hidden(self) -> None:
        self.assertIn("if (play.miniBase && play.mini && (!play.mini.hidden || sameMap)) playMiniBase(true);", PLAY)
        self.assertIn("tiles, left, top, area: play.area };", PLAY)


@unittest.skipUnless(shutil.which("node"), "node is needed")
class TheWorldComingAgainTests(unittest.TestCase):
    """(the user, 2026-11-24: "你现在的play还是一闪一闪的，你看看"): a growing world sent again every few seconds let go of
    every block - its picture, its ground laid, its clouds - and the view blinked at each new part. What did not change
    stays as it is; the rest shows its old picture till its new one is made."""

    def _run(self, tail: str) -> dict:
        code = "\n".join([
            "const playFree = (one) => { if (one) one.freed = true; };",
            "const play = { chunks: new Map(), chunksBefore: null, chunkAsked: new Map(), painting: new Map() };",
            "const MARKS = { old: { '0,0': 'a', '1,0': 'b', '2,0': 'c' }, next: { '0,0': 'a', '1,0': 'B', '2,0': 'c' } };",
            "const playMiniSig = (map, cx, cy) => MARKS[map.name][`${cx},${cy}`];",
            _part("function playCarryMarks("), _part("function playCarryOver("),
            _part("// `same`: the blocks (cx,cy)", "\n}\n"),
        ])
        return _node(code + tail)

    def test_only_the_blocks_whose_marks_changed_are_let_go(self) -> None:
        out = self._run("""
const old = { name: 'old', laid: new Map([['0,0', { b: 0 }], ['1,0', { b: 1 }]]), cloudsSeen: new Map([['0,0', ['c0']], ['1,0', ['c1']], ['5,5', ['far']]]) };
const pic = (n) => ({ n });
play.chunks.set('0,0', pic('p00')); play.chunks.set('1,0', pic('p10')); play.chunks.set('2,0h', pic('p20'));
const carry = playCarryMarks(old);
const next = { name: 'next', laid: new Map() };
const same = playCarryOver(carry, next);
playChunksClear(true, same);
console.log(JSON.stringify({
  same: [...same].sort(), laid: [...next.laid.keys()].sort(), clouds: [...next.cloudsSeen.keys()].sort(),
  chunks: [...play.chunks.keys()].sort(), before: [...(play.chunksBefore || new Map()).keys()].sort(),
}));""")
        self.assertEqual(out["same"], ["0,0", "2,0"])
        self.assertEqual(out["laid"], ["0,0"], "its ground laid kept; the changed one laid again")
        self.assertEqual(out["chunks"], ["0,0", "2,0h"], "their pictures kept, at either size")
        self.assertEqual(out["before"], ["1,0"], "the changed one's old picture shown till its new one is made")
        self.assertEqual(out["clouds"], ["0,0", "1,0", "5,5"], "every block's clouds kept till made again")

    def test_another_world_lets_go_of_all(self) -> None:
        out = self._run("""
play.chunks.set('0,0', { n: 1 });
playChunksClear(false, new Set(['0,0']));
console.log(JSON.stringify({ chunks: play.chunks.size, before: play.chunksBefore }));""")
        self.assertEqual(out["chunks"], 0)
        self.assertIsNone(out["before"])

    def test_the_marks_are_taken_under_the_world_as_it_was(self) -> None:
        load = _part("async function playLoadWorld(")
        self.assertLess(load.index("playCarryMarks(play.map)"), load.index("play.world = playInLanguage(said.world, language);"))
        self.assertLess(load.index("play.map = playLay(play.world, play.area);"), load.index("playCarryOver(carry, play.map)"))
        self.assertIn("playChunksClear(bornBefore === play.world.born, same);", load)


class RunningTheGpuIsNotHeldTests(unittest.TestCase):
    """(the user, 2026-11-24: "我现在play, 还是会shift 走的时候，走两步就卡"): a block painted on the GPU held the GPU's thread
    16-92 ms at a time while running into land not yet drawn."""

    def test_a_block_is_painted_in_the_pages_memory_and_copied_to_the_gpu_once(self) -> None:
        context = _part("function playChunkContext(")
        self.assertIn('playSoftContext(canvas.getContext("2d", PLAY_OFF_PAGE))', context, "from the twins: nothing read back")
        self.assertIn("playChunkPaint(playChunkContext(canvas, half), block, cx, cy, false);", _part("function playChunk("))
        self.assertIn("playChunkPaintSteps(playChunkContext(canvas, half), block, cx, cy, false)", _part("function playChunkSlice("))
        done = _part("function playChunkDone(")
        self.assertIn('canvas.getContext("2d").drawImage(painted, 0, 0);', done)
        self.assertIn("playFree(painted);", done)
        self.assertLess(done.index("playFree(painted);"), done.index("play.chunks.set(key, canvas);"))

    def test_a_lands_words_are_broken_into_lines_once(self) -> None:
        banner = _part("function playBannerDraw(")
        self.assertIn("if (!banner.card || banner.card.fit !== fit) {", banner)
        self.assertIn("const rows = banner.card.rows;", banner)


@unittest.skipUnless(shutil.which("node"), "node is needed")
class ShutLetsGoTests(unittest.TestCase):
    """(the user, 2026-11-24: "为什么我现在关闭play的按钮，memory使用还是居高不下"): shut, Play held ~500 MB of the GPU's
    for a minute, kept its sound's context and every tune decoded, and opened again after that minute it threw at once."""

    def test_shut_lets_go_within_a_moment(self) -> None:
        import re
        ms = int(re.search(r"const PLAY_KEPT_SHUT_MS = (\d+);", PLAY).group(1))
        self.assertLessEqual(ms, 5000)

    def test_what_it_draws_and_hears_with_is_let_go_and_made_again(self) -> None:
        unload = _part("function playUnload() {")
        self.assertIn("play.sheets = {};", unload, "the tile sheets: loaded again when it opens (playLoadSheets)")
        self.assertIn("play.materialsLoaded = null;", unload, "the rooms' materials asked for again")
        self.assertIn("playSoundLetGo();", unload)
        self.assertIn("if (kept instanceof Map) kept.clear(); else play[name] = null;", unload,
                      "a cache never made stays nothing - not an object playLetGoFar cannot go through")

    def test_the_sound_is_closed_and_its_tunes_dropped(self) -> None:
        out = _node("""
let closed = 0, stopped = 0;
const playSoundStop = () => { stopped += 1; };
const playSound = { ctx: { close: () => { closed += 1; return Promise.resolve(); } }, tracks: new Map([['a', {}]]),
                    sfx: new Map([['b', {}]]), noise: {}, beds: {}, heard: {}, musicIn: {}, timer: 1, birds: 2, fireTimer: 3,
                    volumes: { all: 0.6 } };
""" + _part("function playSoundLetGo(") + """
playSoundLetGo();
console.log(JSON.stringify({ closed, stopped, ctx: playSound.ctx, tracks: playSound.tracks, sfx: playSound.sfx,
                             beds: playSound.beds, musicIn: playSound.musicIn, volumes: playSound.volumes }));""")
        self.assertEqual((out["closed"], out["stopped"]), (1, 1))
        for key in ("ctx", "tracks", "sfx", "beds", "musicIn"):
            self.assertIsNone(out[key], key)
        self.assertEqual(out["volumes"], {"all": 0.6}, "the volumes chosen are kept")


if __name__ == "__main__":
    unittest.main()
