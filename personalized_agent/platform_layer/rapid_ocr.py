"""RapidOCR's process (platform_layer/ocr_worker.py), as the application asks it: started for a picture, kept while
pictures come, ended LINGER_SECONDS after the last - its memory (about 120 MB loaded, 220-230 MB at the peak of a
reading) only while there is something to read.

One reading at a time: a second waits for the first. A process that will not start is not tried again until the
application starts again - said once in the log, and a reading has no words.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)

#: The frozen application's flag for the child (__main__.py).
OCR_FLAG = "--ocr-worker"
#: Kept this long after its last reading, then ended.
LINGER_SECONDS = 60.0
#: Loading the models takes about a second; a slow computer is given longer.
LOAD_SECONDS = 60.0
#: One picture: 4-5 s measured, the first of a process 10-13 s.
READ_SECONDS = 120.0


def available() -> bool:
    """Whether RapidOCR is here to read with - without loading it."""
    if getattr(sys, "frozen", False):
        return True
    import importlib.util
    try:
        return importlib.util.find_spec("rapidocr_onnxruntime") is not None
    except (ImportError, ValueError):
        return False


def _command() -> List[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, OCR_FLAG]
    return [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "ocr_worker.py")]


def _read_line(child: Any, seconds: float) -> Dict[str, Any]:
    """One answer from the child, or {} if none comes in time."""
    got: Dict[str, Any] = {}

    def read() -> None:
        try:
            line = child.stdout.readline()
            got.update(json.loads(line) if line.strip() else {})
        except Exception:              # pragma: no cover - a broken pipe
            pass

    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    reader.join(seconds)
    return got


def _end(child: Any) -> None:
    """Let the child finish - the end of its input ends it - or end it."""
    try:
        if child.stdin:
            child.stdin.close()
        child.wait(timeout=10)
    except Exception:
        from ..common.children import end_tree
        end_tree(child)


class RapidOcrProcess:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._child: Any = None
        self._failed = ""
        self._last_used = 0.0
        self._timer: Optional[threading.Timer] = None
        self.read_count = 0

    def _running(self) -> bool:
        child = self._child
        try:
            return child is not None and child.poll() is None
        except OSError:
            return False

    def _start(self) -> bool:
        if self._running():
            return True
        if self._failed:
            return False
        began = time.perf_counter()
        try:
            from ..common.children import popen
            child = popen(_command(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, text=True, encoding="utf-8", bufsize=1,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
                          if sys.platform.startswith("win") else 0)
        except Exception as exc:        # pragma: no cover - no interpreter to run
            self._failed = f"{type(exc).__name__}: {str(exc)[:200]}"
            log.info("no OCR (%s)", self._failed)
            return False
        said = _read_line(child, LOAD_SECONDS)
        if not said.get("ready"):
            _end(child)
            self._failed = str(said.get("error") or "the OCR did not load")
            log.info("no OCR (%s)", self._failed)
            return False
        self._child = child
        log.info("OCR loaded in %d ms, in process %s", int((time.perf_counter() - began) * 1000), child.pid)
        return True

    def read(self, path: str) -> Optional[List[Dict[str, Any]]]:
        """Each line of the picture with where it is ([{"text", "x", "y", "w", "h"}], in its pixels, top to
        bottom) - None when it could not be read."""
        with self._lock:
            if not self._start():
                return None
            child = self._child
            try:
                child.stdin.write(json.dumps({"path": str(path)}) + "\n")
                child.stdin.flush()
            except Exception:
                log.info("the OCR's process could not be asked; it is started again next time", exc_info=True)
                self._stop_locked()
                return None
            said = _read_line(child, READ_SECONDS)
            self._last_used = time.monotonic()
            self._linger()
            if "lines" not in said:
                if not said:
                    log.info("the OCR gave no answer in %d s; it is started again next time", READ_SECONDS)
                    self._stop_locked()
                else:
                    log.info("the OCR could not read a picture: %s", said.get("error"))
                return None
            self.read_count += 1
        lines = [{"text": str(one[0]), "x": int(one[1]), "y": int(one[2]), "w": int(one[3]), "h": int(one[4])}
                 for one in said["lines"] if isinstance(one, list) and len(one) == 5 and str(one[0]).strip()]
        return sorted(lines, key=lambda one: (one["y"], one["x"]))

    def _linger(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
        self._timer = threading.Timer(LINGER_SECONDS, self._end_if_idle)
        self._timer.daemon = True
        self._timer.start()

    def _end_if_idle(self) -> None:
        with self._lock:
            if time.monotonic() - self._last_used >= LINGER_SECONDS - 0.05:
                self._stop_locked()

    def _stop_locked(self) -> None:
        child, self._child = self._child, None
        if child is not None:
            _end(child)

    def stop(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            self._stop_locked()


_process: Optional[RapidOcrProcess] = None
_process_lock = threading.Lock()


def process() -> RapidOcrProcess:
    global _process
    with _process_lock:
        if _process is None:
            _process = RapidOcrProcess()
        return _process


def lines_text(lines: List[Dict[str, Any]]) -> str:
    """The lines as text, a line each, in their order on the picture: those side by side on one line joined."""
    rows: List[List[Dict[str, Any]]] = []
    for one in lines:
        middle = one["y"] + one["h"] / 2
        if rows and abs((rows[-1][0]["y"] + rows[-1][0]["h"] / 2) - middle) < max(4, one["h"] * 0.5):
            rows[-1].append(one)
        else:
            rows.append([one])
    return "\n".join("  ".join(piece["text"] for piece in sorted(row, key=lambda p: p["x"])) for row in rows)
