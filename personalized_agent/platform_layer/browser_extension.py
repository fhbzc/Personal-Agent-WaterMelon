"""THE AGENT'S BROWSER EXTENSION (the user, 2026-11-01: "build一个extension, 里面
之后可能会bundle很多功能; settings里有install extension的位置 (general里,
update下面), 点击之后跳转install界面").

One extension, for Chrome (and Brave, Vivaldi, Chromium), Edge and Firefox, on
Windows, macOS and Linux (Edge left out 2026-11-02, back 2026-11-29: "firefox 和chrome,
edge都要弄（注意要适配mac和windows)"). It helps with the
pages themselves: what is read and written on every site kept for the agent
(capture.js), a form read and filled from the chat (fill.js), a page's full
screen beside the pinned side panel and its zoom fitted to it (fullscreen.js,
side.js).

EVERY SITE READ, AT ONCE TO THE AGENT (0.0.9; the user, 2026-11-23: "浏览器extension做
更aggresively的content retrieval，比如你那些gmail的信息，gpt.com/claude.com的信息都得保留";
"extension会实时把信息传给app"): a mail thread whole, a conversation with an AI both
sides, a page's main text - pushed down one native-messaging line as it is read,
kept by the agent on this computer (heartbeat/activity/web_records.py). Never a
private window, private mode, a private address, a site asking for private mode,
a bank, payment or brokerage site; never a password, card or id number, never a
box's words. The icon marks a page read.

NO "DELEGATE WORK" ON ITS RIGHT-CLICK MENU ANY MORE (0.0.8; the user,
2026-11-23: "现在没有delegate work 这个按钮了，extension里这部分也要删除。全部在chat
里说就行"): work is started by saying it in the chat.

It reaches the agent by the browser's NATIVE MESSAGING: the browser starts
this program (`--native-host`, platform_layer/native_host.py) and hands it
the extension's messages on its standard input - no network, no port, and only
this extension may (the host names its ids: the unpacked one's, fixed by
KEY, and each store's, STORE_IDS; Firefox's FIREFOX_ID).

FROM THE STORES (the user, 2026-11-02: "install调用的是注册好的链接，而不是本地
链接 ... 用户不需要看extension的源代码"): the users get it from the Chrome Web
Store and Firefox Add-ons (STORES). Its sources, resources/browser_extension,
are in the private repository alone - the public one has none - and made
into the stores' packages there (`package`, scripts/package_extension.py,
its own version EXTENSION_VERSION).

Installed from Settings > General, on the user's word (`install`): THE HOST
made known to each browser - a manifest naming the launcher and the
extension, in the browser's own place for it: on Windows the user's part of
the registry (HKCU), elsewhere the browser's NativeMessagingHosts folder, for
each browser found on this computer. Then the store's page is opened
(`open_store`), and the user adds it there. Kept as the version has it at
each start (`keep_current`).

`remove` takes out exactly what `install` put in.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

log = logging.getLogger(__name__)

#: The host's name, as the extension asks for it (background.js).
HOST = "com.watermelon.personal_agent"
#: The extension's public key: it fixes its id in the Chromium browsers,
#: unpacked or not, so the host can name it. (Its private key was never
#: kept: an unpacked extension needs none.)
KEY = ("MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAw4kTN1eE784znTzDPtGtEdq0YB2frB/0UisRvrsk"
       "dcwjc7MKXvcCtnqdYfgPNvvjvqk4oxG0bdO9lWFADitIqFD2TT0QniHTAqxOgHUfzqqQ5wPnap9h+BMttRDii"
       "0rrneO38btbAu2LaIvvl4PsPc0HpcMk5ubsjStho4XwI29GpeuLNjOFpJMOiqvmI1ud84aGuYzp95hlVV6H32"
       "pmK3AUdKi7gMK4wOXzgGzRR/q5NFMQHWqmfP8e74xqZ5pVJl30R0tKnwE7p6Edmyu8gqbpev2v8wycUhI7hYk"
       "eS+dolTAs2lb5OYAGuoR6dzO3unX0dQrKKCtpDM8lc2DiNwIDAQAB")
#: Its id in Firefox.
FIREFOX_ID = "delegate@personal-agent-watermelon"
#: THE STORES' PAGES - where Install sends the user (the user, 2026-11-02: "那个
#: install调用的是注册好的链接，而不是本地链接 ... 用户不需要看extension的源代码").
#: Chrome's for every Chromium browser here (Brave, Vivaldi, Chromium take it
#: too); Firefox's by the extension's own id, whatever the listing is called.
#: EDGE TOO (the user, 2026-11-29: "firefox 和chrome, edge都要弄"): its own store's page once it is listed there
#: (EDGE_STORE, its id in STORE_IDS); until then Chrome's - Edge adds an extension from the Chrome Web Store once
#: the user allows "extensions from other stores", and it keeps the Chrome store's id, which the host answers.
#: ITS CHROME ITEM NOW enpf... (the user, 2026-11-30: "app 里的安装链接现在指向另一个 Chrome item ... 这个你是不是改一下"):
#: the one under the user's publisher, where 0.0.11 went. ikdgd... (0.0.1, another publisher) is NOT ANSWERED: an install
#: of it counts as none, and the user is sent to install this one ("不认旧的，如果用旧版的现在视为没安装，要让用户安装新的").
CHROME_STORE = "https://chromewebstore.google.com/detail/enpfojdmdfpejfckaakkplgebchdcjpa"
EDGE_STORE = ""     # https://microsoftedge.microsoft.com/addons/detail/<its id>, once listed
STORES: Dict[str, str] = {
    "chrome": CHROME_STORE,
    "edge": EDGE_STORE or CHROME_STORE,
    "firefox": "https://addons.mozilla.org/firefox/addon/delegate@personal-agent-watermelon/",
}
#: ITS IDS IN THE STORES (the user, 2026-11-02: "在chrome和firefox上都release
#: 这个extension"). A store gives a Chromium extension an id of its own - the
#: KEY's is the unpacked one's alone (a store takes no `key`) - and the host
#: answers only the ids it names: each store's goes here once it is known
#: (shown in its dashboard after the first upload). Firefox keeps its id
#: (FIREFOX_ID) in its store too.
STORE_IDS: Tuple[str, ...] = (
    "enpfojdmdfpejfckaakkplgebchdcjpa",      # the Chrome Web Store, its item from 0.0.11 (2026-11-30) - the only one
    # Edge Add-ons' id goes here once the store gives it (with EDGE_STORE).
)
#: THE EXTENSION'S OWN VERSION (the user, 2026-11-02) - not the agent's: raised
#: only when the extension itself changes (its files, its manifest, its words),
#: and only then uploaded to the stores again, which take a higher one each
#: time. The agent's updates leave it as it is.
EXTENSION_VERSION = "0.0.16"   # 0.0.2: says how it was installed ("here"),
#: 0.0.7: FULL SCREEN BESIDE THE PINNED SIDE PANEL (fullscreen.js, side.js; the user, 2026-11-16).
#: 0.0.8: NO DELEGATE WORK ON THE RIGHT-CLICK MENU (the user, 2026-11-23: "extension里这部分也要删除"):
#: its menu, its box and its help page gone, with the permissions only they asked for.
#: 0.0.9: EVERY SITE READ AND KEPT, AT ONCE (capture.js in place of visible.js; the user, 2026-11-23); the icon's
#: popup (popup.html) shows what was kept of the page, to delete; a form read and filled from the chat, Next pressed
#: between its pages - never the final submit (fill.js).
#: 0.0.10: GOOGLE DOCS AND OVERLEAF (the user, 2026-11-24): a Google Doc's name, outline and its own plain-text
#: download (background.js asks it - a Doc's words are drawn on a canvas); Overleaf's project, the file open, its
#: outline and the compiled PDF's text - never its editor (capture.js).
#: 0.0.11: THE TAB IN FRONT (the user, 2026-11-29: "有extension的输入就用这个"): its address and title, said to the agent
#: as the user turns to it (background.js "tab-front") - which page a browser window shows (page_addresses.py).
#: 0.0.12: A PASSAGE CHANGED IN A BOX OF THE PAGE (edit.js; the user, 2026-11-30: "为什么不能借用extension直接edit text换
#: 呢" - "改"): an email draft's sentence changed as if typed, nothing sent; and its own version said with "here", for
#: the chat's agent to know what each browser's can do.
#: 0.0.13: FULL SCREEN OVER THE PAGE'S OWN BARS (fullscreen.js; the user, 2026-12-01: Bilibili's top bar stayed over its
#: video): the player's containers let go of it, every bar fixed to the window hidden while it shows. And WHAT IS IN
#: VIEW (capture.js `view`; the user, 2026-12-02: "extension读可见内容是不是更准"): each capture says the page's text on
#: the screen, again as it scrolls - the agent's reading of what was seen, the whole page still what is kept.
#: 0.0.14: A PAGE THAT NEVER STANDS STILL IS STILL READ (capture.js `soon`; the user, 2026-12-04): a video's or a
#: game's page, changing several times a second, put its look off for ever - now at most ten seconds. Its own readers
#: for Gmail's inbox, a Google search (its AI overview as far as seen), and the video sites (capture.js VIDEO_SITES:
#: Bilibili, YouTube, Douyin, Xiaohongshu, Kuaishou) - a video by its title, uploader, description and tags, never
#: its comments; their home and feeds by their title alone, no picture taken.
#: 0.0.15 (uploaded 2026-12-10; the user, 2026-12-08: "你做吧"): MAIL LISTS beyond Gmail's (capture.js mailRows),
#: their senders' addresses; ON A FORM, WHICH OPTION WAS CHOSEN (capture.js choicesOf: a
#: radio's, a checkbox's, a list's option's own words, never what is typed); GOOGLE FORMS read by its own reader (its
#: questions, options and the one chosen; the page after Submit); and a page reached from its own site, shown a second,
#: read as it is left (`readAsLeft`) - a form's "Your response has been recorded" was on the screen two seconds.
#: 0.0.16 (2026-12-21; the user, 2026-12-14: "做"): GITHUB PAGE BY PAGE (capture.js githubPage): a repository's home, a discussion,
#: lists of issues, pull requests and runs, a run and a job of Actions, a file, a folder, commits, the changes of a pull
#: request or a commit, releases - each by its own reading; any other page of the site is no miss of its reader.
                               # and says "here" every six hours (alarms)
                               # 0.0.3: says what can be seen of a page (visible.js);
                               # never in a private window
                               # 0.0.4: fills a form's boxes (fill.js)
                               # 0.0.5: follows a site's private mode (agent-private-mode):
                               # its pages never read, filled, or sent
                               # 0.0.6: chooses radios and a page's own lists' options (never a
                               # button); says the files to attach - never uploads them
#: The files of the extension, as they are in resources/browser_extension.
# NO POPUP (the user, 2026-12-21: "chrome extension里好像也要显示这种，都不需要"): what was kept is not shown.
FILES = ("background.js", "capture.js", "side.js", "fullscreen.js", "fill.js", "edit.js")
FLAVORS = ("chromium", "firefox")
ICON_SIZES = (16, 32, 48, 128)

#: Its words, in each display language. Its "description" is the stores' summary:
#: the extension is the agent's place in the browser - helping with the pages, no
#: Delegate work on the right-click menu (the user, 2026-11-23: "全部在chat里说就行").
WORDS: Dict[str, Dict[str, str]] = {
    # (At most 132 characters: the Chrome Web Store's limit for a manifest's description.)
    "en": {"description": "Your Personal Agent WaterMelon in the browser: it keeps what you read on the web for your "
                          "agent, and fills forms from its chat.",
           # A form's boxes filled (fill.js, 0.0.4).
           "fill_head": "Filled by your agent: {n} boxes, outlined. Check them, then submit it yourself.",
           "fill_missed": "Not filled - {field}",
           "fill_why_none": "no box found",
           "fill_why_never": "a box this never fills",
           "fill_why_yours": "it has your own words in it",
           "fill_why_choice": "no such choice",
           "fill_copy": "Copy", "fill_copied": "Copied", "fill_close": "Close",
           # Its files, told - never uploaded (2026-11-13).
           "fill_attach_head": "Attach these yourself:", "fill_copy_path": "Copy where it is",
           # From the chat, 0.0.9: what is unsure, a file attached, Next pressed - never the final submit.
           "fill_unsure": "Unsure - check it: {field}", "fill_attached": "Attached: {name}",
           "fill_next": "Next pressed - page {n}", "fill_final": "The last page: check it and submit it yourself.",
           "fill_missing_required": "Required, not filled: {field}",
           "badge_title": "Read for your agent"},
    "zh": {"description": "浏览器里的 Personal Agent WaterMelon：把你在网上读的和写的留给这台电脑上的 agent，"
                          "按聊天里说的填好表单交给你检查，并让网页在侧边栏旁放得下。",
           "fill_head": "你的 agent 已填好 {n} 个框，已高亮。请检查后自己提交。",
           "fill_missed": "没有填 - {field}",
           "fill_why_none": "没找到对应的框",
           "fill_why_never": "这种框一律不填",
           "fill_why_yours": "里面已有你自己写的内容",
           "fill_why_choice": "没有这个选项",
           "fill_copy": "复制", "fill_copied": "已复制", "fill_close": "关闭",
           "fill_attach_head": "这些附件请自己上传：", "fill_copy_path": "复制文件位置",
           "fill_unsure": "不确定，请检查：{field}", "fill_attached": "已附上：{name}",
           "fill_next": "已按下一步 - 第 {n} 页", "fill_final": "最后一页：请检查后自己提交。",
           "fill_missing_required": "必填但没有填：{field}",
           "badge_title": "已为你的 agent 读取"},
}


def extension_id(key: str = KEY) -> str:
    """The id the Chromium browsers give an extension of this key."""
    digest = hashlib.sha256(base64.b64decode(key)).hexdigest()[:32]
    return "".join(chr(ord("a") + int(ch, 16)) for ch in digest)


CHROMIUM_ID = extension_id()


def source() -> Path:
    from ..common.paths import resource_path
    return resource_path("resources", "browser_extension")


def folder(data_dir: Path) -> Path:
    return Path(data_dir) / "browser_extension"


def manifest(flavor: str, version: str = EXTENSION_VERSION) -> Dict[str, Any]:
    """The extension's manifest - Manifest V3 for both; Firefox's background
    is a script, the Chromium browsers' a service worker."""
    said: Dict[str, Any] = {
        "manifest_version": 3, "name": "Personal Agent WaterMelon",
        "short_name": "Personal Agent", "version": _version(version),
        "description": "__MSG_description__", "default_locale": "en",
        # "storage": each tab's zoom before it was fitted beside the side panel
        # (storage.session, side.js) - no warning is shown for it.
        # "alarms" (0.0.2): its word to the agent every six hours - a permission
        # the browser shows no one, so the update adding it is not paused.
        # NOT "contextMenus", "activeTab" or "scripting" (0.0.8; the user, 2026-11-23: "extension里这部分
        # 也要删除"): only Delegate work's menu and its reading of the page right-clicked asked for them -
        # the scripts that read and fill a page are the manifest's own (content_scripts).
        "permissions": ["nativeMessaging", "storage", "alarms"],
        # EVERY SITE (0.0.9; the user, 2026-11-23: "Scope: every"): what is read and written there kept for the
        # agent on this computer (capture.js) - the stores' review is told why (docs/browser-extension-stores.md).
        "host_permissions": ["<all_urls>"],
        # THE ICON (0.0.9): a page read is marked on it - no popup (2026-12-21).
        "action": {"default_title": "Personal Agent WaterMelon"},
        # A SCRIPT IN EVERY PAGE, FOR WHAT CAN BE SEEN OF IT (the user, 2026-11-05, in place of
        # 2026-11-01's none): it goes to the user's own agent on this computer, nowhere else.
        # 0.0.4: AND ITS BOXES FILLED when the agent opened it for a form it handed over (fill.js,
        # the user, 2026-11-08) - never pressing anything.
        # 0.0.9: EVERY SITE READ (capture.js, in place of visible.js's part in view; the user, 2026-11-23).
        "content_scripts": [{"matches": ["http://*/*", "https://*/*"], "js": ["capture.js", "fill.js", "edit.js", "side.js"],
                             "run_at": "document_idle"},
                            # 0.0.7: A PAGE'S FULL SCREEN BESIDE THE PINNED SIDE PANEL (the user, 2026-11-16: "你可以在
                            # 浏览器里做") - in the page's own world, so that its calls are the ones answered.
                            {"matches": ["http://*/*", "https://*/*"], "js": ["fullscreen.js"],
                             "run_at": "document_start", "world": "MAIN"}],
        "icons": {str(size): f"icons/{size}.png" for size in ICON_SIZES},
        # NEVER IN A PRIVATE WINDOW (the user, 2026-11-05): what is opened there is meant to leave
        # nothing behind, and with this the browser does not even ask.
        "incognito": "not_allowed",
    }
    if flavor == "safari":
        # SAFARI'S (safari_extension.py; the user, 2026-12-21: "safari是不是也要一个extension呢" - "你做吧"): its
        # background a page that comes and goes, as Safari runs every Manifest V3 extension's; its messages to the
        # application it comes in (Handler.swift), not to a program the browser starts.
        said["background"] = {"scripts": ["background.js"], "persistent": False}
        said["browser_specific_settings"] = {"safari": {"strict_min_version": "17.0"}}
    elif flavor == "firefox":
        said["background"] = {"scripts": ["background.js"]}
        # NOTHING COLLECTED - asked of every new extension by Firefox's store:
        # what it reads of a page goes to the user's own agent, on this
        # computer (native messaging), and nowhere else.
        said["browser_specific_settings"] = {"gecko": {
            # 128: a content script in the page's own world (fullscreen.js) - Firefox's from 128 (ESR) on.
            "id": FIREFOX_ID, "strict_min_version": "128.0",
            "data_collection_permissions": {"required": ["none"]}}}
    else:
        said["background"] = {"service_worker": "background.js"}
        said["key"] = KEY
        said["minimum_chrome_version"] = "116"
        # (No "externally_connectable" since 0.0.8: only the Delegate work box, opened by its menu,
        # asked the extension for its sign-in - the user, 2026-11-23: "全部在chat里说就行".)
    return said


