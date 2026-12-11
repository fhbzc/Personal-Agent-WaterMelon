"""EVERY THING A KEEPSAKE (agent/playkeepsakes.py; the user, 2026-11-24: "你现在Play绘画的逻辑变一下 ... 我现在希望场景里的每个
Item，都是有纪念意义的。每个item都先做一个画，然后设计一个对应的像素风object"; "要求每个object都严格和user的某个阶段/行为/deliverable/
纪念意义的场景对应"; "房间里的小item不要太多，仅做简单装饰，核心还是keepsake"; "keepsake的东西每天的经历最多加3个，而不是画3个吧";
"那你所有的keepsakes需要有金光/高亮之类的，明显看出和其他item的区别"; "你设计的时候，是先基于内容做联想，然后基于这些联想搜索至少2张图，
以这个为基础做设计"; "我是怎么设计它的，不要机械的说诗是什么，就说一个设计想法和创意"; "没有含义的东西还是太多了，可能再砍一半"). A fake
model and a fake search throughout - nothing read from the web; everything here is made up."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import support  # noqa: F401

from personalized_agent.agent import playkeepsakes as ks
from personalized_agent.agent import playworld as pw
from personalized_agent.common.modules import module_of
from personalized_agent.models.usage_budget import tier_of

CONFIG = SimpleNamespace(get=lambda key, default=None: default)
WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
PLAY = (WEB / "play.js").read_text(encoding="utf-8").replace("\r", "")
SKY = (WEB / "play-sky.js").read_text(encoding="utf-8").replace("\r", "")

PAINTING = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128"><rect x="0" y="0" width="128" height="128" '
            'fill="#223344"/><circle cx="64" cy="70" r="30" fill="#ffcc00"/><path d="M10 120 L64 40 L118 120 Z" '
            'fill="#3a7a3a"/></svg>')
PIECE = ('<svg xmlns="http://www.w3.org/2000/svg"><rect x="0" y="200" width="64" height="48" fill="#884422"/>'
         '<circle cx="32" cy="190" r="20" fill="#ffdd66"/><rect x="8" y="230" width="16" height="18" fill="#222"/></svg>')
PIXELS = {"palette": ["#aa3300", "#ffdd66"], "rows": ["." * 3 + "0" * 10 + "." * 3] * 4 + ["." * 2 + "1" * 12 + "." * 2] * 12}
#: Two paintings found for its associations, and the design made from them with its painting.
FOUND = {"paintings": [{"title": "Melon Field at Dawn", "artist": "A. Painter", "year": "1890",
                        "url": "https://commons.example.org/melon-field", "shows": "rows of melons at dawn",
                        "association": "rows of green fruit"},
                       {"title": "The Patch Garden", "artist": "B. Printmaker", "url": "https://museum.example.org/patch",
                        "shows": "a small planted plot", "association": "a small planted plot"}]}
IDEA = ("A glass seed holding the melon rows of Melon Field at Dawn and the small plot of The Patch Garden - the first "
        "afternoon of the patch, sealed whole; it may surprise you that a whole field fits in your hand.")
DESIGNED = {"svg": PAINTING, "title": "Morning Rows", "name": "The First Seed",
            "what": "a glass seed with a tiny melon field inside", "idea": IDEA, "why": "This is where the melon patch began."}
_NO_WEB = mock.patch.object(pw.playfind, "from_url", return_value=False)


def setUpModule() -> None:
    _NO_WEB.start()                                      # a painting's picture never read from the web here


def tearDownModule() -> None:
    _NO_WEB.stop()


class ByTask:
    """A model answering each call by its task (a call tagged with its cause, "...:small", answered as its task)."""

    def __init__(self, said):
        self.said, self.asked = said, []

    def invoke(self, request, role=""):
        self.asked.append(request)
        base = request.task.split(":")[0]
        answer = self.said.get(request.task, self.said.get(base, {}))
        return SimpleNamespace(text=json.dumps(answer(request) if callable(answer) else answer))

    @property
    def tasks(self):
        return [one.task for one in self.asked]


def a_moment(ident="t1", when="2026-11-03", what="began the melon patch", task="t1"):
    return ks.moment("task", ident, when, what, "Melon Patch", task)


def conceived(zone, moment_id="task:t1", size="small", w=1, h=1, weight="ordinary", significance=8):
    # Over the bar a growth starts with (BAR_START, 2026-12-06) unless said otherwise.
    return {"moment": moment_id, "size": size, "w": w, "h": h, "zone": zone, "weight": weight, "significance": significance,
            **({"evidence": "the first release of the melon patch was shipped that day"} if weight == "milestone" else {}),
            "associations": [{"word": "melon", "association": "rows of green fruit"},
                             {"word": "patch", "association": "a small planted plot"}]}


def keeper_with(folder, said, moments=None, closed=True):
    said.setdefault(ks.TASK_KEEPSAKE_FIND, FOUND)           # its paintings found, its design made from them
    said.setdefault(ks.TASK_KEEPSAKE_PAINT, DESIGNED)
    pw.PlayWorld.START_CLOSED = closed
    try:
        keeper = pw.PlayWorld(Path(folder), ByTask(said), CONFIG,
                              moments=lambda since, until: list(moments if moments is not None else [a_moment()]))
        world = keeper.world()
    finally:
        pw.PlayWorld.START_CLOSED = True
    keeper._drawing = ("2026-11-01T00:00:00", "2026-11-15T00:00:00")
    return keeper, world


class NoKeepsakeWithoutAMomentTests(unittest.TestCase):
    def test_one_conceived_for_a_moment_not_in_the_record_is_refused(self) -> None:
        moments = {m["id"]: m for m in [a_moment()]}
        zones = {"z1": {"id": "z1", "kind": "home"}}
        said = {"keepsakes": [conceived("z1", "task:nowhere"), conceived("z1"), {**conceived("z1"), "moment": ""}]}
        read = ks.read_conceived(said, moments, zones, lambda z: True)
        self.assertEqual([one["moment"]["id"] for one in read], ["task:t1"], "only the moment found in the record")
        self.assertEqual(read[0]["moment"]["source_id"], "t1")
        self.assertEqual(read[0]["moment"]["when"], "2026-11-03")
        self.assertEqual(read[0]["moment"]["project"], "Melon Patch")

    def test_a_moment_says_its_time_and_what_happened_or_is_none(self) -> None:
        self.assertIsNone(ks.moment("task", "t1", "", "something"))
        self.assertIsNone(ks.moment("task", "t1", "2026-11-03", ""))
        self.assertIsNone(ks.moment("dream", "t1", "2026-11-03", "something"))

    def test_the_world_lays_none_without_its_moment(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper, world = keeper_with(folder, {})
            home = world["zones"][0]["id"]
            entry = {"id": "k1", "size": "small", "w": 1, "h": 1, "zone": home, "name": "x", "pixels": PIXELS}
            self.assertIsNone(keeper._lay_keepsake({**entry, "moment": {}}, "2026-11-15"))
            self.assertIsNone(keeper._lay_keepsake({**entry, "moment": {"id": "task:t1", "when": "2026-11-03"}}, "2026-11-15"))
            self.assertIsNotNone(keeper._lay_keepsake({**entry, "moment": a_moment()}, "2026-11-15"))
            laid = [one for one in keeper.world()["items"] if one.get("keepsake")]
            self.assertEqual(len(laid), 1)
            self.assertEqual(laid[0]["moment"]["id"], "task:t1")


class TheCapsHoldTests(unittest.TestCase):
    def world(self, keepsakes_in=None):
        zones = [{"id": f"z{n}", "region": "r1" if n <= 4 else "r2"} for n in range(1, 7)]
        items = [{"id": f"i{n}", "zone": zone, "keepsake": f"k{n}"} for n, zone in enumerate(keepsakes_in or [])]
        return {"zones": zones, "items": items}

    def asked(self, zone, day, n=0):
        return {"zone": zone, "moment": {"id": f"m{zone}{day}{n}", "when": day}}

    def test_five_a_day_of_their_life_only_a_guard_no_other_cap(self) -> None:
        """2026-12-06: fewer in all, "但是不要强制限制每天" - the bar decides (TheBarTests); five a day only a guard."""
        self.assertEqual(ks.DAY_MOST, 5)
        one_room_many_days = [self.asked("z1", "2026-11-%02d" % d) for d in range(1, 11)]
        kept = ks.within_caps(one_room_many_days, self.world(["z1"] * 5), {"keepsakes": {}})
        self.assertEqual(len(kept), 10, "no cap a room, a land or a growth")
        one_day = [self.asked(f"z{n % 6 + 1}", "2026-11-05", n) for n in range(7)]
        self.assertEqual(len(ks.within_caps(one_day, self.world(), {"keepsakes": {}})), 5, "five for that day at most")
        self.assertIn("list EVERY such moment of each day - no limit here", ks.conceive_system())
        self.assertIn("reaches a bar set from the user's own recent record", ks.conceive_system())
        self.assertNotIn("most significant", ks.conceive_system(), "no number a day told to the model")
        # Past the guard, the day's MOST SIGNIFICANT, not the first said (2026-11-24: "能选出每天最significant的3个吗").
        scored = [dict(self.asked(f"z{n % 6 + 1}", "2026-11-06", n), significance=s)
                  for n, s in enumerate([2, 9, 3, 7, 8, 6, 10])]
        kept = ks.within_caps(scored, self.world(), {"keepsakes": {}})
        self.assertEqual([one["significance"] for one in kept], [9, 7, 8, 6, 10], "the top five, in the order said")
        self.assertIn('"significance": <1-10>', ks.conceive_system())
        self.assertIn("THE BAR FOR A LARGE ONE ONLY", ks.conceive_system())

    def test_at_most_five_for_a_day_of_their_life_counted_by_the_moments_own_date(self) -> None:
        """2026-11-24: "keepsake的东西每天的经历最多加3个，而不是画3个吧" (five since 2026-12-06, a guard) - a past day caught
        up on gets its own."""
        library = {"keepsakes": {f"k{n}": {"moment": {"when": "2026-10-01"}} for n in range(5)}}
        kept = ks.within_caps([self.asked("z1", "2026-10-01"), self.asked("z2", "2026-10-02")], self.world(), library)
        self.assertEqual([one["moment"]["when"] for one in kept], ["2026-10-02"], "that day is full, the next is not")
        # Caught up a growth at a time: a past day's five come over two growths, never a sixth.
        library = {"keepsakes": {}}
        made = 0
        for growth in range(3):
            kept = ks.within_caps([self.asked(f"z{1 + growth}", "2026-09-10", n) for n in range(3)], self.world(), library)
            for one in kept:
                library["keepsakes"][f"k{made}"] = {"moment": one["moment"]}
                made += 1
        self.assertEqual(made, ks.DAY_MOST)

    def test_no_cap_a_room_or_a_land_any_more(self) -> None:
        """2026-11-24: "其它的限制都没有" (3 a room and 8 a land before)."""
        room_full = self.world(["z1", "z1", "z1"])
        self.assertEqual(len(ks.within_caps([self.asked("z1", "2026-11-01")], room_full, {"keepsakes": {}})), 1)
        land_full = self.world(["z1", "z1", "z2", "z2", "z3", "z3", "z4", "z4"])
        self.assertEqual(len(ks.within_caps([self.asked("z1", "2026-11-01")], land_full, {"keepsakes": {}})), 1)


def scored(day, s, n=0, milestone=False):
    return {"moment": f"task:m{day}{n}", "when": day, "s": s, **({"milestone": True} if milestone else {})}


class TheBarTests(unittest.TestCase):
    """2026-12-06: fewer drawn in all, never a fixed number a day - "能不能根据用户实际activity动态算threashold": the bar the
    top BAR_SHARE of the last BAR_DAYS days' candidates reach, never under BAR_LEAST, BAR_START till the scores reach
    back BAR_WARM_DAYS days; a milestone always made."""

    def test_fixed_while_the_scores_are_young_then_from_their_own_record(self) -> None:
        self.assertEqual((ks.BAR_SHARE, ks.BAR_DAYS, ks.BAR_WARM_DAYS, ks.BAR_START, ks.BAR_LEAST),
                         (0.35, 30, 14, 7.0, 6.0))
        young = {"scores": [scored("2026-12-%02d" % d, 10) for d in range(1, 6)]}
        self.assertEqual(ks.bar_of(young, "2026-12-06")[0], 7.0, "five days of scores: fixed")
        self.assertEqual(ks.bar_of({"keepsakes": {}}, "2026-12-06")[0], 7.0)
        # twenty candidates over twenty days, 1-10 twice: the top 35% (seven) reach 7
        record = {"scores": [scored("2026-11-%02d" % (10 + n), 1 + n % 10, n) for n in range(20)]}
        bar, how = ks.bar_of(record, "2026-12-01")
        self.assertEqual(bar, 7.0)
        self.assertIn("35% of 20 candidates", how)
        # a stretch of many achievements raises it; a quiet one lowers it, never under 6
        busy = {"scores": [scored("2026-11-%02d" % (10 + n), 9, n) for n in range(20)]}
        self.assertEqual(ks.bar_of(busy, "2026-12-01")[0], 9.0)
        quiet = {"scores": [scored("2026-11-%02d" % (10 + n), 3, n) for n in range(20)]}
        self.assertEqual(ks.bar_of(quiet, "2026-12-01")[0], 6.0)
        # only the last 30 days count: an old high stretch left behind
        old_high = {"scores": [scored("2026-09-%02d" % (1 + n), 10, n) for n in range(10)]
                    + [scored("2026-11-%02d" % (10 + n), 6, n) for n in range(10)]}
        self.assertEqual(ks.bar_of(old_high, "2026-12-01")[0], 6.0)

    def test_the_bar_then_the_guard_a_milestone_always(self) -> None:
        world = {"zones": [{"id": "z1"}], "items": []}
        asked = [{"zone": "z1", "moment": {"id": f"m{n}", "when": "2026-11-06"}, "significance": s, "weight": w}
                 for n, (s, w) in enumerate([(6, "ordinary"), (7, "ordinary"), (9, "ordinary"), (5, "milestone")])]
        kept = ks.within_caps(asked, world, {"keepsakes": {}}, bar=7.0)
        self.assertEqual([one["moment"]["id"] for one in kept], ["m1", "m2", "m3"], "under the bar left; a milestone made")
        many = [{"zone": "z1", "moment": {"id": f"m{n}", "when": "2026-11-07"}, "significance": 9} for n in range(4)]
        self.assertEqual(len(ks.within_caps(many, world, {"keepsakes": {}}, bar=7.0)), 4, "a day of many: many")

    def test_every_candidate_scored_and_kept_the_newest_sixty_days(self) -> None:
        moments = {m["id"]: m for m in [a_moment("t1", "2026-11-03"), a_moment("t2", "2026-11-04")]}
        found = {"keepsakes": [{"moment": "task:t1", "significance": 4}, {"moment": "task:t1", "significance": 9},
                               {"moment": "task:t2", "significance": "high"}, {"moment": "task:none", "significance": 9},
                               {"moment": "task:t2", "significance": 12, "weight": "milestone"}]}
        self.assertEqual(ks.scores_of(found, moments),
                         [{"moment": "task:t1", "when": "2026-11-03", "s": 4.0},
                          {"moment": "task:t2", "when": "2026-11-04", "s": 10.0, "milestone": True}],
                         "each moment given once, whether made or not; none unscored or not given")
        library = {"keepsakes": {}, "scores": [scored("2026-08-01", 9), {"moment": "task:t1", "when": "2026-11-03", "s": 2}]}
        ks.keep_scores(library, ks.scores_of(found, moments), "2026-11-15")
        self.assertEqual([(one["moment"], one["s"]) for one in library["scores"]],
                         [("task:t1", 4.0), ("task:t2", 10.0)], "scored again: the newest; older than 60 days: gone")
        with tempfile.TemporaryDirectory() as folder:
            ks.keep_library(Path(folder), library)
            self.assertEqual(ks.load_library(Path(folder))["scores"], library["scores"], "kept beside the keepsakes")

    def test_the_conceiving_call_scores_on_one_fixed_scale(self) -> None:
        system = ks.conceive_system()
        self.assertIn("never against the other moments of its day", system)
        self.assertIn("9-10 a milestone", system)
        self.assertIn("7-8 a real step of their work completed or a deliverable handed over", system)
        self.assertNotIn("judge each day's moments against each other", system)

    def test_a_growth_makes_only_those_over_the_bar_and_keeps_every_score(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            said = {ks.TASK_KEEPSAKE_PIXELS: {"pixels": PIXELS}, ks.TASK_KEEPSAKE_LOOK: {}}
            moments = [a_moment("t1", "2026-11-03"), a_moment("t2", "2026-11-03", "began the bean row", "t2")]
            keeper, world = keeper_with(folder, said, moments)
            home = world["zones"][0]["id"]
            said[ks.TASK_KEEPSAKE_CONCEIVE] = {"keepsakes": [conceived(home, "task:t1", significance=5),
                                                             conceived(home, "task:t2", significance=8)]}
            self.assertEqual(keeper._keepsakes("2026-11-15T10:00:00"), 1)
            library = ks.load_library(Path(folder))
            self.assertEqual([one["moment"]["id"] for one in library["keepsakes"].values()], ["task:t2"])
            self.assertEqual(sorted((one["moment"], one["s"]) for one in library["scores"]),
                             [("task:t1", 5.0), ("task:t2", 8.0)])


def unreadable_then(pixels_said):
    """The object's call: unreadable the first time(s) it is asked, then as `pixels_said` says."""
    answers = list(pixels_said)
    return lambda request: answers.pop(0) if len(answers) > 1 else answers[0]


