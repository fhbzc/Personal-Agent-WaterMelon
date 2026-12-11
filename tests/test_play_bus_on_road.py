"""A BUS ON ITS ROAD (the user, 2026-11-24: "没有在路上" - a red bus drawn beside its road, not on it): on a road two
tiles wide the bus's way ran down one tile's middle, and the bus, drawn lying across whatever way it went, stuck out
over the road's edge onto the grass. Now each straight run of its way is moved to the middle of its road, a bus going
up or down is drawn long that way, and a stop's sign stands beside the road. Every road here is made up."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
ACT = (WEB / "play-act.js").read_text(encoding="utf-8").replace("\r", "")


def _part(start: str, end: str = "\n}\n") -> str:
    i = ACT.index(start)
    return ACT[i:ACT.index(end, i) + len(end)]


def _node(script: str) -> dict:
    said = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    if said.returncode:
        raise AssertionError(said.stderr)
    return json.loads(said.stdout)


CODE = "\n".join([
    _part("const PLAY_ROAD_HALF = ", "\n"),
    *(_part(f"function {name}(") for name in ("playRoadRoute", "playSquareLeg", "playRoadCentred", "playRoadSide",
                                             "playRoadVehicleDraw", "playRoadVehicleUpright")),
    "const playActFree = (x, y) => true;",
    # a road: every tile of each box [x0, y0, x1, y1] (inclusive)
    "const road = (...boxes) => { const s = new Map();"
    " for (const [x0, y0, x1, y1] of boxes) for (let x = x0; x <= x1; x += 1) for (let y = y0; y <= y1; y += 1) s.set(`${x},${y}`, {});"
    " return s; };",
    "const way = (streets, a, b) => playRoadCentred(playSquareLeg(playRoadRoute(streets, a, b).map(([x, y]) => [x + 0.5, y + 0.5])), streets);",
    "const calls = [];",
    "const play = { ctx: { save() {}, restore() {}, beginPath() {}, arc() {}, fill() {},",
    "  translate(...a) { calls.push(['translate', ...a]); }, scale(...a) { calls.push(['scale', ...a]); },",
    "  fillRect(...a) { calls.push(['fillRect', ...a]); }, set fillStyle(v) { calls.push(['fill', v]); } } };",
])


@unittest.skipUnless(shutil.which("node"), "node is needed")
class TheBusOnItsRoadTests(unittest.TestCase):
    def test_on_a_road_two_tiles_wide_it_runs_down_the_middle(self) -> None:
        # A road up and down, tiles 3 and 4 across, rows 0 to 20 - the way from one end down the other lane.
        out = _node(CODE + """
const streets = road([3, 0, 4, 20]);
console.log(JSON.stringify({ pts: way(streets, [4, 1], [3, 18]) }));""")
        pts = out["pts"]
        self.assertTrue(all(abs(x - 4.0) < 1e-9 for x, _y in pts), pts)   # the line between its two tiles
        self.assertEqual(len(pts), 2, "the step from lane to lane comes to nothing and goes")

    def test_a_road_a_tile_wide_keeps_the_tiles_middle(self) -> None:
        out = _node(CODE + """
const streets = road([7, 0, 7, 12]);
console.log(JSON.stringify({ pts: way(streets, [7, 0], [7, 12]) }));""")
        self.assertEqual(out["pts"], [[7.5, 0.5], [7.5, 12.5]])

    def test_round_a_corner_each_run_in_its_roads_middle(self) -> None:
        # Down a road two wide (x 3-4), then right along one two wide (y 20-21) - its corner in both middles.
        out = _node(CODE + """
const streets = road([3, 0, 4, 21], [3, 20, 30, 21]);
console.log(JSON.stringify({ pts: way(streets, [3, 1], [28, 21]) }));""")
        pts = out["pts"]
        self.assertIn([4.0, 21.0], pts, pts)
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            self.assertTrue(ax == bx or ay == by, "square, never across the grass")
            if ax == bx:
                self.assertEqual(ax, 4.0)
            else:
                self.assertEqual(ay, 21.0)

    def test_a_crossing_does_not_pull_it_aside(self) -> None:
        # Down a road two wide (x 3-4) past a wide road across it (y 8-9, x 0 to 20).
        out = _node(CODE + """
const streets = road([3, 0, 4, 20], [0, 8, 20, 9]);
console.log(JSON.stringify({ pts: way(streets, [3, 0], [3, 20]) }));""")
        self.assertTrue(all(abs(x - 4.0) < 1e-9 for x, _y in out["pts"]), out["pts"])

    def test_going_up_or_down_it_is_drawn_long_that_way_centred(self) -> None:
        out = _node(CODE + """
const size = 20, body = (heading) => { calls.length = 0; playRoadVehicleDraw(100, 200, heading, size, 'bus');
  const at = calls.find((c) => c[0] === 'translate'), i = calls.findIndex((c) => c[0] === 'fill' && c[1] === '#d9482b');
  return { at: at.slice(1), rect: calls.slice(i + 1).find((c) => c[0] === 'fillRect').slice(1) }; };
console.log(JSON.stringify({ down: body(Math.PI / 2), up: body(-Math.PI / 2), right: body(0) }));""")
        size = 20
        for way_ in ("down", "up"):
            (tx, ty), (x, y, w, h) = out[way_]["at"], out[way_]["rect"]
            self.assertEqual((tx, ty), (100, 200), "its middle on the way, no lift")
            self.assertGreater(h, w, "long along the road")
            self.assertAlmostEqual(x + w / 2, 0, msg="centred across the road")
            self.assertAlmostEqual(y + h / 2, 0)
            self.assertLessEqual(w, size * 0.9, "narrower than a tile: on a road a tile wide it stays on it")
        (tx, ty), (x, y, w, h) = out["right"]["at"], out["right"]["rect"]
        self.assertGreater(w, h, "going along a road across: long across")
        self.assertLess(abs(ty - 200), size * 0.15, "its body on the road's middle, not lifted half a tile off it")

    def test_a_stops_sign_stands_beside_the_road(self) -> None:
        out = _node(CODE + """
const streets = road([3, 0, 4, 20]);
console.log(JSON.stringify({ right: playRoadSide(streets, 4, 10), left: playRoadSide(streets, 3, 10) }));""")
        self.assertEqual(out["right"], [5, 10])
        self.assertEqual(out["left"], [2, 10])

    def test_the_lines_use_them(self) -> None:
        self.assertIn("if (onRoad) pts.splice(0, pts.length, ...playRoadCentred(pts, streets));", ACT)
        self.assertIn("side: playRoadSide(streets, at[0], at[1])", ACT)
        self.assertIn("const [tx, ty] = one.side || [one.x, one.y];", ACT)
        self.assertIn("playRoadVehicleUpright(sx, sy, Math.sin(heading) > 0,", ACT)


if __name__ == "__main__":
    unittest.main()