def _version(version: str) -> str:
    """The agent's version as an extension's: up to four numbers."""
    parts = [part for part in str(version or "").split("+")[0].split("-")[0].split(".")
             if part.isdigit()][:4]
    return ".".join(parts) if parts else "0.1"


def prepare(data_dir: Path, version: str, icon: Any = None) -> Dict[str, str]:
    """The extension's folders made again - each flavor's, from the sources,
    with its manifest, its words and its icons (`icon`: the avatar's face, a
    picture; none: no icons). Only the agent's own folder is written."""
    out: Dict[str, str] = {}
    for flavor in FLAVORS:
        where = folder(data_dir) / flavor
        if where.exists():
            shutil.rmtree(where)
        write_flavor(where, flavor, icon)
        out[flavor] = str(where)
    return out


def write_flavor(where: Path, flavor: str, icon: Any = None) -> None:
    """One flavor's files in `where` (made): the sources, its manifest, its words and its icons - also Safari's, in
    its app extension (safari_extension.py `build`)."""
    where = Path(where)
    where.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        shutil.copyfile(source() / name, where / name)
    said = manifest(flavor, EXTENSION_VERSION)
    if icon is not None:
        (where / "icons").mkdir(exist_ok=True)
        for size in ICON_SIZES:
            icon.resize((size, size)).save(where / "icons" / f"{size}.png")
    else:
        said.pop("icons", None)
    for code, words in WORDS.items():
        locale = where / "_locales" / ("zh_CN" if code == "zh" else code)
        locale.mkdir(parents=True, exist_ok=True)
        _write_json(locale / "messages.json",
                    {key: {"message": value} for key, value in words.items()})
    _write_json(where / "manifest.json", said)


