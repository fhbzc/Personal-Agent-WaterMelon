"""Lamps and the small things by a road are walked through (the user, 2026-11-24: "你现在挡路体积的东西太多了，你的灯
什么可以变成不挡路"). Everything here is made up."""

from __future__ import annotations

import re
import unittest

import support  # noqa: F401

REGIONS = (support.ROOT / "personalized_agent" / "api" / "web" / "play-regions.js").read_text(encoding="utf-8")


def _set_of(name: str) -> set:
    start = REGIONS.index(f"const {name} = new Set([")
    return set(re.findall(r'"([A-Za-z0-9]+)"', REGIONS[start:REGIONS.index("]);", start)]))


class WalkThroughTests(unittest.TestCase):

    def test_every_light_of_every_land_is_walked_through(self) -> None:
        start = REGIONS.index("const PLAY_LIGHT_SPRITES = {")
        lights = set(re.findall(r'"([A-Za-z]+)"', REGIONS[start:REGIONS.index("};", start)]))
        self.assertGreaterEqual(len(lights), 5)
        self.assertEqual(lights - _set_of("PLAY_WALK_THROUGH"), set())

    def test_what_should_stand_in_the_way_still_does(self) -> None:
        kept = {"roundTree", "pine", "greyRock", "barrel", "crate", "fence", "statue", "fountain"}
        self.assertEqual(kept & _set_of("PLAY_WALK_THROUGH"), set())

    def test_no_place_that_makes_a_thing_solid_skips_the_set(self) -> None:
        self.assertIn("const underfoot = PLAY_UNDERFOOT.has(name) || PLAY_WALK_THROUGH.has(name);", REGIONS)
        self.assertIn("if (PLAY_UNDERFOOT.has(one.name) || PLAY_WALK_THROUGH.has(one.name)) continue;", REGIONS)
        self.assertIn("if (PLAY_WALK_THROUGH.has(item.kind) && !item.picture_url", REGIONS)


if __name__ == "__main__":
    unittest.main()
