"""The Play world mended (the user, 2026-11-20): things never share an id; projects read however the answer wrote
them; a place never moved once put down - grown where it stands, else an annex beside it, a new land at the edge, the
looks and the ways there kept, a redesign once a week, a mend moving only what is in the way, each room design's
calls saying why (2026-11-22: "我觉得可以"); a great ground never over
another's places; a land ridden across; music described as it sounds; private screens never hung; pictures found in
their own files and from more than one place; the feeling of their field; themes counted; the way through in time;
the side panel over the whole screen. Everything here is made up."""

from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.agent import playfind
from personalized_agent.agent import playmuse as muse
from personalized_agent.agent import playplaces as places
from personalized_agent.agent import playworld as pw
from personalized_agent.models.answers import json_objects

CONFIG = SimpleNamespace(get=lambda key, default=None: default)


def setUpModule() -> None:
    # THE OLD FILLER'S OWN WORKINGS, TESTED AS THEY WERE (a room's card things, the story's stations, the materials'
    # things, the ground thickened, the news): the keepsake way (agent/playkeepsakes.py; the user, 2026-11-24) - only
    # the bare structure laid as plain things - is tested in test_play_keepsakes.py.
    pw.PlayWorld.KEEPSAKE_WAY = False


def tearDownModule() -> None:
    pw.PlayWorld.KEEPSAKE_WAY = True
WEB = support.ROOT / "personalized_agent" / "api" / "web"


class ByTask:
    """A model answering each call by its name, keeping what it was asked."""

    def __init__(self, said):
        self.said, self.asked = said, []

    def invoke(self, request, role=""):
        self.asked.append(request)
        # a call tagged with its cause ("play_world_room:new", 2026-11-22) answered as its task
        return SimpleNamespace(text=json.dumps(self.said.get(request.task, self.said.get(request.task.split(":")[0], {}))))


def keeper_in(folder, said=None, **more):
    return pw.PlayWorld(Path(folder), ByTask(said or {}), CONFIG, **more)