def package(out_dir: Path, version: str, icon: Any = None) -> Dict[str, str]:
    """THE STORES' PACKAGES: each flavor's folder as a zip to upload - the
    Chromium one without its `key` (a store refuses one, and gives its own
    id). Made in `out_dir`, from a fresh copy of the folders beside it."""
    import zipfile
    out_dir = Path(out_dir)
    made = prepare(out_dir / "staging", version, icon)
    zips: Dict[str, str] = {}
    for flavor, where in made.items():
        root = Path(where)
        said = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
        said.pop("key", None)
        _write_json(root / "manifest.json", said)
        name = {"chromium": "chrome-edge", "firefox": "firefox"}[flavor]
        target = out_dir / f"personal-agent-watermelon-{name}-{EXTENSION_VERSION}.zip"
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as box:
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    box.write(path, path.relative_to(root).as_posix())
        zips[flavor] = str(target)
    shutil.rmtree(out_dir / "staging", ignore_errors=True)
    return zips


def _write_json(path: Path, value: Any) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


# -- the host, made known to the browsers -------------------------------------------------
def launcher(data_dir: Path, command: List[str], platform: str = sys.platform) -> Path:
    """What each browser starts: this program, as the agent is started, as
    the host. The browsers start a file, with no arguments of its own."""
    hosts = folder(data_dir) / "host"
    hosts.mkdir(parents=True, exist_ok=True)
    if platform == "win32":
        path = hosts / "native_host.cmd"
        line = subprocess.list2cmdline(list(command) + ["--native-host"]).replace("%", "%%")
        path.write_text(f"@echo off\r\n{line} %*\r\n", encoding="utf-8")
    else:
        path = hosts / "native_host.sh"
        line = " ".join(shlex.quote(one) for one in list(command) + ["--native-host"])
        path.write_text(f"#!/bin/sh\nexec {line} \"$@\"\n", encoding="utf-8")
        path.chmod(0o755)
    return path


