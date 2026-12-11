"""PLAY: A PLACE FULL BY HOW CROWDED IT IS, MADE LARGER WHERE IT STANDS OR MOVED TO MORE ROOM; KEEPSAKES BY WHAT IS SEEN
OF THEM, NEVER OVER ONE ANOTHER; A GREAT GROUND'S HALL AS LARGE AS ITS WORK; A ROAD ALWAYS WALKED (the user, 2026-11-26).
Everything here is made up."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.agent import playgreat as great
from personalized_agent.agent import playworld as pw

CONFIG = SimpleNamespace(get=lambda key, default=None: default)
WEB = support.ROOT / "personalized_agent" / "api" / "web"


class _Quiet:
    def invoke(self, request, role=""):
        raise AssertionError("no model is asked here")


def _keeper(folder):
    return pw.PlayWorld(Path(folder), _Quiet(), CONFIG)


def _keepsake(zone, x, y, ident, w=2, h=2):
    return {"id": ident, "zone": zone["id"], "kind": "keepsake", "x": x, "y": y, "w": w, "h": h, "keepsake": ident,
            "name": ident, "made": "2026-11-20", "pixels": {"rows": []}}


class FullByHowCrowdedTests(unittest.TestCase):
    def test_a_small_room_crowded_is_full_and_a_keepsake_counts_as_it_is_seen(self) -> None:
        """2026-11-26: "满了为什么要说已经长到最大尺寸才算，这个不符合逻辑吧"; "纪念物按显示大小算 是对的"."""
        with tempfile.TemporaryDirectory() as folder:
            keeper = _keeper(folder)
            world = keeper.world()
            room = keeper._add_zone(world, "study", "Tide desk", "Reading the tides.", "2026-11-01")
            self.assertLess((room["w"], room["h"]), keeper._most(room), "not at its largest")
            self.assertFalse(keeper._full(world, room))
            one = _keepsake(room, room["x"] + 2, room["y"] + 3, "ks_tide")
            self.assertEqual(len(keeper._shown_tiles(one)), (2 + 2) * (2 + 2), "its ring round it")
            self.assertEqual(len(keeper._shown_tiles({"kind": "chair", "x": 0, "y": 0})), 1)
            with mock.patch.object(pw.PlayWorld, "_shown_tiles", lambda self, item: self._floor_tiles(room)):
                world["items"].append(one)
                self.assertTrue(keeper._full(world, room), "full though small")

    def test_a_keepsake_never_set_in_another_ones_ring(self) -> None:
        """2026-11-26: "纪念物按照显示大小，不要overlap"."""
        with tempfile.TemporaryDirectory() as folder:
            keeper = _keeper(folder)
            world = keeper.world()
            room = keeper._add_zone(world, "study", "Kelp shelf", "Sorting kelp.", "2026-11-01")
            laid = []
            for n in range(6):
                spot = keeper._keepsake_spot(world, room, 2, 2)
                if spot is None:
                    break
                one = _keepsake(room, spot[0], spot[1], f"ks_{n}")
                world["items"].append(one)
                laid.append(one)
            self.assertGreaterEqual(len(laid), 1)
            for a in laid:
                for b in laid:
                    if a is not b:
                        self.assertFalse(keeper._tiles_of(a) & keeper._shown_tiles(b), (a["id"], b["id"]))
            # And a plain thing is set outside every ring.
            spot = keeper._place(world, room, "plant")
            if spot is not None:
                self.assertFalse({spot} & set().union(*(keeper._shown_tiles(one) for one in laid)))


class MadeLargerTests(unittest.TestCase):
    def test_no_room_beside_it_moved_larger_with_its_things(self) -> None:
        """2026-11-26: "还没到最大尺寸，并且旁边有位置扩大，就原地扩大" - else "重选地址"."""
        with tempfile.TemporaryDirectory() as folder:
            keeper = _keeper(folder)
            world = keeper.world()
            room = keeper._add_zone(world, "study", "Reef notes", "Writing up the reef.", "2026-11-01")
            chair = {"id": "it_chair", "zone": room["id"], "kind": "chair", "x": room["x"] + 2, "y": room["y"] + 3}
            world["items"].append(chair)
            first = (room["x"], room["y"])
            offset = (chair["x"] - room["x"], chair["y"] - room["y"])
            real = pw.PlayWorld._grow_in_place

            def no_room_where_it_was(self, w_, zone, w, h, span=None, keep_things=True):
                if (zone["x"], zone["y"]) == first:
                    return False
                return real(self, w_, zone, w, h, span, keep_things)
            with mock.patch.object(pw.PlayWorld, "_grow_in_place", no_room_where_it_was):
                self.assertTrue(keeper._enlarge(world, room, "full", "2026-11-26"))
            self.assertNotEqual((room["x"], room["y"]), first, "moved")
            self.assertEqual((room["w"], room["h"]), keeper._most(room), "at its fullest there")
            self.assertEqual((chair["x"] - room["x"], chair["y"] - room["y"]), offset, "its things carried along")
            self.assertEqual(room["grown"][-1]["how"], "moved to more room")

    def test_each_full_place_made_larger_at_the_end_of_a_growth(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = _keeper(folder)
            world = keeper.world()
            a = keeper._add_zone(world, "study", "Gull count", "Counting gulls.", "2026-11-01")
            keeper._add_zone(world, "study", "Crab log", "Logging crabs.", "2026-11-01")
            grown = []
            with mock.patch.object(pw.PlayWorld, "_full", lambda self, w, zone: zone is a), \
                    mock.patch.object(pw.PlayWorld, "_enlarge", lambda self, w, zone, why, at: grown.append(zone["name"])
                                      or True):
                self.assertEqual(keeper._room_where_full(world, "2026-11-26"), 1)
            self.assertEqual(grown, ["Gull count"])
            source = (support.ROOT / "personalized_agent" / "agent" / "playworld.py").read_text(encoding="utf-8")
            self.assertIn("self._room_where_full(world, at)", source)


class AHallAsLargeAsItsWorkTests(unittest.TestCase):
    def test_the_plans_cells_cut_down_to_its_work(self) -> None:
        """2026-11-26: "大场地里的厅按它要放的东西定大小，不按场地宽度拉满" - "是的"."""
        self.assertEqual(great.fitted_cell(5, 2, 1), (2, 2), "a hall of one card: not the ground's width")
        self.assertEqual(great.fitted_cell(2, 2, 0), (2, 2), "never below what it needs")
        self.assertEqual(great.fitted_cell(1, 1, 20), (1, 1), "never larger than the plan gave it")
        w, h = great.fitted_cell(6, 6, 3)
        self.assertGreaterEqual(w * h * great.COARSE ** 2,
                                (great.PART_BASE_TILES + 3 * great.PART_TILES_A_CARD))
        plan = great.read_plan({"parts": [{"task": "t1", "kind": "screening", "cell": [0, 0, 5, 2]}]},
                               ["#####", "#####"], ["t1"], {"t1": ["c1"]}, "indoor", ["park"], ["screening"])
        self.assertEqual(plan["parts"][0]["cell"], [0, 0, 2, 2])


class ARoadIsAlwaysWalkedTests(unittest.TestCase):
    def test_nothing_stops_a_step_on_a_road(self) -> None:
        """2026-11-26: "你设计的时候用代码保证，道路上是不存在挡路的东西的（不能block movement)"."""
        regions = (WEB / "play-regions.js").read_text(encoding="utf-8")
        self.assertIn("for (let i = 0; i < count; i += 1) if (kept[i] === 2) solid[i] = 0;", regions)
        self.assertIn("if (none[i] || solid[i] || kept[i] === 2) continue;", regions, "no balustrade on a road")
        self.assertIn("if (!plots.has(item.zone) || playRoadPassesOver(item)) continue;", regions,
                      "the roads go round what stands on a plot")
        self.assertIn("if (playTileDrawn(spec, tx, ty)) blocked.add(", regions, "and round a landmark's scenery")
        # The guarantee before anything is planted where it is meant to block.
        self.assertLess(regions.index("if (kept[i] === 2) solid[i] = 0;"),
                        regions.index("if (!solid[i] || seen[i] || playSolidSeen(ground[i])) continue;"))


if __name__ == "__main__":
    unittest.main()
