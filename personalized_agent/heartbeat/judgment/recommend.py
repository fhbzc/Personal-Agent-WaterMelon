"""THE WEB TOOLS OF THE LARGE MODEL'S CALLS (the app's own, for a model with none: web_search, fetch_page) - used by the
agent's chat (agent_chat.py), the morning news and Play's finds.

A RECOMMENDATION WAS WRITTEN HERE till 2026-12-14; it is the agent's chat now (the user: "大模型不需要一个单独的
recommendation, 全部都是chat from agent" - agent_chat.py). Its task's name is kept for the usage already recorded.
"""

from __future__ import annotations

from typing import List

from ...models.base import ToolSpec

#: The old call's task (common/modules.py "judgment") - in the usage recorded before 2026-12-14.
TASK_RECOMMEND = "judgment_recommendation"

def web_tools() -> List[ToolSpec]:
    """The app's web tools, for a model with none of its own (one with its own - Claude Code - uses that, held to the
    same guard: ModelRequest.builtin_web, web_guard)."""
    return [ToolSpec("web_search", "Search the public web, in general words. Only public results.",
                     {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
                     read_only=True),
            ToolSpec("fetch_page", "Read a public web page, at an address found in a search or on a page read.",
                     {"type": "object", "properties": {"url": {"type": "string"}}, "required": ["url"]},
                     read_only=True)]


__all__ = ["web_tools", "TASK_RECOMMEND"]