def host_manifest(flavor: str, path: Path) -> Dict[str, Any]:
    said: Dict[str, Any] = {"name": HOST, "description": "Personal Agent WaterMelon",
                            "path": str(path), "type": "stdio"}
    if flavor == "firefox":
        said["allowed_extensions"] = [FIREFOX_ID]
    else:
        said["allowed_origins"] = [f"chrome-extension://{one}/"
                                   for one in (CHROMIUM_ID,) + tuple(STORE_IDS)]
    return said


#: Where each browser looks for a host - Windows: its key in the user's part
#: of the registry; macOS and Linux: its folder, under the home folder (the
#: browser's own folder must be there: it is on this computer).
WINDOWS_KEYS: Tuple[Tuple[str, str, str], ...] = (
    ("Google Chrome", "chromium", r"Software\Google\Chrome\NativeMessagingHosts"),
    ("Microsoft Edge", "chromium", r"Software\Microsoft\Edge\NativeMessagingHosts"),
    ("Brave", "chromium", r"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts"),
    ("Vivaldi", "chromium", r"Software\Vivaldi\NativeMessagingHosts"),
    ("Chromium", "chromium", r"Software\Chromium\NativeMessagingHosts"),
    ("Firefox", "firefox", r"Software\Mozilla\NativeMessagingHosts"))
MAC_FOLDERS: Tuple[Tuple[str, str, str], ...] = (
    ("Google Chrome", "chromium", "Library/Application Support/Google/Chrome"),
    ("Google Chrome Beta", "chromium", "Library/Application Support/Google/Chrome Beta"),
    ("Microsoft Edge", "chromium", "Library/Application Support/Microsoft Edge"),
    ("Brave", "chromium", "Library/Application Support/BraveSoftware/Brave-Browser"),
    ("Vivaldi", "chromium", "Library/Application Support/Vivaldi"),
    ("Chromium", "chromium", "Library/Application Support/Chromium"),
    ("Firefox", "firefox", "Library/Application Support/Mozilla"))
LINUX_FOLDERS: Tuple[Tuple[str, str, str], ...] = (
    ("Google Chrome", "chromium", ".config/google-chrome"),
    ("Google Chrome Beta", "chromium", ".config/google-chrome-beta"),
    ("Microsoft Edge", "chromium", ".config/microsoft-edge"),
    ("Brave", "chromium", ".config/BraveSoftware/Brave-Browser"),
    ("Vivaldi", "chromium", ".config/vivaldi"),
    ("Chromium", "chromium", ".config/chromium"),
    ("Firefox", "firefox", ".mozilla"))