class HalfMadeTests(unittest.TestCase):
    """2026-12-06: "已经花的钱不白扔" - an object that could not be read kept half-made, finished from its object on; and in a
    Debugger build why it could not be read: "是否被截断、答案多长、有几个 JSON、卡在哪一项检查。不记内容"."""

    def test_finished_at_the_next_growth_from_its_object_no_search_no_painting(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            said = {ks.TASK_KEEPSAKE_PIXELS: unreadable_then([{"pixels": {"palette": ["red"], "rows": []}},
                                                              {"pixels": PIXELS}]),
                    ks.TASK_KEEPSAKE_LOOK: {}}
            keeper, world = keeper_with(folder, said)
            said[ks.TASK_KEEPSAKE_CONCEIVE] = {"keepsakes": [conceived(world["zones"][0]["id"])]}
            self.assertEqual(keeper._keepsakes("2026-11-15T10:00:00"), 0)
            self.assertEqual(keeper.models.tasks, [ks.TASK_KEEPSAKE_CONCEIVE, ks.TASK_KEEPSAKE_FIND + ":small",
                                                   ks.TASK_KEEPSAKE_PAINT + ":small", ks.TASK_KEEPSAKE_PIXELS + ":small"])
            kept = ks.half_made(Path(folder))
            self.assertEqual([(one["moment"]["id"], one["tries"]) for one in kept], [("task:t1", 1)])
            self.assertEqual(ks.load_library(Path(folder))["keepsakes"], {}, "nothing in the library yet")
            keeper.models.asked.clear()
            self.assertEqual(keeper._keepsakes("2026-11-16T10:00:00"), 1)
            self.assertEqual(keeper.models.tasks, [ks.TASK_KEEPSAKE_PIXELS + ":small", ks.TASK_KEEPSAKE_LOOK + ":small"],
                             "from its object on: no search, no painting, its moment not conceived again")
            made = keeper.models.asked[0].messages[0]["content"]
            self.assertIn("Morning Rows", made[0]["text"], "its painting told as before")
            self.assertIn("Melon Field at Dawn", made[0]["text"])
            library = ks.load_library(Path(folder))["keepsakes"]
            self.assertEqual([(one["moment"]["id"], one["name"]) for one in library.values()], [("task:t1", "The First Seed")])
            self.assertEqual([p["title"] for p in library["k1"]["paintings"]], ["Melon Field at Dawn", "The Patch Garden"])
            self.assertEqual(ks.half_made(Path(folder)), [], "finished: no longer half-made")
            self.assertEqual(sum(1 for one in keeper.world()["items"] if one.get("keepsake")), 1)

    def test_given_up_after_three_tries_then_offered_again(self) -> None:
        self.assertEqual(ks.HALF_MADE_TRIES, 3)
        with tempfile.TemporaryDirectory() as folder:
            said = {ks.TASK_KEEPSAKE_PIXELS: {"pixels": {}}, ks.TASK_KEEPSAKE_LOOK: {}}
            keeper, world = keeper_with(folder, said)
            said[ks.TASK_KEEPSAKE_CONCEIVE] = {"keepsakes": [conceived(world["zones"][0]["id"])]}
            for day in (15, 16):
                self.assertEqual(keeper._keepsakes(f"2026-11-{day}T10:00:00"), 0)
            self.assertEqual(ks.half_made(Path(folder))[0]["tries"], 2)
            keeper.models.asked.clear()
            self.assertEqual(keeper._keepsakes("2026-11-17T10:00:00"), 0)
            self.assertEqual(ks.half_made(Path(folder)), [], "the third try: given up")
            self.assertEqual(keeper.models.tasks[0], ks.TASK_KEEPSAKE_PIXELS + ":small")
            keeper.models.asked.clear()
            keeper._keepsakes("2026-11-18T10:00:00")
            self.assertEqual(keeper.models.tasks[0], ks.TASK_KEEPSAKE_CONCEIVE, "its moment offered again")

    def test_kept_half_made_when_the_object_was_never_asked(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            def held(request):
                raise RuntimeError("tokens held")
            keeper, world = keeper_with(folder, {ks.TASK_KEEPSAKE_PIXELS: held, ks.TASK_KEEPSAKE_LOOK: {}})
            keeper.models.said[ks.TASK_KEEPSAKE_CONCEIVE] = {"keepsakes": [conceived(world["zones"][0]["id"])]}
            self.assertEqual(keeper._keepsakes("2026-11-15T10:00:00"), 0)
            self.assertEqual([one["tries"] for one in ks.half_made(Path(folder))], [0], "its search and painting kept")

    def test_a_world_drawn_again_drops_its_half_made(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper, world = keeper_with(folder, {ks.TASK_KEEPSAKE_PIXELS: {"pixels": {}}, ks.TASK_KEEPSAKE_LOOK: {}})
            keeper.models.said[ks.TASK_KEEPSAKE_CONCEIVE] = {"keepsakes": [conceived(world["zones"][0]["id"])]}
            keeper._keepsakes("2026-11-15T10:00:00")
            self.assertEqual(len(ks.half_made(Path(folder))), 1)
            world = keeper.world()
            world["born"] = "2026-12-01T00:00:00+00:00"
            keeper.save(world)
            keeper.models.said[ks.TASK_KEEPSAKE_PIXELS] = {"pixels": PIXELS}
            keeper.models.asked.clear()
            keeper._keepsakes("2026-11-16T10:00:00")
            self.assertEqual(ks.half_made(Path(folder)), [])
            self.assertEqual(keeper.models.tasks[0], ks.TASK_KEEPSAKE_CONCEIVE, "made again from the start for this world")

    def test_why_said_in_a_debugger_build_only_never_a_word_of_it(self) -> None:
        secret_word = "Harbourfinch"
        two = '{"pixels": {"palette": ["#112233"], "rows": ["1"]}} then again {"name": "' + secret_word + '"}'
        said = {"pixels": {"palette": ["#112233"], "rows": ["1"]}}
        line = ks.object_failure(two, False, said, 1, 1, False)
        self.assertEqual(line, f"cut off at the output limit: no; {len(two)} characters; 2 whole JSON object(s); "
                               "stopped at: 1 pixels coloured, 12 at least (1 rows)")
        self.assertNotIn(secret_word, line)
        self.assertIn("stopped at: JSON begun and not finished",
                      ks.object_failure('{"pixels": {"palette": ["#1', True, {}, 1, 1, False))
        self.assertIn("cut off at the output limit: yes", ks.object_failure('{"pixels": {', True, {}, 1, 1, False))
        self.assertIn("stopped at: no colour as #rrggbb (2 said)",
                      ks.object_failure("{}", False, {"pixels": {"palette": ["red", "#abc"], "rows": ["1"]}}, 1, 1, False))
        self.assertIn("stopped at: no JSON", ks.object_failure("I could not.", False, {}, 1, 1, False))
        self.assertIn("stopped at: no \"pixels\"", ks.object_failure('{"name": "x"}', False, {"name": "x"}, 1, 1, False))
        self.assertIn("stopped at: no picture to build (svg)", ks.object_failure('{"name": "x"}', False, {"name": "x"}, 4, 3, True))
        for built, logged in ((True, True), (False, False)):
            with tempfile.TemporaryDirectory() as folder, \
                    mock.patch("personalized_agent.build_flags.debugger_available", return_value=built):
                keeper, world = keeper_with(folder, {ks.TASK_KEEPSAKE_PIXELS: {"pixels": {"palette": ["red"], "rows": []}},
                                                     ks.TASK_KEEPSAKE_LOOK: {}})
                keeper.models.said[ks.TASK_KEEPSAKE_CONCEIVE] = {"keepsakes": [conceived(world["zones"][0]["id"])]}
                with self.assertLogs("personalized_agent.agent.playworld", level="INFO") as logs:
                    keeper._keepsakes("2026-11-15T10:00:00")
                why = [one for one in logs.output if "why a keepsake's object could not be read" in one]
                self.assertEqual(bool(why), logged)
                if logged:
                    self.assertIn("stopped at: no colour as #rrggbb (1 said)", why[0])
                    self.assertIn("1 whole JSON object(s)", why[0])


class PaintedThenMadeThenLookedAtTests(unittest.TestCase):
    def test_paint_then_pixels_then_one_look_and_the_painting_kept(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            said = {ks.TASK_KEEPSAKE_PIXELS: {"pixels": PIXELS, "name": "The First Seed", "why": "w"},
                    ks.TASK_KEEPSAKE_LOOK: {"pixels": PIXELS, "looked": "a brighter sun"}}
            keeper, world = keeper_with(folder, said)
            home = world["zones"][0]["id"]
            said[ks.TASK_KEEPSAKE_CONCEIVE] = {"keepsakes": [conceived(home), conceived(home, "task:nope")]}
            self.assertEqual(keeper._keepsakes("2026-11-15T10:00:00"), 1)
            self.assertEqual(keeper.models.tasks, [ks.TASK_KEEPSAKE_CONCEIVE, ks.TASK_KEEPSAKE_FIND + ":small",
                                                   ks.TASK_KEEPSAKE_PAINT + ":small", ks.TASK_KEEPSAKE_PIXELS + ":small",
                                                   ks.TASK_KEEPSAKE_LOOK + ":small"])
            find = keeper.models.asked[1]
            self.assertTrue(find.builtin_web, "searched on the web")
            self.assertIn("rows of green fruit", find.messages[0]["content"], "by its associations")
            # designed from the paintings found
            design = keeper.models.asked[2].messages[0]["content"][0]["text"]
            self.assertIn("Melon Field at Dawn", design)
            self.assertIn("The Patch Garden", design)
            # the object made from the painting: shown it, and its words besides
            made = keeper.models.asked[3].messages[0]["content"]
            self.assertIn("Morning Rows", made[0]["text"])
            self.assertIn("<svg", made[0]["text"])
            self.assertIn("Melon Field at Dawn", made[0]["text"])
            # 2026-11-24 ("1-5都做吧"; "修好"): the object and its look on one system prompt, its size told with it, the
            # look's own instructions in its message - and the paintings' search really searching: the web tools
            # named, its guard given (playfind.web_invoke).
            pixels, look = keeper.models.asked[3], keeper.models.asked[4]
            self.assertEqual(pixels.system, look.system)
            self.assertEqual(pixels.language, look.language)
            self.assertEqual(json.loads(made[0]["text"])["object_size"],
                             {"tiles": "1 x 1", "pixels_across": 16, "rows_down": 16})
            self.assertEqual(ks.pixels_system(1, 1), ks.pixels_system(2, 3), "no size in the instructions")
            self.assertIn("now_look_at_it", look.messages[0]["content"][0]["text"])
            self.assertEqual(sorted(tool.name for tool in find.tools), ["fetch_page", "web_search"])
            self.assertIsNotNone(find.web_guard)
            self.assertTrue(callable(find.tool_runner))
            library = ks.load_library(Path(folder))["keepsakes"]
            self.assertEqual(list(library), ["k1"])
            self.assertIn("<circle", library["k1"]["painting_svg"], "the painting kept")
            self.assertEqual(library["k1"]["looked"], "a brighter sun")
            item = next(one for one in keeper.world()["items"] if one.get("keepsake"))
            self.assertEqual((item["kind"], item["w"], item["h"], item["zone"]), ("keepsake", 1, 1, home))
            self.assertEqual(item["moment"]["id"], "task:t1")
            self.assertEqual(item["days"], ["2026-11-03", "2026-11-03"])
            self.assertEqual(item["keepsake_idea"], IDEA)
            self.assertEqual(item["name"], "The First Seed")
            self.assertEqual([(p["title"], p["artist"], p["url"]) for p in item["paintings"]],
                             [("Melon Field at Dawn", "A. Painter", "https://commons.example.org/melon-field"),
                              ("The Patch Garden", "B. Printmaker", "https://museum.example.org/patch")])
            self.assertEqual(library["k1"]["associations"][0], {"word": "melon", "association": "rows of green fruit"})
            if item.get("painting"):                     # rendered and kept as a picture beside the world
                self.assertTrue((Path(folder) / "pictures" / f"{item['painting']}.jpg").is_file())
                self.assertIsNotNone(keeper.picture(item["painting"]))
            else:
                self.assertIn("<svg", item["painting_svg"])
            # its moment never made into a keepsake twice
            keeper.models.asked.clear()
            self.assertEqual(keeper._keepsakes("2026-11-15T11:00:00"), 0)
            self.assertEqual(keeper.models.tasks, [], "nothing left to conceive")

    def test_a_large_one_is_a_great_piece_outdoors_drawn_after_its_painting(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            said = {ks.TASK_KEEPSAKE_PIXELS: {"svg": PIECE, "name": "The Melon Lantern", "why": "w"},
                    ks.TASK_KEEPSAKE_LOOK: {}}
            keeper, world = keeper_with(folder, said, closed=False)
            garden = keeper._add_zone(world, "garden", "Garden", "Where they rest.", "2026-11-05")
            keeper._resize(world, garden, 14, 10)
            keeper.save(world)
            said[ks.TASK_KEEPSAKE_CONCEIVE] = {"keepsakes": [
                conceived(world["zones"][0]["id"], size="large", w=4, h=3, weight="milestone"),
                conceived(garden["id"], size="large", w=4, h=3, weight="milestone")]}
            self.assertEqual(keeper._keepsakes("2026-11-15T10:00:00"), 1)
            self.assertIn(ks.TASK_KEEPSAKE_PIXELS + ":large", keeper.models.tasks)
            pixels_call = next(one for one in keeper.models.asked if one.task.startswith(ks.TASK_KEEPSAKE_PIXELS))
            self.assertIn("THIS GREAT PIECE IS A KEEPSAKE", pixels_call.system)
            # 2026-11-24: a large one designed from the paintings found the same way, and given them
            self.assertIn(ks.TASK_KEEPSAKE_FIND + ":large", keeper.models.tasks)
            self.assertIn("Melon Field at Dawn", pixels_call.messages[0]["content"][0]["text"])
            item = next(one for one in keeper.world()["items"] if one.get("keepsake"))
            self.assertEqual(len(item["paintings"]), 2)
            self.assertEqual(item["keepsake_idea"], IDEA)
            self.assertEqual((item["kind"], item["zone"], item["w"], item["h"], item["size"]), ("piece", garden["id"], 4, 3, "large"))
            self.assertIn("<svg", item["spec"]["svg"])

    def test_a_large_one_for_an_ordinary_moment_is_made_small_however_large_its_place(self) -> None:
        """2026-11-24: "画大件设计的时候，和场景大小/物品多少无关，只有在用户取得significant achievenment ... 才会画"."""
        moments = {m["id"]: m for m in [a_moment()]}
        zones = {"g": {"id": "g", "kind": "garden"}}
        outdoors = lambda z: False                       # noqa: E731
        for said in (conceived("g", size="large", w=6, h=5),                          # ordinary
                     {**conceived("g", size="large", w=6, h=5), "weight": "milestone"},    # no evidence
                     {**conceived("g", size="large", w=6, h=5), "weight": ""}):
            read = ks.read_conceived({"keepsakes": [said]}, moments, zones, outdoors)
            self.assertEqual((read[0]["size"], read[0]["weight"]), ("small", "ordinary"))
            self.assertLessEqual(read[0]["w"] * read[0]["h"], 2 * 5)
        read = ks.read_conceived({"keepsakes": [conceived("g", size="large", w=6, h=5, weight="milestone")]},
                                 moments, zones, outdoors)
        self.assertEqual((read[0]["size"], read[0]["w"], read[0]["h"], read[0]["weight"]), ("large", 6, 5, "milestone"))
        self.assertIn("shipped", read[0]["evidence"])
        self.assertIn("ONLY A MILESTONE MAY BE LARGE", ks.conceive_system())
        with tempfile.TemporaryDirectory() as folder:
            said = {ks.TASK_KEEPSAKE_PIXELS: {"pixels": PIXELS}, ks.TASK_KEEPSAKE_LOOK: {}}
            keeper, world = keeper_with(folder, said, closed=False)
            garden = keeper._add_zone(world, "garden", "Garden", "Where they rest.", "2026-11-05")
            keeper._resize(world, garden, 14, 10)
            keeper.save(world)
            said[ks.TASK_KEEPSAKE_CONCEIVE] = {"keepsakes": [conceived(garden["id"], size="large", w=6, h=4)]}
            self.assertEqual(keeper._keepsakes("2026-11-15T10:00:00"), 1)
            self.assertNotIn(ks.TASK_KEEPSAKE_PIXELS + ":large", keeper.models.tasks, "no large design drawn")
            item = next(one for one in keeper.world()["items"] if one.get("keepsake"))
            self.assertEqual((item["kind"], item["size"], item["weight"]), ("keepsake", "small", "ordinary"))
            # and the world lays no large one but a milestone's
            entry = {"id": "k9", "size": "large", "w": 4, "h": 3, "zone": garden["id"], "name": "x", "moment": a_moment(),
                     "spec": {"svg": PIECE}, "weight": "ordinary"}
            self.assertIsNone(keeper._lay_keepsake(entry, "2026-11-15"))
            self.assertIsNotNone(keeper._lay_keepsake({**entry, "weight": "milestone"}, "2026-11-15"))

    def test_no_large_design_drawn_for_a_station_a_building_or_a_piece_left_undrawn(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper, world = keeper_with(folder, {"play_world_piece": {"svg": PIECE, "name": "a station"}}, closed=False)
            ground = keeper._add_zone(world, "garden", "Ground", "w", "2026-11-05")
            keeper._resize(world, ground, 12, 8)
            world["items"].append({"id": "i80", "zone": ground["id"], "kind": "piece", "x": ground["x"] + 2,
                                   "y": ground["y"] + 3, "name": "an undrawn piece"})
            keeper.save(world)
            ask = {"kit": "composite", "x": ground["x"] + 1, "y": ground["y"] + 2, "w": 4, "h": 3, "station": "rails",
                   "what": "a station for the train"}
            self.assertEqual(keeper._build_pieces(ground["id"], [ask], "2026-11-15", reuse_only=True), 0)
            self.assertEqual(keeper._finish_pieces("2026-11-15"), 0)
            self.assertEqual(keeper.models.tasks, [], "nothing drawn")
            self.assertIn("i80", {one["id"] for one in keeper.world()["items"]}, "left as it is")
            # one made before is used again as it was - no call
            library = keeper._made_library()
            library.setdefault("pieces", {})["rails station"] = {"kit": "composite", "w": 4, "h": 3, "station": "rails",
                                                                 "spec": {"svg": PIECE, "name": "Rails"}}
            keeper._library = library
            self.assertEqual(keeper._build_pieces(ground["id"], [{**ask, "use": "rails station"}], "2026-11-15",
                                                  reuse_only=True), 1)
            self.assertEqual(keeper.models.tasks, [])
        source = Path(pw.__file__).read_text(encoding="utf-8")
        self.assertEqual(source.count("**self._reuse_only())"), 2, "a city's buildings and the stations")
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(keeper_with(folder, {})[0]._reuse_only(), {"reuse_only": True})
        self.assertIn('{"use": base} if base and self.KEEPSAKE_WAY', source)

    def test_a_large_one_without_two_paintings_found_is_not_made_either(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            said = {ks.TASK_KEEPSAKE_FIND: {"paintings": FOUND["paintings"][:1]}}
            keeper, world = keeper_with(folder, said, closed=False)
            garden = keeper._add_zone(world, "garden", "Garden", "Where they rest.", "2026-11-05")
            keeper._resize(world, garden, 14, 10)
            keeper.save(world)
            said[ks.TASK_KEEPSAKE_CONCEIVE] = {"keepsakes": [conceived(garden["id"], size="large", w=4, h=3,
                                                                       weight="milestone")]}
            self.assertEqual(keeper._keepsakes("2026-11-15T10:00:00"), 0)
            self.assertNotIn(ks.TASK_KEEPSAKE_PIXELS + ":large", keeper.models.tasks)

    def test_associated_from_the_moments_own_words_then_two_paintings_at_least_else_none_till_later(self) -> None:
        """2026-11-24: "先基于内容做联想，然后基于这些联想搜索至少2张图" - "只找画"."""
        moment_ = ks.moment("task", "t9", "2026-11-06", "shipped the Aria warehouse release, 11,820 progress",
                            "Aria warehouse", "t9")
        tied = ks.associations_of([{"word": "warehouse", "association": "shelves and crates under high roofs"},
                                   {"word": "rain", "association": "a rain gauge for persistence"},
                                   {"word": "release", "association": "ships leaving a harbour"},
                                   {"word": "Warehouse", "association": "the same word again"}], moment_)
        self.assertEqual([a["word"] for a in tied], ["warehouse", "release"], "only words of the moment itself, once each")
        zones, outdoors = {"z": {"id": "z", "kind": "home"}}, (lambda z: True)
        one = {"moment": "task:t9", "zone": "z", "size": "small", "associations": [
            {"word": "rain", "association": "a rain gauge"}, {"word": "persistence", "association": "a dripping tap"}]}
        self.assertEqual(ks.read_conceived({"keepsakes": [one]}, {moment_["id"]: moment_}, zones, outdoors), [],
                         "associations not from its own content: refused")
        # its paintings: real ones for its associations, two at least
        associations = [{"word": "melon", "association": "rows of green fruit"},
                        {"word": "patch", "association": "a small planted plot"}]
        self.assertEqual(len(ks.read_found(FOUND, associations)), 2)
        self.assertEqual(ks.read_found({"paintings": FOUND["paintings"][:1]}, associations), [], "one is not enough")
        stray = {"paintings": [FOUND["paintings"][0], {**FOUND["paintings"][1], "association": "a rainy day"}]}
        self.assertEqual(ks.read_found(stray, associations), [], "found for another association")
        no_page = {"paintings": [FOUND["paintings"][0], {**FOUND["paintings"][1], "url": "not an address"}]}
        self.assertEqual(ks.read_found(no_page, associations), [])
        # Web material too, not only famous paintings (2026-11-24: "我说的画不只是艺术名著，也包括网络素材"); a maker
        # only where known.
        self.assertIn("not only famous paintings", ks.find_system())
        self.assertNotIn("never a photograph of", ks.find_system())
        makerless = {"paintings": [{**one, "artist": ""} for one in FOUND["paintings"]]}
        self.assertEqual(len(ks.read_found(makerless, associations)), 2)
        with tempfile.TemporaryDirectory() as folder:
            said = {ks.TASK_KEEPSAKE_FIND: {"paintings": []}, ks.TASK_KEEPSAKE_PIXELS: {"pixels": PIXELS},
                    ks.TASK_KEEPSAKE_LOOK: {}}
            keeper, world = keeper_with(folder, said)
            said[ks.TASK_KEEPSAKE_CONCEIVE] = {"keepsakes": [conceived(world["zones"][0]["id"])]}
            self.assertEqual(keeper._keepsakes("2026-11-15T10:00:00"), 0, "none found: none made")
            self.assertNotIn(ks.TASK_KEEPSAKE_PAINT + ":small", keeper.models.tasks, "nothing invented")
            self.assertEqual(ks.load_library(Path(folder))["keepsakes"], {})
            said[ks.TASK_KEEPSAKE_FIND] = FOUND                # found at a later growth: made then
            self.assertEqual(keeper._keepsakes("2026-11-15T12:00:00"), 1)

    def test_no_painting_nothing_made(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper, world = keeper_with(folder, {ks.TASK_KEEPSAKE_PAINT: {**DESIGNED, "svg": ""}})
            keeper.models.said[ks.TASK_KEEPSAKE_CONCEIVE] = {"keepsakes": [conceived(world["zones"][0]["id"])]}
            self.assertEqual(keeper._keepsakes("2026-11-15T10:00:00"), 0)
            self.assertNotIn(ks.TASK_KEEPSAKE_PIXELS + ":small", keeper.models.tasks, "the object only from a painting")

    def test_each_one_of_a_kind_a_world_drawn_again_makes_its_own(self) -> None:
        """The user, 2026-11-25: "keepsake每个都是独一无二的，不要re-use了"."""
        with tempfile.TemporaryDirectory() as folder:
            said = {ks.TASK_KEEPSAKE_PIXELS: {"pixels": PIXELS}, ks.TASK_KEEPSAKE_LOOK: {}}
            keeper, world = keeper_with(folder, said)
            said[ks.TASK_KEEPSAKE_CONCEIVE] = {"keepsakes": [conceived(world["zones"][0]["id"])]}
            self.assertEqual(keeper._keepsakes("2026-11-15T10:00:00"), 1)
            first = ks.load_library(Path(folder))["keepsakes"]
            self.assertEqual([one["world"] for one in first.values()], [world["born"]], "kept with its world")
            (Path(folder) / "world.json").unlink()        # drawn again from the start
            again_said = {ks.TASK_KEEPSAKE_PIXELS: {"pixels": PIXELS}, ks.TASK_KEEPSAKE_LOOK: {}}
            again, fresh = keeper_with(folder, again_said)
            fresh["born"] = "2026-12-01T00:00:00+00:00"   # another world
            again.save(fresh)
            again_said[ks.TASK_KEEPSAKE_CONCEIVE] = {"keepsakes": [conceived(fresh["zones"][0]["id"])]}
            self.assertEqual(again._keepsakes("2026-11-16"), 1)
            self.assertTrue(any(t.startswith(ks.TASK_KEEPSAKE_CONCEIVE) for t in again.models.tasks), "conceived again")
            asked = json.loads(next(r.messages[0]["content"] for r in again.models.asked
                                    if r.task.split(":")[0] == ks.TASK_KEEPSAKE_CONCEIVE))
            self.assertNotIn("kept_before", asked, "the world before's keepsakes are not this one's")
            library = ks.load_library(Path(folder))["keepsakes"]
            self.assertEqual(len(library), 2, "both kept, each with its world")
            item = next(one for one in again.world()["items"] if one.get("keepsake"))
            self.assertEqual(library[item["keepsake"]]["world"], fresh["born"])


class TheBareStructureTests(unittest.TestCase):
    def test_bare_furniture_from_the_catalogue_is_still_laid_and_filler_is_not(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            keeper, world = keeper_with(folder, {})
            self.assertEqual(sorted(one["kind"] for one in world["items"]), ["bed", "lamp", "window"],
                             "a new world's home begins with its bed, its window and its lamp")
            home = world["zones"][0]["id"]
            said = {"items": [{"zone": home, "kind": "table", "name": "a table", "why": "w"},
                              {"zone": home, "kind": "chair", "name": "a chair", "why": "w"},
                              {"zone": home, "kind": "pixel_art", "name": "drawn", "why": "w", "pixels": PIXELS},
                              {"zone": home, "kind": "statue_of", "name": "statue", "why": "w"},
                              {"zone": home, "kind": "frame", "name": "a frame", "why": "w"}],
                    "story": [{"task": "t1", "step": "s1", "name": "the first demo", "why": "w"}]}
            keeper.apply(said, [], "2026-11-15T10:00:00", ("2026-11-01", "2026-11-15"))
            kinds = sorted(one["kind"] for one in keeper.world()["items"])
            # the table laid; the chair not - its bed, window and lamp and the table are its four pieces (STRUCTURE_MOST)
            self.assertEqual(kinds, ["bed", "lamp", "table", "window"])

    def test_a_rooms_small_things_are_few(self) -> None:
        """2026-11-24: "房间里的小item不要太多，仅做简单装饰，核心还是keepsake"; then "没有含义的东西还是太多了，可能再砍一半"."""
        laid = {"floor": [{"kind": "chair", "x": n, "y": 1} for n in range(12)]
                + [{"kind": "candle", "x": n, "y": 2} for n in range(9)]
                + [{"kind": "pixel_art", "x": 0, "y": 3}, {"kind": "piece", "x": 1, "y": 3}],
                "wall": [{"kind": "frame", "x": 0}], "under": [], "on": [], "hang": []}
        held = pw.PlayWorld._hold_plain(laid, [{"kind": "bed"}, {"kind": "candle"}], open_air=False)
        kinds = [one["kind"] for layer in ("floor", "wall", "under", "on", "hang") for one in held[layer]]
        self.assertEqual(kinds.count("chair"), ks.STRUCTURE_MOST - 1, "the bed there counted")
        self.assertEqual(kinds.count("candle"), ks.DECOR_MOST - 1, "the candle there counted")
        self.assertNotIn("pixel_art", kinds)
        self.assertNotIn("piece", kinds)
        self.assertNotIn("frame", kinds)
        self.assertEqual((ks.STRUCTURE_MOST, ks.DECOR_MOST), (4, 2), "halved")
        # a room over the caps already keeps what it has, and is given nothing more plain
        full = [{"kind": "chair"}] * 6 + [{"kind": "candle"}] * 3
        more = {"floor": [{"kind": "table", "x": 0, "y": 0}, {"kind": "candle", "x": 1, "y": 0}], "wall": [], "under": [],
                "on": [], "hang": []}
        self.assertEqual(pw.PlayWorld._hold_plain(more, full, open_air=False)["floor"], [])
        # an open place's scenery is not held
        trees = {"floor": [{"kind": "tree", "x": n, "y": 0} for n in range(20)], "wall": [], "under": [], "on": [], "hang": []}
        self.assertEqual(len(pw.PlayWorld._hold_plain(trees, [], open_air=True)["floor"]), 20)

    def test_the_room_design_is_told_and_offered_only_the_bare_structure(self) -> None:
        note = pw.KEEPSAKE_ROOM_NOTE.format(furniture=ks.STRUCTURE_MOST, decor=ks.DECOR_MOST)
        self.assertIn("房间里的小item不要太多", note)
        self.assertIn("可能再砍一半", note)
        self.assertIn(f"at most {ks.DECOR_MOST} small plain things", note)
        with tempfile.TemporaryDirectory() as folder:
            keeper, _world = keeper_with(folder, {})
            offered = keeper._room_kinds(False)
            self.assertIn("bed", offered)
            for filler in ("pixel_art", "statue_of", "poster", "keepsake"):
                self.assertNotRegex(offered, rf"(?<![\w]){filler}(?![\w])", filler)
        self.assertIn("THE THINGS ARE KEEPSAKES NOW", pw.KEEPSAKE_GROW_NOTE)

    def test_what_is_plain_and_what_is_not(self) -> None:
        self.assertEqual(ks.structure_of("bed"), "furniture")
        self.assertEqual(ks.structure_of("tree"), "scenery")
        self.assertEqual(ks.structure_of("candle"), "decor")
        for not_plain in ("pixel_art", "statue_of", "frame", "piece", "keepsake", "widget"):
            self.assertEqual(ks.structure_of(not_plain), "", not_plain)


class OldItemsUntouchedTests(unittest.TestCase):
    def test_what_a_world_holds_already_stays_as_it_was(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            said = {ks.TASK_KEEPSAKE_PIXELS: {"pixels": PIXELS}, ks.TASK_KEEPSAKE_LOOK: {}}
            keeper, world = keeper_with(folder, said)
            home = world["zones"][0]["id"]
            old = []
            for ident, kind, more in (("i90", "pixel_art", {"pixels": PIXELS, "picture": ""}),
                                      ("i91", "statue_of", {"picture": "i91", "story_of": "t0", "story_step": "s0"})):
                x, y = keeper._place(world, world["zones"][0], kind)
                one = {"id": ident, "zone": home, "kind": kind, "x": x, "y": y, "name": f"an old {kind}", "why": "w",
                       "made": "2026-10-01", **more}
                world["items"].append(json.loads(json.dumps(one)))
                old.append(one)
            keeper.save(world)
            said[ks.TASK_KEEPSAKE_CONCEIVE] = {"keepsakes": [conceived(home)]}
            self.assertEqual(keeper._keepsakes("2026-11-15T10:00:00"), 1)
            now = {one["id"]: one for one in keeper.world()["items"]}
            for one in old:
                self.assertEqual(now[one["id"]], one, "left as it was")


class _Db:
    """A made-up record in memory: the tables moments were once read from, each with something in it."""

    def __init__(self):
        import sqlite3
        self.con = sqlite3.connect(":memory:")
        self.con.row_factory = sqlite3.Row
        self.con.executescript(
            "CREATE TABLE state_tasks (id TEXT, described TEXT, created_at TEXT);"
            "CREATE TABLE states (id TEXT, created_at TEXT, title TEXT, about TEXT);"
            "CREATE TABLE scheduled_tasks (id TEXT, scheduled_at TEXT, title TEXT);"
            "CREATE TABLE messages (id TEXT, created_at TEXT, content TEXT, role TEXT);")

    def query(self, sql, args=()):
        return self.con.execute(sql, tuple(args)).fetchall()

    def add_task(self, ident, described, created_at="2026-11-04T09:00:00"):
        self.con.execute("INSERT INTO state_tasks VALUES (?, ?, ?)", (ident, json.dumps(described), created_at))


#: A made-up task, as the state heartbeat describes one (heartbeat/states/project_round.py).
DESCRIBED = {"title": "Melon Patch seed catalogue", "what_it_is": "A catalogue of heirloom melon seeds for a garden club",
             "line": "A catalogue of heirloom melon seeds for a garden club", "summary": "Sorting seed packets by "
             "ripening time and drawing a planting calendar for the club's plot.", "kind": "work", "minutes": 312.4,
             "directories": ["C:/made/up/melon-catalogue"],
             "todo": [{"id": f"s{n}", "text": f"step {n}: " + "label the packets " * 8, "done": n == 0} for n in range(12)],
             "todo_log": ["a long log that is never told"] * 50, "importance": 3}


class TheTaskDescriptionIsTheBasisTests(unittest.TestCase):
    """2026-11-24: "能不能让play画图用state heartbeat的task description作为design基础，然后允许他搜相关文件"."""

    def test_moments_are_the_state_tasks_with_their_description_no_states_calendar_or_chats(self) -> None:
        db = _Db()
        db.add_task("t5", DESCRIBED)
        db.add_task("t6", {"title": ""})                             # no title: no moment
        db.con.execute("INSERT INTO states VALUES ('s1', '2026-11-04T10:00:00', 'reading about melons', 'user')")
        db.con.execute("INSERT INTO scheduled_tasks VALUES ('c1', '2026-11-05T10:00:00', 'garden club meeting')")
        db.con.execute("INSERT INTO messages VALUES ('m1', '2026-11-05T11:00:00', 'a long message about melons', 'user')")
        moments = ks.moments_between(db, "2026-11-01T00:00:00", "2026-11-15T00:00:00")
        self.assertEqual([m["id"] for m in moments], ["task:t5"], "a task's id as before; no state, calendar or chat")
        one = moments[0]
        self.assertEqual((one["source"], one["task"], one["when"]), ("task", "t5", "2026-11-04"))
        described = one["described"]
        self.assertEqual(described["title"], "Melon Patch seed catalogue")
        self.assertEqual(described["what_it_is"], DESCRIBED["what_it_is"])
        self.assertNotIn("line", described, "the same as what it is: told once")
        self.assertIn("planting calendar", described["summary"])
        self.assertEqual((described["kind"], described["minutes"]), ("work", 312))
        self.assertTrue(described["to_do"][0].startswith("[done] step 0"))
        self.assertLessEqual(sum(len(s) for s in described["to_do"]), ks.TODO_TOLD, "a short part of its to-do")
        self.assertLess(len(described["to_do"]), 12)
        for never in ("directories", "todo_log", "importance"):
            self.assertNotIn(never, described)
        self.assertEqual(one["directories"], ["C:/made/up/melon-catalogue"], "for code to look in, apart")
        self.assertEqual(ks.kept_moment(one), {k: one[k] for k in ks.MOMENT_KEPT if one.get(k)})
        self.assertNotIn("described", ks.kept_moment(one), "the library keeps the moment's shape as before")
        # each task's description by its id, for its story's steps and deliverables
        found = ks.task_descriptions(db, ["t5", "t6", "nowhere"])
        self.assertEqual(list(found), ["t5"])
        self.assertEqual(found["t5"]["described"], described)
        # no mood period a moment now; a story's step and a deliverable are, each of its task
        world = {"projects": [{"name": "Melon Patch", "tasks": ["t5"]}], "moods": [{"since": "2026-11-05", "feeling": "calm"}],
                 "work_trees": {"t5": [{"id": "c1", "first": "2026-11-06", "depth": 1, "title": "the seed list"}]}}
        important = [{"id": "t5", "story": [{"step": "1", "from": "2026-11-05", "did": "sorted the packets"}]}]
        made = ks.world_moments(world, important, "2026-11-01T00:00:00", "2026-11-15T00:00:00")
        self.assertEqual(sorted(m["source"] for m in made), ["deliverable", "story"])
        self.assertTrue(all(m["task"] == "t5" for m in made))
        self.assertEqual(ks.MOMENT_SOURCES, ("task", "story", "deliverable", "milestone"))
        self.assertIn("state", ks.SOURCES, "a keepsake of a state made before still loads")

    def test_associations_may_come_from_the_tasks_description_and_its_files(self) -> None:
        moment_ = {**a_moment(), "described": ks.describe_task(DESCRIBED), "files": [{"file": "packets/heirloom_list.md"}]}
        tied = ks.associations_of([{"word": "heirloom", "association": "old seed tins on a shelf"},
                                   {"word": "calendar", "association": "a farmer's almanac page"},
                                   {"word": "submarine", "association": "a periscope"}], moment_)
        self.assertEqual([a["word"] for a in tied], ["heirloom", "calendar"])
        self.assertIn("THE DESIGN BASIS IS THE TASK'S DESCRIPTION", ks.conceive_system())
        self.assertIn("NEVER COPY THEIR CONTENT INTO THE CARD", ks.paint_system())
        self.assertIn("at least {least}", ks.FIND_SYSTEM, "the paintings' search as it was")

    def _files_folder(self, root: Path) -> tuple:
        work = root / "melon-catalogue"
        (work / "packets").mkdir(parents=True)
        (work / "packets" / "heirloom_catalogue.md").write_text(
            "# Heirloom melon catalogue\nRipening times for the garden club. Contact grower@example.org\n"
            "api_key = abcd1234efgh5678\n", encoding="utf-8")
        (work / "catalogue_secret_notes.txt").write_text("the hidden words", encoding="utf-8")
        (work / "catalogue_members.csv").write_text("name,phone\nA Gardener,555-0100\n", encoding="utf-8")
        private = work / "private"
        private.mkdir()
        (private / "catalogue_diary.md").write_text("a private catalogue diary", encoding="utf-8")
        return work, private

    def test_the_tasks_files_reach_the_paint_prompt_and_never_a_private_or_secret_one(self) -> None:
        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as theirs:
            work, private = self._files_folder(Path(theirs))
            config = SimpleNamespace(get=lambda key, default=None: default,
                                     lines=lambda key: [str(private)] if key == "listener_privacy_paths" else [])
            asked_files = []

            def files(words, task, directories=()):
                asked_files.append((words, task, list(directories)))
                return pw.names_in(directories, words, config)

            task_moment = {**ks.moment("task", "t5", "2026-11-04", "began Melon Patch seed catalogue", "Melon Patch", "t5"),
                           "described": ks.describe_task(DESCRIBED), "directories": [str(work)]}
            others = [ks.moment(source, f"x{n}", "2026-11-05", f"a {source} of theirs") for n, source in
                      enumerate(("state", "calendar", "chat", "mood"))]
            said = {ks.TASK_KEEPSAKE_FIND: FOUND, ks.TASK_KEEPSAKE_PAINT: DESIGNED,
                    ks.TASK_KEEPSAKE_PIXELS: {"pixels": PIXELS}, ks.TASK_KEEPSAKE_LOOK: {}}
            keeper = pw.PlayWorld(Path(folder), ByTask(said), config, files=files,
                                  moments=lambda since, until: [task_moment, *others])
            world = keeper.world()
            keeper._drawing = ("2026-11-01T00:00:00", "2026-11-15T00:00:00")
            said[ks.TASK_KEEPSAKE_CONCEIVE] = {"keepsakes": [{
                "moment": "task:t5", "size": "small", "w": 1, "h": 1, "zone": world["zones"][0]["id"],
                "weight": "ordinary", "significance": 8,
                "associations": [{"word": "heirloom", "association": "rows of green fruit"},
                                                       {"word": "catalogue", "association": "a small planted plot"}]}]}
            self.assertEqual(keeper._keepsakes("2026-11-15T10:00:00"), 1)
            self.assertEqual(asked_files[0][1:], ("t5", [str(work)]), "in its task's own folders")
            conceive = json.loads(keeper.models.asked[0].messages[0]["content"])
            self.assertEqual([m["id"] for m in conceive["moments"]], ["task:t5"], "no raw state, calendar, chat or mood")
            self.assertEqual(conceive["tasks"][0]["title"], "Melon Patch seed catalogue", "its description told")
            self.assertIn("packets/heirloom_catalogue.md", conceive["tasks"][0]["files"])
            find = keeper.models.asked[1].messages[0]["content"]
            self.assertNotIn("heirloom_catalogue", find, "no file of theirs in the web's search")
            self.assertNotIn("Ripening times", find)
            paint = keeper.models.asked[2].messages[0]["content"][0]["text"]
            told = json.loads(paint)
            self.assertEqual(told["task"]["what_it_is"], DESCRIBED["what_it_is"])
            self.assertIn("packets/heirloom_catalogue.md", told["files"], "by its path within its folder")
            self.assertEqual(told["first_lines"][0]["file"], "packets/heirloom_catalogue.md")
            self.assertIn("Ripening times for the garden club", told["first_lines"][0]["lines"])
            for never in ("grower@example.org", "abcd1234efgh5678", "secret_notes", "the hidden words",
                          "catalogue_diary", "a private catalogue diary", "555-0100", json.dumps(str(work))[1:-1],
                          "melon-catalogue/"):
                self.assertNotIn(never, paint, never)
            self.assertIn("catalogue_members.csv", told["files"], "a table named, never opened")
            self.assertEqual(len(told["first_lines"]), 1)
            # the moment kept as before - no description, no files - and loaded again as it was
            entry = ks.load_library(Path(folder))["keepsakes"]["k1"]
            self.assertEqual(set(entry["moment"]), {"id", "source", "source_id", "when", "what", "project", "task"})
            item = next(one for one in keeper.world()["items"] if one.get("keepsake"))
            self.assertNotIn("files", item["moment"])

    def test_first_lines_only_of_text_nothing_private_no_secret(self) -> None:
        with tempfile.TemporaryDirectory() as theirs:
            work, private = self._files_folder(Path(theirs))
            config = SimpleNamespace(lines=lambda key: [str(private)] if key == "listener_privacy_paths" else [])
            lines = pw.first_lines(work / "packets" / "heirloom_catalogue.md", config, 400)
            self.assertTrue(lines.startswith("# Heirloom melon catalogue"))
            self.assertNotIn("grower@example.org", lines)
            self.assertNotIn("abcd1234efgh5678", lines)
            self.assertEqual(pw.first_lines(work / "catalogue_secret_notes.txt", config), "", "named like a secret")
            self.assertEqual(pw.first_lines(private / "catalogue_diary.md", config), "", "in a privacy folder")
            self.assertEqual(pw.first_lines(work / "catalogue_members.csv", config), "", "a table is never opened")
            self.assertEqual(pw.first_lines(work / "nowhere.md", config), "")
            self.assertLessEqual(len(pw.first_lines(work / "packets" / "heirloom_catalogue.md", config, 20)), 20)
            names = [Path(one["path"]).name for one in pw.names_in([work], "catalogue", config)]
            self.assertIn("heirloom_catalogue.md", names)
            self.assertNotIn("catalogue_secret_notes.txt", names)
            self.assertNotIn("catalogue_diary.md", names)
            self.assertTrue(all(one["folder"] == str(work) for one in pw.names_in([work], "catalogue", config)))

    def test_a_storys_step_is_told_its_tasks_description(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            asked = []
            step = ks.moment("story", "t5:1", "2026-11-05", "sorted the packets", "Melon Patch", "t5")
            keeper = pw.PlayWorld(Path(folder), ByTask({ks.TASK_KEEPSAKE_CONCEIVE: {"keepsakes": []}}), CONFIG,
                                  moments=lambda since, until: [step],
                                  described=lambda ids: asked.append(list(ids)) or {
                                      "t5": {"described": ks.describe_task(DESCRIBED), "directories": []}})
            keeper.world()
            keeper._drawing = ("2026-11-01T00:00:00", "2026-11-15T00:00:00")
            keeper._keepsakes("2026-11-15T10:00:00")
            self.assertEqual(asked, [["t5"]])
            conceive = json.loads(keeper.models.asked[0].messages[0]["content"])
            self.assertEqual(conceive["moments"][0]["task"], "t5")
            self.assertEqual(conceive["tasks"][0]["task"], "t5")
            self.assertIn("planting calendar", conceive["tasks"][0]["summary"])


class RegisteredTests(unittest.TestCase):
    def test_the_tasks_are_plays_and_background(self) -> None:
        self.assertEqual(ks.TASKS, ("play_world_keepsake_conceive", "play_world_keepsake_find", "play_world_keepsake_paint",
                                    "play_world_keepsake_pixels", "play_world_keepsake_look"))
        for task in ks.TASKS:
            self.assertEqual(module_of(task), "play_world", task)
            self.assertEqual(tier_of(task), "background", task)
            for cause in pw.PlayWorld.KEEPSAKE_CAUSES:      # tagged with its size: told apart, the same module and tier
                self.assertEqual(module_of(f"{task}:{cause}"), "play_world")
                self.assertEqual(tier_of(f"{task}:{cause}"), "background")
        self.assertEqual(tier_of("play_world_room"), "optional", "Play's others as they were")

    def test_the_growth_makes_them_and_the_words_are_translated(self) -> None:
        source = (Path(pw.__file__)).read_text(encoding="utf-8")
        self.assertIn("made = self._keepsakes(at)", source)
        holder = {"zone": "z1", "kind": "keepsake", "name": "The First Seed",
                  **ks.card_words({"moment": a_moment(), "idea": IDEA})}
        words = pw.PlayWorld._words_of(holder)
        for field in ("moment_what", "moment_project", "keepsake_idea"):
            self.assertIn(field, words)
            self.assertIn(field, PLAY, "the page shows it in the language chosen (PLAY_WORDS)")


def _part(source: str, start: str, end: str = "\n}\n") -> str:
    i = source.index(start)
    return source[i:source.index(end, i) + len(end)]


def _node(script: str) -> dict:
    said = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
    if said.returncode:
        raise AssertionError(said.stderr)
    return json.loads(said.stdout)


@unittest.skipUnless(shutil.which("node"), "node is needed")
class ThePageTests(unittest.TestCase):
    """The card says the moment, the meaning and the design from the muses; every keepsake glows, a plain thing never."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.code = "\n".join([
            re.search(r'const PLAY_KEEPSAKE_GOLD = "#[0-9a-f]{6}";', PLAY).group(0),
            *(_part(PLAY, f"function {name}(") for name in ("playKeepsakeSprite", "playKeepsakeDraw", "playKeepsakeList",
                                                           "playKeepsakeStill", "playKeepsakesDraw", "playKeepsakeCard")),
            "const PLAY_OFF_PAGE = {};",
            "const playHash = (a, b) => ((a * 7 + b * 13) % 10) / 10;",
            "const escapeHtml = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/\"/g, '&quot;');",
            "const playWords = (s) => s;",
            "const playPeriod = (d) => (d && d[0]) || '';",
            "const calls = []; const fills = [];",
            "const recorder = () => ({ save() {}, restore() {}, beginPath() {}, ellipse() {}, stroke() {},",
            "  set fillStyle(v) { fills.push(v); }, get fillStyle() { return ''; },",
            "  fillRect(...a) { calls.push(['fillRect', ...a]); }, drawImage(...a) { calls.push(['drawImage']); },",
            "  createRadialGradient() { calls.push(['glow']); return { addColorStop() {} }; } });",
            "const document = { createElement: () => ({ width: 0, height: 0, getContext: () => recorder() }) };",
            "const play = { ctx: recorder(), canvas: { width: 800, height: 600 }, camera: { x: 0, y: 0 } };",
        ])

    def test_a_keepsake_glows_and_a_plain_thing_does_not(self) -> None:
        out = _node(self.code + """
const keepsake = { id: "i7", kind: "keepsake", keepsake: "k1", x: 2, y: 2, w: 1, h: 2,
                   pixels: { palette: ["#aa3300"], rows: ["....0000........", "....0000........"] } };
const bed = { id: "i8", kind: "bed", x: 5, y: 5 };
const said = {};
play.world = { items: [bed] };
calls.length = 0; playKeepsakesDraw(16); said.plain = calls.filter((c) => c[0] === "glow").length;
play.world = { items: [bed, keepsake] };
calls.length = 0; playKeepsakesDraw(16); said.keepsake = calls.filter((c) => c[0] === "glow").length;
said.sparks = calls.filter((c) => c[0] === "fillRect").length;
fills.length = 0; playKeepsakeSprite(keepsake); said.gold = fills.includes(PLAY_KEEPSAKE_GOLD); said.own = fills.includes("#aa3300");
const again = playKeepsakeSprite(keepsake) === playKeepsakeSprite(keepsake);
said.kept = again;
said.list = playKeepsakeList().map((one) => one.id);
console.log(JSON.stringify(said));""")
        self.assertEqual(out["plain"], 0, "a plain thing never glows")
        self.assertEqual(out["keepsake"], 1)
        self.assertGreater(out["sparks"], 1, "its glow, and sparks drifting up off it")
        self.assertTrue(out["gold"], "its gold edge")
        self.assertTrue(out["own"], "its own pixels")
        self.assertTrue(out["kept"], "drawn once into its own picture")
        self.assertEqual(out["list"], ["i7"])
        # drawn in the world as such, in its layer, and lit at night
        self.assertIn('if (item.kind === "keepsake") { playKeepsakeDraw(context, item, x, y); return; }', PLAY)
        self.assertIn('{ name: "keepsakes", h: 2.3, near: true, draw: (v) => playKeepsakesDraw(v.size) }', PLAY)
        self.assertIn("if (item.keepsake && inView(item.x, item.y))", SKY)
        self.assertIn("play.keepsakeSprites", _part(PLAY, "function playUnload("), "let go when Play is shut")

    def test_still_where_less_motion_is_asked(self) -> None:
        out = _node(self.code.replace("function playKeepsakeStill() {", "function playKeepsakeStillWas() {") + """
function playKeepsakeStill() { return true; }
play.world = { items: [{ id: "i7", kind: "keepsake", keepsake: "k1", x: 2, y: 2, w: 1, h: 1, pixels: { palette: ["#aa3300"], rows: ["0"] } }] };
calls.length = 0; playKeepsakesDraw(16);
console.log(JSON.stringify({ glow: calls.filter((c) => c[0] === "glow").length, sparks: calls.filter((c) => c[0] === "fillRect").length }));""")
        self.assertEqual(out, {"glow": 1, "sparks": 1}, "a still glow (its one fill), no sparks")

    def test_the_card_holds_the_moment_and_one_idea_with_the_paintings_it_came_from(self) -> None:
        """2026-11-24: "我是怎么设计它的，不要机械的说诗是什么，就说一个设计想法和创意，介绍图上的内容是什么，为什么这么画，和它为什么会让你
        惊喜合并"."""
        item = {"id": "i7", "kind": "keepsake", "keepsake": "k1", "name": "The First Seed", "painting": "keepsake-k1",
                "why": "This is where the melon patch began.", "days": ["2026-11-03", "2026-11-03"],
                "paintings": [{k: p[k] for k in ("title", "artist", "year", "url") if p.get(k)} for p in FOUND["paintings"]],
                "moment": a_moment(), **ks.card_words({"moment": a_moment(), "idea": IDEA})}
        out = _node(self.code + f"\nconsole.log(JSON.stringify({{ html: playKeepsakeCard({json.dumps(item)}) }}));")
        html = out["html"]
        for words in ("A keepsake", "The moment it keeps", "Melon Patch", "2026-11-03", "began the melon patch",
                      "This is where the melon patch began.", "The idea", IDEA, "/api/play/picture?id=keepsake-k1"):
            self.assertIn(words, html, words)
        # What it was designed from is no longer on the card (2026-11-24: "取材自哪些画不需要").
        for gone in ("Designed from", "commons.example.org/melon-field", "Melon Field at Dawn - A. Painter"):
            self.assertNotIn(gone, html, gone)
        # The painting itself first, as the page draws it (2026-11-24: "你这个图片和你的构思match吗？").
        with_svg = _node(self.code + "\nconsole.log(JSON.stringify({ html: playKeepsakeCard(" + json.dumps(
            dict(item, painting_svg="<svg viewBox='0 0 8 8'><rect width='8' height='8'/></svg>")) + ") }));")["html"]
        self.assertIn("data:image/svg+xml", with_svg)
        self.assertNotIn("/api/play/picture?id=keepsake-k1", with_svg)
        self.assertEqual(html.count("side-play-keepsake-idea"), 1, "one paragraph")
        for gone in ("From its poem", "From its music", "From its painting", "How I designed it", "Why it may surprise you"):
            self.assertNotIn(gone, html, gone)
        self.assertIn("${item.keepsake ? playKeepsakeCard(item) : \"\"}", PLAY, "in the near thing's card")

    def test_the_cards_words_are_in_chinese(self) -> None:
        table = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        for words in ("A keepsake", "The moment it keeps", "The idea"):
            self.assertIn(words, table)


if __name__ == "__main__":
    unittest.main()
