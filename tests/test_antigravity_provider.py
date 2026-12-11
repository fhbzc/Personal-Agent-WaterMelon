"""GOOGLE ANTIGRAVITY - ITS agy CLI AND ITS DESKTOP APP - AS A MODEL (the user, 2026-11-23: "另外你那个登录软件，要支持google
antigravity 的cli和desktop"; "要注意要有对应的小模型，token plan extraction, 基于token plan的限制等等").

Everything here runs a FAKE agy (a small script, FAKE below), never the real one, and nothing reaches the network: found
or not, signed in or not - or through the desktop app -, a call's text and usage, the fallback on a limit, its model
list and its small model, the sign-in (its link captured, its code handed back, or the browser left to agy), the
sign-out (its /logout), its plan read headless into the room kept per provider, and the Settings' rows."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.models import usage_budget
from personalized_agent.models.base import AvailabilityState, CredentialState, ModelRequest
from personalized_agent.models.providers import account_login
from personalized_agent.models.providers import antigravity_provider as ag
from personalized_agent.models.providers.antigravity_provider import AntigravityProvider

FAKE = r'''
import json, os, sys, time
state_path = os.environ["FAKE_AGY_STATE"]
def load():
    with open(state_path, encoding="utf-8") as handle:
        return json.load(handle)
def save(state):
    with open(state_path + ".new", "w", encoding="utf-8") as handle:
        json.dump(state, handle)
    os.replace(state_path + ".new", state_path)
def out(text):
    sys.stdout.write(text + "\n")
    sys.stdout.flush()
args = sys.argv[1:]
with open(os.environ["FAKE_AGY_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps({"args": args, "cwd": os.getcwd(),
                             "no_update": os.environ.get("AGY_CLI_DISABLE_AUTO_UPDATE")}) + "\n")
state = load()
if args == ["--version"]:
    out("agy 1.4.0"); sys.exit(0)
if args == ["models"]:
    if not state.get("signed_in"):
        sys.stderr.write("Error: authentication required. Run agy to sign in.\n"); sys.exit(1)
    out("Available models:")
    for slug, name in state.get("models", [["gemini-4-neon-high", "Gemini 4 Neon (High)"],
                                           ["gemini-4-flash-medium", "Gemini 4 Flash (Medium)"],
                                           ["gemini-4-flash-low", "Gemini 4 Flash (Low)"],
                                           ["gemini-3.8-flash-medium", "Gemini 3.8 Flash (Medium)"]]):
        out("  " + slug + "    " + name)
    sys.exit(0)
if args[:2] == ["-p", "/usage"]:
    out(state.get("usage_report", "Usage\nWeekly limit: 93% used - resets in 2 days\n5-hour limit: 10% used - resets in 3h\nCredits: 120 remaining"))
    sys.exit(0)
def envelope(response):
    mode = state.get("mode", "ok")
    if not state.get("signed_in") or mode == "auth":
        return {"status": "ERROR", "error": "authentication required", "usage": {}}, 1
    if mode == "quota":
        return {"status": "ERROR", "error": "RESOURCE_EXHAUSTED: quota exceeded for your weekly limit, try again in 3h",
                "usage": {}}, 1
    return {"conversation_id": "c-1", "status": "SUCCESS", "response": response, "duration_seconds": 1.0,
            "num_turns": 1, "usage": {"input_tokens": 10415, "output_tokens": 657, "thinking_tokens": 616,
                                      "cache_read_tokens": 8113, "total_tokens": 11072}}, 0
if "-p" in args:
    prompt = args[args.index("-p") + 1]
    with open(state_path + ".prompt", "w", encoding="utf-8") as handle:
        handle.write(prompt)
    said, code = envelope(state.get("answer") or "fake answer")
    if state.get("soft_denied") and code == 0:
        sys.stderr.write("Tool run_command was not allowed: soft-denied. Allow it with /permissions.\n")
    out(json.dumps(said)); sys.exit(code)
if "--input-format" in args:
    prompt = json.loads(sys.stdin.readline())["message"]["content"]
    with open(state_path + ".prompt", "w", encoding="utf-8") as handle:
        handle.write(prompt)
    said, code = envelope("streamed answer")
    out(json.dumps({"type": "init"}))
    if code == 0:
        out(json.dumps({"type": "step_update", "text_delta": "streamed answer"}))
    out(json.dumps(dict(said, type="result")))
    sys.exit(code)
if state.get("signed_in"):
    out("agy 1.4.0 - type a message, or /help")
    for line in sys.stdin:
        if line.strip() == "/logout":
            state = load(); state["signed_in"] = False; save(state)
            out("Signed out."); sys.exit(0)
    sys.exit(0)
out("How would you like to sign in?")
out("> Google OAuth")
out("  Use a Google Cloud project")
sys.stdin.readline()
if state.get("login") == "browser":
    out("Opening your browser to sign in: https://accounts.example.test/o/oauth2/auth?client=agy")
    time.sleep(0.5)
    state = load(); state["signed_in"] = True; save(state)
    for line in sys.stdin:
        pass
    sys.exit(0)
out("Go to this link to sign in: https://accounts.example.test/o/oauth2/auth?client=agy&flow=paste")
out("Paste the authorization code here:")
code = sys.stdin.readline().strip()
if code == "good-code":
    state = load(); state["signed_in"] = True; save(state)
    out("Signed in. Welcome to Antigravity.")
    for line in sys.stdin:
        pass
    sys.exit(0)
out("Authentication error: the code was not accepted")
sys.exit(1)
'''


class _FakeAgy:
    """The fake agy in a temporary folder: its state (signed in, the mode of its answers) and a log of each start."""

    def __init__(self) -> None:
        self.dir = Path(tempfile.mkdtemp(prefix="pa-fake-agy-"))
        self.script = self.dir / "agy_fake.py"
        self.script.write_text(FAKE, encoding="utf-8")
        self.state_path = self.dir / "state.json"
        self.log_path = self.dir / "log.jsonl"
        self.log_path.write_text("", encoding="utf-8")
        self.set(signed_in=True)
        self.env = mock.patch.dict(os.environ, {"FAKE_AGY_STATE": str(self.state_path),
                                                "FAKE_AGY_LOG": str(self.log_path)})
        self.env.start()

    def set(self, **values) -> None:
        state = json.loads(self.state_path.read_text(encoding="utf-8")) if self.state_path.exists() else {}
        state.update(values)
        self.state_path.write_text(json.dumps(state), encoding="utf-8")

    def state(self) -> dict:
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def calls(self) -> list:
        return [json.loads(line) for line in self.log_path.read_text(encoding="utf-8").splitlines() if line]

    def prompt(self) -> str:
        return (self.dir / "state.json.prompt").read_text(encoding="utf-8")

    def provider(self, data_dir: Path) -> AntigravityProvider:
        provider = AntigravityProvider(data_dir=str(data_dir))
        provider.executable = lambda: str(self.script)
        provider._base = lambda cli: [sys.executable, str(self.script)]
        return provider

    def close(self) -> None:
        self.env.stop()
        shutil.rmtree(self.dir, ignore_errors=True)


def _pipes(command, env=None, cwd=None):
    """A terminal stand-in: the fake over plain pipes (the real one runs in a terminal this application owns)."""
    return account_login.PipeTransport(command, env=env, cwd=cwd)


def _wait(condition, seconds: float = 20.0) -> bool:
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if condition():
            return True
        time.sleep(0.1)
    return False


class _WithFake(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = _FakeAgy()
        self.addCleanup(self.fake.close)
        self.data = Path(tempfile.mkdtemp(prefix="pa-agy-data-"))
        self.addCleanup(shutil.rmtree, self.data, True)
        self.provider = self.fake.provider(self.data)
        # No plan read in the background unless a test asks for one.
        patcher = mock.patch.object(AntigravityProvider, "_read_plan_later", lambda self, force=False: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.no_app = mock.patch.object(ag, "find_desktop_app",
                                        return_value={"found": False, "name": "", "path": "", "kind": ""})
        self.no_app.start()
        self.addCleanup(self.no_app.stop)


class FoundOrNotTests(unittest.TestCase):
    def test_on_the_path_then_in_its_install_folder_and_else_not_found(self) -> None:
        folder = Path(tempfile.mkdtemp(prefix="pa-agy-found-"))
        self.addCleanup(shutil.rmtree, folder, True)
        name = "agy.exe" if os.name == "nt" else "agy"
        on_path, installed = folder / "path", folder / "installed"
        for one in (on_path, installed):
            one.mkdir()
            (one / name).write_bytes(b"")
            (one / name).chmod(0o755)
        from personalized_agent.platform_layer import programs
        with mock.patch.object(programs, "current_path", return_value=str(folder / "nowhere")), \
                mock.patch.object(programs, "usual_places", return_value=[]):
            provider = AntigravityProvider()
            with mock.patch.dict(os.environ, {"PATH": str(on_path)}), \
                    mock.patch.object(ag, "cli_places", return_value=[str(installed / name)]):
                self.assertEqual(Path(provider.executable()).parent, on_path)
            with mock.patch.dict(os.environ, {"PATH": str(folder / "nowhere")}), \
                    mock.patch.object(ag, "cli_places", return_value=[str(installed / name)]):
                self.assertEqual(Path(provider.executable()).parent, installed, "not on PATH: its install folder")
            with mock.patch.dict(os.environ, {"PATH": str(folder / "nowhere")}), \
                    mock.patch.object(ag, "cli_places", return_value=[str(folder / "gone" / name)]), \
                    mock.patch.object(ag, "find_desktop_app", return_value={"found": False, "name": "", "path": "",
                                                                            "kind": ""}):
                self.assertIsNone(provider.executable())
                status = provider.get_auth_status()
                self.assertEqual(status.state, CredentialState.NOT_CONFIGURED)
                self.assertEqual(provider.check_availability("default").state, AvailabilityState.PROVIDER_UNAVAILABLE)
                methods = provider.describe_auth_methods()
                self.assertFalse(methods[0].available)
                self.assertIn(ag.install_command(), methods[0].remedy, "how to install it, never installed from here")

    def test_its_install_folders_are_the_documented_ones(self) -> None:
        places = ag.cli_places()
        if os.name == "nt":
            self.assertTrue(places[0].endswith(os.path.join("agy", "bin", "agy.exe")))
            self.assertIn("install.ps1", ag.install_command())
        else:
            self.assertTrue(places[0].endswith(os.path.join(".local", "bin", "agy")))
            self.assertIn("install.sh", ag.install_command())

    def test_the_desktop_app_is_found_where_it_is_put(self) -> None:
        folder = Path(tempfile.mkdtemp(prefix="pa-agy-app-"))
        self.addCleanup(shutil.rmtree, folder, True)
        (folder / "Antigravity.exe").write_bytes(b"")
        with mock.patch.object(ag, "desktop_places", return_value=[(str(folder / "Antigravity.exe"), "app")]):
            found = ag.find_desktop_app()
        self.assertEqual((found["found"], found["name"], found["kind"]), (True, "Antigravity", "app"))
        with mock.patch.object(ag, "desktop_places", return_value=[(str(folder / "Nothing.exe"), "app")]):
            if sys.platform.startswith("win") or sys.platform == "darwin":
                self.assertFalse(ag.find_desktop_app()["found"])

    def test_the_app_without_agy_says_to_install_agy(self) -> None:
        provider = AntigravityProvider()
        provider.executable = lambda: None
        with mock.patch.object(ag, "find_desktop_app", return_value={"found": True, "name": "Antigravity",
                                                                    "path": "x", "kind": "app"}):
            status = provider.get_auth_status()
            model = provider.capability_model()
        self.assertEqual(status.state, CredentialState.NOT_CONFIGURED)
        self.assertIn("install agy", status.detail)
        self.assertFalse(model["antigravity"]["installed"])
        self.assertTrue(model["antigravity"]["desktop_app"]["found"])
        self.assertEqual(model["antigravity"]["install_command"], ag.install_command())


class SignedInTests(_WithFake):
    def test_signed_in_not_signed_in_and_through_the_desktop_app(self) -> None:
        status = self.provider.get_auth_status()
        self.assertEqual(status.state, CredentialState.AUTHENTICATED)
        self.assertEqual(self.fake.calls()[-1]["args"], ["models"], "asked of agy models: no model asked anything")
        self.assertEqual(self.fake.calls()[-1]["no_update"], "true", "its self-updater off")
        self.assertNotEqual(Path(self.fake.calls()[-1]["cwd"]).resolve(), Path.cwd().resolve())
        self.assertTrue(str(Path(self.fake.calls()[-1]["cwd"]).resolve()).startswith(str(self.data.resolve())),
                        "run in a folder of its own")
        self.fake.set(signed_in=False)
        self.provider.forget()
        status = self.provider.get_auth_status()
        self.assertEqual(status.state, CredentialState.AUTHENTICATION_REQUIRED)
        self.assertEqual(self.provider.check_availability("default").state,
                         AvailabilityState.AUTHENTICATION_REQUIRED)
        # Signed in to the desktop app: the credentials are shared, so agy is signed in - and it is said so.
        self.fake.set(signed_in=True)
        self.provider.forget()
        with mock.patch.object(ag, "find_desktop_app", return_value={"found": True, "name": "Antigravity",
                                                                    "path": "C:/x/Antigravity.exe", "kind": "app"}):
            status = self.provider.get_auth_status()
        self.assertEqual(status.state, CredentialState.AUTHENTICATED)
        self.assertEqual(status.detail, "Signed in through the Antigravity app - the agy CLI uses it")

    def test_the_probe_is_kept_a_while(self) -> None:
        self.provider.get_auth_status()
        self.provider.get_auth_status()
        self.assertEqual(len([one for one in self.fake.calls() if one["args"] == ["models"]]), 1)


class ACallTests(_WithFake):
    def _request(self, text="Hello", **kwargs) -> ModelRequest:
        return ModelRequest(messages=[{"role": "user", "content": text}], system="Be brief.", task="agent_instruction",
                            **kwargs)

    def test_its_text_and_usage(self) -> None:
        response = self.provider.invoke(self._request(), "gemini-4-neon-high")
        self.assertEqual((response.text, response.provider, response.model),
                         ("fake answer", "antigravity", "gemini-4-neon-high"))
        # The docs' own example: input 10415 (8113 of it from the cache), output 657 (its 616 of thinking inside).
        self.assertEqual((response.usage.input_tokens, response.usage.cached_input_tokens,
                          response.usage.output_tokens), (2302, 8113, 657))
        args = self.fake.calls()[-1]["args"]
        self.assertEqual(args[0], "-p")
        self.assertIn("--output-format", args)
        self.assertEqual(args[args.index("--output-format") + 1], "json")
        self.assertEqual(args[args.index("--model") + 1], "gemini-4-neon-high")
        self.assertIn("--sandbox", args)
        # Never auto or plan, which headless would take by itself where auto is there (the user, 2026-11-24).
        self.assertEqual(args[args.index("--mode") + 1], "accept-edits")
        self.assertIn("--disable-slash-commands", args)
        for never in ("auto", "plan", "--dangerously-skip-permissions", "--add-dir"):
            self.assertNotIn(never, args)
        prompt = self.fake.prompt()
        self.assertTrue(prompt.startswith("System instructions:\nBe brief."), "the system text at its head")
        self.assertIn("User: Hello", prompt)
        self.assertEqual(self.provider.usage().request_count, 1)

    def test_default_sends_no_model_and_an_effort_is_passed(self) -> None:
        self.provider.invoke(self._request(reasoning_effort="low"), "default")
        args = self.fake.calls()[-1]["args"]
        self.assertNotIn("--model", args)
        self.assertEqual(args[args.index("--effort") + 1], "low")

    def test_a_long_prompt_goes_on_its_input_as_one_stream_line(self) -> None:
        response = self.provider.invoke(self._request("x" * (ag.ARG_MOST + 10)), "default")
        self.assertEqual(response.text, "streamed answer")
        args = self.fake.calls()[-1]["args"]
        self.assertIn("--input-format", args)
        self.assertNotIn("-p", args)
        self.assertIn("x" * 100, self.fake.prompt())

    def test_a_soft_denied_tool_still_answers(self) -> None:
        self.fake.set(soft_denied=True)
        self.assertEqual(self.provider.invoke(self._request(), "default").text, "fake answer")

    def test_not_signed_in_and_a_limit_as_the_app_s_states(self) -> None:
        from personalized_agent.models.base import ModelInvocationError
        self.fake.set(mode="auth")
        with self.assertRaises(ModelInvocationError) as said:
            self.provider.invoke(self._request(), "default")
        self.assertEqual(said.exception.availability.state, AvailabilityState.AUTHENTICATION_REQUIRED)
        self.fake.set(mode="quota")
        with mock.patch.object(usage_budget, "BUDGET", None), self.assertRaises(ModelInvocationError) as said:
            self.provider.invoke(self._request(), "default")
        verdict = said.exception.availability
        self.assertEqual(verdict.state, AvailabilityState.RATE_LIMITED)
        self.assertIn("usage limit reached", verdict.reason)
        from personalized_agent.models.manager import switches
        self.assertTrue(switches(verdict), "a limit hands the call to the next on the list")

    def test_its_words_for_each_trouble(self) -> None:
        self.assertEqual(ag.translate("Error: authentication required").state,
                         AvailabilityState.AUTHENTICATION_REQUIRED)
        self.assertEqual(ag.translate("429 Too Many Requests").state, AvailabilityState.RATE_LIMITED)
        self.assertEqual(ag.translate("Your five-hour limit is exhausted").state, AvailabilityState.RATE_LIMITED)
        self.assertEqual(ag.translate("You are out of credits").state, AvailabilityState.SUBSCRIPTION_REQUIRED)
        self.assertEqual(ag.translate("unknown model: gemini-0").state, AvailabilityState.MODEL_UNAVAILABLE)
        self.assertEqual(ag.translate("something odd").state, AvailabilityState.UNKNOWN_ERROR)

    def test_text_only(self) -> None:
        from personalized_agent.models.vision import sees_images
        self.assertFalse(sees_images("antigravity", "gemini-4-neon-high"))


class FallbackOnALimitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.fake = _FakeAgy()
        self.addCleanup(self.fake.close)
        self.provider = self.fake.provider(Path(self.agent.app.paths.data_dir))
        patcher = mock.patch.object(AntigravityProvider, "_read_plan_later", lambda self, force=False: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.agent.app.models.register(self.provider)

    def test_a_limit_passes_the_call_to_the_next_and_the_room_closes(self) -> None:
        models = self.agent.app.models
        models.set_chain([{"provider": "antigravity", "model": "default"},
                          {"provider": "offline", "model": "offline-1"}])
        self.fake.set(mode="quota")
        usage_budget.BUDGET = self.agent.app.usage_budget
        response = models.invoke(ModelRequest(messages=[{"role": "user", "content": "hi"}], task="agent_instruction"))
        self.assertEqual(response.provider, "offline", "the next on the list answered")
        self.assertEqual(self.agent.app.usage_budget.level(provider="antigravity"), "blocked",
                         "the limit closes its room till it resets")
        self.assertEqual(self.agent.app.usage_budget.level(provider="claude_code"), "normal", "Claude Code's untouched")


class ModelListTests(_WithFake):
    def test_listed_by_agy_kept_over_a_restart_and_never_asked_by_settings(self) -> None:
        self.assertEqual([one.id for one in self.provider.list_models()][:1], ["default"])
        self.provider.refresh_models()
        ids = [one.id for one in self.provider.list_models()]
        self.assertEqual(ids, ["default", "gemini-4-neon-high", "gemini-4-flash-medium", "gemini-4-flash-low",
                               "gemini-3.8-flash-medium"])
        again = self.fake.provider(self.data)
        before = len(self.fake.calls())
        self.assertEqual([one.id for one in again.list_models()], ids, "kept in the app's own file")
        self.assertEqual(len(self.fake.calls()), before, "listing never starts agy")
        self.assertTrue(again.accepts_model_id("gemini-9-new"))
        self.assertFalse(again.accepts_model_id("Not A Model"))

    def test_its_small_model_is_a_fast_one_it_lists(self) -> None:
        self.assertEqual(self.provider.small_model_for("gemini-4-neon-high"), "gemini-4-neon-high",
                         "nothing listed by agy yet: never a name of the picker's hints")
        self.provider.refresh_models()
        self.assertEqual(self.provider.small_model_for("gemini-4-neon-high"), "gemini-4-flash-low",
                         "the same version, the least thinking")
        self.assertEqual(self.provider.small_model_for("gemini-3.8-pro-high"), "gemini-3.8-flash-medium")
        self.fake.set(models=[["gemini-5-flash-medium", "Gemini 5 Flash"], ["gemini-5-pro-high", "Gemini 5 Pro"]])
        self.provider.refresh_models()
        self.assertEqual(self.provider.small_model_for("default"), "gemini-5-flash-medium", "never a name gone")
        self.fake.set(models=[["gemini-5-pro-high", "Gemini 5 Pro"]])
        self.provider.refresh_models()
        self.assertEqual(self.provider.small_model_for("gemini-5-pro-high"), "gemini-5-pro-high", "none fast: itself")

    def test_the_manager_offers_it_as_the_small_default(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        self.provider.refresh_models()
        agent.app.models.register(self.provider)
        agent.app.models.set_chain([{"provider": "antigravity", "model": "gemini-4-neon-high"}])
        row = agent.app.models.describe()["chain"][0]
        self.assertEqual(row["small_default"], "gemini-4-flash-low")
        self.assertEqual(agent.app.models.chain("fast_reply")[0].model_id, "gemini-4-flash-low")
        self.assertFalse(row["sees_images"])
        self.assertIn("antigravity", [p["provider"] for p in agent.app.models.describe()["providers"]])


class SignInTests(_WithFake):
    def setUp(self) -> None:
        super().setUp()
        for target, value in ((ag, "terminal_transport"), (ag, "PROBE_EVERY")):
            patcher = mock.patch.object(target, value, _pipes if value == "terminal_transport" else 0.3)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.opened = []
        patcher = mock.patch.object(ag.webbrowser, "open", side_effect=lambda url: self.opened.append(url))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.fake.set(signed_in=False)

    def test_the_link_captured_and_the_code_handed_back(self) -> None:
        said = self.provider.start_account_login()
        self.addCleanup(self.provider.cancel_account_login)
        self.assertEqual(said["authorization_url"], "https://accounts.example.test/o/oauth2/auth?client=agy&flow=paste")
        self.assertTrue(_wait(lambda: self.provider.account_login_status()["awaiting_code"]))
        self.assertEqual(self.opened, [said["authorization_url"]], "opened once, here, as agy printed it for that")
        done = self.provider.submit_account_login_code("good-code")
        self.assertEqual(done["state"], account_login.LoginState.COMPLETED, done)
        self.assertEqual(self.provider.get_auth_status().state, CredentialState.AUTHENTICATED)

    def test_where_agy_opens_the_browser_itself_the_probe_says_when_it_is_done(self) -> None:
        self.fake.set(login="browser")
        said = self.provider.start_account_login()
        self.addCleanup(self.provider.cancel_account_login)
        self.assertFalse(said["awaiting_code"])
        self.assertTrue(_wait(lambda: self.provider.account_login_status()["state"] == account_login.LoginState.COMPLETED))
        self.assertEqual(self.opened, [], "never a second page for one sign-in")

    def test_already_signed_in_there_is_nothing_to_do(self) -> None:
        self.fake.set(signed_in=True)
        self.assertEqual(self.provider.start_account_login()["state"], account_login.LoginState.COMPLETED)
        self.assertNotIn([], [one["args"] for one in self.fake.calls()], "no interactive agy started")

    def test_the_add_form_s_sign_in_starts_it(self) -> None:
        status = self.provider.authenticate({"method": "account_login"})
        self.addCleanup(self.provider.cancel_account_login)
        self.assertEqual(status.state, CredentialState.AUTHENTICATING)

    def test_sign_out_types_its_own_logout(self) -> None:
        self.fake.set(signed_in=True)
        status = self.provider.logout()
        self.assertEqual(status.state, CredentialState.NOT_CONFIGURED, status.detail)
        self.assertFalse(self.fake.state()["signed_in"])
        self.assertIn("Antigravity app", status.detail, "the app is signed out too: said")


class ThePlanTests(unittest.TestCase):
    """ITS PLAN READ HEADLESS, KEPT PER PROVIDER (the user, 2026-11-23: "token plan extraction, 基于token plan的限制")."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("usage_keep_for_me", 30)
        self.budget = self.app.usage_budget
        usage_budget.BUDGET = self.budget
        self.fake = _FakeAgy()
        self.addCleanup(self.fake.close)
        self.provider = self.fake.provider(Path(self.app.paths.data_dir))
        self.app.models.register(self.provider)

    def test_its_report_read_by_its_words(self) -> None:
        windows, credits = ag.parse_usage_report(
            "Weekly limit    93% used   resets in 2 days\n5-hour limit: 12% used · resets in 2h 5m\nCredits: 120 left")
        self.assertAlmostEqual(windows["7d"]["share"], 0.93)
        self.assertAlmostEqual(windows["5h"]["share"], 0.12)
        self.assertGreater(windows["5h"]["resets"], time.time() + 2 * 3600)
        self.assertEqual(credits, "Credits: 120 left")
        windows, _ = ag.parse_usage_report("Weekly limit\n  40% left\nFive-hour limit reached")
        self.assertAlmostEqual(windows["7d"]["share"], 0.6)
        self.assertEqual((windows["5h"]["share"], windows["5h"]["status"]), (1.0, "rejected"))
        self.assertEqual(ag.parse_usage_report("nothing here"), ({}, ""))

    def test_at_93_percent_of_its_week_it_pauses_and_the_line_applies(self) -> None:
        self.app.models.set_chain([{"provider": "antigravity", "model": "default"}])
        said = self.provider.read_plan()
        self.assertTrue(said["read"])
        self.assertEqual(self.fake.calls()[-1]["args"], ["-p", "/usage"], "read headless, by the CLI itself")
        self.assertEqual(self.budget.level(provider="antigravity"), "pause")
        self.assertEqual(self.budget.level(), "pause", "the level of the provider the calls go to")
        self.assertIn("background", self.budget.check("list grouping"))
        self.assertEqual(self.budget.check("agent_instruction"), "", "the user's own always goes")
        self.assertEqual(self.app.models.held("list grouping") != "", True, "held through the manager too")
        from personalized_agent.api.routes import build_routes
        routes = build_routes(self.app)

        class Request(dict):
            def require(self, key):
                return self[key]
        line = routes[("GET", "/api/usage/budget")](Request())
        self.assertTrue(line["applies"])
        self.assertEqual((line["provider"], line["level"], line["window"]), ("antigravity", "pause", "7d"))
        self.assertEqual(line["credits"], "Credits: 120 remaining")
        self.assertEqual(line["provider_name"], "Google Antigravity")

    def test_the_side_panel_s_model_line_knows_it(self) -> None:
        from personalized_agent.api.routes import build_routes
        routes = build_routes(self.app)
        self.app.models.set_chain([{"provider": "antigravity", "model": "default"}])
        self.fake.set(signed_in=False)
        self.provider.forget()
        with mock.patch.object(ag, "find_desktop_app", return_value={"found": False, "name": "", "path": "",
                                                                    "kind": ""}):
            said = routes[("GET", "/api/models/attention")]({})
        self.assertEqual(said["first"], "antigravity")
        self.assertEqual(said["antigravity"], {"installed": True, "signed_in": False, "desktop_app": False})

    def test_claude_code_s_room_is_as_it_was(self) -> None:
        self.provider.read_plan()
        self.app.models.set_chain([{"provider": "claude_code", "model": "claude-opus-5-5"}])
        self.assertEqual(self.budget.level(), "normal", "Antigravity's week is not Claude Code's")
        self.budget.rate_limit({"status": "allowed", "rateLimitType": "five_hour", "unifiedWindows": {
            "five_hour": {"utilization": 0.97, "resetsAt": int(time.time() + 3600), "status": "allowed"}}})
        self.assertEqual(self.budget.level(), "pause")   # an hour left: 5% kept (2026-12-01)
        self.assertIn("5h", json.loads(self.budget._kv("usage.windows")), "kept where it always was")
        self.assertAlmostEqual(json.loads(self.budget._kv("usage.windows.antigravity"))["7d"]["share"], 0.93,
                               "Antigravity's kept apart")
        self.assertNotIn("7d", json.loads(self.budget._kv("usage.windows")), "never in Claude Code's")
        self.assertAlmostEqual(self.budget.share(provider="antigravity")["7d"], 0.93)
        self.assertAlmostEqual(self.budget.share()["5h"], 0.97)
        # Another provider first: no room kept for it.
        self.app.models.set_chain([{"provider": "offline", "model": "offline-1"}])
        self.assertEqual(self.app.models.held("list grouping"), "")


