"""GOOGLE ANTIGRAVITY RUNS WORK SESSIONS (the user, 2026-11-24: "Making Antigravity able to run work sessions").

Everything here runs a FAKE agy (FAKE below - a small script, never the real one; nothing reaches the network but
127.0.0.1, where the agent's own MCP bridge serves its tools to the fake): a session's turn calls the agent's tools
over MCP - read from the workspace's .agents/mcp_config.json, as the docs say agy reads it -, its reading stays the
agent's tools' (its own workspace is an empty folder of its own, no --add-dir), and a call that must stay sealed is
never given to it (it is not confined); its stream-json steps are parsed (the reply so far, usage, its own tool steps);
a limit closes its room; its conversation is carried on (--conversation) and begun again when the run's messages
changed or the conversation is gone; its tools refused, or its server not loaded, and it is given them as text; its
init saying it approves its own tools by itself, refused; passed the call or not signed in, it answers as text."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.models import usage_budget
from personalized_agent.models.base import (AvailabilityState, ModelInvocationError, ModelRequest, ToolSpec)
from personalized_agent.models.manager import READS_UNCONFINED, ModelUnavailable
from personalized_agent.models.providers import antigravity_provider as ag
from personalized_agent.models.providers.antigravity_provider import AntigravityProvider
from test_model_chain import EXPIRED, _Scripted

FAKE = r'''
import json, os, sys, time, urllib.request
state_path = os.environ["FAKE_AGY_STATE"]
def load():
    with open(state_path, encoding="utf-8") as handle:
        return json.load(handle)
def save(state):
    with open(state_path + ".new", "w", encoding="utf-8") as handle:
        json.dump(state, handle)
    os.replace(state_path + ".new", state_path)
def out(event):
    sys.stdout.write((event if isinstance(event, str) else json.dumps(event)) + "\n")
    sys.stdout.flush()
args = sys.argv[1:]
state = load()
state.setdefault("log", []).append({"args": args, "cwd": os.getcwd()})
save(state)
if args == ["models"]:
    if not state.get("signed_in", True):
        sys.stderr.write("Error: authentication required\n"); sys.exit(1)
    out("  gemini-4-neon-high    Gemini 4 Neon (High)"); sys.exit(0)
if args[:2] == ["-p", "/usage"]:
    out("Usage"); sys.exit(0)
fmt = args[args.index("--output-format") + 1] if "--output-format" in args else "text"
prompt = args[args.index("-p") + 1] if "-p" in args else json.loads(sys.stdin.readline())["message"]["content"]
state = load(); state.setdefault("prompts", []).append(prompt); save(state)
if fmt == "json":                        # a call as text
    if not state.get("signed_in", True):
        out({"status": "ERROR", "error": "authentication required"}); sys.exit(1)
    out({"conversation_id": "t-1", "status": "SUCCESS", "response": state.get("text_answer", "as text"),
         "usage": {"input_tokens": 5, "output_tokens": 2, "total_tokens": 7}})
    sys.exit(0)
convs = state.setdefault("conversations", {})
given = args[args.index("--conversation") + 1] if "--conversation" in args else None
if given and given not in convs:
    out({"type": "result", "status": "ERROR", "error": "conversation not found: " + given}); sys.exit(1)
cid = given or "conv-%d" % (len(convs) + 1)
convs.setdefault(cid, []).append(prompt)
save(state)
tools = ["read_file", "run_command"]
server = None
config_path = os.path.join(os.getcwd(), ".agents", "mcp_config.json")
if os.path.exists(config_path) and not state.get("mcp_unloaded"):
    with open(config_path, encoding="utf-8") as handle:
        server = json.load(handle)["mcpServers"]["pa"]
    tools += ["mcp_pa_" + name for name in server["enabledTools"]]
out({"type": "init", "conversation_id": cid, "init": {"cwd": os.getcwd(), "tools": tools,
     "permission_mode": state.get("permission_mode", "request-review")}})
if state.get("mcp_unloaded"):
    time.sleep(60)                        # the provider ends it at once
if state.get("mode") == "quota":
    out({"type": "result", "conversation_id": cid, "status": "ERROR",
         "error": "RESOURCE_EXHAUSTED: quota exceeded for your weekly limit, try again in 3h"})
    sys.exit(1)
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
def rpc(method, params, ident):
    body = json.dumps({"jsonrpc": "2.0", "id": ident, "method": method, "params": params}).encode("utf-8")
    asked = urllib.request.Request(server["serverUrl"], data=body, headers={
        "Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    with opener.open(asked, timeout=30) as answer:
        return json.loads(answer.read().decode("utf-8"))
outputs = []
step = 0
if server:
    rpc("initialize", {"protocolVersion": "2025-06-18"}, 1)
    listed = [one["name"] for one in rpc("tools/list", {}, 2)["result"]["tools"]]
    state = load(); state["listed"] = listed; save(state)
for n, call in enumerate(state.get("calls", [])):
    step += 1
    name = "mcp_pa_" + call["name"]
    if state.get("mcp_denied"):
        sys.stderr.write("Tool " + name + " was not allowed: soft-denied. Allow it with /permissions.\n")
        sys.stderr.flush()
        out({"type": "step_update", "conversation_id": cid, "step_index": step, "state": "DONE", "step_type": "tool",
             "tool_name": name, "tool_info": {"name": name, "parameters": call["arguments"],
             "error": {"type": "PERMISSION_DENIED", "message": "Tool " + name + " was not allowed: soft-denied"}}})
        time.sleep(60)                    # the provider ends it at once
        continue
    said = rpc("tools/call", {"name": call["name"], "arguments": call["arguments"]}, 10 + n)
    text = said["result"]["content"][0]["text"]
    outputs.append(text)
    out({"type": "step_update", "conversation_id": cid, "step_index": step, "state": "DONE", "step_type": "tool",
         "tool_name": name, "tool_info": {"name": name, "parameters": call["arguments"], "output": text}})
if state.get("own_step"):
    step += 1
    out({"type": "step_update", "conversation_id": cid, "step_index": step, "state": "DONE", "step_type": "tool",
         "tool_name": "read_file", "tool_info": {"name": "read_file", "parameters": {"path": "C:/elsewhere/x.txt"},
         "error": {"type": "PERMISSION_DENIED", "message": "outside the workspace: soft-denied"}}})
answer = state.get("answer") or ("answered: " + " | ".join(outputs))
step += 1
out({"type": "step_update", "conversation_id": cid, "step_index": step, "state": "ACTIVE",
     "step_type": "agent_response", "text_delta": answer[:4]})
out({"type": "step_update", "conversation_id": cid, "step_index": step, "state": "DONE",
     "step_type": "agent_response", "text_delta": answer[4:],
     "usage": {"input_tokens": 300, "output_tokens": 40, "total_tokens": 340}})
turns = len(convs[cid])
one = {"input_tokens": 1000, "output_tokens": 100, "thinking_tokens": 0, "cache_read_tokens": 0, "total_tokens": 1100}
if state.get("cumulative"):
    usage = {key: value * turns for key, value in one.items()}
    lasted = 100.0 * turns
else:
    usage, lasted = one, 0.5
out({"type": "result", "conversation_id": cid, "status": "SUCCESS", "response": answer, "duration_seconds": lasted,
     "num_turns": turns, "usage": usage})
sys.exit(0)
'''


class _FakeAgy:
    def __init__(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="pa-fake-agy-sessions-"))
        self.script = self.dir / "agy_fake.py"
        self.script.write_text(FAKE, encoding="utf-8")
        self.state_path = self.dir / "state.json"
        self.state_path.write_text(json.dumps({"signed_in": True}), encoding="utf-8")
        self.env = mock.patch.dict(os.environ, {"FAKE_AGY_STATE": str(self.state_path)})
        self.env.start()

    def set(self, **values) -> None:
        state = self.state()
        state.update(values)
        self.state_path.write_text(json.dumps(state), encoding="utf-8")

    def state(self) -> dict:
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def calls(self) -> list:
        """Every start of the fake but its probe."""
        return [one for one in self.state().get("log", []) if one["args"] != ["models"]]

    def provider(self, data_dir: Path) -> AntigravityProvider:
        provider = AntigravityProvider(data_dir=str(data_dir), timeout_seconds=60)
        provider.executable = lambda: str(self.script)
        provider._base = lambda cli: [sys.executable, str(self.script)]
        return provider

    def close(self) -> None:
        self.env.stop()
        shutil.rmtree(self.dir, ignore_errors=True)


TOOLS = [ToolSpec("read_file", "Read a file of the work.", {"type": "object", "properties": {
    "path": {"type": "string"}}}, read_only=True),
         ToolSpec("write_file", "Write a file of the work.", {"type": "object", "properties": {
             "path": {"type": "string"}, "content": {"type": "string"}}})]


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = _FakeAgy()
        self.addCleanup(self.fake.close)
        self.data = Path(tempfile.mkdtemp(prefix="pa-agy-sessions-data-"))
        self.addCleanup(shutil.rmtree, self.data, True)
        #: The run's own folder - which agy itself is never given.
        self.run_folder = Path(tempfile.mkdtemp(prefix="pa-agy-run-"))
        self.addCleanup(shutil.rmtree, self.run_folder, True)
        (self.run_folder / "notes.md").write_text("the work's notes", encoding="utf-8")
        self.provider = self.fake.provider(self.data)
        patcher = mock.patch.object(AntigravityProvider, "_read_plan_later", lambda self, force=False: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.ran: list = []

    def runner(self, name: str, arguments: dict):
        """The run's own tool layer, as the work runner's `_tool_runner` is: it reads within the run's folder."""
        self.ran.append((name, dict(arguments)))
        if name == "read_file":
            target = (self.run_folder / str(arguments.get("path") or "")).resolve()
            if self.run_folder.resolve() not in target.parents:
                return {"error": "outside the run's folders"}
            return {"content": target.read_text(encoding="utf-8")}
        return {"ok": True}

    def request(self, messages, key: str = "run-1:0", **kw) -> ModelRequest:
        live = {"key": key, "system": "Do the work.", "window": 1_000_000} if key else None
        return ModelRequest(messages=messages, system="Do the work.", tools=list(TOOLS), tool_runner=self.runner,
                            task="work_run", live=live, **kw)


