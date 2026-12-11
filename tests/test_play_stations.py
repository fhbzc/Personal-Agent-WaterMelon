"""Every station its building (the user, 2026-11-21: "这里飞机场没有" - the app closed while an airport's building was still to
be designed, and nothing looked at it again; "你怎么防止之后出现设计失败跳过"; "飞机场稍微做大一点"; "之前的机场全部自动重新设计";
"设计成功之后替换"). Everything here is made up."""

from __future__ import annotations

import inspect
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.agent import playworld as pw

CONFIG = SimpleNamespace(get=lambda key, default=None: default)


def setUpModule() -> None:
    # A STATION'S BUILDING DESIGNED AS BEFORE: in the keepsake way (the user, 2026-11-24: a large design only for a
    # significant achievement) a station only uses one made before, or stays plain - tested in test_play_keepsakes.py.
    pw.PlayWorld.KEEPSAKE_WAY = False


def tearDownModule() -> None:
    pw.PlayWorld.KEEPSAKE_WAY = True


class StationsTests(unittest.TestCase):

    def _keeper(self, folder, zone, items=()):
        keeper = pw.PlayWorld(Path(folder), SimpleNamespace(invoke=lambda *a, **k: None), CONFIG)
        world = keeper.world()
        world["regions"] = [{"id": "r1", "name": "Ferry Town", "biome": "seaside"}]
        world["transport"] = {"lines": [{"vehicle": "plane", "stops": ["r1"], "name": "Up and away"}]}
        world["zones"] = [zone]
        world["items"] = list(items)
        keeper.save(world)
        keeper._made_library = lambda: {}
        return keeper

    @staticmethod
    def _airport(w=16, h=8):
        return {"id": "z42", "kind": "terminal", "name": "Ferry Town Airport", "region": "r1", "x": 10, "y": 10,
                "w": w, "h": h, "door": 18, "terminal_of": "r1:air", "vehicle": "plane", "lines": ["Up and away"]}

    def test_an_empty_station_built_again_then_once_a_day_never_let_go(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = self._keeper(folder, self._airport())
            with mock.patch.object(keeper, "_build_pieces", return_value=0) as build:
                for hour in range(5):
                    keeper._stations(f"2026-11-21T1{hour}:00:00+00:00")
                self.assertEqual(build.call_count, 3, "three tries at once, then it waits")
                keeper._stations("2026-11-22T11:30:00+00:00")              # its last try was 2026-11-21 12:00
                self.assertEqual(build.call_count, 3, "not a day yet since its last try")
                keeper._stations("2026-11-22T12:00:01+00:00")
                self.assertEqual(build.call_count, 4, "a day after its last try: once more")
            self.assertEqual(build.call_args[0][1][0]["w"], 16)

    def test_a_small_airport_made_again_its_old_building_let_go_only_once_the_new_one_is_built(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            old = {"id": "i1", "kind": "piece", "zone": "z42", "x": 10, "y": 11, "w": 12, "h": 6, "spec": {"svg": "<svg/>"}}
            sign = {"id": "i2", "kind": "signpost", "zone": "z42", "x": 11, "y": 11}
            keeper = self._keeper(folder, self._airport(12, 6), [old, sign])

            def built(zone_id, asked, at, cause=""):
                self.assertEqual(cause, "grown", "its building's calls say why: grown")
                seen = keeper.world()
                self.assertIn("i1", [i["id"] for i in seen["items"]], "the old building stands while the new is designed")
                seen["items"].append({"id": "i9", "kind": "piece", "zone": zone_id, "x": 12, "y": 11, "w": 16, "h": 8,
                                      "spec": {"svg": "<svg/>"}})
                keeper.save(seen)
                return 1
            with mock.patch.object(keeper, "_build_pieces", side_effect=built) as build:
                keeper._stations("2026-11-21T10:00:00+00:00")
                keeper._stations("2026-11-21T11:00:00+00:00")
            self.assertEqual(build.call_count, 1, "made again once")
            world = keeper.world()
            ids = [i["id"] for i in world["items"]]
            self.assertNotIn("i1", ids, "the old building let go")
            self.assertIn("i9", ids)
            # GROWN WHERE IT STANDS, NEVER MOVED (2026-11-22: "我觉得可以"): its corner and what stood in it where they were.
            self.assertEqual(next(i for i in world["items"] if i["id"] == "i2")["x"], 11, "what stood in it where it stood")
            zone = world["zones"][0]
            self.assertEqual((zone["x"], zone["y"], zone["w"], zone["h"]), (10, 10, 16, 8))
            self.assertNotIn("regrow_from", zone)

    def test_its_new_building_failing_the_old_one_stays_and_its_ground_as_it_was(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            old = {"id": "i1", "kind": "piece", "zone": "z42", "x": 10, "y": 11, "w": 12, "h": 6, "spec": {"svg": "<svg/>"}}
            keeper = self._keeper(folder, self._airport(12, 6), [old])
            with mock.patch.object(keeper, "_build_pieces", return_value=0):
                keeper._stations("2026-11-21T10:00:00+00:00")
            world = keeper.world()
            self.assertEqual([i["id"] for i in world["items"]], ["i1"], "never left empty")
            zone = world["zones"][0]
            self.assertEqual((zone["x"], zone["w"], zone["h"]), (10, 12, 6), "its ground as it was")
            self.assertNotIn("regrow_from", zone)
            self.assertEqual(zone["station_tries"], 1, "tried again later")

    def test_no_room_to_grow_it_stays_as_it_is(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            old = {"id": "i1", "kind": "piece", "zone": "z42", "x": 10, "y": 11, "w": 12, "h": 6, "spec": {"svg": "<svg/>"}}
            keeper = self._keeper(folder, self._airport(12, 6), [old])
            with mock.patch.object(keeper, "_grow_in_place", return_value=False), \
                    mock.patch.object(keeper, "_build_pieces", return_value=0) as build:
                keeper._stations("2026-11-21T10:00:00+00:00")
                keeper._stations("2026-11-21T11:00:00+00:00")
            self.assertEqual(build.call_count, 0)
            self.assertEqual(keeper.world()["zones"][0]["no_room_for"], [16, 8])

    def test_looked_at_every_growth_and_airports_larger(self) -> None:
        grow = inspect.getsource(pw.PlayWorld)
        self.assertIn("if self._stations(at):", grow)
        self.assertEqual(pw.PlayWorld.STATION_OF["air"], ("airport", (16, 8)))


class FullByHowCrowdedTests(unittest.TestCase):
    """2026-11-21: ""满"的判断改成看拥挤程度 ... 这个是对的，满要变"."""

    def _home(self, w, h):
        return {"id": "z1", "kind": "home", "name": "Home", "region": "r1", "x": 4, "y": 1, "w": w, "h": h, "door": 11}

    def test_crowded_at_its_largest_is_full_though_a_pot_still_fits(self) -> None:
        keeper = pw.PlayWorld.__new__(pw.PlayWorld)
        home = self._home(*pw.ROOM_MOST)
        world = {"zones": [home], "items": [], "regions": [{"id": "r1"}]}
        self.assertFalse(keeper._full(world, home), "empty: not full")
        n = 0
        while keeper._place(world, home, "plant") is not None and keeper._full(world, home) is False:
            spot = keeper._place(world, home, "chest")
            if spot is None:
                break
            world["items"].append({"id": f"i{n}", "zone": "z1", "kind": "chest", "x": spot[0], "y": spot[1]})
            n += 1
        self.assertTrue(keeper._full(world, home))
        self.assertIsNotNone(keeper._place(world, home, "plant"), "full by crowding, while a pot would still fit")
        floor = pw.ROOM_MOST[0] * pw.ROOM_MOST[1]
        self.assertLess(n, floor * 0.8)

    def test_what_hangs_or_lies_under_is_not_counted_and_a_smaller_room_grows_first(self) -> None:
        keeper = pw.PlayWorld.__new__(pw.PlayWorld)
        small = self._home(11, 6)
        world = {"zones": [small], "items": [{"id": f"r{k}", "zone": "z1", "kind": "rug", "x": 5 + 3 * (k % 3), "y": 3 + 2 * (k // 3)}
                                              for k in range(6)], "regions": [{"id": "r1"}]}
        self.assertFalse(keeper._full(world, small), "not yet at its largest: it grows by itself first")
        big = self._home(*pw.ROOM_MOST)
        world["zones"] = [big]
        self.assertFalse(keeper._full(world, big), "rugs under the rest are not stood on")

class AnAirshipAtItsSkyPortTests(unittest.TestCase):
    """2026-11-21: "这个好像是个可以坐的地方，但是很难点到"; "还是无法坐" - a sky port with no stop at it."""

    def test_it_stops_at_its_sky_port_and_flies_straight_from_it(self) -> None:
        web = support.ROOT / "personalized_agent" / "api" / "web"
        act = (web / "play-act.js").read_text(encoding="utf-8")
        self.assertIn('look.runs === "sky" ? terminal(l, "sky") || playSkyNear(', act)
        self.assertIn('const flown = line.kind === "airship" && (ends[i - 1].wx === undefined || ends[i].wx === undefined);', act)
        self.assertIn("if (flown) route = [a, b];", act, "never a sky route looked for where there is no sky")
        page = (web / "play.js").read_text(encoding="utf-8")
        self.assertIn("const stopNear = typeof playActNear === \"function\" ? playActNear(tx, ty) : null;", page)
        self.assertIn('clouds: { how: "over", out: 1 },', page, "heaped cumulus over a sky land's edge")

if __name__ == "__main__":
    unittest.main()
