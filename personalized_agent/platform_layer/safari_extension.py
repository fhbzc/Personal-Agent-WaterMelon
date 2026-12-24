"""THE AGENT'S EXTENSION IN SAFARI (the user, 2026-12-21: "safari是不是也要一个extension呢如果要支持很多功能的话" -
"你做吧").

The same extension as Chrome's, Edge's and Firefox's (browser_extension.py; its sources resources/browser_extension),
in the form Safari takes one: inside an application of its own, `WaterMelon for Safari.app`, as its app extension
(`WaterMelon Extension.appex`). What differs is the line to the agent: Safari starts no program of ours for the
extension's messages (native_host.py's way); it hands each to the app extension, inside Safari's sandbox
(resources/safari_extension/Handler.swift), which hands it on to the agent's own local API
(POST /api/extension/message - answered by native_host.answer, as the other browsers' are), with the installation's
key. Where the agent is and its key: one file, written by the agent as its API starts (`write_link`) where the app
extension may read it and nothing else of the user's.

What Safari's line cannot do: the agent hand the page an ask unasked (native_host `_hand_asks` - the chat reading or
filling a form): the extension asks for one instead ("take-ask") whenever it asks whether the side panel is pinned,
every few seconds while a page is in front (side.js).

MADE ON A MAC WITH THE COMMAND LINE TOOLS (`build`, scripts/build_safari_extension.py): Swift compiles the two small
programs, no Xcode project. Signed ad hoc by default - Safari then takes it only with "Allow unsigned extensions"
on (Safari > Settings > Developer, asked again each time Safari starts); signed with a Developer ID, as the release
signs the application, it is taken as it is.
"""
from __future__ import annotations

import json
import logging
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)

APP_NAME = "WaterMelon for Safari"
APP_ID = "com.watermelon.personal-agent.safari"
APP_EXECUTABLE = "WaterMelonForSafari"
EXTENSION_NAME = "WaterMelon Extension"
#: An app extension's identifier is its application's, and one more part.
EXTENSION_ID = APP_ID + ".extension"
EXTENSION_EXECUTABLE = "WaterMelonExtension"
#: The oldest macOS it runs on (Safari 15.4 and later take a Manifest V3 extension).
MACOS_LEAST = "12.0"
ARCHITECTURES = ("arm64", "x86_64")

#: WHERE THE AGENT LEAVES ITS ADDRESS AND KEY FOR THE APP EXTENSION, under the user's home - the one place outside its
#: sandbox it may read (its entitlements, `EXTENSION_ENTITLEMENTS`).
LINK_FOLDER = "Library/Application Support/WaterMelon"
LINK_NAME = "safari_link.json"

EXTENSION_ENTITLEMENTS: Dict[str, Any] = {
    "com.apple.security.app-sandbox": True,
    # Only to 127.0.0.1, the agent's own API (Handler.swift).
    "com.apple.security.network.client": True,
    "com.apple.security.temporary-exception.files.home-relative-path.read-only": [f"/{LINK_FOLDER}/"],
}
APP_ENTITLEMENTS: Dict[str, Any] = {"com.apple.security.app-sandbox": True}


#: WHERE THE RELEASE PUTS IT, inside the agent's own application (build/macos/build_macos.py; the user, 2026-12-21:
#: "正式发布...跟 Mac 安装包一起发"): one download, signed and notarized with it.
NESTED = ("Contents", "Library", "Safari")


def source() -> Path:
    from ..common.paths import resource_path
    return resource_path("resources", "safari_extension")


def has_source() -> bool:
    """Whether its sources are here to make it from (public with the rest since 2026-12-21; a copy may leave them out)."""
    from . import browser_extension
    return ((source() / "Handler.swift").is_file() and (source() / "App.swift").is_file()
            and (browser_extension.source() / "background.js").is_file())


# -- where it is, and Safari's settings opened at it ---------------------------------------------------------------
def installed_app(executable: Optional[str] = None, frozen: Optional[bool] = None,
                  home: Optional[Path] = None) -> Optional[Path]:
    """`WaterMelon for Safari.app` as it is here: inside the agent's own application (a release's), else one made
    from the sources (scripts/build_safari_extension.py) in ~/Applications or /Applications. None: none here."""
    frozen = bool(getattr(sys, "frozen", False)) if frozen is None else frozen
    places = []
    if frozen:
        contents = Path(executable or sys.executable).resolve().parents[1]      # .app/Contents/MacOS/<program>
        places.append(contents.joinpath(*NESTED[1:]) / f"{APP_NAME}.app")
    places += [Path(home or Path.home()) / "Applications" / f"{APP_NAME}.app", Path("/Applications") / f"{APP_NAME}.app"]
    return next((one for one in places if (one / "Contents" / "Info.plist").is_file()), None)


