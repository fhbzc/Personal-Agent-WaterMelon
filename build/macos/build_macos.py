"""macOS release build (sections 99, 103, 105).

Produces ``dist/macos/Personal Agent WaterMelon.app`` and, when ``hdiutil`` is available,
``dist/macos/PersonalAgentWaterMelon.dmg``. THE .DMG ALONE (the user, 2026-11-05): dragged in, the
application is the user's and can replace itself; a .pkg's belongs to the system, and could only
tell of an update. It starts when the user signs in unless Settings > General says not.

The bundle declares the permissions the agent actually needs - Apple Events for
active-application detection, accessibility usage, notifications - instead of
assuming they are already granted.  Code signing, hardened runtime and
notarization run when signing identities are provided through the environment.
"""

from __future__ import annotations

import os
import plistlib
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from build.common import (  # noqa: E402
    FILE_NAME,
    APP_ID,
    APP_NAME,
    BuildError,
    __version__,
    dist_dir,
    ensure_pyinstaller,
    prepare_assets,
    publish_file,
    publish_tree,
    pyinstaller_command,
    remove_tree,
    require_native_platform,
    run,
    staging_dir,
    which,
    write_build_manifest,
)

TARGET = "macos"
BUNDLE_NAME = APP_NAME
#: The application as it was named before (to 1.0.0): replaced by this one.
HERE = Path(__file__).resolve().parent

USAGE_DESCRIPTIONS = {
    "NSAppleEventsUsageDescription":
        f"{APP_NAME} reads which application is in the foreground so it can describe your "
        "activity back to you. You can switch activity monitoring off in Settings.",
    "NSSystemAdministrationUsageDescription":
        f"{APP_NAME} observes application usage to build your personal activity overview.",
    "NSDesktopFolderUsageDescription":
        f"{APP_NAME} monitors the folders you choose for file activity.",
    "NSDocumentsFolderUsageDescription":
        f"{APP_NAME} reads and writes files in the workspace you authorize.",
    "NSDownloadsFolderUsageDescription":
        f"{APP_NAME} monitors the folders you choose for file activity.",
}


def bundle_path() -> Path:
    return dist_dir(TARGET) / f"{BUNDLE_NAME}.app"


def bundle_version(version: str = __version__) -> str:
    """The version as the bundle says it: its first three numbers (the user, 2026-11-16, choosing "更稳的"
    for 0.3.7.1 - Apple asks for three, and only the tag's run is notarized, too late to find out)."""
    return ".".join((version.split(".") + ["0", "0", "0"])[:3])


def build_bundle() -> Path:
    """Package into a staging directory, then publish the finished bundle."""
    staging = staging_dir(TARGET)
    command = pyinstaller_command(
        TARGET,
        name=BUNDLE_NAME,
        windowed=True,
        icon=HERE / "app.icns",
        extra=["--osx-bundle-identifier", APP_ID],
        distpath=staging,
    )
    run(command)
    staged = staging / f"{BUNDLE_NAME}.app"
    if not staged.exists():
        raise BuildError(f"PyInstaller did not produce {staged}")
    app = publish_tree(staged, bundle_path())
    remove_tree(staging, description="staging directory")
    return app


def patch_info_plist(app: Path) -> None:
    """Version metadata and permission declarations (sections 99, 105)."""
    plist_path = app / "Contents" / "Info.plist"
    if not plist_path.exists():
        raise BuildError(f"missing {plist_path}")
    with plist_path.open("rb") as handle:
        info = plistlib.load(handle)
    info.update(
        {
            # The menu bar's name; the bundle's folder keeps the 1.0.0 name,
            # so an upgrade replaces it in place.
            "CFBundleName": APP_NAME,
            "CFBundleDisplayName": APP_NAME,
            "CFBundleIdentifier": APP_ID,
            # Three numbers, as Apple asks: a fix of a version (0.3.7.1) is
            # shown as the version it fixes. The updater reads the
            # application's own version, never these.
            "CFBundleShortVersionString": bundle_version(),
            "CFBundleVersion": bundle_version(),
            "LSMinimumSystemVersion": "11.0",
            "LSApplicationCategoryType": "public.app-category.productivity",
            "NSHighResolutionCapable": True,
            # The desktop character is an accessory window, not a dock app.
            "LSUIElement": False,
            **USAGE_DESCRIPTIONS,
        }
    )
    with plist_path.open("wb") as handle:
        plistlib.dump(info, handle)
    print(f"Info.plist updated: {plist_path}")


