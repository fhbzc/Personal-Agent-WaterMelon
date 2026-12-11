"""THE CACHE CHECK OF EVERY MODEL CALL, in the Debugger's mode (the user, 2026-11-25: "加1个基于新代码的cache检测，debugger
模式记录cache的情况(hit, 花费)。我之后要看如何更好的用cache降Token"; "所有有model call的地方都检查" - the work step, the
waiting check, the Society loop, a work session, the chat, the heartbeat: every call goes through ModelManager.invoke,
and is checked there, by call_cache.py).

A provider's cache is a PREFIX cache: what a call sends - its tools, its system prompt, its messages, in that order - is
read back from the cache as far as it is the same as something sent before, within the cache's lifetime (five minutes,
or an hour), and no further. So each call keeps the FINGERPRINTS OF ITS PREFIX - never its words:

- chunks: a running hash at every CHUNK characters of the first MOST_CHUNKED characters (so where two calls part is
  known to within CHUNK characters);
- blocks: a running hash at the end of each block - the tools, the system prompt, each message - all the way.

And it is checked against the calls of the last hour and a bit: THE ONE IT SHARES THE LONGEST PREFIX WITH - how much
(its tokens, estimated), how long ago, and where they parted ("system @1536": the system prompt, from about its
1536th character; "message 3"; "tools") - then the VERDICT, from what the provider said it read:

  hit          the shared prefix was read back
  partial      some of it, not all
  rewritten    it was there, within the lifetime, and written again in place of being read - paid twice
  missed       it was there, within the lifetime, and neither read nor written (no cache asked, or the provider's own)
  expired      it was there, but longer ago than the cache keeps
  new          nothing like it was sent before (written: the first of its kind)
  too_small    what it shared is under the least the provider caches (MIN_CACHED tokens)
  client_only  nothing of ours was there to read, yet the provider read some: the client's own words before ours
               (Claude Code's system prompt and tools)
  no_figures   the provider said nothing of its cache

and THE MONEY, at the list price of the model that answered (prices.py): saved by reading (beside paying it in full),
the extra paid for writing (above the input price), and what MIGHT have been saved had the shared prefix been read.
A write never read again before its lifetime ran out is a write wasted - counted on the row written (`read_after`).

AN ESTIMATE: the tokens shared are counted from the characters (four of a Latin script to a token, one of any other),
not by the provider; and Claude Code's read takes in its own words before ours, so a "hit" there may read a little
more than ours - where it parted (`broke_at`) and what might have been saved (`missed_saving`) are the surer guides,
beside the cost the client said itself (`real_cost`).

Nothing here calls a model, and nothing here keeps a word of what was sent.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: A running hash every this many characters, over the first MOST_CHUNKED.
CHUNK = 512
MOST_CHUNKED = 128 * CHUNK
#: The least the provider caches (Anthropic: 1024 tokens for most models, more for some).
MIN_CACHED = 1024
#: Read back is "hit" from this share of the shared prefix on, "partial" from PARTIAL.
HIT_SHARE, PARTIAL = 0.8, 0.2
#: How far back a call is compared: the longest lifetime, and a little.
LOOK_BACK_SECONDS = 3600 + 120
#: The most earlier calls compared.
MOST_COMPARED = 300


def _flat(content: Any) -> str:
    try:
        from .vision import text_of
        return text_of(content)
    except Exception:                          # pragma: no cover
        return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, default=str)


def blocks_of(request: Any) -> List[Tuple[str, str]]:
    """What a call sent, as the provider reads it, in order: the tools, the system prompt, each message. A live
    session's turn: its own system text and the new message (what came before is the session's, kept by the client)."""
    live = getattr(request, "live", None) or {}
    out: List[Tuple[str, str]] = []
    tools = list(getattr(request, "tools", None) or [])
    if tools:
        try:
            listed = json.dumps([one.to_dict() if hasattr(one, "to_dict") else str(one) for one in tools],
                                ensure_ascii=False, sort_keys=True, default=str)
        except Exception:                      # pragma: no cover
            listed = json.dumps([str(one) for one in tools])
        out.append(("tools", listed))
    if isinstance(live, dict) and live:
        system = str(live.get("system") or getattr(request, "system", None) or "")
        if system:
            out.append(("system", system))
        if live.get("message") is not None:
            out.append(("message 1", _flat(live.get("message"))))
        return out
    system = str(getattr(request, "system", None) or "")
    if system:
        out.append(("system", system))
    for number, one in enumerate(list(getattr(request, "messages", None) or []), 1):
        if isinstance(one, dict):
            out.append((f"message {number}", f"{one.get('role') or 'user'}: {_flat(one.get('content'))}"))
    return out


def fingerprints(blocks: Sequence[Tuple[str, str]]) -> Dict[str, Any]:
    """The running hashes: every CHUNK characters of the first MOST_CHUNKED, and at each block's end."""
    running = hashlib.sha1()
    chunks: List[str] = []
    marks: List[List[Any]] = []
    at = 0
    for label, text in blocks:
        start = at
        for piece_start in range(0, len(text), CHUNK):
            piece = text[piece_start:piece_start + CHUNK]
            running.update(piece.encode("utf-8", "replace"))
            at += len(piece)
            if at <= MOST_CHUNKED and at // CHUNK > len(chunks):
                chunks.append(running.hexdigest()[:10])
        running.update(b"\x00")                # where one block ends and the next begins
        marks.append([label, start, at, running.hexdigest()[:12]])
    return {"chunks": chunks, "blocks": marks, "chars": at}