def open_settings(platform: str = sys.platform) -> bool:
    """SAFARI'S SETTINGS OPENED AT THE EXTENSION (Settings > General's Safari row): its application opened - which
    makes it known to the Mac, and to Safari, and opens Safari > Settings > Extensions at it (App.swift) - for the
    user to tick it there. False: not a Mac, or no such application here."""
    app = installed_app() if platform == "darwin" else None
    if app is None:
        return False
    try:
        subprocess.Popen(["open", str(app)], close_fds=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        log.debug("Safari's settings could not be opened", exc_info=True)
        return False


# -- the agent's word to it ----------------------------------------------------------------------------------------
def link_file(home: Optional[Path] = None) -> Path:
    return Path(home or Path.home()) / LINK_FOLDER / LINK_NAME


def write_link(base: str, key: str, home: Optional[Path] = None, platform: str = sys.platform) -> bool:
    """On a Mac: where the agent's API is and its key, for the app extension - the user's alone to read (0600), as
    the key file itself is. Elsewhere nothing (Safari is a Mac's)."""
    if platform != "darwin" or not key:
        return False
    where = link_file(home)
    try:
        where.parent.mkdir(parents=True, exist_ok=True)
        fresh = where.with_name(LINK_NAME + ".new")
        handle = os.open(str(fresh), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump({"base": base.rstrip("/"), "key": key}, out)
        os.replace(fresh, where)
        return True
    except OSError:
        log.debug("the Safari extension's link could not be written", exc_info=True)
        return False


def hand_link_on(data_dir: Any, key: str, home: Optional[Path] = None, platform: str = sys.platform) -> bool:
    """THIS AGENT STOPPING, ANOTHER STILL RUNNING (the user, 2026-12-23: every WaterMelon shares the extension): the
    link, where it names this one, handed to another installation that answers (platform_layer/installs.py) - Safari
    reaches it, and through it every one. None answering: left as it is (Safari says the agent is not running)."""
    if platform != "darwin" or not key:
        return False
    try:
        said = json.loads(link_file(home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(said, dict) or said.get("key") != key:
        return False                                   # another's already
    from .installs import others
    from .native_host import AppLink
    for where in others(data_dir, platform, home):
        link = AppLink.for_data_dir(where)
        if link is None:
            continue
        reached, answered = link.post("/api/extension/message", {"message": {"type": "ping"}})
        if reached and answered.get("ok"):
            return write_link(link.base, link.key, home, platform)
    return False


# -- made on a Mac -------------------------------------------------------------------------------------------------
def _run(command: List[str]) -> None:
    done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode != 0:
        raise RuntimeError(f"{' '.join(command[:3])} failed: {(done.stderr or done.stdout).strip()[:2000]}")


def _compile(sources: List[Path], out: Path, work: Path, extension: bool) -> None:
    """One program, for both of a Mac's processors (`ARCHITECTURES`), joined into one file."""
    parts = []
    for arch in ARCHITECTURES:
        part = work / f"{out.name}-{arch}"
        command = ["xcrun", "swiftc", "-O", "-target", f"{arch}-apple-macos{MACOS_LEAST}",
                   "-module-name", out.name, "-framework", "SafariServices", "-o", str(part)]
        if extension:
            # An app extension's program starts in the system's own NSExtensionMain.
            command += ["-application-extension", "-parse-as-library", "-Xlinker", "-e", "-Xlinker", "_NSExtensionMain"]
        _run(command + [str(one) for one in sources])
        parts.append(str(part))
    out.parent.mkdir(parents=True, exist_ok=True)
    _run(["lipo", "-create", *parts, "-output", str(out)])


def _plist(path: Path, values: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as out:
        plistlib.dump(values, out)


def _sign(bundle: Path, entitlements: Dict[str, Any], identity: str, work: Path,
          notarized: Optional[bool] = None) -> None:
    """Signed with its own entitlements. `notarized` (a Developer ID's, by default when not ad hoc): the hardened
    runtime and Apple's time stamp, as notarization asks; a certificate of the project's own takes no stamp."""
    rules = work / f"{bundle.stem}.entitlements"
    _plist(rules, entitlements)
    command = ["codesign", "--force", "--sign", identity, "--entitlements", str(rules)]
    if identity != "-" and notarized is not False:
        command += ["--options", "runtime", "--timestamp"]
    elif identity != "-":
        command += ["--timestamp=none"]
    _run(command + [str(bundle)])


def sign(app: Path, identity: str = "-", notarized: Optional[bool] = None) -> None:
    """`app` (a `WaterMelon for Safari.app`) signed again, inside out, each part with its own entitlements - after
    the application it is inside was signed whole (`codesign --deep` gives every part the outer one's), and before
    that one is signed again around it (build_macos.py)."""
    import tempfile
    with tempfile.TemporaryDirectory() as scratch:
        _sign(app / "Contents" / "PlugIns" / f"{EXTENSION_NAME}.appex", EXTENSION_ENTITLEMENTS, identity,
              Path(scratch), notarized)
        _sign(app, APP_ENTITLEMENTS, identity, Path(scratch), notarized)


def default_icon() -> Any:
    """The watermelon's face, for the extension's icons, where the pictures can be drawn here (Pillow); else None."""
    import tempfile
    try:
        from ..agent.character.manager import CharacterManager
        from ..common.paths import resource_path
        from ..ui.tray import icon_image
    except Exception:
        return None
    with tempfile.TemporaryDirectory() as none_installed:
        try:
            characters = CharacterManager(builtin_dir=resource_path("resources", "characters"),
                                          installed_dir=Path(none_installed))
            return icon_image(characters, "watermelon", 512)
        except Exception:
            return None


def build(out_dir: Path, version: str, icon: Any = None, identity: str = "-") -> Path:
    """`WaterMelon for Safari.app`, made in `out_dir` from the extension's sources: its app extension holding the
    extension's files (browser_extension.write_flavor "safari") and the handler, both signed (`identity`: "-" ad
    hoc, else a Developer ID's name). Needs a Mac with the command line tools (xcrun swiftc, lipo, codesign)."""
    import tempfile
    from . import browser_extension
    out_dir = Path(out_dir)
    app = out_dir / f"{APP_NAME}.app"
    if app.exists():
        shutil.rmtree(app)
    appex = app / "Contents" / "PlugIns" / f"{EXTENSION_NAME}.appex"
    short = browser_extension.EXTENSION_VERSION
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        browser_extension.write_flavor(appex / "Contents" / "Resources", "safari", icon)
        _compile([source() / "Handler.swift"], appex / "Contents" / "MacOS" / EXTENSION_EXECUTABLE, work, True)
        _plist(appex / "Contents" / "Info.plist", {
            "CFBundleDevelopmentRegion": "en", "CFBundleIdentifier": EXTENSION_ID,
            "CFBundleExecutable": EXTENSION_EXECUTABLE, "CFBundleName": EXTENSION_NAME,
            "CFBundleDisplayName": "Personal Agent WaterMelon", "CFBundlePackageType": "XPC!",
            "CFBundleShortVersionString": short, "CFBundleVersion": short,
            "CFBundleInfoDictionaryVersion": "6.0", "CFBundleSupportedPlatforms": ["MacOSX"],
            "LSMinimumSystemVersion": MACOS_LEAST,
            "NSHumanReadableDescription": browser_extension.WORDS["en"]["description"],
            "NSExtension": {"NSExtensionPointIdentifier": "com.apple.Safari.web-extension",
                            "NSExtensionPrincipalClass": "SafariWebExtensionHandler"}})
        _compile([source() / "App.swift"], app / "Contents" / "MacOS" / APP_EXECUTABLE, work, False)
        _plist(app / "Contents" / "Info.plist", {
            "CFBundleDevelopmentRegion": "en", "CFBundleIdentifier": APP_ID,
            "CFBundleExecutable": APP_EXECUTABLE, "CFBundleName": APP_NAME, "CFBundleDisplayName": APP_NAME,
            "CFBundlePackageType": "APPL", "CFBundleShortVersionString": short,
            "CFBundleVersion": short, "CFBundleInfoDictionaryVersion": "6.0",
            "CFBundleSupportedPlatforms": ["MacOSX"], "LSMinimumSystemVersion": MACOS_LEAST,
            "LSApplicationCategoryType": "public.app-category.productivity", "LSUIElement": True,
            "WMExtensionIdentifier": EXTENSION_ID, "NSHumanReadableCopyright": f"Personal Agent WaterMelon {version}"})
        # Inside out: the app extension, then the application around it.
        _sign(appex, EXTENSION_ENTITLEMENTS, identity, work)
        _sign(app, APP_ENTITLEMENTS, identity, work)
    return app


__all__ = ["build", "sign", "write_link", "link_file", "installed_app", "open_settings", "has_source",
           "default_icon", "APP_NAME", "APP_ID", "EXTENSION_ID", "NESTED"]
