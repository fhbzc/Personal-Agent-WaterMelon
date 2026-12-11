"""FAST SAMPLING (listener/providers/fast_reading.py): which windows are read
often, a window's fingerprint, and the pace of the looks."""

import unittest
from unittest.mock import patch

from PIL import Image

from personalized_agent.listener.providers import fast_reading
from personalized_agent.listener.providers.fast_reading import Pace, fingerprint, same_picture, wanted


class Config(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def stripes(every, shade=255):
    """Bands as wide as they are apart - a window's blocks, not hairlines."""
    picture = Image.new("L", (180, 160), 0)
    for x in range(0, 180, 2 * every):
        picture.paste(shade, (x, 0, min(180, x + every), 160))
    return picture


class WhichWindowsTests(unittest.TestCase):

    def test_chat_and_mail_applications_by_name_on_every_platform(self):
        config = Config()
        for application in ("Weixin.exe", "WeChat", "微信", "WeChat.app", "Slack", "Telegram Desktop",
                            "OUTLOOK.EXE", "olk.exe", "Thunderbird", "Mail", "Foxmail.exe", "DingTalk"):
            self.assertTrue(wanted(config, application, ""), application)
        for application in ("WINWORD.EXE", "Code.exe", "Preview", "Finder", "explorer.exe"):
            self.assertFalse(wanted(config, application, "A synthetic report"), application)

    def test_web_mail_chat_and_social_pages_by_their_tab_title(self):
        config = Config()
        for title in ("Inbox (3) - someone@example.com - Gmail", "Mail - Example Person - Outlook",
                      "QQ邮箱 - 收件箱", "网易免费邮箱 - 163邮箱", "Yahoo Mail", "Proton Mail",
                      "general - Example Team - Slack", "WhatsApp", "Home / X", "微博", "小红书 - 你的生活指南",
                      "Feed | LinkedIn"):
            self.assertTrue(wanted(config, "chrome.exe", title), title)
        self.assertFalse(wanted(config, "chrome.exe", "A synthetic recipe page - Example Site"))

    def test_the_lists_and_the_switch_are_settings(self):
        config = Config(listener_fast_applications="Example Chat\nAnother.exe", listener_fast_titles="example board")
        self.assertTrue(wanted(config, "Example Chat", ""))
        self.assertTrue(wanted(config, "another.exe", ""))
        self.assertFalse(wanted(config, "Weixin.exe", ""), "the list given replaces the defaults")
        self.assertTrue(wanted(config, "firefox.exe", "The Example Board - Firefox"))
        config["listener_fast_enabled"] = False
        self.assertFalse(wanted(config, "Example Chat", ""))


class FingerprintTests(unittest.TestCase):

    def test_the_same_picture_and_a_changed_one(self):
        one = fingerprint(stripes(20))
        self.assertTrue(same_picture(one, fingerprint(stripes(20))))
        self.assertFalse(same_picture(one, fingerprint(stripes(7))))
        self.assertIsNone(fingerprint(None))
        self.assertFalse(same_picture(None, one), "no picture is never the same")

    # FINE ENOUGH FOR A LINE (the user, 2026-12-02: "可以，做细"): the 64-bit hash before took a page scrolled by three
    # lines and a new message at the bottom for the same picture.
    WORDS = "the harbour survey moves to thursday because the tide tables are better then".split()

    def page(self, top=0, rows=44, cursor=False, bubble=None, say="", clock=""):
        from PIL import ImageDraw, ImageFont
        font = ImageFont.load_default()
        picture = Image.new("RGB", (1600, 1000), "white")
        draw = ImageDraw.Draw(picture)
        for row in range(rows):
            n = top + row
            line = " ".join(self.WORDS[(n * 7 + k * 3) % len(self.WORDS)] for k in range(4 + (n * 5) % 9))
            draw.text((30, 10 + row * 22), line, fill="black", font=font)
        if cursor:
            draw.rectangle((300, 500, 302, 518), fill="black")
        if bubble:
            draw.rectangle(bubble, fill="#95ec69")
            draw.text((bubble[0] + 10, bubble[1] + 8), "ok", fill="black", font=font)
        if say:
            draw.text((30, 950), say, fill="black", font=font)
        if clock:
            draw.text((1500, 10), clock, fill="#888888", font=font)
        return picture

    def test_a_cursor_or_a_clock_is_the_same_picture(self):
        one = fingerprint(self.page())
        self.assertTrue(same_picture(one, fingerprint(self.page(cursor=True))))
        self.assertTrue(same_picture(one, fingerprint(self.page(clock="10:46"))))
        self.assertTrue(same_picture(one, fingerprint(self.page().resize((1200, 750)))), "the size alone")

    def test_a_page_scrolled_by_a_line_is_not(self):
        one = fingerprint(self.page())
        self.assertFalse(same_picture(one, fingerprint(self.page(top=1))))
        self.assertFalse(same_picture(one, fingerprint(self.page(top=3))))

    def test_a_new_message_at_the_bottom_is_not(self):
        chat = fingerprint(self.page(rows=30, clock="10:45"))
        self.assertFalse(same_picture(chat, fingerprint(self.page(rows=30, clock="10:45",
                                                                  bubble=(1400, 900, 1470, 935)))), "a short bubble")
        self.assertFalse(same_picture(chat, fingerprint(self.page(rows=30, clock="10:45", say="thanks, see you"))),
                         "one plain line")


@patch("personalized_agent.listener.providers.fast_reading._on_battery", return_value=False)
class PaceTests(unittest.TestCase):

    def setUp(self):
        self.pace = Pace(Config())
        self.window = ("WeChat", "Test chat", 1)

    def test_read_when_changed_and_slower_while_unchanged(self, _battery):
        still = bytes([200] * 2560)
        blink = bytes([215, 215] + [200] * 2558)                       # two squares moved: a cursor
        self.assertTrue(self.pace.looked(self.window, still, 100))
        self.assertFalse(self.pace.looked(self.window, still, 101))
        self.assertFalse(self.pace.looked(self.window, blink, 102), "a cursor's blink is the same")
        self.assertTrue(self.pace.looked(("WeChat", "Other chat", 1), blink, 103), "a new window")
        self.assertEqual(self.pace.interval(False, 104), 3.0)
        self.assertEqual(self.pace.interval(False, 113), 3.0)
        self.assertEqual(self.pace.interval(False, 133), 5.0)
        self.assertEqual(self.pace.interval(True, 133), 3.0, "typing keeps every 3 s")
        self.assertTrue(self.pace.read_now(False, True, 133))
        self.assertFalse(self.pace.read_now(False, False, 133))

    def test_a_budget_of_one_core_over_half_a_minute(self, _battery):
        self.pace.took(100, 7.0)
        self.assertFalse(self.pace.over_budget(101), "7 s of 30 is within 25%")
        self.pace.took(101, 1.0)
        self.assertTrue(self.pace.over_budget(102))
        self.assertFalse(self.pace.read_now(True, True, 102))
        self.assertEqual(self.pace.held_by_budget, 1)
        self.assertEqual(self.pace.interval(True, 102), 5.0)
        self.assertFalse(self.pace.over_budget(131), "the old reads have left the half minute")

    def test_on_battery_never_more_often_than_its_floor(self, battery):
        battery.return_value = True
        self.assertEqual(self.pace.interval(True, 100), 5.0)
        self.pace.config["listener_fast_battery_seconds"] = 10
        self.assertEqual(self.pace.interval(True, 100), 10.0)

    def test_settings_are_bounded(self, _battery):
        self.pace.config.update(listener_fast_interval_seconds=0.1, listener_fast_cpu_percent=500)
        self.assertEqual((self.pace.fastest(), self.pace.budget_share()), (3.0, 1.0), "never faster than 3 s")
        self.pace.config["listener_fast_interval_seconds"] = "not a number"
        self.assertEqual(self.pace.fastest(), 3.0)

    def test_forgetting_makes_the_next_look_a_change(self, _battery):
        self.pace.looked(self.window, 7, 100)
        self.pace.forget()
        self.assertTrue(self.pace.looked(self.window, 7, 101))

    def _look(self, picture, at, typing=False):
        changed = self.pace.looked(self.window, picture, at)
        return self.pace.read_now(changed, typing, at)

    def test_a_page_scrolled_is_read_once_it_stands_still(self, _battery):
        """The user, 2026-12-06: WeChat's Moments stuttered, read every 3-4 s while scrolled - "一起改"."""
        pages = [bytes([one] * 2560) for one in (20, 80, 140, 200)]
        self.assertTrue(self._look(pages[0], 97), "a window come to the front: read at once")
        self.assertFalse(self._look(pages[1], 100), "a change: not read under the user's hand")
        self.assertEqual(self.pace.interval(False, 100), fast_reading.SETTLE_SECONDS, "looked at again in a second")
        self.assertFalse(self._look(pages[2], 101), "still scrolling")
        self.assertFalse(self._look(pages[3], 102))
        self.assertTrue(self._look(pages[3], 103), "stood still a second: read")
        self.assertEqual(self.pace.interval(False, 103), 3.0, "nothing waits: the pace as before")
        self.assertFalse(self._look(pages[3], 106), "read already, unchanged")
        self.assertEqual(self.pace.held_unsettled, 3)

    def test_a_window_that_never_stands_still_is_read_after_a_while(self, _battery):
        self.assertTrue(self._look(bytes([0] * 2560), 99), "come to the front")
        for second in range(10):
            self.assertFalse(self._look(bytes([second * 20 + 30] * 2560), 100 + second), second)
        self.assertTrue(self._look(bytes([250] * 2560), 110), "a video or an animation: read all the same")

    def test_typing_is_read_at_once_and_a_window_with_no_picture_as_before(self, _battery):
        self.assertTrue(self._look(bytes([20] * 2560), 100, typing=True))
        self.assertTrue(self._look(None, 101), "no picture: no standing still seen, read as before")


class BatteryTests(unittest.TestCase):

    def test_no_battery_or_no_psutil_is_not_on_battery(self):
        with patch("psutil.sensors_battery", return_value=None):
            self.assertFalse(fast_reading._on_battery())
        with patch("psutil.sensors_battery", side_effect=RuntimeError("no sensors")):
            self.assertFalse(fast_reading._on_battery())


if __name__ == "__main__":
    unittest.main()
