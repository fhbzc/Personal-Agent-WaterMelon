"""The agent's icon in the notification area, beside the clock.

While the agent runs it sits there, as a chat or sync application's does:
its face - the idle frame of the character the user chose - and a menu.
A click brings the side panel in (the main panel where there is none); the
menu is MAIN PANEL AND QUIT ONLY (the user, 2026-11-23: "右键只有退出按钮和Main panel
按钮(进入那个overview), 其它都取消" - the avatar, never shown now, had them; they are here).
On a Mac it is the menu bar's icon, with the same two.

Optional, like everything that needs a package: without pystray (or on a
desktop with no notification area) the agent runs as before, without it,
and says so once in the log.

THE TRAY RUNS ON ITS OWN THREAD and Tk may only be touched from the thread
that made it - so nothing here touches a window. Every menu item is handed
to the desktop's queue, which its own thread drains.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Callable, Optional

from ..version import APP_NAME

log = logging.getLogger(__name__)

try:                                   # pragma: no cover - depends on install
    import pystray
    from PIL import Image, ImageDraw
    TRAY_AVAILABLE = True
except Exception:                      # pragma: no cover - degrade quietly
    pystray = None
    Image = ImageDraw = None
    TRAY_AVAILABLE = False

#: The icon's size: drawn larger and scaled down by the system.
ICON_SIZE = 64
#: Room left round the avatar in its icon, as a share of the icon: none -
#: the melon fills its square, as large as other programs' icons.
ICON_MARGIN = 0.0


def fitted(image: Any, size: int = ICON_SIZE) -> Any:
    """The avatar as an icon: cut to what is drawn - a frame is mostly empty
    round the figure, which made the icon smaller than others - and set in
    the middle of a square, `size` across."""
    box = image.getbbox()
    if box:
        image = image.crop(box)
    edge = max(image.width, image.height)
    room = int(round(edge * ICON_MARGIN / (1 - 2 * ICON_MARGIN)))
    square = Image.new("RGBA", (edge + 2 * room, edge + 2 * room), (0, 0, 0, 0))
    square.paste(image, ((square.width - image.width) // 2,
                         (square.height - image.height) // 2), image)
    return square.resize((size, size), Image.LANCZOS)


def icon_image(characters: Any, name: str, size: int = ICON_SIZE) -> Any:
    """The face of the chosen character, for the icon - its first idle
    frame, cut to the figure - or a plain disc in the agent's blue when
    there is none."""
    if Image is None:
        return None
    package = None
    try:
        package = characters.get(name) or characters.get("watermelon")
    except Exception:
        package = None
    # One drawn live is drawn for the icon too, at its size: sharp at any.
    from ..agent.character.manager import drawn_live
    art = drawn_live(package)
    if art is not None:
        try:
            scale = max(1, min(8, -(-size // 128)))
            return fitted(art.Watermelon(scale=scale, package=package.get("path")).icon(), size)
        except Exception:
            log.debug("could not draw the avatar for its icon", exc_info=True)
    frames = ((package or {}).get("frames") or {})
    for state in ("idle", *frames):
        for path in frames.get(state) or []:
            try:
                with Image.open(path) as frame:
                    return fitted(frame.convert("RGBA"), size)
            except Exception:
                continue
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    ImageDraw.Draw(image).ellipse((2, 2, size - 2, size - 2), fill=(61, 107, 229, 255))
    return image


def tooltip(app: Any) -> str:
    """The tray icon's words: the avatar's name - and, when it is not the
    standard one, the data folder, so it is plain which agent this is."""
    name = (app.avatar_name() if hasattr(app, "avatar_name") else "") or APP_NAME
    try:
        from ..common.paths import default_root
        root = getattr(app, "root", None)
        if root is not None and Path(root).resolve() != default_root().resolve():
            return f"{name} ({root})"[:127]
    except Exception:          # pragma: no cover - cosmetic
        pass
    return name


class Tray:
    """The notification-area icon of one running desktop agent."""

    def __init__(self, desktop: Any) -> None:
        self.desktop = desktop
        self.config = desktop.config
        self.icon: Optional[Any] = None

    # -- what the menu does: each handed to the window thread ----------------
    def _later(self, work: Callable[[], None]) -> Callable[..., None]:
        def run(*_args: Any) -> None:
            # SAID (the user, 2026-12-16: two crashes, each seconds after the hidden icons were opened -
            # common/last_moments.py): which of the tray's was clicked.
            what = getattr(work, "__name__", "?")
            log.info("the tray's %s clicked", what)
            from ..common.last_moments import note
            note(f"the tray's {what} clicked")
            self.desktop.queue.put(("call", work))
        return run

    def _menu(self) -> Any:
        item, menu = pystray.MenuItem, pystray.Menu
        desktop = self.desktop
        # MAIN PANEL AND QUIT, NOTHING ELSE (the user, 2026-11-23): the main panel - the app's window at the Overview,
        # as the avatar's menu's Overview opened it - and the app's normal quit. In the display language, read each
        # time the menu opens.
        # A CLICK ON THE ICON ITSELF: the side panel in, or brought back - the main panel where there is none
        # (DesktopAgent.open_from_the_tray) - by an item never shown, the one a click does (pystray's default). On a
        # Mac's menu bar, and on a Linux tray that hands no clicks over, a click opens the menu instead.
        say = getattr(desktop, "_words", None) or (lambda text: text)

        def first(_item: Any) -> str:
            # Its words read as the menu is built, on the tray's thread: the menu opening (or a click), noted.
            from ..common.last_moments import note
            note("the tray's menu read")
            return say("Side panel")
        return menu(
            item(first, self._later(desktop.open_from_the_tray),
                 default=True, visible=False),
            item(lambda _item: say("Main panel"), self._later(desktop.open_main_panel)),
            item(lambda _item: say("Quit"), self._later(desktop.quit)),
        )

    # -- start and stop -------------------------------------------------------
    def start(self) -> bool:
        """Put the icon in the notification area. False when it cannot be."""
        if not TRAY_AVAILABLE or not self.config.get("tray_icon_enabled", True):
            if not TRAY_AVAILABLE:
                log.info("no notification-area icon: pystray is not installed")
            return False
        try:
            name = tooltip(self.desktop.app)
            self.icon = pystray.Icon(
                "personalized-agent",
                icon_image(self.desktop.app.characters,
                           str(self.config.get("character", "watermelon"))),
                name, menu=self._menu())
            if sys.platform == "darwin":
                # macOS keeps its menu bar on the main thread, which Tk's
                # loop owns: attached to it rather than run beside it.
                self.icon.run_detached()
            else:
                import threading
                threading.Thread(target=self.icon.run, name="tray",
                                 daemon=True).start()
            return True
        except Exception:      # pragma: no cover - no notification area
            log.info("no notification-area icon on this desktop", exc_info=True)
            self.icon = None
            return False

    def refresh(self) -> None:
        """The character changed: the icon wears its face too."""
        if self.icon is None:
            return
        try:
            self.icon.icon = icon_image(self.desktop.app.characters,
                                        str(self.config.get("character", "watermelon")))
            # Its name too, which is the avatar's.
            self.icon.title = tooltip(self.desktop.app)
            self.icon.update_menu()
        except Exception:      # pragma: no cover - cosmetic
            log.debug("could not refresh the tray icon", exc_info=True)

    def stop(self) -> None:
        if self.icon is None:
            return
        try:
            self.icon.stop()
        except Exception:      # pragma: no cover - already gone
            pass
        self.icon = None