def _host_folder(flavor: str, base: Path) -> Path:
    return base / ("native-messaging-hosts" if flavor == "firefox" and base.name == ".mozilla"
                   else "NativeMessagingHosts")


class Registry:
    """The user's part of the registry (HKCU) - the only part written."""

    def set(self, key: str, value: str) -> None:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as handle:
            winreg.SetValueEx(handle, "", 0, winreg.REG_SZ, value)

    def get(self, key: str) -> Optional[str]:
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
                return str(winreg.QueryValueEx(handle, "")[0])
        except OSError:
            return None

    def delete(self, key: str) -> None:
        import winreg
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except OSError:
            pass


def register(data_dir: Path, command: List[str], platform: str = sys.platform,
             home: Optional[Path] = None, registry: Any = None) -> List[str]:
    """The host made known to each browser on this computer: the browsers
    it was made known to."""
    path = launcher(data_dir, command, platform)
    manifests = folder(data_dir) / "host"
    known: List[str] = []
    if platform == "win32":
        registry = registry or Registry()
        for flavor in FLAVORS:
            _write_json(manifests / f"{HOST}.{flavor}.json", host_manifest(flavor, path))
        for name, flavor, key in WINDOWS_KEYS:
            registry.set(f"{key}\\{HOST}", str(manifests / f"{HOST}.{flavor}.json"))
            known.append(name)
        return known
    home = Path(home or Path.home())
    for name, flavor, base in (MAC_FOLDERS if platform == "darwin" else LINUX_FOLDERS):
        if not (home / base).is_dir():
            continue                        # not on this computer
        where = _host_folder(flavor, home / base)
        where.mkdir(parents=True, exist_ok=True)
        _write_json(where / f"{HOST}.json", host_manifest(flavor, path))
        known.append(name)
    return known


def connected(data_dir: Path, platform: str = sys.platform, home: Optional[Path] = None,
              registry: Any = None) -> List[str]:
    """The browsers the host is known to, as it stands now."""
    if platform == "win32":
        registry = registry or Registry()
        return [name for name, _flavor, key in WINDOWS_KEYS
                if registry.get(f"{key}\\{HOST}")
                and Path(str(registry.get(f"{key}\\{HOST}"))).exists()]
    home = Path(home or Path.home())
    return [name for name, flavor, base in (MAC_FOLDERS if platform == "darwin"
                                            else LINUX_FOLDERS)
            if (_host_folder(flavor, home / base) / f"{HOST}.json").exists()]


def remove(data_dir: Path, platform: str = sys.platform, home: Optional[Path] = None,
           registry: Any = None) -> None:
    """Exactly what `install` put in, taken out: the keys or files that name
    the host - only those naming this one - and the agent's own folder."""
    if platform == "win32":
        registry = registry or Registry()
        for _name, _flavor, key in WINDOWS_KEYS:
            if registry.get(f"{key}\\{HOST}"):
                registry.delete(f"{key}\\{HOST}")
    else:
        home = Path(home or Path.home())
        for _name, flavor, base in (MAC_FOLDERS if platform == "darwin" else LINUX_FOLDERS):
            (_host_folder(flavor, home / base) / f"{HOST}.json").unlink(missing_ok=True)
    if folder(data_dir).exists():
        shutil.rmtree(folder(data_dir))


def _program_of(launcher_file: Path) -> Optional[Path]:
    """The program a launcher (`launcher`) starts - None when it cannot be read."""
    try:
        lines = [one.strip() for one in launcher_file.read_text(encoding="utf-8").splitlines() if one.strip()]
    except (OSError, UnicodeDecodeError):
        return None
    line = lines[-1] if lines else ""
    if line.startswith("exec "):
        try:
            words = shlex.split(line[5:])
        except ValueError:
            return None
        return Path(words[0]) if words else None
    if line.startswith('"'):
        end = line.find('"', 1)
        return Path(line[1:end]) if end > 1 else None
    return Path(line.split(" ", 1)[0]) if line else None


def _host_there(manifest_file: Path) -> bool:
    """Whether the host a manifest names can still be started: the manifest, its launcher and the program it starts
    all there."""
    try:
        said = json.loads(Path(manifest_file).read_text(encoding="utf-8"))
        launcher_file = Path(str(said.get("path") or ""))
    except (OSError, ValueError, AttributeError):
        return False
    if not str(launcher_file) or not launcher_file.is_file():
        return False
    program = _program_of(launcher_file)
    return bool(program and program.exists())


def take_over_gone(data_dir: Path, command: List[str], platform: str = sys.platform,
                   home: Optional[Path] = None, registry: Any = None) -> List[str]:
    """THE HOST A BROWSER KNOWS, GONE - ANOTHER INSTALLATION'S, REMOVED OR MOVED (the user, 2026-12-23: every
    WaterMelon shares the extension): this one's made known there instead, so the extension still reaches all of them
    (native_host.py). Only where a WaterMelon's host was made known before (a registry key, a browser's file of it):
    never where none was. The browsers taken over."""
    taken: List[str] = []
    if platform == "win32":
        registry = registry or Registry()
        for name, flavor, key in WINDOWS_KEYS:
            named = registry.get(f"{key}\\{HOST}")
            if not named or _host_there(Path(named)):
                continue
            path = launcher(data_dir, command, platform)
            manifest_file = folder(data_dir) / "host" / f"{HOST}.{flavor}.json"
            _write_json(manifest_file, host_manifest(flavor, path))
            registry.set(f"{key}\\{HOST}", str(manifest_file))
            taken.append(name)
        return taken
    home = Path(home or Path.home())
    for name, flavor, base in (MAC_FOLDERS if platform == "darwin" else LINUX_FOLDERS):
        target = _host_folder(flavor, home / base) / f"{HOST}.json"
        if not target.exists() or _host_there(target):
            continue
        _write_json(target, host_manifest(flavor, launcher(data_dir, command, platform)))
        taken.append(name)
    return taken


