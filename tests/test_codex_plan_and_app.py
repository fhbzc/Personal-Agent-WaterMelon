"""CODEX'S PLAN READ AHEAD, ITS SMALL MODEL, AND THE CHATGPT DESKTOP APP (the user, 2026-11-23: "另外你gpt codex什么的也有token低的
extraction吧" - "包括gpt desktop也做").

A FAKE codex only (a small script standing in for `codex` wherever this application starts it), a fake CODEX_HOME and
fake app folders; nothing reaches the network: its windows read off token_count events and off its app-server's
account/rateLimits/read; 93% of the weekly window pauses; the limit error as before - and the call passed on, its room
closed; its small model picked from its own catalog; the ChatGPT app found, its sign-in shared or not, and said so;
Sign in driving `codex login`, Log out `codex logout`."""

from __future__ import annotations

import json
import os
import plistlib
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from support import TemporaryAgent

from personalized_agent.common import children
from personalized_agent.models import usage_budget
from personalized_agent.models.base import AvailabilityState, CredentialState, ModelInvocationError, ModelRequest
from personalized_agent.models.providers import account_login, cli_client
from personalized_agent.models.providers import codex_provider as cx
from personalized_agent.models.providers.codex_provider import CodexProvider

FAKE = r'''
import json, os, sys, time
state_path = os.environ["FAKE_CODEX_STATE"]
def load():
    return json.load(open(state_path, encoding="utf-8"))
def save(state):
    json.dump(state, open(state_path + ".new", "w", encoding="utf-8")); os.replace(state_path + ".new", state_path)
state = load()
args = sys.argv[1:]
with open(os.environ["FAKE_CODEX_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps({"args": args}) + "\n")
def out(one):
    sys.stdout.write(json.dumps(one) + "\n"); sys.stdout.flush()
if args == ["login", "status"]:
    if state.get("signed_in"):
        print("Logged in using ChatGPT"); sys.exit(0)
    sys.stderr.write("Not logged in\n"); sys.exit(1)
if args == ["login"]:
    print("Starting local login server on http://localhost:1455.", flush=True)
    print("If your browser did not open, navigate to this URL to authenticate:", flush=True)
    print("https://auth.openai.example.test/oauth/authorize?client=codex", flush=True)
    time.sleep(0.5)
    state = load(); state["signed_in"] = True; save(state)
    print("Successfully logged in", flush=True)
    sys.exit(0)
if args == ["logout"]:
    state["signed_in"] = False; save(state); print("Successfully logged out"); sys.exit(0)
if args[:2] == ["exec", "--help"]:
    print("--ignore-user-config --ignore-rules"); sys.exit(0)
now = time.time()
if "app-server" in args:
    for line in sys.stdin:
        msg = json.loads(line)
        if msg.get("method") == "initialize":
            out({"id": msg["id"], "result": {}})
        elif msg.get("method") == "account/rateLimits/read":
            out({"method": "account/rateLimits/updated", "params": {}})
            out({"id": msg["id"], "result": {"rateLimits": {"limitId": "codex",
                "primary": {"usedPercent": 20, "windowDurationMins": 300, "resetsAt": int(now + 3600)},
                "secondary": {"usedPercent": state.get("week", 93), "windowDurationMins": 10080,
                              "resetsAt": int(now + 2 * 86400)}}}})
        elif msg.get("method") == "model/list":
            out({"id": msg["id"], "result": {"data": [{"model": "gpt-6.2-sol"}, {"model": "gpt-6-luna"}],
                                             "nextCursor": None}})
    sys.exit(0)
if args[:1] == ["exec"]:
    sys.stdin.read()
    if state.get("mode") == "limit":
        sys.stderr.write("You’ve hit your usage limit. Try again at 3:45 PM.\n"); sys.exit(1)
    out({"type": "thread.started", "thread_id": "t"})
    if state.get("token_count"):
        out({"id": "0", "msg": {"type": "token_count", "info": None, "rate_limits": {
            "primary": {"used_percent": 12.0, "window_minutes": 300, "resets_at": int(now + 3600)},
            "secondary": {"used_percent": 93.0, "window_minutes": 10080, "resets_at": int(now + 2 * 86400)},
            "credits": {"has_credits": True, "unlimited": False, "balance": "42"}}}})
    out({"type": "item.completed", "item": {"id": "i", "type": "agent_message", "text": "fake codex answer"}})
    out({"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 60, "output_tokens": 7}})
    sys.exit(0)
sys.exit(2)
'''


