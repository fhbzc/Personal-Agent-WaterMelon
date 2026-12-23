"""A LAND IS A MAIN THEME OF THEIR LIFE, LOOKED AT EVERY FIFTEEN DAYS (agent/playworld.py PlayWorld._land_check,
agent/playmuse.py LAND_CHECK_SYSTEM; the user, 2026-11-24: "only significant topic change 才变land (比如我某段时间都在做
某个的开发，然后这个land就会越来越大，但不是新land。然后直到我换了一个主theme (生活节奏有很明显的变化）才会switch。land
expansion 每15天做一个check是否变化。没有就等下一个15天"). Everything here is made up."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401

from personalized_agent.agent import playmuse as muse
from personalized_agent.agent import playregions as regions
from personalized_agent.agent import playworld as pw

CONFIG = SimpleNamespace(get=lambda key, default=None: default)
NOW = "2026-12-01T12:00:00+00:00"
FIRST = "2026-10-02T00:00:00+00:00"                    # sixty days before NOW: four parts of fifteen days


def setUpModule() -> None:
    pw.PlayWorld.KEEPSAKE_WAY = False                   # the keepsakes' calls apart (test_play_keepsakes.py)


def tearDownModule() -> None:
    pw.PlayWorld.KEEPSAKE_WAY = True


LANDS = {"Hive census": {"scene": "autumn_valley", "land_name": "The Hive Valley", "why": "w"},
         "Sea trip": {"scene": "summer_coast", "land_name": "The Long Coast", "why": "w"}}


class Judge:
    """The model: the land's look answered as a careful judge would - a new land only when what most of the days
    went to is no longer what the land's went to (or `stays`: never, whatever it imagines); each growth a new room."""

    def __init__(self, stays=False, fail_grow_once=False):
        self.asked, self.looks, self.stays, self.fail_grow_once, self.rooms = [], [], stays, fail_grow_once, 0

    def invoke(self, request, role=""):
        self.asked.append(request.task)
        if request.task == muse.TASK_LAND_CHECK:
            told = json.loads(request.messages[0]["content"])
            self.looks.append(told)
            top = (told["went_to"] or [{"name": ""}])[0]["name"]
            if told["land_now"] is None:
                said = {"switch": True, "land": LANDS[top]}
            else:
                was = (told["land_now"]["went_to"] or [{"name": ""}])[0]["name"]
                said = {"switch": top != was and not self.stays,
                        # imagined all the same: a land given with "switch": false is never opened
                        "land": LANDS.get(top) or LANDS["Sea trip"]}
            return SimpleNamespace(text=json.dumps({"why": "w", "theme": top, "mood": "m", "feeling": "f",
                                                    "to_them": "t", **said}))
        if request.task == pw.TASK:
            if self.fail_grow_once:
                self.fail_grow_once = False
                raise RuntimeError("the design could not be made")
            self.rooms += 1
            # a new room each growth, the content said switched - and a land asked for: never one by itself
            return SimpleNamespace(text=json.dumps({
                "content_switch": {"switched": True, "what": "more"},
                "zones": [{"kind": "study", "name": f"Room {self.rooms}", "why": "w"}],
                "region": {"name": "Asked for", "why": "w", "biome": "desert", "layout": "grid", "palette": "day",
                           "architecture": "stone", "theme": "quiet", "landmark": "fountain"}}))
        return SimpleNamespace(text="{}")


def lived(switch_on=None, side=None):
    """Their tasks by the day: "Hive census" every day, "Sea trip" from `switch_on` instead; `side`: (from, to) - a side
    project for a few days beside the main one."""
    def tasks(since, until):
        start, end = date.fromisoformat(since[:10]), date.fromisoformat(until[:10])
        days = [(start + timedelta(days=n)).isoformat() for n in range((end - start).days)]
        out = {}
        for d in days:
            main = "Sea trip" if switch_on and d >= switch_on else "Hive census"
            out.setdefault(main, {})[d] = 240.0
            if side and side[0] <= d < side[1]:
                out.setdefault("Pond notes", {})[d] = 60.0
        return [{"id": name.lower().replace(" ", "-"), "title": name, "summary": "", "weight": sum(m.values()),
                 "materials": [], "pictures": [], "day_minutes": m, **({"leisure": True} if name == "Sea trip" else {})}
                for name, m in out.items()]
    return tasks


