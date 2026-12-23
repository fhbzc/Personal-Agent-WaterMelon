"""THE FOG OF WHAT IS NOT EXPLORED, AND THE KEEPSAKES NOT LOOKED AT (play.js playExplored, playKeepsakesSeen; the user,
2026-12-15: "能不能类似英雄无敌的阴影的样子，探到就显示并且保持显示" - "包括还没有看过的纪念品也要标出来"). Run in node, on
a made-up world - no screen."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
PLAY = (WEB / "play.js").read_text(encoding="utf-8").replace("\r", "")


def _between(start: str, end: str) -> str:
    i = PLAY.index(start)
    return PLAY[i:PLAY.index(end, i)]


SETUP = """
const PLAY_CHUNK = 32;
const store = {};
const localStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
const play = { world: { born: "w1", items: [] }, area: "a1", map: {}, me: { x: 10.5, y: 10.5 } };
function playKeepsakeList() { return play.world.items.filter((one) => one.keepsake); }
const fakeCanvas = () => ({ width: 0, height: 0, getContext: () => ({
  createImageData: (w, h) => ({ data: new Uint8ClampedArray(w * h * 4) }), putImageData(image) { this.put = image; } }) });
const document = { createElement: () => fakeCanvas() };
const out = {};
"""

SCRIPT = """
const ex = playExplored();
out.before = playIsExplored(ex, 10, 10);
playExploreNote();
out.here = playIsExplored(ex, 10, 10);
out.sight = [playIsExplored(ex, 16, 10), playIsExplored(ex, 17, 10), playIsExplored(ex, 4, 10), playIsExplored(ex, 15, 15)];
play.me.x = 40.5;                                         // walked on: the tiles behind stay explored
playExploreNote();
out.stays = playIsExplored(ex, 10, 10) && playIsExplored(ex, 46, 10);
play.me.x = 30.5;                                         // its sight over two blocks
playExploreNote();
out.acrossBlocks = playIsExplored(ex, 35, 10) && playIsExplored(ex, 25, 10);
playExploredKeep();
play.explored = null;                                     // the page opened again
const again = playExplored();
out.kept = playIsExplored(again, 10, 10) && playIsExplored(again, 46, 10) && !playIsExplored(again, 25, 25);
play.area = "a2"; out.otherArea = playIsExplored(playExplored(), 10, 10);
play.area = "a1"; play.world = { born: "w2", items: [] }; out.otherWorld = playIsExplored(playExplored(), 10, 10);
play.world = { born: "w1", items: [] }; play.explored = null;
const rows = [];
const c = { width: 0, height: 0, getContext: () => ({ createImageData: (w, h) => ({ data: new Uint8ClampedArray(w * h * 4) }),
  putImageData(image) { rows.push(Array.from(image.data).filter((_v, i) => i % 4 === 3)); } }) };
playFogPicture(playExplored(), 15, 10, 4, 1, c);
out.fogRow = rows[0];
play.world.items = [{ id: 1, keepsake: true, x: 3, y: 3 }, { id: 2, keepsake: true, x: 6, y: 3 }, { id: 3, x: 1, y: 1 }];
out.unseenFirst = playKeepsakesUnseen().map((one) => one.id);
playKeepsakeSeen(play.world.items[0]);
play.keepsakesSeen = null;
out.unseenAfter = playKeepsakesUnseen().map((one) => one.id);
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node is needed to run the page's code")
class FogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        code = (_between("const PLAY_FOG_KEY", "/* In the view: the fog over what is in sight")
                + _between("const PLAY_SEEN_KEY", "/* In the view: over each keepsake"))
        said = subprocess.run(["node", "-e", SETUP + code + SCRIPT], capture_output=True, text=True, encoding="utf-8",
                              timeout=60)
        if said.returncode:
            raise AssertionError(said.stderr)
        cls.out = json.loads(said.stdout)

    def test_what_is_within_sight_of_the_walker_is_explored(self) -> None:
        self.assertFalse(self.out["before"])
        self.assertTrue(self.out["here"])
        self.assertEqual(self.out["sight"], [True, False, True, False], "six tiles each way, a circle")
        self.assertTrue(self.out["acrossBlocks"])

    def test_explored_stays_explored_and_is_kept_for_this_world_and_area(self) -> None:
        self.assertTrue(self.out["stays"])
        self.assertTrue(self.out["kept"])
        self.assertFalse(self.out["otherArea"])
        self.assertFalse(self.out["otherWorld"])

    def test_the_fog_is_dark_only_where_not_explored(self) -> None:
        self.assertEqual(self.out["fogRow"][:2], [0, 0], "15 and 16 are within sight")
        self.assertTrue(all(alpha > 200 for alpha in self.out["fogRow"][2:]), "17 and 18 are not")

    def test_a_keepsake_is_marked_till_its_card_is_shown(self) -> None:
        self.assertEqual(self.out["unseenFirst"], [1, 2], "a plain thing is never marked")
        self.assertEqual(self.out["unseenAfter"], [2])


if __name__ == "__main__":
    unittest.main()
