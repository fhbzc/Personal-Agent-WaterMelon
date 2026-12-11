"""A PICTURE OF THE USER'S WINDOW, WHEN THE CHAT OR DELEGATE WORK IS OPENED (the user, 2026-11-04:
"按下chat的时候，或者delegate work自动生成一张当前屏幕的截屏给模型做context (文字也要给,
In case模型读不了图)。 如果屏幕和之前一样就复用", "截屏context在后台，不需要显示").

Taken at once on the press, before the bubble or the box covers anything; what is
slow - reading its words, the check for a password, the file - goes on behind it.
The words go too, for a model that sees no pictures. A screen as it was last time
is the same picture: nothing is read or written again.

THAT WINDOW ALONE, NOT THE SCREEN (the user agreed, 2026-11-04): a window kept from
being read could stand beside the one in front, and the list is asked of that one.
THE WHOLE SCREEN NOW, WHERE IT CAN BE (the user, 2026-11-08: "能给整个屏幕吗"): on Windows the whole
screen the window is on, with this application's windows and every window never read painted
grey where they show (platform_layer/windows.py, `blank_windows`); elsewhere the window, as before.
Never with activity monitoring or the pictures switched off (Settings), of a window
excluded from being read, and never one whose words, as far as they can be read
here, hold a password or a code: that one is dropped whole.

Kept in the workspace, among the references, so that a run can read it, and let
go of after the newest `KEEP` are there.
"""

from __future__ import annotations

import base64
import hashlib
import io
import logging
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

log = logging.getLogger(__name__)

#: The longest side given to a model; how many are kept.
LARGEST_SIDE, KEEP = 2000, 20
#: How much two screens may differ and still be one, out of 255 on a small copy:
#: a clock in the taskbar, not a line of text changed.
SAME_BELOW = 0.35
SMALL = (240, 135)
#: How long a message waits for what is behind it, in seconds; past it, none goes.
WAIT_SECONDS = 4.0
#: THE WHOLE SCREEN'S WORDS TAKE LONGER (the user, 2026-11-08: "chat里没显示这个图" - measured: a
#: whole screen read in 5.7 s here, a window in 1.6 s, and every message went past 4 s with none):
#: what a message waits for its picture - its words read, to see that no password is in it.
WAIT_FOR_A_MESSAGE = 12.0
#: THE CHAT'S, NOT READ (the user, 2026-11-08: "chat的这个可以跳过。不需要识别"): taken and kept, no
#: words read and no password looked for - what a chat message waits for it then.
WAIT_UNREAD = 4.0


def _small(image: Any) -> Any:
    return image.convert("L").resize(SMALL)


def same_screen(one: Any, other: Any) -> bool:
    from PIL import ImageChops, ImageStat
    return ImageStat.Stat(ImageChops.difference(one, other)).mean[0] < SAME_BELOW


def block(path: Any) -> Optional[Dict[str, str]]:
    """A picture as a model is given it - or None, where it cannot be read."""
    try:
        from PIL import Image
        with Image.open(path) as found:
            picture = found.convert("RGB")
        picture.thumbnail((LARGEST_SIDE, LARGEST_SIDE))
        out = io.BytesIO()
        picture.save(out, "JPEG", quality=85)
        return {"media_type": "image/jpeg", "data": base64.b64encode(out.getvalue()).decode("ascii")}
    except Exception:
        log.debug("a picture could not be read for the model", exc_info=True)
        return None


def pointer_said(pointer: Any) -> str:
    """Where the mouse pointer is in a picture, in words a model can find it by: "" when not on it."""
    try:
        x, y, width, height = (int(one) for one in pointer)
    except (TypeError, ValueError):
        return ""
    if width <= 0 or height <= 0:
        return ""
    across, down = round(100 * x / width), round(100 * y / height)
    return (f"at {across}% across and {down}% down the picture (pixel {x}, {y} of {width}x{height}), "
            f"drawn there as a white arrow")


