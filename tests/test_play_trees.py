"""PLAY'S WORK TREES FROM THE PROJECT PICTURES (agent/playtrees.py; the user, 2026-11-22, the redesign's section 11:
"Play's work trees come from the project picture (root = the project's one-line goal; under it the work stage's
deliverables and the project's todos, with status) - no more experience_cards ... or Play's own guessed trees.json").
Built by code, no model asked; built again only on a new picture; what is placed does not move. Everything here is
made up."""

from __future__ import annotations

import copy
import json
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401

from personalized_agent.agent import playmuse as muse
from personalized_agent.agent import playtrees as trees
from personalized_agent.agent import playworld as pw
from personalized_agent.agent.work_stage.handoff import HandOff
from personalized_agent.agent.things.board import ThingsBoard

CONFIG = SimpleNamespace(get=lambda key, default=None: default)


def setUpModule() -> None:
    # THE OLD FILLER'S OWN WORKINGS, TESTED AS THEY WERE (a room's card things, the story's stations, the materials'
    # things, the ground thickened, the news): the keepsake way (agent/playkeepsakes.py; the user, 2026-11-24) - only
    # the bare structure laid as plain things - is tested in test_play_keepsakes.py.
    pw.PlayWorld.KEEPSAKE_WAY = False


def tearDownModule() -> None:
    pw.PlayWorld.KEEPSAKE_WAY = True

PICTURE = {
    "one_line": "A field guide to the honeybees of Lake Marrow, for the Marrow Valley beekeepers' club",
    "status": {"state": "active", "text": "The east slope is counted; the swarming chapter is next."},
    "todos": [
        {"id": "td-count", "text": "Count the hives on the east slope", "state": "done",
         "where": "C:/Work/bees/count.csv"},
        {"id": "td-draft", "text": "Draft the chapter on swarming", "state": "open", "where": "C:/Work/bees/swarming.docx"},
        {"id": "td-reply", "text": "Hear back from the club about the photos", "state": "waiting", "where": "pa-AAAA-BBBB"},
        {"id": "td-print", "text": "Send the proofs to the printer", "state": "unconfirmed",
         "where": "C:/Work/bees/proofs.pdf"}]}


def delivered(title, where, at, status="done", kind="deliverable", summary="", project="p1"):
    """One of the hand-off queue's reports, as handoff.HandOff.entries gives it."""
    return {"kind": kind, "project": project, "at": at, "status": status, "done": status == "done",
            "summary": summary, "deliverable": [{"title": title, "kind": "file", "where": where}]}


class NoModel:
    """A model that must never be asked."""

    def __init__(self):
        self.asked = []

    def invoke(self, request, role=""):
        self.asked.append(request)
        raise AssertionError(f"a model was asked: {request.task}")


class Rooms:
    """A room designed for exactly the cards it is given: a chair for each, along one row."""

    def __init__(self):
        self.asked, self.rooms = [], []

    def invoke(self, request, role=""):
        self.asked.append(request)
        if request.task.split(":")[0] != muse.TASK_ROOM:
            return SimpleNamespace(text="{}")
        sent = json.loads(request.messages[0]["content"])
        self.rooms.append(sent)
        grid = ["." * 12] * 6
        grid[4] = "".join("ABCDEFGH"[n] for n in range(len(sent["cards"]))) + "." * (12 - len(sent["cards"]))
        return SimpleNamespace(text=json.dumps({"idea": "a study", "legend": {
            "ABCDEFGH"[n]: {"kind": "chair", "name": c["title"], "why": "w", "card": c["id"]}
            for n, c in enumerate(sent["cards"])}, "floor": grid}))


