"""RIGHT-CLICK, DELEGATE WORK (the user, 2026-11-01: "在任何一个网页，程序，我可
以直接右键，delegate work ... 或者选中一行字，context就是这个网址，尤其是这个字";
"对全平台，全工具支持"; "跳出来的delegate panel要显示当前点击的context").

EVERY RIGHT-CLICK'S DELEGATE WORK IS GONE (the user, 2026-11-23: "现在没有delegate work 这个按钮了，
extension里这部分也要删除。全部在chat里说就行", then "Remove them all"): the browser extension helps with
the pages alone, an old menu's flags and messages are said to be gone, and what an earlier version
put on the computer is taken out once. A piece of work made from a right-click before still tells its
run what was clicked. Never the real registry, the real browsers' folders or the clipboard: a fake
registry and folders of the tests' own. Every page and person here is made up."""

from __future__ import annotations

import io
import json
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from support import TemporaryAgent

from personalized_agent.agent.work import picked
from personalized_agent.agent.work.delegate import instruction_of
from personalized_agent.platform_layer import browser_extension as extension
from personalized_agent.platform_layer import native_host

#: THE EXTENSION'S SOURCES are in the private repository alone (the user,
#: 2026-11-02): where they are not, the tests that read them are skipped.
HAS_SOURCE = extension.source().is_dir()

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
SELECTED = {"where": "browser", "app": "Google Chrome", "url": "https://example.org/garden",
            "title": "Garden club - spring plans", "text": "Plant the tomatoes by May 10.",
            "around": "Spring plans. Plant the tomatoes by May 10. Bring gloves.",
            "page": "Garden club. Spring plans. Plant the tomatoes by May 10."}


def _old_right_click_window() -> dict:
    """The window a piece of work made from a right-click before kept (as picked.as_draft made it)."""
    one = dict(SELECTED, kind="selection")
    return {"title": one["title"], "app": one["app"], "picked": one, "url": one["url"],
            "text": one["around"] + "\n\n" + one["page"]}


class PickedTests(unittest.TestCase):
    """What was right-clicked BEFORE (2026-11-23) is still told to its run, first."""

    def test_the_run_is_told_what_was_right_clicked(self) -> None:
        told = "\n".join(picked.told(_old_right_click_window()["picked"]))
        self.assertIn("THE SELECTED TEXT - what the work is about above all", told)
        self.assertIn("its address: https://example.org/garden", told)
        draft = {"text": "Plant the tomatoes by May 10.", "window": _old_right_click_window(),
                 "options": {"instruction": "put it in my calendar"}}
        said = instruction_of(draft, {})
        self.assertIn("WHAT THE USER RIGHT-CLICKED: selected text, in Google Chrome", said)
        self.assertNotIn("WHAT THE USER HANDED OVER:", said, "said once, as it was clicked")

    def test_nothing_is_handed_over_from_a_right_click_any_more(self) -> None:
        self.assertEqual(set(picked.__all__), {"told", "KIND_WORDS"})
        root = Path(__file__).resolve().parents[1] / "personalized_agent"
        for gone in ("agent/work/handover.py", "platform_layer/explorer_menu.py",
                     "platform_layer/system_menus.py", "platform_layer/editor_menus.py",
                     "ui/selection.py", "ui/quick_delegate.py", "resources/editor_menus"):
            self.assertFalse((root / gone).exists(), gone)


def _message(said) -> bytes:
    body = json.dumps(said).encode("utf-8")
    return struct.pack("=I", len(body)) + body


def _answers(raw: bytes):
    out, at = [], 0
    while at < len(raw):
        size = struct.unpack("=I", raw[at:at + 4])[0]
        out.append(json.loads(raw[at + 4:at + 4 + size]))
        at += 4 + size
    return out


class NativeHostTests(unittest.TestCase):

    def test_ping_and_an_old_delegate_answered_as_gone(self) -> None:
        """An older extension's Delegate work (the user, 2026-11-23: "extension里这部分也要删除"): said
        to be gone - nothing kept, nothing opened."""
        with tempfile.TemporaryDirectory() as data:
            inbound = io.BytesIO(_message({"type": "ping"})
                                 + _message({"type": "delegate", "picked": SELECTED, "opens": True,
                                             "id": "a1b2c3d4e5f60718"})
                                 + _message({"type": "something else"}))
            outbound = io.BytesIO()
            self.assertEqual(native_host.serve(Path(data), inbound, outbound), 0)
            said = _answers(outbound.getvalue())
            self.assertTrue(said[0]["ok"] and said[0]["version"])
            self.assertEqual(said[1], {"ok": False, "error": native_host.DELEGATE_GONE})
            self.assertIn("chat", said[1]["error"])
            self.assertFalse(said[2]["ok"])
            self.assertEqual(list(Path(data).iterdir()), [], "nothing kept")
        self.assertFalse(hasattr(native_host, "open_apart"))

    def test_a_browser_that_says_it_is_here_and_an_old_learn_answered_as_none(self) -> None:
        """LEARN IS A MESSAGE NO MORE (the user, 2026-11-22: the learning takes nothing handed
        over): an older extension's is not the agent's - nothing kept, no box opened."""
        with tempfile.TemporaryDirectory() as data:
            inbound = io.BytesIO(_message({"type": "here", "browser": "Brave"})
                                 + _message({"type": "learn", "picked": dict(
                                     SELECTED, app="Microsoft Edge")}))
            outbound = io.BytesIO()
            native_host.serve(Path(data), inbound, outbound)
            said = _answers(outbound.getvalue())
            self.assertEqual(said[0], {"ok": True})
            self.assertFalse(said[1]["ok"])
            # Not this computer's own browser folders (the lab Mac has Chrome without the extension: "absent").
            from unittest import mock
            with mock.patch.object(extension, "_on_disk", return_value=None):
                rows = {one["key"]: one for one in extension.browsers(Path(data))}
            self.assertEqual(rows["chrome"]["state"], "installed", "Chrome's store serves Brave too")

    def test_the_old_flags_do_nothing_and_say_so(self) -> None:
        """An old menu's --learn, --learn-note or --learn-picked (2026-11-22), and its --delegate,
        --delegate-picked, --delegate-note, --delegate-file or --delegate-text (2026-11-23) -
        Explorer's or the Services menu's until the next start takes it out, an editor's of before:
        nothing handed over, nothing opened."""
        from personalized_agent import __main__ as entry
        self.assertFalse(hasattr(entry, "_open_solo"))
        with mock.patch("personalized_agent.platform_layer.app_window.open_page") as opened, \
                mock.patch("sys.stderr", new_callable=io.StringIO) as said:
            for flags in (["--learn", "C:/x"], ["--learn-note", "abc123"],
                          ["--learn-picked", "-"], ["--delegate", "C:/x"],
                          ["--delegate-picked", "-"], ["--delegate-note", "abc123"],
                          ["--delegate-file", "C:/x.py", "--at-lines", "1", "2"],
                          ["--delegate-text", "-"]):
                self.assertEqual(entry.main(flags), 0, flags)
        opened.assert_not_called()
        self.assertEqual(said.getvalue().count("gone"), 8)
        self.assertIn("chat", said.getvalue())

    def test_no_box_is_opened_for_the_host_any_more(self) -> None:
        agent = TemporaryAgent()
        try:
            from personalized_agent.api.routes import build_routes
            routes = build_routes(agent.app)
            for gone in (("POST", "/api/open_box"), ("POST", "/api/work/drafts/inbox"),
                         ("GET", "/api/editor_menus"), ("POST", "/api/editor_menus/install"),
                         ("POST", "/api/editor_menus/remove")):
                self.assertNotIn(gone, routes)
        finally:
            agent.cleanup()

    def test_a_message_too_large_is_refused(self) -> None:
        inbound = io.BytesIO(struct.pack("=I", native_host.MOST_BYTES + 1))
        outbound = io.BytesIO()
        self.assertEqual(native_host.serve(Path("."), inbound, outbound), 1)
        self.assertFalse(_answers(outbound.getvalue())[0]["ok"])

    def test_the_browser_starts_it_with_its_own_arguments(self) -> None:
        from personalized_agent import __main__ as entry
        with mock.patch.object(entry, "_native_host", return_value=0) as host:
            self.assertEqual(entry.main(["--root", "R", "--native-host",
                                         "chrome-extension://abc/"]), 0)
        self.assertEqual(host.call_args[0][0], ["--root", "R"])
        self.assertEqual(entry._root_of(["--root", "R"]), Path("R"))