class FrontPictures:
    """The latest picture of the screen."""

    def __init__(self, config: Any, activity: Any, folder: Optional[Path],
                 front: Callable[[], Dict[str, str]],
                 read_words: Optional[Callable[[Any], str]] = None) -> None:
        self.config = config
        self.activity = activity
        self.folder = Path(folder) if folder else None
        self.front = front
        self.read_words = read_words
        self._done = threading.Event()
        self._done.set()
        self._shot: Dict[str, Any] = {}
        #: The last one kept, and its small copy, to tell the same screen by.
        self._kept: Dict[str, Any] = {}
        self._small: Any = None
        #: GIVEN WITH A MESSAGE ALREADY: the next message takes the screen again (the user,
        #: 2026-11-08: "在chat里问第二句话的时候，就没有input screen了").
        self.used = False
        #: Why the last one did not go, in words.
        self.why = ""

    def _on(self) -> bool:
        return (self.folder is not None and self.activity is not None
                and bool(self.config.get("listener_enabled", True))
                and bool(self.config.get("listener_screenshots_enabled", True)))

    def _excluded(self, said: Dict[str, str]) -> bool:
        haystack = f"{said.get('application', '')} {said.get('title', '')}".lower()
        return any(one.strip() and one.strip().lower() in haystack
                   for one in self.config.lines("listener_screen_excluded_applications"))

    def take(self, words: bool = True) -> None:
        """The press: the screen now. Only the grab is done here - where what a window
        draws can be asked of it, not even that (the user, 2026-11-04: Chat opened with a
        catch): nothing opened after it can be in that, so nothing need wait for it.
        `words`: its words read, and a picture with a password dropped - not the chat's
        (the user, 2026-11-08), whose picture goes as it was taken."""
        self._reading = bool(words)
        self._shot = {}
        self._ever_taken = True
        self.used = False
        self.why = ""
        if not self._on():
            return
        # NONE AT ALL, NOT ONE PAINTED OVER (the user, 2026-11-12: "隐私文件打开就整屏不截 ... private
        # mode打开也是不截图"), and the chat says why ("加个注释").
        from ..common.privacy_folders import why_no_picture
        held = why_no_picture(self.config)
        if held:
            self.why = held
            return
        if callable(getattr(self.activity, "user_screen_image", None)) \
                and self.config.get("front_picture_whole_screen", True):
            # THE WHOLE SCREEN (the user, 2026-11-08: "能给整个屏幕吗"), taken at once: this
            # application's windows and those never read painted over, whatever stands there.
            self._done = done = threading.Event()
            threading.Thread(target=self._screen_and_kept, args=(done,), name="front-picture",
                             daemon=True).start()
            return
        if getattr(self.activity, "draws_windows", False) is True:
            self._done = done = threading.Event()
            threading.Thread(target=self._drawn_and_kept, args=(done,), name="front-picture",
                             daemon=True).start()
            return
        try:
            image = self.activity.user_window_image()
        except Exception:
            log.debug("the screen could not be taken", exc_info=True)
            image = None
        if image is None:
            return
        self._done = done = threading.Event()
        threading.Thread(target=self._keep, args=(image, done), name="front-picture",
                         daemon=True).start()

    def _screen_and_kept(self, done: threading.Event) -> None:
        try:
            title = str((self.front() or {}).get("title") or "")
            image = self.activity.user_screen_image(
                title=title, hidden=lambda application, name: self._excluded(
                    {"application": application, "title": name}))
        except Exception:
            log.debug("the screen could not be taken", exc_info=True)
            image = None
        if image is None:
            done.set()
            return
        self._keep(image, done)

    def _drawn_and_kept(self, done: threading.Event) -> None:
        try:
            title = str((self.front() or {}).get("title") or "")
            image = self.activity.user_window_image(itself_only=True, title=title)
        except Exception:
            log.debug("the window could not be taken", exc_info=True)
            image = None
        if image is None:
            done.set()
            return
        self._keep(image, done)

    def _keep(self, image: Any, done: threading.Event) -> None:
        try:
            said = self.front() or {}
            if self._excluded(said):
                self.why = "the window in front is one never read"
            else:
                self._shot = self._kept_of(image, said)
                if not self._shot:
                    self.why = "something like a password was on it"
        except Exception:
            log.info("the screen's picture could not be kept", exc_info=True)
        finally:
            done.set()

    def again_for_a_message(self, words: Optional[bool] = None) -> None:
        """For a message after the first, the screen taken again now - AND FOR THE FIRST, WHEN NOTHING WAS TAKEN FOR IT (the
        user, 2026-11-17: "chat还是没有发图好像" - the side panel presses nothing first, as the bubble's keys did: the first
        message after each start went with no picture at all)."""
        if self.used or not getattr(self, "_ever_taken", False):
            self.take(words=getattr(self, "_reading", True) if words is None else bool(words))

    def _words_of(self, image: Any) -> str:
        if self.read_words is not None:
            return str(self.read_words(image) or "")
        from ..runtime import documents
        return str(documents.ocr_picture(image.copy()) or "")

    def _held_back(self, words: str) -> bool:
        if not words or not self.config.get("listener_hide_credentials", True):
            return False
        from ..common.credentials_guard import hide_credentials
        return hide_credentials(words) != words

    def _kept_of(self, image: Any, said: Dict[str, str]) -> Dict[str, Any]:
        small = _small(image)
        # WHERE THE MOUSE POINTER WAS, drawn on it (platform_layer/screen_picture.py) - said in words too
        # (the user, 2026-11-13: "你要能截取我的鼠标位置"); the pointer moved, not the same picture.
        pointer = pointer_said(getattr(image, "info", {}).get("pointer"))
        if self._small is not None and self._kept and same_screen(small, self._small) \
                and self._kept.get("pointer", "") == pointer and Path(self._kept["path"]).is_file():
            return dict(self._kept, title=said.get("title", ""))
        reading = getattr(self, "_reading", True)
        words = self._words_of(image) if reading else ""
        if reading and self._held_back(words):
            self._small, self._kept = None, {}
            return {}
        picture = image.convert("RGB")
        picture.thumbnail((LARGEST_SIDE, LARGEST_SIDE))
        self.folder.mkdir(parents=True, exist_ok=True)
        path = self.folder / (hashlib.sha1(picture.tobytes()).hexdigest()[:20] + ".jpg")
        picture.save(path, "JPEG", quality=85)
        self._let_go_of_old()
        self._small = small
        self._kept = {"path": str(path), "words": words.strip(), "title": said.get("title", ""),
                      **({"pointer": pointer} if pointer else {})}
        return dict(self._kept)

    def _let_go_of_old(self) -> None:
        pictures = sorted(self.folder.glob("*.jpg"), key=lambda one: one.stat().st_mtime,
                          reverse=True)
        for one in pictures[KEEP:]:
            try:
                one.unlink()
            except OSError:
                log.debug("an old picture of the screen could not be let go of", exc_info=True)

    def for_a_message(self, title: str = "", wait: float = WAIT_FOR_A_MESSAGE,
                      words: Optional[bool] = None) -> Dict[str, Any]:
        """The picture to go with a message: the one taken on the press for the first; for each
        after it, the screen taken again now - the same screen being the same picture.
        `words`: False for the chat's - never read (the user, 2026-11-08: "chat的这个可以跳过。不需要识别"), however the
        panel was opened (2026-11-25: the panel opened from its edge, not the chat's press, read the whole screen's words
        first - five seconds and more before the picture went with the message); None: as the last press said."""
        self.again_for_a_message(words)
        if not getattr(self, "_reading", True) and wait == WAIT_FOR_A_MESSAGE:
            wait = WAIT_UNREAD                   # nothing read: it is ready at once
        shot = self.latest(title=title, wait=wait)
        if not shot and not self._done.is_set() and not self.why:
            self.why = "it could not be checked in time"
        self.used = True
        return shot

    def checked_later(self, shot: Dict[str, Any]) -> Callable[..., Dict[str, Any]]:
        """SHOWN FIRST, READ AFTER (the user, 2026-11-25: "你可以做OCR, 先把照片显示出来再OCR呗"): the chat's picture goes to
        the user's own bubble at once, untouched by reading; its words are read and looked through for a password or a
        code meanwhile, here - and a model is given it only once that is done (agent/two_speed.py `_cleared`). The
        answer, waited for up to `seconds`: {"held": bool, "why": str, "words": str} - held when a password or a code
        is in it, or it could not be read in time. Read once, however often asked."""
        path = str(shot.get("path") or "")
        if not path or not self.config.get("listener_hide_credentials", True):
            return lambda seconds=0.0: {"held": False, "why": "", "words": str(shot.get("words") or "")}
        result: Dict[str, Any] = {}
        done = threading.Event()

        def read() -> None:
            try:
                from PIL import Image
                with Image.open(path) as found:
                    words = self._words_of(found.convert("RGB"))
                held = self._held_back(words)
                result.update(held=held, words="" if held else words,
                              why="a password or a code was on the screen" if held else "")
            except Exception:
                log.info("the chat's picture could not be read", exc_info=True)
                result.update(held=False, words="", why="")
            finally:
                done.set()
        threading.Thread(target=read, name="front-picture-read", daemon=True).start()

        def wait(seconds: float = WAIT_FOR_A_MESSAGE) -> Dict[str, Any]:
            if not done.wait(max(0.0, float(seconds))):
                return {"held": True, "why": "it could not be checked in time", "words": ""}
            return dict(result)
        return wait

    #: THE SCREEN AS THE USER MARKED IT UP (ui/annotate.py; the user, 2026-11-22: "模型能在读屏幕的时候看到标注的内容"): the
    #: picture the agent is given for the screen this long after, while the same window is in front.
    MARKED_KEEP_SECONDS = 600

    def mark_up(self, path: str, title: str, said: str) -> None:
        import time as _time
        self.marked = {"path": str(path), "title": str(title or ""), "words": said, "at": _time.time()}

    def latest(self, title: str = "", wait: float = WAIT_SECONDS) -> Dict[str, Any]:
        """The picture of the last press: {"path", "words", "title"} - {} when
        there is none, it is not ready, or `title` says the user has moved on."""
        import time as _time
        # WHILE THE SCREEN IS BEING MARKED UP: the picture with the marks on it, as they are now (ui/annotate.py).
        marking = getattr(self, "marking", None)
        if callable(marking):
            try:
                live = marking()
            except Exception:
                live = None
            if live:
                return {"path": live[0], "title": title,
                        "words": "[THE USER IS MARKING UP THIS SCREEN for you: " + str(live[1] or "") + "]"}
        marked = getattr(self, "marked", None) or {}
        if marked and _time.time() - float(marked.get("at") or 0) < self.MARKED_KEEP_SECONDS \
                and (not title or not marked.get("title") or marked["title"] == title):
            return {"path": marked["path"], "title": marked.get("title") or title,
                    "words": "[THE USER MARKED UP THIS SCREEN for you: " + str(marked.get("words") or "") + "]"}
        if not self._done.wait(wait):
            return {}
        shot = dict(self._shot)
        return shot if shot and (not title or shot.get("title") == title) else {}

    def blocks(self, shot: Dict[str, Any]) -> List[Dict[str, str]]:
        said = block(shot["path"]) if shot.get("path") else None
        return [said] if said else []


__all__ = ["FrontPictures", "block", "same_screen", "KEEP", "WAIT_SECONDS"]