class SessionTurnTests(_Base):
    def test_a_turn_runs_the_agents_tools_over_mcp_in_a_folder_of_its_own(self) -> None:
        self.fake.set(calls=[{"name": "read_file", "arguments": {"path": "notes.md"}}])
        response = self.provider.invoke(self.request([{"role": "user", "content": "Read the notes."}]),
                                        "gemini-4-neon-high")
        self.assertEqual(response.text, "answered: " + json.dumps({"content": "the work's notes"}))
        self.assertEqual(self.ran, [("read_file", {"path": "notes.md"})], "run by the agent's own tool layer")
        self.assertEqual([one["name"] for one in response.tool_exchanges], ["read_file"])
        self.assertEqual(self.fake.state()["listed"], ["read_file", "write_file"], "only the call's tools served")
        call = self.fake.calls()[-1]
        args = call["args"]
        self.assertEqual(args[args.index("--output-format") + 1], "stream-json")
        self.assertEqual(args[args.index("--mode") + 1], "accept-edits")
        for never in ("--add-dir", "--dangerously-skip-permissions", "auto", "plan", "--continue", "--conversation"):
            self.assertNotIn(never, args)
        # ITS READING: its own workspace is a folder of its own - never the run's.
        cwd = Path(call["cwd"]).resolve()
        self.assertTrue(str(cwd).startswith(str(self.data.resolve())), cwd)
        self.assertNotEqual(cwd, self.run_folder.resolve())
        self.assertNotIn(str(self.run_folder), " ".join(args))
        prompt = self.fake.state()["prompts"][-1]
        self.assertIn(ag.NATIVE_TOOLS, prompt)
        self.assertNotIn("The tools listed below are yours", prompt, "not also offered as text")
        self.assertEqual(response.session["antigravity"]["conversation"], "conv-1")
        self.assertNotIn("live", response.session, "never read as Claude Code's live process")

    def test_the_conversation_is_carried_on_and_begun_again_when_the_run_changed(self) -> None:
        messages = [{"role": "user", "content": "Begin the work."}]
        first = self.provider.invoke(self.request(messages), "default")
        messages.append({"role": "assistant", "content": first.text})
        messages.append({"role": "user", "content": "Go on."})
        second = self.provider.invoke(self.request(messages), "default")
        args = self.fake.calls()[-1]["args"]
        self.assertEqual(args[args.index("--conversation") + 1], "conv-1", "its conversation carried on")
        self.assertEqual(self.fake.state()["prompts"][-1], "Go on.", "only what is new")
        self.assertEqual(second.session["antigravity"], {"conversation": "conv-1", "fresh": False, "turn": 2,
                                                         "steps": 1})
        self.assertEqual(self.fake.state()["conversations"]["conv-1"][1], "Go on.")
        # The run began its conversation again (a handover): a new conversation, from the whole of it.
        again = [{"role": "user", "content": "A handover note: go on from here."}]
        self.provider.invoke(self.request(again), "default")
        self.assertNotIn("--conversation", self.fake.calls()[-1]["args"])
        self.assertIn("System instructions:", self.fake.state()["prompts"][-1])
        # Another model on the same key: begun again too.
        messages += [{"role": "assistant", "content": "ok"}, {"role": "user", "content": "More."}]
        self.provider.invoke(self.request(messages), "gemini-4-neon-high")
        self.assertNotIn("--conversation", self.fake.calls()[-1]["args"])

    def test_a_gone_conversation_is_begun_again(self) -> None:
        messages = [{"role": "user", "content": "Begin."}]
        first = self.provider.invoke(self.request(messages), "default")
        self.fake.set(conversations={})                       # removed in its app
        messages += [{"role": "assistant", "content": first.text}, {"role": "user", "content": "Go on."}]
        response = self.provider.invoke(self.request(messages), "default")
        self.assertTrue(response.session["antigravity"]["fresh"])
        self.assertNotIn("--conversation", self.fake.calls()[-1]["args"])

    def test_its_steps_are_parsed_as_they_come(self) -> None:
        told, used = [], []
        self.fake.set(own_step=True, calls=[{"name": "read_file", "arguments": {"path": "notes.md"}}])
        response = self.provider.invoke(self.request([{"role": "user", "content": "Read."}], on_text=told.append,
                                                     on_usage=used.append), "default")
        self.assertEqual(told[-1], response.text, "the reply so far, whole")
        self.assertEqual(told[0], response.text[:4])
        self.assertEqual((used[-1].input_tokens, used[-1].output_tokens), (300, 40))
        own = [one for one in response.tool_exchanges if one.get("own")]
        self.assertEqual(len(own), 1)
        self.assertEqual(own[0]["name"], "agy's own read_file")
        self.assertTrue(own[0]["error"], "its own reading outside its workspace, soft-denied")
        self.assertEqual((response.usage.input_tokens, response.usage.output_tokens), (1000, 100))
        self.assertEqual(self.provider.usage().request_count, 1)

    def test_figures_said_for_the_conversation_are_read_as_what_they_grew_by(self) -> None:
        self.fake.set(cumulative=True)
        messages = [{"role": "user", "content": "Begin."}]
        first = self.provider.invoke(self.request(messages), "default")
        self.assertEqual(first.usage.input_tokens, 1000)
        messages += [{"role": "assistant", "content": first.text}, {"role": "user", "content": "Go on."}]
        second = self.provider.invoke(self.request(messages), "default")
        self.assertEqual((second.usage.input_tokens, second.usage.output_tokens), (1000, 100),
                         "the second turn's own, not the conversation's 2000")

    def test_a_limit_closes_its_room(self) -> None:
        self.fake.set(mode="quota")
        budget = mock.Mock()
        with mock.patch.object(usage_budget, "BUDGET", budget), self.assertRaises(ModelInvocationError) as said:
            self.provider.invoke(self.request([{"role": "user", "content": "Go."}]), "default")
        self.assertEqual(said.exception.availability.state, AvailabilityState.RATE_LIMITED)
        budget.limit_hit.assert_called_once()
        self.assertEqual(budget.limit_hit.call_args.kwargs.get("provider"), "antigravity")
        from personalized_agent.models.manager import switches
        self.assertTrue(switches(said.exception.availability), "the call goes to the next on the list")

    def test_its_tools_refused_and_it_is_given_them_as_text_from_then_on(self) -> None:
        self.fake.set(mcp_denied=True, calls=[{"name": "read_file", "arguments": {"path": "notes.md"}}])
        began = time.monotonic()
        response = self.provider.invoke(self.request([{"role": "user", "content": "Read."}]), "default")
        self.assertLess(time.monotonic() - began, 40, "ended at the refusal, not when the fake gave up")
        self.assertEqual(response.text, "as text")
        args = self.fake.calls()[-1]["args"]
        self.assertEqual(args[args.index("--output-format") + 1], "json")
        self.assertIn("The tools listed below are yours", self.fake.state()["prompts"][-1])
        self.assertIn("mcp_pa_read_file", self.provider._native_refused)
        self.assertFalse(self.provider.capability_model()["work_sessions"]["tools_served"])
        before = len(self.fake.calls())
        self.provider.invoke(self.request([{"role": "user", "content": "Again."}]), "default")
        self.assertEqual(len(self.fake.calls()), before + 1, "straight as text")
        self.provider.forget()
        self.assertEqual(self.provider._native_refused, "", "asked again after Refresh models")

    def test_its_server_not_loaded_and_it_answers_as_text(self) -> None:
        self.fake.set(mcp_unloaded=True)
        began = time.monotonic()
        response = self.provider.invoke(self.request([{"role": "user", "content": "Read."}]), "default")
        self.assertLess(time.monotonic() - began, 40, "ended at its init")
        self.assertEqual(response.text, "as text")
        self.assertIn("did not include the agent's server", self.provider._native_refused)

    def test_approving_its_own_tools_by_itself_is_refused(self) -> None:
        self.fake.set(permission_mode="always-proceed")
        with self.assertRaises(ModelInvocationError) as said:
            self.provider.invoke(self.request([{"role": "user", "content": "Go."}]), "default")
        self.assertEqual(said.exception.availability.state, AvailabilityState.PERMISSION_DENIED)
        self.assertIn("always-proceed", said.exception.availability.reason)

    def test_passed_the_call_or_not_signed_in_it_answers_as_text(self) -> None:
        response = self.provider.invoke(self.request([{"role": "user", "content": "Go."}],
                                                     metadata={"passed_on": True}), "default")
        self.assertEqual(response.text, "as text")
        self.assertEqual(self.ran, [])
        self.fake.set(signed_in=False)
        self.provider.forget()
        with self.assertRaises(ModelInvocationError):
            self.provider.invoke(self.request([{"role": "user", "content": "Go."}]), "default")
        args = self.fake.calls()[-1]["args"]
        self.assertEqual(args[args.index("--output-format") + 1], "json", "as text: no session for it")

    def test_its_workspace_is_emptied_before_each_turn(self) -> None:
        messages = [{"role": "user", "content": "Begin."}]
        first = self.provider.invoke(self.request(messages), "default")
        folder = Path(self.fake.calls()[-1]["cwd"])
        # What a turn may have written there with its own tools (accept-edits): its hooks, a server of its own.
        (folder / ".agents" / "hooks.json").write_text("{}", encoding="utf-8")
        (folder / "left.txt").write_text("x", encoding="utf-8")
        messages += [{"role": "assistant", "content": first.text}, {"role": "user", "content": "Go on."}]
        self.provider.invoke(self.request(messages), "default")
        self.assertEqual(sorted(one.name for one in folder.iterdir()), [".agents"])
        self.assertEqual(sorted(one.name for one in (folder / ".agents").iterdir()), ["mcp_config.json"])
        config = json.loads((folder / ".agents" / "mcp_config.json").read_text(encoding="utf-8"))
        server = config["mcpServers"]["pa"]
        self.assertTrue(server["serverUrl"].startswith("http://127.0.0.1:"))
        self.assertEqual((server["enabledTools"], server["timeoutSeconds"]), (["read_file", "write_file"], -1))

    def test_a_call_with_tools_but_no_session_has_a_folder_for_itself_alone(self) -> None:
        response = self.provider.invoke(self.request([{"role": "user", "content": "Check."}], key=""), "default")
        self.assertTrue(response.session["antigravity"]["fresh"])
        self.assertFalse(Path(self.fake.calls()[-1]["cwd"]).exists(), "removed after the call")

    def test_it_is_never_confined(self) -> None:
        ok, why = self.provider.confined("default")
        self.assertFalse(ok)
        self.assertIn("allowNonWorkspaceAccess", why)
        self.assertIn("antigravity", READS_UNCONFINED)


class WithTheManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.fake = _FakeAgy()
        self.addCleanup(self.fake.close)
        self.provider = self.fake.provider(Path(self.agent.app.paths.data_dir))
        patcher = mock.patch.object(AntigravityProvider, "_read_plan_later", lambda self, force=False: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.models = self.agent.app.models
        self.models.register(self.provider)
        self.ran: list = []

    def _request(self, **kw) -> ModelRequest:
        return ModelRequest(messages=[{"role": "user", "content": "Read the notes."}], system="Do the work.",
                            tools=list(TOOLS), tool_runner=lambda name, args: self.ran.append(name) or {"ok": True},
                            task="work_run", live={"key": "run-9:0", "system": "Do the work."}, **kw)

    def test_first_on_the_list_its_turn_goes_through_the_bridge(self) -> None:
        self.models.set_chain([{"provider": "antigravity", "model": "default"},
                               {"provider": "offline", "model": "offline-1"}])
        self.fake.set(calls=[{"name": "read_file", "arguments": {"path": "notes.md"}}])
        response = self.models.invoke(self._request())
        self.assertEqual(response.provider, "antigravity")
        self.assertEqual(self.ran, ["read_file"])

    def test_passed_the_call_it_answers_as_text(self) -> None:
        first = _Scripted("first_one", kind="client")
        first.fails = EXPIRED
        self.models.register(first)
        self.models.set_chain([{"provider": "first_one", "model": "m1"},
                               {"provider": "antigravity", "model": "default"}])
        response = self.models.invoke(self._request())
        self.assertEqual((response.provider, response.text), ("antigravity", "as text"))
        self.assertEqual(self.ran, [])

    def test_a_sealed_call_is_never_given_to_it(self) -> None:
        self.models.set_chain([{"provider": "antigravity", "model": "default"},
                               {"provider": "offline", "model": "offline-1"}])
        response = self.models.invoke(self._request(sealed_reading=True))
        self.assertEqual(response.provider, "offline", "passed over: it reads where nothing confines it")
        self.models.set_chain([{"provider": "antigravity", "model": "default"}])
        with self.assertRaises(ModelUnavailable) as said:
            self.models.invoke(self._request(sealed_reading=True))
        self.assertEqual(said.exception.availability.state, AvailabilityState.PERMISSION_DENIED)
        self.assertIn("allowNonWorkspaceAccess", said.exception.availability.reason)
        self.assertEqual(self.fake.calls(), [], "agy never started for it")


if __name__ == "__main__":
    unittest.main()
