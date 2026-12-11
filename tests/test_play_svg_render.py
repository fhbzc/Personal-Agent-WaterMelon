"""A painting's light laid over it is drawn as light, not over everything (the user, 2026-11-24: "你这个图片和你的构思match
吗？" - svglib drew a mostly clear radial gradient opaque, and the keepsake's card and pixel object came from that)."""

from __future__ import annotations

import unittest

import support  # noqa: F401

from personalized_agent.agent import playpieces as pieces

SVG = ('<svg viewBox="0 0 16 16" xmlns="http://www.w3.org/2000/svg"><defs>'
       '<radialGradient id="lt" cx="0.3" cy="0.2" r="0.9"><stop offset="0" stop-color="#ffffff" stop-opacity="0.4"/>'
       '<stop offset="1" stop-color="#000000" stop-opacity="0.2"/></radialGradient>'
       '<radialGradient id="none"><stop offset="0" stop-color="#ffffff" stop-opacity="0"/></radialGradient>'
       '<linearGradient id="wood"><stop offset="0" stop-color="#7a4322"/><stop offset="1" stop-color="#3e1d0d"/>'
       '</linearGradient></defs>'
       '<rect width="16" height="16" fill="url(#wood)"/><rect x="4" y="4" width="8" height="8" fill="#ffeecc"/>'
       '<rect width="16" height="16" fill="url(#lt)"/><circle cx="8" cy="8" r="3" fill="url(#none)"/></svg>')


class LightOverItTests(unittest.TestCase):
    def test_a_clear_gradient_becomes_one_colour_at_its_opacity(self) -> None:
        said = pieces.svg_for_svglib(SVG)
        self.assertIn('fill="url(#wood)"', said, "an opaque gradient is left as it is")
        self.assertNotIn('fill="url(#lt)"', said)
        self.assertRegex(said, r'<rect width="16" height="16" fill="#[0-9a-f]{6}" fill-opacity="0\.300"')
        self.assertNotIn("url(#none)", said, "a wholly clear shape is left out")
        self.assertEqual(pieces.svg_for_svglib('<svg><rect fill="#fff"/></svg>'), '<svg><rect fill="#fff"/></svg>')

    def test_the_picture_shows_what_is_under_the_light(self) -> None:
        drawn = pieces.render_svg(SVG, 1, 1 - pieces.UP_TILES)
        if drawn is None:
            self.skipTest("svglib is not here")
        import base64
        import io
        from PIL import Image
        picture = Image.open(io.BytesIO(base64.b64decode(drawn["data"]))).convert("RGB")
        middle = picture.getpixel((picture.width // 2, picture.height // 2))
        self.assertGreater(sum(middle), 450, f"the pale square under the light shows: {middle}")


if __name__ == "__main__":
    unittest.main()
