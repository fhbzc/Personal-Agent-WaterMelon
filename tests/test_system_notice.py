"""THE SYSTEM'S OWN NOTIFICATIONS WHILE THE SIDE PANEL IS PUT AWAY (the user, 2026-12-18: "系统消息弹出是在sidebar collapose的
时候， 所有notifictaion都是系统消息弹出"; the plan - "都做"): its words, its link, the identity kept in the registry (a stand-in
for it here - the real one never touched), the press handed to the agent running and its card opened; popped only
while the panel is put away, never in quiet hours or while the agent has the screen. Nothing is shown on the screen."""

from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from support import TemporaryAgent

from personalized_agent.platform_layer import system_notice as sn

ROOT = Path(__file__).resolve().parents[1]


class LinksAndWordsTests(unittest.TestCase):
    def test_a_link_says_its_notification_and_nothing_else_is_taken(self) -> None:
        link = sn.link_of("notif_ab12")
        self.assertEqual(link, "watermelon-agent:note/notif_ab12")
        self.assertEqual(sn.note_of(link), "notif_ab12")
        self.assertEqual(sn.note_of(f'"{link}/"'), "notif_ab12", "as Windows hands it, quoted")
        for other in ("https://example.org/note/notif_ab12", "watermelon-agent:note/../x", "watermelon-agent:note/",
                      "watermelon-agent:note/a b", "", None):
            self.assertEqual(sn.note_of(other), "")

    def test_its_title_and_a_line_or_two_its_title_not_said_twice(self) -> None:
        said = sn.words_of({"title": "Ferry at nine", "message": "Ferry at nine\nPier 4, bring the tickets.\n"
                            "The second line.\nA third one."})
        self.assertEqual(said["title"], "Ferry at nine")
        self.assertEqual(said["body"], "Pier 4, bring the tickets.\nThe second line.")

    def test_the_report_a_line_a_section(self) -> None:
        said = sn.words_of({"title": "Your report: 3 to know", "message": "Your report: 3 to know",
                            "metadata": {"daily_report": {"issue": "rep_1", "sections": [
                                {"title": "For you to know", "items": [1, 2, 3]},
                                {"title": "Waiting for you", "items": [1, 2]}, {"title": "Empty", "items": []}]}}})
        self.assertEqual(said["body"], "For you to know: 3\nWaiting for you: 2")

    def test_a_summary_carrying_the_report_as_a_link_says_its_own_words(self) -> None:
        said = sn.words_of({"title": "Your day", "message": "Two things wait for you.\nDone: the tide report.",
                            "metadata": {"daily_report": {"issue": "rep_1", "link_only": True}}})
        self.assertEqual(said["body"], "Two things wait for you.\nDone: the tide report.")

    def test_the_toast_opens_its_link_its_words_escaped(self) -> None:
        xml = sn.toast_xml('Tide <tables> & "dates"', "line one\nline two", sn.link_of("notif_1"))
        self.assertIn('activationType="protocol" launch="watermelon-agent:note/notif_1"', xml)
        self.assertIn("<text>Tide &lt;tables&gt; &amp; &quot;dates&quot;</text><text>line one</text>"
                      "<text>line two</text>", xml)
        self.assertEqual(xml.count("<toast "), 1)


class _Key:
    def __init__(self, store: dict, path: str) -> None:
        self.store, self.path = store, path

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class FakeRegistry:
    """HKCU as a dict - {key: {value name: value}} - the real registry never touched."""
    HKEY_CURRENT_USER, KEY_SET_VALUE, KEY_READ, KEY_WRITE, REG_SZ = "HKCU", 2, 1, 4, 1

    def __init__(self) -> None:
        self.keys: dict = {}

    def CreateKeyEx(self, _root, path, _reserved, _access):
        parts = path.split("\\")
        for n in range(1, len(parts) + 1):            # as the registry does: the keys above it made too
            self.keys.setdefault("\\".join(parts[:n]), {})
        return _Key(self.keys, path)

    def SetValueEx(self, handle, name, _reserved, _kind, value):
        self.keys[handle.path][name] = value

    def OpenKey(self, _root, path, _reserved, _access):
        if path not in self.keys:
            raise OSError(path)
        return _Key(self.keys, path)

    def EnumKey(self, handle, index):
        children = sorted({k[len(handle.path) + 1:].split("\\")[0] for k in self.keys
                           if k.startswith(handle.path + "\\")})
        if index >= len(children):
            raise OSError("no more")
        return children[index]

    def DeleteKey(self, _root, path):
        if any(k.startswith(path + "\\") for k in self.keys):
            raise OSError("has children")
        del self.keys[path]