class ThingsNeverShareAnIdTests(unittest.TestCase):
    def test_an_id_let_go_is_never_given_again(self) -> None:
        world = {"items": [{"id": "i1"}, {"id": "i2"}, {"id": "i3"}]}
        self.assertEqual(pw.new_item_id(world), "i4")
        world["items"] = [{"id": "i1"}]                 # two let go: "how many plus one" would be i2 again
        self.assertEqual(pw.new_item_id(world), "i5")
        self.assertEqual(world["item_top"], 5)

    def test_two_things_under_one_id_are_parted_when_the_world_is_read(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            zone = world["zones"][0]["id"]
            world["items"] += [
                {"id": "i9", "zone": zone, "kind": "frame", "x": 1, "y": 1, "look_for": "a cover", "find_tries": 1},
                {"id": "i9", "zone": zone, "kind": "flowerbed", "x": 2, "y": 1, "find_tries": 10}]
            keeper.save(world)
            items = keeper.world()["items"]
            ids = [one["id"] for one in items]
            self.assertEqual(len(ids), len(set(ids)), "no two alike")
            bed = next(one for one in items if one["kind"] == "flowerbed")
            self.assertNotIn("find_tries", bed, "its count was the other's")


class ProjectsReadHoweverWrittenTests(unittest.TestCase):
    def test_every_whole_object_is_read_and_what_is_between_passed_over(self) -> None:
        text = '{"projects": [{"name": "A", "tasks": ["t1"]}]} and then {"projects": [{"name": "B", "tasks": ["t2"]}]}'
        self.assertEqual(len(json_objects(text)), 2)
        joined = pw.PlayWorld._conceived(text)
        self.assertEqual([p["name"] for p in joined["projects"]], ["A", "B"])
        alone = pw.PlayWorld._conceived('{"name": "C", "tasks": ["t3"], "blocks": []} (a note after it)')
        self.assertEqual(alone["projects"][0]["name"], "C", "a project written by itself")
        with self.assertRaises(ValueError):
            pw.PlayWorld._conceived("no JSON here")

    def test_each_answer_is_kept_with_its_call(self) -> None:
        source = (support.ROOT / "personalized_agent" / "models" / "call_history.py").read_text(encoding="utf-8")
        self.assertIn('getattr(response, "text", "")', source)


class APlaceStaysWhereItIsTests(unittest.TestCase):
    """2026-11-22 ("我觉得可以" - asked why Play's layout changed so much each day): a place once put down never moves -
    grown over the free ground beside it, else an annex beside it; a new land attached at the edge, the lands there
    never moved; the looks and the ways of what is there kept; a redesign at most once a week, of a place marked full;
    a mend moving only what is in the way; every room design's calls saying why they are made."""

    CARDS = [{"id": "r", "parent": "", "title": "Goal", "statement": "", "type": "", "status": "working"}] + [
        {"id": f"k{n}", "parent": "r", "title": f"Part {n}", "statement": "", "type": "code", "status": "open"}
        for n in range(1, 20)]
    ROOM = {"idea": "A bench to count bees at.", "legend": {"T": {"kind": "table", "name": "Bench", "why": "Counting."}},
            "floor": ["TT"]}

    @staticmethod
    def _places(world):
        return {one["id"]: (one["x"], one["y"]) for one in world["items"]}

    def test_a_room_needing_more_grows_over_the_free_ground_beside_it_its_corner_door_and_things_kept(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            home = world["zones"][0]
            was = (home["x"], home["y"], home["door"])
            things = self._places(world)
            self.assertTrue(keeper._fit_to_cards(world, home, 20, "2026-11-22"))
            self.assertEqual((home["x"], home["y"], home["door"]), was, "where it stood, its door where it was")
            self.assertEqual(self._places(world), things, "every thing where it stood")
            self.assertGreaterEqual(len(keeper._floor_tiles(home)), keeper.ROOM_BASE_TILES + keeper.TILES_A_CARD * 20)
            self.assertEqual(len(world["zones"]), 1, "no annex needed")
            self.assertEqual(home["grown"][-1]["how"], "where it stood")
            self.assertNotIn("_to_new_land", Path(pw.__file__).read_text(encoding="utf-8"), "never a land of its own")

    def test_no_free_ground_beside_it_an_annex_beside_it_the_room_as_it_was(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            world["regions"][0]["closed"] = False
            lab = keeper._add_zone(world, "lab", "Bee lab", "Counting bees.", "2026-11-01")
            lab["task"] = "t1"
            keeper._add_item(world, lab, {"kind": "desk", "name": "Tally", "why": "w"}, "2026-11-01")
            was = {k: lab[k] for k in ("x", "y", "w", "h", "door", "region")}
            things, lands = self._places(world), len(world["regions"])
            with mock.patch.object(pw.PlayWorld, "_grow_in_place", return_value=False):    # nothing free beside it
                self.assertTrue(keeper._fit_to_cards(world, lab, 20, "2026-11-22"))
            self.assertEqual({k: lab[k] for k in was}, was, "the room as it was, where it was")
            self.assertEqual(self._places(world), things, "its things where they stood")
            self.assertEqual(len(world["regions"]), lands, "never a land of its own")
            annex = next(z for z in world["zones"] if z.get("annex_of") == lab["id"])
            self.assertEqual((annex["kind"], annex["region"], annex["part_of"]), ("lab", lab["region"], "t1"))
            self.assertEqual(lab["annexes"], [annex["id"]])
            self.assertEqual(lab["grown"][-1]["how"], "an annex beside it")
            held = (len(keeper._floor_tiles(lab)) - keeper.ROOM_BASE_TILES) // keeper.TILES_A_CARD
            self.assertGreaterEqual(len(keeper._floor_tiles(annex)),
                                    keeper.ROOM_BASE_TILES + keeper.TILES_A_CARD * (20 - held), "the rest of its work")
            a = places.zone_rect(annex)
            for other in world["zones"]:
                if other is not annex:
                    r = places.zone_rect(other)
                    self.assertFalse(a[0] < r[2] + places.GAP and r[0] < a[2] + places.GAP
                                     and a[1] < r[3] + places.GAP and r[1] < a[3] + places.GAP, other["name"])
            self.assertFalse(places.on_the_road(annex), "no step of its own on the road of their life")
        self.assertIn("zone.annex_of ||", (WEB / "play-regions.js").read_text(encoding="utf-8"))

    def test_enlarged_with_no_free_ground_beside_it_an_annex_one_at_a_time(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            lab = keeper._add_zone(world, "lab", "Bee lab", "Counting bees.", "2026-11-01")
            was = {k: lab[k] for k in ("x", "y", "w", "h", "door")}
            with mock.patch.object(pw.PlayWorld, "_grow_in_place", return_value=False), \
                    mock.patch.object(pw.PlayWorld, "_full", return_value=False):
                self.assertTrue(keeper._enlarge(world, lab, "more room", "2026-11-22"))
                self.assertFalse(keeper._enlarge(world, lab, "more still", "2026-11-23"), "its annex has room still")
            self.assertEqual({k: lab[k] for k in was}, was, "never moved, never laid out again")
            self.assertEqual(len(lab["annexes"]), 1)

    def test_the_annex_is_designed_on_its_own_with_the_rest_of_the_work_and_each_call_says_why(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder, {muse.TASK_ROOM: self.ROOM})
            world = keeper.world()
            world["zones"][0]["designed"] = "before"
            lab = keeper._add_zone(world, "lab", "Bee lab", "Counting bees.", "2026-11-01")
            lab["task"] = "t1"
            world["tasks"] = {"t1": {"minutes": 9000}}
            world["work_trees"] = {"t1": muse.forest(self.CARDS)}
            keeper.save(world)
            with mock.patch.object(pw.PlayWorld, "_grow_in_place", return_value=False):
                keeper._design_rooms("2026-11-22")
            world = keeper.world()
            annex = next(z for z in world["zones"] if z.get("annex_of") == lab["id"])
            rooms = [one for one in keeper.models.asked if one.task.split(":")[0] == muse.TASK_ROOM]
            causes = [one.task for one in rooms]
            self.assertEqual(causes[0], "play_world_room:new", "the room's own first design")
            self.assertIn("play_world_room:annex", causes, "the annex's own")
            self.assertNotIn(muse.TASK_ROOM, [one.task for one in keeper.models.asked], "never a call without its why")
            sent = [json.loads(one.messages[0]["content"]) for one in rooms]
            mine = (len(keeper._floor_tiles(lab)) - keeper.ROOM_BASE_TILES) // keeper.TILES_A_CARD
            self.assertEqual(len(sent[0].get("cards") or []), mine, "the room: what its floor holds")
            self.assertEqual(sum(len(one.get("cards") or []) for one in sent[1:]), len(self.CARDS) - mine,
                             "the annex: the rest, every card once")
            self.assertTrue(next(z for z in world["zones"] if z["id"] == annex["id"]).get("designed"))

    def test_a_new_land_at_the_edge_the_lands_there_never_moved(self) -> None:
        from personalized_agent.agent import playregions as pr
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            first = "2026-11-01T08:00:00+00:00"
            for name in ("Tide", "Kiln", "Harbour"):
                pr.open_region(world, dict(pr.STARTER), name, "w", first, None, pw.CELL_W, pw.CELL_H)
            for n, region in enumerate(world["regions"]):
                keeper._add_zone(world, "study", f"Place {n}", "w", first, region=region)["task"] = f"t{n}"
            days = {f"t{n}": {"minutes": 300 * (n + 1), "day_minutes": {"2026-10-01": 60, f"2026-10-0{n + 2}": 60}}
                    for n in range(5)}
            world["tasks"] = {k: v for k, v in days.items() if k in ("t0", "t1", "t2", "t3")}
            keeper._lay_regions(world, first)
            # One laid land grown onto another's cells, and one opened before this growth, not laid yet.
            world["regions"][1]["spread"] = [2, 2]
            late = pr.open_region(world, dict(pr.STARTER), "Orchard", "w", "2026-11-10T08:00:00+00:00", None,
                                  pw.CELL_W, pw.CELL_H)
            cells = {r["id"]: (list(r["cell"]), r["ox"], r["oy"], r.get("area"), r.get("from")) for r in world["regions"]}
            spots = {z["id"]: (z["x"], z["y"]) for z in world["zones"]}
            now = "2026-11-22T08:00:00+00:00"
            new = pr.open_region(world, dict(pr.STARTER), "Meadow", "w", now, None, pw.CELL_W, pw.CELL_H)
            keeper._add_zone(world, "study", "Place new", "w", now, region=new)["task"] = "t4"
            world["tasks"]["t4"] = days["t4"]
            keeper._lay_regions(world, now)
            self.assertEqual({r["id"]: (list(r["cell"]), r["ox"], r["oy"], r.get("area"), r.get("from"))
                              for r in world["regions"] if r["id"] in cells}, cells, "the lands there never moved")
            self.assertTrue(late.get("laid"), "kept where it was opened, laid there")
            self.assertEqual({z: spots[z] for z in spots}, {z["id"]: (z["x"], z["y"]) for z in world["zones"]
                                                             if z["id"] in spots}, "nor their places")
            mine = set(pr.cells_of(new))
            others = {c for r in world["regions"] if r is not new for c in pr.cells_of(r)}
            self.assertFalse(mine & others, "the new one over no one's")
            self.assertTrue(any(max(abs(a[0] - b[0]), abs(a[1] - b[1])) <= 1 for a in mine for b in others),
                            "attached at the edge")

    def test_a_land_with_places_spreads_only_over_free_cells_one_with_none_goes_where_it_fits(self) -> None:
        from personalized_agent.agent import playregions as pr
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            at = "2026-11-22T08:00:00+00:00"
            a = pr.open_region(world, dict(pr.STARTER), "A", "w", at, None, pw.CELL_W, pw.CELL_H)
            a.update(cell=[5, 5], **dict(zip(("ox", "oy"), pr.origin((5, 5), pw.CELL_W, pw.CELL_H))))
            b = pr.open_region(world, dict(pr.STARTER), "B", "w", at, None, pw.CELL_W, pw.CELL_H)
            b.update(cell=[6, 5], **dict(zip(("ox", "oy"), pr.origin((6, 5), pw.CELL_W, pw.CELL_H))))
            keeper._add_zone(world, "study", "On A", "w", at, region=a)
            keeper._spread(world, a, 2, 1)                 # over B's cell: not
            self.assertEqual(pr.spread_of(a), (1, 1))
            self.assertEqual(a["cell"], [5, 5], "never moved")
            keeper._spread(world, a, 1, 2)                 # below it, free
            self.assertEqual(pr.spread_of(a), (1, 2))
            empty = pr.open_region(world, dict(pr.STARTER), "C", "w", at, None, pw.CELL_W, pw.CELL_H)
            empty.update(cell=[4, 5], **dict(zip(("ox", "oy"), pr.origin((4, 5), pw.CELL_W, pw.CELL_H))))
            keeper._spread(world, empty, 2, 2)             # nothing on it: on free cells where it fits
            self.assertEqual(pr.spread_of(empty), (2, 2))
            self.assertTrue(pr.spread_fits(world, empty, tuple(empty["cell"]), (2, 2)))
            self.assertEqual((empty["ox"], empty["oy"]), pr.origin(tuple(empty["cell"]), pw.CELL_W, pw.CELL_H))

    def test_the_ways_there_are_never_taken_away_nor_said_again(self) -> None:
        now = {"lines": [{"vehicle": "train", "stops": ["r1", "r2"], "ring": False, "name": "Old"}],
               "roads": [{"from": "r1", "to": "r2", "material": "dirt", "width": 1}],
               "joins": [{"from": "r1", "to": "r2", "how": "one_shore"}]}
        said = pw.PlayWorld._only_new_ways({"drop": ["L1", "R1"],
                                            "roads": [{"from": "r2", "to": "r1", "material": "paving"},
                                                      {"from": "r1", "to": "r3", "material": "paving"}],
                                            "joins": [{"from": "r1", "to": "r2", "how": "cliff"},
                                                      {"from": "r2", "to": "r3", "how": "strait"}]}, now)
        self.assertNotIn("drop", said)
        self.assertEqual([(one["from"], one["to"]) for one in said["roads"]], [("r1", "r3")])
        self.assertEqual([(one["from"], one["to"]) for one in said["joins"]], [("r2", "r3")])
        lands = [{"id": f"r{n}", "biome": "meadow"} for n in (1, 2, 3)]
        ways = muse.read_transport(said, lands, [], now)
        self.assertIn("Old", [one.get("name") for one in ways["lines"]])
        self.assertIn({"from": "r1", "to": "r2", "how": "one_shore", "why": ""}, ways["joins"])
        self.assertIn({"from": "r1", "to": "r2", "material": "dirt", "width": 1}, ways["roads"])

    def test_a_redesign_once_a_week_and_only_of_a_place_marked_full(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            home = world["zones"][0]
            other = keeper._add_zone(world, "study", "Den", "w", "2026-11-01")
            said = {"style": "mansion", "why": "w"}
            with mock.patch.object(pw.PlayWorld, "_full", return_value=False):
                self.assertFalse(keeper._redesign(world, home, said, "2026-11-01T08:00:00"), "not full: not redesigned")
            with mock.patch.object(pw.PlayWorld, "_full", return_value=True):
                self.assertTrue(keeper._redesign(world, home, said, "2026-11-01T08:00:00"))
                self.assertEqual(world["redesigned_at"], "2026-11-01T08:00:00")
                style = other.get("style")
                with self.assertLogs("personalized_agent.agent.playworld", "INFO") as said_so:
                    self.assertFalse(keeper._redesign(world, other, said, "2026-11-06T08:00:00"), "a second within the week")
                self.assertIn("passed over", "\n".join(said_so.output))
                self.assertEqual(other.get("style"), style, "nothing of it changed")
                self.assertTrue(keeper._redesign(world, other, said, "2026-11-08T09:00:00"), "a week after")
                self.assertEqual(other["style"], "mansion")
                was = (home["x"], home["y"])
                self.assertTrue(keeper._redesign(world, home, {"scale": "estate", "why": "w"}, "2026-11-16T09:00:00"))
                self.assertEqual((home["x"], home["y"]), was, "redesigned where it stands, never moved")

    def test_a_mend_moves_only_the_thing_in_the_way(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            room = keeper._add_zone(world, "study", "Den", "w", "2026-11-01")
            room.update(w=12, h=8, door=room["x"] + 1 + 6)
            left, top, w, h = keeper.floor_of(room)
            item = lambda kind, x, y: {"id": pw.new_item_id(world), "zone": room["id"], "kind": kind, "x": x, "y": y,  # noqa: E731
                                       "name": "", "why": "w", "from": "", "made": "2026-11-01", "picture": ""}
            row = [item("plant", left + n, top + 3) for n in range(w)]          # a row of pots across the room
            for one in row:
                world["items"].append(one)
            for x, y in ((left + 2, top), (left + 8, top + 1), (left, top + 6), (left + w - 1, top + 6)):
                world["items"].append(item("desk", x, y))                       # beyond it, and before it
            before = self._places(world)
            self.assertGreater(keeper._open_the_way(world, room), 0)
            moved = [k for k, v in self._places(world).items() if before.get(k) != v]
            self.assertEqual(len(moved), 1, "only one thing moved")
            self.assertIn(moved[0], {one["id"] for one in row}, "a pot of the row that shut the room off")

    def test_a_room_added_to_orders_only_its_new_things_by_time(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            room = keeper._add_zone(world, "study", "Den", "w", "2026-11-01")
            left, top, _w, _h = keeper.floor_of(room)
            world["work_trees"] = {"t1": [{"id": f"c{n}", "first": f"2026-0{n}-01"} for n in (1, 2, 3)]}
            thing = lambda card, x: {"id": f"i-{card}", "zone": room["id"], "kind": "desk", "card": card,  # noqa: E731
                                     "x": x, "y": top + 1, "name": "", "why": "w", "made": "2026-11-01"}
            # the one there before stood farthest from the door though its card came first
            world["items"] += [thing("c1", left + 9), thing("c3", left + 1), thing("c2", left + 2)]
            keeper._order_by_time(world, room, only={"i-c3", "i-c2"})
            by = {one["id"]: one["x"] for one in world["items"] if one.get("card")}
            self.assertEqual(by["i-c1"], left + 9, "what stood there stays where it stood")
            self.assertEqual({by["i-c2"], by["i-c3"]}, {left + 1, left + 2}, "the new among their own spots")

    def test_every_room_design_call_says_why_it_is_made(self) -> None:
        from personalized_agent.common import modules
        self.assertEqual(pw.PlayWorld.cause_task(muse.TASK_ROOM, "grown"), "play_world_room:grown")
        self.assertEqual(pw.PlayWorld.cause_task(muse.TASK_ROOM, ""), "play_world_room")
        for cause in pw.PlayWorld.DESIGN_CAUSES:
            for task in (muse.TASK_ROOM, muse.TASK_ROOM_LOOK, "play_world_piece", "play_world_piece_look"):
                self.assertEqual(modules.module_of(f"{task}:{cause}"), "play_world", "counted the task's own")
        self.assertEqual(modules.module_of("heartbeat:step_made_up"), "agent_heartbeat",
                         "a heartbeat's step: the agent heartbeat's (apart from the state heartbeat, 2026-11-24)")
        self.assertEqual(modules.module_of("heartbeat:step_monitor"), "other", "the Monitor deleted: history")
        self.assertEqual(pw.role_of("play_world_room:annex"), "primary")
        self.assertEqual(pw.role_of("play_world_translate:new"), "primary")
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            self.assertNotIn("redrawn", world)
            zone = {"id": "z9"}
            self.assertEqual(keeper._design_cause(world, zone, False), "new")
            self.assertEqual(keeper._design_cause(world, zone, True), "grown")
            self.assertEqual(keeper._design_cause(world, {"annex_of": "z1"}, False), "annex")
            self.assertEqual(keeper._design_cause(world, {"design_cause": "redesigned"}, False), "redesigned")
            (Path(folder) / pw.ROOM_DESIGNS_FILE).write_text("{}", encoding="utf-8")
            (Path(folder) / "world.json").unlink()                 # drawn again from the start
            again = keeper.world()
            self.assertTrue(again.get("redrawn"))
            keeper._drawing = ("2026-09-01", "2026-09-08")          # days the world before had drawn
            self.assertEqual(keeper._design_cause(again, zone, False), "redrawn")
            keeper._drawing = ("2099-01-01", "2099-01-08")
            self.assertEqual(keeper._design_cause(again, zone, False), "new")


class AGreatGroundNeverOverOthersTests(unittest.TestCase):
    def test_its_places_far_apart_it_is_laid_on_free_ground(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            region = world["regions"][0]
            a = keeper._add_zone(world, "garden", "A", "w", "2026-10-01")
            b = keeper._add_zone(world, "lab", "B", "w", "2026-10-01")
            other = keeper._add_zone(world, "cafe", "Theirs", "w", "2026-10-01")
            for zone, task in ((a, "t1"), (b, "t2"), (other, "t9")):
                zone["task"] = task
            project = {"id": "p1", "name": "Far Apart", "tasks": ["t1", "t2"]}
            own = {a["id"], b["id"]}
            got = keeper._great_free(world, project, b, [a, b], region, own)
            self.assertIsNotNone(got)
            land, (x0, y0, x1, y1) = got
            for zone in world["zones"]:
                if zone["id"] in own or zone.get("region") != land["id"]:
                    continue
                r = places.zone_rect(zone)
                self.assertFalse(r[0] < x1 and x0 < r[2] and r[1] < y1 and y0 < r[3], zone["name"])

    def test_an_estate_never_lays_its_things_on_its_own_places_and_moves_those_it_did(self) -> None:
        """2026-12-02: "A+ C" - fourteen of an estate's things stood over two gardens on it, and their things."""
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            region = world["regions"][0]
            x, y = region.get("ox", 0), region.get("oy", 0)
            estate = {"id": "zE", "kind": "estate", "plot": True, "great": "p1", "region": region["id"],
                      "x": x, "y": y, "w": 30, "h": 20, "name": "Orchard Fair", "made": "2026-10-01"}
            garden = {"id": "zG", "kind": "garden", "in_great": "p1", "region": region["id"],
                      "x": x, "y": y, "w": 10, "h": 10, "name": "Seed Shed", "made": "2026-10-01"}
            world["zones"] += [estate, garden]
            theirs = {"id": "iG", "zone": "zG", "kind": "keepsake", "x": x + 2, "y": y + 2, "w": 1, "h": 1}
            over = {"id": "iE", "zone": "zE", "kind": "keepsake", "x": x + 2, "y": y + 2, "w": 2, "h": 2}
            big = {"id": "iP", "zone": "zE", "kind": "piece", "x": x + 4, "y": y + 4, "w": 4, "h": 3}
            world["items"] += [theirs, over, big]
            parts = keeper._great_parts_tiles(world, estate)
            self.assertIn((x + 2, y + 2), parts, "an open place on it counts too, not only its halls")
            self.assertEqual(keeper._great_parts_tiles(world, garden), set())
            spot = keeper._keepsake_spot(world, estate, 1, 1)
            self.assertIsNotNone(spot)
            self.assertNotIn(spot, parts, "a new one never on its places' ground")
            self.assertEqual(keeper._great_parts_apart(world), 2)
            for one in (over, big):
                self.assertFalse(keeper._tiles_of(one) & parts, one["id"])
            self.assertEqual((theirs["x"], theirs["y"]), (x + 2, y + 2), "the garden's own thing stays")
            self.assertEqual(keeper._great_parts_apart(world), 0, "once")
            self.assertEqual([one["id"] for one in world["items"][-3:]], ["iG", "iE", "iP"], "drawn in the same order")

    def test_a_land_named_for_a_project_is_never_named_to_the_web(self) -> None:
        source = (support.ROOT / "personalized_agent" / "agent" / "playworld.py").read_text(encoding="utf-8")
        self.assertIn('if region.get("district_of") else', source)


class AGreatGroundGrowsTests(unittest.TestCase):
    """2026-12-02: "如果大地扩大地不够了怎么办" - then "长方形直接扩 → 能延长的就延长 → 不行就接弯边凸起", "整块重画做一个兜底，
    只在完全做不出来的时候做（因为花很多token)"."""

    def ground(self, keeper, kind):
        world = keeper.world()
        world["zones"] = []                              # the land to itself
        world["items"] = []
        region = world["regions"][0]
        estate = {"id": "zE", "kind": "estate", "plot": True, "great": "p1", "region": region["id"], "x": -15,
                  "y": -10, "w": 24, "h": 16, "name": "Orchard Fair", "made": "2026-10-01",
                  "shape": {"kind": kind, "seed": 1.1}}
        world["zones"].append(estate)
        world["great"] = {"p1": {"area": 24 * 16, "box": [-15, -9, 24, 16], "tasks": ["t1"]}}
        return world, estate

    def test_a_rectangle_larger_a_band_longer_a_round_one_a_lobe_nothing_of_it_lost(self) -> None:
        for kind, way in (("rect", "larger"), ("band", "longer"), ("ellipse", "lobe")):
            with tempfile.TemporaryDirectory() as folder:
                keeper = keeper_in(folder)
                world, estate = self.ground(keeper, kind)
                was = keeper._floor_tiles(estate)
                self.assertTrue(keeper._grow_great(world, estate, 60), kind)
                now = keeper._floor_tiles(estate)
                self.assertTrue(was <= now, f"{kind}: every tile of it kept")
                self.assertGreaterEqual(len(now - was), 60, kind)
                shape = estate["shape"]
                if way == "larger":
                    self.assertNotIn("box", shape, "a rectangle stays one")
                if way == "longer":
                    self.assertEqual(shape["box"], [-15, -9, 24, 16], "its outline reckoned as it was laid")
                    self.assertNotIn("added", shape, "no patch")
                if way == "lobe":
                    self.assertEqual(len(shape["added"]), 1)
                self.assertGreater(world["great"]["p1"]["area"], 24 * 16, "its own growth never asks it designed again")

    def test_the_ways_in_order_and_designed_again_only_when_none_did(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world, estate = self.ground(keeper, "band")
            with mock.patch.object(keeper, "_grow_great", return_value=False), \
                    mock.patch.object(keeper, "_add_annex", return_value=None) as annex, \
                    mock.patch.object(keeper, "_move_great", return_value=False) as move:
                self.assertFalse(keeper._enlarge_great(world, estate, "full", "2026-12-02T00:00:00+00:00", 50))
            annex.assert_called_once()
            self.assertEqual([c.kwargs["own_land"] for c in move.call_args_list], [False, True])
            self.assertEqual(world["great"]["p1"]["redo"]["want"], 50, "the last way: designed again, at the next growth")
            with mock.patch.object(keeper, "_grow_great", return_value=True):
                world["great"]["p1"].pop("redo")
                self.assertTrue(keeper._enlarge(world, estate, "full", "2026-12-02T00:00:00+00:00"))
            self.assertNotIn("redo", world["great"]["p1"])

    def test_laid_as_large_as_its_outline_needs(self) -> None:
        from personalized_agent.agent import playgreat as great
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            world["zones"] = []
            region = world["regions"][0]
            shape = {"kind": "band", "seed": 1.6}
            parts = [{"id": "a", "w": 12, "h": 12}]
            box = keeper._great_box_for_shape(world, {"id": "p1", "name": "Orchard Fair"}, parts, region, (-20, -15, 30, 20),
                                              shape)
            self.assertEqual(box[:2], (-20, -15), "its corner where it was")
            self.assertGreaterEqual(len(great.shape_tiles(shape, box)), great.GREAT_AREA_LEAST, "its outline, not its box")
            world["zones"] = [{"id": "zX", "kind": "garden", "region": region["id"], "x": 12, "y": -15, "w": 8, "h": 8}]
            self.assertEqual(keeper._great_box_for_shape(world, {"id": "p1"}, parts, region, (-20, -15, 30, 20), shape),
                             (-20, -15, 30, 20), "no free ground: as it was")

    def test_full_by_its_open_ground_and_the_page_draws_it_the_same(self) -> None:
        source = (support.ROOT / "personalized_agent" / "agent" / "playworld.py").read_text(encoding="utf-8")
        self.assertNotIn("self.clock()", source, "a keepsake with no room: enlarged, never an error")
        self.assertIn("floor -= self._great_parts_tiles(world, zone)", source)
        js = (WEB / "play-regions.js").read_text(encoding="utf-8")
        self.assertIn('const PLAY_OPEN_ENDED = ["rect", "band", "parallelogram"];', js)
        self.assertEqual(great_open_ended(), ("rect", "band", "parallelogram"))
        self.assertIn("playBlobHas((x + 0.5 - a[0]) / a[2] * 2 - 1, (y + 0.5 - a[1]) / a[3] * 2 - 1, (seed + 1.7 * (i + 1)) % 6.283)", js)

    def test_the_page_and_the_code_lay_the_same_tiles(self) -> None:
        import shutil
        import subprocess
        if not shutil.which("node"):
            self.skipTest("node is not installed")
        from personalized_agent.agent import playgreat as great
        js = (WEB / "play-regions.js").read_text(encoding="utf-8")

        def cut(name):
            start = js.index(f"function {name}(")
            depth, at = 0, js.index("{", js.index(")", start))
            for i in range(at, len(js)):
                depth += {"{": 1, "}": -1}.get(js[i], 0)
                if depth == 0:
                    return js[start:i + 1]
        shapes_ = [{"kind": "band", "seed": 1.6, "box": [0, 0, 20, 12]},
                   {"kind": "ellipse", "seed": 0.4, "box": [0, 0, 20, 12], "added": [[4, 10, 12, 8]]},
                   {"kind": "parallelogram", "seed": 2.0, "box": [2, 1, 16, 10], "added": [[15, 3, 7, 6]]}]
        box = (0, 0, 24, 20)
        script = ('const PLAY_OPEN_ENDED = ["rect", "band", "parallelogram"];\nfunction playShapeHasPoly() { return null; }\n'
                  + cut("playShapeHas") + "\n" + cut("playBlobHas") + "\n"
                  + f"const shapes = {json.dumps(shapes_)};\n"
                  + "console.log(JSON.stringify(shapes.map((s) => { const out = []; for (let y = 0; y < 20; y += 1) "
                    "for (let x = 0; x < 24; x += 1) if (playShapeHas(s, [0, 0, 24, 20], x, y)) out.push([x, y]); return out; })));")
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        page = json.loads(done.stdout.strip().splitlines()[-1])
        for shape, tiles in zip(shapes_, page):
            self.assertEqual({tuple(t) for t in tiles}, great.shape_tiles(shape, box), shape["kind"])


class ABuiltLandsWildTests(unittest.TestCase):
    def test_sparse_far_from_places_and_a_streets_things_by_a_road_only(self) -> None:
        """2026-12-02: a launch site's open pavement thick with hydrants, bins and robots the further from places -
        "可以的" to a built land's own sparse wild and a street's things by a road only."""
        js = (WEB / "play-regions.js").read_text(encoding="utf-8")
        self.assertIn("const wild = PLAY_WILD[region.biome] || PLAY_BUILT_WILD[region.biome];", js)
        self.assertIn("if (!byRoad && PLAY_STREET_THINGS.has(name)) name = \"\";", js)
        table = js[js.index("const PLAY_BUILT_WILD = {"):js.index("};", js.index("const PLAY_BUILT_WILD = {"))]
        for land in ("scifi", "city"):
            self.assertIn(f"  {land}: {{", table)
        self.assertNotIn("uHydrant", table)
        self.assertNotIn("uTrash", table)
        for thick in re.findall(r"thick: ([0-9.]+)", table):
            self.assertLessEqual(float(thick), 0.04, "as thin far as near")

    def test_each_land_its_own_way(self) -> None:
        """2026-12-02: "每个不同的地形有不同的风格，有的是野外变密的，有的是随机出现的，有的是有特殊规则的"."""
        import shutil
        import subprocess
        if not shutil.which("node"):
            self.skipTest("node is not installed")
        js = (WEB / "play-regions.js").read_text(encoding="utf-8")

        def cut(head):
            a = js.index(head)
            depth = 0
            for i in range(js.index("{", a), len(js)):
                depth += {"{": 1, "}": -1}.get(js[i], 0)
                if depth == 0:
                    return js[a:i + 1]
        script = (cut("function playHash(") + "\nconst PLAY_WILD_FROM = 6;\n" + cut("const PLAY_LAND_STYLE = {") + ";\n"
                  + cut("function playStyledThing(") + """
const out = {};
for (const land of Object.keys(PLAY_LAND_STYLE)) {
  const near = [], far = [], tiles = [];
  for (let y = 0; y < 120; y += 1) for (let x = 0; x < 160; x += 1) {
    const a = playStyledThing(PLAY_LAND_STYLE[land], x, y, 0), b = playStyledThing(PLAY_LAND_STYLE[land], x, y, 14);
    if (a) near.push(a);
    if (b) { far.push(b); tiles.push([x, y, b]); }
  }
  out[land] = { near: near.length, far: far.length, kinds: [...new Set(far)], tiles };
}
console.log(JSON.stringify(out));""")
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        got = json.loads(done.stdout.strip().splitlines()[-1])
        area = 160 * 120
        for land in ("christmas", "halloween", "castle", "ruins"):
            self.assertGreater(got[land]["far"], got[land]["near"] * 1.3, f"{land}: a wood or rocks thicker far")
        for land in ("farmland", "botanical", "graveyard", "zoo", "chinese", "wasteland"):
            self.assertEqual(got[land]["far"], got[land]["near"], f"{land}: alike near and far")
        for land, one in got.items():
            self.assertLess(one["far"] / area, 0.2, f"{land}: never thick")
        graves = {(x, y) for x, y, kind in got["graveyard"]["tiles"] if kind.startswith("grave")}
        self.assertTrue(any((x + 2, y) in graves and (x, y + 2) in graves for x, y in graves), "graves in rows and columns")
        crops = [(x, y) for x, y, kind in got["farmland"]["tiles"] if kind in ("berryBush", "orangeFruit", "townSprout")]
        self.assertTrue(any((x + 1, y) in set(crops) for x, y in crops), "crops side by side in a row")
        fences = sum(1 for _x, _y, kind in got["zoo"]["tiles"] if kind.startswith("fence"))
        animals = sum(1 for _x, _y, kind in got["zoo"]["tiles"] if kind not in ("fence", "fence2", "townTree", "bush", "owl"))
        self.assertGreater(fences, animals, "an enclosure: a fence round a few")
        self.assertIn("lantern", js[js.index("const PLAY_STREET_THINGS"):js.index("]);", js.index("const PLAY_STREET_THINGS"))])
        self.assertIn("} else if (PLAY_LAND_STYLE[region.biome]) {", js)


def great_open_ended():
    from personalized_agent.agent import playgreat as great
    return great.OPEN_ENDED


class ALandRiddenAcrossTests(unittest.TestCase):
    def test_places_far_apart_in_one_land_are_joined_by_a_line(self) -> None:
        land = {"id": "r1", "biome": "meadow"}
        zones = [{"id": "z1", "x": 0, "y": 0, "w": 10, "h": 6, "region": "r1"},
                 {"id": "z2", "x": 80, "y": 40, "w": 10, "h": 6, "region": "r1"}]
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            lines = keeper._local_lines({"zones": zones, "projects": []}, [land])
        self.assertTrue(lines and lines[0]["whole_land"])
        self.assertEqual(lines[0]["places"], ["z1", "z2"])


class MusicAsItSoundsTests(unittest.TestCase):
    def test_every_track_measured_and_the_tight_loop_never_calm(self) -> None:
        self.assertEqual(set(pw.TRACK_MEASURES), set(pw.TRACKS))
        for name, (notes, loud) in pw.TRACK_MEASURES.items():
            pace = re.search(r" - (?:very )?(slow|steady|busy)\b", pw.TRACKS[name]).group(1)
            self.assertEqual(pace, "busy" if notes > 3 else "steady" if notes >= 2 else "slow", name)
        self.assertIn("never a calm place", pw.TRACKS["just-saying-tho"])
        self.assertIn("NOT calm", pw.TRACKS["calm-loop"])
        sound = (WEB / "play-sound.js").read_text(encoding="utf-8")
        cafe = re.search(r"\n  cafe: \{ tempo: (\d+)", sound)
        self.assertLess(int(cafe.group(1)), 80, "a tea house's own tune is slow")


class PrivateScreensNeverHungTests(unittest.TestCase):
    def test_mail_social_job_and_accounts_but_not_their_own_work(self) -> None:
        for said in ("Gmail Inbox (29,100)", "the LinkedIn feed", "a Greenhouse job application", "微信聊天窗口",
                     "online banking"):
            self.assertTrue(pw.private_screen({"what": said}), said)
        for said in ("The sidebar chat of the agent", "a news feed of releases", "A CV paper on detection",
                     "a terminal running tests"):
            self.assertFalse(pw.private_screen({"what": said}), said)

    def test_one_hung_before_is_taken_down(self) -> None:
        world = {"items": [{"id": "i1", "shot": "shot-i1.jpg", "shot_what": "Gmail inbox open"},
                           {"id": "i2", "shot": "shot-i2.jpg", "shot_what": "their figure"}]}
        self.assertEqual(pw.PlayWorld._private_taken_down(world), 1)
        self.assertNotIn("shot", world["items"][0])
        self.assertIn("shot", world["items"][1])


class PicturesFromTheirFilesTests(unittest.TestCase):
    def test_a_folder_is_drawn_as_its_tree_and_a_text_as_its_lines(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "replication"
            (root / "code").mkdir(parents=True)
            (root / "__pycache__").mkdir()
            (root / "code" / "run.py").write_text("print('made up')\n", encoding="utf-8")
            (root / "README.md").write_text("# A made-up package\n\nData and code.\n", encoding="utf-8")
            tree = playfind._tree_of(root)
            self.assertIn("code/", tree)
            self.assertFalse(any("__pycache__" in line for line in tree))
            self.assertTrue(playfind.from_file(root, Path(folder) / "tree.png"))
            self.assertTrue(playfind.from_file(root / "README.md", Path(folder) / "text.png"))

    def test_their_files_are_offered_by_name_from_the_projects_folders(self) -> None:
        asked = []
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder, files=lambda words, task: asked.append((words, task)) or [
                {"path": str(Path(folder) / "pkg" / "README.md")}])
            found = keeper._their_files("replication package", "p1")
        self.assertEqual(asked, [("replication package", "p1")], "the card's words and the project it is of")
        self.assertEqual([one["kind"] for one in found], ["file", "folder"])
        self.assertTrue(all(one["id"].startswith("file-") for one in found))

    def test_found_by_their_names_in_the_folders_no_file_opened(self) -> None:
        """The local index gone (the user, 2026-11-22: "remove it"): a project's folders looked through for files
        whose NAME holds the card's words - the most words first; never a folder a walk leaves alone, nor a secret."""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "replication"
            for one in ("code", "__pycache__", ".git", "docs"):
                (root / one).mkdir(parents=True)
            (root / "docs" / "replication_package_notes.md").write_text("made up", encoding="utf-8")
            (root / "code" / "package_build.py").write_text("print('made up')", encoding="utf-8")
            (root / "__pycache__" / "replication_package.pyc").write_bytes(b"\0")
            (root / ".git" / "replication_package").write_text("x", encoding="utf-8")
            (root / "replication_package_token.txt").write_text("x", encoding="utf-8")
            (root / "unrelated.txt").write_text("replication package, inside only", encoding="utf-8")
            found = [Path(one["path"]).name for one in pw.names_in([root], "a picture of the replication package")]
            self.assertEqual(found, ["replication_package_notes.md", "package_build.py"])
            self.assertEqual(pw.names_in([root], "the picture"), [], "no word that finds a file by its name")
            self.assertEqual(len(pw.names_in([root], "replication package", most=1)), 1)
            self.assertEqual(pw.files_by_name(None, None, None, "replication", "p1"), [], "no places: nothing")


class TheFeelingOfTheirFieldTests(unittest.TestCase):
    def test_the_field_is_searched_their_words_known_to_the_guard(self) -> None:
        said = {muse.TASK_LAND_CHECK: {"switch": True, "mood": "Steady days; their field in a storm.",
                                       "fields": [{"field": "AI", "events": "A big release.", "feeling": "turmoil"}],
                                       "land": {"theme": "water", "scene": "misty_lake", "land_name": "Still Water",
                                                "why": "w"}}}
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder, said, feelings=lambda s, u: {"their_feelings": ["one more bug"] * 5,
                                                                    "their_rhythm": ["d"] * 4})
            world = keeper.world()
            world["tasks"] = {"t1": {"title": "A made-up model", "day_minutes": {"2026-11-02": 200}}}
            keeper._land_check(world, "2026-11-08T00:00:00")
            [first] = keeper.models.asked
        self.assertTrue(first.builtin_web, "the field's events searched")
        self.assertIsNotNone(first.web_guard, "their words known to the search's guard")
        # 2026-11-20: "搜索检查只查密码邮箱之类，项目名人名都不拦" - only what is secret stopped.
        self.assertIsNone(first.web_guard.check_query("A made-up model news"), "names let through")
        self.assertIsNotNone(first.web_guard.check_query("mail someone@example.org"), "a mail address stopped")
        self.assertIn("A made-up model", first.messages[0]["content"], "what their days went to")
        self.assertEqual(world["moods"][-1]["fields"][0]["field"], "AI")
        self.assertIn("FIELD", first.system)
        self.assertIn("never a reason to switch", first.system)

    def test_no_theme_or_scene_is_counted_or_pushed(self) -> None:
        """2026-11-24: a land is a main theme of their life - its look what fits; no scene told how often it was one."""
        text = muse.scenes_told()
        self.assertIn("autumn_valley", text)
        self.assertNotIn("never used", text)

    def test_the_themes_call_is_told_how_often_each_was_chosen(self) -> None:
        self.assertIn("themes_used_before", pw.THEMES_SYSTEM)


class TheWayThroughInTimeTests(unittest.TestCase):
    def test_a_rooms_things_in_the_order_their_cards_were_first_worked_on(self) -> None:
        world = {"work_trees": {"t1": [{"id": "c1", "first": "2026-10-05"}, {"id": "c2", "first": "2026-10-01"},
                                       {"id": "c3"}]},
                 "items": [{"id": "i1", "zone": "z1", "card": "c1"}, {"id": "i2", "zone": "z1", "card": "c2"},
                           {"id": "i3", "zone": "z1", "card": "c3"}, {"id": "i4", "zone": "z1", "card": "c2"}],
                 "zones": [{"id": "g", "great": "p1"}, {"id": "a", "in_great": "p1", "days": ["2026-10-09"]},
                           {"id": "b", "in_great": "p1", "days": ["2026-10-02"]}]}
        routes = pw.PlayWorld.routes(world)
        self.assertEqual(routes["rooms"]["z1"], ["i2", "i1", "i3"], "by when first worked on; a card once")
        self.assertEqual(routes["grounds"]["g"], ["b", "a"], "a project's parts as they began")
        play = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn('{ name: "routes", h: 1.3, near: true, draw: (v) => playRoutesDraw(v.size) }', play)
        self.assertIn("ITS WAY THROUGH, AS IT WAS LIVED", muse.ROOM_SYSTEM)


class TheSidePanelTests(unittest.TestCase):
    def test_over_the_whole_screen_and_back(self) -> None:
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        self.assertIn('id="side-full"', notes)
        self.assertIn("/api/notifications/panel_full", notes)
        routes = (support.ROOT / "personalized_agent" / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertIn('@route("POST", "/api/notifications/panel_full")', routes)
        desktop = (support.ROOT / "personalized_agent" / "ui" / "desktop.py").read_text(encoding="utf-8")
        self.assertIn("never docked meanwhile", desktop)
        self.assertIn("no width of it kept", desktop)

    def test_its_edge_is_taken_where_it_is_seen_whatever_the_zoom(self) -> None:
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-grip { position: fixed; left: 0; top: 0; bottom: 0; width: calc(12px / var(--side-zoom, 1));",
                      css)
        # 2026-11-20: "放在白色线的中间，就应该变成缩放的形状" - as far again outside the line, a strip of the desktop's own
        desktop = (support.ROOT / "personalized_agent" / "ui" / "desktop.py").read_text(encoding="utf-8")
        self.assertIn("SIDE_EDGE_OUTSIDE = 3", desktop)
        self.assertIn("app_window.edge_strip_titled(self._notes_titles(), handle, self.SIDE_EDGE_OUTSIDE)", desktop)
        self.assertIn('strip.bind("<ButtonPress-1>", lambda _event: DesktopAgent._side_edge_pressed(self))', desktop)


class ANewMainThemeOpensANewLandTests(unittest.TestCase):
    def test_the_lands_age_is_in_the_worlds_days(self) -> None:
        """2026-11-20: "你现在怎么样会换场景主题，我看我上个生成的世界好像一直没换" - the first land kept the clock's day it
        was made, so a September stretch was always before it; its look (2026-11-24) counts from its own first day."""
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            land = world["regions"][0]
            land.update(scene="autumn_valley", made="2026-11-19T21:13:00+00:00", starter=False, days=["2026-08-31", "2026-09-14"])
            land.pop("closed", None)
            self.assertEqual(keeper._land_check_due(world, "2026-09-15T00:00:00"), "2026-08-31")
            self.assertIsNone(keeper._land_check_due(world, "2026-09-14T00:00:00"), "fourteen days: not yet")
            land.pop("days")
            self.assertEqual(keeper._land_check_due(world, "2026-09-28T00:00:00"), world["drawn_from"][:10],
                             "made after these days: from where the world was drawn")
            world["regions"].append({"id": "r9", "scene": "autumn_valley", "district_of": "t1",
                                     "made": "2026-11-20T01:00:00+00:00"})
            self.assertIs(keeper._land_now(world), land, "a project's own land is not the main theme's")

    def test_the_first_land_opened_keeps_its_days(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            keeper._open_outside(world, {"scene": "autumn_valley", "land_name": "A valley", "why": "w",
                                         "since": "2026-08-31", "until": "2026-09-14"}, "2026-11-19T21:13:00+00:00")
            self.assertEqual(world["regions"][0]["days"], ["2026-08-31", "2026-09-14"])


class LandsChangeOnlyForAMainThemeTests(unittest.TestCase):
    def test_fifteen_days_and_a_small_swing_is_no_change(self) -> None:
        """2026-11-24: "only significant topic change 才变land ... land expansion 每15天做一个check是否变化。没有就等下一个
        15天" - it was "每隔1天就允许变化" and "心情小起伏也行" (2026-11-20)."""
        self.assertEqual(muse.LAND_CHECK_DAYS, 15)
        self.assertFalse(hasattr(muse, "MOOD_LAND_DAYS"))
        self.assertNotIn("A SMALL SWING COUNTS TOO", muse.LAND_CHECK_SYSTEM)
        self.assertIn("SIGNIFICANT change", muse.LAND_CHECK_SYSTEM)
        self.assertIn("when in doubt, false", muse.LAND_CHECK_SYSTEM)


class TheLibraryOfPiecesTests(unittest.TestCase):
    """2026-11-20: "画过的大型控件也添加描述，作为一个之后可以复用的东西"; "所有的大型，小型控件，都应该可以build on top of"."""

    def test_a_piece_is_kept_and_used_again_without_a_call(self) -> None:
        from personalized_agent.agent import playpieces as pieces
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            zone = keeper._add_zone(world, "garden", "A garden", "w", "2026-10-01")
            keeper.save(world)
            spec = {"outline": "ellipse", "bridges": 1, "boats": 3, "boat": "swan", "name": "Swan Lake", "why": "w"}
            keeper._keep_piece({"kit": "water", "w": 4, "h": 3, "what": "A lake with swan boats"}, spec, "2026-10-02")
            shelf = keeper._made_library()["pieces"]
            self.assertIn("swan_lake", shelf)
            self.assertIn("swan boats", pieces.pieces_told(keeper._made_library()))
            fx, fy = zone["x"], zone["y"] + 1
            made = keeper._build_pieces(zone["id"], [{"kit": "water", "what": "a lake", "x": fx, "y": fy, "w": 5, "h": 4,
                                                      "use": "swan_lake"}], "2026-10-03")
            self.assertEqual(made, 1)
            self.assertEqual(keeper.models.asked, [], "used again as it was: no call")
            piece = next(i for i in keeper.world()["items"] if i.get("kind") == "piece")
            self.assertEqual((piece["w"], piece["h"], piece["used"], piece["interact"]), (4, 3, "swan_lake", "ride"))

    def test_asked_pieces_and_things_keep_what_they_build_on(self) -> None:
        from personalized_agent.agent import playmade
        from personalized_agent.agent import playpieces as pieces
        asked = pieces.read_asked({"pieces": [{"kit": "stack", "what": "a taller tower", "x": 0, "y": 0, "w": 3, "h": 3,
                                               "base": "clock_tower", "change": "a storey more"}]},
                                  ["......"] * 6, 0, 0, set(), 2)
        self.assertEqual((asked[0]["base"], asked[0]["change"]), ("clock_tower", "a storey more"))
        library = {"items": {"red_lamp": {"description": "a lamp", "size": [1, 1], "svg": "<svg/>"}}}
        made = playmade.read_asked({"make": [{"kind": "thing", "name": "blue lamp", "description": "a blue one",
                                              "w": 1, "h": 1, "base": "red_lamp", "change": "blue"}]}, library,
                                   lambda name: False)
        self.assertEqual(made[0]["base"], "red_lamp")
        self.assertEqual(playmade.bases_of(made, library)["red_lamp"]["svg"], "<svg/>")
        self.assertIn("build on", pieces.room_pieces_note({}).lower())

    def test_boats_are_read_and_drawn_round_their_water(self) -> None:
        from personalized_agent.agent import playpieces as pieces
        self.assertEqual(pieces.boats_of({"boats": 9, "boat": "swan"}, 0), {"boats": pieces.BOATS_MOST, "boat": "swan"})
        self.assertEqual(pieces.boats_of({"boats": 2, "boat": "submarine"}, 0)["boat"], "rowboat")
        self.assertEqual(pieces.boats_of({}, 0), {})
        play = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn("function playBoatsDraw(item, size, now)", play)
        self.assertIn("play.ride = { piece: item, at: performance.now(), boat: true };", play)


class StationsAndPlacesTests(unittest.TestCase):
    def test_a_place_id_let_go_is_never_given_again(self) -> None:
        world = {"zones": [{"id": "z1"}, {"id": "z2"}, {"id": "z3"}]}
        self.assertEqual(pw.new_zone_id(world), "z4")
        world["zones"] = [{"id": "z1"}]
        self.assertEqual(pw.new_zone_id(world), "z5")

    def test_a_station_ground_is_the_codes_and_its_line_stops_there(self) -> None:
        self.assertIn("terminal", pw.ZONE_KINDS)
        self.assertIn("terminal", pw.CODE_KINDS)
        self.assertIn("terminal", places.OUTDOOR)
        act = (WEB / "play-act.js").read_text(encoding="utf-8")
        self.assertIn("one.zone.terminal_of === `${land.region.id}:${runs}`", act)
        self.assertIn("function playRideBetween(fromRegion, toRegion)", act)
        play = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn('playWords("Take the {0}, get off at {1}")', play)
        zh = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        self.assertEqual(zh["Take the {0}, get off at {1}"], "乘{0}，在{1}下车")
        self.assertIn("air", pw.PlayWorld.STATION_OF)

    def test_a_bus_keeps_to_the_roads(self) -> None:
        # The user, 2026-11-20: buses ran the way a plane flies - every bus on the roads alone, or none.
        act = (WEB / "play-act.js").read_text(encoding="utf-8")
        self.assertIn("function playRoadRoute(paths, a, b)", act)
        self.assertIn("function playRoadNear(paths, hx, hy)", act)
        # 2026-11-20: "我说的路不是能走的地面，而是真的道路" - streets: wide and paved.
        self.assertIn("route = playRoadRoute(streets, a, b);", act)
        self.assertIn("onRoad ? (x, y) => streets.has(`${x},${y}`)", act)
        self.assertIn('const PLAY_PAVED = new Set(["asphalt", "paving", "pavement2", "cobble", "cobble2", "stone"]);', act)
        self.assertNotIn("if (!one.wide) continue;", act, "a tile wide is a street too, paved")
        self.assertIn("if (!leg && (afloat || onRoad)) { line.none = true; break; }", act)

    def test_each_road_its_edge_and_the_play_button_its_switch(self) -> None:
        # 2026-11-20: "还是一团" - a road told from paved ground; "play 的按钮要根据是否on /off 变色".
        play = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn('if (apart(wx, wy - 1)) context.fillRect(tx * 16, ty * 16, 16, 2);', play)
        self.assertIn("return along(wx, wy, mine, across) && along(nx, ny, theirs, across);", play,
                      "two roads side by side apart too - not where one runs into the other (2026-11-21, a T)")
        self.assertIn('button?.setAttribute("data-power", playPowered() ? "on" : "off");', play)
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        self.assertIn('#side-play-open[data-power="on"] { color: #3fb950; }', css)
        self.assertIn('#side-play-open[data-power="off"]', css)

    def test_no_fringe_on_a_road_dragging_lays_nothing_a_bus_turns_square(self) -> None:
        # 2026-11-20: a jagged strip beside a road; "view很大的时候 ... 拖动还是卡"; "bus ... 应该是拐直角弯的".
        regions = (WEB / "play-regions.js").read_text(encoding="utf-8")
        # 2026-11-24: a wider way on a road already its stuff over it (playRoadTileTake), still not widened there.
        self.assertIn("      if (paths.has(`${x},${y}`)) { playRoadTileTake(paths, `${x},${y}`, road); continue; }\n"
                      "      for (let dy = 0; dy < w; dy += 1) {", regions.replace("\r", ""))
        play = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn("const moving = playMoving() || (play.lastLook && performance.now() - play.lastLook < 400);", play)
        act = (WEB / "play-act.js").read_text(encoding="utf-8")
        self.assertIn("leg = onRoad ? playSquareLeg(leg) :", act)
        self.assertIn('if (ok && line.kind !== "road") pts.splice(0, pts.length, ...playRounded(pts, ok));', act)

    def test_roads_one_or_apart_never_glued(self) -> None:
        # 2026-11-20: "路都黏在一块了"; "你的路的seperation能不能clean, 你现在几条路放一起就和一条路一样".
        regions = (WEB / "play-regions.js").read_text(encoding="utf-8")
        self.assertIn("const PLAY_ROAD_BESIDE = 4;", regions)
        self.assertIn("(paths && paths.beside && paths.beside.has(key) ? PLAY_ROAD_BESIDE : 0)", regions)
        self.assertIn("paths.beside = paths.beside || new Set();", regions)

    def test_a_hall_on_a_great_ground_is_the_place_one_is_in(self) -> None:
        # 2026-11-20: "这个房间里的东西好像没法交互" - the ground, found first, was taken for where one stood.
        play = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn("if (tx >= fx && tx < fx + fw && ty >= fy && ty < fy + fh && fw * fh < zoneArea) { zone = one; zoneArea = fw * fh; }", play)
        self.assertNotIn("const zone = play.world.zones.find((one) => {", play)

    def test_the_view_follows_every_ride(self) -> None:
        # 2026-11-20: "有些交通工具，agent坐上去了之后，没有自动追踪agent的位置".
        play = (WEB / "play.js").read_text(encoding="utf-8")
        act = (WEB / "play-act.js").read_text(encoding="utf-8")
        self.assertIn("play.me.x = p.x; play.me.y = p.y;\n        if (typeof playActMeOn", play, "a drawn track's car carries the walker")
        self.assertEqual(play.count("play.lookAt = null;                        // the view on the walker again"), 2)
        self.assertIn("  play.lookAt = null;\n  if (play.pan) play.pan.clear();", act)

    def test_the_view_moves_faster_with_shift(self) -> None:
        # 2026-11-20: "wasd 移动view的时候按住shift也可以加速".
        play = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn("const speed = PLAY_PAN_SPEED * (play.running ? PLAY_PAN_FAST : 1)", play)
        self.assertIn("play.running = event.shiftKey;", play)

    def test_signs_lifted_once_for_the_world_not_each_frame(self) -> None:
        # 2026-11-20: "这里四个牌子我移动view的时候会不停闪"; "上下移动会闪，左右不会".
        play = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn("if (!play.signLifts || play.signLifts.key !== sizeKey || play.signLifts.signs !== signs) {", play)
        self.assertIn("const all = signs.map((sign) => ({ sign, x: Math.round(sign.at[0] * size), y: Math.round(sign.at[1] * size) }))", play)

    def test_play_switched_off_loads_nothing_and_is_dark(self) -> None:
        # 2026-11-20: "play要有一个开关 ... 关掉，这样play就不加载，不占资源，我切换play panel就是全黑的".
        play = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn('if (play.off) { playNote("opened switched off: nothing loaded"); return; }', play)
        self.assertLess(play.index('if (play.off) { playNote("opened switched off'), play.index("await playLoadSheets();"),
                        "off: returns before anything is loaded")
        self.assertIn("function playUnload() {", play)
        self.assertIn("if (!play.on || play.off || !play.map || !play.ctx) return;", play)
        self.assertIn('data-play-power', play)
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        # 2026-11-20: "你这个按钮和原来关机的放在一个位置不就行了" - the one switch, in its place, on the dark.
        self.assertIn(".side-play.off .side-play-zoom > :not([data-play-power]) { display: none !important; }", css)
        self.assertNotIn("side-play-power-on", play)
        zh = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        self.assertEqual(zh["Turn Play on"], "打开 Play")

    def test_clouds_birds_and_motes_stay_where_they_are_in_the_world(self) -> None:
        # 2026-11-20: "你这些云是根据view算的（包括飞鸟也是）我移动view 云也会跟着移".
        play = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn("const ax = playHash(gx, gy, 500 + k) * P, ay = playHash(gx, gy, 600 + k) * P;", play)
        self.assertIn('if (biome !== "skycity") return;', play)
        self.assertNotIn("cx = x0 - 6 + ((k * 13.7", play, "no cloud placed by the view")
        act = (WEB / "play-act.js").read_text(encoding="utf-8")
        self.assertIn("const [fx, fy] = playActScreen((flock.x || 0) + gone, flock.y || 0);", act)
        self.assertNotIn("flock.y * canvas.height", act, "no bird placed by the screen")

    def test_arrows_dense_each_way_its_own_colour(self) -> None:
        # 2026-11-20: "道路地上的箭头可以密集一点，并且不同path用不同颜色，我刚刚说的不密只是说牌子不密".
        # (the rooms' every-second-step arrows gone 2026-11-21: "屋内的就不要箭头好了" - the road's kept)
        play = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn("for (let k = 2; k < path.length - 2; k += 3) {", play)
        self.assertIn("PLAY_ARROW_COLOURS[(one.c || 0) % PLAY_ARROW_COLOURS.length];", play)
        self.assertIn("if (taken.has(`${x},${y}`)) return;", play)

    def test_outside_the_road_of_their_life_has_arrows_and_sparser_signs(self) -> None:
        regions_js = (WEB / "play-regions.js").read_text(encoding="utf-8")
        # Sparser (the user, 2026-11-20): the post by the place a road leads to first, then one every 24 tiles.
        self.assertIn("const PLAY_POST_EVERY = 24, PLAY_POST_APART = 10;", regions_js)
        self.assertLess(regions_js.index("postBeside(route, route.length - 3, one, from);"),
                        regions_js.index("for (let k = 12; k < route.length - 12; k += PLAY_POST_EVERY)"))
        self.assertIn("return { order, follows, posts, routes };", regions_js)
        play = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn("for (const path of (map.life && map.life.routes) || [])", play)


class RealmsAndCitiesTests(unittest.TestCase):
    """2026-11-20: "要加水下/海底类的主题场景，和天空/云端的主题场景，还有太空/宇宙的主题场景，加上专属音乐，房子，区块和特色装饰，
    交通工具"; "还要加城市主题，里面有常见建筑"; "所有交通工具设置的时候要考虑场景适配性"; "不同主题之间的交通连接和衔接隔断也要model
    根据场景适配性判断"."""

    def test_each_realm_a_theme_with_its_own(self) -> None:
        sound = (WEB / "play-sound.js").read_text(encoding="utf-8")
        regions_js = (WEB / "play-regions.js").read_text(encoding="utf-8")
        for theme in ("undersea", "sky", "cosmos", "city"):
            for scene in muse.SCENE_THEMES[theme][1]:
                self.assertIn(scene, muse.SCENE_OWN, scene)
                self.assertIn(f"\n  {scene}: {{ tempo:", sound, scene)
        for edge in ("coralreef", "kelp", "cloudbank", "starfield"):
            self.assertIn(edge, muse.EDGE_KINDS)
            self.assertIn(f"  {edge}: {{ ground:", regions_js)
        materials = json.loads((WEB / "play" / "materials.json").read_text(encoding="utf-8"))
        for floor in ("coral_sand", "pearl_shell", "moon_dust", "star_glass"):
            self.assertIn(floor, materials["floors"])
        for wall in ("cloud_puff", "hull_plate", "shell"):
            self.assertIn(wall, materials["walls"])

    def test_a_land_of_a_realm_keeps_its_own_in_its_look(self) -> None:
        region = {"look": "Low domes."}
        pw.PlayWorld._land_own(region, "moon_base")
        self.assertIn("solar panels", region["own"])
        self.assertIn("Its own:", region["look"])

    def test_every_vehicle_to_its_scene_and_each_realm_reached_by_its_own(self) -> None:
        lands = [{"id": "r1", "biome": "meadow"}, {"id": "r2", "biome": "skycity"}, {"id": "r3", "biome": "underwater"},
                 {"id": "r4", "biome": "space"}]
        lines = muse.read_transport({"lines": [{"vehicle": "train", "stops": ["r1", "r2"]}]}, lands, [], None)["lines"]
        self.assertFalse([one for one in lines if one["vehicle"] == "train" and "r2" in one["stops"]], "no train in the sky")
        by = {one["vehicle"]: one["stops"] for one in lines}
        self.assertEqual((by.get("airship"), by.get("submarine"), by.get("spaceship")), (["r2", "r1"], ["r3", "r1"], ["r4", "r1"]))
        self.assertEqual(muse.local_lines([{"id": "a", "x": 0, "y": 0, "w": 4, "h": 4}, {"id": "b", "x": 90, "y": 0, "w": 4, "h": 4}],
                                          {"id": "r3", "biome": "underwater"})[0]["vehicle"], "submarine")
        act = (WEB / "play-act.js").read_text(encoding="utf-8")
        for look in ("submarine", "balloon", "rocket", "ufo"):
            self.assertIn(f"  {look}: {{ kind:", act)

    def test_how_two_lands_meet_is_the_models_judgement(self) -> None:
        lands = [{"id": "r1", "biome": "meadow"}, {"id": "r2", "biome": "skycity"}]
        joins = muse.read_transport({"joins": [{"from": "r1", "to": "r2", "how": "clouds", "why": "w"},
                                               {"from": "r1", "to": "r2", "how": "void"},
                                               {"from": "r1", "to": "r9", "how": "glass"},
                                               {"from": "r2", "to": "r1", "how": "lava"}]}, lands, [], None)["joins"]
        self.assertEqual([(j["from"], j["to"], j["how"]) for j in joins], [("r1", "r2", "clouds")])
        self.assertIn("HOW EACH TWO LANDS MEET", muse.transport_system())
        regions_js = (WEB / "play-regions.js").read_text(encoding="utf-8")
        self.assertIn("for (const one of (world.transport && world.transport.joins) || [])", regions_js)

    def test_a_city_has_its_own_buildings_on_ground_only_the_code_makes(self) -> None:
        self.assertEqual(set(pw.PlayWorld.CIVIC), {"mall", "apartments", "skyscraper", "hospital", "police", "fire"})
        self.assertIn("civic", pw.CODE_KINDS)
        self.assertIn("civic", places.OUTDOOR)


class TheLandMovesTests(unittest.TestCase):
    def test_water_clouds_stars_and_drift_in_sight_only_slowly_only_with_play_open(self) -> None:
        """2026-11-20: "水...能不能用动画做出流动感"; "云也会飘动（争取每个场景都有一些地形运动的元素）"; "低帧率就行";
        "所有动画都是只在play打开"; "只有视野内的才画流动"; "内陆湖的河流颜色和海水可以不一样"."""
        play = (WEB / "play.js").read_text(encoding="utf-8")
        # Zoomed out, the land holds still (2026-11-20: "view很大的时候(比如1/2个world), 整个地图很卡" - the motion layer
        # 43 of 55 ms a frame at a half).
        self.assertIn('if (v.scale >= 1) playMotionDraw(v.size, v.c0, v.c1, v.r0, v.r1); else play.motionSeen = false;', play)
        self.assertIn("const PLAY_MOTION_FPS = 6;", play)
        self.assertIn("if (!play.on) { play.motionTimer = null; return; }", play)
        self.assertIn('if (piece.startsWith("waterFresh")) {', play)
        regions_js = (WEB / "play-regions.js").read_text(encoding="utf-8")
        self.assertIn('waterFresh: ["rpg", 0, 0], waterFresh2: ["rpg", 1, 0],', regions_js)
        self.assertIn("!sea[i] && !shore[i] && !rim[i]", regions_js, "a river on its land only")


class PictureAddressesTest(unittest.TestCase):
    """Play's picture reader (2026-11-20): an address in any language is sent encoded; sites that refuse every
    program are never asked; a site that said "too many" or refused is left alone a while; one site asked at most
    every SPACING seconds."""

    def setUp(self) -> None:
        playfind._held_until.clear()
        playfind._asked_at.clear()

    def test_an_address_in_another_language_is_sent_encoded(self) -> None:
        self.assertEqual(playfind._ascii_address("https://zh.example.org/wiki/File:西瓜.jpg?q=中&r=%E4%B8%AD"),
                         "https://zh.example.org/wiki/File:%E8%A5%BF%E7%93%9C.jpg?q=%E4%B8%AD&r=%E4%B8%AD")
        self.assertTrue(playfind._ascii_address("https://例子.example/路").startswith("https://xn--"))

    def test_refusing_sites_never_asked_and_a_429_holds_the_site(self) -> None:
        sent = []

        def refuse(request, timeout=0):
            sent.append(request.full_url)
            raise playfind.urllib.error.HTTPError(request.full_url, 429, "Too many", {"Retry-After": "120"}, None)
        with mock.patch.object(playfind.urllib.request, "urlopen", refuse), \
                mock.patch.object(playfind, "SPACING", 0.0):
            self.assertIsNone(playfind._read("https://www.linkedin.com/in/someone"))
            self.assertIsNone(playfind._read("https://media.linkedin.com/a.png"))
            self.assertEqual(sent, [], "never asked")
            self.assertIsNone(playfind._read("https://images.example.org/a.png"))
            self.assertIsNone(playfind._read("https://images.example.org/b.png"))
        self.assertEqual(len(sent), 1, "left alone after its 429")
        self.assertTrue(all(one.isascii() for one in sent))

    def test_one_site_is_asked_in_turn(self) -> None:
        waited = []
        with mock.patch.object(playfind.time, "sleep", waited.append):
            self.assertTrue(playfind._wait_turn("one.example.org"))
            self.assertTrue(playfind._wait_turn("one.example.org"))
            self.assertTrue(playfind._wait_turn("two.example.org"))
        self.assertEqual(len(waited), 1)
        self.assertGreater(waited[0], 0)


class PlayLoadsLessAndSoonerTests(unittest.TestCase):
    """The user, 2026-11-20: "4个都做" - kept by distance, drawn as it is shown, drawn once and kept, the keeping off
    the page's thread."""

    def setUp(self):
        self.page = (WEB / "play.js").read_text(encoding="utf-8")
        self.regions = (WEB / "play-regions.js").read_text(encoding="utf-8")

    def test_what_is_far_from_the_view_is_let_go_of_and_freed(self):
        self.assertIn("const PLAY_KEEP_RING = 2, PLAY_PIECE_UNSEEN_MS = 120000;", self.page)
        self.assertIn("playLetGoFar(c0, c1, r0, r1, half);", self.page)
        self.assertIn("if (made) made.seenAt = performance.now();", self.page, "a piece drawn is kept")
        self.assertIn("playFree(play.svgPieces.get(oldest));", self.page)
        self.assertEqual(self.page.count("play.chunks.clear();"), 0, "every clearing frees first - only in playChunksClear")
        # each freed - or kept aside to stand in till it is drawn again (2026-11-23, "一闪一闪的"), freed then; a block
        # whose mark did not change kept as it is (2026-11-24, "你现在的play还是一闪一闪的": `same`)
        clear = self.page[self.page.index("function playChunksClear(keepShown = true, same = null) {"):]
        clear = clear[:clear.index("\n}\n")]
        self.assertIn("play.chunks.delete(key);", clear)
        self.assertIn("if (!keepShown) { playFree(one); continue; }", clear)
        self.assertIn("if (!keepShown) { for (const one of before.values()) playFree(one); before.clear(); }", clear)
        self.assertIn("if (before !== play.chunks.get(key)) playFree(before);", self.page, "its old one freed once drawn")
        self.assertIn("if (play.chunks) playChunksClear(false);", self.page, "all freed when Play lets go")

    def test_far_out_a_block_is_drawn_at_half_its_pixels(self):
        self.assertIn("canvas.width = canvas.height = PLAY_CHUNK * PLAY_TILE * (half ? 0.5 : 1);", self.page)
        self.assertIn("if (half) context.scale(0.5, 0.5);", self.page)
        self.assertIn("const far = scale < 0.5, half = scale < 1, map = play.miniBase;", self.page)

    def test_great_pieces_are_finer_than_tiles_but_cheaper_and_moving_parts_cropped(self):
        self.assertIn("const PLAY_FINE = 2, PLAY_FINE_COLOURS = 24;", self.page)
        self.assertIn("crop: true", self.page)
        self.assertIn("part.width * k, part.height * k", self.page)

    def test_a_block_drawn_is_kept_with_its_mark_and_read_back_off_the_thread(self):
        self.assertIn('const PLAY_CHUNK_KEPT_VERSION = 2, PLAY_CHUNK_DB = "play-blocks", PLAY_CHUNKS_STORED_MOST = 1500;', self.page)
        self.assertIn("read.result && read.result.mark === mark ? read.result.blob : null", self.page, "another mark: drawn anew")
        self.assertIn("createImageBitmap(blob)", self.page)
        self.assertIn("if (play.chunkIncomplete || (play.tilesLoading || 0) > 0) return;", self.page, "nothing half-drawn kept")
        self.assertIn("const state = playChunkFromStore(cx, cy, half);", self.page, "the ring round the view asks the store too")

    def test_a_block_drawn_another_way_is_drawn_anew_and_the_store_is_kept_small(self):
        # the drawing's own code in the mark: a change to it needs no number raised by hand
        self.assertIn("return `${PLAY_CHUNK_KEPT_VERSION}|${playChunkDrawing()}|${play.language", self.page)
        self.assertIn("for (const one of [playChunk, playChunkPaint, playTile, playWallTile, playLight, playThing, playFloorArt, playLayBlock,", self.page)
        self.assertIn("PLAY_CHUNKS_STORED_MOST = 1500", self.page)
        self.assertIn("setTimeout(playChunkStorePrune, 20000);", self.page)

    def test_the_keeping_is_a_workers_and_the_worker_is_ended_with_play(self):
        self.assertIn("const PLAY_KEEP_WORKER_SOURCE = `", self.page)
        self.assertIn("worker.postMessage({ key, mark, bitmap }, [bitmap])", self.page)
        self.assertIn("playKeepWorker.terminate();", self.page)
        self.assertNotIn("new Worker(\"", self.page, "started from its own text, no file of its own to serve")

    def test_zoomed_out_great_pieces_are_made_while_idle_and_never_while_the_view_moves(self):
        self.assertIn("if (play.scale < 1 && !playSvgPieceNow) {", self.page)
        self.assertIn("if (playMoving() || (play.lastLook && performance.now() - play.lastLook < 400)) {", self.page)
        self.assertIn("} while (waiting.size && deadline.timeRemaining() > 12);", self.page)

    def test_a_great_pieces_pictures_are_made_once_and_kept(self):
        # the user, 2026-11-20: "他们生成一次之后就保存成素材不就好了吗"
        self.assertIn("const storeKey = `piece|${item.id}|${shown}`, mark = playPieceMark(spec, shown);", self.page)
        self.assertIn("playPieceFromStore(storeKey, mark, made).then((found) => {", self.page)
        self.assertIn("worker.postMessage({ key: storeKey, mark, bitmaps, meta }, bitmaps);", self.page)
        self.assertIn("const PLAY_PIECES_KEPT = 400;", self.page, "far out every piece is in sight: 24 made them again and again")

    def test_far_out_nothing_holds_the_page_long_enough_to_break_the_music(self):
        # the user, 2026-11-20: "音乐在view最大的时候一卡一卡的"
        sky = (WEB / "play-sky.js").read_text(encoding="utf-8")
        self.assertIn("const block = laid.get(`${cx},${cy}`);", sky, "the night's lamps from blocks laid, none laid for them")
        self.assertNotIn("playBlock(play.map, cx, cy).deco", sky)
        self.assertIn("image.onload = () => playOneAtATime(() => done(image));", self.page)
        self.assertIn("const small = playChunk(cx, cy, false, true);", self.page, "the map's block drawn at its size, not read back")
        self.assertNotIn("small.toDataURL(", self.page)
        self.assertIn("const PLAY_MUSIC_AHEAD = 1.5;", (WEB / "play-sound.js").read_text(encoding="utf-8"))

    def test_laid_one_frame_and_drawn_the_next(self):
        # the user, 2026-11-24: "另外你那个play现在确实走路会一卡一卡的" - a block laid and painted a little each frame
        self.assertIn("function* playLaySteps(index, cx, cy) {", self.regions)
        self.assertIn("if (!laid && !playBlockSlice(map, cx, cy, enough)) {", self.page)
        self.assertIn("if (!playChunkSlice(cx, cy, half, enough)) {", self.page)

    def test_the_ways_found_are_kept_and_given_back_by_what_was_asked(self):
        self.assertIn("function playRouteFind(blocked, from, to, wobble, salt, paths) {", self.regions)
        self.assertIn("if (memo && memo.routes.has(key)) return memo.routes.get(key).map((one) => one.slice());", self.regions)
        self.assertIn("await playRouteMemoReady(play.area);", self.page)

    def test_the_lands_motion_lays_nothing(self):
        self.assertIn("function playCellIfLaid(map, x, y) {", self.regions)
        # its block found once a row of it, from the blocks laid only (2026-11-24, "走路会一卡一卡的")
        self.assertIn("lastBlock = map.laid ? map.laid.get(`${cx},${cy}`) || null : null;", self.page)
        self.assertIn("rowBlock = (map.laid && map.laid.get(`${bx},${by}`)) || null;", self.page)


class TheWayToTheNextMapTests(unittest.TestCase):
    """The user, 2026-11-20: "一个地图差不多我现在的量多一点之后就要设计next 图 ... 要有一个transition设计stage, 让模型设计一个
    美观的，酷炫的，意想不到的到其它地图的入口（在另一个地图也有对应的入口）"."""

    SVG = ('<svg xmlns="http://www.w3.org/2000/svg"><rect x="0" y="40" width="96" height="40" fill="#336"/>'
           '<circle cx="48" cy="40" r="20" fill="#9cf"/><rect x="40" y="60" width="16" height="20" fill="#222"/></svg>')

    def world_of_two_maps(self, keeper):
        world = keeper.world()
        first = world["regions"][0]
        first.pop("closed", None)
        world["regions"] += [{**first, "id": "r2", "name": "Harbour", "biome": "seaside", "area": "a1"},
                             {**first, "id": "r3", "name": "Sky Town", "biome": "skycity", "area": "a2", "from": None},
                             {**first, "id": "r4", "name": "Moon Dock", "biome": "space", "area": "a3", "from": None}]
        world["commutes"] = [{"from": "r2", "to": "r3", "tie": 0.5, "days": 4}, {"from": "r3", "to": "r4", "tie": 0.2}]
        keeper.save(world)

    def plan(self):
        return {"name": "The Whale Road", "why": "Made up.", "ends": [
            {"map": "a", "land": "r2", "name": "Whale's Mouth", "what": "A great blue whale, its mouth a harbour.",
             "going": "Down its throat like a slide.", "w": 9, "h": 1},
            {"map": "b", "land": "nowhere", "name": "Spout Garden", "what": "A fountain of cloud.", "going": "Up.",
             "w": 4, "h": 3}]}

    def test_a_map_holds_about_what_the_users_does_now_then_the_next_begins(self):
        from personalized_agent.agent import playregions as regions
        self.assertEqual(regions.AREA_REGIONS, 9, "about seven lands now, a little more, then a new map")

    def test_the_design_is_kept_to_one_end_in_each_map_and_a_size_that_can_be(self):
        lands_a, lands_b = [{"id": "r2"}], [{"id": "r3"}]
        kept = muse.read_crossing(self.plan(), lands_a, lands_b)
        self.assertEqual([e["map"] for e in kept["ends"]], ["a", "b"])
        self.assertEqual(kept["ends"][0]["w"], muse.CROSSING_W[1], "too wide: the most")
        self.assertEqual(kept["ends"][0]["h"], muse.CROSSING_H[0], "too low: the least")
        self.assertEqual(kept["ends"][1]["land"], "r3", "a land not of its map: its map's first")
        self.assertIsNone(muse.read_crossing({"ends": [{"map": "a", "what": "x"}]}, lands_a, lands_b), "one end: none")
        self.assertIn("no generic portals", muse.crossing_system())

    def test_each_map_after_the_first_is_joined_once_to_the_map_it_is_most_tied_to(self):
        with tempfile.TemporaryDirectory() as folder:
            said = {muse.TASK_CROSSING: self.plan(), pieces_task(): {"svg": self.SVG, "name": "End", "why": "x"}}
            keeper = keeper_in(folder, said)
            self.world_of_two_maps(keeper)
            self.assertEqual(keeper._design_crossings("2026-11-20"), 2, "a2 and a3, each joined once")
            world = keeper.world()
            ways = {(one["from"], one["to"]) for one in world["crossings"]}
            self.assertEqual(ways, {("a1", "a2"), ("a2", "a3")}, "a2 to a1 (most tied); a3 to a2")
            first = next(one for one in world["crossings"] if one["to"] == "a2")
            self.assertEqual([e["area"] for e in first["ends"]], ["a1", "a2"])
            self.assertTrue(all(e["spec"]["svg"] for e in first["ends"]), "each end drawn as a great piece")
            self.assertEqual(keeper._design_crossings("2026-11-21"), 0, "designed once")

    def test_not_kept_until_both_ends_are_drawn_and_let_be_after_its_tries(self):
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder, {muse.TASK_CROSSING: self.plan()})      # no picture comes back
            self.world_of_two_maps(keeper)
            for _ in range(pw.PlayWorld.CROSSING_TRIES_MOST + 1):
                self.assertEqual(keeper._design_crossings("2026-11-20"), 0)
            world = keeper.world()
            self.assertFalse(world.get("crossings"))
            self.assertEqual(world["crossing_tries"]["a2"], pw.PlayWorld.CROSSING_TRIES_MOST)

    def test_the_page_sets_each_end_by_its_land_and_goes_through_to_the_other(self):
        act = (WEB / "play-act.js").read_text(encoding="utf-8")
        self.assertIn("const at = playCrossingSpot(heart, end.w, end.h, map.crossings);", act)
        self.assertIn("if (way) { playCrossingGo(way); return true; }", act)
        self.assertIn("playTravelArea(other.area, { crossing: one.crossing.id, end: 1 - one.end });", act)
        page = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn("for (const one of playCrossings()) if (playPieceInView(one)) playSvgPieceDraw(one, size, now);", page)


def pieces_task():
    from personalized_agent.agent import playpieces
    return playpieces.TASK_PIECE


class EveryPartOfARoomWalkedToTests(unittest.TestCase):
    """The user, 2026-11-21: "这里面很多item被路堵住了，进不去" - rooms moved onto a great ground kept their doors where
    they had stood; walls grown inside a room had things standing in their doorways; made things stood larger on the
    page than the world thought."""

    def room(self, **more):
        return {"id": "z1", "kind": "library", "x": 0, "y": 0, "w": 20, "h": 12, "door": 11, "region": "r1", **more}

    def walked(self, keeper, world, zone):
        left, top, w, h = keeper.floor_of(zone)
        walls = pw.places.inner_walls(zone)
        covered = set()
        for one in world["items"]:
            if one["zone"] == zone["id"]:
                covered |= keeper._tiles_of(one)
        free = {(x, y) for x in range(left, left + w) for y in range(top, top + h)} - walls - covered
        seen, todo = set(), [(zone["door"] + d, top + h - 1) for d in range(pw.DOOR_W)]
        while todo:
            at = todo.pop()
            if at in seen or at not in free:
                continue
            seen.add(at)
            todo += [(at[0] + 1, at[1]), (at[0] - 1, at[1]), (at[0], at[1] + 1), (at[0], at[1] - 1)]
        return free, seen

    def test_a_door_off_its_rooms_wall_is_put_back_on_it(self) -> None:
        world = {"zones": [self.room(door=458), self.room(id="z2", door=5)]}
        self.assertEqual(pw.PlayWorld._doors_on_walls(world), 1)
        self.assertEqual(world["zones"][0]["door"], 0 + 1 + 20 // 2)
        self.assertEqual(world["zones"][1]["door"], 5, "a door on its wall stays where it is")
        self.assertEqual(pw.PlayWorld._doors_on_walls(world), 0)

    def test_what_stands_in_an_inner_doorway_is_moved_and_nothing_let_go(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            zone = self.room()
            left, top, w, h = keeper.floor_of(zone)
            vx = left + w // 3
            gaps = [y for y in range(top, top + h) if (vx, y) not in pw.places.inner_walls(zone)]
            self.assertTrue(gaps)
            plant = next(k for k, v in pw.ITEM_KINDS.items() if tuple(v.get("size") or ()) == (1, 1)
                         and not v.get("wall") and not v.get("under") and not v.get("hangs"))
            world = {"zones": [zone], "items": [{"id": f"i{n}", "zone": "z1", "kind": plant, "x": vx + 1, "y": y}
                                                for n, y in enumerate(gaps)]}
            free, seen = self.walked(keeper, world, zone)
            self.assertTrue(free - seen, "the room's left part closed off to begin with")
            moved, _marked = keeper._ways_open(world)
            self.assertGreater(moved, 0)
            free, seen = self.walked(keeper, world, zone)
            self.assertEqual(free - seen, set(), "every part of the room walked to")
            self.assertEqual(len(world["items"]), len(gaps), "nothing let go")
            world.pop("ways_mark")                       # walked afresh, not skipped by its mark
            self.assertEqual(keeper._ways_open(world)[0], 0, "and nothing moved the next time")

    def test_a_room_of_its_own_outline_is_walked_as_the_page_lays_it(self) -> None:
        # 2026-11-21: a pentagon walked as a square - its wings shut off, a thing moved into its outline's wall
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            zone = self.room(w=13, h=7, door=7, shape={"kind": "pentagon", "seed": 0})
            floor = keeper._floor_tiles(zone)
            left, top, w, h = keeper.floor_of(zone)
            square = {(x, y) for x in range(left, left + w) for y in range(top, top + h)}
            off = sorted(square - floor)
            self.assertTrue(off, "a pentagon's floor is less than its box")
            plant = next(k for k, v in pw.ITEM_KINDS.items() if tuple(v.get("size") or ()) == (1, 1)
                         and not v.get("wall") and not v.get("under") and not v.get("hangs"))
            world = {"zones": [zone], "items": [{"id": "i1", "zone": "z1", "kind": plant, "x": off[0][0], "y": off[0][1]}]}
            self.assertEqual(keeper._ways_open(world)[0], 1)
            self.assertLessEqual(keeper._tiles_of(world["items"][0]), floor, "moved onto the room's own floor")
            world.pop("ways_mark")
            self.assertEqual(keeper._ways_open(world)[0], 0)

    def test_a_made_thing_is_as_large_as_the_page_draws_it(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            name = "test_made_long_bench_20261121"
            self.addCleanup(lambda: pw.ITEM_KINDS.pop(name, None))
            (Path(folder) / "made.json").write_text(json.dumps({"items": {name: {"size": [3, 1], "svg": ""}}}),
                                                    encoding="utf-8")
            keeper = keeper_in(folder)
            keeper._made_kinds_known()
            self.assertEqual(pw.item_size({"kind": name}), (3, 1))
        play = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn("for (const [name, one] of Object.entries(play.made.items || {})) if (Array.isArray(one.size)) "
                      "PLAY_SIZES[name] = one.size;", play)

    def test_nothing_on_another_without_sense_and_unseen(self) -> None:
        # 2026-11-21: "为什么你这两个东西会overlap?"; "你这些叠的没有逻辑，而且看不出来"
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            zone = self.room(w=12, h=8, door=6)
            left, top, w, h = keeper.floor_of(zone)
            kinds = pw.ITEM_KINDS
            stand = next(k for k, v in kinds.items() if tuple(v.get("size") or ()) == (1, 1) and not v.get("wall")
                         and not v.get("under") and not v.get("hangs"))
            laid = next(k for k, v in kinds.items() if v.get("under") and tuple(v.get("size") or ()) == (1, 1))
            hung = next(k for k, v in kinds.items() if v.get("hangs"))
            at = (left + 2, top + 2)
            world = {"zones": [zone], "items": [
                {"id": "i1", "zone": "z1", "kind": stand, "x": at[0], "y": at[1], "made": "1"},
                {"id": "i2", "zone": "z1", "kind": stand, "x": at[0], "y": at[1], "made": "2"},      # on the first
                {"id": "i3", "zone": "z1", "kind": laid, "x": at[0], "y": at[1], "made": "3"},       # covered whole
                {"id": "i4", "zone": "z1", "kind": hung, "x": at[0], "y": at[1], "hang": True, "made": "4"},
                {"id": "i5", "zone": "z1", "kind": stand, "x": at[0], "y": at[1], "on": "i2", "made": "5"}]}
            keeper._ways_open(world)
            spot = {one["id"]: (one["x"], one["y"]) for one in world["items"]}
            self.assertEqual(spot["i1"], at, "the first stays")
            self.assertNotEqual(spot["i2"], at, "the second moved off it")
            self.assertEqual(spot["i5"], spot["i2"], "what was set on it, with it")
            self.assertNotIn(spot["i3"], {spot["i1"], spot["i2"]}, "a thing laid on the floor not covered whole")
            self.assertNotIn(spot["i4"], {spot["i1"], spot["i2"]}, "nothing hung over what stands")
            world.pop("ways_mark")
            self.assertEqual(keeper._ways_open(world)[0], 0, "and nothing moved the next time")

    def test_a_world_walked_once_is_not_walked_again_till_it_changes(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = {"zones": [self.room()], "items": []}
            self.assertEqual(keeper._ways_open(world), (0, True), "walked, and marked")
            self.assertEqual(keeper._ways_open(world), (0, False), "nothing changed: not walked again")
            world["zones"][0]["w"] = 22
            self.assertEqual(keeper._ways_open(world)[1], True, "a room changed: walked again")

    def test_q_takes_the_next_thing_within_reach(self) -> None:
        # 2026-11-21: "钢琴下面的椅子，我好像是访问不到的" - within reach, never the nearest
        play = (WEB / "play.js").read_text(encoding="utf-8")
        act = (WEB / "play-act.js").read_text(encoding="utf-8")
        self.assertIn("if (play.reach.length) near = play.reach[(play.nearTurn || 0) % play.reach.length];", play)
        self.assertIn("play.reach = [...(stopNear ? [stopNear] : []), ...reach.map(([, one]) => one), ...(signNear ? [signNear] : [])];", play,
                      "a stop near taken first, the things beside it after, a sign near last - in the turn too (2026-11-21)")
        self.assertIn('if (!typing && ["q", "Q", "Tab"].includes(event.key) && play.reach && play.reach.length > 1) {', play)
        self.assertIn("if (reachIds !== play.reachIds) { play.reachIds = reachIds; play.nearTurn = 0; play.nearMarked = false; }", play)
        self.assertIn('return ` · Q ${playWords("Next")}', act)

    def test_every_lines_rails_first_every_vehicle_on_top(self) -> None:
        # 2026-11-21: "这个火车放在铁轨下了，应该是在铁轨上的"
        act = (WEB / "play-act.js").read_text(encoding="utf-8")
        draw = act[act.index("function playLinesDraw(size, now) {"):]
        rails = draw.index('for (const line of playLines()) if (line.kind === "train") playTrackDraw(line, size);')
        self.assertLess(rails, draw.index("playTrainDraw(line, cars, size)"), "the rails all drawn before any train")
        self.assertEqual(draw[:draw.index("/* -- THE MENU")].count("playTrackDraw("), 1)

    def test_the_thing_e_would_take_is_marked(self) -> None:
        # 2026-11-21: "按 Q 换选 这个能不能高亮当前选中的item"
        act = (WEB / "play-act.js").read_text(encoding="utf-8")
        self.assertIn("function playNearMarkDraw(size) {", act)
        self.assertIn("if (near.at || near.zone === undefined || near.x === undefined) return;", act)
        self.assertIn("if (!near || play.ride || play.sit || !play.nearMarked) return;", act,
                      "the outline only once Q is pressed (2026-11-21: \"那个黄框，只在按Q选择的时候才会弹出\")")
        self.assertIn("play.nearMarked = true;", (WEB / "play.js").read_text(encoding="utf-8"))
        self.assertIn("if (near.at && !near.stop && !near.portal && near.name && typeof playSignBox === \"function\") {", act,
                      "a sign's board outlined too (2026-11-21: \"现在能读到但是没有高亮\")")
        self.assertLess(act.index("  playNearMarkDraw(size);"), act.index("  playActHintDraw(size);\n  // A portal gone through"))

    def test_where_ways_meet_one_arrow_of_its_own_colour(self) -> None:
        # 2026-11-21: "这种小块地里有好多道路标记的看着很杂乱，能合并成一个新颜色的（表示总体的方向）"
        play = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn('const PLAY_ARROW_MERGED = "rgba(255, 255, 255, 0.95)";', play)
        self.assertIn("const PLAY_ARROW_APART = 2;", play)
        self.assertIn("by.sx += dx; by.sy += dy; by.last = [dx, dy]; by.ways.add(c);", play)
        self.assertIn("ctx.fillStyle = one.merged ? PLAY_ARROW_MERGED :", play)

    def test_arrows_on_the_roads_only(self) -> None:
        # 2026-11-21: "屋内的就不要箭头好了"; "花园、广场 的箭头也不要，就保留道路上的箭头就行"
        play = (WEB / "play.js").read_text(encoding="utf-8")
        marks = play[play.index("function playRouteMarks()"):play.index("const PLAY_ARROW_COLOURS")]
        self.assertNotIn("along(", marks, "no arrows in rooms, gardens, squares or on a great ground")
        self.assertIn("for (const path of (map.life && map.life.routes) || [])", marks)
        self.assertIn("marks.stops.push({ x: one.x, y: one.y, n: n + 1", marks, "the numbered signs kept")


class AWayFromNowhereEndsTests(unittest.TestCase):
    """2026-11-21, v0.3.11's first day: "This page is having a problem - Out of Memory". A project's hot-air balloon
    (runs in the sky) had stops on the ground with no sky tile kept; its way was looked for from undefined, and the
    way back from the goal went round for ever - gigabytes in seconds."""

    def test_a_projects_boat_or_balloon_stops_where_it_floats(self) -> None:
        act = (WEB / "play-act.js").read_text(encoding="utf-8")
        self.assertIn('if (look.runs === "water") return playShoreNear(z.out[0], z.out[1], z.region);', act)
        self.assertIn('if (look.runs === "sky") return playSkyNear(z.out[0], z.out[1], z.region, 1);', act)

    def test_the_way_from_nowhere_is_none_and_never_longer_than_its_box(self) -> None:
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not here")
        act = (WEB / "play-act.js").read_text(encoding="utf-8")
        start = act.index("function playWaterRoute(")
        body = act[start:act.index("\n}\n", start) + 3]
        script = body + """
const open = () => true;
const out = [
  playWaterRoute([undefined, undefined], [10, 10], open),
  playWaterRoute([NaN, 3], [10, 10], open),
  playWaterRoute([2.5, 3], [10, 10], open),
];
const fine = playWaterRoute([0, 0], [3, 0], open);
console.log(JSON.stringify({ out, fine }));
"""
        done = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        said = json.loads(done.stdout)
        self.assertEqual(said["out"], [None, None, None])
        self.assertEqual(said["fine"], [[0, 0], [1, 0], [2, 0], [3, 0]])

    def test_each_region_its_own_night_not_the_walkers(self) -> None:
        """2026-11-21: "你整个地图的图现在也都是夜晚呀" - the walker in a place of eternal night, the whole world dark at
        17:03; and the status bar says "Eternal night" there."""
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not here")
        sky = (WEB / "play-sky.js").read_text(encoding="utf-8")

        def func(name):
            start = sky.index(f"function {name}(")
            return sky[start:sky.index("\n}\n", start) + 3]
        script = "\n".join([
            "const PLAY_GAME_MINUTE_MS = 1000, PLAY_NIGHT_CELL_PX = 12, PLAY_TILE = 16;",
            func("playGameTime"), func("playSkyDaylight"), func("playRegionNights"), func("playNightFill"),
            func("playNightLaidMark"), func("playNightBeyond"), "const PLAY_NIGHT_BEYOND_RGB = [6, 7, 10];",
            func("playHexRgb"), func("playNightLook"),
            sky[sky.index("const PLAY_NIGHT_LOOKS = {"):sky.index("\n};\n", sky.index("const PLAY_NIGHT_LOOKS = {")) + 4],
            sky[sky.index("const PLAY_ETERNAL_NIGHT_LOOK"):sky.index(";\n", sky.index("const PLAY_ETERNAL_NIGHT_LOOK")) + 2],
            """
const play = { scale: 1, camera: { x: 0, y: 0 },
  map: { regions: [{ id: "a", weather: "changing", biome: "meadow" }, { id: "b", weather: "eternal_night", biome: "city" }] } };
const playSky = {};
function playWhoseWinding(_map, x, _y) { return { a: x < 20 ? 0 : 1 }; }   // the left half day land, the right night
let image = null;
const document = { createElement: () => ({ getContext: () => ({
  createImageData: (w, h) => (image = { w, h, data: new Uint8ClampedArray(w * h * 4) }), putImageData: () => {} }) }) };
const afternoon = (17 * 60 + 3) * 60 * 1000;                               // the game's 17:03
const nights = playRegionNights(afternoon);
playNightFill({ drawImage: () => {} }, { width: 640, height: 160 }, nights);
const alpha = (col) => image.data[(2 * image.w + col) * 4 + 3];
console.log(JSON.stringify({ nights, left: alpha(2), right: alpha(image.w - 2) }));
"""])
        done = subprocess.run([node, "-e", script], capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)
        said = json.loads(done.stdout)
        self.assertEqual(said["nights"][0], 0, "17:03 is day in a changing land")
        self.assertAlmostEqual(said["nights"][1], 0.66)
        self.assertEqual(said["left"], 0, "the day land not darkened")
        self.assertGreater(said["right"], 150, "the land of eternal night dark")
        page = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn('eternal_night: "Eternal night"', page)
        self.assertIn('"Eternal night": "永夜"', (WEB / "lang" / "zh.json").read_text(encoding="utf-8"))


class ZoomRoundThePointerTests(unittest.TestCase):
    def test_what_is_under_the_pointer_stays_under_it(self) -> None:
        """2026-11-21: "鼠标view放大的时候 ... 要改成以我鼠标为中心放大"."""
        page = (WEB / "play.js").read_text(encoding="utf-8")
        start = page.index('play.canvas.addEventListener("wheel"')
        wheel = page[start:page.index("{ passive: false });", start)]
        self.assertIn("const under = [middle[0] + px / before, middle[1] + py / before];", wheel)
        self.assertIn("play.lookAt = [under[0] - px / after, under[1] - py / after];", wheel)
        # the sums: a point 100 px right of the middle at 32 px a tile, zoomed to 48, stays 100 px right
        before, after, middle, px = 32, 48, 10.0, 100
        under = middle + px / before
        look = under - px / after
        self.assertAlmostEqual((under - look) * after, px)


class ALandOpenedFromTheHouseIsCalledByItsNameTests(unittest.TestCase):
    """2026-11-23: the land the house opened into kept its starting words ("Home" / "家") and was shown by them."""

    def test_opened_its_old_words_let_go_and_a_world_kept_so_mended_when_read(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
            world = keeper.world()
            region = world["regions"][0]
            if not region.get("words"):
                self.skipTest("this start gives the land no words")
            self.assertEqual(region["words"]["zh"]["name"], "家")
            keeper._open_outside(world, {"scene": "launch_site", "land_name": "A made-up launch field", "why": "made up"},
                                 world["born"])
            self.assertNotIn("words", region)
            self.assertEqual(region["name"], "A made-up launch field")
            # a world kept before this: opened, its words still the house's - let go when it is read
            region["words"] = {"en": {"name": "Home"}, "zh": {"name": "家"}, "rule": 2}
            self.assertTrue(keeper._opened_land_words(world))
            self.assertNotIn("words", region)
            self.assertFalse(keeper._opened_land_words(world))
            region.update(closed=True, name="Home", words={"en": {"name": "Home"}, "zh": {"name": "家"}})
            self.assertFalse(keeper._opened_land_words(world), "the house alone keeps its own")



class ALandLooksAsEachStretchFeltTests(unittest.TestCase):
    """2026-12-02: the land stays, its light, sky, lamps, drift and music as each stretch felt ("这个我觉得可以";
    "补上"; music "要的")."""

    def test_the_look_read_only_of_its_lists_and_the_season_by_the_dates(self) -> None:
        self.assertEqual(muse.season_of("2026-11-14", "2026-11-29"), "autumn")
        self.assertEqual(muse.season_of("2026-12-20", "2027-01-04"), "winter")
        self.assertEqual(muse.season_of("2026-04-01", "2026-04-16"), "spring")
        sky = muse.read_sky({"light": "Night", "weather": "rainy", "lamps": "purple", "drift": "leaves",
                             "music": {"track": "not-a-track"}}, pw.tune_of, "autumn")
        self.assertEqual(sky, {"light": "night", "weather": "rainy", "drift": "leaves", "season": "autumn"})
        self.assertIsNone(muse.read_sky({"light": "neon"}, pw.tune_of, "autumn"))
        self.assertIsNone(muse.read_sky("night", pw.tune_of))

    def test_the_lands_look_asks_it_and_keeps_it(self) -> None:
        prompt = muse.land_check_system(tracks="a (x)", instruments="piano", arrangements="waltz")
        self.assertIn('"sky": {"light": one of dawn', prompt)
        self.assertNotIn("{sky}", prompt)
        read = muse.read_land_check({"switch": False, "why": "w", "theme": "t", "mood": "m", "sky": {"light": "dusk"}})
        self.assertEqual(read["sky_said"], {"light": "dusk"})

    def test_the_stretches_before_dressed_once_in_one_call(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
        world = {"regions": [{"id": "r1", "scene": "launch_site", "biome": "scifi"}],
                 "moods": [{"since": "2026-10-30", "until": "2026-11-14", "scene": "launch_site", "mood": "late"},
                           {"since": "2026-11-14", "until": "2026-11-29", "scene": "launch_site", "mood": "a breath"}]}
        calls = []

        def answer(system, task, content, most, words, **_more):
            calls.append(json.loads(content))
            return {"looks": [{"since": "2026-11-14", "sky": {"light": "dawn", "weather": "bright", "drift": "none"}}]}
        keeper._call = answer
        self.assertTrue(keeper._moods_dressed(world))
        self.assertEqual(len(calls), 1)
        self.assertEqual([one["season"] for one in calls[0]["stretches"]], ["autumn", "autumn"])
        self.assertEqual(world["regions"][0]["mood_look"],
                         {"light": "dawn", "weather": "bright", "drift": "none", "season": "autumn"})
        self.assertFalse(keeper._moods_dressed(world), "one left out by the answer is not asked again")
        self.assertEqual(len(calls), 1)

    def test_the_page_draws_it(self) -> None:
        import shutil
        import subprocess
        if not shutil.which("node"):
            self.skipTest("node is not installed")
        regions = (WEB / "play-regions.js").read_text(encoding="utf-8")
        sky = (WEB / "play-sky.js").read_text(encoding="utf-8")
        page = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn("const pa = playPaletteAt(regions[a], x, y);", regions)
        self.assertIn("music: look.music || region.music", page)

        def cut(js, head):
            a = js.index(head)
            depth = 0
            for i in range(js.index("{", a), len(js)):
                depth += {"{": 1, "}": -1}.get(js[i], 0)
                if depth == 0:
                    return js[a:i + 1]
        script = (cut(regions, "const PLAY_PALETTES = {") + ";\n" + cut(regions, "function playPaletteOf(")
                  + "\nconst PLAY_SKY_LEANINGS = " + cut(sky, "{ bright:") + ";\n" + cut(sky, "function playSkyLeaning(")
                  + "\n" + cut(sky, "function playHexRgb(") + "\nconst PLAY_LAMP_STRENGTHS = {};\n"
                  + cut(sky, "function playLampTint(") + "\nconst PLAY_MOTES = { scifi: { colour: 'cyan' } };\n"
                  + "const PLAY_MOOD_MOTES = " + cut(page, "{\n  leaves:") + ";\n" + cut(page, "function playMoteOf(") + """
const own = { palette: "dawn", biome: "scifi" };
console.log(JSON.stringify({
  own: playPaletteOf(own), night: playPaletteOf({ ...own, mood_look: { light: "night" } }),
  autumn: playPaletteOf({ ...own, mood_look: { season: "autumn" } }),
  rainy: playSkyLeaning([0.5, 0.2, 0.2, 0, 0.1], { mood_look: { weather: "rainy" } }),
  snowless: playSkyLeaning([0.5, 0.2, 0.2, 0, 0.1], { mood_look: { weather: "bright" } }),
  warm: playLampTint("#8fe9ff", "warm"),
  none: playMoteOf({ biome: "scifi", mood_look: { drift: "none" } }),
  leaves: playMoteOf({ biome: "scifi", mood_look: { drift: "leaves" } }), bare: playMoteOf({ biome: "scifi" }),
}));""")
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        got = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual(got["own"], [[255, 226, 214], [255, 170, 150, 0.1]])
        self.assertLess(got["night"][0][0], 200, "the night's light in place of the land's dawn")
        self.assertNotEqual(got["autumn"], got["own"], "the season's tint over it")
        self.assertAlmostEqual(sum(got["rainy"]), 1.0, places=6)
        self.assertGreater(got["rainy"][2], 0.35, "rain from a fifth to near two fifths")
        self.assertEqual(got["snowless"][3], 0, "never a kind the land has not")
        self.assertNotEqual(got["warm"], "#8fe9ff")
        self.assertIsNone(got["none"])
        self.assertEqual(got["leaves"]["colour"], "#d9822b")
        self.assertEqual(got["bare"], {"colour": "cyan"})

    def test_each_place_in_the_look_of_its_own_days(self) -> None:
        """The user, 2026-12-03: "心情是不同地的景色不同" - "可以": every stretch's look sent with its land; each place lit
        by the stretch its days fall in, the ground between blended; the walker's sky and music by the nearest place."""
        import shutil
        import subprocess
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder)
        world = {"regions": [{"id": "r1"}, {"id": "r2"}],
                 "moods": [{"since": "2026-09-01", "until": "2026-09-16", "land": "r1", "sky": {"light": "dawn"}},
                           {"since": "2026-09-16", "until": "2026-10-01", "land": "r1", "sky": {"light": "night"}},
                           {"since": "2026-10-01", "until": "2026-10-16", "land": "r2", "sky": {"light": "day"}}]}
        keeper._mood_looks(world)
        self.assertEqual([one["since"] for one in world["regions"][0]["mood_looks"]], ["2026-09-01", "2026-09-16"])
        self.assertEqual(world["regions"][0]["mood_look"], {"light": "night"}, "the last, as before")
        if not shutil.which("node"):
            self.skipTest("node is not installed")
        regions = (WEB / "play-regions.js").read_text(encoding="utf-8")

        def cut(js, head):
            a = js.index(head)
            depth = 0
            for i in range(js.index("{", a), len(js)):
                depth += {"{": 1, "}": -1}.get(js[i], 0)
                if depth == 0:
                    return js[a:i + 1]
        script = (cut(regions, "const PLAY_PALETTES = {") + ";\n" + "".join(
            cut(regions, f"function {name}(") + "\n" for name in (
                "playPaletteOf", "playStretchLookOf", "playPaletteAt", "playLookAt")) + """
const looks = %s;
const region = { palette: "day", mood_look: looks[1].sky, mood_looks: looks, spots: [] };
region.spots.push({ x: 0, y: 0, look: playStretchLookOf(looks, ["2026-09-03", "2026-09-05"]) });
region.spots.push({ x: 40, y: 0, look: playStretchLookOf(looks, ["2026-09-20", "2026-09-22"]) });
console.log(JSON.stringify({
  before: playStretchLookOf(looks, ["2026-08-01", "2026-08-02"]), first: playPaletteAt(region, 0, 0)[0],
  second: playPaletteAt(region, 40, 0)[0], between: playPaletteAt(region, 20, 0)[0],
  here: playLookAt(region, 35, 0), bare: playPaletteAt({ palette: "day" }, 0, 0)[0],
}));""" % json.dumps(world["regions"][0]["mood_looks"]))
        done = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        got = json.loads(done.stdout.strip().splitlines()[-1])
        self.assertEqual(got["before"], {"light": "dawn"}, "days before every stretch: the nearest")
        self.assertGreater(got["first"][0], 240, "the dawn place warm")
        self.assertLess(got["second"][0], 160, "the night place blue")
        self.assertTrue(got["second"][0] < got["between"][0] < got["first"][0], "the ground between blended")
        self.assertEqual(got["here"], {"light": "night"}, "the walker's look: the nearest place's")
        self.assertEqual(got["bare"], [255, 255, 255], "a land with no place of known days as before")


class AGreatGroundsSignTests(unittest.TestCase):
    """2026-12-02: "大地的牌子要比里面小地的牌子大" and two signs both read the project's name - "做"."""

    def test_a_part_named_as_its_ground_takes_its_own_blocks_name(self) -> None:
        world = {"zones": [
            {"id": "z9", "kind": "estate", "great": "p1", "name": "Melon Works"},
            {"id": "z2", "kind": "garden", "in_great": "p1", "name": "melon  works", "concept": {"block": "The seed vault"},
             "words": {"zh": {"name": "old", "task_title": "t"}}},
            {"id": "z3", "kind": "garden", "in_great": "p1", "name": "Melon Works", "concept": {"block": "Melon Works"}},
            {"id": "z4", "kind": "garden", "in_great": "p1", "name": "The pier", "concept": {"block": "Other"}},
            {"id": "z5", "kind": "garden", "name": "Melon Works", "concept": {"block": "Elsewhere"}}]}
        self.assertTrue(pw.PlayWorld._parts_own_names(world))
        names = {z["id"]: z["name"] for z in world["zones"]}
        self.assertEqual(names, {"z9": "Melon Works", "z2": "The seed vault", "z3": "Melon Works", "z4": "The pier",
                                 "z5": "Melon Works"})
        self.assertEqual(world["zones"][1]["words"], {"zh": {"task_title": "t"}}, "its old name's words let go")
        self.assertFalse(pw.PlayWorld._parts_own_names(world), "once")

    def test_the_great_grounds_board_the_larger_and_placed_first(self) -> None:
        js = (WEB / "play.js").read_text(encoding="utf-8")
        self.assertIn("...(zone.great ? { great: true } : {})", js)
        self.assertIn("const PLAY_GREAT_SIGN = 1.5;", js)
        self.assertIn("fontPx = playSignFont(sign, fontPx);", js)          # where its board is (playSignBox)
        self.assertIn("fontPx = playSignFont(sign, baseFont);", js)        # as it is drawn
        self.assertIn("(Boolean(b.sign.great) - Boolean(a.sign.great))", js)
        self.assertIn("apart = self._parts_own_names(world) or apart",
                      (support.ROOT / "personalized_agent" / "agent" / "playworld.py").read_text(encoding="utf-8"))

if __name__ == "__main__":
    unittest.main()
