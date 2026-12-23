"""THE WORDS AN AUTOMATIC SEARCH LOOKS FOR, WRITTEN BY THE SMALL MODEL FROM WHAT CAME BEFORE (the user, 2026-12-21: "所有的自动
search都用小模型根据context生成" - "好的, 两个都换"). Why: the chat's records picked by code were found by the words of the
message alone, and a message that leans on what was said before ("再找一下呢") matched an unrelated record while the
page the user had found what they asked for on went unseen; the work's own look-up was written in English alone, by the
large model, though much of the user's record (WeChat, the pages they read) is in Chinese.

Measured first on 30 of the user's real side-chat messages (read only, each searched as of its own time): the query
written found what bore on the message in about 17 where the message's own words found mostly noise; "NONE" for a
greeting or a request about the answer's form; about $0.0004 a call.

ONE CALL (TASK, the small model), given what is asked and what came before it; answered with keywords, or nothing when
nothing in the user's record could help. Used by the chat (agent/search/related.py `begin`), a work handed over
(agent/work/delegate.py `_found`) and a new work's cold start (agent/work/cold_start.py `related`).
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Iterable

from ...common.languages import in_material
from ...models.base import ModelRequest

log = logging.getLogger(__name__)

TASK = "search_query"
ROLE = "fast_reply"
#: Of what came before: so many messages, so much of each; of the query, so much.
BEFORE_MESSAGES, MESSAGE_CHARS, QUERY_CHARS = 4, 500, 300
NONE = "NONE"

SYSTEM = """You write ONE search query for a person's own records (their screen activity, chats incl. WeChat, mail, \
pages they read, notes, calendar, their works, the agent's earlier answers), to find what would help with WHAT IS \
ASKED. What is asked may be short and lean on what came before ("再找一下", "do it") - take what it is about from what \
came before. Write the query as keywords: the thing itself, names as written, distinctive words a record about it \
would contain. 4-15 keywords, no sentence. If nothing in their records could help (a greeting, a plain yes or no, a request about the form of an \
answer), answer NONE. Answer with the query alone."""


def before_of(messages: Iterable[Dict[str, Any]], most: int = BEFORE_MESSAGES) -> str:
    """What came before, as the call reads it: the last `most` messages said, each cut."""
    lines = []
    for one in list(messages or [])[-most:]:
        role = str(one.get("role") or "")
        if role not in ("user", "assistant"):
            continue
        said = " ".join(str(one.get("content") or "").split())[:MESSAGE_CHARS]
        if said:
            lines.append(f"{'Them' if role == 'user' else 'Agent'}: {said}")
    return "\n".join(lines)


def write(models: Any, asked: str, before: str = "") -> str:
    """THE QUERY for what is asked - "" when the model said nothing could help, or could not be asked."""
    asked = str(asked or "").strip()
    if models is None or not asked:
        return ""
    prompt = (f"[What came before]\n{before.strip()}\n\n" if str(before or "").strip() else "") + \
        f"[What is asked]\n{asked}"
    try:
        response = models.invoke(ModelRequest(
            system=SYSTEM, messages=[{"role": "user", "content": prompt}], task=TASK, max_tokens=200,
            builtin_web=False, language=in_material("the query's keywords")), role=ROLE)
        from ...models.answers import read_text
        text, _cut = read_text(response)
    except Exception:
        log.info("the search words could not be written", exc_info=True)
        return ""
    query = " ".join(str(text or "").replace("`", " ").strip().strip('"').split())[:QUERY_CHARS]
    return "" if not query or query.upper().rstrip(".") == NONE else query


__all__ = ["TASK", "ROLE", "SYSTEM", "NONE", "before_of", "write"]