def shared(mine: Dict[str, Any], theirs: Dict[str, Any]) -> int:
    """How many characters at the start the two sent alike - to within CHUNK, or to a block's end."""
    by_chunks = 0
    for one, other in zip(mine.get("chunks") or [], theirs.get("chunks") or []):
        if one != other:
            break
        by_chunks += CHUNK
    by_blocks = 0
    for one, other in zip(mine.get("blocks") or [], theirs.get("blocks") or []):
        if one[0] != other[0] or one[3] != other[3]:
            break
        by_blocks = int(one[2])
    return max(by_chunks, by_blocks)


def parted_at(mine: Dict[str, Any], chars: int) -> str:
    """Where a call parted from the one it shared most with: the block, and about which character of it."""
    if chars >= int(mine.get("chars") or 0):
        return ""                              # all of it was sent before
    for label, start, end, _ in mine.get("blocks") or []:
        if int(start) <= chars < int(end):
            within = chars - int(start)
            return label if within < CHUNK else f"{label} @{within}"
    return ""


def thread_of(mine: Dict[str, Any], request: Any) -> str:
    """One conversation's or one session's calls, together: a live session by its key; else the tools, the system
    prompt and the first message - what every turn of one tool loop begins with."""
    live = getattr(request, "live", None) or {}
    if isinstance(live, dict) and live.get("key"):
        return "live:" + hashlib.sha1(str(live["key"]).encode("utf-8")).hexdigest()[:10]
    for label, _start, _end, running in mine.get("blocks") or []:
        if label == "message 1":
            return running
    blocks = mine.get("blocks") or []
    return blocks[-1][3] if blocks else ""


def lifetime(provider: str, setting: str, written_5m: Optional[int], written_1h: Optional[int]) -> int:
    """How long what was written is kept, in seconds."""
    if written_1h:
        return 3600
    if written_5m:
        return 300
    if setting == "1h":
        return 3600
    if setting == "5m":
        return 300
    return 3600 if provider in ("claude_code", "claude_desktop") else 300


def verdict(read: int, written: int, uncached: int, shared_tokens: int, gap: Optional[float], ttl: int) -> str:
    if read == 0 and written == 0 and uncached == 0:
        return "no_figures"
    if shared_tokens >= MIN_CACHED:
        if read >= HIT_SHARE * shared_tokens:
            return "hit"
        if gap is not None and gap > ttl:
            return "expired" if read < PARTIAL * shared_tokens else "partial"
        if read >= PARTIAL * shared_tokens:
            return "partial"
        if written >= PARTIAL * shared_tokens:
            return "rewritten"
        return "missed"
    if read > 0:
        # Nothing of ours to read back, yet something read: the client's own words before ours (Claude Code's system
        # prompt and tools) - not a hit of ours.
        return "client_only"
    if shared_tokens > 0 and shared_tokens < MIN_CACHED:
        return "too_small"
    return "new"


def money(model: str, provider: str, read: int, written: int, shared_tokens: int, verdict_: str) -> Dict[str, Any]:
    """Saved by reading, the extra for writing, and what reading the shared prefix might have saved - USD, list price;
    None for a model not priced."""
    try:
        from .prices import cache_write_times, estimate
        times = cache_write_times(provider)
        full_read = estimate(model, read, 0)
        as_read = estimate(model, 0, 0, read, 0)
        full_written = estimate(model, written, 0)
        as_written = estimate(model, 0, 0, 0, written, write_times=times)
        if None in (full_read, as_read, full_written, as_written):
            return {"saved_cost": None, "write_extra_cost": None, "missed_saving": None}
        missed = 0.0
        if verdict_ in ("rewritten", "missed", "expired", "partial"):
            unread = max(0, shared_tokens - read)
            missed = (estimate(model, unread, 0) or 0.0) - (estimate(model, 0, 0, unread, 0) or 0.0)
        return {"saved_cost": round(full_read - as_read, 9), "write_extra_cost": round(as_written - full_written, 9),
                "missed_saving": round(missed, 9)}
    except Exception:                          # pragma: no cover - a record, not the call
        return {"saved_cost": None, "write_extra_cost": None, "missed_saving": None}


__all__ = ["blocks_of", "fingerprints", "shared", "parted_at", "thread_of", "lifetime", "verdict", "money",
           "CHUNK", "MIN_CACHED", "LOOK_BACK_SECONDS"]