def nested_safari(app: Path) -> Path:
    """Where the Safari extension's application is inside the agent's (platform_layer/safari_extension.py)."""
    from personalized_agent.platform_layer import safari_extension
    return app.joinpath(*safari_extension.NESTED) / f"{safari_extension.APP_NAME}.app"


def nest_safari(app: Path) -> Path | None:
    """THE SAFARI EXTENSION IN THE SAME DOWNLOAD (the user, 2026-12-21: "正式发布...跟 Mac 安装包一起发"): its
    application made from the sources and put inside the agent's, signed with it below (`_signed`). Without its
    sources or Swift, the application goes without it, said so."""
    from personalized_agent.platform_layer import safari_extension
    if not safari_extension.has_source():
        print("note: the Safari extension's sources are not here - the application goes without it.")
        return None
    if not which("xcrun"):
        print("note: xcrun not found - the application goes without the Safari extension.")
        return None
    made = safari_extension.build(nested_safari(app).parent, __version__, safari_extension.default_icon(), "-")
    print(f"Safari extension: {made}")
    return made


def _signed(app: Path, command: list, identity: str, notarized: bool) -> None:
    """`command` (codesign's, without --deep, the application last) run over the whole application; then the Safari
    extension's application inside signed again, each part with its own entitlements (--deep gave them the outer
    one's), and the application around it signed again (not --deep), so its seal holds theirs."""
    from personalized_agent.platform_layer import safari_extension
    run(command[:2] + ["--deep"] + command[2:])
    nested = nested_safari(app)
    if nested.exists():
        safari_extension.sign(nested, identity, notarized)
        run(command)


def sign_and_notarize(app: Path) -> None:
    identity = os.environ.get("MACOS_SIGN_IDENTITY")
    if not identity:
        # SIGNED AGAIN ALL THE SAME, by no one. PyInstaller signs the bundle
        # as it makes it, and the Info.plist written above no longer matches
        # that signature. macOS then refuses the application its keychain
        # (error -67030, "make sure executable is signed") - and the agent
        # quit on start, its identity key unstored, before its window or
        # its menu-bar icon appeared.
        print("note: MACOS_SIGN_IDENTITY is not set - signing ad hoc, no notarization.")
        _signed(app, ["codesign", "--force", "--sign", "-", str(app)], "-", False)
        run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app)])
        return
    profile = os.environ.get("MACOS_NOTARY_PROFILE")
    if not profile:
        # THE PROJECT'S OWN CERTIFICATE, not Apple's: nothing to notarize,
        # and Apple's time-stamp service stamps only Apple's. What it gives
        # is one identity from version to version. macOS keeps what was
        # allowed (Accessibility, Screen Recording) against the signature;
        # signed ad hoc, each version was another program, and an update
        # left the switches on in System Settings and the agent not allowed.
        print("note: MACOS_NOTARY_PROFILE is not set - signed, not notarized.")
        _signed(app, ["codesign", "--force", "--timestamp=none", "--sign", identity, str(app)], identity, False)
        run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app)])
        return
    entitlements = HERE / "entitlements.plist"
    _signed(app, [
        "codesign", "--force", "--timestamp",
        "--options", "runtime",
        "--entitlements", str(entitlements),
        "--sign", identity, str(app),
    ], identity, True)
    run(["codesign", "--verify", "--deep", "--strict", "--verbose=2", str(app)])
    archive = dist_dir(TARGET) / "notarize.zip"
    run(["ditto", "-c", "-k", "--keepParent", str(app), str(archive)])
    notarize(archive)
    run(["xcrun", "stapler", "staple", str(app)])
    archive.unlink(missing_ok=True)


def _notary_args() -> list:
    """How notarytool finds the credentials: the profile stored, and the
    keychain it was stored in when that is not the user's own (CI's)."""
    args = ["--keychain-profile", os.environ["MACOS_NOTARY_PROFILE"]]
    keychain = os.environ.get("MACOS_NOTARY_KEYCHAIN")
    return args + (["--keychain", keychain] if keychain else [])


#: How long a submission is waited for, how often it is asked after, and
#: how many asks in a row may fail on the network before it is given up.
NOTARY_WAIT_SECONDS = 3 * 3600
NOTARY_ASK_EVERY = 30
NOTARY_FAILED_ASKS = 40


