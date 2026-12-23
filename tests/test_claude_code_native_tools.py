"""The agents' tools offered to Claude Code natively, over MCP - and its
calls ended when they fall silent, not when a clock runs out.

Offered the tools only as words, the model called them natively anyway and
Claude Code answered "No such tool available" - a round wasted, a file being
written written twice; and a fixed 300 s ended calls that were thinking at
length (measured: eleven minutes of thinking, never silent for 2.4 s). Now
each call has a server of the application's own (models/providers/
mcp_bridge.py) whose every tool call the run runs, as its own loop does -
paused, stopped, limited and recorded the same - and the client's output is
read as a stream, the call ended only after a stretch of silence.

A real call is made only with PA_TEST_CLAUDE_CODE=1 (it uses the user's
Claude Code and its sign-in).
"""

from __future__ import annotations

import json
import os
import time
import unittest
import urllib.error
import urllib.request
from types import SimpleNamespace
from unittest import mock

from personalized_agent.models.base import ModelRequest, ModelUsage, ToolSpec
from personalized_agent.models.providers import claude_code_provider as cc
from personalized_agent.models.providers.mcp_bridge import ToolBridge, tool_name

SPEC = ToolSpec("run_python", "Run Python code", {"type": "object",
                                                  "properties": {"code": {"type": "string"}}})


def _rpc(url, method, params=None, ident=1):
    body = json.dumps({"jsonrpc": "2.0", "id": ident, "method": method,
                       "params": params or {}}).encode()
    request = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as answer:
        return json.loads(answer.read() or b"{}")


class TheBridgeTests(unittest.TestCase):

    def test_it_serves_the_requests_tools_and_runs_them_through_the_agent(self) -> None:
        ran = []

        def runner(name, arguments):
            ran.append((name, arguments))
            return {"stdout": "42\n"}

        with ToolBridge([SPEC], runner) as bridge:
            said = _rpc(bridge.url, "initialize", {"protocolVersion": "2025-06-18"})
            self.assertEqual(said["result"]["serverInfo"]["name"], "pa")
            listed = _rpc(bridge.url, "tools/list")["result"]["tools"]
            self.assertEqual([one["name"] for one in listed], ["run_python"])
            self.assertIn("properties", listed[0]["inputSchema"])
            called = _rpc(bridge.url, "tools/call",
                          {"name": "run_python", "arguments": {"code": "print(42)"}})
            self.assertFalse(called["result"]["isError"])
            self.assertEqual(json.loads(called["result"]["content"][0]["text"]),
                             {"stdout": "42\n"})
            # A tool it was not given is not run.
            other = _rpc(bridge.url, "tools/call", {"name": "delete_file", "arguments": {}})
            self.assertTrue(other["result"]["isError"])
            self.assertEqual(bridge.allowed(), [tool_name("run_python")])
            config = json.loads(bridge.config())["mcpServers"]["pa"]
            self.assertEqual((config["type"], config["url"]), ("http", bridge.url))
        self.assertEqual(ran, [("run_python", {"code": "print(42)"})])
        self.assertEqual([one["name"] for one in bridge.calls], ["run_python", "delete_file"])

    def test_only_its_secret_address_is_answered(self) -> None:
        with ToolBridge([SPEC], lambda *_: {}) as bridge:
            wrong = bridge.url.replace(bridge.secret, "guessed")
            with self.assertRaises(urllib.error.HTTPError) as said:
                _rpc(wrong, "tools/list")
            self.assertEqual(said.exception.code, 404)
            self.assertTrue(bridge.url.startswith("http://127.0.0.1:"))

    def test_busy_while_a_tool_runs_and_its_failure_is_the_models_to_read(self) -> None:
        seen = {}

        def runner(name, arguments):
            seen["busy"] = bridge.busy
            raise RuntimeError("the script broke")

        with ToolBridge([SPEC], runner) as bridge:
            called = _rpc(bridge.url, "tools/call", {"name": "run_python", "arguments": {}})
        self.assertTrue(seen["busy"])
        self.assertFalse(bridge.busy)
        self.assertTrue(called["result"]["isError"])
        self.assertIn("the script broke", called["result"]["content"][0]["text"])


