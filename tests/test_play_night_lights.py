"""Each land's night its own (the user, 2026-11-21: "不同区块的颜色是不一样的，也可以有不同的special effect"; "你给每个主题都
设计一下"; "天空之城要圣洁一点 ... 中国城是那种老式的灯笼颜色"; "大件的灯光每个可以不一样 ... 大件是可以有灯光，也可以没有";
"交通工具也可以有灯光"; "灯塔，海上浮标这种东西"; "每种区域/地形都有自己独特的点缀灯（至少一种，可以多种）"; "注意所有agent设计的
东西都会被保存复用"). Everything here is made up."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401

from personalized_agent.agent import playmuse as muse
from personalized_agent.agent import playpieces as pieces
from personalized_agent.agent import playworld as pw

WEB = support.ROOT / "personalized_agent" / "api" / "web"
SKY = (WEB / "play-sky.js").read_text(encoding="utf-8")
CONFIG = SimpleNamespace(get=lambda key, default=None: default)


def _keys_of(name: str) -> set:
    start = SKY.index(f"const {name} = {{")
    body = SKY[start:SKY.index("\n};\n", start)]
    # each entry at a line's start, or (several on a line, as PLAY_BEACONS_OF) after a "]," - never a field inside one
    return set(re.findall(r"^\s*([a-z_]+): ", body, re.M)) | set(re.findall(r"\],\s*([a-z_]+): \[", body))


class EveryThemeHasItsNightTests(unittest.TestCase):

    def test_every_theme_its_lights_and_at_least_one_beacon_of_its_own(self) -> None:
        start = SKY.index("const PLAY_SKY_CHANCES = {")
        themes = set(re.findall(r"([a-z_]+): \[", SKY[start:SKY.index("};", start)]))
        self.assertGreater(len(themes), 25)
        looks, beacons_of, beacons = _keys_of("PLAY_NIGHT_LOOKS"), _keys_of("PLAY_BEACONS_OF"), _keys_of("PLAY_BEACONS")
        self.assertEqual(themes - looks, set(), "every theme its own lights")
        self.assertEqual(themes - beacons_of, set(), "every theme its own beacons")
        start = SKY.index("const PLAY_BEACONS_OF = {")
        for theme, kinds in re.findall(r"([a-z_]+): \[([^\]]*)\]", SKY[start:SKY.index("};", start)]):
            named = re.findall(r'"([a-z_]+)"', kinds)
            self.assertTrue(named, theme)
            self.assertEqual(set(named) - beacons, set(), theme)

    def test_the_names_the_art_director_is_given_are_the_pages(self) -> None:
        self.assertEqual(set(muse.NIGHT_BEACONS), _keys_of("PLAY_BEACONS"))
        start = SKY.index("const PLAY_NIGHT_EFFECTS = new Set([")
        page = set(re.findall(r'"([a-z]+)"', SKY[start:SKY.index("]);", start)]))
        self.assertEqual(set(pieces.NIGHT_EFFECTS), page)

    def test_the_sky_city_holy_old_china_its_lanterns_an_eternal_night_eerie(self) -> None:
        self.assertIn('skycity: { colours: ["#fff3c0", "#ffffff", "#ffe08a"], effect: "holy"', SKY)
        self.assertIn('chinese: { colours: ["#e8402a", "#ffb03a", "#ffd56b"], effect: "sway"', SKY)
        self.assertIn('PLAY_ETERNAL_NIGHT_LOOK = { colours: ["#8dffb0", "#a46bff", "#5ad7ff"], effect: "wisp"', SKY)

    def test_what_the_art_director_said_comes_first_the_themes_own_beacon_always(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not here")

        def part(start_text: str, end_text: str = "\n}\n") -> str:
            start = SKY.index(start_text)
            return SKY[start:SKY.index(end_text, start) + len(end_text)]
        script = "\n".join([
            part("const PLAY_NIGHT_LOOKS = {", "\n};\n"), part("const PLAY_ETERNAL_NIGHT_LOOK"[:-1], ";\n"),
            part("function playNightLook("), part("const PLAY_BEACONS_OF = {", "\n};\n"),
            part("const PLAY_BEACONS = {", "\n};\n"), part("function playBeaconKinds("),
            """