class _Registry:
    def __init__(self) -> None:
        self.keys = {}

    def set(self, key, value):
        self.keys[key] = value

    def get(self, key):
        return self.keys.get(key)

    def delete(self, key):
        self.keys.pop(key, None)


class ExtensionTests(unittest.TestCase):

    def setUp(self) -> None:
        self._data = tempfile.TemporaryDirectory()
        self.data = Path(self._data.name)
        # Never this computer's own browsers.
        homes = mock.patch.object(extension, "_browser_homes", return_value=[])
        self.homes = homes.start()
        self.addCleanup(homes.stop)

    def tearDown(self) -> None:
        self._data.cleanup()

    def _heard(self, *names: str) -> None:
        extension.folder(self.data).mkdir(parents=True, exist_ok=True)
        (extension.folder(self.data) / "store_seen.json").write_text(
            json.dumps({name: time.time() for name in names}), encoding="utf-8")

    def test_removed_from_its_browser_it_is_not_installed(self) -> None:
        """A removed extension says nothing: its folder is looked for."""
        self._heard("Google Chrome", "Firefox")
        browser = self.data / "browser"
        self.homes.return_value = [browser]
        store = browser / "Default" / "Extensions" / extension.STORE_IDS[0]
        store.mkdir(parents=True)
        (browser / "p" / "extensions").mkdir(parents=True)
        (browser / "p" / "extensions" / f"{extension.FIREFOX_ID}.xpi").write_text("x")
        rows = {one["key"]: one for one in extension.browsers(self.data)}
        self.assertEqual(rows["chrome"]["state"], "installed")
        self.assertEqual(rows["firefox"]["state"], "installed")
        store.rmdir()
        (browser / "p" / "extensions" / f"{extension.FIREFOX_ID}.xpi").unlink()
        rows = {one["key"]: one for one in extension.browsers(self.data)}
        self.assertEqual(rows["chrome"]["state"], "absent")
        self.assertEqual(rows["firefox"]["state"], "absent")

    def test_no_folders_to_look_in_and_its_word_stands(self) -> None:
        self._heard("Google Chrome")
        rows = {one["key"]: one for one in extension.browsers(self.data)}
        self.assertEqual(rows["chrome"]["state"], "installed")

    def test_its_id_is_fixed_by_its_key(self) -> None:
        self.assertEqual(extension.CHROMIUM_ID, "ppndbddcegnoelabjaacahmkcnmodddp")

    @unittest.skipUnless(HAS_SOURCE, "the extension's sources are in the private repository alone")
    def test_its_folders_one_for_chromium_one_for_firefox(self) -> None:
        from PIL import Image
        folders = extension.prepare(self.data, "0.2.16", Image.new("RGBA", (128, 128)))
        chromium = json.loads((Path(folders["chromium"]) / "manifest.json").read_text("utf-8"))
        firefox = json.loads((Path(folders["firefox"]) / "manifest.json").read_text("utf-8"))
        self.assertEqual(chromium["background"], {"service_worker": "background.js"})
        self.assertEqual(chromium["key"], extension.KEY)
        self.assertEqual(firefox["background"], {"scripts": ["background.js"]})
        self.assertEqual(firefox["browser_specific_settings"]["gecko"]["id"],
                         extension.FIREFOX_ID)
        # Its own version, not the agent's (the user, 2026-11-02).
        self.assertEqual(chromium["version"], extension.EXTENSION_VERSION)
        self.assertRegex(extension.EXTENSION_VERSION, r"^\d+\.\d+\.\d+$")
        self.assertIn("nativeMessaging", chromium["permissions"])
        # NO DELEGATE WORK ON ITS RIGHT-CLICK MENU (0.0.8; the user, 2026-11-23): nor the permissions only
        # its menu and its reading of the page right-clicked asked for.
        self.assertGreaterEqual(tuple(int(one) for one in extension.EXTENSION_VERSION.split(".")), (0, 0, 9))
        for one in (chromium, firefox):
            self.assertEqual(one["permissions"], ["nativeMessaging", "storage", "alarms"])
            self.assertNotIn("externally_connectable", one)
        # A script in every page: since 0.0.9 every site read and kept (capture.js; the user, 2026-11-23: "Scope:
        # every") - its host access said, and its icon's popup.
        for one in (chromium, firefox):
            self.assertEqual(one["content_scripts"][0]["js"], ["capture.js", "fill.js", "edit.js", "side.js"],
                             "and the filler (0.0.4), and the side panel's state (0.0.7)")
            self.assertEqual(one["host_permissions"], ["<all_urls>"])
            self.assertEqual(one["action"]["default_popup"], "popup.html")
            # 0.0.7: a page's full screen beside the pinned side panel - in the page's own world, from its start.
            self.assertEqual(one["content_scripts"][1], {"matches": ["http://*/*", "https://*/*"],
                                                         "js": ["fullscreen.js"], "run_at": "document_start",
                                                         "world": "MAIN"})
            self.assertNotIn("<all_urls>", one["content_scripts"][0]["matches"])
        for flavor in folders.values():
            for name in ("background.js", "capture.js", "fill.js", "icons/128.png", "side.js", "fullscreen.js",
                         "popup.html", "popup.js", "_locales/en/messages.json", "_locales/zh_CN/messages.json"):
                self.assertTrue((Path(flavor) / name).exists(), name)
            for name in ("help.html", "help.js", "opening.html", "opening.js", "visible.js"):
                self.assertFalse((Path(flavor) / name).exists(), name)
        words = json.loads((Path(folders["chromium"]) / "_locales/zh_CN/messages.json")
                           .read_text("utf-8"))
        self.assertNotIn("delegate", words)
        self.assertNotIn("右键", words["description"]["message"])
        self.assertEqual(set(extension.WORDS), {"en", "zh"})
        for flavor in ("chromium", "firefox"):
            self.assertEqual(extension.manifest(flavor)["incognito"], "not_allowed")
        for words in extension.WORDS.values():
            self.assertEqual(set(words), set(extension.WORDS["en"]))

    @unittest.skipUnless(HAS_SOURCE, "the extension's sources are in the private repository alone")
    def test_the_stores_packages(self) -> None:
        """The user, 2026-11-02: "在chrome和firefox上都release 这个extension"."""
        import zipfile
        from unittest import mock
        from PIL import Image
        made = extension.package(self.data / "out", "0.2.20", Image.new("RGBA", (128, 128)))
        with zipfile.ZipFile(made["chromium"]) as box:
            chromium = json.loads(box.read("manifest.json"))
            names = set(box.namelist())
        self.assertNotIn("key", chromium, "a store takes no key: it gives its own id")
        self.assertIn("background.js", names)
        self.assertIn("icons/128.png", names)
        with zipfile.ZipFile(made["firefox"]) as box:
            firefox = json.loads(box.read("manifest.json"))
        gecko = firefox["browser_specific_settings"]["gecko"]
        self.assertEqual(gecko["id"], extension.FIREFOX_ID)
        self.assertEqual(gecko["data_collection_permissions"], {"required": ["none"]},
                         "nothing collected: what it reads goes to the agent here")
        self.assertFalse((self.data / "out" / "staging").exists(), "no copy left behind")
        # The store's own id answered by the host, beside the unpacked one's.
        with mock.patch.object(extension, "STORE_IDS", ("a" * 32,)):
            host = extension.host_manifest("chromium", Path("launch.cmd"))
        self.assertEqual(host["allowed_origins"],
                         [f"chrome-extension://{extension.CHROMIUM_ID}/",
                          f"chrome-extension://{'a' * 32}/"])

    @unittest.skipUnless(HAS_SOURCE, "the extension's sources are in the private repository alone")
    def test_no_delegate_work_on_its_right_click_menu(self) -> None:
        """The user, 2026-11-23: "现在没有delegate work 这个按钮了，extension里这部分也要删除" - no menu,
        no box at the click, no page read at it; the page's own helpers kept."""
        code = (extension.source() / "background.js").read_text(encoding="utf-8")
        for gone in ("contextMenus", "readThePage", "pageWords", "delegateClicked", "opening.html",
                     "help.html", "notConnected", '"delegate"', "onMessageExternal", "scripting"):
            self.assertNotIn(gone, code, gone)
        for kept in ('"capture"', '"fill-ask"', '"fill-done"', '"side-docked"', '"side-fullscreen"',
                     '"side-fit"', "function onLine(", "function sayHere()"):
            self.assertIn(kept, code, kept)
        page = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("FROM_EXTENSION", page)
        self.assertNotIn("delegate_inbox", page.replace("?delegate_inbox", ""))

    def test_windows_the_users_part_of_the_registry_named_and_taken_out(self) -> None:
        registry = _Registry()
        said = extension.install(self.data, ["C:/A/agent.exe", "--root", "C:/A 1"], "0.2.16",
                                 platform="win32", registry=registry)
        self.assertIn("Google Chrome", said["connected"])
        self.assertIn("Firefox", said["connected"])
        key = r"Software\Google\Chrome\NativeMessagingHosts" + "\\" + extension.HOST
        host = json.loads(Path(registry.keys[key]).read_text("utf-8"))
        self.assertEqual(host["allowed_origins"],
                         [f"chrome-extension://{one}/"
                          for one in (extension.CHROMIUM_ID, *extension.STORE_IDS)])
        launcher = Path(host["path"]).read_text("utf-8")
        self.assertIn('"C:/A 1" --native-host %*', launcher)
        firefox = json.loads(Path(registry.keys[r"Software\Mozilla\NativeMessagingHosts"
                                                + "\\" + extension.HOST]).read_text("utf-8"))
        self.assertEqual(firefox["allowed_extensions"], [extension.FIREFOX_ID])
        extension.remove(self.data, platform="win32", registry=registry)
        self.assertEqual(registry.keys, {})
        self.assertFalse(extension.folder(self.data).exists())

    def test_mac_and_linux_only_the_browsers_on_this_computer(self) -> None:
        with tempfile.TemporaryDirectory() as home_dir:
            home = Path(home_dir)
            (home / ".config/google-chrome").mkdir(parents=True)
            (home / ".mozilla").mkdir()
            known = extension.register(self.data, ["/opt/agent"], "linux", home)
            self.assertEqual(known, ["Google Chrome", "Firefox"])
            self.assertTrue((home / ".mozilla/native-messaging-hosts"
                             / f"{extension.HOST}.json").exists())
            launcher = (extension.folder(self.data) / "host" / "native_host.sh").read_text()
            self.assertIn("exec /opt/agent --native-host \"$@\"", launcher)
            self.assertEqual(extension.connected(self.data, "linux", home), known)
            extension.remove(self.data, "linux", home)
            self.assertEqual(extension.connected(self.data, "linux", home), [])
            # EDGE ON A MAC (the user, 2026-11-29: "edge都要弄（注意要适配mac和windows)"): made known
            # where its folder is, in its own NativeMessagingHosts; taken out by remove.
            edge = home / "Library/Application Support/Microsoft Edge"
            edge.mkdir(parents=True)
            (home / "Library/Application Support/Mozilla").mkdir(parents=True)
            self.assertEqual(extension.register(self.data, ["/a"], "darwin", home), ["Microsoft Edge", "Firefox"])
            made = edge / "NativeMessagingHosts" / f"{extension.HOST}.json"
            self.assertIn(f"chrome-extension://{extension.STORE_IDS[0]}/",
                          json.loads(made.read_text("utf-8"))["allowed_origins"])
            firefox = home / "Library/Application Support/Mozilla/NativeMessagingHosts" / f"{extension.HOST}.json"
            self.assertEqual(json.loads(firefox.read_text("utf-8"))["allowed_extensions"], [extension.FIREFOX_ID])
            self.assertEqual(extension.connected(self.data, "darwin", home), ["Microsoft Edge", "Firefox"])
            extension.remove(self.data, "darwin", home)
            self.assertFalse(made.exists())
            self.assertFalse(firefox.exists())

    def test_installed_from_the_stores_edge_too(self) -> None:
        """The user, 2026-11-02: "install调用的是注册好的链接，而不是本地链接"; Edge back, 2026-11-29: "firefox 和
        chrome, edge都要弄" - on Windows its key in the user's part of the registry, Chrome's store until its own."""
        self.assertEqual(extension.STORES["chrome"],
                         "https://chromewebstore.google.com/detail/enpfojdmdfpejfckaakkplgebchdcjpa")
        self.assertIn(extension.FIREFOX_ID, extension.STORES["firefox"])
        self.assertEqual(extension.STORES["edge"], extension.EDGE_STORE or extension.STORES["chrome"])
        for places in (extension.WINDOWS_KEYS, extension.MAC_FOLDERS, extension.LINUX_FOLDERS):
            self.assertIn("Microsoft Edge", [one[0] for one in places])
        registry = _Registry()
        said = extension.install(self.data, ["C:/A/agent.exe"], "0.4.1", platform="win32", registry=registry)
        self.assertIn("Microsoft Edge", said["connected"])
        key = r"Software\Microsoft\Edge\NativeMessagingHosts" + "\\" + extension.HOST
        self.assertEqual(json.loads(Path(registry.keys[key]).read_text("utf-8"))["allowed_origins"][0],
                         f"chrome-extension://{extension.CHROMIUM_ID}/")
        extension.remove(self.data, platform="win32", registry=registry)
        self.assertEqual(registry.keys, {}, "Edge's key taken out with the rest")

    def test_edges_own_row_by_its_own_word(self) -> None:
        from personalized_agent.agent.core import extension_offer
        from unittest import mock
        with mock.patch.object(extension, "_on_disk", return_value=None):
            extension.mark_seen(self.data, "Microsoft Edge")
            rows = {one["key"]: one for one in extension.browsers(self.data)}
        self.assertEqual(rows["edge"]["state"], "installed")
        self.assertEqual(rows["chrome"]["state"], "absent", "Edge's word is not Chrome's")
        self.assertEqual(extension_offer.in_front(lambda: {"application": "msedge.exe"}), "edge")
        self.assertEqual(extension_offer.in_front(lambda: {"application": "Microsoft Edge"}), "edge")
        self.assertEqual(extension_offer.in_front(lambda: {"application": "Google Chrome"}), "chrome")

    def test_two_rows_installed_by_the_extensions_own_word(self) -> None:
        """The user, 2026-11-02: "直接就应该列出2个版本(chrome, firefox), 然后检查
        状态是否安装 ... refresh 按钮，安装了之后能再detect"."""
        import time
        rows = {one["key"]: one for one in extension.browsers(self.data)}
        self.assertEqual(list(rows), ["chrome", "edge", "firefox"])
        self.assertFalse(rows["chrome"]["installed"])
        self.assertEqual(rows["firefox"]["store"], extension.STORES["firefox"])
        extension.mark_seen(self.data, "Brave")            # Chrome's store serves Brave too
        rows = {one["key"]: one for one in extension.browsers(self.data)}
        self.assertTrue(rows["chrome"]["installed"])
        self.assertFalse(rows["firefox"]["installed"])
        # Not heard from for long: not taken to be there.
        seen = extension.folder(self.data) / "store_seen.json"
        seen.write_text(json.dumps({"Firefox": time.time() - (extension.SEEN_DAYS + 1) * 86400}),
                        encoding="utf-8")
        rows = {one["key"]: one for one in extension.browsers(self.data)}
        self.assertFalse(rows["firefox"]["installed"])
        self.assertIn("browsers", extension.status(self.data, platform="win32",
                                                   registry=_Registry()))

    def test_only_the_stores_extension_counts_as_installed(self) -> None:
        """The user, 2026-11-02: "应该只check browser public 版本的install, 你现在
        check应该是local也算了"."""
        store = f"chrome-extension://{extension.STORE_IDS[0]}/"
        unpacked = f"chrome-extension://{extension.CHROMIUM_ID}/"
        self.assertTrue(extension.from_store(store))
        self.assertFalse(extension.from_store(unpacked))
        # Its own word, where it gives it (0.0.2), comes first.
        self.assertFalse(extension.from_store(store, "development"))
        self.assertTrue(extension.from_store(extension.FIREFOX_ID, "normal"))
        self.assertFalse(extension.from_store(extension.FIREFOX_ID, "development"))
        # Said by a hand-loaded one: no row counts it - and nothing is kept of it (only the icon
        # beside selected text asked, gone 2026-11-23).
        native_host.answer({"type": "here", "browser": "Google Chrome"}, self.data, caller=unpacked)
        rows = {one["key"]: one for one in extension.browsers(self.data)}
        self.assertEqual(rows["chrome"]["state"], "absent")
        self.assertFalse((extension.folder(self.data) / "seen.json").exists())
        self.assertFalse(hasattr(extension, "seen_processes"))
        native_host.answer({"type": "here", "browser": "Google Chrome"}, self.data, caller=store)
        rows = {one["key"]: one for one in extension.browsers(self.data)}
        self.assertEqual(rows["chrome"]["state"], "installed")

    def test_heard_from_once_and_not_since_paused_or_removed(self) -> None:
        """The user, 2026-11-02: "extension 如果被暂停了，也要提醒用户"."""
        import time
        old = time.time() - (extension.SEEN_DAYS + 3) * 86400
        path = extension.folder(self.data) / "store_seen.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"Firefox": old}), encoding="utf-8")
        rows = {one["key"]: one for one in extension.browsers(self.data)}
        self.assertEqual(rows["firefox"]["state"], "quiet")
        self.assertFalse(rows["firefox"]["installed"])
        self.assertEqual(rows["chrome"]["state"], "absent")
        page = (WEB / "app.js").read_text(encoding="utf-8")
        self.assertIn("if you use this browser, it may be paused (after an update) or removed.", page)
        self.assertIn('data-extension-page="', page)
        self.assertEqual(extension.EXTENSIONS_PAGES["firefox_addons"], "about:addons")

    @unittest.skipUnless(HAS_SOURCE, "the extension's sources are in the private repository alone")
    def test_it_says_how_it_was_installed(self) -> None:
        code = (extension.source() / "background.js").read_text(encoding="utf-8")
        here = code[code.index("function sayHere()"):code.index("const HERE_EVERY_MINUTES")]
        self.assertIn("management.getSelf", here)
        self.assertIn("install: (self && self.installType)", here)
        self.assertNotIn('"management"', json.dumps(extension.manifest("chromium")),
                         "no permission asked for it: an update asking more is paused")
        # Every six hours while the browser runs - "alarms", shown to no one.
        self.assertIn('ext.alarms.create("here", { periodInMinutes: HERE_EVERY_MINUTES })', code)
        self.assertIn("alarms", extension.manifest("chromium")["permissions"])
        self.assertGreaterEqual(tuple(int(one) for one in extension.EXTENSION_VERSION.split(".")),
                                (0, 0, 2))

    def test_the_host_is_told_who_calls(self) -> None:
        from personalized_agent import __main__ as entry
        with mock.patch.object(entry, "_root_of", return_value=None),                 mock.patch("personalized_agent.common.paths.AppPaths.create",
                           return_value=mock.Mock(data_dir=self.data)),                 mock.patch("personalized_agent.common.paths.resolve_root", return_value=self.data),                 mock.patch("personalized_agent.platform_layer.native_host.serve",
                           return_value=0) as served:
            entry._native_host([], [f"chrome-extension://{extension.STORE_IDS[0]}/",
                                    "--parent-window=0"])
        self.assertEqual(served.call_args.kwargs["caller"],
                         f"chrome-extension://{extension.STORE_IDS[0]}/")

    def test_install_for_one_browser_opens_its_store(self) -> None:
        agent = TemporaryAgent()
        try:
            from personalized_agent.api.routes import build_routes
            from test_handed_ways import _Ask
            routes = build_routes(agent.app)
            with mock.patch.object(extension, "Registry", return_value=_Registry()),                     mock.patch.object(extension.Path, "home", return_value=self.data),                     mock.patch.object(extension, "open_store", return_value=True) as opened:
                said = routes[("POST", "/api/extension/install")](_Ask(browser="firefox"))
            opened.assert_called_once_with("firefox")
            self.assertTrue(said["opened"])
            self.assertEqual([one["key"] for one in said["browsers"]], ["chrome", "edge", "firefox"])
        finally:
            agent.cleanup()

    def test_the_chrome_stores_id_is_answered(self) -> None:
        """Given by the store, 2026-11-02."""
        self.assertIn("enpfojdmdfpejfckaakkplgebchdcjpa", extension.STORE_IDS)
        host = extension.host_manifest("chromium", Path("launch.cmd"))
        self.assertIn("chrome-extension://enpfojdmdfpejfckaakkplgebchdcjpa/",
                      host["allowed_origins"])
        # THE FIRST ITEM NOT ANSWERED (the user, 2026-11-30: "不认旧的，如果用旧版的现在视为没安装，要让用户安装新的")
        self.assertNotIn("ikdgdhidoljaomoicjlfdchckaklbcbh", extension.STORE_IDS)
        self.assertNotIn("chrome-extension://ikdgdhidoljaomoicjlfdchckaklbcbh/", host["allowed_origins"])
        self.assertIn("enpfojdmdfpejfckaakkplgebchdcjpa", extension.STORES["chrome"], "installed from the new one")

    def test_kept_current_at_each_start_where_installed_only(self) -> None:
        """A host made known before the store's id did not name it: written
        again at the start, where it is - the registry itself untouched."""
        registry = _Registry()
        command = ["C:/A/agent.exe", "--root", "C:/A 1"]
        # Never installed: nothing at all.
        self.assertEqual(extension.keep_current(self.data, command, "0.2.20",
                                                platform="win32", registry=registry), [])
        self.assertFalse(extension.folder(self.data).exists())
        self.assertEqual(registry.keys, {})
        extension.install(self.data, command, "0.2.16", platform="win32", registry=registry)
        self.assertFalse((extension.folder(self.data) / "chromium").exists(),
                         "the store gives the extension: no folder made here")
        if HAS_SOURCE:
            extension.prepare(self.data, "0.2.16")          # a developer's, loaded by hand
        manifest_file = extension.folder(self.data) / "host" / f"{extension.HOST}.chromium.json"
        old = json.loads(manifest_file.read_text("utf-8"))
        old["allowed_origins"] = [f"chrome-extension://{extension.CHROMIUM_ID}/"]
        manifest_file.write_text(json.dumps(old), encoding="utf-8")       # as before the store
        keys_before = dict(registry.keys)

        class _Watched(_Registry):
            def set(self, key, value):
                raise AssertionError("the registry is not written again")
        watched = _Watched()
        watched.keys = registry.keys
        known = extension.keep_current(self.data, command, "0.2.20", platform="win32",
                                       registry=watched)
        self.assertIn("Google Chrome", known)
        self.assertEqual(registry.keys, keys_before)
        now = json.loads(manifest_file.read_text("utf-8"))
        self.assertIn("chrome-extension://enpfojdmdfpejfckaakkplgebchdcjpa/", now["allowed_origins"])
        if not HAS_SOURCE:
            return
        chromium = json.loads((extension.folder(self.data) / "chromium" / "manifest.json")
                              .read_text("utf-8"))
        self.assertEqual(chromium["version"], extension.EXTENSION_VERSION,
                         "its folders made again - its own version, whatever the agent's")

    def test_kept_current_elsewhere_only_in_the_folders_it_is_in(self) -> None:
        home = self.data / "home"
        (home / ".config/google-chrome").mkdir(parents=True)
        (home / ".config/chromium").mkdir(parents=True)
        command = ["/opt/agent/agent"]
        extension.install(self.data, command, "0.2.16", platform="linux", home=home)
        chromium_host = home / ".config/chromium/NativeMessagingHosts" / f"{extension.HOST}.json"
        chromium_host.unlink()                       # taken out by the user
        extension.keep_current(self.data, command, "0.2.20", platform="linux", home=home)
        self.assertFalse(chromium_host.exists(), "not put back where it is not")
        chrome = json.loads((home / ".config/google-chrome/NativeMessagingHosts"
                             / f"{extension.HOST}.json").read_text("utf-8"))
        self.assertIn("chrome-extension://enpfojdmdfpejfckaakkplgebchdcjpa/",
                      chrome["allowed_origins"])

    def test_settings_install_on_the_users_word(self) -> None:
        agent = TemporaryAgent()
        try:
            from personalized_agent.api.routes import build_routes
            routes = build_routes(agent.app)
            from test_handed_ways import _Ask
            registry = _Registry()
            if sys.platform == "darwin":
                # A Mac connects the browsers whose folder there is.
                (self.data / "Library/Application Support/Google/Chrome").mkdir(parents=True)
            with mock.patch.object(extension, "Registry", return_value=registry), \
                    mock.patch.object(extension.Path, "home", return_value=self.data):
                self.assertFalse(routes[("GET", "/api/extension")](_Ask())["prepared"])
                said = routes[("POST", "/api/extension/install")](_Ask())
                self.assertTrue(said["prepared"])
                self.assertTrue(said["connected"])
                self.assertFalse(said["folders"], "nothing made here: the stores give it")
                with mock.patch.object(extension, "_browser_program", return_value=None), \
                        mock.patch("webbrowser.open", return_value=True) as opened:
                    routes[("POST", "/api/extension/open")](_Ask(what="store", browser="firefox"))
                    routes[("POST", "/api/extension/open")](_Ask(what="store", browser="chrome"))
                self.assertEqual([one.args[0] for one in opened.call_args_list],
                                 [extension.STORES["firefox"], extension.STORES["chrome"]])
                routes[("POST", "/api/extension/remove")](_Ask())
            self.assertEqual(registry.keys, {})
        finally:
            agent.cleanup()