class _FakeCodex:
    """The fake `codex`: every start of a program named codex - by children.run, children.popen or a sign-in's
    terminal - runs this script instead; its state, a log, and a CODEX_HOME of its own."""

    def __init__(self, test: unittest.TestCase) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="pa-fake-codex-"))
        test.addCleanup(shutil.rmtree, self.dir, True)
        self.script = self.dir / "codex_fake.py"
        self.script.write_text(FAKE, encoding="utf-8")
        self.state_path, self.log_path = self.dir / "state.json", self.dir / "log.jsonl"
        self.state_path.write_text(json.dumps({"signed_in": True}), encoding="utf-8")
        self.log_path.write_text("", encoding="utf-8")
        self.home = self.dir / "codex_home"
        self.home.mkdir()
        env = mock.patch.dict(os.environ, {"FAKE_CODEX_STATE": str(self.state_path),
                                           "FAKE_CODEX_LOG": str(self.log_path), "CODEX_HOME": str(self.home)})
        env.start()
        test.addCleanup(env.stop)
        real_run, real_popen = children.run, children.popen

        def rewrite(command):
            command = list(command)
            return [sys.executable, str(self.script), *command[1:]] if command and command[0] == "codex" else command
        for name, real in (("run", real_run), ("popen", real_popen)):
            patcher = mock.patch.object(children, name, lambda command, *a, _real=real, **k: _real(rewrite(command),
                                                                                                    *a, **k))
            patcher.start()
            test.addCleanup(patcher.stop)
        patcher = mock.patch.object(cli_client, "terminal_transport",
                                    lambda command, env=None, cwd=None: account_login.PipeTransport(
                                        rewrite(command), env=env, cwd=cwd))
        patcher.start()
        test.addCleanup(patcher.stop)

    def set(self, **values) -> None:
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        state.update(values)
        self.state_path.write_text(json.dumps(state), encoding="utf-8")

    def calls(self) -> list:
        return [json.loads(line)["args"] for line in self.log_path.read_text(encoding="utf-8").splitlines() if line]


def _codex(data_dir=None) -> CodexProvider:
    provider = CodexProvider(data_dir=data_dir)
    provider.executable = lambda: "codex"
    provider.desktop_app = lambda: {"found": False, "name": "ChatGPT", "path": "", "kind": "",
                                    "shares_sign_in": False, "note": ""}
    return provider


def _ask() -> ModelRequest:
    return ModelRequest(messages=[{"role": "user", "content": "hi"}], task="agent_instruction")


class TheWindowsReadTests(unittest.TestCase):
    def test_a_snapshot_in_either_spelling(self) -> None:
        now = 1_800_000_000.0
        snake = {"primary": {"used_percent": 12.5, "window_minutes": 300, "resets_at": now + 60},
                 "secondary": {"used_percent": 130.0, "window_minutes": 10080, "resets_at": now + 600},
                 "credits": {"has_credits": True, "unlimited": False, "balance": "17.5"}}
        windows, credits = cx.codex_windows(snake, now)
        self.assertAlmostEqual(windows["5h"]["share"], 0.125)
        self.assertEqual((windows["7d"]["share"], windows["7d"]["status"]), (1.0, "rejected"), "past 100: full")
        self.assertEqual(windows["7d"]["resets"], now + 600)
        self.assertEqual(credits, "Credits: 17.5")
        camel = {"primary": {"usedPercent": 40, "windowDurationMins": 300, "resetsAt": now + 5},
                 "secondary": {"usedPercent": 93, "windowDurationMins": 10080, "resetsAt": now + 9}}
        windows, _ = cx.codex_windows(camel, now)
        self.assertAlmostEqual(windows["7d"]["share"], 0.93)
        older = {"primary": {"used_percent": 50, "resets_in_seconds": 120}}
        self.assertEqual(cx.codex_windows(older, now)[0]["5h"]["resets"], now + 120, "an older Codex's words")
        line = json.dumps({"id": "1", "msg": {"type": "token_count", "rate_limits": snake}})
        self.assertEqual(cx.rate_limits_in("x\n" + line + "\n{}"), snake)
        rollout = json.dumps({"type": "event_msg", "payload": {"type": "token_count", "rate_limits": camel}})
        self.assertEqual(cx.rate_limits_in(rollout), camel)
        self.assertIsNone(cx.rate_limits_in(json.dumps({"type": "turn.completed", "usage": {}})))


class ThePlanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("usage_keep_for_me", 30)
        self.budget = self.app.usage_budget
        usage_budget.BUDGET = self.budget
        self.fake = _FakeCodex(self)
        self.provider = _codex(str(self.app.paths.data_dir))
        self.provider._read_plan_later = lambda force=False: None
        self.app.models.register(self.provider)
        self.app.models.set_chain([{"provider": "codex", "model": "gpt-6.2-sol"},
                                   {"provider": "offline", "model": "offline-1"}])

    def test_token_count_events_kept_as_its_windows_and_93_percent_pauses(self) -> None:
        self.fake.set(token_count=True)
        response = self.provider.invoke(_ask(), "gpt-6.2-sol")
        self.assertEqual(response.text, "fake codex answer")
        self.assertEqual((response.usage.input_tokens, response.usage.cached_input_tokens), (40, 60))
        self.assertAlmostEqual(self.budget.share(provider="codex")["7d"], 0.93)
        self.assertAlmostEqual(self.budget.share(provider="codex")["5h"], 0.12)
        self.assertEqual(self.budget.level(), "pause", "Codex first: its own room")
        self.assertIn("background", self.budget.check("list grouping"))
        self.assertEqual(self.budget.check("agent_instruction"), "")
        self.assertEqual(self.budget.status()["credits"], "Credits: 42")
        self.assertEqual(self.budget.level(provider="claude_code"), "normal", "Claude Code's untouched")

    def test_its_app_server_read_headless(self) -> None:
        said = self.provider.read_plan()
        self.assertTrue(said["read"], said)
        self.assertIn(["app-server", "--listen", "stdio://", "-c", 'sandbox_mode="read-only"', "-c",
                       'approval_policy="never"'], self.fake.calls())
        self.assertFalse(any(one[:1] == ["exec"] and "--help" not in one for one in self.fake.calls()),
                         "no model asked anything")
        self.assertEqual(self.budget.level(provider="codex"), "pause")
        from personalized_agent.api.routes import build_routes
        routes = build_routes(self.app)

        class Request(dict):
            def require(self, key):
                return self[key]
        line = routes[("GET", "/api/usage/budget")](Request())
        self.assertEqual((line["applies"], line["provider"], line["level"], line["window"]),
                         (True, "codex", "pause", "7d"))
        said = routes[("POST", "/api/models/client/refresh")](Request(provider="codex"))
        self.assertTrue(said["plan"]["read"])
        self.assertIn("gpt-6-luna", [one["id"] for one in said["models"]])

    def test_the_limit_error_as_before_and_the_call_passed_on(self) -> None:
        self.fake.set(mode="limit")
        with self.assertRaises(ModelInvocationError) as said:
            self.provider.invoke(_ask(), "gpt-6.2-sol")
        verdict = said.exception.availability
        self.assertEqual((verdict.state, verdict.rate_limit_status), (AvailabilityState.RATE_LIMITED, "3:45 PM"))
        self.assertEqual(self.budget.level(provider="codex"), "blocked")
        back = self.budget.standing(provider="codex")["back"].astimezone()
        self.assertEqual((back.hour, back.minute), (15, 45), "closed till the time it said")
        self.budget._set("usage.blocked_until.codex", "")
        response = self.app.models.invoke(_ask())
        self.assertEqual(response.provider, "offline", "the next on the list answered")


class SmallModelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="pa-codex-home-"))
        self.addCleanup(shutil.rmtree, self.home, True)
        env = mock.patch.dict(os.environ, {"CODEX_HOME": str(self.home)})
        env.start()
        self.addCleanup(env.stop)

    def test_picked_from_its_own_catalog_never_a_name_written_here(self) -> None:
        provider = _codex()
        self.assertEqual(provider.small_model_for("gpt-6.2-sol"), "", "nothing read: the manager's own")
        (self.home / "models_cache.json").write_text(json.dumps({"models": [
            {"slug": one, "visibility": "list"} for one in ("gpt-6.2-sol", "gpt-6.1-sol", "gpt-6.1-terra",
                                                            "gpt-6-luna")]}), encoding="utf-8")
        self.assertEqual(provider.small_model_for("gpt-6.1-sol"), "gpt-6.1-terra", "its own version's fast one")
        self.assertEqual(provider.small_model_for("gpt-6-sol"), "gpt-6-luna")
        self.assertEqual(provider.small_model_for("gpt-6-luna"), "gpt-6-luna", "already a fast one")
        (self.home / "models_cache.json").write_text(json.dumps({"models": [
            {"slug": "gpt-7-sol", "visibility": "list"}, {"slug": "gpt-7-luna", "visibility": "list"}]}),
            encoding="utf-8")
        self.assertEqual(provider.small_model_for("gpt-7-sol"), "gpt-7-luna", "a new catalog, its own names")
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        agent.app.models.register(provider)
        self.assertEqual(agent.app.models.small_default("codex", "gpt-7-sol"), "gpt-7-luna")


class ChatGptAppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = Path(tempfile.mkdtemp(prefix="pa-chatgpt-app-"))
        self.addCleanup(shutil.rmtree, self.folder, True)

    def _places(self, *made):
        places = []
        for name, kind in made:
            (self.folder / name).mkdir(parents=True, exist_ok=True)
            places.append((str(self.folder / name.split("_")[0]) + "_*" if "_" in name else str(self.folder / name),
                           kind))
        return places

    def test_the_new_app_shares_codex_s_sign_in_and_is_said_to(self) -> None:
        with mock.patch.object(cx, "chatgpt_app_places", return_value=self._places(("OpenAI.Codex_2p2n", "codex"))):
            found = cx.find_chatgpt_app()
            self.assertEqual((found["found"], found["name"], found["shares_sign_in"]), (True, "ChatGPT", True))
            fake = _FakeCodex(self)
            provider = CodexProvider()
            provider.executable = lambda: "codex"
            status = provider.get_auth_status()
            self.assertEqual(status.state, CredentialState.AUTHENTICATED)
            self.assertEqual(status.detail, "Signed in through the ChatGPT app - Codex uses it")
            self.assertEqual(fake.calls()[-1], ["login", "status"], "asked of the CLI: the probe")
            model = provider.capability_model()["cli_client"]
            self.assertTrue(model["desktop_app"]["shares_sign_in"])

    def test_classic_shares_nothing_and_sign_in_drives_codex_login(self) -> None:
        with mock.patch.object(cx, "chatgpt_app_places",
                               return_value=self._places(("OpenAI.ChatGPT-Desktop_x1", "classic"))):
            found = cx.find_chatgpt_app()
            self.assertEqual((found["name"], found["shares_sign_in"]), ("ChatGPT Classic", False))
            fake = _FakeCodex(self)
            fake.set(signed_in=False)
            provider = CodexProvider()
            provider.executable = lambda: "codex"
            status = provider.get_auth_status()
            self.assertEqual(status.state, CredentialState.AUTHENTICATION_REQUIRED)
            self.assertIn("not shared", status.detail)
            with mock.patch.object(cli_client, "PROBE_EVERY", 0.3), \
                    mock.patch.object(cli_client.webbrowser, "open", side_effect=lambda url: None):
                said = provider.start_account_login()
                self.addCleanup(provider.cancel_account_login)
                self.assertEqual(said["authorization_url"],
                                 "https://auth.openai.example.test/oauth/authorize?client=codex")
                until = time.monotonic() + 20
                while time.monotonic() < until and provider.account_login_status()["state"] != "completed":
                    time.sleep(0.1)
            self.assertEqual(provider.account_login_status()["state"], "completed")
            self.assertIn(["login"], fake.calls(), "codex login, the browser sign-in")
            provider._status_cache = None
            self.assertEqual(provider.get_auth_status().state, CredentialState.AUTHENTICATED)
            status = provider.logout()
            self.assertEqual(status.state, CredentialState.NOT_CONFIGURED, status.detail)
            self.assertIn(["logout"], fake.calls())

    def test_a_mac_app_told_apart_by_its_bundle(self) -> None:
        for bundle, kind in (("com.openai.codex", "codex"), ("com.openai.chat", "classic")):
            app = self.folder / f"{bundle}.app"
            (app / "Contents").mkdir(parents=True)
            with open(app / "Contents" / "Info.plist", "wb") as handle:
                plistlib.dump({"CFBundleIdentifier": bundle}, handle)
            self.assertEqual(cx._mac_kind(str(app)), kind)

    def test_no_app_found(self) -> None:
        with mock.patch.object(cx, "chatgpt_app_places", return_value=[(str(self.folder / "none"), "codex")]):
            self.assertFalse(cx.find_chatgpt_app()["found"])

    @unittest.skipUnless(sys.platform.startswith("win"), "the ChatGPT app's own codex is looked for on Windows")
    def test_no_codex_cli_the_chatgpt_app_s_own_newest_is_used(self) -> None:
        # the user, 2026-11-24: the ChatGPT app alone enough, as the Claude app's own Claude Code is
        bins = self.folder / "OpenAI" / "Codex" / "bin"
        for build, when in (("1a2b", 1_000_000), ("3c4d", 2_000_000), ("5e6f", None)):
            (bins / build).mkdir(parents=True)
            if when is not None:
                program = bins / build / "codex.exe"
                program.write_bytes(b"made up")
                os.utime(program, (when, when))
        (bins / "5e6f" / "rg.exe").write_bytes(b"made up")           # a folder of another program's: not codex
        newest = str(bins / "3c4d" / "codex.exe")
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.folder)}):
            self.assertEqual(cx.chatgpt_app_codex(), [newest, str(bins / "1a2b" / "codex.exe")])
            with mock.patch("shutil.which", return_value=None), \
                    mock.patch("personalized_agent.platform_layer.programs.current_path", return_value=""):
                provider = CodexProvider()
                self.assertEqual(provider.executable(), newest)
            with mock.patch("shutil.which", return_value=r"C:\tools\codex.exe"):
                self.assertEqual(CodexProvider().executable(), r"C:\tools\codex.exe", "the CLI first")
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": str(self.folder / "none")}):
            self.assertEqual(cx.chatgpt_app_codex(), [])


if __name__ == "__main__":
    unittest.main()