class TheStreamIsWatchedTests(unittest.TestCase):

    def test_ended_when_silent_not_while_talking_or_a_tool_runs(self) -> None:
        stream = cc._Stream(ModelRequest(messages=[]), None, silent_seconds=0.2)
        self.assertIsNone(stream.watch())
        time.sleep(0.3)
        self.assertIn("silent", stream.watch() or "")
        stream.line('{"type":"stream_event"}\n')
        self.assertIsNone(stream.watch())
        bridge = SimpleNamespace(busy=True, last_activity=0.0)
        busy = cc._Stream(ModelRequest(messages=[]), bridge, silent_seconds=0.2)
        time.sleep(0.3)
        self.assertIsNone(busy.watch(), "a tool of the agent's is working")

    def test_ended_when_the_run_is_stopped(self) -> None:
        stopped = {"now": False}
        stream = cc._Stream(ModelRequest(messages=[], cancelled=lambda: stopped["now"]),
                            None, silent_seconds=60)
        self.assertIsNone(stream.watch())
        stopped["now"] = True
        self.assertEqual(stream.watch(), "cancelled")

    def test_what_it_has_used_so_far_is_told(self) -> None:
        told = []
        stream = cc._Stream(ModelRequest(messages=[], on_usage=told.append), None, 60)
        for n, out in ((1, 10), (1, 30), (2, 5)):
            stream.line(json.dumps({"type": "assistant", "message": {
                "id": f"m{n}", "usage": {"input_tokens": 3, "output_tokens": out,
                                         "cache_read_input_tokens": 100}}}) + "\n")
        last = told[-1]
        self.assertIsInstance(last, ModelUsage)
        # Each message's own latest count, added up across messages.
        self.assertEqual((last.output_tokens, last.input_tokens, last.cached_input_tokens),
                         (35, 6, 200))

    def test_the_envelope_is_the_streams_last_result_or_the_whole_output(self) -> None:
        stream = "\n".join([json.dumps({"type": "system", "subtype": "init"}),
                            json.dumps({"type": "result", "result": "ok", "usage": {}})])
        self.assertEqual(cc._result_of(stream)["result"], "ok")
        self.assertEqual(cc._result_of('{"result": "old"}')["result"], "old")
        with self.assertRaises(ValueError):
            cc._result_of("not json")