def _notarytool(args: list):
    """`xcrun notarytool <args> --output-format json`: what it said, parsed
    ({} when it said nothing that reads), and the process."""
    import json
    import subprocess
    done = subprocess.run(["xcrun", "notarytool", *args, *_notary_args(),
                           "--output-format", "json"], capture_output=True, text=True)
    try:
        said = json.loads(done.stdout or "{}")
    except ValueError:
        said = {}
    return (said if isinstance(said, dict) else {}), done


def notarize(path: Path) -> None:
    """`path` sent to Apple's notary service and waited for - PATIENTLY: the
    submission sent again when the sending failed (three times), then its
    status asked every NOTARY_ASK_EVERY seconds for up to NOTARY_WAIT_SECONDS,
    an ask that fails on the network asked again (a submission's first
    notarization can take an hour, and a moment offline broke the one long
    wait before). Not accepted, what Apple found is printed - each file it
    refused, and why - and the build fails: a release that would not open
    without a warning is not made."""
    import subprocess
    import time
    said, done = {}, None
    for attempt in range(3):
        said, done = _notarytool(["submit", str(path)])
        if said.get("id"):
            break
        print(f"notarytool submit failed (try {attempt + 1}): {done.stderr.strip()[-500:]}",
              file=sys.stderr)
        time.sleep(30)
    submission = str(said.get("id") or "")
    if not submission:
        raise SystemExit(f"{path.name} could not be sent for notarization")
    print(f"{path.name}: submitted for notarization as {submission}", flush=True)
    started, failed, status = time.monotonic(), 0, ""
    while time.monotonic() - started < NOTARY_WAIT_SECONDS:
        time.sleep(NOTARY_ASK_EVERY)
        said, done = _notarytool(["info", submission])
        status = str(said.get("status") or "")
        if not status:
            failed += 1
            print(f"{path.name}: status not read ({failed} in a row): "
                  f"{done.stderr.strip()[-300:]}", file=sys.stderr, flush=True)
            if failed >= NOTARY_FAILED_ASKS:
                break
            continue
        failed = 0
        minutes = (time.monotonic() - started) / 60
        print(f"{path.name}: {status} after {minutes:.0f} min", flush=True)
        if status != "In Progress":
            break
    if status != "Accepted":
        subprocess.run(["xcrun", "notarytool", "log", submission, *_notary_args()])
        raise SystemExit(f"notarization of {path.name} was not accepted: "
                         f"{status or 'its status could not be read'}")


def notarized(path: Path) -> bool:
    """The .dmg notarized and its ticket stapled, when Apple's
    Developer ID signs it (MACOS_NOTARY_PROFILE set): one opened from a
    download is not stopped by Gatekeeper, with the network off too."""
    if not os.environ.get("MACOS_NOTARY_PROFILE") or not path.exists():
        return False
    notarize(path)
    run(["xcrun", "stapler", "staple", str(path)])
    return True


def build_dmg(app: Path) -> Path | None:
    if not which("hdiutil"):
        print("note: hdiutil not found - skipping the .dmg.")
        return None
    staging = staging_dir(TARGET)
    dmg_staging = staging / "dmg-contents"
    dmg_staging.mkdir(parents=True)
    dmg = staging / f"{FILE_NAME}.dmg"
    shutil.copytree(app, dmg_staging / app.name, symlinks=True)
    os.symlink("/Applications", dmg_staging / "Applications")
    run([
        "hdiutil", "create", "-volname", APP_NAME, "-srcfolder", str(dmg_staging),
        "-ov", "-format", "UDZO", str(dmg),
    ])
    if not dmg.exists():
        return None
    identity = os.environ.get("MACOS_SIGN_IDENTITY")
    if identity and os.environ.get("MACOS_NOTARY_PROFILE"):
        run(["codesign", "--force", "--timestamp", "--sign", identity, str(dmg)])
        notarized(dmg)
    published = publish_file(dmg, dist_dir(TARGET) / f"{FILE_NAME}.dmg")
    remove_tree(staging, description="staging directory")
    return published


def build() -> int:
    require_native_platform(TARGET)
    ensure_pyinstaller()
    prepare_assets()
    app = build_bundle()
    patch_info_plist(app)
    nest_safari(app)
    sign_and_notarize(app)
    artifacts = [app]
    dmg = build_dmg(app)
    if dmg:
        artifacts.append(dmg)
    write_build_manifest(TARGET, artifacts)
    print("\nmacOS build complete:")
    for artifact in artifacts:
        print(f"  {artifact}")
    return 0


def main() -> int:
    return build()


if __name__ == "__main__":
    raise SystemExit(main())