const out = {
  eerie: playNightLook({ biome: "city", weather: "eternal_night" }),
  said: playNightLook({ biome: "city", weather: "eternal_night", night: { colours: ["#123456"], effect: "pulse", sky: "#010203" } }),
  plain: playNightLook({ biome: "chinese" }),
  kinds: playBeaconKinds({ biome: "seaside", night: { beacons: ["sky_lantern", "not_a_thing"] } }),
  none: playBeaconKinds({ biome: "snow" }),
};
console.log(JSON.stringify(out));
"""])
        done = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        said = json.loads(done.stdout)
        self.assertEqual(said["eerie"]["effect"], "wisp", "an eternal night eerie where nothing was said")
        self.assertEqual(said["said"], {"colours": ["#123456"], "effect": "pulse", "sky": "#010203"})
        self.assertEqual(said["plain"]["effect"], "sway")
        self.assertEqual(said["kinds"], ["lighthouse", "sky_lantern", "buoy"], "the theme's own first, then the chosen")
        self.assertEqual(said["none"], ["aurora", "ice_lantern"])


class LightsHaveTheirHoursTests(unittest.TestCase):
    """2026-11-21: "你那些灯，不要入夜了一直都开着，每个地方开的时间是不同的（比如有些商店会早关）。这个你要作为设计的一部分"."""

    def test_each_place_on_and_off_at_its_own_hours_as_designed_else_its_kinds(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not here")

        def part(start_text: str, end_text: str = "\n}\n") -> str:
            start = SKY.index(start_text)
            return SKY[start:SKY.index(end_text, start) + len(end_text)]
        script = "\n".join([
            "function playHash(a, b, c) { return 0.5; }",                  # no lamp apart from the next, here
            part("function playGameTime("), "const PLAY_GAME_MINUTE_MS = 1000;",
            part("const PLAY_LIGHT_HOURS = {", "\n};\n"), "const PLAY_LIGHT_APART_H = 0.35;",
            part("function playLitNow("), part("function playHoursOf("),
            """
const land = { night: { hours: { cafe: [18, 20], streets: [19, 5] } } };
const at = (h) => ({
  cafe: playLitNow(playHoursOf(land, "cafe"), 0, h), office: playLitNow(playHoursOf(land, "office"), 0, h),
  station: playLitNow(playHoursOf(land, "station"), 0, h), streets: playLitNow(playHoursOf(land, "streets"), 0, h),
  home: playLitNow(playHoursOf({}, "home"), 0, h) });
console.log(JSON.stringify({ six: at(18.5), nine: at(21), three: at(3), noon: at(12) }));
"""])
        done = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        said = json.loads(done.stdout)
        self.assertEqual(said["six"], {"cafe": True, "office": True, "station": True, "streets": False, "home": True})
        self.assertEqual(said["nine"], {"cafe": False, "office": False, "station": True, "streets": True, "home": True},
                         "the cafe closed at eight as designed; the office by its kind")
        self.assertEqual(said["three"], {"cafe": False, "office": False, "station": True, "streets": True, "home": False},
                         "past midnight: the streets still lit, the homes dark")
        self.assertEqual(said["noon"]["station"], True)
        self.assertFalse(said["noon"]["streets"])

    def test_a_land_of_eternal_night_keeps_its_own_clock(self) -> None:
        """2026-11-21: "永夜区自己算"."""
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not here")

        def part(start_text: str, end_text: str = "\n}\n") -> str:
            start = SKY.index(start_text)
            return SKY[start:SKY.index(end_text, start) + len(end_text)]
        script = "\n".join([
            "function playHash(a, b, c) { return 0.5; }", part("function playGameTime("), "const PLAY_GAME_MINUTE_MS = 1000;",
            part("const PLAY_LIGHT_HOURS = {", "\n};\n"), "const PLAY_LIGHT_APART_H = 0.35;",
            part("function playLitNow("), part("function playHoursOf("), "const PLAY_ENDLESS_FROM = 17, PLAY_ENDLESS_SPAN = 14;",
            part("function playEndlessNight("), part("function playLightHour("),
            """
const endless = { weather: "eternal_night" }, plain = { weather: "changing" };
const lit = (land, kind, h) => playLitNow(playHoursOf(land, kind), 0, playLightHour(land, h));
const out = {};
for (const h of [0, 6, 12, 18, 23]) out[h] = { streets: lit(endless, "streets", h), home: lit(endless, "home", h), office: lit(endless, "office", h),
  plainStreets: lit(plain, "streets", h) };