class TheCommandTests(unittest.TestCase):

    def setUp(self) -> None:
        self.provider = cc.ClaudeCodeProvider()
        self.provider._resolve = lambda: ("cli", "claude", None)

    def test_streamed_and_with_the_calls_server_and_its_tools_alone(self) -> None:
        request = ModelRequest(messages=[{"role": "user", "content": "hi"}], tools=[SPEC],
                               system="be brief")
        with ToolBridge([SPEC], lambda *_: {}) as bridge:
            command = self.provider._command(request, "opus", bridge=bridge)
            self.assertEqual(command[command.index("--output-format") + 1], "stream-json")
            self.assertIn("--include-partial-messages", command)
            self.assertIn("--strict-mcp-config", command)
            self.assertEqual(command[command.index("--mcp-config") + 1], bridge.config())
            self.assertEqual(command[command.index("--allowedTools") + 1],
                             "mcp__pa__run_python")
            system = command[command.index("--append-system-prompt") + 1]
            self.assertIn("mcp__pa__run_python", system)
            self.assertNotIn("reply with a single JSON object", system)
        # Without a runner: the words, as before, and no server.
        plain = self.provider._command(request, "opus")
        self.assertNotIn("--mcp-config", plain)
        self.assertIn("reply with a single JSON object", plain[-1])

    def test_lean_when_none_of_the_clients_own_tools_are_wanted(self) -> None:
        """2026-11-22: "每次调用模型都要经过 Claude Code 命令行，光启动就要几秒" - measured 5.9-7.6 s with the client's own
        instructions and tools, 2.7-3.5 s without: a call using none of them gets the app's instructions alone."""
        request = ModelRequest(messages=[{"role": "user", "content": "hi"}], system="be brief")
        lean = self.provider._command(request, "haiku")
        self.assertEqual(lean[lean.index("--system-prompt") + 1], "be brief")
        for flag in ("--tools=", "--setting-sources=", "--disable-slash-commands"):
            self.assertIn(flag, lean)
        self.assertNotIn("--append-system-prompt", lean)
        self.assertNotIn("", lean, "no empty argument")
        with ToolBridge([SPEC], lambda *_: {}) as bridge:
            full = self.provider._command(ModelRequest(messages=[{"role": "user", "content": "hi"}], tools=[SPEC],
                                                       system="be brief"), "opus", bridge=bridge)
        self.assertIn("--append-system-prompt", full, "with the agent's tools through it: as before")
        self.assertNotIn("--tools=", full)

    def test_the_main_chat_in_its_own_words_with_only_the_clients_tools_it_may_use(self) -> None:
        """2026-12-02: "这个肯定要删掉" - "换成只用 app 自己的 ... 好的"; the user's settings kept ("要不你继续加载吧")."""
        def command(**extra):
            request = ModelRequest(messages=[{"role": "user", "content": "hi"}], tools=[SPEC], system="be brief",
                                   task="agent_instruction", **extra)
            with ToolBridge([SPEC], lambda *_: {}) as bridge:
                return self.provider._command(request, "opus", bridge=bridge)
        chat = command(native_read=[], builtin_web=True)
        self.assertIn("--tools=Read,Glob,Grep,WebSearch,WebFetch", chat)
        self.assertEqual(chat[chat.index("--system-prompt") + 1].split(chr(10) * 2)[0], "be brief", "its own words alone")
        self.assertNotIn("--append-system-prompt", chat)
        self.assertNotIn("--setting-sources=", chat, "the user's own settings load")
        self.assertEqual(chat[chat.index("--mcp-config") + 1].count("mcpServers"), 1, "its tools stay")
        self.assertIn("--tools=", command(), "none of the client's own when it may use none")
        self.assertNotIn("", command(), "no empty argument")

    def test_the_chats_command_judge_reads_in_its_own_words(self) -> None:
        """2026-12-12: "还是大模型，但是给工具好了" - the judge reads the scripts a command runs (agent/chat_commands.py),
        with its own words and the reading tools alone, closed where it is told."""
        closed = os.path.join(os.path.expanduser("~"), "abcitem-kept")
        judge = self.provider._command(ModelRequest(messages=[{"role": "user", "content": "go2.cmd route log"}],
                                                    system="judge it", task="chat_command", native_read=[closed]),
                                       "opus")
        self.assertIn("--tools=Read,Glob,Grep", judge)
        self.assertEqual(judge[judge.index("--system-prompt") + 1].split(chr(10) * 2)[0], "judge it")
        self.assertNotIn("--append-system-prompt", judge)
        self.assertIn(cc.read_rule(closed), judge)
        self.assertEqual(judge[judge.index("--allowedTools") + 1:judge.index("--allowedTools") + 4],
                         ["Read", "Glob", "Grep"])
        lean = self.provider._command(ModelRequest(messages=[{"role": "user", "content": "x"}], system="judge it",
                                                   task="chat_command"), "opus")
        self.assertIn("--tools=", lean, "told nowhere it may not read: it reads nothing, lean as before")

    def test_lean_with_the_agents_own_tools_only_for_the_kinds_measured(self) -> None:
        """2026-11-24: "你测试一下2，是不是不影响质量，只减少token消耗" - the chat's learning while quiet, its tools all the
        agent's over its server, answered as well without the client's own instructions and tools; work, the chat
        and any call with the client's own web or reading keep today's command."""
        def command(task, **extra):
            request = ModelRequest(messages=[{"role": "user", "content": "hi"}], tools=[SPEC], system="be brief",
                                   task=task, **extra)
            with ToolBridge([SPEC], lambda *_: {}) as bridge:
                return self.provider._command(request, "opus", bridge=bridge), bridge.config()
        self.assertIn("--tools=", command("work_monitor")[0], "the work monitor, lean (2026-11-29)")
        lean, config = command("chat_digest")
        self.assertEqual(lean[lean.index("--system-prompt") + 1].split("\n\n")[0], "be brief")
        for flag in ("--tools=", "--setting-sources=", "--disable-slash-commands"):
            self.assertIn(flag, lean)
        self.assertNotIn("--append-system-prompt", lean)
        self.assertNotIn("", lean, "no empty argument")
        # Its tools stay: the call's server and them allowed by name, their protocol in its instructions.
        self.assertEqual(lean[lean.index("--mcp-config") + 1], config)
        self.assertEqual(lean[lean.index("--allowedTools") + 1], "mcp__pa__run_python")
        self.assertIn("--strict-mcp-config", lean)
        self.assertIn(cc.NATIVE_TOOLS, lean[lean.index("--system-prompt") + 1])
        # Every other kind - work, the chat, the Connections round, the project picture - as before.
        for task in ("work_session", "work_run", "chat_fast", "connections", "project_picture"):
            full, _ = command(task)
            self.assertIn("--append-system-prompt", full, task)
            self.assertNotIn("--tools=", full, task)
        # The kind measured, but with the client's own web or reading, or in a live session: as before.
        for extra in ({"builtin_web": True}, {"native_read": []}, {"live": {"system": "be brief"}}):
            full, _ = command("chat_digest", **extra)
            self.assertIn("--append-system-prompt", full, extra)
            self.assertNotIn("--tools=", full, extra)
        # Without the sandbox: its own command, never lean.
        loose, _ = command("chat_digest", unconfined={"places": []})
        self.assertNotIn("--tools=", loose)

    def test_its_own_web_search_in_place_of_the_agents(self) -> None:
        """With the model's own search, Claude Code searches and reads pages
        with its WebSearch and WebFetch - the agent's web tools not offered -
        held to the agent's checks by hooks answered by the call's server;
        without it, or with no checks to hold them to, those stay shut and
        the agent's are offered."""
        from personalized_agent.common import children
        from personalized_agent.runtime.web_guard import WebGuard
        web = ToolSpec("web_search", "Search the web",
                       {"type": "object", "properties": {"query": {"type": "string"}}})
        page = ToolSpec("fetch_url", "Read a page",
                        {"type": "object", "properties": {"url": {"type": "string"}}})
        seen = []

        def capture(command, **_kw):
            # The system prompt and the settings are read from their files
            # while the call runs.
            at = command.index("--append-system-prompt-file" if "--append-system-prompt-file" in command else "--system-prompt-file")
            command = [*command[:at], "--append-system-prompt",
                       open(command[at + 1], encoding="utf-8").read(), *command[at + 2:]]
            if "--settings" in command:
                at = command.index("--settings")
                command[at + 1] = json.loads(open(command[at + 1], encoding="utf-8").read())
            seen.append(command)
            raise children.Ended("stopped by the test")

        guard = WebGuard()
        for builtin, checks in ((True, guard), (False, guard), (True, None)):
            request = ModelRequest(messages=[{"role": "user", "content": "hi"}],
                                   tools=[web, page, SPEC], builtin_web=builtin,
                                   web_guard=checks, tool_runner=lambda *_: {})
            with mock.patch.object(self.provider, "executable", return_value="claude"), \
                    mock.patch.object(children, "run", side_effect=capture):
                with self.assertRaises(Exception):
                    self.provider.invoke(request, "opus")
        own, theirs, unchecked = seen
        denied = own[own.index("--disallowed-tools") + 1:own.index("--strict-mcp-config")]
        self.assertNotIn("WebSearch", denied)
        self.assertNotIn("WebFetch", denied)
        # Never allowed by the command: each search and page is let through
        # by the hook alone, so one that cannot run lets nothing through.
        def values(command, flag):
            if flag not in command:
                return []
            after = command[command.index(flag) + 1:]
            ends = [n for n, part in enumerate(after) if str(part).startswith("--")]
            return after[:ends[0] if ends else len(after)]

        # A flag that takes names is never left with none: it would take the
        # next option for its own (measured - the hooks were lost so).
        for command in seen:
            for flag in ("--allowedTools", "--disallowed-tools"):
                if flag in command:
                    self.assertTrue(values(command, flag), flag)
        allowed = values(own, "--allowedTools")
        self.assertNotIn("WebSearch", allowed)
        self.assertNotIn("WebFetch", allowed)
        self.assertNotIn(tool_name("web_search"), allowed)
        system = own[own.index("--append-system-prompt") + 1]
        self.assertIn(cc.BUILTIN_WEB_NOTE, system)
        # HELD TO THE CHECKS: a hook before and after each search and page,
        # this application as the hook, asking the call's own server.
        hooks = own[own.index("--settings") + 1]["hooks"]
        for event in ("PreToolUse", "PostToolUse"):
            entry = hooks[event][0]
            self.assertEqual(entry["matcher"], "WebFetch|WebSearch")
            command = entry["hooks"][0]["command"]
            self.assertIn("web_hook.py", command)
            self.assertRegex(command, r'"http://127\.0\.0\.1:\d+/[^/"]+/hook"')
            self.assertNotIn("\\", command)
        # Asked for or not, its own (no setting since 2026-10-27).
        denied = theirs[theirs.index("--disallowed-tools") + 1:theirs.index("--strict-mcp-config")]
        self.assertNotIn("WebSearch", denied)
        # With no checks to hold its own to: shut - and NEVER the app's
        # search in its place (the user, 2026-10-27); the page reader only.
        denied = unchecked[unchecked.index("--disallowed-tools") + 1:
                           unchecked.index("--strict-mcp-config")]
        self.assertIn("WebSearch", denied)
        system = unchecked[unchecked.index("--append-system-prompt") + 1]
        self.assertNotIn("- web_search", system)
        self.assertIn("WebFetch", denied)
        self.assertNotIn("--settings", unchecked)
        self.assertNotIn(tool_name("web_search"), values(unchecked, "--allowedTools"))
        self.assertIn(tool_name("fetch_url"), values(unchecked, "--allowedTools"))

    def test_a_long_system_prompt_goes_in_a_file(self) -> None:
        """Windows ends a command line at 32,767 characters: experience
        learning's prompt never reached the client ("The filename or
        extension is too long"). It is read from a file, removed after."""
        from pathlib import Path
        from personalized_agent.common import children
        long = "x" * 40_000
        seen = {}

        def capture(command, **_kw):
            at = command.index("--append-system-prompt-file" if "--append-system-prompt-file" in command else "--system-prompt-file")
            seen["file"] = Path(command[at + 1])
            seen["text"] = seen["file"].read_text(encoding="utf-8")
            seen["length"] = sum(len(one) + 1 for one in command)
            raise children.Ended("stopped by the test")

        request = ModelRequest(messages=[{"role": "user", "content": "hi"}], system=long)
        with mock.patch.object(self.provider, "executable", return_value="claude"),                 mock.patch.object(children, "run", side_effect=capture):
            with self.assertRaises(Exception):
                self.provider.invoke(request, "opus")
        self.assertIn(long, seen["text"])
        self.assertLess(seen["length"], 32_767)
        self.assertFalse(seen["file"].exists(), "removed once the call is over")
        # Places to deny past what fits: its own reading is not offered.
        many = [f"C:/Users/someone/folder number {n}" for n in range(1000)]
        request = ModelRequest(messages=[{"role": "user", "content": "hi"}], system=long,
                               tools=[SPEC], native_read=many)
        with mock.patch.object(self.provider, "executable", return_value="claude"),                 mock.patch.object(children, "run", side_effect=capture):
            with self.assertRaises(Exception):
                self.provider.invoke(request, "opus")
        self.assertLess(seen["length"], 32_767)
        self.assertNotIn(cc.NATIVE_READ_NOTE, seen["text"])

    def test_a_kind_of_call_its_own_cache_lifetime_or_none(self) -> None:
        """2026-11-24: per kind of call, the cache kept 5 minutes or none (CACHE_TTL_BY_TASK) - a Play cause after the
        colon read as its kind; none chosen yet, every call as Claude Code keeps it."""
        from personalized_agent.common import children
        # The heartbeat's, as the user chose them (2026-11-24: "可以的").
        self.assertEqual({k: cc.CACHE_TTL_BY_TASK.get(k) for k in ("heartbeat:step_state",
                                                                    "heartbeat:step_people", "state_heartbeat")},
                         # none, by the replay of every call since v4-light (2026-11-27) - the three steps with
                         # the record moved into each one's message (heartbeat.py RECORD_OPENS)
                         {"heartbeat:step_state": cc.CACHE_OFF,
                          "heartbeat:step_people": cc.CACHE_OFF, "state_heartbeat": cc.CACHE_OFF})
        # BY THE REPLAY (the user, 2026-11-27: "你其它cache可以按现在的改"): made once - none; read again within
        # minutes - five minutes; a room's design and its look, 5-60 minutes apart - an hour.
        for task, want in (("play_day_summary", cc.CACHE_OFF), ("notify_model", cc.CACHE_OFF),
                           ("brief the user", cc.CACHE_OFF), ("work_session_reviewer", "5m"),
                           ("chat_digest", "5m"), ("play_world_room:new", "1h"), ("play_world_room_look:new", "1h"),
                           ("play_world_room", "5m"),
                           # the work's calls, five minutes (the user, 2026-12-02: "可以") - the urgent reviewer too
                           ("work_session", "5m"), ("work_session_urgent", "5m"),
                           ("work_session_urgent_reviewer", "5m"), ("work_monitor", "5m"), ("work_step", "5m"),
                           # a work's own run and its privacy check too (the user, 2026-12-22: "是的，改成5分钟")
                           ("work_run", "5m"), ("work_privacy_check", "5m"),
                           # the chat too (2026-12-02: "那你改成5min吧"); its follow-up left at the hour
                           ("agent_instruction", "5m"), ("chat_after_answer", None)):
            self.assertEqual(cc.CACHE_TTL_BY_TASK.get(task), want, task)
        # Play's, all in the one table; none of a call that searches is off (its turns read their prefix again).
        self.assertTrue(set(cc.PLAY_CACHE_TTL.items()) <= set(cc.CACHE_TTL_BY_TASK.items()))
        for searching in ("play_world_land_check", "play_world_muse", "play_world_great_survey", "play_world_events",
                          "play_world_keepsake_find"):
            self.assertNotEqual(cc.CACHE_TTL_BY_TASK.get(searching), cc.CACHE_OFF, searching)
        seen = {}

        def capture(command, **kw):
            env = kw.get("env") or {}
            seen["ttl"] = env.get("CLAUDE_CODE_PROMPT_CACHE_TTL")
            seen["off"] = env.get("DISABLE_PROMPT_CACHING")
            raise children.Ended("stopped by the test")
        chosen = {"heartbeat:step_notify": "5m", "heartbeat:step_state": cc.CACHE_OFF, "play_world_room": "5m"}
        for task, want in (("heartbeat:step_notify", ("5m", None)), ("heartbeat:step_state", (None, "1")),
                           # a new room's design: an hour, its own kind's before its cause's (2026-11-27)
                           ("play_world_room:new", ("1h", None)), ("play_world_room:redrawn", ("5m", None)),
                           ("heartbeat:step_people", (None, "1")),
                           # a work's own run, five minutes (the user, 2026-12-22: "是的，改成5分钟")
                           ("work_run", ("5m", None)),
                           # Any other kind: Claude Code's own hour - the 5-minute default was undone (the chat's
                           # turns minutes apart read the conversation back from the hour's cache).
                           ("chat_after_answer", (None, None)),
                           ("chat_fast", (None, None)),
                           # Play's (2026-11-24: "1-5都做吧"): a room and its look five minutes, whatever their cause;
                           # the calls made once none; the picture's search an hour.
                           ("play_world_room_look:annex", ("5m", None)), ("play_world_great_survey", ("5m", None)),
                           ("play_world_grow", (None, "1")), ("play_world_keepsake_paint:small", (None, "1")),
                           ("play_world_keepsake_look:large", (None, "1")), ("play_world_piece_look:new", (None, "1")),
                           ("co_play", (None, "1")), ("play_world_find", ("1h", None)),
                           ("play_world_muse", ("5m", None))):
            request = ModelRequest(messages=[{"role": "user", "content": "hi"}], system="s", task=task)
            with mock.patch.object(self.provider, "executable", return_value="claude"), \
                    mock.patch.dict(cc.CACHE_TTL_BY_TASK, chosen), \
                    mock.patch.dict("os.environ", {}, clear=False), \
                    mock.patch.object(children, "run", side_effect=capture):
                import os
                os.environ.pop("CLAUDE_CODE_PROMPT_CACHE_TTL", None)
                os.environ.pop("DISABLE_PROMPT_CACHING", None)
                with self.assertRaises(Exception):
                    self.provider.invoke(request, "opus")
            self.assertEqual((seen["ttl"], seen["off"]), want, task)

    def test_no_setting_its_own_search_wherever_tools_are(self) -> None:
        # The user, 2026-10-27: "Search with" is gone - nothing to choose.
        from personalized_agent.models.manager import ModelManager
        from personalized_agent.common.config.schema import SCHEMA_BY_KEY
        self.assertNotIn("web_search_with", SCHEMA_BY_KEY)

        class _Config(dict):
            def get(self, key, default=None):
                return super().get(key, default)
        manager = ModelManager.__new__(ModelManager)
        manager.config = _Config(web_search_with="app")      # an old setting, unread
        request = ModelRequest(messages=[{"role": "user", "content": "hi"}], tools=[SPEC])
        self.assertTrue(manager._as_configured(request).builtin_web)

    def test_a_call_ended_by_its_watch_says_why(self) -> None:
        from personalized_agent.common import children
        from personalized_agent.models.base import ModelInvocationError
        request = ModelRequest(messages=[{"role": "user", "content": "hi"}])
        with mock.patch.object(self.provider, "executable", return_value="claude"), \
                mock.patch.object(children, "run",
                                  side_effect=children.Ended("was silent for 150s")):
            with self.assertRaises(ModelInvocationError) as said:
                self.provider.invoke(request, "opus")
        self.assertIn("was silent for 150s", str(said.exception))
        self.assertEqual(said.exception.availability.failure_class.value, "temporary")


