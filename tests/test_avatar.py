"""The Avatar panel: which avatar sits on the desktop and what it is called.

Watermelon is the first and the default: drawn from shapes, its face drawn
live so its eyes follow the pointer. Its name is the name the user gives it,
or, given none, its own."""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from support import TemporaryAgent

from personalized_agent.agent.character import watermelon
from personalized_agent.agent.character.manager import avatar_name

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "personalized_agent" / "resources" / "characters" / "watermelon"


class _Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


class WatermelonTests(unittest.TestCase):

    def test_it_is_the_one_shipped_and_the_old_one_is_gone(self) -> None:
        manifest = json.loads((PACKAGE / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual((manifest["name"], manifest["display_name"]),
                         ("watermelon", "Watermelon"))
        self.assertEqual(manifest["rig"]["kind"], "watermelon")
        for state in watermelon.STATES:
            self.assertTrue(list((PACKAGE / state).glob("*.png")), state)
        self.assertTrue((PACKAGE / "layers" / "body.png").exists())
        self.assertFalse((PACKAGE.parent / "default").exists())

    def test_its_eyes_follow_where_it_looks(self) -> None:
        art = watermelon.Watermelon(scale=2, package=PACKAGE)
        cx, cy = watermelon.EYES[0][:2]

        def darkest_x(look):
            frame = art.frame("idle", look=look, size=128).convert("L")
            row = [frame.getpixel((x, int(cy))) for x in range(int(cx) - 8, int(cx) + 9)]
            return row.index(min(row))

        self.assertLess(darkest_x((-1.0, 0.0)), darkest_x((1.0, 0.0)))

    def test_each_mood_draws(self) -> None:
        art = watermelon.Watermelon(scale=2, package=PACKAGE)
        idle = art.frame("idle").tobytes()
        for mood in ("hover", "talking", "thinking", "notification"):
            self.assertNotEqual(art.frame(mood, t=0.5).tobytes(), idle, mood)
        self.assertNotEqual(art.frame("idle", blink=1.0).tobytes(), idle)
        self.assertNotEqual(art.frame("idle", squash=0.85, hop=5).tobytes(), idle)


class ItFacesTheMiddleTests(unittest.TestCase):

    def test_on_the_right_it_faces_left_and_on_the_left_right(self) -> None:
        self.assertEqual(watermelon.facing_for(1700, 128, 1920, "right"), "left")
        self.assertEqual(watermelon.facing_for(100, 128, 1920, "left"), "right")
        # Near the middle it keeps the way it faced.
        self.assertEqual(watermelon.facing_for(900, 128, 1920, "left"), "left")
        self.assertEqual(watermelon.facing_for(900, 128, 1920, "right"), "right")

    def test_turned_round_it_is_the_mirror_and_still_looks_at_the_pointer(self) -> None:
        from PIL import ImageOps
        art = watermelon.Watermelon(scale=2, package=PACKAGE)
        left = art.frame("idle", look=(-0.5, 0.2))
        right = art.frame("idle", look=(0.5, 0.2), facing="right")
        self.assertEqual(ImageOps.mirror(left).tobytes(), right.tobytes())


class TuckedIntoTheSideTests(unittest.TestCase):
    """THE USER, 2026-11-04: the rig drawn tucked into a side, leaning, held and sneaking (the avatar's window that
    moved it so went with the avatar, never shown since 2026-11-23)."""

    def test_the_leaves_lie_along_each_side(self) -> None:
        from personalized_agent.agent.character.watermelon import Watermelon
        rig = Watermelon(scale=2)
        for edge, box in (("top", (0, 256 - 68, 256, 256)), ("bottom", (0, 0, 256, 68))):
            seen = rig.frame("idle", size=256, tuck=1.0, grip=1.0, edge=edge).crop(box)
            shown = seen.getchannel("A").getbbox()
            self.assertGreater(shown[2] - shown[0], 180, f"{edge}: along it")
            self.assertEqual(shown[1] if edge == "top" else shown[3], 0 if edge == "top" else 68,
                             f"{edge}: and reach it")

    def test_the_body_leans_the_same_way_whichever_way_it_faces(self) -> None:
        from PIL import ImageChops, ImageOps
        from personalized_agent.agent.character.watermelon import Watermelon
        rig = Watermelon(scale=2)
        upright = rig.frame("grabbed", size=256)
        left = rig.frame("grabbed", size=256, lean=9.0)
        self.assertIsNotNone(ImageChops.difference(upright, left).getbbox(alpha_only=False))
        leaves = rig.leaves.getchannel("A").getbbox()
        self.assertEqual(rig.frame("idle", size=256, lean=9.0, facing="right").size, (256, 256))
        turned = rig.frame("idle", size=256, lean=9.0, facing="right")
        self.assertIsNone(ImageChops.difference(
            ImageOps.mirror(turned), rig.frame("idle", size=256, lean=-9.0)).getbbox(alpha_only=False))
        self.assertTrue(leaves)

    def test_held_and_sneaking_it_looks_it(self) -> None:
        from PIL import ImageChops
        from personalized_agent.agent.character.watermelon import Watermelon
        rig = Watermelon(scale=2)
        for mood in ("grabbed", "sneaky"):
            self.assertIsNotNone(ImageChops.difference(rig.frame(mood), rig.frame("idle")).getbbox(alpha_only=False))


class ItsNameTests(unittest.TestCase):

    def test_the_name_given_or_its_own(self) -> None:
        self.assertEqual(avatar_name(_Config(character="watermelon", agent_name="")),
                         "Watermelon")
        self.assertEqual(avatar_name(_Config(character="watermelon", agent_name=" Pip ")),
                         "Pip")

    def test_the_agent_calls_itself_by_it(self) -> None:
        agent = TemporaryAgent()
        try:
            app = agent.app
            self.assertEqual(app.config.get("character"), "watermelon")
            self.assertEqual(app.avatar_name(), "Watermelon")
            self.assertIn("You are Watermelon", app.agent._system_prompt())
            app.config.set("agent_name", "Pip")
            self.assertIn("You are Pip", app.agent._system_prompt())
        finally:
            agent.cleanup()

    def test_the_old_default_gives_way_once(self) -> None:
        agent = TemporaryAgent()
        try:
            store = agent.app.config
            store._values.update({"character": "default", "agent_name": "Aria"})
            store._values.pop(store.WATERMELON_MARK, None)
            store._watermelon_once()
            self.assertEqual(store.get("character"), "watermelon")
            self.assertEqual(store.get("agent_name"), "")
            # Once: named Aria again later, it stays Aria.
            store.set("agent_name", "Aria")
            store._watermelon_once()
            self.assertEqual(store.get("agent_name"), "Aria")
        finally:
            agent.cleanup()


class TheRouteTests(unittest.TestCase):

    def test_the_panel_is_given_the_rig_and_its_layers(self) -> None:
        from personalized_agent.api.routes import build_routes
        agent = TemporaryAgent()
        try:
            routes = build_routes(agent.app)

            class _Ask(dict):
                def get(self, key, default=None):
                    return super().get(key, default)

            said = routes[("GET", "/api/characters")](_Ask(layers="1"))
            one = next(c for c in said["characters"] if c["name"] == "watermelon")
            self.assertEqual(one["display_name"], "Watermelon")
            self.assertEqual(one["rig"]["eyes"], [list(e) for e in watermelon.EYES])
            self.assertTrue(one["layers"]["body"].startswith("data:image/png;base64,"))
            self.assertEqual(said["name"], "Watermelon")
            light = routes[("GET", "/api/characters")](_Ask())
            self.assertNotIn("layers", next(c for c in light["characters"]
                                            if c["name"] == "watermelon"))
        finally:
            agent.cleanup()


class TheLeavesMoveTests(unittest.TestCase):
    """Pushed aside as its head comes out; struggling when it is held (the user, 2026-11-05)."""

    def setUp(self) -> None:
        from personalized_agent.agent.character.watermelon import Watermelon
        self.rig = Watermelon(scale=2)

    def _changed(self, one, other) -> int:
        from PIL import ImageChops
        return sum(ImageChops.difference(one.convert("RGB"), other.convert("RGB"))
                   .convert("L").point(lambda v: 255 if v > 30 else 0).histogram()[255:])

    def test_at_rest_they_are_as_they_were(self) -> None:
        from PIL import Image
        ground = Image.new("RGBA", self.rig.leaves.size, (200, 210, 220, 255))
        self.assertEqual(self._changed(Image.alpha_composite(ground, self.rig.leaves),
                                       Image.alpha_composite(ground, self.rig.leaves_moved())), 0)

    def test_its_head_out_they_go_apart_on_every_side(self) -> None:
        for edge, reach in (("side", 88.0), ("top", 100.0), ("bottom", 84.0)):
            kinds = dict(grip=1.0, reach=reach, edge=edge, turn=1.0)
            shut = self.rig.frame("idle", size=128, **kinds)
            self.assertGreater(self._changed(shut, self.rig.frame("idle", size=128, part=1.0, **kinds)),
                               200, edge)

    def test_the_mirror_of_it_the_same(self) -> None:
        from PIL import ImageOps
        kinds = dict(grip=1.0, reach=88.0, turn=1.0, part=1.0)
        left = self.rig.frame("idle", size=128, **kinds)
        self.assertEqual(self._changed(ImageOps.mirror(left),
                                       self.rig.frame("idle", size=128, facing="right", **kinds)), 0)


class QuickFramesTests(unittest.TestCase):
    """The frames of a jump, on the smaller canvas."""

    KINDS = dict(tuck=0.3, edge="top", grip=0.6, reach=60.0, turn=0.5)

    def setUp(self) -> None:
        from personalized_agent.agent.character.watermelon import Watermelon
        self.rig = Watermelon(scale=2)

    def _frame(self, rig):
        return rig.frame("idle", (0.0, 0.0), 0.0, 0.3, 1.0, 0.0, size=128, facing="left",
                         smile=None, **self.KINDS)

    def test_the_same_size_and_the_same_figure(self) -> None:
        from PIL import ImageChops
        full, quick = self._frame(self.rig), self._frame(self.rig.quick())
        self.assertEqual(full.size, quick.size)
        shape = ImageChops.difference(full.getchannel("A").point(lambda a: 255 if a >= 110 else 0),
                                      quick.getchannel("A").point(lambda a: 255 if a >= 110 else 0))
        apart = sum(shape.histogram()[128:])
        self.assertLess(apart, 128 * 128 * 0.03, "no jump in its outline when it lands")

    def test_made_once_and_leaves_the_rig_as_it_was(self) -> None:
        body = self.rig.body
        self.assertIs(self.rig.quick(), self.rig.quick())
        self.assertIs(self.rig.quick().quick(), self.rig.quick())
        self.assertIs(self.rig.body, body)
        self.assertEqual(self.rig.scale, 2)
        self.assertEqual(self.rig.quick().body.size, (128, 128))

    def test_the_leaves_box_is_worked_out_once_an_edge(self) -> None:
        first = self.rig.leaves_at(0.5, 60.0, "side")
        self.assertEqual(list(self.rig._leaf_boxes), ["side"])
        again = self.rig.leaves_at(0.5, 60.0, "side")
        self.assertEqual(first.tobytes(), again.tobytes())
        self.rig.leaves_at(0.5, 60.0, "top")
        self.assertEqual(sorted(self.rig._leaf_boxes), ["side", "top"])


if __name__ == "__main__":
    unittest.main()