class TheRegistryTests(unittest.TestCase):
    def test_its_identity_and_its_link_written_and_taken_out(self) -> None:
        fake = FakeRegistry()
        with mock.patch.object(sn, "_picture", return_value=r"C:\App\watermelon-logo.png"):
            self.assertTrue(sn.register(r"C:\Data\Agent", winreg=fake))
        ident = r"Software\Classes\AppUserModelId\WaterMelon.PersonalAgent"
        self.assertEqual(fake.keys[ident]["DisplayName"], "Personal Agent WaterMelon")
        self.assertEqual(fake.keys[ident]["IconUri"], r"C:\App\watermelon-logo.png")
        self.assertEqual(fake.keys[r"Software\Classes\watermelon-agent"]["URL Protocol"], "")
        command = fake.keys[r"Software\Classes\watermelon-agent\shell\open\command"][""]
        self.assertIn('"%1"', command)
        self.assertIn("--open-note", command)
        self.assertIn("C:\\\\Data\\\\Agent", command, "the agent's own data folder, to hand the press to it")
        sn.unregister(winreg=fake)
        self.assertEqual([k for k in fake.keys if "WaterMelon.PersonalAgent" in k or "watermelon-agent" in k], [],
                         "nothing of it left")
        self.assertIn(r"Software\Classes\AppUserModelId", fake.keys, "what is not its own left")

    def test_from_the_sources_the_command_is_python_that_finds_them(self) -> None:
        with mock.patch.object(sys, "frozen", False, create=True):
            command = sn.open_command(r"C:\Data\Agent")
        found = re.match(r'^"([^"]+)" -c "(.*)" "%1"$', command)
        self.assertIsNotNone(found, command)
        code = found.group(2)
        compile(code, "<the link's command>", "exec")
        self.assertIn(repr(str(ROOT)), code)
        self.assertIn("main(['--open-note', sys.argv[1], '--root', 'C:\\\\Data\\\\Agent'])", code)

    def test_packaged_the_program_itself(self) -> None:
        with mock.patch.object(sys, "frozen", True, create=True), \
                mock.patch.object(sys, "executable", r"C:\Program Files\WaterMelon\PersonalAgentWaterMelon.exe"):
            command = sn.open_command("")
        self.assertEqual(command, r'"C:\Program Files\WaterMelon\PersonalAgentWaterMelon.exe" --open-note "%1"')

    def test_the_uninstaller_takes_it_out(self) -> None:
        iss = (ROOT / "build" / "windows" / "installer.iss").read_text(encoding="utf-8")
        self.assertIn('Parameters: "--system-notices off"', iss)