class OldMenusTakenOutTests(unittest.TestCase):
    """WHAT AN EARLIER VERSION PUT ON THE COMPUTER FOR DELEGATE WORK, TAKEN OUT ONCE (the user, 2026-11-23:
    "Remove them all"): Explorer's verbs, the Services workflows, the file managers' entries, the
    editors' - each only if it is ours, and nothing of anyone else's. A home and a registry of the
    tests' own."""

    def setUp(self) -> None:
        self._home = tempfile.TemporaryDirectory()
        self.home = Path(self._home.name)
        self.data = self.home / "data"
        self.data.mkdir()
        self.app_data = self.home / "AppData"
        self.patch = mock.patch.dict("os.environ", {"APPDATA": str(self.app_data),
                                                    "XDG_CONFIG_HOME": "", "XDG_DATA_HOME": ""})
        self.patch.start()

    def tearDown(self) -> None:
        self.patch.stop()
        self._home.cleanup()

    def test_explorer_its_verbs_taken_out_of_the_users_registry(self) -> None:
        from personalized_agent.platform_layer import delegate_menus_gone as gone
        there = {key: "x" for key in gone.explorer_keys()}
        there[r"Software\Classes\*\shell\SomeoneElse"] = "theirs"
        deleted = []

        def delete(key):
            deleted.append(key)
            return there.pop(key, None) is not None
        nothing = lambda name: None  # noqa: E731
        said = gone.clean(self.data, "win32", self.home, nothing, delete_key=delete)
        self.assertEqual(said, ["Explorer"])
        self.assertEqual(there, {r"Software\Classes\*\shell\SomeoneElse": "theirs"})
        self.assertTrue(all(key.startswith("Software\\Classes\\") for key in deleted))
        self.assertTrue(all("PersonalizedAgent." in key for key in deleted))
        self.assertLess(deleted.index(r"Software\Classes\Directory\shell\PersonalizedAgent.Delegate\command"),
                        deleted.index(r"Software\Classes\Directory\shell\PersonalizedAgent.Delegate"),
                        "the deepest first")

    def test_mac_services_and_the_editors_taken_out_theirs_kept(self) -> None:
        from personalized_agent.platform_layer import delegate_menus_gone as gone
        services = self.home / "Library" / "Services"
        for name in (gone.TEXT_WORKFLOW, gone.FILES_WORKFLOW, "Someone else's.workflow"):
            (services / name / "Contents").mkdir(parents=True)
        (self.home / ".cursor" / "extensions" / (gone.VSCODE_ID + "-0.4.0")).mkdir(parents=True)
        (self.home / ".vscode" / "extensions" / "someone.else-1.0.0").mkdir(parents=True)
        support = self.home / "Library" / "Application Support"
        package = support / "Sublime Text" / "Packages" / gone.SUBLIME_PACKAGE
        package.mkdir(parents=True)
        tools = support / "JetBrains" / "PyCharm2025.2" / "tools"
        tools.mkdir(parents=True)
        (tools / gone.JETBRAINS_TOOLS).write_text("<toolSet/>", encoding="utf-8")
        (tools / "Theirs.xml").write_text("<toolSet/>", encoding="utf-8")
        ran = []
        which = lambda name: f"/bin/{name}" if name in ("cursor", "code") else None  # noqa: E731
        said = gone.clean(self.data, "darwin", self.home, which,
                          run=lambda argv, **_how: ran.append(argv))
        self.assertEqual(said, ["Services", "Cursor", "Sublime Text", "PyCharm2025.2"])
        self.assertEqual(ran, [["/bin/cursor", "--uninstall-extension", gone.VSCODE_ID]],
                         "only the editor it is in asked - VS Code has none of ours")
        self.assertEqual([one.name for one in services.iterdir()], ["Someone else's.workflow"])
        self.assertFalse(package.exists())
        self.assertEqual([one.name for one in tools.iterdir()], ["Theirs.xml"])

    def test_linux_each_file_manager_ours_alone(self) -> None:
        from personalized_agent.platform_layer import delegate_menus_gone as gone
        thunar = self.home / ".config" / "Thunar" / "uca.xml"
        thunar.parent.mkdir(parents=True)
        thunar.write_text("<?xml version='1.0'?><actions><action><unique-id>theirs</unique-id></action>"
                          f"<action><unique-id>{gone.THUNAR_ID}</unique-id></action></actions>",
                          encoding="utf-8")
        scripts = self.home / ".local" / "share" / "nautilus" / "scripts"
        scripts.mkdir(parents=True)
        (scripts / "Delegate work").write_text(f"#!/bin/sh\n# {gone.NAME}\nexec x\n", encoding="utf-8")
        (scripts / "Their script").write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
        dolphin = self.home / ".local/share/kio/servicemenus" / f"{gone.NAME}.desktop"
        dolphin.parent.mkdir(parents=True)
        dolphin.write_text("[Desktop Entry]\n", encoding="utf-8")
        which = lambda name: "/usr/bin/dolphin" if name == "dolphin" else None  # noqa: E731
        self.assertEqual(gone.clean(self.data, "linux", self.home, which), ["file managers"])
        uca = thunar.read_text("utf-8")
        self.assertIn("theirs", uca)
        self.assertNotIn(gone.THUNAR_ID, uca)
        self.assertEqual([one.name for one in scripts.iterdir()], ["Their script"])
        self.assertFalse(dolphin.exists())

    def test_once_at_the_start_and_its_leftovers_gone(self) -> None:
        from personalized_agent.platform_layer import delegate_menus_gone as gone
        (self.data / "editor_menus").mkdir()
        (self.data / "editor_menus" / "personal-agent-delegate-0.4.0.vsix").write_text("x")
        (self.data / "delegate.ico").write_text("x")
        (self.data / "delegate_inbox").mkdir()
        nothing = lambda name: None  # noqa: E731
        self.assertEqual(gone.clean_once(self.data, platform="linux", home=self.home, which=nothing), [])
        for name in gone.LEFTOVERS:
            self.assertFalse((self.data / name).exists(), name)
        self.assertTrue((self.data / gone.DONE_FILE).exists())
        with mock.patch.object(gone, "clean") as again:
            self.assertIsNone(gone.clean_once(self.data))
        again.assert_not_called()

    def test_the_start_and_the_uninstaller_take_them_out_and_put_nothing_in(self) -> None:
        from personalized_agent import __main__ as entry
        main = (Path(entry.__file__)).read_text("utf-8")
        follow = main[main.index("def _follow_autostart("):main.index("def _set_autostart(")]
        self.assertIn("clean_once(application.data_dir)", follow)
        self.assertIn("threading.Thread(", follow, "off the start's thread: an editor's uninstall takes seconds")
        self.assertNotIn("follow_explorer_menu", main)
        self.assertNotIn("follow_system_menus", main)
        with mock.patch("personalized_agent.platform_layer.delegate_menus_gone.clean") as cleaned, \
                mock.patch.object(extension, "remove") as removed, \
                mock.patch("personalized_agent.common.paths.resolve_root", return_value=self.data):
            self.assertEqual(entry.main(["--explorer-menu", "on"]), 0)
            cleaned.assert_not_called()
            self.assertEqual(entry.main(["--explorer-menu", "off"]), 0)
        cleaned.assert_called_once()
        removed.assert_called_once()

    def test_nothing_is_handed_to_the_learning_any_more(self) -> None:
        """The user, 2026-11-22: "agent不再从user的work directory学习（包括add to collections这个右键框也
        取消）" - no route takes what was picked or chosen for the learning."""
        agent = TemporaryAgent()
        try:
            from personalized_agent.api.routes import build_routes
            routes = build_routes(agent.app)
            for gone in (("POST", "/api/learning/inbox"), ("POST", "/api/learning/choose-file"),
                         ("GET", "/api/learning/draft")):
                self.assertNotIn(gone, routes)
            self.assertFalse(hasattr(agent.app.learning, "planner"))
        finally:
            agent.cleanup()


