"""One road, one stuff; not so much dark round a land (the user, 2026-11-24).

"你这个道路design, 为什么会出现本来黄的，突然黑的这种不协调的道路设计": a road two tiles wide went paving, asphalt, paving,
asphalt in blocks of a few tiles - a road with no material of its own was painted tile by tile in the path of whichever
land the ground under it was, and the winding border between two lands crossed it again and again. Now what a road is
made of is decided once for the whole road (its own material, else its own land's way), and where two roads share a
tile the wider's goes on whole.

"你现在这个地块是不是阴影区域太大了": at night a small lit land, a great dim band round it, then the dark - a land's sea and
its own edge went on 18 tiles past its coast, a land of the sky's open sky with no end, and each land's night colour
was laid over all the dark nearest it. Now its open side is PLAY_OPEN_MOST tiles, and the plain dark one dark.

"这个地块交界处的混乱要改掉": where two lands met, each tile was drawn the other land's by chance ten tiles deep, the
other's light half over it. Now a tile is one land's along one winding line, their light mixed a tile or two either
side, a seam of stones where their grounds differ, and what stands by a road its own land's.

Every land, road and place here is made up."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
REGIONS = (WEB / "play-regions.js").read_text(encoding="utf-8").replace("\r", "")
SKY = (WEB / "play-sky.js").read_text(encoding="utf-8").replace("\r", "")


def _part(text: str, start: str, end: str = "\n}\n") -> str:
    i = text.index(start)
    return text[i:text.index(end, i) + len(end)]


def _node(script: str) -> dict:
    said = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    if said.returncode:
        raise AssertionError(said.stderr)
    return json.loads(said.stdout)


ROADS = "\n".join([
    _part(REGIONS, "function playRoadPieces("),
    _part(REGIONS, "function playRoadTileTake("),
    # the very `lay` of playLay, run over two made-up lands
    "function layer(regions, paths, blocked) {",
    _part(REGIONS, "  const lay = (route, n, wide, material) => {", "\n  };\n"),
    "  return lay; }",
    "const meadowLand = { layout: 'scattered', land: { path: ['dirt', 'dirt2'], street: 'cobble' } };",
    "const cityLand = { layout: 'scattered', land: { path: ['asphalt'], street: 'asphalt' } };",
])


@unittest.skipUnless(shutil.which("node"), "node is needed")
class OneRoadOneStuffTests(unittest.TestCase):
    def test_a_road_without_its_own_material_takes_its_own_lands_way_whatever_ground_it_crosses(self) -> None:
        out = _node(ROADS + """
const regions = [meadowLand, cityLand], paths = new Map(), lay = layer(regions, paths, new Set());
// a road two wide from the meadow (x < 20) across the border into the city (x >= 20), laid for the meadow
const route = []; for (let x = 0; x < 40; x += 1) route.push([x, 5]);
lay(route, 0, true);
const stuffs = new Set([...paths.values()].map((one) => one.pieces.join('/')));
console.log(JSON.stringify({ stuffs: [...stuffs], tiles: paths.size, one: new Set(paths.values()).size,
  grid: playRoadPieces({ layout: 'grid', land: { street: 'cobble', path: ['dirt'] } }, ''),
  islands: playRoadPieces({ layout: 'islands', land: { path: ['dirt'] } }, ''),
  own: playRoadPieces(cityLand, 'stone') }));""")
        self.assertEqual(out["stuffs"], ["dirt/dirt2"], "its own land's path from end to end - never the city's asphalt")
        self.assertEqual(out["tiles"], 80)
        self.assertEqual(out["one"], 1, "one record for the whole road")
        self.assertEqual(out["grid"], ["cobble"])
        self.assertEqual(out["islands"], ["bridge"])
        self.assertEqual(out["own"], ["stone"], "a road made of something: that, wherever it runs")

    def test_where_two_roads_cross_the_wider_goes_on_whole_and_never_the_two_by_turns(self) -> None:
        out = _node(ROADS + """
