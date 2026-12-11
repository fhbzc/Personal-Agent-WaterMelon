"""Logging with programmatic secret redaction.

Sections 62, 74, 84 and 97 forbid credentials from ever reaching logs.  We do
not rely on developers remembering that: every log record passes through a
redaction filter, and live secrets are registered with the filter by the
credential manager itself.
"""

from __future__ import annotations

import logging
import logging.handlers
import re
import threading
from pathlib import Path
from typing import Iterable, List

_SECRET_PATTERNS: List[re.Pattern] = [
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"(?i)(api[_-]?key|access[_-]?token|refresh[_-]?token|authorization)"
               r"\"?\s*[:=]\s*\"?([A-Za-z0-9_\-\.]{8,})"),
    # The ticket in a link that signs the browser in to the page (api/access.py).
    re.compile(r"(?i)(pa_sign_in)(?:=|%3D)([A-Za-z0-9_\-\.]{8,})"),
]

REDACTED = "***REDACTED***"


class SecretRegistry:
    """Live secret values that must never appear in output."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._values: set[str] = set()

    def register(self, value: str | None) -> None:
        if value and len(value) >= 6:
            with self._lock:
                self._values.add(value)

    def forget(self, value: str | None) -> None:
        if not value:
            return
        with self._lock:
            self._values.discard(value)

    def scrub(self, text: str) -> str:
        with self._lock:
            values: Iterable[str] = tuple(self._values)
        for value in values:
            if value in text:
                text = text.replace(value, REDACTED)
        for pattern in _SECRET_PATTERNS:
            text = pattern.sub(lambda m: _mask(m), text)
        return text


def _mask(match: re.Match) -> str:
    if match.re.groups >= 2:
        return f"{match.group(1)}={REDACTED}"
    return REDACTED


SECRETS = SecretRegistry()


class RedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        scrubbed = SECRETS.scrub(message)
        if scrubbed != message:
            record.msg = scrubbed
            record.args = ()
        return True


#: The words a call held by the subscription's room is refused with (models/usage_budget.py UsageBudget.check).
HELD_WORDS = "held to keep the subscription's room"
#: The same place's held call said at most this often.
HELD_SAID_EVERY = 600.0


class HeldQuietly(logging.Filter):
    """A CALL HELD ON PURPOSE IS NOT A FAILURE (the user, 2026-11-22: an ERROR and its whole traceback for a background
    call the subscription's room held): one line, at INFO, no traceback - and from one place at most every ten minutes."""

    def __init__(self) -> None:
        super().__init__()
        self._said: dict = {}

    def filter(self, record: logging.LogRecord) -> bool:
        exc = record.exc_info[1] if record.exc_info and len(record.exc_info) > 1 else None
        if exc is None or HELD_WORDS not in str(exc):
            return True
        import time
        now = time.time()
        place = f"{record.name}:{record.lineno}"
        if now - self._said.get(place, 0.0) < HELD_SAID_EVERY:
            return False
        self._said[place] = now
        try:
            said = record.getMessage()
        except Exception:
            said = str(record.msg)
        reason = str(exc).split(": ", 1)[-1]
        record.msg, record.args = f"{said} - {reason}", ()
        record.exc_info, record.exc_text, record.stack_info = None, None, None
        record.levelno, record.levelname = logging.INFO, "INFO"
        return True


def configure_logging(log_dir: Path, level: str = "INFO") -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    root.setLevel(getattr(logging, str(level).upper(), logging.INFO))

    for handler in list(root.handlers):
        root.removeHandler(handler)
        try:
            handler.close()
        except Exception:  # pragma: no cover - handler already closed
            pass

    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    redaction = RedactionFilter()
    held = HeldQuietly()

    stream = logging.StreamHandler()
    stream.setFormatter(fmt)
    stream.addFilter(held)
    stream.addFilter(redaction)
    root.addHandler(stream)

    file_handler = logging.handlers.RotatingFileHandler(
        log_dir / "agent.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    file_handler.addFilter(held)
    file_handler.addFilter(redaction)
    root.addHandler(file_handler)

    logging.getLogger("watchdog").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