def keeper_in(folder, judge, tasks):
    return pw.PlayWorld(Path(folder), judge, CONFIG, tasks=tasks, earliest=lambda: FIRST,
                        feelings=lambda s, u: {"their_feelings": ["w"] * 6, "their_rhythm": ["d"] * 4})


def catch_up(keeper, now=NOW, most=8):
    for _ in range(most):
        keeper.grow(now)
        if not keeper.behind(keeper.load(), now):
            break
    return keeper.load()


def lands(world):
    return [r for r in world["regions"] if not r.get("district_of")]


class OneMainThemeOneLandTests(unittest.TestCase):
    def test_sixty_days_of_one_project_caught_up_is_one_land_that_grew(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            judge = Judge()
            keeper = keeper_in(folder, judge, lived())
            keeper.world()
            keeper.grow(NOW)                             # the first fifteen days: the first look opens the land
            world = keeper.load()
            self.assertEqual(len(lands(world)), 1)
            self.assertEqual(world["regions"][0]["scene"], "autumn_valley")
            first_rooms = sum(1 for z in world["zones"] if z.get("region") == "r1")
            keeper.grow(NOW)                             # the second fifteen days, the same main project
            world = keeper.load()
            self.assertEqual(len(lands(world)), 1, "two stretches of one project: one land")
            self.assertGreater(sum(1 for z in world["zones"] if z.get("region") == "r1"), first_rooms, "it grew")
            world = catch_up(keeper)
            self.assertFalse(keeper.behind(world, NOW))
            self.assertEqual(len(lands(world)), 1, "sixty days of one theme: one land")
            self.assertEqual({z.get("region") for z in world["zones"]}, {"r1"}, "every room in it")
            self.assertEqual([c["switch"] for c in world["land_checks"]], [True, False, False, False],
                             "a look each fifteen days of their life - the first one opening the land")
            self.assertEqual(judge.asked.count(muse.TASK_LAND_CHECK), 4)
            self.assertEqual([c["until"] for c in world["land_checks"]][:3], ["2026-10-17", "2026-11-01", "2026-11-16"])
            self.assertNotIn("play_world_mood", judge.asked, "the feeling's two calls gone")
            self.assertNotIn("play_world_mood_scene", judge.asked)
            # what the look was told: the land's own days, then these
            look = judge.looks[1]
            self.assertEqual(look["land_now"]["went_to"][0]["name"], "Hive census")
            self.assertEqual(look["went_to"][0], {"name": "Hive census", "hours": 60.0, "days": 15, "share": "100%"})
            self.assertEqual(world["regions"][0]["feeling"], "f", "the land's title says the stretch's feeling")


class ASwitchOfTheMainThemeTests(unittest.TestCase):
    def test_a_clear_switch_at_a_look_opens_a_new_land_and_it_then_grows(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            judge = Judge()
            keeper = keeper_in(folder, judge, lived(switch_on="2026-11-01"))
            keeper.world()
            world = catch_up(keeper)
            self.assertEqual([c["switch"] for c in world["land_checks"]], [True, False, True, False])
            self.assertEqual([r.get("scene") for r in lands(world)], ["autumn_valley", "summer_coast"])
            coast = lands(world)[1]
            self.assertEqual(coast["name"], "Asked for", "named as the growth named it")
            self.assertEqual((coast["biome"], coast["weather"]), (muse.MOOD_SCENES["summer_coast"]["biome"],
                                                                 muse.MOOD_SCENES["summer_coast"]["weather"]),
                             "its scene's land and weather, whatever the growth said")
            self.assertEqual(world["land_checks"][2]["opened"], coast["id"])
            self.assertNotIn("land_pending", world)
            # the look after it knows the new land's theme and stays
            self.assertEqual(judge.looks[3]["land_now"]["its_main_theme"], ["Sea trip"])
            self.assertTrue(any(z.get("region") == coast["id"] for z in world["zones"]), "the new land grows")

    def test_a_small_swing_is_no_new_land_whatever_was_imagined(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            judge = Judge(stays=True)                    # answers "switch": false - a new land imagined all the same
            keeper = keeper_in(folder, judge, lived(switch_on="2026-11-01"))
            keeper.world()
            world = catch_up(keeper)
            self.assertEqual(len(lands(world)), 1)
            self.assertEqual([c["switch"] for c in world["land_checks"]], [True, False, False, False])
        # a side project for a few days beside the main one
        with tempfile.TemporaryDirectory() as folder:
            judge = Judge()
            keeper = keeper_in(folder, judge, lived(side=("2026-11-05", "2026-11-09")))
            keeper.world()
            world = catch_up(keeper)
            self.assertEqual(len(lands(world)), 1, "a side project: the land stays")
            told = judge.looks[2]["went_to"]
            self.assertEqual([one["name"] for one in told], ["Hive census", "Pond notes"], "told, by the time it took")

    def test_a_switch_whose_growth_failed_opens_at_the_next_without_a_second_look(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            judge = Judge()
            keeper = keeper_in(folder, judge, lived(switch_on="2026-10-17"))
            keeper.world()
            keeper.grow(NOW)
            judge.fail_grow_once = True
            self.assertIn("error", keeper.grow(NOW))     # the look said switch; the design failed after it
            world = keeper.load()
            self.assertEqual(len(lands(world)), 1)
            self.assertEqual(world["land_pending"]["scene"], "summer_coast", "kept till it is opened")
            looks = judge.asked.count(muse.TASK_LAND_CHECK)
            keeper.grow(NOW)                             # the same days drawn again
            world = keeper.load()
            self.assertEqual(judge.asked.count(muse.TASK_LAND_CHECK), looks, "no second look for it")
            self.assertEqual([r.get("scene") for r in lands(world)], ["autumn_valley", "summer_coast"])
            self.assertNotIn("land_pending", world)


class BetweenTheLooksTests(unittest.TestCase):
    def test_grown_day_by_day_between_two_looks_no_call_and_no_land_whatever_the_growth_says(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            judge = Judge()
            keeper = keeper_in(folder, judge, lived(switch_on="2026-12-01"))
            keeper.world()
            world = catch_up(keeper)
            looks = judge.asked.count(muse.TASK_LAND_CHECK)
            for n in range(1, 15):                       # each next day, the new project from the first of them
                now = f"2026-12-{1 + n:02d}T12:00:00+00:00"
                keeper.grow(now)
            world = keeper.load()
            self.assertEqual(judge.asked.count(muse.TASK_LAND_CHECK), looks, "no look before fifteen days")
            self.assertEqual(len(lands(world)), 1, "the growth's switch and its land asked for open none")
            self.assertGreater(judge.rooms, 14, "it went on growing")
            self.assertIsNone(regions.may_leave(world, keeper.drawn_days(world)), "no great-change rule left")
            keeper.grow("2026-12-16T12:00:00+00:00")     # fifteen days after the last look
            world = keeper.load()
            self.assertEqual(judge.asked.count(muse.TASK_LAND_CHECK), looks + 1)
            self.assertEqual(len(lands(world)), 2, "the new main theme, at its look")


class AFullLandGrowsWiderTests(unittest.TestCase):
    def test_a_full_land_spreads_over_the_free_cell_beside_it_before_any_new_land(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper = keeper_in(folder, Judge(), lived())
            world = keeper.world()
            land = world["regions"][0]
            land.pop("closed", None)
            land.update(starter=False, scene="autumn_valley")
            self.assertTrue(keeper._widen_land(world, land))
            self.assertEqual(regions.spread_of(land), (2, 1))
            self.assertFalse(keeper._widen_land(world, {**land, "starter": True}), "the starting village is left")
            land["spread"] = [pw.SPREAD_MOST, pw.SPREAD_MOST]
            self.assertFalse(keeper._widen_land(world, land), "as wide as a land may be")


if __name__ == "__main__":
    unittest.main()