const regions = [meadowLand, cityLand], paths = new Map(), lay = layer(regions, paths, new Set());
const across = []; for (let x = 0; x < 30; x += 1) across.push([x, 10]);
const down = []; for (let y = 0; y < 30; y += 1) down.push([15, y]);
lay(down, 0, 1, 'dirt');                 // a lane, first
lay(across, 1, 2, 'asphalt');            // a wide road over it
const along = (y) => { const r = []; for (let x = 0; x < 30; x += 1) r.push((paths.get(`${x},${y}`) || {}).material || '-'); return r; };
const lane = []; for (let y = 0; y < 30; y += 1) lane.push((paths.get(`15,${y}`) || {}).material);
// two as wide: the first keeps its tiles
const p2 = new Map(), lay2 = layer(regions, p2, new Set());
lay2(across, 0, 2, 'cobble'); lay2(across, 1, 2, 'asphalt');
console.log(JSON.stringify({ top: along(10), low: along(11), lane, tie: [...new Set([...p2.values()].map((o) => o.material))] }));""")
        self.assertEqual(set(out["top"]), {"asphalt"}, "the wide road whole across the crossing")
        self.assertEqual(set(out["low"]), {"asphalt"})
        lane = out["lane"]
        self.assertEqual(lane[10:12], ["asphalt", "asphalt"], "the lane meets it and ends there")
        self.assertEqual(set(lane[:10] + lane[12:]), {"dirt"}, "the lane its own on either side")
        self.assertEqual(out["tie"], ["cobble"], "of two as wide, the one laid there first")

    def test_the_tiles_are_painted_in_their_roads_pieces_not_the_ground_under_them(self) -> None:
        self.assertIn("const pieces = one.pieces || playRoadPieces(regions[one.region], one.material);", REGIONS)
        # of its few pieces one in patches along it, not tile by tile (2026-11-24)
        self.assertIn("road(x, y, pieces[Math.min(pieces.length - 1, Math.floor(playNoise(x, y, 3, 8) * pieces.length))]);",
                      REGIONS)
        self.assertNotIn('one.material || (layout === "grid" ? region.land.street', REGIONS)


ROOM = "\n".join([
    _part(REGIONS, "const PLAY_SEA_MOST = ", "\n"),
    _part(REGIONS, "const PLAY_OPEN_MOST = ", "\n"),
    _part(REGIONS, "function playOutMost("),
])


@unittest.skipUnless(shutil.which("node"), "node is needed")
class NotSoMuchRoundALandTests(unittest.TestCase):
    def test_its_open_side_narrower_the_water_between_lands_and_islands_as_it_was(self) -> None:
        out = _node(ROOM + """
console.log(JSON.stringify({ open: playOutMost({ layout: 'scattered' }, false), islands: playOutMost({ layout: 'islands' }, false),
  strait: playOutMost({ layout: 'grid' }, true), sea: PLAY_SEA_MOST, most: PLAY_OPEN_MOST }));""")
        self.assertLess(out["most"], out["sea"])
        self.assertLessEqual(out["most"], 10, "about half what it was")
        self.assertEqual(out["open"], out["most"])
        self.assertEqual(out["islands"], out["sea"], "among islands the water between them as wide as before")
        self.assertEqual(out["strait"], out["sea"])

    def test_the_band_its_sky_its_sea_its_edge_ends_and_the_strait_no_spur_past_both_lands(self) -> None:
        self.assertIn("const most = playOutMost(regions[a], strait);", REGIONS)
        self.assertIn('if (out > most || regions[a].land.void) {', REGIONS)
        # a land of the sky's open sky: within the band, then the dark (no longer on and on)
        self.assertIn('ground[i] = under[i] = (out <= most && regions[a].land.void) || "none"; solid[i] = 1;', REGIONS)
        self.assertIn("if (out > most - PLAY_EDGE_SHUT) rim[i] = 1;", REGIONS, "the edge grown shut at its own end")
        self.assertIn("const strait = d - landReach <= PLAY_OPEN_MOST && gap / 2 < straitHalf", REGIONS)


BORDER = "\n".join([
    _part(REGIONS, "const PLAY_SPAN = ", "\n"),
    _part(REGIONS, "function playRectDistance("),
    _part(REGIONS, "const PLAY_LAND_SEAM = ", "\n"),
    _part(REGIONS, "function playLandSeam("),
    _part(REGIONS, "function playWhose("),
    "const grass = { land: { ground: ['grass', 'grass2'] } }, woods = { land: { ground: ['grass2', 'grass'] } };",
    "const cloud = { land: { ground: ['cloud', 'cloud2'] } };",
    # two made-up lands side by side, a gap of 14 between them (x 0-89 and 104-193)
    "const index = { regions: [{ rect: [0, 0, 90, 90] }, { rect: [104, 0, 194, 90] }] };",
])


@unittest.skipUnless(shutil.which("node"), "node is needed")
class ABorderOneLandATileTests(unittest.TestCase):
    """2026-11-24, "这个地块交界处的混乱要改掉": single tiles of the other land scattered ten tiles deep each side, the
    other land's light half over the ground, its lamps across the border."""

    def test_each_tile_the_land_its_winding_point_is_nearest_never_a_chance_tile_by_tile(self) -> None:
        self.assertIn("      const mine = a;\n", REGIONS)
        self.assertNotIn("playHash(x, y, 7) < toB", REGIONS)

    def test_their_light_mixes_only_a_tile_or_two_either_side(self) -> None:
        out = _node(BORDER + """
const at = (x) => playWhose(index, x, 40).toB;
console.log(JSON.stringify({ border: at(96.5), one: at(95.5), three: at(93.5), deep: at(85) }));""")
        self.assertAlmostEqual(out["border"], 0.5, places=2)
        self.assertGreater(out["one"], 0)
        self.assertEqual(out["three"], 0, "three tiles in, its own light only")
        self.assertEqual(out["deep"], 0)

    def test_a_seam_where_their_grounds_differ_none_where_they_are_alike(self) -> None:
        out = _node(BORDER + """
console.log(JSON.stringify({ skyGrass: playLandSeam(grass, cloud), alike: playLandSeam(grass, woods),
  self: playLandSeam(grass, grass), pieces: PLAY_LAND_SEAM }));""")
        self.assertTrue(out["skyGrass"])
        self.assertFalse(out["alike"], "grass and grass: no stones between")
        self.assertFalse(out["self"])
        self.assertEqual(out["pieces"], ["cobble", "cobble2"], "stones, opaque, walked over")

    def test_the_seam_laid_on_one_side_only_and_what_stands_by_a_road_its_own_lands(self) -> None:
        self.assertIn("if (owner[j] < owner[i] && plain[j] && playLandSeam(regions[owner[i]], regions[owner[j]])) {", REGIONS)
        self.assertIn("if (none[i] || solid[i] || sea[i] || shore[i] || rim[i] || !land.ground.includes(ground[i])) plain[i] = 0;",
                      REGIONS)
        self.assertIn("const here = regions[owner[j]] || region, hereNight = here.night || {};", REGIONS)
        self.assertIn("place(playLightOf(here), sx, sy, here); break; }", REGIONS)