class SettingsRowsTests(unittest.TestCase):
    PAGE = support.ROOT / "personalized_agent" / "api" / "web" / "app.js"

    def _draw(self, provider: dict) -> str:
        node = shutil.which("node")
        if not node:
            self.skipTest("no node to draw the row with")
        page = self.PAGE.read_text(encoding="utf-8")
        start = page.index("function antigravityStateHtml(")
        end = page.index("document.addEventListener", start)
        script = ("const escapeHtml = (s) => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;');\n" + page[start:end]
                  + "\nprocess.stdout.write(antigravityStateHtml(" + json.dumps(provider) + ") + '\\n' + "
                  "antigravityChainButtons(" + json.dumps(provider) + ", "
                  + ("true" if provider.get("auth_status", {}).get("state") == "authenticated" else "false") + "));")
        done = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_installed_signed_in_through_the_app(self) -> None:
        html = self._draw({"auth_status": {"state": "authenticated"}, "antigravity": {
            "installed": True, "cli_path": "C:/agy/bin/agy.exe", "desktop_app": {"found": True, "path": "C:/A.exe"}}})
        self.assertIn("Signed in through the Antigravity app - the agy CLI uses it", html)
        self.assertIn("data-agy-logout", html)
        self.assertNotIn("data-agy-signin", html)

    def test_not_signed_in_offers_sign_in(self) -> None:
        html = self._draw({"auth_status": {"state": "authentication_required"},
                           "antigravity": {"installed": True, "desktop_app": {"found": False}}})
        self.assertIn("data-agy-signin", html)
        self.assertIn("data-agy-refresh", html)

    def test_the_app_without_agy_shows_how_to_install_it(self) -> None:
        html = self._draw({"auth_status": {"state": "not_configured"}, "antigravity": {
            "installed": False, "desktop_app": {"found": True}, "install_command": ag.INSTALL["windows"],
            "install_url": ag.DOCS_URL}})
        self.assertIn("install agy to use it here", html)
        self.assertIn('data-agy-copy="irm https://antigravity.google/cli/install.ps1 | iex"', html)
        self.assertIn(ag.DOCS_URL, html)
        self.assertNotIn("data-agy-signin", html)

    def test_the_allow_button_only_while_the_rule_is_not_there(self) -> None:
        base = {"auth_status": {"state": "authenticated"}, "antigravity": {"installed": True, "desktop_app": {}}}
        rule = {"path": "/h/.gemini/antigravity-cli/settings.json", "exists": False, "rule": "mcp(pa/*)"}
        base["antigravity"]["tools_allow"] = {**rule, "allowed": False}
        html = self._draw(base)
        self.assertIn("data-agy-allow", html)
        self.assertIn("Allow the agent's tools in Antigravity", html)
        base["antigravity"]["tools_allow"] = {**rule, "allowed": True}
        html = self._draw(base)
        self.assertNotIn("data-agy-allow", html)
        self.assertIn("Allowed", html)
        base["antigravity"]["tools_allow"] = {**rule, "allowed": False, "unreadable": True}
        html = self._draw(base)
        self.assertNotIn("data-agy-allow", html)
        self.assertIn("add mcp(pa/*) to permissions.allow yourself", html)


