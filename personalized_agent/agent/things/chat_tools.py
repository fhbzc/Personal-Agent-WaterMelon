"""THE THINGS FROM THE CHAT (v4-light, the user, 2026-11-25: "chat可以关闭一个work之类 ... 如果用户回复的是chat message那再是
模型触发（通过chat转交)").

The chat's model is given two tools (the user's things are found with search_context - agent/search/; the
user, 2026-11-28: "我觉得应该收拢search"): to CLOSE one the user says is not to be done (or is
done), and to UPDATE one with what the user said of it - which wakes it: the work step takes it up after the next look,
its session with the user's words. A quick reply on a notification is code's (agent/work_stage/stage.py `answered`);
a message in the chat is the model's to hand over, here.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from ...models.base import ToolSpec


def _schema(props: Dict[str, Any], required=()) -> Dict[str, Any]:
    return {"type": "object", "properties": props, "required": list(required)}


_S = {"type": "string"}
CLOSE = ("close_thing", "Close one of the user's things when THEY say it is not to be done, or is done already - "
         "never on your own guess. Give its id (search_context, kinds [\"thing\"]) and their reason, in their words.")
UPDATE = ("update_thing", "Hand one of the user's things what they said of it - an answer, a correction, something "
          "new - in their words. It is taken up again at once: the agent's work on it goes on with this.")


def add_tools(registry: Any, things: Any, board: Any, woken: Callable[[str, str], None],
              works: Optional[Callable[[str], List[Dict[str, Any]]]] = None) -> None:
    def close(args: Dict[str, Any]) -> Any:
        ident, why = str(args.get("id") or "").strip(), str(args.get("why") or "").strip()
        thing = things.get(ident)
        if thing is None:
            return {"error": "no such thing - search_context (kinds [\"thing\"]) gives their ids"}
        if not why:
            return {"error": "give the user's reason"}
        status = "done" if str(args.get("done") or "").lower() in ("true", "1", "yes") else "closed"
        things.close(ident, f"the user, in the chat: {why}", status=status, by="the user, in the chat")
        board.append(ident, "user's word", f"The user {status} it in the chat", words=why)
        return {"closed": ident, "status": status}

    def update(args: Dict[str, Any]) -> Any:
        ident, words = str(args.get("id") or "").strip(), str(args.get("words") or "").strip()
        if things.get(ident) is None:
            return {"error": "no such thing - search_context (kinds [\"thing\"]) gives their ids"}
        if not words:
            return {"error": "give what the user said, in their words"}
        board.append(ident, "user's word", "The user said of it in the chat", words=words)
        woken(ident, f"the user said in the chat: {words[:600]}")
        return {"updated": ident, "taken_up": "at once"}

    for name, words, schema, run, read_only in (
            (CLOSE[0], CLOSE[1], _schema({"id": _S, "why": _S, "done": {"type": "boolean"}}, ["id", "why"]), close,
             False),
            (UPDATE[0], UPDATE[1], _schema({"id": _S, "words": _S}, ["id", "words"]), update, False)):
        if not registry.has(name):
            registry.add(ToolSpec(name, words, schema, read_only=read_only), run)


__all__ = ["add_tools"]
