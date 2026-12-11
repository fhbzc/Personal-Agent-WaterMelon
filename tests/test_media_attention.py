"""A video playing in the window in front is somebody at the computer (the user, 2026-11-24: a
video watched without a touch read as away after five minutes, so nothing of it was recorded
until it was over)."""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest import mock

from personalized_agent.platform_layer import base
from personalized_agent.platform_layer.base import (ActiveWindow, PlatformActivityProvider,
                                                    attention_clock)
from personalized_agent.platform_layer.macos import video_held_by_front


class FakeActivity(PlatformActivityProvider):
    def __init__(self) -> None:
        self.idle = 0.0
        self.playing = False
        self.asked = 0

    def get_active_application(self):
        return "player.exe"

    def get_active_window(self):
        return ActiveWindow(application="player.exe", pid=7, executable="C:/x/player.exe")

    def seconds_since_input(self):
        return self.idle

    def media_playing_in_front(self, window):
        self.asked += 1
        return self.playing


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class AttentionTest(unittest.TestCase):
    def setUp(self) -> None:
        self.clock = Clock()
        patcher = mock.patch.object(base.time, "monotonic", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.activity = FakeActivity()

    def test_touched_lately_is_the_hands_and_nothing_is_asked(self) -> None:
        self.activity.idle = 20.0
        self.assertEqual(self.activity.seconds_since_attention(), 20.0)
        self.assertEqual(self.activity.asked, 0)

    def test_a_video_in_front_is_somebody_here(self) -> None:
        self.activity.idle, self.activity.playing = 400.0, True
        self.assertEqual(self.activity.seconds_since_attention(), 0.0)

    def test_nothing_playing_is_the_hands(self) -> None:
        self.activity.idle = 400.0
        self.assertEqual(self.activity.seconds_since_attention(), 400.0)

    def test_after_the_video_stops_away_counts_from_when_it_stopped(self) -> None:
        self.activity.idle, self.activity.playing = 400.0, True
        self.activity.seconds_since_attention()
        self.activity.playing = False
        self.clock.now += 30
        self.activity.idle = 430.0
        self.assertAlmostEqual(self.activity.seconds_since_attention(), 30.0)

    def test_asked_at_most_every_ten_seconds(self) -> None:
        self.activity.idle, self.activity.playing = 400.0, True
        for _ in range(5):
            self.activity.seconds_since_attention()
            self.clock.now += 1
        self.assertEqual(self.activity.asked, 1)
        self.clock.now += 10
        self.activity.seconds_since_attention()
        self.assertEqual(self.activity.asked, 2)

    def test_a_platform_that_cannot_say_is_the_hands(self) -> None:
        self.activity.idle = None
        self.assertIsNone(self.activity.seconds_since_attention())

    def test_attention_clock_for_a_plain_fake_is_its_input_clock(self) -> None:
        plain = SimpleNamespace(seconds_since_input=lambda: 5.0)
        self.assertEqual(attention_clock(plain)(), 5.0)
        self.assertIsNone(attention_clock(None))
        self.assertEqual(attention_clock(self.activity), self.activity.seconds_since_attention)


class MacAssertionsTest(unittest.TestCase):
    SAMPLE = (
        "Listed by owning process:\n"
        "   pid 321(coreaudiod): [0x0001] 00:02:00 PreventUserIdleSystemSleep named: \"audio\"\n"
        "   pid 654(Google Chrome): [0x0002] 00:02:00 PreventUserIdleDisplaySleep named: "
        "\"Video Wake Lock\"\n"
        "   pid 987(com.apple.WebKit.GPU): [0x0003] 00:01:00 PreventUserIdleDisplaySleep named: "
        "\"WebKit Media\"\n")

    def test_the_front_program_holding_the_display_is_a_video(self) -> None:
        self.assertTrue(video_held_by_front(self.SAMPLE, ActiveWindow(application="Google Chrome")))
        self.assertTrue(video_held_by_front(self.SAMPLE, ActiveWindow(application="x", pid=654)))

    def test_safari_counts_webkit(self) -> None:
        self.assertTrue(video_held_by_front(self.SAMPLE, ActiveWindow(application="Safari")))

    def test_sound_alone_or_another_program_is_not(self) -> None:
        self.assertFalse(video_held_by_front(self.SAMPLE, ActiveWindow(application="Mail")))
        self.assertFalse(video_held_by_front(self.SAMPLE, ActiveWindow(application="coreaudiod")))


class PresenceTest(unittest.TestCase):
    def test_watching_is_not_away_and_the_hands_still_say_hands_off(self) -> None:
        from personalized_agent.listener.providers.application import ApplicationProvider
        activity = FakeActivity()
        activity.idle, activity.playing = 400.0, True
        platform = SimpleNamespace(activity=activity, name="test")
        provider = ApplicationProvider({"listener_presence_seconds": 300}, platform=platform)
        said = []
        provider.emit = lambda event: said.append(event.event_type)
        hands = []
        provider._watch_hands = lambda idle: hands.append(idle)
        provider._watch_presence()
        self.assertIn("presence.back", said)
        self.assertNotIn("presence.away", said)
        self.assertEqual(hands, [400.0])

    def test_left_alone_is_away(self) -> None:
        from personalized_agent.listener.providers.application import ApplicationProvider
        activity = FakeActivity()
        activity.idle = 400.0
        platform = SimpleNamespace(activity=activity, name="test")
        provider = ApplicationProvider({"listener_presence_seconds": 300}, platform=platform)
        said = []
        provider.emit = lambda event: said.append(event.event_type)
        provider._watch_hands = lambda idle: None
        provider._watch_presence()
        self.assertIn("presence.away", said)

    def test_the_screen_keeps_reading_while_a_video_plays(self) -> None:
        from personalized_agent.listener.providers.screen import ScreenProvider
        activity = FakeActivity()
        activity.idle, activity.playing = 400.0, True
        provider = ScreenProvider.__new__(ScreenProvider)
        provider.platform = SimpleNamespace(activity=activity)
        provider.config = {"listener_presence_seconds": 300}
        self.assertTrue(provider._somebody_is_here())
        activity.playing = False
        activity.__dict__.pop("_media_seen", None)
        self.assertFalse(provider._somebody_is_here())


if __name__ == "__main__":
    unittest.main()