def keep_current(data_dir: Path, command: List[str], version: str, icon: Any = None,
                 platform: str = sys.platform, home: Optional[Path] = None,
                 registry: Any = None) -> List[str]:
    """INSTALLED ALREADY, KEPT AS THIS VERSION HAS IT - at each start (the
    store's id, 2026-11-02: a host made known before it did not name it,
    and the store's extension was refused until the user installed again).
    Only what `install` wrote is written again, where it is: the host's
    manifests (on Windows the files the registry names - the registry itself
    untouched; elsewhere only those already in a browser's folder) and the
    extension's folders. Never installed: nothing. The browsers it is known
    to, as it stands. First, a host the browsers know that is gone - another
    installation's - taken over (`take_over_gone`; not under the tests,
    PA_NO_SHARED_LIST: the computer's own registry and browsers untouched)."""
    if not os.environ.get("PA_NO_SHARED_LIST"):
        try:
            taken = take_over_gone(data_dir, command, platform, home, registry)
            if taken:
                log.info("the browser extension's host, gone, taken over here: %s", ", ".join(taken))
        except Exception:
            log.debug("could not look whether the extension's host is gone", exc_info=True)
    if not folder(data_dir).exists():
        return []
    known = connected(data_dir, platform, home, registry)
    if not known:
        return []
    path = launcher(data_dir, command, platform)
    if platform == "win32":
        for flavor in FLAVORS:
            manifest_file = folder(data_dir) / "host" / f"{HOST}.{flavor}.json"
            if manifest_file.exists():
                _write_json(manifest_file, host_manifest(flavor, path))
    else:
        home = Path(home or Path.home())
        for name, flavor, base in (MAC_FOLDERS if platform == "darwin" else LINUX_FOLDERS):
            target = _host_folder(flavor, home / base) / f"{HOST}.json"
            if name in known and target.exists():
                _write_json(target, host_manifest(flavor, path))
    # Folders loaded by hand (a developer's): made again - where the sources
    # are here; the public copy has none (the stores' extension is the users').
    if source().is_dir() and any((folder(data_dir) / flavor / "manifest.json").exists()
                                 for flavor in FLAVORS):
        prepare(data_dir, version, icon)
    return known


def install(data_dir: Path, command: List[str], version: str, icon: Any = None,
            platform: str = sys.platform, home: Optional[Path] = None,
            registry: Any = None) -> Dict[str, Any]:
    """On the user's word (Settings > General): the host made known to the
    browsers here - the extension itself comes from the stores (STORES), not
    from a folder here (the user, 2026-11-02)."""
    known = register(data_dir, command, platform, home, registry)
    return status(data_dir, platform, home, registry, known=known)