class AllowRuleTests(unittest.TestCase):
    """THE RULE FOR THE AGENT'S TOOLS, ADDED AT THE USER'S CLICK (the user, 2026-11-24: "是的，加个按钮"): mcp(pa/*) into
    permissions.allow of agy's settings - a fake home's, never the real ~/.gemini - everything else kept, the old file
    copied beside it, a file that is not JSON left untouched."""

    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp(prefix="pa-agy-home-"))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.path = self.home / ".gemini" / "antigravity-cli" / "settings.json"
        patcher = mock.patch.object(ag, "settings_path", lambda: self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _backups(self) -> list:
        return sorted(self.path.parent.glob("settings.json.bak-*")) if self.path.parent.is_dir() else []

    def test_a_missing_file_is_made_with_the_rule_alone(self) -> None:
        self.assertEqual(ag.allow_rule_state(), {"path": str(self.path), "exists": False, "allowed": False,
                                                 "rule": "mcp(pa/*)"})
        said = ag.add_allow_rule()
        self.assertTrue(said["ok"] and said["added"] and said["allowed"])
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), {"permissions": {"allow": ["mcp(pa/*)"]}})
        self.assertEqual(said["backup"], "", "nothing to keep")
        self.assertEqual(self._backups(), [])
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ["settings.json"], "no temporary file left")

    def test_everything_else_kept_and_the_old_file_copied_beside_it(self) -> None:
        self.path.parent.mkdir(parents=True)
        old = {"theme": "dark", "allowNonWorkspaceAccess": False, "toolPermission": "request-review",
               "permissions": {"allow": ["read_file", "run(git status)"], "deny": ["run(rm *)"]},
               "nested": {"a": [1, 2.5, None, True], "名字": "中文"}}
        original = json.dumps(old, indent=4, ensure_ascii=False)
        self.path.write_text(original, encoding="utf-8")
        self.assertFalse(ag.allow_rule_state()["allowed"])
        said = ag.add_allow_rule()
        self.assertTrue(said["added"])
        now = json.loads(self.path.read_text(encoding="utf-8"))
        expected = json.loads(original)
        expected["permissions"]["allow"].append("mcp(pa/*)")
        self.assertEqual(now, expected, "only the rule added, at the end, nothing reordered or removed")
        self.assertEqual(list(now), list(old), "its keys in their order")
        backups = self._backups()
        self.assertEqual(len(backups), 1)
        self.assertEqual(str(backups[0]), said["backup"])
        self.assertEqual(backups[0].read_text(encoding="utf-8"), original, "the old file as it was")
        self.assertTrue(ag.allow_rule_state()["allowed"])

    def test_permissions_without_allow_gets_one(self) -> None:
        self.path.parent.mkdir(parents=True)
        self.path.write_text('{"permissions": {"deny": ["x"]}}', encoding="utf-8")
        ag.add_allow_rule()
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")),
                         {"permissions": {"deny": ["x"], "allow": ["mcp(pa/*)"]}})

    def test_twice_is_once(self) -> None:
        ag.add_allow_rule()
        first = self.path.read_bytes()
        said = ag.add_allow_rule()
        self.assertTrue(said["ok"] and said["allowed"])
        self.assertFalse(said["added"])
        self.assertEqual(self.path.read_bytes(), first, "not written again")
        self.assertEqual(self._backups(), [], "no copy where nothing was written")
        self.assertEqual(json.loads(first)["permissions"]["allow"].count("mcp(pa/*)"), 1)

    def test_a_file_that_is_not_json_is_left_untouched(self) -> None:
        self.path.parent.mkdir(parents=True)
        for text in ('{\n  // a comment\n  "theme": "dark"\n}', '{"permissions": []}',
                     '{"permissions": {"allow": "mcp(pa/*)"}}', '["not", "an", "object"]'):
            self.path.write_text(text, encoding="utf-8")
            state = ag.allow_rule_state()
            self.assertTrue(state["unreadable"], text)
            self.assertFalse(state["allowed"], text)
            said = ag.add_allow_rule()
            self.assertFalse(said["ok"], text)
            self.assertFalse(said["added"], text)
            self.assertIn("add mcp(pa/*) to permissions.allow yourself", said["error"])
            self.assertEqual(self.path.read_text(encoding="utf-8"), text, "never written")
            self.assertEqual(self._backups(), [], text)
            self.assertEqual([p.name for p in self.path.parent.iterdir()], ["settings.json"], text)

    def test_the_provider_shows_it_and_the_click_asks_agy_again(self) -> None:
        data = Path(tempfile.mkdtemp(prefix="pa-agy-data-"))
        self.addCleanup(shutil.rmtree, data, True)
        provider = AntigravityProvider(data_dir=str(data))
        provider.executable = lambda: ""
        with mock.patch.object(ag, "find_desktop_app",
                               return_value={"found": False, "name": "", "path": "", "kind": ""}):
            self.assertFalse(provider.capability_model()["antigravity"]["tools_allow"]["allowed"])
            provider._native_refused = "the agent's tools were not served to agy"
            self.assertFalse(provider.capability_model()["work_sessions"]["tools_served"])
            with self.assertLogs(ag.log, "INFO") as said:
                self.assertTrue(provider.allow_agent_tools()["added"])
            self.assertTrue(any("at the user's click" in line for line in said.output))
            model = provider.capability_model()
        self.assertTrue(model["antigravity"]["tools_allow"]["allowed"])
        self.assertTrue(model["work_sessions"]["tools_served"], "asked again at its next work session")

    def test_the_route_adds_it_and_refuses_an_unreadable_file(self) -> None:
        agent = TemporaryAgent()
        self.addCleanup(agent.cleanup)
        provider = AntigravityProvider(data_dir=str(agent.app.paths.data_dir))
        provider.executable = lambda: ""
        agent.app.models.register(provider)
        from personalized_agent.api.routes import ApiError, build_routes
        routes = build_routes(agent.app)
        allow = routes[("POST", "/api/models/antigravity/allow")]
        self.assertTrue(allow({})["allow"]["allowed"])
        self.assertIn("mcp(pa/*)", json.loads(self.path.read_text(encoding="utf-8"))["permissions"]["allow"])
        self.path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(ApiError) as refused:
            allow({})
        self.assertIn("yourself", str(refused.exception))
        self.assertEqual(self.path.read_text(encoding="utf-8"), "{not json")

    def test_nothing_but_the_route_adds_it(self) -> None:
        """Called from one place only: the route the button posts to."""
        package = support.ROOT / "personalized_agent"
        callers = sorted(str(p.relative_to(package)) for p in package.rglob("*.py")
                         if "add_allow_rule(" in p.read_text(encoding="utf-8")
                         or "allow_agent_tools(" in p.read_text(encoding="utf-8"))
        self.assertEqual(callers, [str(Path("api") / "routes.py"),
                                   str(Path("models") / "providers" / "antigravity_provider.py")])
        page = (support.ROOT / "personalized_agent" / "api" / "web" / "app.js").read_text(encoding="utf-8")
        self.assertEqual(page.count("/api/models/antigravity/allow\""), 1, "posted from the button's click only")


class ChineseWordsTests(unittest.TestCase):
    def test_every_new_word_has_its_chinese(self) -> None:
        """The words the page added for Antigravity, each in the zh table (api/web/lang/zh.json)."""
        sys.path.insert(0, str(support.ROOT / "scripts"))
        import interface_words
        table = interface_words.tables()["zh"]
        texts = interface_words.source_texts()
        ours = {text for text, where in texts.items()
                if "Antigravity" in text or "agy" in text or text in AGY_WORDS}
        self.assertEqual(sorted(text for text in ours if text not in table), [])


#: The words the Settings rows added that do not name it.
AGY_WORDS = {"Install guide", "not found on this computer", "not installed", "Signed in:", "Signed out",
             "It is still signed in", "Copied - run it in a terminal", "Its models are read again",
             "Its models and its plan's limits are read again", "no - press Sign in",
             "Run it in a terminal yourself, then press Refresh models. This application never downloads or runs an "
             "installer.", "The agent's tools in work sessions:", "Already allowed", "Allowing…", "Allowed",
             "not allowed"}


if __name__ == "__main__":
    unittest.main()
