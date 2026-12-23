"""THE BROWSER EXTENSION'S PACKAGES FOR THE STORES (the user, 2026-11-02:
"在chrome和firefox上都release 这个extension").

    python -X utf8 scripts/package_extension.py [OUT_DIR]

Makes, in OUT_DIR (default dist/browser_extension):

    personal-agent-watermelon-chrome-edge-<version>.zip   Chrome Web Store, Edge Add-ons
    personal-agent-watermelon-firefox-<version>.zip       addons.mozilla.org
    icon-128.png                                          the store listing's icon

The same files the agent installs (platform_layer/browser_extension.py,
`package`): the Chromium one without its `key` - a store gives its own id,
which then goes in STORE_IDS so the agent's host answers it. Nothing is
uploaded: that is the user's, with their own developer accounts
(docs/browser-extension-stores.md).
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from personalized_agent.agent.character.manager import CharacterManager
    from personalized_agent.platform_layer import browser_extension
    from personalized_agent.ui.tray import icon_image
    from personalized_agent.version import __version__

    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist" / "browser_extension"
    out.mkdir(parents=True, exist_ok=True)
    builtin = ROOT / "personalized_agent" / "resources" / "characters"
    with tempfile.TemporaryDirectory() as none_installed:
        characters = CharacterManager(builtin_dir=builtin, installed_dir=Path(none_installed))
        icon = icon_image(characters, "watermelon", 128)
    made = browser_extension.package(out, __version__, icon)
    if icon is not None:
        icon.save(out / "icon-128.png")
    for flavor, path in made.items():
        print(f"{flavor}: {path}")
    print(f"icon: {out / 'icon-128.png'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
