"""Play's rain and snow on the map, not the screen; its night lights breathing, not blinking (the user, 2026-11-22:
"雨雪天气好像是在屏幕上的，而不是在地图上的（我移动屏幕那个会跟着走）" - "而且夜间移动view会闪烁")."""

from __future__ import annotations

import json
import shutil
import subprocess
import unittest

import support

SKY = support.ROOT / "personalized_agent" / "api" / "web" / "play-sky.js"


class SkyOnTheMapTests(unittest.TestCase):
    def test_what_falls_is_placed_by_the_world_not_the_view(self) -> None:
        sky = SKY.read_text(encoding="utf-8")
        self.assertIn("const onMap = (f) => [((f.x * W - play.camera.x) % W + W) % W, ((f.y * H - play.camera.y) % H + H) % H];", sky)
        self.assertNotIn("Math.round(f.x * canvas.width)", sky, "no drop drawn by the screen alone")
        self.assertIn("playSky.boltAt = [play.camera.x, play.camera.y];", sky)

    def test_a_drop_stays_on_the_ground_as_the_view_moves(self) -> None:
        if not shutil.which("node"):
            self.skipTest("no node here")
        script = ("const W = 800, H = 600; const f = { x: 0.25, y: 0.5 };"
                  "const at = (cx, cy) => [((f.x * W - cx) % W + W) % W, ((f.y * H - cy) % H + H) % H];"
                  "const a = at(1000 - 900, 400 - 300), b = at(1040 - 900, 430 - 300);"   # away from where the field repeats
                  "process.stdout.write(JSON.stringify([a[0] - b[0], a[1] - b[1]]));")
        ran = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(json.loads(ran.stdout), [40, 30], "the view 40 right and 30 down: the drop 40 left, 30 up")

    def test_the_lights_breathe_slowly_and_slightly(self) -> None:
        if not shutil.which("node"):
            self.skipTest("no node here")
        from test_overview_todo_scroll import _function
        sky = SKY.read_text(encoding="utf-8")
        script = (_function(sky, "playLightMotion")
                  + "const out = {};"
                  + "for (const e of ['flicker', 'neon', 'twinkle', 'sway']) {"
                  + "  let lo = 9, hi = 0, jump = 0, last = null;"
                  + "  for (let k = 0; k < 6000; k += 1) { const t = k / 60;"
                  + "    const b = playLightMotion(e, t, 41, ['#fff']).bright; lo = Math.min(lo, b); hi = Math.max(hi, b);"
                  + "    if (last !== null) jump = Math.max(jump, Math.abs(b - last)); last = b; }"
                  + "  out[e] = [lo, hi, jump]; }"
                  + "process.stdout.write(JSON.stringify(out));")
        ran = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        for effect, (lo, hi, jump) in json.loads(ran.stdout).items():
            self.assertGreaterEqual(lo, 0.6, f"{effect}: never near dark")
            self.assertLessEqual(hi - lo, 0.4, f"{effect}: slight")
            self.assertLess(jump, 0.03, f"{effect}: from one frame to the next, no blink")

    def test_weather_only_where_there_is_something(self) -> None:
        """2026-11-23: "很多区域是黑影，但是也有天气，要求改为只有有场景的地区和附近一部分有"."""
        sky = SKY.read_text(encoding="utf-8")
        self.assertIn('if (!playWeatherNear(wx, wy)) kind = "";', sky)
        # each cell's land kept on the map, asked once (2026-11-24, "走路会一卡一卡的")
        self.assertIn("a = playWeatherNear(x, y) ? playWhoseWinding(index, x, y).a : -1;", sky)
        if not shutil.which("node"):
            self.skipTest("no node here")
        start = sky.index("const PLAY_WEATHER_CELL")
        part = sky[start:sky.index("const PLAY_WEATHER_WASH", start)]
        script = ("const play = { map: { zones: [{ rect: [0, 0, 10, 10] }], landmarks: [], paths: new Map([['100,100', 1]]) } };"
                  + part + "process.stdout.write(JSON.stringify([playWeatherNear(5, 5), playWeatherNear(14, 5),"
                  "playWeatherNear(60, 60), playWeatherNear(101, 99), playWeatherNear(-30, 5)]));")
        ran = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=30)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        self.assertEqual(json.loads(ran.stdout), [True, True, False, True, False],
                         "in a place and just past it, by a path: weather; out in the dark: none")


if __name__ == "__main__":
    unittest.main()
