"""Every drawing has its own arrowhead. One id shared by every drawing on the
page meant each arrow used the FIRST drawing's head - and where that one was
hidden (another tab, a way not in front) no arrow had a head at all."""

from __future__ import annotations

import unittest

from test_panels import _javascript_engine


class OwnHeadsTests(unittest.TestCase):

    def setUp(self) -> None:
        kind, self.engine = _javascript_engine()
        if kind != "chrome":
            self.skipTest("no browser available to render the page")

    # (Two stage maps each pointing at their own head - xpGraphSvg, the drawing of the agents' work - went with that drawing
    # and the thorough way, 2026-12-16: "thorough 可以都删掉".)

    def test_and_so_do_the_task_pictures(self) -> None:
        import pathlib
        js = (pathlib.Path(__file__).resolve().parents[1] / "personalized_agent" / "api"
              / "web" / "app.js").read_text(encoding="utf-8")
        for fixed in ('url(#sb-arrow)', 'url(#sb-tt-arrow)', 'url(#xp-head)',
                      'id="sb-arrow"', 'id="sb-tt-arrow"', 'id="xp-head"'):
            self.assertNotIn(fixed, js)


if __name__ == "__main__":
    unittest.main()
