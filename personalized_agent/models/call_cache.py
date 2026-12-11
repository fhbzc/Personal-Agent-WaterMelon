"""EACH CALL'S CACHE AND COST, WRITTEN DOWN - IN THE DEBUGGER'S MODE ONLY (the user, 2026-11-24: "为了之后做debugger
方便，所有prompt调用在debugger模式运行的情况下都记录cache cost, 真实cost, 是否hit cache之类。这样之后就不用replay, 可以
直接看到cost").

Why: the day's cache and cost questions - did Claude Code write the five minutes' cache or the hour's, was the system
prompt read back, how far apart did the same system prompt come - were answered by replaying the calls kept for
testing (models/call_history.py) and working the numbers out again. Here each call says them as it is made: one row
in `model_call_cache`, keyed to its `model_calls` row -

- the provider, the model that answered, the kind of call, and the cache's lifetime asked ("5m", "1h", "off", or
  "default" - the provider's own; ModelUsage.details "cache_setting");
- what was sent, BY HASH AND SIZE ONLY - never its words: the system prompt (sha256, characters, tokens estimated),
  the messages as one block (the same; Claude Code sends them as one user message), the tools offered (sha256, count);
- what the provider counted: input neither read from the cache nor written to it, read from it, written to it - by
  lifetime where it said (Claude Code's and the API's `cache_creation`: ephemeral_5m / ephemeral_1h) - output,
  thinking where said (Codex), turns (Claude Code);
- its cost as the provider said it (Claude Code's total_cost_usd) beside the app's own estimate at list price
  (prices.py), so a gap between the two shows;
- whether the cache read covered the system prompt and the message (`system_read`, `user_read` - ESTIMATED from the
  sizes: Claude Code caches the whole system block and the whole message, so on a call of one turn what was not
  read is at most the message once the system was read, and next to nothing once both were);
- how many seconds since the same system prompt was last sent, by any kind of call (`same_system_seen_seconds_ago`);
- how long it took.

NEVER IN A BUILD WITHOUT THE DEBUGGER, and not while its switch "Collect debugger data" (`debugger_enabled`) is off -
as call_history.py. Kept KEEP_DAYS days, the older let go once a day as a row is written. Never raises: a record,
never the call's undoing.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

log = logging.getLogger(__name__)

#: How long rows are kept.
KEEP_DAYS = 30
#: The cache read covers a block when it is at least this share of the tokens estimated for it (an estimate - the
#: provider counts its own tokens, and Claude Code adds its own words before ours on a call that keeps its tools).
READ_SHARE = 0.8
#: The most rows one read returns.
MOST_ROWS = 500


def _estimate_tokens(text: str) -> int:
    """Roughly how many tokens: four characters of a Latin script to one, a character of any other about one."""
    if not text:
        return 0
    wide = sum(1 for one in text if ord(one) > 0x2FF)
    return max(1, (len(text) - wide) // 4 + wide)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "replace")).hexdigest() if text else ""


def _flat(content: Any) -> str:
    """A message's content as text - a picture said by name, never its bytes."""
    try:
        from .vision import text_of
        return text_of(content)
    except Exception:                          # pragma: no cover - said as it is, then
        return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, default=str)


def sent_of(request: Any) -> Dict[str, Any]:
    """What a call sent, by hash and size: its system prompt, its messages as one block, its tools. A live session's
    turn (ModelRequest.live): the session's own system text and the new message - what that turn sends."""
    live = getattr(request, "live", None) or {}
    if isinstance(live, dict) and live:
        system = str(live.get("system") or getattr(request, "system", None) or "")
        user = _flat(live.get("message")) if live.get("message") is not None else ""
    else:
        system = str(getattr(request, "system", None) or "")
        user = "\n\n".join(f"{str(one.get('role') or 'user')}: {_flat(one.get('content'))}"
                           for one in list(getattr(request, "messages", None) or []) if isinstance(one, dict))
    tools = list(getattr(request, "tools", None) or [])
    try:
        listed = json.dumps([one.to_dict() if hasattr(one, "to_dict") else str(one) for one in tools],
                            ensure_ascii=False, sort_keys=True, default=str) if tools else ""
    except Exception:                          # pragma: no cover
        listed = json.dumps([str(one) for one in tools])
    return {"system_sha": _sha(system), "system_chars": len(system), "system_tokens": _estimate_tokens(system),
            "user_sha": _sha(user), "user_chars": len(user), "user_tokens": _estimate_tokens(user),
            "tools_sha": _sha(listed), "tools_count": len(tools), "live": bool(live)}


