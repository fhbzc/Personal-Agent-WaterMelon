"""A PAGE SLOW TO SAY WHAT IS IN VIEW, READ FROM PICTURES, LATER (the user, 2026-12-22: "我觉得你OCR不需要实时吧，这个
页面弄下来之后，你后台慢慢OCR, 然后把页面去重拼起来"; "读控件慢就走ocr").

A page of Edge's or Chrome's that took a second or more to say which of its words are in view - or is too long to ask
(platform_layer/window_text.py, SLOW_IN_VIEW_PROGRAMS) - is pictured instead, each time it is read: the picture its
window draws of itself, taken when the reading was allowed (verified in front, not private, not excluded). Its words
are read here, one picture after another, on a thread of their own, by the system's OCR (platform_layer/ocr.py;
RapidOCR on Windows, in a process of its own and below normal priority).

ONE VISIT OF A PAGE IS ONE SITTING: each picture's lines not already read on that visit are added to it (a paragraph
A+B, then B+C, comes to A+B+C), and it is written - as one `screen.text`, of the moment its first picture was taken,
its whole text with it - when the visit ends (the user moved on, `end_visit`), when enough is gathered, or when it
has been held HOLD_AT_MOST_SECONDS. While any of it waits, the summaries do not read past its first picture
(deferred_ocr.py `oldest_waiting`).

WHERE THE PICTURES WAIT (the user: "你可以内存里超过一定的就存disk, 到时候再load慢慢ocr就行了"): in memory, at most
IN_MEMORY; past that written to the agent's own cache folder (cache/page_ocr) as a PNG and what it was of, read back in
their turn and deleted once read. All of them at most MOST_BYTES and MOST_AGE_SECONDS old: past either the oldest is
let go and the log says so. What was still waiting when the agent closed is read when it starts again. A picture the
same as the one before it on that visit is not kept twice.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import logging
import os
import tempfile
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Optional

from ...common.events.models import parse_iso, utcnow
from .deferred_ocr import _hold, _release

log = logging.getLogger(__name__)

#: Pictures kept in memory, the newest; the ones before them wait on disk.
IN_MEMORY = 40
#: All the pictures waiting, on disk and in memory, at most this many bytes (as PNG) ...
MOST_BYTES = 500 * 1024 * 1024
#: ... and this old.
MOST_AGE_SECONDS = 24 * 3600.0

_tokens = itertools.count(1)


class _Picture:
    __slots__ = ("token", "visit", "meta", "image", "path", "size", "taken")

    def __init__(self, visit: str, meta: Dict[str, Any], image: Any = None, path: str = "",
                 size: int = 0) -> None:
        self.token = next(_tokens)
        self.visit = visit
        self.meta = meta
        self.image = image
        self.path = path
        self.size = int(size)
        self.taken = time.time()


class PageOcr:
    """Pictures of pages waiting for their words. `deliver(visit, meta, lines)` is told of each read - `lines` the
    lines of the picture top to bottom, None when it could not be read - and `deliver(visit, None, None)` when a visit
    ended and nothing of it waits."""

    def __init__(self, deliver: Callable[[str, Optional[Dict[str, Any]], Optional[List[str]]], None],
                 folder: Optional[Path] = None, read: Optional[Callable[[str], Optional[List[str]]]] = None) -> None:
        self.deliver = deliver
        self.folder = Path(folder) if folder else None
        self._read = read or _read_lines
        self._queue: Deque[Any] = deque()      # a _Picture, or ("end", visit)
        self._ready = threading.Condition()
        self._thread: Optional[threading.Thread] = None
        self._stopping = False
        self._last_print: Dict[str, str] = {}
        self.read_count = 0
        self.failed = 0
        self.let_go = 0
        self.same = 0
        self.most_seen = 0
        self._left_over()

    # -- in ----------------------------------------------------------------
    def put(self, visit: str, image: Any, meta: Dict[str, Any]) -> bool:
        """A picture of a page on its visit; False when it was the same as the one before it."""
        try:
            fingerprint = hashlib.sha1(image.convert("L").resize((160, 160)).tobytes()).hexdigest()
        except Exception:
            fingerprint = ""
        with self._ready:
            if self._stopping:
                return False
            if fingerprint and self._last_print.get(visit) == fingerprint:
                self.same += 1
                return False
            self._last_print[visit] = fingerprint
            while len(self._last_print) > 200:
                self._last_print.pop(next(iter(self._last_print)))
            picture = _Picture(visit, dict(meta), image=image)
            self._queue.append(picture)
            _hold(picture.token, parse_iso(str(meta.get("captured_at") or "")) or utcnow())
            self._spill()
            self._trim()
            waiting = sum(1 for one in self._queue if isinstance(one, _Picture))
            self.most_seen = max(self.most_seen, waiting)
            self._wake()
        return True

    def end_visit(self, visit: str) -> None:
        """The user moved on: once its pictures are read, the visit is written."""
        with self._ready:
            if self._stopping:
                return
            self._queue.append(("end", visit))
            self._wake()

    def _wake(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._work, name="page-ocr", daemon=True)
            self._thread.start()
        self._ready.notify()

    # -- memory, disk ------------------------------------------------------
    def _spill(self) -> None:
        """Past IN_MEMORY in memory, the oldest written to disk - without a folder (a test), let go."""
        held = [one for one in self._queue if isinstance(one, _Picture) and one.image is not None]
        for picture in held[:max(0, len(held) - IN_MEMORY)]:
            if self.folder is None:
                self._drop(picture, "no folder to keep it in")
                continue
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                path = self.folder / f"{int(picture.taken * 1000)}_{picture.token}.png"
                picture.image.save(path, "PNG")
                picture.meta["visit"] = picture.visit
                (path.with_suffix(".json")).write_text(json.dumps(picture.meta, ensure_ascii=False),
                                                       encoding="utf-8")
                picture.path, picture.size, picture.image = str(path), path.stat().st_size, None
            except Exception:
                log.info("a picture of a page could not be kept on disk", exc_info=True)
                self._drop(picture, "it could not be kept on disk")

    def _trim(self) -> None:
        """At most MOST_BYTES on disk and nothing older than MOST_AGE_SECONDS: the oldest let go."""
        now = time.time()
        pictures = [one for one in self._queue if isinstance(one, _Picture)]
        total = sum(one.size for one in pictures)
        for picture in pictures:
            if now - picture.taken > MOST_AGE_SECONDS:
                self._drop(picture, "it waited more than a day")
                total -= picture.size
            elif total > MOST_BYTES and picture.path:
                self._drop(picture, "the pictures waiting came to more than %d MB" % (MOST_BYTES // 2 ** 20))
                total -= picture.size

    def _drop(self, picture: _Picture, why: str) -> None:
        try:
            self._queue.remove(picture)
        except ValueError:
            pass
        self.let_go += 1
        log.info("a picture of a page was let go before it was read: %s", why)
        _forget(picture)
        _release(picture.token)

    def _left_over(self) -> None:
        """What still waited when the agent closed: read in its turn, each visit written after its pictures."""
        if self.folder is None or not self.folder.is_dir():
            return
        visits: List[str] = []
        for path in sorted(self.folder.glob("*.png")):
            try:
                meta = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
                picture = _Picture(str(meta.get("visit") or path.stem), meta, path=str(path),
                                   size=path.stat().st_size)
                picture.taken = path.stat().st_mtime
            except Exception:
                _forget_path(path)
                continue
            self._queue.append(picture)
            _hold(picture.token, parse_iso(str(meta.get("captured_at") or "")) or utcnow())
            if picture.visit not in visits:
                visits.append(picture.visit)
        for stray in self.folder.glob("*.json"):
            if not stray.with_suffix(".png").exists():
                _forget_path(stray)
        if visits:
            log.info("%d pictures of pages left from before, read now", len(self._queue))
            self._queue.extend(("end", visit) for visit in visits)
            with self._ready:
                self._trim()
                self._wake()

    # -- out ---------------------------------------------------------------
    def _work(self) -> None:
        while True:
            with self._ready:
                while not self._queue and not self._stopping:
                    self._ready.wait()
                if self._stopping:
                    return
                one = self._queue.popleft()
            if not isinstance(one, _Picture):
                try:
                    self.deliver(one[1], None, None)
                except Exception:
                    log.warning("a page read by OCR could not be written", exc_info=True)
                continue
            try:
                lines = self._read_picture(one)
                if lines is None:
                    self.failed += 1
                else:
                    self.read_count += 1
                self.deliver(one.visit, one.meta, lines)
            except Exception:
                log.warning("a picture of a page could not be taken in", exc_info=True)
            finally:
                _forget(one)
                _release(one.token)

    def _read_picture(self, picture: _Picture) -> Optional[List[str]]:
        if picture.path:
            return self._read(picture.path)
        handle, path = tempfile.mkstemp(prefix="pa-page-", suffix=".png")
        os.close(handle)
        try:
            picture.image.save(path, "PNG")
            return self._read(path)
        finally:
            try:
                os.remove(path)
            except OSError:
                pass

    def stop(self) -> None:
        """Stop reading; what waits on disk is read when the agent starts again, what waits in memory is kept there
        first."""
        with self._ready:
            self._stopping = True
            for one in list(self._queue):
                if isinstance(one, _Picture):
                    if one.image is not None and self.folder is not None:
                        try:
                            self.folder.mkdir(parents=True, exist_ok=True)
                            path = self.folder / f"{int(one.taken * 1000)}_{one.token}.png"
                            one.image.save(path, "PNG")
                            one.meta["visit"] = one.visit
                            path.with_suffix(".json").write_text(json.dumps(one.meta, ensure_ascii=False),
                                                                 encoding="utf-8")
                        except Exception:
                            log.info("a picture of a page could not be kept for later", exc_info=True)
                    _release(one.token)
            self._queue.clear()
            self._ready.notify_all()

    def status(self) -> Dict[str, Any]:
        with self._ready:
            pictures = [one for one in self._queue if isinstance(one, _Picture)]
        return {"waiting": len(pictures), "on_disk": sum(1 for one in pictures if one.path),
                "most_seen": self.most_seen, "read": self.read_count, "failed": self.failed,
                "let_go": self.let_go, "same_as_before": self.same}


def _forget(picture: _Picture) -> None:
    picture.image = None
    if picture.path:
        _forget_path(Path(picture.path))
        picture.path = ""


def _forget_path(path: Path) -> None:
    for one in (path.with_suffix(".png"), path.with_suffix(".json")):
        try:
            one.unlink()
        except OSError:
            pass


def _read_lines(path: str) -> Optional[List[str]]:
    """The picture's lines, top to bottom, by the system's OCR - None when there is none or it failed."""
    from ...platform_layer.ocr import current
    ocr = current()
    if not ocr.available():
        return None
    spots = ocr.read_spots(path)
    if not spots:
        text = ocr.read(path)
        return [line for line in text.splitlines() if line.strip()] if text else None
    from ...platform_layer.rapid_ocr import lines_text
    return [line for line in lines_text(spots).splitlines() if line.strip()]


def visit_key(handle: int, title: str) -> str:
    return hashlib.sha1(f"{int(handle or 0)}|{title}|{time.time()}".encode("utf-8", "replace")).hexdigest()[:16]