class TheirOwnReadingToolsTests(unittest.TestCase):
    """Read, Glob and Grep offered - and denied, as Claude Code writes a
    place, everything the app's own reading refuses - only when those places
    could all be listed; None (too many to list) and they are never offered,
    on the one-shot path or the live one.

    ON FAKE DRIVES (the user, 2026-11-24): the drives are a folder of the
    test's own, so what this machine's real drives hold (one held too many
    to list, and the old test failed) changes nothing."""

    def setUp(self) -> None:
        import tempfile
        from pathlib import Path
        from personalized_agent.runtime import filesystem
        from personalized_agent.runtime.permissions import WorkspacePolicy
        self.filesystem = filesystem
        self.provider = cc.ClaudeCodeProvider()
        self.provider._resolve = lambda: ("cli", "claude", None)
        made = tempfile.TemporaryDirectory()
        self.addCleanup(made.cleanup)
        self.drive = Path(made.name).resolve()
        (self.drive / "home" / "work").mkdir(parents=True)
        (self.drive / "home" / "secret").mkdir()
        (self.drive / "home" / "notes.txt").write_text("n")
        (self.drive / "elsewhere").mkdir()
        self.policy = WorkspacePolicy(workspace_root=self.drive / "home",
                                      writable_root=self.drive / "home" / "work",
                                      protected_paths=[self.drive / "home" / "secret"])
        # The machine's drives, its privacy folders and its sign-in stores:
        # none of the machine's own.
        for name, value in (("_drives", [self.drive]), ("_privacy_roots", []),
                            ("_credential_stores", [])):
            patcher = mock.patch.object(filesystem, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _too_many(self) -> None:
        """More things beside the readable root than may be listed."""
        patcher = mock.patch.object(self.filesystem, "DENY_PER_FOLDER", 3)
        patcher.start()
        self.addCleanup(patcher.stop)
        for n in range(5):
            (self.drive / f"other{n}").write_text("x")

    # -- what unreadable_for says --------------------------------------------------------
    def test_a_list_when_the_places_can_be_listed(self) -> None:
        from pathlib import Path
        listed = self.filesystem.unreadable_for(self.policy)
        self.assertIsInstance(listed, list)
        denied = [Path(one).resolve() for one in listed]
        home = (self.drive / "home").resolve()
        self.assertIn((self.drive / "elsewhere").resolve(), denied)
        self.assertIn((self.drive / "home" / "secret").resolve(), denied)
        self.assertFalse(any(one == home or home.is_relative_to(one) or
                             one == (self.drive / "home" / "notes.txt").resolve()
                             for one in denied), "the readable root stays open")

    def test_none_when_too_many_to_list(self) -> None:
        self._too_many()
        self.assertIsNone(self.filesystem.unreadable_for(self.policy))
        # And past too many in all.
        with mock.patch.object(self.filesystem, "DENY_PER_FOLDER", 400), \
                mock.patch.object(self.filesystem, "DENY_IN_ALL", 2):
            self.assertIsNone(self.filesystem.unreadable_for(self.policy))

    # -- the command, on each path -----------------------------------------------------
    def _request(self, native_read, live: bool):
        return ModelRequest(messages=[{"role": "user", "content": "hi"}], tools=[SPEC],
                            native_read=native_read, tool_runner=lambda *_: {},
                            live={"key": "fake-drives"} if live else None)

    def _one_shot(self, request) -> list:
        from personalized_agent.common import children
        seen = []

        def capture(command, **_kw):
            seen.append(list(command))
            raise children.Ended("stopped by the test")

        with mock.patch.object(self.provider, "executable", return_value="claude"), \
                mock.patch.object(children, "run", side_effect=capture):
            with self.assertRaises(Exception):
                self.provider.invoke(request, "opus")
        self.assertEqual(len(seen), 1)
        return seen[0]

    def _live(self, request) -> list:
        from personalized_agent.common import children
        from personalized_agent.models.providers import claude_live
        self.addCleanup(lambda: claude_live.pool_of(self.provider).close_all("the test is over"))
        seen = []

        def capture(command, **_kw):
            seen.append(list(command))
            raise OSError("not started by the test")

        with mock.patch.object(self.provider, "executable", return_value="claude"), \
                mock.patch.object(children, "popen", side_effect=capture):
            with self.assertRaises(Exception):
                self.provider.invoke(request, "opus")
        self.assertTrue(seen, "the live path began a process")
        self.assertIn("--input-format", seen[0], "the live command")
        return seen[0]

    @staticmethod
    def _values(command, flag) -> list:
        if flag not in command:
            return []
        after = command[command.index(flag) + 1:]
        ends = [n for n, part in enumerate(after) if str(part).startswith("--")]
        return after[:ends[0] if ends else len(after)]

    def _offered(self, command, places) -> None:
        denied = self._values(command, "--disallowed-tools")
        allowed = self._values(command, "--allowedTools")
        for name in cc.NATIVE_READ:
            self.assertIn(name, allowed)
            self.assertNotIn(name, denied)
        self.assertTrue(places)
        for place in places:
            self.assertIn(cc.read_rule(place), denied)
        for name in ("Write", "Edit", "Bash"):
            self.assertIn(name, denied, "writing and running stay shut")

    def _not_offered(self, command) -> None:
        denied = self._values(command, "--disallowed-tools")
        allowed = self._values(command, "--allowedTools")
        for name in cc.NATIVE_READ:
            self.assertIn(name, denied)
            self.assertNotIn(name, allowed)
        self.assertFalse(any(str(one).startswith("Read(") for one in denied))

    def test_offered_with_a_list_on_both_paths(self) -> None:
        listed = self.filesystem.unreadable_for(self.policy)
        self.assertIsInstance(listed, list)
        self._offered(self._one_shot(self._request(listed, live=False)), listed)
        self._offered(self._live(self._request(listed, live=True)), listed)

    def test_never_offered_with_none_on_both_paths(self) -> None:
        self._too_many()
        listed = self.filesystem.unreadable_for(self.policy)
        self.assertIsNone(listed)
        self._not_offered(self._one_shot(self._request(listed, live=False)))
        self._not_offered(self._live(self._request(listed, live=True)))

    def test_the_rule_as_claude_code_writes_it(self) -> None:
        self.assertEqual(cc.read_rule("C:/Users/me/.ssh"), "Read(//c/Users/me/.ssh/**)")


class TheRunRunsTheToolsTests(unittest.TestCase):
    """A run whose model calls its tools natively, during the call: each is
    run by the run - the file written, the transcript and the live session
    saying so, the exchange kept in the conversation."""

    def test_a_whole_run(self) -> None:
        from test_work_transcript import _Base, _Counted

        class _Native(_Counted):
            native = 0

            def invoke(self, request, role=""):
                # The quick agent's turn. (A round of the thorough way's, with its reviewer, went with it,
                # 2026-12-16: "thorough 可以都删掉".)
                last = request.messages[-1]["content"]
                if ("on your own" in (request.system or "") and isinstance(last, str)
                        and "WRITE THE README" not in last and "BEFORE YOU START THIS WORK" not in last
                        and request.tool_runner and request.tools):
                    self.asked.append(request)
                    self.native += 1
                    self.turns += 1
                    said = request.tool_runner("write_file",
                                               {"path": "notes.md", "content": "hello"})
                    refused = request.tool_runner("not_offered", {})
                    if request.on_usage:
                        request.on_usage(ModelUsage(input_tokens=50, output_tokens=3))
                    reply = self._reply(json.dumps({"done": True, "report": self.report, "next": ""}))
                    reply.usage = SimpleNamespace(input_tokens=100, output_tokens=7)
                    reply.tool_exchanges = [
                        {"name": "write_file", "arguments": {"path": "notes.md"},
                         "result": json.dumps(said), "error": False},
                        {"name": "not_offered", "arguments": {},
                         "result": json.dumps(refused), "error": True}]
                    return reply
                return super().invoke(request, role)

        class _Case(_Base):
            def runTest(self):
                pass

        case = _Case()
        case.setUp()
        try:
            models = _Native()
            said, row = case._done(models)
            self.assertEqual(row["status"], "done", row["log"][-6:])
            self.assertGreaterEqual(models.native, 1)
            from pathlib import Path
            folder = Path(said["folder"])
            self.assertEqual((folder / "notes.md").read_text(encoding="utf-8"), "hello")
            session = next((folder / "run_logs").glob(f"*_{said['run']}"))
            text = (session / "transcript-001.txt").read_text(encoding="utf-8")
            self.assertIn("ran during the call #1", text)
            self.assertIn("returned an error: ", text)
            self.assertIn("no tool not_offered here", text)
            # The live session's line says which tools it ran.
            events = (session / "events.jsonl").read_text(encoding="utf-8")
            self.assertIn("Ran 2 tools (write_file, not_offered), then answers", events)
        finally:
            case.tearDown()

    def test_the_runner_keeps_the_runs_rules(self) -> None:
        from personalized_agent.agent.work.runner import Run
        held, saved, ran = [], [], []
        run = SimpleNamespace(
            stop_now=False, stopping=False, activity="",
            _hold=held.append, _going=lambda **_: True,
            owner=SimpleNamespace(save=lambda r: saved.append(1)),
            NATIVE_CALLS_PER_ROUND=Run.NATIVE_CALLS_PER_ROUND)
        tools = SimpleNamespace(call=lambda name, args: ran.append(name) or {"ok": True})
        specs = [SimpleNamespace(name="write_file")]
        go = Run._tool_runner(run, tools, specs, "worker", True, False, rounds_left=1)
        self.assertEqual(go("write_file", {}), {"ok": True})
        self.assertEqual(held, ["before write_file"])
        self.assertIn("no tool", go("run_python", {})["error"])
        for _ in range(Run.NATIVE_CALLS_PER_ROUND - 1):
            go("write_file", {})
        self.assertIn("all the room for tools", go("write_file", {})["error"])
        run.stop_now = True
        again = Run._tool_runner(run, tools, specs, "worker", True, False, rounds_left=3)
        self.assertIn("stopped", again("write_file", {})["error"])
        run.stop_now = False
        run._going = lambda **_: False
        self.assertIn("no room left", again("write_file", {})["error"])
        self.assertEqual(len(ran), Run.NATIVE_CALLS_PER_ROUND)


@unittest.skipUnless(os.environ.get("PA_TEST_CLAUDE_CODE") == "1",
                     "set PA_TEST_CLAUDE_CODE=1 to call the real Claude Code")
class ARealCallTests(unittest.TestCase):

    def test_it_calls_the_agents_tool_natively(self) -> None:
        provider = cc.ClaudeCodeProvider()
        ran = []
        request = ModelRequest(
            messages=[{"role": "user", "content": "Use run_python to compute 42*101, "
                                                  "then reply with only the number it printed."}],
            tools=[SPEC], tool_runner=lambda name, args: ran.append(name) or
            {"stdout": "4242\n"})
        response = provider.invoke(request, "haiku")
        self.assertEqual(ran, ["run_python"])
        self.assertEqual(response.tool_calls, [])
        self.assertIn("4242", response.text)
        self.assertEqual(response.tool_exchanges[0]["name"], "run_python")


if __name__ == "__main__":
    unittest.main()