class WorkAssignedTests(unittest.TestCase):
    """The user, 2026-11-02: on the Overview, left of To do, the work delegated
    not from a to-do - each with where it stands."""

    def test_delegated_work_listed_a_to_dos_and_a_kept_draft_not(self) -> None:
        from personalized_agent.agent.work import delegate
        agent = TemporaryAgent()
        try:
            drafts = agent.app.drafts
            made = {}
            for name, source, status, options in (
                    ("picked", "picked", delegate.STARTED, {}),
                    ("starting", "explorer", delegate.STARTING, {}),
                    ("todo", "todo", delegate.STARTED, {"todo": "t1"}),
                    ("kept", "delegate", delegate.READY, {}),
                    ("removed", "selection", delegate.STARTED, {"removed": True})):
                one = drafts.create(text=SELECTED["text"], window=_old_right_click_window(),
                                    source="picked") \
                    if source == "picked" else drafts.create(text=f"Do {name}", source=source,
                                                            collect=False)
                drafts._set(one["id"], status=status, options=options,
                            plan={"title": f"Plan {name}"} if name != "picked" else {})
                made[name] = one["id"]
            listed = drafts.assigned()
            # A to-do's work too (the user, 2026-11-08: "Work assigned, all of it").
            self.assertEqual({one["id"] for one in listed},
                             {made["picked"], made["starting"], made["todo"]})
            mine = next(one for one in listed if one["id"] == made["picked"])
            self.assertEqual(mine["text"], "Plant the tomatoes by May 10.")
            self.assertEqual(mine["detail"], "Google Chrome - Garden club - spring plans")
            self.assertEqual(mine["work"]["versions"][0]["draft"], made["picked"])
            starting = next(one for one in listed if one["id"] == made["starting"])
            # Its start cut off (nothing starting it here): its plan, to start again.
            self.assertEqual((starting["text"], starting["work"]["versions"][0]["state"]),
                             ("Plan starting", "drafting"))
        finally:
            agent.cleanup()

    def test_what_came_of_a_projects_steps_and_of_its_whole(self) -> None:
        """The user, 2026-11-08: a step of a project, or the whole of it, handed over - what came
        of it opened where it was handed over."""
        from personalized_agent.agent.work import delegate
        agent = TemporaryAgent()
        try:
            drafts = agent.app.drafts
            step = drafts.create(text="Harbour survey: count the boats", source="project",
                                 options={"project": "p-harbour", "step": "3"}, collect=False)
            whole = drafts.create(text="Harbour survey: every step left", source="project",
                                  options={"project": "p-harbour", "whole": True}, collect=False)
            gone = drafts.create(text="Harbour survey: a cancelled one", source="project",
                                 options={"project": "p-harbour", "step": "3"}, collect=False)
            drafts._set(gone["id"], status=delegate.CANCELLED)
            came = drafts.of_projects()["p-harbour"]
            self.assertEqual([one["draft"] for one in came["steps"]["3"]], [step["id"]])
            self.assertEqual([one["draft"] for one in came["whole"]], [whole["id"]])
            self.assertEqual(came["steps"]["3"][0]["state"], "drafting")
            # A try removed (from Work assigned, say) goes from there too: the one before it is
            # the latest; none left, nothing (the user, 2026-11-08).
            later = drafts.create(text="Harbour survey: count the boats again", source="project",
                                  options={"project": "p-harbour", "step": "3"}, collect=False)
            self.assertEqual([one["draft"] for one in drafts.of_projects()["p-harbour"]["steps"]["3"]],
                             [step["id"], later["id"]])
            drafts._set(later["id"], options=dict(later["options"], removed=True))
            self.assertEqual([one["draft"] for one in drafts.of_projects()["p-harbour"]["steps"]["3"]],
                             [step["id"]], "the latest removed: the one before is the latest")
            drafts._set(whole["id"], options=dict(whole["options"], removed=True))
            self.assertEqual(drafts.of_projects()["p-harbour"]["whole"], [], "none left: nothing")
        finally:
            agent.cleanup()

    def test_a_start_that_failed_is_listed_and_told_never_silent(self) -> None:
        """The box closes at Start (the user, 2026-11-02): a start that fails
        after is listed - "did not start" - and notified."""
        from personalized_agent.agent.work import delegate
        agent = TemporaryAgent()
        try:
            drafts = agent.app.drafts
            one = drafts.create(text="Tidy the seed list", source="selection", collect=False)
            drafts._set(one["id"], status=delegate.READY, plan={"title": "Tidy the seeds"})
            self.assertEqual(drafts.assigned(), [], "a draft kept, before it is started")
            with mock.patch.object(agent.app.notifications, "notify") as told:
                drafts._did_not_start(one["id"], "the folder is in use")
            listed = drafts.assigned()
            version = listed[0]["work"]["versions"][0]
            self.assertEqual((listed[0]["id"], version["state"], version["failed"]),
                             (one["id"], "drafting", "the folder is in use"))
            self.assertEqual(told.call_args[0][0], "Delegated work did not start")
            self.assertIn("Tidy the seeds", told.call_args[0][1])
            drafts._started_after_all(one["id"])
            self.assertNotIn("start_failed", drafts.get(one["id"])["options"])
        finally:
            agent.cleanup()

    @unittest.skip("v4-light (the user, 2026-11-25): no grouping, no Overview, embeddings off - kept for the way back to v0.4.1")
    def test_left_of_to_do_on_the_overview(self) -> None:
        html = (Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
                / "index.html").read_text("utf-8")
        self.assertLess(html.index('id="ov-assigned"'), html.index('id="ov-todo"'))

    def test_a_file_handed_over_is_listed_once_as_a_file(self) -> None:
        """On the lab's Mac, 2026-11-02: a file from Finder's Quick Actions
        was listed in the box as a folder and as a file."""
        js = (WEB / "app.js").read_text("utf-8")
        compose = js[js.index("function delegateCompose"):]
        compose = compose[:compose.index("\n}\n")]
        self.assertIn("(draft.folders || []).filter((one) => !files.includes(one))", compose)

    def test_on_a_mac_the_room_for_windows_leaves_the_dock_out(self) -> None:
        """On the lab's Mac, 2026-11-02: what the agent opens stands above the Dock (the avatar's own menu, that
        opened up above it, went with the avatar)."""
        from personalized_agent.ui import window_parts
        source = Path(window_parts.__file__).read_text("utf-8")
        self.assertIn("visibleFrame()", source, "a Mac's Dock and menu bar left out")

    def test_an_answer_it_handed_over_opens_from_here(self) -> None:
        """The user, 2026-11-02: an answer could not be opened from Work
        assigned - it said "See it in Work"."""
        js = (WEB / "app.js").read_text("utf-8")
        made = js[js.index("function ovTodoMade"):js.index("function ovTodoTracked")]
        self.assertIn('item.kind === "answer" ? "Open the answer"', made)
        self.assertNotIn('shown: item.kind === "text" || item.kind === "answer"', made)

    def test_delegated_from_another_window_listed_here_too(self) -> None:
        """The user, 2026-11-02: work delegated from the browser's box (a
        window of its own) was not under Work assigned - the agent's window
        had read the list when it opened, and was never told."""
        js = (WEB / "app.js").read_text("utf-8")
        solo = js[js.index("if (DELEGATE_SOLO) {\n        // CLOSED AT ONCE"):]
        self.assertLess(solo.index("ovSayAssigned();"), solo.index("return;"),
                        "the box says it started a work")
        self.assertIn("new BroadcastChannel(OV_WORK_CHANNEL).onmessage", js)
        self.assertIn('if (!document.hidden) ovListsAgain();', js)
        self.assertNotIn('window.addEventListener("focus", ovListsAgain', js,
                         "the lists not asked at each focus")
        # A work going that neither list knows: the lists asked again, once.
        watch = js[js.index("async function watchWorkGoing"):js.index("setTimeout(watchWorkGoing, 1000)")]
        self.assertIn("ovTodos.concat(ovAssigned)", watch)
        self.assertIn("!ovUnitsAskedFor.has(unit)", watch)
        self.assertIn("if (unknown.length", watch)


class TheWordsOnThePageTests(unittest.TestCase):

    def test_the_box_says_what_was_right_clicked(self) -> None:
        page = (Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
                / "app.js").read_text("utf-8")
        self.assertIn("You right-clicked", page)
        self.assertIn("if (where.picked)", page)
        html = (Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"
                / "index.html").read_text("utf-8")
        at = html.index('id="updates-card"')
        self.assertLess(at, html.index('id="extension-card"'), "under Updates")


if __name__ == "__main__":
    unittest.main()