def read_back(sent: Dict[str, Any], read: int, fresh: int, turns: Optional[int]) -> Dict[str, bool]:
    """Whether the cache read covered the system prompt and the message (estimated - see the module's words)."""
    system, user = int(sent.get("system_tokens") or 0), int(sent.get("user_tokens") or 0)
    one_turn = turns is None or int(turns) <= 1
    system_read = bool(system and read >= READ_SHARE * system
                       and (not one_turn or fresh <= user + (1 - READ_SHARE) * system + 64))
    user_read = bool(user and read >= READ_SHARE * (system + user)
                     and (not one_turn or fresh <= (1 - READ_SHARE) * user + 64))
    return {"system_read": system_read, "user_read": user_read}


def _int_or_none(value: Any) -> Optional[int]:
    try:
        return None if value is None else int(value)
    except (TypeError, ValueError):
        return None


class CallCache:
    """The cache record of each model call (see the module's words)."""

    def __init__(self, db: Any, config: Any = None, available: Optional[Callable[[], bool]] = None) -> None:
        self.db = db
        self.config = config
        if available is None:
            from ..build_flags import debugger_available
            available = debugger_available
        self._available = available
        self._lock = threading.Lock()
        self._pruned_on = ""

    def on(self) -> bool:
        """Only in a build with the Debugger, and while it collects."""
        try:
            if not self._available():
                return False
        except Exception:                      # pragma: no cover - not there, then
            return False
        return self.config is None or bool(self.config.get("debugger_enabled", True))

    # -- writing ------------------------------------------------------------
    def record(self, *, call_id: Optional[str], request: Any, response: Any, provider: str, model: str,
               latency_ms: float, estimated_cost: Optional[float] = None,
               now: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
        """One call's row - None when not collecting, or when it could not be written."""
        if not self.on():
            return None
        try:
            from ..common.events.models import iso, new_id, parse_iso
            now = now or datetime.now(timezone.utc)
            if now.tzinfo is None:
                now = now.replace(tzinfo=timezone.utc)
            usage = getattr(response, "usage", None)
            details = dict(getattr(usage, "details", None) or {})
            uncached = int(getattr(usage, "input_tokens", 0) or 0)
            read = int(getattr(usage, "cached_input_tokens", 0) or 0)
            written = int(getattr(usage, "cache_written_tokens", 0) or 0)
            turns = _int_or_none(details.get("turns"))
            sent = sent_of(request)
            hits = read_back(sent, read, uncached + written, turns)
            real = getattr(usage, "cost_usd", None)
            row: Dict[str, Any] = {
                "call_id": str(call_id or new_id("call")), "created_at": iso(now),
                "provider": str(provider or ""), "model": str(model or ""),
                "task": str(getattr(request, "task", "") or "general"),
                "cache_setting": str(details.get("cache_setting") or "default"),
                **{key: sent[key] for key in ("system_sha", "system_chars", "system_tokens", "user_sha",
                                              "user_chars", "user_tokens", "tools_sha", "tools_count")},
                "uncached_tokens": uncached, "cache_read_tokens": read, "cache_written_tokens": written,
                "cache_5m_tokens": _int_or_none(details.get("cache_5m")),
                "cache_1h_tokens": _int_or_none(details.get("cache_1h")),
                "output_tokens": int(getattr(usage, "output_tokens", 0) or 0),
                "thinking_tokens": _int_or_none(details.get("thinking")), "turns": turns,
                "real_cost": float(real) if real is not None else None,
                "estimated_cost": float(estimated_cost) if estimated_cost is not None else None,
                "system_read": int(hits["system_read"]), "user_read": int(hits["user_read"]),
                "same_system_seen_seconds_ago": None,
                "latency_ms": round(float(latency_ms or 0), 1),
                "api_ms": _int_or_none(details.get("duration_api_ms")), "live": int(bool(sent["live"])),
            }
            # THE CACHE CHECK (cache_check.py; the user, 2026-11-25: "所有有model call的地方都检查"): the prefix's
            # fingerprints, each turn's cache where the client said it.
            from . import cache_check as check
            blocks = check.blocks_of(request)
            prints = check.fingerprints(blocks)
            stream_tokens = sum(_estimate_tokens(text) for _, text in blocks)
            turns_said = details.get("per_turn")
            row.update({"prefix_chunks": json.dumps(prints["chunks"]), "prefix_blocks": json.dumps(prints["blocks"]),
                        "stream_chars": int(prints["chars"]), "stream_tokens": int(stream_tokens),
                        "thread": check.thread_of(prints, request),
                        "ttl_seconds": check.lifetime(row["provider"], row["cache_setting"], row["cache_5m_tokens"],
                                                      row["cache_1h_tokens"]),
                        "per_turn": json.dumps(turns_said) if isinstance(turns_said, list) and turns_said else "",
                        "client_tools": json.dumps(details["client_tools"], sort_keys=True)
                        if isinstance(details.get("client_tools"), dict) and details["client_tools"] else "",
                        "agent_tools": _int_or_none(details.get("agent_tools")),
                        "lean": None if details.get("lean") is None else int(bool(details.get("lean")))})
            with self._lock:
                self._check(row, prints, now)
                if row["system_sha"]:
                    last = self.db.query_one(
                        "SELECT created_at FROM model_call_cache WHERE system_sha = ? "
                        "ORDER BY created_at DESC LIMIT 1", (row["system_sha"],))
                    then = parse_iso(last["created_at"]) if last else None
                    if then is not None:
                        row["same_system_seen_seconds_ago"] = round(max(0.0, (now - then).total_seconds()), 1)
                columns = list(row)
                self.db.execute(
                    f"INSERT OR REPLACE INTO model_call_cache ({', '.join(columns)}) "
                    f"VALUES ({', '.join('?' for _ in columns)})", tuple(row[c] for c in columns))
                if self._pruned_on != now.strftime("%Y-%m-%d"):
                    self._pruned_on = now.strftime("%Y-%m-%d")
                    self.prune(now)
            return row
        except Exception:
            log.debug("a model call's cache could not be recorded", exc_info=True)
            return None

    def _check(self, row: Dict[str, Any], prints: Dict[str, Any], now: datetime) -> None:
        """The earlier call of the last hour this one shares the longest prefix with; the verdict and the money; and,
        read back, one more read counted on the call that wrote it."""
        from . import cache_check as check
        from ..common.events.models import iso, parse_iso
        best_chars, best = 0, None
        try:
            earlier = self.db.query(
                "SELECT call_id, created_at, prefix_chunks, prefix_blocks FROM model_call_cache WHERE created_at >= ? "
                "AND prefix_blocks != '' ORDER BY created_at DESC LIMIT ?",
                (iso(now - timedelta(seconds=check.LOOK_BACK_SECONDS)), check.MOST_COMPARED))
        except Exception:                      # pragma: no cover - an old table: no check
            earlier = []
        for one in earlier:
            try:
                theirs = {"chunks": json.loads(one["prefix_chunks"] or "[]"),
                          "blocks": json.loads(one["prefix_blocks"] or "[]")}
            except ValueError:
                continue
            chars = check.shared(prints, theirs)
            if chars > best_chars:
                best_chars, best = chars, one
        whole = int(prints.get("chars") or 0)
        shared_tokens = int(round(row["stream_tokens"] * best_chars / whole)) if whole and best_chars else 0
        gap = None
        if best is not None:
            then = parse_iso(best["created_at"])
            gap = round(max(0.0, (now - then).total_seconds()), 1) if then is not None else None
        said = check.verdict(row["cache_read_tokens"], row["cache_written_tokens"], row["uncached_tokens"],
                             shared_tokens, gap, row["ttl_seconds"])
        row.update({"shared_with": str(best["call_id"]) if best is not None else "", "shared_tokens": shared_tokens,
                    "shared_gap_seconds": gap,
                    "broke_at": check.parted_at(prints, best_chars) if best is not None else "new",
                    "verdict": said,
                    **check.money(row["model"], row["provider"], row["cache_read_tokens"],
                                  row["cache_written_tokens"], shared_tokens, said)})
        if best is not None and row["cache_read_tokens"] > 0:
            try:
                self.db.execute("UPDATE model_call_cache SET read_after = read_after + 1 WHERE call_id = ?",
                                (best["call_id"],))
            except Exception:                  # pragma: no cover
                pass

    def prune(self, now: Optional[datetime] = None, keep_days: int = KEEP_DAYS) -> int:
        """The rows older than `keep_days` let go; how many."""
        try:
            from ..common.events.models import iso
            cutoff = iso((now or datetime.now(timezone.utc)) - timedelta(days=int(keep_days)))
            row = self.db.query_one("SELECT COUNT(*) AS c FROM model_call_cache WHERE created_at < ?", (cutoff,))
            count = int(row["c"]) if row else 0
            if count:
                self.db.execute("DELETE FROM model_call_cache WHERE created_at < ?", (cutoff,))
            return count
        except Exception:                      # pragma: no cover
            log.debug("could not prune the calls' cache record", exc_info=True)
            return 0

    # -- reading ------------------------------------------------------------
    @staticmethod
    def _where(task: str = "", since: Optional[str] = None) -> "tuple[str, tuple]":
        clauses, args = [], []
        if task:
            # A kind and its causes: "play_world_room" takes "play_world_room:new" too.
            clauses.append("(task = ? OR task LIKE ?)")
            args += [task, task.replace("%", "").replace("_", "\\_") + ":%"]
        if since:
            clauses.append("created_at >= ?")
            args.append(since)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        return where.replace("LIKE ?", "LIKE ? ESCAPE '\\'"), tuple(args)

    def rows(self, task: str = "", since: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
        """The latest calls, newest first."""
        where, args = self._where(task, since)
        try:
            return [dict(one) for one in self.db.query(
                f"SELECT * FROM model_call_cache{where} ORDER BY created_at DESC LIMIT ?",
                args + (max(1, min(int(limit or 100), MOST_ROWS)),))]
        except Exception:                      # pragma: no cover
            log.debug("could not read the calls' cache record", exc_info=True)
            return []

    def by_task(self, task: str = "", since: Optional[str] = None) -> List[Dict[str, Any]]:
        """Each kind of call, summed: its calls, how often the system prompt was read back, the tokens read, written
        (five minutes' and the hour's apart) and put out, its cost as the provider said beside the app's estimate."""
        where, args = self._where(task, since)
        try:
            found = self.db.query(
                "SELECT task, COUNT(*) AS calls, "
                "SUM(CASE WHEN system_tokens > 0 THEN 1 ELSE 0 END) AS with_system, "
                "SUM(system_read) AS system_reads, SUM(user_read) AS user_reads, "
                "SUM(uncached_tokens) AS uncached_tokens, SUM(cache_read_tokens) AS cache_read_tokens, "
                "SUM(cache_written_tokens) AS cache_written_tokens, "
                "SUM(COALESCE(cache_5m_tokens, 0)) AS cache_5m_tokens, "
                "SUM(COALESCE(cache_1h_tokens, 0)) AS cache_1h_tokens, "
                "SUM(output_tokens) AS output_tokens, "
                "COUNT(real_cost) AS with_real_cost, SUM(real_cost) AS real_cost, "
                "SUM(estimated_cost) AS estimated_cost, "
                "SUM(CASE WHEN real_cost IS NOT NULL THEN estimated_cost END) AS estimated_where_real, "
                "AVG(same_system_seen_seconds_ago) AS average_gap_seconds, "
                "GROUP_CONCAT(DISTINCT cache_setting) AS settings, AVG(latency_ms) AS average_latency_ms, "
                # The cache check (cache_check.py, 2026-11-25).
                "SUM(saved_cost) AS saved_cost, SUM(write_extra_cost) AS write_extra_cost, "
                "SUM(missed_saving) AS missed_saving, SUM(shared_tokens) AS shared_tokens, "
                "SUM(CASE WHEN cache_written_tokens > 0 AND read_after = 0 AND ttl_seconds > 0 AND "
                "(julianday('now') - julianday(created_at)) * 86400 > ttl_seconds THEN cache_written_tokens "
                "ELSE 0 END) AS wasted_written_tokens, "
                "SUM(CASE WHEN cache_written_tokens > 0 AND read_after = 0 AND ttl_seconds > 0 AND "
                "(julianday('now') - julianday(created_at)) * 86400 > ttl_seconds THEN write_extra_cost "
                "ELSE 0 END) AS wasted_write_cost, "
                "COUNT(DISTINCT CASE WHEN system_sha != '' THEN system_sha END) AS system_variants, "
                # Whose tools: calls that used the client's own (Claude Code's), calls sent lean.
                "SUM(CASE WHEN client_tools != '' THEN 1 ELSE 0 END) AS with_client_tools, "
                "SUM(COALESCE(agent_tools, 0)) AS agent_tool_uses, SUM(COALESCE(lean, 0)) AS lean_calls "
                f"FROM model_call_cache{where} GROUP BY task", args)
        except Exception:                      # pragma: no cover
            log.debug("could not sum the calls' cache record", exc_info=True)
            return []
        out = []
        for one in found:
            row = dict(one)
            with_system = int(row.get("with_system") or 0)
            row["system_hit_rate"] = (round(int(row.get("system_reads") or 0) / with_system, 3)
                                      if with_system else None)
            row["user_hit_rate"] = (round(int(row.get("user_reads") or 0) / int(row["calls"]), 3)
                                    if row.get("calls") else None)
            row["settings"] = sorted(set(str(row.get("settings") or "").split(",")) - {""})
            for key in ("real_cost", "estimated_cost", "estimated_where_real", "saved_cost", "write_extra_cost",
                        "missed_saving", "wasted_write_cost"):
                row[key] = round(float(row[key]), 6) if row.get(key) is not None else None
            for key in ("average_gap_seconds", "average_latency_ms"):
                row[key] = round(float(row[key]), 1) if row.get(key) is not None else None
            out.append(row)
        out.sort(key=lambda r: -(r["real_cost"] if r["real_cost"] is not None else (r["estimated_cost"] or 0)))
        return out

    def checks(self, task: str = "", since: Optional[str] = None, threads: int = 40) -> Dict[str, Any]:
        """THE CACHE CHECK, summed (cache_check.py): each kind's verdicts, where its calls parted from the one they
        shared most with (by block), and the latest threads - one conversation's or one tool loop's calls together,
        their verdicts in order."""
        where, args = self._where(task, since)
        out: Dict[str, Any] = {"verdicts": {}, "parted": {}, "threads": []}
        try:
            for one in self.db.query(f"SELECT task, verdict, COUNT(*) AS n FROM model_call_cache{where} "
                                     "GROUP BY task, verdict", args):
                out["verdicts"].setdefault(one["task"], {})[one["verdict"] or "unchecked"] = int(one["n"])
            for one in self.db.query(f"SELECT task, broke_at FROM model_call_cache{where}", args):
                block = str(one["broke_at"] or "").split(" @")[0] or "nothing (all sent before)"
                if block.startswith("message "):
                    block = "a message"
                kinds = out["parted"].setdefault(one["task"], {})
                kinds[block] = kinds.get(block, 0) + 1
            rows = self.db.query(
                "SELECT thread, task, COUNT(*) AS calls, MIN(created_at) AS began, MAX(created_at) AS ended, "
                "SUM(uncached_tokens) AS uncached_tokens, SUM(cache_read_tokens) AS cache_read_tokens, "
                "SUM(cache_written_tokens) AS cache_written_tokens, SUM(output_tokens) AS output_tokens, "
                "SUM(estimated_cost) AS estimated_cost, SUM(saved_cost) AS saved_cost, "
                "SUM(missed_saving) AS missed_saving, GROUP_CONCAT(verdict, ' ') AS verdicts "
                f"FROM (SELECT * FROM model_call_cache{where} ORDER BY created_at) WHERE thread != '' "
                "GROUP BY thread, task ORDER BY ended DESC LIMIT ?", args + (int(threads),))
            for one in rows:
                row = dict(one)
                for key in ("estimated_cost", "saved_cost", "missed_saving"):
                    row[key] = round(float(row[key]), 6) if row.get(key) is not None else None
                out["threads"].append(row)
        except Exception:                      # pragma: no cover - an old table
            log.debug("could not sum the cache check", exc_info=True)
        return out

    def report(self, task: str = "", since: Optional[str] = None, limit: int = 100) -> Dict[str, Any]:
        """What the Debugger's route answers: collecting or not, the latest rows, each kind summed, the cache check."""
        return {"on": self.on(), "kept_days": KEEP_DAYS, "rows": self.rows(task, since, limit),
                "by_task": self.by_task(task, since), **self.checks(task, since)}


__all__ = ["CallCache", "KEEP_DAYS", "READ_SHARE", "read_back", "sent_of"]