out.hours = [0, 12, 23.9].map((h) => playLightHour(endless, h));
console.log(JSON.stringify(out));
"""])
        done = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        said = json.loads(done.stdout)
        self.assertTrue(all(said[h]["streets"] for h in ("0", "6", "12", "18", "23")), "its streets lit always")
        self.assertFalse(said["12"]["plainStreets"], "a land of day dark at noon")
        self.assertEqual(said["hours"][0], 17, "its lights' hour starts at five in the evening")
        self.assertEqual(said["hours"][1], 0, "half the game's day: midnight there")
        self.assertTrue(said["0"]["office"] and not said["12"]["office"], "its offices close early in its night")
        self.assertTrue(said["6"]["home"] and not said["18"]["home"], "its homes lit in its evening, dark later on")

    def test_the_hours_designed_kept(self) -> None:
        self.assertEqual(muse.hours_of({"streets": [17.5, 6], "cafe": [17, 30], "Not A Kind": [1, 2], "bar": ["x", 3]}),
                         {"streets": [17.5, 6.0], "cafe": [17.0, 24.0]})
        said = muse.read_aesthetics({"night": [{"land": "r1", "hours": {"cafe": [17, 21]}}]}, [{"id": "r1"}], [])
        self.assertEqual(said["night"]["r1"]["hours"], {"cafe": [17.0, 21.0]})
        self.assertIn('"hours": WHEN ITS LIGHTS ARE ON', muse.aesthetics_system())
        self.assertEqual(pieces.night_of({"night": {"colours": ["#ffffff"], "aura": True, "hours": [18, 21]}}, 3, 2)["night"]["hours"],
                         [18.0, 21.0])
        self.assertIn('"hours": [on, off]', pieces.piece_night_note())


class AVehiclesLampOnItTests(unittest.TestCase):
    """2026-11-21: "你现在铁轨上这个一个光点是什么情况" - a train's lamp (and its sound) where a single vehicle would be."""

    def test_a_trains_lamp_and_sound_at_its_leading_car(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not here")
        act = (WEB / "play-act.js").read_text(encoding="utf-8")

        def part(text, name):
            start = text.index(f"function {name}(")
            return text[start:text.index("\n}\n", start) + 3]
        script = "\n".join([
            "const PLAY_CARS = 4, PLAY_CAR_GAP = 2.05;",
            "function playLinePoint(line, u) { return [u, 0]; }",
            "function playLineAt(line, d) { return [999, 999, 0]; }",
            part(act, "playTrainCars"), part(act, "playVehicleWhere"), part(act, "playLineHeading"),
            """
const there = { kind: "train", length: 40, loop: false };
const back = { kind: "train", length: 40, loop: false };
const bus = { kind: "road", length: 40 };
console.log(JSON.stringify({ there: playVehicleWhere(there, 5), back: playVehicleWhere(back, 40), bus: playVehicleWhere(bus, 5),
  cars: playTrainCars(there, 5).map((c) => c.u) }));
"""])
        done = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        said = json.loads(done.stdout)
        self.assertEqual(said["there"][0], max(said["cars"]), "going out: its front car is the farthest along")
        self.assertEqual(said["bus"][0], 999, "a single vehicle where it is drawn")
        self.assertNotEqual(said["back"][0], 999)
        self.assertEqual(len(said["there"]), 3, "and which way it heads - its headlights point there")
        self.assertIn('one.vehicle === "train" ? { length: 13', SKY, "a train's beam the long one")
        self.assertIn("if (flying(one)) continue;", SKY, "a plane casts no light on the ground")
        self.assertIn("const across = one.heading + Math.PI / 2, span = size * 1.25, wy0 = py - size * 2.2;", SKY,
                      "its red lights at its wingtips, up where it is drawn")
        self.assertIn("playVehicleWhere(line, nowS", SKY)
        self.assertIn("playVehicleWhere(line, (nowMs", (WEB / "play-sound.js").read_text(encoding="utf-8"))


class EachLandsEdgeInItsThemesWaysTests(unittest.TestCase):
    """2026-11-21: "天空之城这块地，这个地的边缘变成白云状的块"; "硬边可以有好几种，让模型交错着选"; "每个主题有自己的代码边，好几种，
    agent可以挑着设计"."""

    PAGE = (WEB / "play.js").read_text(encoding="utf-8")

    def _rims_of_page(self):
        start = self.PAGE.index("const PLAY_RIMS_OF = {")
        body = self.PAGE[start:self.PAGE.index("\n};\n", start)]
        return {k: re.findall(r'"([a-z_]+)"', v) for k, v in re.findall(r"([a-z_]+): \[([^\]]*)\]", body)}

    def test_every_theme_several_ways_each_drawn_and_the_art_director_given_the_same(self) -> None:
        start = SKY.index("const PLAY_SKY_CHANCES = {")
        themes = set(re.findall(r"([a-z_]+): \[", SKY[start:SKY.index("};", start)]))
        page = self._rims_of_page()
        self.assertEqual(themes - set(page), set(), "every theme its own edges")
        self.assertTrue(all(len(ways) >= 2 for ways in page.values()))
        self.assertEqual({k: tuple(v) for k, v in page.items()}, muse.RIMS_OF)
        start = self.PAGE.index("const PLAY_RIM_LOOKS = {")
        drawn = set(re.findall(r"^  ([a-z_]+): \{", self.PAGE[start:self.PAGE.index("\n};\n", start)], re.M))
        self.assertEqual({w for ways in page.values() for w in ways} - drawn - {"plain"}, set(), "every way drawn")

    def test_alternating_along_it_as_chosen_drawn_inside_each_tile(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not here")

        def part(start_text, end_text="\n}\n"):
            start = self.PAGE.index(start_text)
            return self.PAGE[start:self.PAGE.index(end_text, start) + len(end_text)]
        script = "\n".join([
            "const PLAY_LAY_MARGIN = 4, PLAY_CHUNK = 8;",
            "function playHash(a, b, c) { return Math.abs((a * 73856093) ^ (b * 19349663) ^ (c * 83492791)) % 1000 / 1000; }",
            "function playNoise(x, y, salt, step) { return Math.floor(y / 4) % 2 ? 0.75 : 0.25; }",   # stretches of 4 rows
            part("const PLAY_RIMS_OF = {", "\n};\n"), part("const PLAY_RIM_LOOKS = {", "\n};\n"),
            "const PLAY_RIM_FAR = 2, PLAY_RIM_STRETCH = 9;",
            part("function playPixelDisc("), part("function playRimsOf("), part("function playRimMark("), part("function playLandRims("),
            """
const W = 16, none = [], ground = [], owner = [];
for (let y = 0; y < W; y += 1) for (let x = 0; x < W; x += 1) { const out = x >= 8; none.push(out ? 1 : 0); ground.push(out ? "voidSky" : "cloud"); owner.push(0); }
const play = { map: { regions: [{ biome: "snow", rims: ["snowdrift", "plain"] }] } };
const marks = [];
const context = { fillStyle: "", fillRect(x, y, w, h) { marks.push([x, y, w, h]); } };
playLandRims(context, { W, ground, none, owner }, 0, 0);
const rows = new Set(marks.map(([x, y]) => Math.floor(y / 16)));
const inside = marks.every(([x, y, w, h]) => x >= 0 && y >= 0 && x + w <= 128 && y + h <= 128);
const least = Math.min(...marks.map(([x]) => x));
const plainLand = []; const none2 = none.map(() => 0);
playLandRims({ fillStyle: "", fillRect() { plainLand.push(1); } }, { W, ground, none: none2, owner }, 0, 0);
console.log(JSON.stringify({ n: marks.length, rows: [...rows].sort((a, b) => a - b), inside, least, plainLand: plainLand.length,
  chosen: playRimsOf(play.map.regions[0]), unchosen: playRimsOf({ biome: "chinese" }), stray: playRimsOf({ biome: "chinese", rims: ["neon"] }) }));
"""])
        done = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        said = json.loads(done.stdout)
        self.assertGreater(said["n"], 0)
        self.assertTrue(said["inside"], "within the block, so blocks meet without a seam")
        self.assertGreaterEqual(said["least"], 3 * 16, "the land's last row and past it - not deep in the land")
        # rows 0-3 (noise 0.25: the first way, snowdrift) drawn; rows 4-7 (0.75: plain) left as they fall
        self.assertTrue(set(said["rows"]) <= {0, 1, 2, 3}, said["rows"])
        self.assertEqual(said["plainLand"], 0, "no edge, nothing drawn")
        self.assertEqual(said["chosen"], ["snowdrift", "plain"])
        self.assertEqual(said["unchosen"], ["mountain_mist", "bamboo"], "its theme's first two when none chosen")
        self.assertEqual(said["stray"], ["mountain_mist", "bamboo"], "another theme's way not taken")
        self.assertIn("playLandRims, playRimMark, playRimsOf, playPixelDisc,", self.PAGE, "in the drawing's print")

    def test_a_sky_lands_clouds_heaped_over_its_edge_not_in_its_tiles(self) -> None:
        """2026-11-21: "云朵实际占用的格子要超过1格，能够部分覆盖那个里面的黑色（但是碰撞体积只有一格，人走上去像在云下走）"."""
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not here")

        def part(start_text, end_text="\n}\n"):
            start = self.PAGE.index(start_text)
            return self.PAGE[start:self.PAGE.index(end_text, start) + len(end_text)]
        script = "\n".join([
            "const PLAY_LAY_MARGIN = 4, PLAY_CHUNK = 8, PLAY_RIM_STRETCH = 9;",
            "function playHash(a, b, c) { return 0.3; }", "function playNoise() { return 0.2; }",
            part("const PLAY_RIMS_OF = {", "\n};\n"), part("function playRimsOf("), part("function playCloudClumps("),
            part("const PLAY_CUMULUS", ";\n"), part("function playCloudPicture("),
            """
const W = 16, none = [], ground = [], owner = [];
for (let y = 0; y < W; y += 1) for (let x = 0; x < W; x += 1) { const out = x >= 8; none.push(out ? 1 : 0); ground.push(out ? "voidSky" : "cloud"); owner.push(0); }
const play = { map: { regions: [{ biome: "skycity" }] } };
const clumps = playCloudClumps({ W, ground, none, owner, cx: 0, cy: 0 });
const fake = { fillStyle: "", fillRect() {} };
const document = { createElement: () => ({ getContext: () => fake }) };
const picture = playCloudPicture(clumps[0].seed, clumps[0].size);
console.log(JSON.stringify({ n: clumps.length, xs: [...new Set(clumps.map((one) => one.x))], w: picture.w, h: picture.h }));
"""])
        done = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        said = json.loads(done.stdout)
        self.assertEqual(said["n"], 8, "a clump on each sky tile beside the land, in the block's own 8 rows")
        self.assertEqual(len(said["xs"]), 1)
        self.assertLess(said["xs"][0], 4.5, "its middle pulled over the land's edge (the sky tile at 4 + a half)")
        self.assertGreater(said["w"], 32, "more than a tile across")
        self.assertIn("{ name: \"clouds over\", h: 4.5, draw: (v) => playCloudsOverDraw(v.size, v.c0, v.c1, v.r0, v.r1, v.far) }", self.PAGE, "drawn over the walker")
        self.assertIn('clouds: { how: "over", out: 1 },', self.PAGE, "nothing in the ground's tiles; what stops a step as it was")

    def test_a_sky_land_white_to_its_edge_and_its_clouds_seen_from_far(self) -> None:
        """2026-11-21: "天空之城的地要不不要有黑的吧，都改成白色边缘（比如白色雕塑扶手之类）"; "你现在的白云为什么俯视图看不出来"."""
        regions = (WEB / "play-regions.js").read_text(encoding="utf-8")
        self.assertIn('if (region.land && region.land.void === "voidSky") return PLAY_SKY_EDGE;', regions)
        self.assertNotIn("Rock", regions[regions.index("const PLAY_SKY_EDGE"):regions.index("function playEdgeOf(")], "no grey rock")
        self.assertEqual(self._rims_of_page()["skycity"], ["clouds", "balustrade", "cloud_wisps"], "no bare edge in the sky")
        self.assertIn('balustrade: { how: "balustrade",', self.PAGE)
        self.assertIn("playCloudsOverDraw(v.size, v.c0, v.c1, v.r0, v.r1, v.far) }", self.PAGE, "drawn far out too")
        self.assertIn("kept.set(key, { sig, url, clouds, cv: PLAY_MINI_CLOUDS_V });", self.PAGE,
                      "kept with the map's picture of each block")
        # 2026-11-22: "天空之城的云朵在view很广的时候，是看不到的" - read while the block is laid for its picture.
        self.assertIn("small.clouds = playCloudClumps(block);\n  if (!hadBlock) play.map.laid.delete(key);",
                      self.PAGE.replace("\r\n", "\n"))
        self.assertIn("was.cv === PLAY_MINI_CLOUDS_V", self.PAGE, "a picture kept with no clouds made again")
        self.assertIn("const PLAY_CHUNK_KEPT_VERSION = 2,", self.PAGE, "kept pictures with the grey edge drawn anew")
        self.assertIn('if (sky) { light[k + 3] = 250; light[k + 4] = 252; light[k + 5] = 255; }', regions,
                      "whitened toward its edge, not darkened (\"这个黑色的边这里，变成白的\")")

    def test_the_balustrade_big_white_and_inside_its_tile(self) -> None:
        """2026-11-21: "栏杆不够大，不够白"; then "栏杆细一点，精美一点"."""
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not here")

        def part(start_text, end_text="\n}\n"):
            start = self.PAGE.index(start_text)
            return self.PAGE[start:self.PAGE.index(end_text, start) + len(end_text)]
        script = "\n".join([
            "function playHash(a, b, c) { return 0.1; }",                       # a post on every tile here
            part("function playPixelDisc("), part("function playRimMark("),
            """
const look = { how: "balustrade", colour: "#f7f9fc", light: "#ffffff", shade: "#dde4ee", line: "#bcc6d4" };
let outside = 0, white = 0, rows = new Set();
const ctx = { fillStyle: "", fillRect(x, y, w, h) {
  if (x < 0 || y < 0 || x + w > 16 || y + h > 16) outside += 1;
  if (this.fillStyle === "#ffffff" || this.fillStyle === "#f7f9fc") { white += w * h; for (let r = y; r < y + h; r += 1) rows.add(r); } } };
for (const side of [[0, 1], [0, -1], [1, 0], [-1, 0]]) playRimMark(ctx, look, 0, 0, 3, 3, 1, side, false);
console.log(JSON.stringify({ outside, white, rows: rows.size }));
"""])
        done = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        said = json.loads(done.stdout)
        self.assertEqual(said["outside"], 0, "every stroke inside its tile: blocks meet without a seam")
        self.assertGreater(said["white"], 4 * 40, "white")
        self.assertLessEqual(said["rows"], 16)
        self.assertIn('balustrade: { how: "balustrade", colour: "#f7f9fc", light: "#ffffff",', self.PAGE)
        self.assertIn("const vase = [1, 2, 2, 1, 1];", self.PAGE, "slender, vase-shaped balusters")
        self.assertIn('gold: "#e2b84a", goldLight: "#fff0b0", goldShade: "#a07a24"', self.PAGE, "gold caps, Roman (\"可以加金色柱头\")")

    def test_the_art_director_chooses_of_its_lands_own(self) -> None:
        said = muse.read_aesthetics({"rims": [{"land": "r7", "rims": ["clouds", "balustrade", "neon", "clouds"]},
                                              {"land": "r1", "rims": ["clouds"]}]},
                                    [{"id": "r7", "biome": "skycity"}, {"id": "r1", "biome": "meadow"}], [])
        self.assertEqual(said["rims"], {"r7": ["clouds", "balustrade"]})
        self.assertIn('4. ITS EDGE ("rims")', muse.aesthetics_system())


class EachRegionsWeatherTests(unittest.TestCase):
    """2026-11-21: "你不同区块的天气可以是不一样的"; "应该是上面那里发光，你弄到下面了"."""

    def test_each_lands_wash_and_what_falls_over_it_only(self) -> None:
        self.assertIn("} else playWeatherFill(ctx, canvas, weathers);", SKY)
        self.assertIn("kind = weathers[playWhoseWinding(play.map, wx, wy).a] || \"\";", SKY, "rain and snow where they fall")
        self.assertIn("const PLAY_WEATHER_WASH = { cloudy:", SKY)

    def test_severe_weather_each_lands_own(self) -> None:
        """2026-11-21: "你的天气要包括暴雨，闪电，龙卷风，大风，沙尘暴之类"."""
        for kind in ("storm", "tornado", "sandstorm", "wind"):
            self.assertIn(f"  {kind}: {{ from: [", SKY)
            self.assertIn(f"{kind}: [", SKY[SKY.index("const PLAY_WEATHER_WASH"):SKY.index("function playWeatherFill(")])
        self.assertIn("function playSevereDraw(ctx, canvas, weathers, weather) {", SKY)
        self.assertIn("playSoundThunder", SKY)
        self.assertIn("function playSoundThunder() {", (WEB / "play-sound.js").read_text(encoding="utf-8"))
        from personalized_agent.agent import playregions
        self.assertTrue({"stormy", "windy", "dusty"} <= set(playregions.WEATHERS), "the agent may fix them too")
        zh = (WEB / "lang" / "zh.json").read_text(encoding="utf-8")
        for words in ("Thunderstorm", "Gale", "Sandstorm", "Tornado"):
            self.assertIn(f'"{words}":', zh)

    def test_the_view_moved_by_the_pointer_at_its_edge(self) -> None:
        page = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn('play.canvas.addEventListener("mousemove", (event) => {', page)
        self.assertIn("const panning = new Set([...(play.pan || []), ...(play.edgePan || [])]);", page)

    def test_a_tall_lamp_lit_from_its_head(self) -> None:
        self.assertIn("const up = one.tall ? Math.max(0, (Number(one.spec && one.spec[4]) || 1) - 1) : 0;", SKY)
        self.assertIn("one.y + (up ? 0.25 - up : 0.3)", SKY)


class DesignedAndKeptTests(unittest.TestCase):

    def test_a_lands_night_read_with_its_effect_colours_sky_and_beacons(self) -> None:
        said = muse.read_aesthetics({"night": [{"land": "r1", "colour": "#88ff88", "colours": ["#88ff88", "#9a5cff", "no"],
                                                "effect": "wisp", "sky": "#0c1a14", "beacons": ["lighthouse", "castle", "buoy"]},
                                               {"land": "r2", "effect": "dancing"}]},
                                    [{"id": "r1"}, {"id": "r2"}], [])["night"]
        self.assertEqual(said["r1"]["colours"], ["#88ff88", "#9a5cff"])
        self.assertEqual((said["r1"]["effect"], said["r1"]["sky"]), ("wisp", "#0c1a14"))
        self.assertEqual(said["r1"]["beacons"], ["lighthouse", "buoy"])
        self.assertEqual((said["r2"]["effect"], said["r2"]["beacons"]), ("", []), "nothing made up")
        system = muse.aesthetics_system()
        self.assertIn("EACH LAND'S NIGHT ITS OWN", system)
        self.assertIn("will_o_wisp", system)

    def test_a_great_pieces_light_its_own_or_none(self) -> None:
        svg = ('<svg xmlns="http://www.w3.org/2000/svg"><rect x="0" y="0" width="10" height="10" fill="#fff"/>'
               '<rect x="2" y="2" width="4" height="4" fill="#000"/><circle cx="5" cy="5" r="2" fill="#f00"/></svg>')
        lit = pieces.read_svg({"svg": svg, "name": "a lantern tower", "night": {
            "colours": ["#e8402a", "nope"], "effect": "sway", "lights": [[1, 13], [99, -4], "x"], "aura": False}}, 3, 2)
        self.assertEqual(lit["night"], {"colours": ["#e8402a"], "effect": "sway", "lights": [[1.0, 13.0], [3.0, 0.0]],
                                        "aura": False})
        dark = pieces.read_svg({"svg": svg, "name": "a stone wall"}, 3, 2)
        self.assertNotIn("night", dark, "a piece may give no light")
        self.assertEqual(pieces.night_of({"night": {"colours": ["#ffffff"], "effect": "glitter", "aura": True}}, 3, 2),
                         {"night": {"colours": ["#ffffff"], "effect": "steady", "lights": [], "aura": True}})
        self.assertIn("ITS OWN LIGHT AT NIGHT, IF IT HAS ANY", pieces.piece_svg_system(3, 2))
        self.assertIn("ITS OWN LIGHT AT NIGHT, IF IT HAS ANY", pieces.piece_system("composite"))

    def test_the_looks_designed_stay_and_only_a_new_land_is_asked_for(self) -> None:
        # 2026-11-22 ("我觉得可以"): roads, joins and nights designed only for the new land and its joins - what is
        # there stays as it is (it was: each new land, or a new version of the asking, had every night asked again).
        class ByTask:
            def __init__(self):
                self.asked = []
                self.sent = []

            def invoke(self, request, role=""):
                self.asked.append(request.task)
                self.sent.append(json.loads(request.messages[0]["content"]))
                # (what was there said again too - a join, a road's look, a night and an edge of a land there before)
                night = {"light": "lamp", "colour": "#ff0000", "effect": "sway", "colours": ["#e8402a"], "sky": "#1c0a12",
                         "beacons": ["river_lantern"]}
                return SimpleNamespace(text=json.dumps({
                    "joins": [{"from": "r1", "to": "r2", "how": "cliff", "width": 6, "why": "new"},
                              {"from": "r1", "to": "r3", "how": "cliff", "width": 2, "why": "new"}],
                    "roads": [{"material": "dirt", "edge": "hedge", "things": ["bench"], "every": 4}],
                    "night": [{"land": "r1", **night}, {"land": "r3", **night}],
                    "rims": [{"land": "r1", "rims": ["mountain_mist", "plain"]}, {"land": "r3", "rims": ["mountain_mist", "plain"]}]}))
        with tempfile.TemporaryDirectory() as folder:
            model = ByTask()
            keeper = pw.PlayWorld(Path(folder), model, CONFIG)
            world = keeper.world()
            world["regions"] = [{"id": "r1", "biome": "chinese", "scene": "old_china"},
                                {"id": "r2", "biome": "meadow", "scene": "meadow"}]
            world.setdefault("transport", {})["joins"] = [{"from": "r1", "to": "r2", "how": "one_shore", "width": 3}]
            world["road_looks"] = {"dirt": {"edge": "stones", "things": [], "every": 8}}
            lands = world["regions"]
            materials = sorted({"dirt", "paving"})
            world["looks_for"] = json.dumps([[r["id"], r.get("scene") or r.get("biome")] for r in lands] + materials + ["v1"])
            keeper.save(world)
            self.assertFalse(keeper._aesthetics("2026-11-21T10:00:00+00:00"), "the same lands: nothing asked again")
            self.assertEqual(model.asked, [])
            # A NEW LAND: only it asked for - its night, its edge, its joins to the lands there.
            world = keeper.world()
            world["regions"].append({"id": "r3", "biome": "chinese", "scene": "old_china"})
            keeper.save(world)
            self.assertTrue(keeper._aesthetics("2026-11-22T10:00:00+00:00"))
            self.assertEqual(len(model.asked), 1)
            sent = model.sent[0]
            self.assertEqual([one["id"] for one in sent["lands"]], ["r3"], "only the new land")
            self.assertTrue(sent["pairs"] and all("r3" in (p["from"], p["to"]) for p in sent["pairs"]), "only its joins")
            self.assertEqual(sent["road_materials"], [], "every kind of road asked before: none asked again")
            fresh = keeper.world()
            self.assertEqual(fresh["transport"]["joins"][0], {"from": "r1", "to": "r2", "how": "one_shore", "width": 3},
                             "the joins designed before kept")
            self.assertEqual([(j["from"], j["to"]) for j in fresh["transport"]["joins"][1:]], [("r1", "r3")])
            self.assertEqual(fresh["road_looks"]["dirt"], {"edge": "stones", "things": [], "every": 8})
            r1 = next(r for r in fresh["regions"] if r["id"] == "r1")
            self.assertNotIn("night", r1, "a land there before: its night as it was")
            self.assertNotIn("rims", r1)
            night = next(r for r in fresh["regions"] if r["id"] == "r3")["night"]
            self.assertEqual((night["effect"], night["sky"], night["beacons"]), ("sway", "#1c0a12", ["river_lantern"]))
            self.assertEqual(next(r for r in fresh["regions"] if r["id"] == "r3")["rims"], ["mountain_mist", "plain"])
            self.assertFalse(keeper._aesthetics("2026-11-22T11:00:00+00:00"), "designed once, kept, not asked again")
            self.assertEqual(len(model.asked), 1)


if __name__ == "__main__":
    unittest.main()
