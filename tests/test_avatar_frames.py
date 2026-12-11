"""The flat avatar's face drawn only where it is (its icon on the tray and the taskbar; the avatar's own window,
which drew it six times a second, never shown since 2026-11-23)."""

from __future__ import annotations

import unittest

from support import ROOT  # noqa: F401 - puts the repository on the path


class TheFlatFaceOnlyWhereItIsTests(unittest.TestCase):
    """The flat avatar's face textured and scaled only where it is drawn (22 of a frame's 29 ms were the whole
    layer's): every pixel as when the whole layer was."""

    def test_every_pixel_as_when_the_whole_layer_was(self) -> None:
        import itertools
        from unittest import mock

        import numpy as np

        from personalized_agent.agent.character import watermelon_flat as wf
        rig = wf.Watermelon(scale=2)
        poses = list(itertools.product(["idle", "hover", "grabbed", "sneaky", "notification"],
                                       [(0.0, 0.0), (1.0, -1.0), (-0.6, 0.4)], [0.0, 1.0], [0.0, 0.6]))
        near = [np.asarray(rig.frame(m, look, blink, 0.5, 1.01, 0.0, size=128, smile=smile))
                for m, look, blink, smile in poses]
        with mock.patch.object(wf, "FACE_MARGIN", 1000):      # the whole layer, as before
            whole = [np.asarray(rig.frame(m, look, blink, 0.5, 1.01, 0.0, size=128, smile=smile))
                     for m, look, blink, smile in poses]
        for pose, a, b in zip(poses, near, whole):
            self.assertEqual(int(np.abs(a.astype(int) - b.astype(int)).max()), 0, pose)

    def test_the_grain_is_made_once(self) -> None:
        from personalized_agent.agent.character import watermelon_flat as wf
        self.assertIs(wf._grain(2), wf._grain(2))


if __name__ == "__main__":
    unittest.main()