class ThePressHandedToTheAgentRunningTests(unittest.TestCase):
    def test_the_link_handed_with_the_key_to_the_local_api(self) -> None:
        from personalized_agent import __main__ as entry
        sent = []

        class Answer:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        with tempfile.TemporaryDirectory() as root:
            def urlopen(request, timeout=0):
                sent.append(request)
                return Answer()
            allow = mock.patch("ctypes.windll.user32.AllowSetForegroundWindow", create=True) \
                if sys.platform == "win32" else mock.patch.object(sys, "platform", sys.platform)
            with mock.patch("urllib.request.urlopen", side_effect=urlopen), allow:
                done = entry._open_note(["watermelon-agent:note/notif_ab12", "--root", root])
            from personalized_agent.api.access import ApiAccess, key_file_for
            from personalized_agent.common.paths import AppPaths, resolve_root
            key = ApiAccess(key_file_for(AppPaths(resolve_root(Path(root))).credentials_dir)).key
        self.assertEqual(done, 0)
        request = sent[0]
        self.assertEqual(request.full_url, "http://127.0.0.1:8756/api/side/open-note")
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(json.loads(request.data), {"notification": "notif_ab12"})
        self.assertEqual(request.headers.get("X-pa-key"), key)

    def test_any_other_link_is_turned_away_with_nothing_sent(self) -> None:
        from personalized_agent import __main__ as entry
        with mock.patch("urllib.request.urlopen") as urlopen:
            self.assertEqual(entry._open_note(["https://example.org/x"]), 2)
        urlopen.assert_not_called()

    def test_its_card_opened_in_the_notifications(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        app = agent.app
        said = app.conversations.add_message(app.notes_conversation(), "assistant", "(Sent to the user) Ferry at nine",
                                             metadata={"origin": "notification", "notification_id": "notif_ab12"})
        opened = []
        app.side_panel_open = lambda: opened.append(True)
        seq = app.side_events.last
        out = app.open_note("notif_ab12")
        self.assertEqual(out["message"], said["id"])
        self.assertEqual(opened, [True], "the side panel opened")
        told = [(kind, data) for _seq, kind, data in app.side_events.after(seq, 1.0)]
        self.assertIn(("open_note", {"message": said["id"], "notification": "notif_ab12"}), told)
        # one not found: the panel at the notifications' end
        self.assertEqual(app.open_note("notif_gone")["message"], "")

    def test_the_route_and_the_page(self) -> None:
        routes = (ROOT / "personalized_agent" / "api" / "routes.py").read_text(encoding="utf-8")
        self.assertIn('@route("POST", "/api/side/open-note")', routes)
        js = (ROOT / "personalized_agent" / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn('line.addEventListener("open_note"', js)
        self.assertIn("if (said.message) sideJumpToNote(String(said.message));", js)


class PoppedOnlyWhileThePanelIsPutAwayTests(unittest.TestCase):
    def setUp(self) -> None:
        from personalized_agent.ui.desktop import DesktopAgent
        self.Desk = DesktopAgent
        self.shown = []
        self.desk = SimpleNamespace(system_notices=SimpleNamespace(ready=True, show=lambda said: self.shown.append(
            said) or True), app=SimpleNamespace(screen_control=SimpleNamespace(on=False)))
        self.panel_shown = False
        mock.patch.object(DesktopAgent, "_side_panel_here", lambda _self: True).start()
        mock.patch.object(DesktopAgent, "_side_panel_shown", lambda _self: self.panel_shown).start()
        self.addCleanup(mock.patch.stopall)
        self.said = {"id": "notif_1", "title": "Ferry at nine", "message": "Pier 4"}

    def test_put_away_the_system_pops_it(self) -> None:
        self.assertTrue(self.Desk._pop_by_the_system(self.desk, self.said))
        self.assertEqual(self.shown, [self.said])

    def test_shown_quiet_or_the_agent_at_the_screen_none(self) -> None:
        self.panel_shown = True
        self.assertFalse(self.Desk._pop_by_the_system(self.desk, self.said), "the panel pops it in the chat")
        self.panel_shown = False
        self.assertFalse(self.Desk._pop_by_the_system(self.desk, dict(self.said, quiet=True)), "quiet hours")
        self.desk.app.screen_control.on = True
        self.assertFalse(self.Desk._pop_by_the_system(self.desk, self.said), "the agent has the screen")
        self.assertEqual(self.shown, [])

    def test_where_they_cannot_be_shown_none(self) -> None:
        self.desk.system_notices.ready = False
        self.assertFalse(self.Desk._pop_by_the_system(self.desk, self.said))

    def test_the_reports_own_popup_not_beside_a_panel_put_away(self) -> None:
        from personalized_agent.ui import popups
        self.assertTrue(popups._system_says_it(self.desk))
        self.panel_shown = True
        self.assertFalse(popups._system_says_it(self.desk), "beside a panel shown, as before")


if __name__ == "__main__":
    unittest.main()
