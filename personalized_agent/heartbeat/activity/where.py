"""WHERE A WINDOW IS - a page, a mail, a chat, a terminal or other - by its program and its title (code, no model).

Read by the judgment system's scam words (heartbeat/judgment/scam_words.py: only a page or a mail); the screen
watcher (heartbeat/core/triggers.py) was deleted 2026-12-15. Moved from the Monitor's engine when it was deleted (the user, 2026-11-23).
"""

from __future__ import annotations

from typing import Any

#: Where a window is.
BROWSERS = ("chrome", "msedge", "edge", "firefox", "brave", "safari", "opera", "vivaldi", "arc")
MAIL_PROGRAMS = ("outlook", "thunderbird", "mail", "foxmail", "spark", "airmail")
MAIL_TITLES = ("gmail", "outlook", "inbox", "收件箱", "邮件", "邮箱", "受信トレイ", "받은편지함",
               "posteingang", "boîte de réception", "bandeja de entrada", "posta in arrivo",
               "входящие", "mail")
TERMINALS = ("terminal", "powershell", "pwsh", "cmd", "conhost", "wezterm", "alacritty",
             "iterm", "konsole", "mintty")


def where_of(config: Any, application: str, title: str) -> str:
    """page | email | chat | terminal | other."""
    app, said = str(application or "").lower(), str(title or "").lower()
    if any(name in app for name in MAIL_PROGRAMS) or (
            any(name in app for name in BROWSERS) and any(word in said for word in MAIL_TITLES)):
        return "email"
    if any(name in app for name in TERMINALS):
        return "terminal"
    try:
        from ...listener.providers import fast_reading
        if fast_reading.is_conversation(config, application, title):
            return "chat"
    except Exception:
        pass
    if any(name in app for name in BROWSERS):
        return "page"
    return "other"


__all__ = ["where_of", "BROWSERS", "MAIL_PROGRAMS", "MAIL_TITLES", "TERMINALS"]