class TheTreeIsThePictureTests(unittest.TestCase):
    def test_the_root_is_its_one_line_and_under_it_its_todos_and_deliverables(self) -> None:
        tree = trees.picture_tree("p1", PICTURE, [
            delivered("Hive count sheet", "C:/Work/bees/out/hives.xlsx", "2026-11-20T09:00:00+00:00",
                      summary="Forty-two hives counted on the east slope.")])
        root = tree[0]
        self.assertEqual((root["id"], root["parent"], root["depth"], root["status"]), ("p1:goal", "", 0, "working"))
        self.assertEqual(root["title"], PICTURE["one_line"][:80])
        self.assertEqual(root["statement"], PICTURE["one_line"], "a line longer than a title kept whole")
        self.assertEqual([c["id"] for c in tree[1:5]], ["p1:td-count", "p1:td-draft", "p1:td-reply", "p1:td-print"])
        self.assertEqual([c["title"] for c in tree[1:5]], [t["text"] for t in PICTURE["todos"]])
        self.assertTrue(all(c["parent"] == "p1:goal" and c["depth"] == 1 for c in tree[1:]), "all under the root")
        sheet = tree[5]
        self.assertEqual((sheet["title"], sheet["status"], sheet["type"], sheet["first"]),
                         ("Hive count sheet", "done", "data", "2026-11-20"))
        self.assertEqual(sheet["result"], "Forty-two hives counted on the east slope.")
        self.assertEqual(len(tree), 6)
        # each card's kind of work from the file it is in: the thing a design left out stands for it (CARD_THINGS)
        self.assertEqual([c["type"] for c in tree[1:5]], ["data", "document", "", "document"])
        self.assertTrue(all(c["type"] in muse.CARD_THINGS for c in tree if c["type"]))
        self.assertEqual(trees.picture_tree("p1", {"one_line": "", "todos": PICTURE["todos"]}, []), [],
                         "no one line: no picture yet, no tree")

    def test_the_states_drawn_as_they_are(self) -> None:
        # every state a picture's to-do and a project may be in has its drawn state - and the page a word for it
        # And a closed thing's to-do (things/board.py; the user, 2026-11-26: closed is not done) - drawn as ended.
        self.assertEqual(set(trees.TODO_DRAWN), {"open", "done", "waiting", "unconfirmed", "closed"})
        self.assertEqual(set(trees.PROJECT_DRAWN), {"active", "waiting", "quiet", "finished", "closed"})
        tree = {c["id"]: c["status"] for c in trees.picture_tree("p1", PICTURE, [])}
        self.assertEqual([tree[f"p1:{t['id']}"] for t in PICTURE["todos"]], ["done", "open", "waiting", "unconfirmed"])
        for state, drawn in (("finished", "done"), ("quiet", "open"), ("waiting", "waiting"), ("", "open")):
            said = dict(PICTURE, status={"state": state})
            self.assertEqual(trees.picture_tree("p1", said, [])[0]["status"], drawn, state)
        odd = dict(PICTURE, todos=[{"id": "td-x", "text": "Something", "state": "cancelled"}])
        self.assertEqual(trees.picture_tree("p1", odd, [])[1]["status"], "open", "a state not known: open")
        drawn = set(trees.TODO_DRAWN.values()) | set(trees.PROJECT_DRAWN.values()) | {"set_aside"}
        self.assertLessEqual(drawn, set(trees.DRAWN_STATUSES))
        page = (support.ROOT / "personalized_agent" / "api" / "web" / "play.js").read_text(encoding="utf-8")
        shown = re.search(r"const PLAY_CARD_STATUS = \{([^}]*)\}", page).group(1)
        zh = json.loads((support.ROOT / "personalized_agent" / "api" / "web" / "lang" / "zh.json").read_text(encoding="utf-8"))
        for status in trees.DRAWN_STATUSES:
            label = re.search(rf"\b{status}: \"([^\"]+)\"", shown)
            self.assertIsNotNone(label, f"the page has no word for {status}")
            self.assertIn(label.group(1), zh, f"{label.group(1)} has no Chinese")

    def test_each_deliverable_once_as_it_stands_now(self) -> None:
        tree = trees.picture_tree("p1", PICTURE, [
            delivered("Swarming chapter, draft", "C:/Work/bees/out/swarming.docx", "2026-11-19T10:00:00+00:00",
                      status="draft ready"),
            {"kind": "item", "project": "p1", "at": "2026-11-19T11:00:00+00:00", "todo": "td-print",
             "text": "Send the proofs"},                          # a to-do handed over, no deliverable
            delivered("Swarming chapter", "C:/Work/bees/out/swarming.docx", "2026-11-21T10:00:00+00:00"),
            delivered("Photo captions", "C:/Work/bees/out/captions.md", "2026-11-21T12:00:00+00:00", status="skipped"),
            delivered("Club letter", "C:/Work/bees/out/letter.docx", "2026-11-22T12:00:00+00:00",
                      status="not done, for the user", kind="not_done"),
            {"kind": "deliverable", "project": "p1", "at": "2026-11-22T13:00:00+00:00", "status": "done", "done": True,
             "deliverable": []}])                                 # a run that handed nothing over
        made = [c for c in tree if ":dl-" in c["id"]]
        self.assertEqual([c["title"] for c in made], ["Swarming chapter", "Photo captions", "Club letter"],
                         "the same file handed over again is one card, where it first came")
        self.assertEqual([c["status"] for c in made], ["done", "set_aside", "waiting"])
        self.assertEqual(made[0]["first"], "2026-11-19", "the day it was first handed over")
        again = trees.picture_tree("p1", PICTURE, [delivered("Swarming chapter", "C:/Work/bees/out/swarming.docx",
                                                             "2026-11-23T10:00:00+00:00")])
        self.assertEqual(again[-1]["id"], made[0]["id"], "its id from its place: the same card from one tree to the next")

    def test_read_from_the_projects_folders_and_the_hand_off_queue_never_written(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pictures = ThingsBoard(SimpleNamespace(get=lambda _ident: None), root / "projects")
            pictures.folders.write_picture("p1", dict(PICTURE, project_id="p1", title="Bee guide",
                                                      updated_at="2026-11-22T08:00:00+00:00"), "# Bee guide")
            queue = HandOff(root / "work_stage")
            queue.add("deliverable", delivered("Hive count sheet", "C:/Work/bees/out/hives.xlsx", ""))
            queue.add("deliverable", delivered("Seed list", "C:/Work/seeds/list.md", "", project="p2"))
            queue.add("item", {"project": "p1", "todo": "td-print", "text": "Send the proofs"}, key="td-print|time")
            before = sorted(str(p.relative_to(root)) for p in root.rglob("*"))
            said = trees.project_work(pictures, queue, ["p1", "p2", "p3"])
            self.assertEqual(sorted(said), ["p1"], "a project without a picture yet: no tree")
            self.assertEqual(said["p1"]["updated_at"], "2026-11-22T08:00:00+00:00")
            self.assertEqual(said["p1"]["picture"]["one_line"], PICTURE["one_line"])
            self.assertEqual([e["deliverable"][0]["title"] for e in said["p1"]["deliverables"]], ["Hive count sheet"])
            self.assertEqual(sorted(str(p.relative_to(root)) for p in root.rglob("*")), before, "read only")
            tree = trees.picture_tree("p1", said["p1"]["picture"], said["p1"]["deliverables"])
            self.assertEqual(tree[-1]["title"], "Hive count sheet")
            self.assertEqual(trees.project_work(None, queue, ["p1"]), {})


class TheWorldsTreesTests(unittest.TestCase):
    def setUp(self) -> None:
        self._dir = tempfile.TemporaryDirectory()
        self.folder = Path(self._dir.name)
        self.source = {"p1": {"updated_at": "2026-11-22T08:00:00+00:00", "picture": copy.deepcopy(PICTURE),
                              "deliverables": []}}
        self.read = []
        self.panel = []

        def project_work(ids):
            self.read.append(list(ids))
            return copy.deepcopy({k: v for k, v in self.source.items() if k in ids})
        self.keeper = pw.PlayWorld(self.folder, NoModel(), CONFIG, project_work=project_work,
                                   cards=lambda ids: self.panel.append(ids) or {})

    def tearDown(self) -> None:
        self._dir.cleanup()

    def test_built_on_a_new_picture_and_not_otherwise_no_model_asked(self) -> None:
        world = self.keeper.world()
        got = self.keeper._trees_of(world, ["p1", "p2"], "2026-11-22")
        self.assertEqual(sorted(got), ["p1"], "p2 has no picture: no tree made, none asked for")
        self.assertEqual([c["id"] for c in world["work_trees"]["p1"]][:2], ["p1:goal", "p1:td-count"])
        self.assertEqual(world["work_trees_from"], {"p1": "2026-11-22T08:00:00+00:00"})
        # the same picture: not built again, whatever else came (a deliverable waits for the next picture)
        self.source["p1"]["deliverables"].append(delivered("Hive count sheet", "C:/Work/bees/out/hives.xlsx", ""))
        self.source["p1"]["picture"]["todos"][1]["state"] = "done"
        self.keeper._trees_of(world, ["p1"], "2026-11-23")
        self.assertEqual(len(world["work_trees"]["p1"]), 5)
        self.assertEqual(world["work_trees"]["p1"][2]["status"], "open")
        # a new picture: built again from it
        self.source["p1"]["updated_at"] = "2026-11-23T08:00:00+00:00"
        self.keeper._trees_of(world, ["p1"], "2026-11-23")
        self.assertEqual(len(world["work_trees"]["p1"]), 6)
        self.assertEqual(world["work_trees"]["p1"][2]["status"], "done")
        self.assertEqual(world["work_trees_from"]["p1"], "2026-11-23T08:00:00+00:00")
        # a task drawn before, not of these days: its tree still follows its picture
        self.source["p1"]["updated_at"] = "2026-11-24T08:00:00+00:00"
        self.source["p1"]["picture"]["todos"].append({"id": "td-index", "text": "Write the index", "state": "open"})
        self.assertEqual(self.keeper._trees_of(world, ["p9"], "2026-11-24"), {})
        self.assertIn("p1:td-index", {c["id"] for c in world["work_trees"]["p1"]})
        # nothing asked of a model, the old sources never read, nothing kept beside the world
        self.assertEqual(self.keeper.models.asked, [])
        self.assertEqual(self.panel, [], "the Work panel's cards never read")
        self.assertFalse((self.folder / pw.TREES_FILE).exists(), "no guessed trees kept")

    def test_the_page_given_the_picture_as_it_is_now_never_the_old_sources(self) -> None:
        world = self.keeper.world()
        self.keeper._trees_of(world, ["p1"], "2026-11-22")
        world["work_trees"]["p0"] = [{"id": "c0", "parent": "", "title": "Old goal", "status": "open", "depth": 0}]
        sent = copy.deepcopy(world)
        self.source["p1"]["picture"]["todos"][1]["state"] = "done"
        self.assertTrue(self.keeper.cards_now(sent))
        self.assertEqual(sent["work_trees"]["p1"][2]["status"], "done")
        self.assertEqual(sent["work_trees"]["p0"], world["work_trees"]["p0"], "a tree from before its picture: as it is")
        self.assertEqual(self.panel, [])
        self.assertEqual(self.keeper.models.asked, [])
        self.assertEqual(self.read[-1], ["p1"], "only the trees that came from a picture looked at")

    def test_nothing_placed_moves_when_the_trees_come_from_the_pictures(self) -> None:
        world = self.keeper.world()
        world["zones"][0]["designed"] = "before"
        zone = self.keeper._add_zone(world, "study", "Hive census", "Counting bees.", "2026-11-19")
        zone.update(task="p1", w=12, h=8, designed="2026-11-19")
        old = muse.forest([{"id": "c0", "parent": "", "title": "Bee guide", "status": "working", "type": ""},
                           {"id": "c1", "parent": "c0", "title": "Census", "status": "done", "type": "data"},
                           {"id": "c2", "parent": "c0", "title": "Chapter", "status": "working", "type": "document"},
                           {"id": "c3", "parent": "c0", "title": "Never shown", "status": "open", "type": ""}])
        world["work_trees"] = {"p1": old, "p2": [{"id": "d0", "parent": "", "title": "Garden", "status": "open",
                                                  "depth": 0}]}
        world["tasks"] = {"p1": {"minutes": 900}}
        for card in old[:3]:
            item = self.keeper._add_item(world, zone, {"kind": "desk", "name": card["title"], "why": "w", "from": ""},
                                         "2026-11-19")
            self.keeper._mark_card(item, card)
        world["great"] = {"g1": {"tasks": ["p1"], "stage_groups": [{"title": "Counting", "cards": ["c1"]}],
                                 "stages": muse.stages_of(old, [{"title": "Counting", "cards": ["c1"]}])}}
        stood = {one["id"]: (one["x"], one["y"], one.get("card"), one.get("card_status")) for one in world["items"]}
        stages = copy.deepcopy(world["great"]["g1"]["stages"])
        ways = pw.PlayWorld.routes(world)["rooms"].get(zone["id"])
        p2 = copy.deepcopy(world["work_trees"]["p2"])
        self.keeper._trees_of(world, ["p1", "p2"], "2026-11-22")
        self.assertEqual(world["work_trees"]["p1"][0]["id"], "p1:goal", "its tree its picture's now")
        self.assertEqual(world["work_trees"]["p2"], p2, "no picture yet: its old tree kept exactly as it was")
        self.assertEqual({c["id"] for c in world["work_trees_before"]["p1"]}, {"c0", "c1", "c2"},
                         "the cards something stands for kept apart as they were - not one nothing stands for")
        self.assertEqual({one["id"]: (one["x"], one["y"], one.get("card"), one.get("card_status"))
                          for one in world["items"]}, stood, "nothing moved, nothing changed")
        self.assertFalse(pw.PlayWorld._great_progress(world, "g1"), "a great ground's stages as they were")
        self.assertEqual(world["great"]["g1"]["stages"], stages)
        self.assertEqual(pw.PlayWorld.routes(world)["rooms"].get(zone["id"]), ways, "its way through as it was")
        # the picture's cards shown too - each its thing beside them, what stood there where it stood
        self.keeper._cover_cards(world, "2026-11-22")
        for ident, (x, y, card, status) in stood.items():
            one = next(i for i in world["items"] if i["id"] == ident)
            self.assertEqual((one["x"], one["y"], one.get("card"), one.get("card_status")), (x, y, card, status))
        shown = {one.get("card") for one in world["items"] if one.get("card")}
        self.assertLessEqual({c["id"] for c in world["work_trees"]["p1"]}, shown, "every card of its picture a thing")
        # a to-do the next picture no longer has: its card kept apart for its thing; back again, let go of from there
        reply = next(one for one in world["items"] if one.get("card") == "p1:td-reply")
        at = (reply["x"], reply["y"], reply["card_status"])
        self.source["p1"]["updated_at"] = "2026-11-23T08:00:00+00:00"
        self.source["p1"]["picture"]["todos"] = [t for t in PICTURE["todos"] if t["id"] != "td-reply"]
        self.keeper._trees_of(world, ["p1"], "2026-11-23")
        self.assertNotIn("p1:td-reply", {c["id"] for c in world["work_trees"]["p1"]})
        self.assertEqual({c["id"] for c in world["work_trees_before"]["p1"]}, {"c0", "c1", "c2", "p1:td-reply"})
        self.keeper._cover_cards(world, "2026-11-23")
        self.assertEqual((reply["x"], reply["y"], reply["card_status"]), at, "its thing as it was")
        self.source["p1"]["updated_at"] = "2026-11-24T08:00:00+00:00"
        self.source["p1"]["picture"]["todos"] = copy.deepcopy(PICTURE["todos"])
        self.keeper._trees_of(world, ["p1"], "2026-11-24")
        self.assertEqual({c["id"] for c in world["work_trees_before"]["p1"]}, {"c0", "c1", "c2"})

    def test_a_stand_in_of_a_card_gone_from_its_tree_stays_where_it_stands(self) -> None:
        keeper = pw.PlayWorld(self.folder, Rooms(), CONFIG, project_work=lambda ids: copy.deepcopy(
            {k: v for k, v in self.source.items() if k in ids}))
        world = keeper.world()
        world["zones"][0]["designed"] = "before"
        zone = keeper._add_zone(world, "study", "Hive census", "Counting bees.", "2026-11-19")
        zone.update(task="p1", w=12, h=8, designed="2026-11-19")
        world["tasks"] = {"p1": {"minutes": 900}}
        keeper._trees_of(world, ["p1"], "2026-11-22")
        gone = keeper._add_item(world, zone, {"kind": "desk", "name": "Old part", "why": "w", "from": ""}, "2026-11-19")
        gone.update(card="c9", card_title="Old part", card_status="done", stand_in=True)
        world["work_trees_before"] = {"p1": [{"id": "c9", "parent": "", "title": "Old part", "status": "done"}]}
        keeper.save(world)
        keeper._cover_cards(world, "2026-11-22")                  # the picture's five cards stand in
        keeper.save(world)
        spot = (gone["x"], gone["y"])
        keeper._design_rooms("2026-11-22")
        self.assertEqual(len(keeper.models.rooms), 1, "designed again for its new cards")
        self.assertNotIn("c9", {c["id"] for c in keeper.models.rooms[0]["cards"]}, "a card gone is no new work")
        world = keeper.world()
        kept = next(one for one in world["items"] if one["id"] == gone["id"])
        self.assertEqual(((kept["x"], kept["y"]), kept["card"], kept.get("stand_in")), (spot, "c9", True),
                         "it stands where it stood")


class TheWiringTests(unittest.TestCase):
    def test_the_application_gives_the_world_the_pictures_not_the_work_panel(self) -> None:
        app = (support.ROOT / "personalized_agent" / "app.py").read_text(encoding="utf-8")
        start = app.index("self.play_world = PlayWorld(")
        wiring = app[start:app.index("self.chat_digest.tidy", start)]
        self.assertIn("project_work=lambda task_ids: _play_project_work(", wiring)
        self.assertIn('getattr(self, "project_pictures", None)', wiring)
        self.assertIn('"handoff"', wiring)
        self.assertNotIn("work_cards", wiring)
        self.assertNotIn("cards=", wiring.replace("project_work=", ""))
        world = (support.ROOT / "personalized_agent" / "agent" / "playworld.py").read_text(encoding="utf-8")
        self.assertIn("self._trees = self._trees_of(world,", world)
        self.assertEqual(world.count("self._card_trees_of("), 0, "the old way kept, never called")
        self.assertEqual(world.count("self._panel_cards_now("), 0, "the old way kept, never called")
        page = (support.ROOT / "personalized_agent" / "api" / "web" / "play.js").read_text(encoding="utf-8")
        self.assertIn("play.world.work_trees_before", page, "a card gone from its tree shown as it last was")


if __name__ == "__main__":
    unittest.main()