def open_store(browser: str, platform: str = sys.platform) -> bool:
    """The extension's page in its store, opened in that browser - "chrome",
    "edge" or "firefox"; in the default browser where that one is not found here.
    Only opened: nothing clicked in it."""
    which = browser if browser in ("firefox", "edge") else "chrome"
    url = STORES.get(which)
    if not url:
        return False
    program = _browser_program(which, platform)
    try:
        if program:
            # ITS OWN OUTPUT KEPT OUT OF THE APPLICATION'S (the user, 2026-11-08: a browser started
            # here wrote "libpng warning: iCCP: known incorrect sRGB profile" in the run log).
            subprocess.Popen(program + [url], close_fds=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        import webbrowser
        return bool(webbrowser.open(url))
    except OSError:
        log.debug("could not open the store for %s", browser, exc_info=True)
        return False


def status(data_dir: Path, platform: str = sys.platform, home: Optional[Path] = None,
           registry: Any = None, folders: Optional[Dict[str, str]] = None,
           known: Optional[List[str]] = None) -> Dict[str, Any]:
    if folders is None:
        folders = {flavor: str(folder(data_dir) / flavor) for flavor in FLAVORS
                   if (folder(data_dir) / flavor / "manifest.json").exists()}
    if known is None:
        try:
            known = connected(data_dir, platform, home, registry)
        except Exception:
            known = []
    return {"prepared": bool(known), "folders": folders, "connected": known,
            "browsers": browsers(data_dir),
            "id": CHROMIUM_ID, "firefox_id": FIREFOX_ID, "stores": dict(STORES),
            "pages": EXTENSIONS_PAGES}


#: Where each browser lists its extensions - and loads one from a folder.
EXTENSIONS_PAGES = {"chromium": "chrome://extensions", "edge": "edge://extensions",
                    "brave": "brave://extensions",
                    "firefox": "about:debugging#/runtime/this-firefox",
                    # Where a store's extension, paused, is turned on again.
                    "firefox_addons": "about:addons"}


#: The browsers the extension may say it is in, by their programs as Windows names them. (The icon
#: beside selected text, which left a browser with the extension to it, is gone - the user,
#: 2026-11-23: "Remove them all"; work is started in the chat.)
PROCESSES ={"Google Chrome": "chrome.exe", "Microsoft Edge": "msedge.exe",
             "Brave": "brave.exe", "Vivaldi": "vivaldi.exe", "Opera": "opera.exe",
             "Firefox": "firefox.exe", "Safari": "Safari"}
#: The extension said it was there within this long: it still is.
SEEN_DAYS = 14


def from_store(caller: str, install: str = "") -> bool:
    """WHETHER IT IS THE STORES' EXTENSION that said it is here (the user,
    2026-11-02: "应该只check browser public 版本的install"): by its own word
    where it gives it ("install" - the browser's installType: "normal" from a
    store, "development" loaded by hand); else, in a Chromium browser, by the
    origin it called from - a store's id or not. Firefox's own id is the same
    either way: an extension too old to say is taken at its word."""
    if caller == "safari":
        # Safari's comes in its own application, signed as the agent is (safari_extension.py) - no store's id to
        # tell it by.
        return True
    if install:
        return install in ("normal", "admin")
    if caller.startswith("chrome-extension://"):
        return caller[len("chrome-extension://"):].strip("/") in STORE_IDS
    return True


def mark_seen(data_dir: Path, browser: str, store: bool = True, version: str = "") -> None:
    """The stores' extension is in this browser: kept, with when (`browsers`: Settings' rows) - and, from 0.0.12, its
    own version (store_versions.json; one before says none). One loaded by hand is no longer kept apart: only the icon
    beside selected text asked for it, gone (the user, 2026-11-23)."""
    if browser not in PROCESSES or not store:
        return
    version = str(version or "").strip()[:20]
    if version and all(part.isdigit() for part in version.split(".")):
        path = folder(data_dir) / "store_versions.json"
        try:
            known = json.loads(path.read_text(encoding="utf-8"))
            known = known if isinstance(known, dict) else {}
        except (OSError, ValueError):
            known = {}
        if known.get(browser) != version:
            known[browser] = version
            path.parent.mkdir(parents=True, exist_ok=True)
            _write_json(path, known)
    import time
    for name in ["store_seen.json"]:
        path = folder(data_dir) / name
        try:
            said = json.loads(path.read_text(encoding="utf-8"))
            said = said if isinstance(said, dict) else {}
        except (OSError, ValueError):
            said = {}
        said[browser] = time.time()
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_json(path, said)


#: THE TWO ROWS of Settings (the user, 2026-11-02: "直接就应该列出2个版本
#: (chrome, firefox), 然后检查状态是否安装"): each store's browser, and the
#: browsers whose word counts for it - Chrome's store serves the others too.
#: EDGE'S OWN ROW (the user, 2026-11-29: "firefox 和chrome, edge都要弄"): its word ("Microsoft Edge", background.js
#: browserName) counted for it alone.
ROWS = (("chrome", "Chrome", ("Google Chrome", "Brave", "Vivaldi", "Opera")),
        ("edge", "Edge", ("Microsoft Edge",)),
        ("firefox", "Firefox", ("Firefox",)))
#: SAFARI'S ROW, ON A MAC (the user, 2026-12-21: "设置的"通用"里加一行 Safari，点一下就打开 Safari 的扩展设置"): its
#: extension comes in the agent's own application (safari_extension.py), turned on in Safari's own settings.
SAFARI_ROW = ("safari", "Safari", ("Safari",))


def _browser_homes(key: str, platform: str = sys.platform) -> List[Path]:
    """Where each browser of a row keeps its profiles."""
    home = Path.home()
    if platform == "win32":
        local, roaming = Path(os.environ.get("LOCALAPPDATA") or home), Path(os.environ.get("APPDATA") or home)
        if key == "firefox":
            return [roaming / "Mozilla" / "Firefox" / "Profiles"]
        if key == "edge":
            return [local / "Microsoft" / "Edge" / "User Data"]
        return [local / "Google" / "Chrome" / "User Data",
                local / "BraveSoftware" / "Brave-Browser" / "User Data",
                local / "Vivaldi" / "User Data", roaming / "Opera Software"]
    if platform == "darwin":
        support = home / "Library" / "Application Support"
        if key == "firefox":
            return [support / "Firefox" / "Profiles"]
        if key == "edge":
            return [support / "Microsoft Edge"]
        return [support / "Google" / "Chrome", support / "BraveSoftware" / "Brave-Browser",
                support / "Vivaldi", support / "com.operasoftware.Opera"]
    if key == "firefox":
        return [home / ".mozilla" / "firefox"]
    config = home / ".config"
    if key == "edge":
        return [config / "microsoft-edge"]
    return [config / "google-chrome", config / "BraveSoftware" / "Brave-Browser",
            config / "vivaldi", config / "opera"]


def _on_disk(key: str) -> Optional[bool]:
    """WHETHER THE STORES' EXTENSION IS STILL IN ITS BROWSER'S FOLDERS (the user, 2026-11-05: removed
    from Chrome, the page still called it installed - a removed extension says nothing). Only that
    its folder is there; nothing in it is read. None: no such browser's folders to look in."""
    if key == "safari":
        # Safari keeps it in its application: there while that is (safari_extension.installed_app).
        from . import safari_extension
        return safari_extension.installed_app() is not None
    homes = [home for home in _browser_homes(key) if home.is_dir()]
    if not homes:
        return None
    if key == "firefox":
        return any(next(home.glob(f"*/extensions/{FIREFOX_ID}.xpi"), None) for home in homes)
    return any(next(home.glob(f"*/Extensions/{one}"), None) or (home / "Extensions" / one).is_dir()
               for home in homes for one in STORE_IDS)


#: A FORM'S ORDER TO FILL, left by the agent as it opens the page (the user, 2026-11-08): given to the
#: pages of that site within so many seconds - room for a sign-in first - until one fills a box of it.
FILL_ORDER_SECONDS = 600


def leave_fill_order(data_dir: Path, url: str, parts: Any, attach: Any = None, next_pages: bool = False) -> str:
    """The boxes of the page about to be opened, for the extension to fill (fill.js) - its id. `attach`:
    the files it wants, said on the page for the user to attach - never uploaded (2026-11-13).
    `next_pages`: a form's next page carried from the one before, Next pressed from the chat (0.0.9, the user,
    2026-11-23: "Multi-page Next: 可以的") - Next pressed on it too, never its final submit."""
    import time
    import uuid
    from urllib.parse import urlsplit
    host = urlsplit(str(url or "")).hostname or ""
    kept = [{"field": str(one.get("field") or "")[:200], "text": str(one.get("text") or "")[:20000],
             **({"unsure": True} if one.get("unsure") else {})}
            for one in (parts or []) if isinstance(one, dict)][:500]
    files = [{"field": str(one.get("field") or "")[:200], "name": str(one.get("name") or "")[:200],
              "path": str(one.get("path") or "")[:1000]}
             for one in (attach or []) if isinstance(one, dict) and one.get("path")][:20]
    if not host or not kept:
        return ""
    ident = uuid.uuid4().hex[:16]
    where = folder(data_dir) / "fill"
    where.mkdir(parents=True, exist_ok=True)
    _write_json(where / f"{ident}.json", {"id": ident, "url": str(url), "host": host,
                                         "parts": kept, "attach": files, "at": time.time(),
                                         **({"next": True} if next_pages else {})})
    return ident


def take_fill_order(data_dir: Path, url: str, keep: bool = False) -> Optional[Dict[str, Any]]:
    """The order left for a page of this one's site, not too old. `keep`: given and kept - a site's
    sign-in page, opened first, fills none of it and the form after it is given it still (a side
    agent's note, 2026-11-08); let go of by `finish_fill_order` once a page fills a box of it.
    Not kept: gone once given. Old ones let go of as they are looked at."""
    import time
    from urllib.parse import urlsplit
    host = urlsplit(str(url or "")).hostname or ""
    where = folder(data_dir) / "fill"
    found = None
    for path in sorted(where.glob("*.json")) if where.is_dir() else []:
        try:
            order = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            order = {}
        old = time.time() - float(order.get("at") or 0) > FILL_ORDER_SECONDS
        mine = not old and found is None and host and order.get("host") == host
        if old or (mine and not keep):
            try:
                path.unlink()
            except OSError:
                continue
        if mine:
            found = {"id": order.get("id"), "parts": order.get("parts") or [],
                     "attach": order.get("attach") or [], **({"next": True} if order.get("next") else {})}
    return found


def finish_fill_order(data_dir: Path, ident: str) -> bool:
    """A page filled boxes of this order: let go of - no other page is given it."""
    if not ident or not str(ident).isalnum():
        return False
    path = folder(data_dir) / "fill" / f"{ident}.json"
    try:
        path.unlink()
        return True
    except OSError:
        return False


def _seen(data_dir: Path, name: str = "store_seen.json") -> Dict[str, float]:
    try:
        said = json.loads((folder(data_dir) / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(name): float(at) for name, at in (said.items() if isinstance(said, dict) else [])
            if isinstance(at, (int, float))}


def browsers(data_dir: Path, platform: str = sys.platform) -> List[Dict[str, Any]]:
    """WHETHER THE STORES' EXTENSION IS IN EACH: it says so itself - as it
    is installed, as its browser starts, as it is used ("here",
    native_host.py) - the stores' one alone counted (`from_store`). Its
    STATE: "installed", heard from within SEEN_DAYS; "quiet", heard from
    once and not since - PAUSED (an update asking for more is held until
    the user turns it on again) or removed (the user, 2026-11-02: "extension
    如果被暂停了，也要提醒用户"); "absent", never. Its store's page to get it."""
    import time
    seen, since = _seen(data_dir), time.time() - SEEN_DAYS * 86400
    versions = versions_said(data_dir)
    out = []
    for key, name, said_as in ROWS + ((SAFARI_ROW,) if platform == "darwin" else ()):
        last = max([seen[one] for one in said_as if one in seen] or [0.0])
        if last and _on_disk(key) is False:
            last = 0.0
        state = "installed" if last >= since else "quiet" if last else "absent"
        # ITS VERSION, as the browser heard from last says it (0.0.12 on; "" - one before, which said none)
        latest = max([one for one in said_as if one in seen], key=lambda one: seen[one], default="")
        out.append({"key": key, "name": name, "installed": state == "installed",
                    "state": state, "seen_at": last or None,
                    "version": versions.get(latest, "") if last else "",
                    "store": STORES.get(key, "")})
    return out


def versions_said(data_dir: Path) -> Dict[str, str]:
    """Each browser's extension's version, as it said it ("here", 0.0.12 on)."""
    try:
        said = json.loads((folder(data_dir) / "store_versions.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(name): str(version) for name, version in (said.items() if isinstance(said, dict) else [])}


def can(version: str, what: str) -> bool:
    """Whether an extension of this version can do `what` ("text-edit": 0.0.12 on). None said: one before 0.0.12."""
    least = {"text-edit": (0, 0, 12)}.get(what)
    if least is None:
        return True
    try:
        return tuple(int(part) for part in str(version or "").split(".")) >= least
    except ValueError:
        return False


def open_extensions_page(browser: str, platform: str = sys.platform) -> bool:
    """The browser opened on its extensions page - only opened, nothing
    clicked in it. False when the browser is not found here."""
    page = {"chrome": EXTENSIONS_PAGES["chromium"], "edge": EXTENSIONS_PAGES["edge"],
            "brave": EXTENSIONS_PAGES["brave"],
            "firefox": EXTENSIONS_PAGES["firefox_addons"]}.get(browser)
    program = _browser_program(browser, platform)
    if not page or not program:
        return False
    try:
        subprocess.Popen(program + [page], close_fds=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        log.debug("could not open %s", browser, exc_info=True)
        return False


def _browser_program(browser: str, platform: str) -> Optional[List[str]]:
    if platform == "darwin":
        app = {"chrome": "Google Chrome", "edge": "Microsoft Edge", "brave": "Brave Browser",
               "firefox": "Firefox"}.get(browser)
        # The computer's Applications or the user's own (~/Applications).
        if app and any((where / f"{app}.app").exists() for where in (Path("/Applications"),
                                                                       Path.home() / "Applications")):
            return ["open", "-a", app]
        return None
    if platform == "win32":
        exe = {"chrome": "chrome.exe", "edge": "msedge.exe", "brave": "brave.exe",
               "firefox": "firefox.exe"}.get(browser)
        if not exe:
            return None
        try:
            import winreg
            for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
                try:
                    with winreg.OpenKey(hive, "Software\\Microsoft\\Windows\\CurrentVersion"
                                              f"\\App Paths\\{exe}") as key:
                        found = str(winreg.QueryValueEx(key, "")[0]).strip('"')
                        if found and Path(found).exists():
                            return [found]
                except OSError:
                    continue
        except ImportError:
            return None
        return None
    names = {"chrome": ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"),
             "edge": ("microsoft-edge", "microsoft-edge-stable"),
             "brave": ("brave-browser", "brave"), "firefox": ("firefox",)}.get(browser, ())
    for name in names:
        found = shutil.which(name)
        if found:
            return [found]
    return None


def reveal(path: str, platform: str = sys.platform) -> bool:
    """The extension's folder shown in the file manager - to pick it in
    "Load unpacked"."""
    if not path or not Path(path).is_dir():
        return False
    try:
        if platform == "win32":
            os.startfile(path)  # type: ignore[attr-defined]
        elif platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except OSError:
        return False


__all__ = ["HOST", "KEY", "CHROMIUM_ID", "FIREFOX_ID", "STORE_IDS", "EXTENSION_VERSION", "package", "keep_current", "open_store", "from_store", "install", "remove", "status",
           "prepare", "register", "connected", "manifest", "host_manifest", "launcher",
           "open_extensions_page", "reveal", "extension_id", "WORDS"]