NIGHT = "\n".join([
    _part(SKY, "const PLAY_NIGHT_CELL_PX = ", "\n"),
    _part(SKY, "const PLAY_NIGHT_BEYOND_RGB = ", "\n"),
    _part(SKY, "function playNightBeyond("),
    _part(SKY, "function playNightLaidMark("),
    _part(SKY, "function playNightFill("),
    _part(SKY, "function playHexRgb("),
    "const PLAY_TILE = 16, PLAY_CHUNK = 32;",
    # two lands - the sky's (a purple night) left of x 0, the city's right of it; the plain dark below y 16
    "const playWhoseWinding = (map, x, y) => ({ a: x < 0 ? 0 : 1 });",
    "const playNightLook = (region) => ({ sky: region.sky });",
    "const ground = (x, y) => (y >= 16 ? 'none' : 'cloud');",
    "const playCellIfLaid = (map, x, y) => map.laid.has(`${Math.floor(x / 32)},${Math.floor(y / 32)}`)"
    " ? [{ ground: { [0]: ground(x, y) } }, 0] : null;",
    "let image = null;",
    "const document = { createElement: () => ({ width: 0, height: 0, getContext: () => ({",
    "  createImageData: (w, h) => ({ width: w, height: h, data: new Uint8ClampedArray(w * h * 4) }),",
    "  putImageData: (im) => { image = im; } }) }) };",
    "const playSky = {};",
    "const play = { scale: 1, camera: { x: -16 * 16, y: 0 }, map: { laid: new Map(), regions: [{ sky: '#141a34' }, { sky: '#0e1424' }] } };",
    "const fakeCanvas = { width: 32 * 16, height: 32 * 16 };",
    "const c = { drawImage() {} };",
    "const colour = (k, r) => { const i = (r * image.width + k) * 4; return [image.data[i], image.data[i + 1], image.data[i + 2]]; };",
])


@unittest.skipUnless(shutil.which("node"), "node is needed")
class ThePlainDarkOneDarkTests(unittest.TestCase):
    def test_laid_the_dark_past_the_lands_is_one_colour_the_lands_keep_theirs(self) -> None:
        out = _node(NIGHT + """
for (const key of ['-1,0', '0,0', '-1,1', '0,1']) play.map.laid.set(key, {});
playNightFill(c, fakeCanvas, [0.66, 0.66]);
console.log(JSON.stringify({ skyLand: colour(4, 4), cityLand: colour(24, 4), skyDark: colour(4, 24), cityDark: colour(24, 24),
  alpha: image.data[3] }));""")
        self.assertEqual(out["skyLand"], [0x14, 0x1A, 0x34], "the sky land its own purple night")
        self.assertEqual(out["cityLand"], [0x0E, 0x14, 0x24])
        self.assertEqual(out["skyDark"], [6, 7, 10], "past it, the dark's own")
        self.assertEqual(out["skyDark"], out["cityDark"], "the same dark past every land - no purple half")
        self.assertEqual(out["alpha"], round(0.66 * 255))

    def test_not_all_laid_every_land_its_own_as_before_never_a_patch(self) -> None:
        out = _node(NIGHT + """
play.map.laid.set('-1,0', {}); play.map.laid.set('0,0', {});           // the lower blocks not laid yet
playNightFill(c, fakeCanvas, [0.66, 0.66]);
const was = playSky.nightSmall.key;
console.log(JSON.stringify({ skyDark: colour(4, 24), cityDark: colour(24, 24), mark: was.split(',').pop() }));""")
        self.assertEqual(out["skyDark"], [0x14, 0x1A, 0x34])
        self.assertEqual(out["cityDark"], [0x0E, 0x14, 0x24])
        self.assertIn("0", out["mark"], "made again once the rest is laid")


if __name__ == "__main__":
    unittest.main()
