"""KIMI CODE CLI AND QWEN CODE AS MODELS (the user, 2026-11-23: "另外国内的agent是不是也有cli/desktop (比如deepseek, kimi之类的)" -
"可以的，你这些都加上。要注意要有对应的小模型，token plan extraction, 基于token plan的限制等等").

Everything here runs a FAKE kimi and a FAKE qwen (small scripts, below), never the real ones, with their homes in
temporary folders (KIMI_CODE_HOME, QWEN_HOME), and nothing reaches the network: found or not, signed in or not, a
call's text and usage, a signed-out error and a limit error as the app's states, the fallback on a limit, the small
model picked from what each lists, the plan read into windows (and a pause at 93% of the week), the sign-in (its link
and code captured), an API key handed to qwen, the Settings rows and their Chinese."""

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
from personalized_agent.models.base import AuthMethod, AvailabilityState, CredentialState, ModelInvocationError, \
    ModelRequest
from personalized_agent.models.providers import account_login
from personalized_agent.models.providers import cli_client
from personalized_agent.models.providers import qwen_code_provider as qc
from personalized_agent.models.providers.kimi_code_provider import KimiCodeProvider
from personalized_agent.models.providers.qwen_code_provider import QwenCodeProvider

FAKE_KIMI = r'''
import json, os, sys, time
home = os.environ["KIMI_CODE_HOME"]
state_path = os.environ["FAKE_STATE"]
state = json.load(open(state_path, encoding="utf-8"))
args = sys.argv[1:]
cred = os.path.join(home, "credentials", "kimi-code.json")
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
    agent = ""
    if "--agent-file" in args:
        agent = open(args[args.index("--agent-file") + 1], encoding="utf-8").read()
    log.write(json.dumps({"args": args, "cwd": os.getcwd(), "agent": agent}) + "\n")
def out(one):
    sys.stdout.write(json.dumps(one) + "\n"); sys.stdout.flush()
if args == ["--version"]:
    print("kimi 2.7.3"); sys.exit(0)
if args == ["login"]:
    print("Visit https://auth.kimi.example.test/device to sign in, and enter the code: ABCD-1234", flush=True)
    time.sleep(0.5)
    os.makedirs(os.path.dirname(cred), exist_ok=True)
    open(cred, "w").write("{}")
    print("Logged in successfully.", flush=True)
    sys.exit(0)
if "-p" in args:
    prompt = args[args.index("-p") + 1]
    if not os.path.exists(cred):
        sys.stderr.write("No model configured. Run `kimi` and use /login to sign in, then retry; or set default_model in config.toml.\n")
        sys.exit(1)
    if prompt == "/usage":
        out({"role": "assistant", "content": state.get("usage", "5-hour limit: 10% used, resets in 3h\nWeekly limit: 93% used, resets in 2 days")})
        sys.exit(0)
    if state.get("mode") == "quota":
        sys.stderr.write("Error: 429 You've reached your weekly (7-day) usage limit. Try again in 2 days.\n")
        sys.exit(1)
    out({"type": "system.version", "role": "meta", "version": "2.7.3"})
    out({"role": "assistant", "content": "looking", "tool_calls": [{"type": "function", "id": "t1", "function": {"name": "Read", "arguments": "{}"}}]})
    out({"role": "tool", "tool_call_id": "t1", "content": "nothing"})
    out({"role": "assistant", "content": "fake kimi answer"})
    sys.exit(0)
sys.exit(2)
'''

FAKE_QWEN = r'''
import json, os, sys, time
home = os.environ["QWEN_HOME"]
state = json.load(open(os.environ["FAKE_STATE"], encoding="utf-8"))
args = sys.argv[1:]
cred = os.path.join(home, "subscription_credentials.json")
stdin = sys.stdin.read() if "-p" in args else ""
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps({"args": args, "cwd": os.getcwd(), "stdin": stdin,
                          "key": os.environ.get("OPENAI_API_KEY"), "base": os.environ.get("OPENAI_BASE_URL")}) + "\n")
def result(**kw):
    return dict({"type": "result", "subtype": "success", "is_error": False, "session_id": "s"}, **kw)
if args == ["--version"]:
    print("0.28.4"); sys.exit(0)
if "-p" in args:
    if not os.path.exists(cred) and not ("--auth-type" in args and os.environ.get("OPENAI_API_KEY")):
        print(json.dumps([result(subtype="error_during_execution", is_error=True, error={"message": "No auth type is selected. Please configure an auth type (e.g. via settings or `--auth-type`) before running in non-interactive mode."})]))
        sys.exit(1)
    if state.get("mode") == "quota":
        print(json.dumps([result(subtype="error_during_execution", is_error=True, error={"message": "You've used up your weekly credits. Your credits are expected to reset in 2 days. You can wait or run /upgrade to get more credits."})]))
        sys.exit(1)
    print(json.dumps([{"type": "system", "subtype": "session_start", "model": "qwen3.7-max"},
                      {"type": "assistant", "message": {"role": "assistant", "model": "qwen3.7-max", "content": [{"type": "text", "text": "fake qwen answer"}]}},
                      result(result="fake qwen answer", usage={"input_tokens": 1200, "output_tokens": 30, "cache_read_input_tokens": 1000},
                             modelUsage={"qwen3.7-max": {}, "qwen3.8-flash": {}})]))
    sys.exit(0)
print("Qwen Code - type /help", flush=True)
for line in sys.stdin:
    if line.strip() == "/auth":
        print("How would you like to authenticate?", flush=True)
        print("> Qwen Account with Subscription", flush=True)
        print("  Alibaba ModelStudio", flush=True)
        sys.stdin.readline()
        print("Visit https://auth.qwen.example.test/device and enter code: WXYZ-9876", flush=True)
        time.sleep(0.5)
        open(cred, "w").write("{}")
        print("Authenticated successfully.", flush=True)
'''


class _Creds:
    """The Credential Manager, in memory."""

    def __init__(self) -> None:
        self.kept = {}

    def get(self, key):
        return self.kept.get(key)

    def set(self, key, value):
        self.kept[key] = value

    def delete(self, key):
        self.kept.pop(key, None)

    def has(self, key):
        return key in self.kept

    def describe(self):
        return {"backend": "memory"}


class _Fake:
    """A fake client in a temporary folder, its home there too: its state, and a log of each start."""

    def __init__(self, source: str, home_env: str) -> None:
        # Its own names for its state and its log: two fakes at once keep apart.
        tag = home_env.split("_")[0]
        source = source.replace('"FAKE_STATE"', f'"FAKE_STATE_{tag}"').replace('"FAKE_LOG"', f'"FAKE_LOG_{tag}"')
        self.dir = Path(tempfile.mkdtemp(prefix="pa-fake-client-"))
        self.home = self.dir / "home"
        self.home.mkdir()
        self.script = self.dir / "fake.py"
        self.script.write_text(source, encoding="utf-8")
        self.state_path, self.log_path = self.dir / "state.json", self.dir / "log.jsonl"
        self.state_path.write_text("{}", encoding="utf-8")
        self.log_path.write_text("", encoding="utf-8")
        self.env = mock.patch.dict(os.environ, {home_env: str(self.home), f"FAKE_STATE_{tag}": str(self.state_path),
                                                f"FAKE_LOG_{tag}": str(self.log_path)})
        self.env.start()

    def set(self, **values) -> None:
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        state.update(values)
        self.state_path.write_text(json.dumps(state), encoding="utf-8")

    def calls(self) -> list:
        return [json.loads(line) for line in self.log_path.read_text(encoding="utf-8").splitlines() if line]

    def attach(self, provider):
        provider.executable = lambda: str(self.script)
        provider._base = lambda cli: [sys.executable, str(self.script)]
        return provider

    def close(self) -> None:
        self.env.stop()
        shutil.rmtree(self.dir, ignore_errors=True)


def _pipes(command, env=None, cwd=None):
    return account_login.PipeTransport(command, env=env, cwd=cwd)


def _wait(condition, seconds: float = 20.0) -> bool:
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if condition():
            return True
        time.sleep(0.1)
    return False


def _no_app(provider):
    provider.desktop_app = lambda: {"found": False, "name": "", "path": "", "shares_sign_in": False, "note": ""}
    return provider


class _Kimi(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = _Fake(FAKE_KIMI, "KIMI_CODE_HOME")
        self.addCleanup(self.fake.close)
        self.data = Path(tempfile.mkdtemp(prefix="pa-kimi-data-"))
        self.addCleanup(shutil.rmtree, self.data, True)
        self.provider = _no_app(self.fake.attach(KimiCodeProvider(_Creds(), data_dir=str(self.data))))

    def sign_in(self) -> None:
        (self.fake.home / "credentials").mkdir(exist_ok=True)
        (self.fake.home / "credentials" / "kimi-code.json").write_text("{}", encoding="utf-8")
        self.provider.forget()


class _Qwen(unittest.TestCase):
    def setUp(self) -> None:
        self.fake = _Fake(FAKE_QWEN, "QWEN_HOME")
        self.addCleanup(self.fake.close)
        self.data = Path(tempfile.mkdtemp(prefix="pa-qwen-data-"))
        self.addCleanup(shutil.rmtree, self.data, True)
        self.creds = _Creds()
        self.provider = _no_app(self.fake.attach(QwenCodeProvider(self.creds, data_dir=str(self.data))))

    def sign_in(self) -> None:
        (self.fake.home / "subscription_credentials.json").write_text("{}", encoding="utf-8")
        self.provider.forget()


def _request(text="Hello") -> ModelRequest:
    return ModelRequest(messages=[{"role": "user", "content": text}], system="Be brief.", task="agent_instruction")


class FoundOrNotTests(unittest.TestCase):
    def test_on_a_temp_path_in_its_install_folder_or_not_found(self) -> None:
        folder = Path(tempfile.mkdtemp(prefix="pa-cli-found-"))
        self.addCleanup(shutil.rmtree, folder, True)
        from personalized_agent.platform_layer import programs
        for provider_class, name in ((KimiCodeProvider, "kimi"), (QwenCodeProvider, "qwen")):
            exe = name + (".exe" if os.name == "nt" else "")
            on_path = folder / f"{name}-path"
            on_path.mkdir()
            (on_path / exe).write_bytes(b"")
            (on_path / exe).chmod(0o755)
            with mock.patch.object(programs, "current_path", return_value=str(folder / "nowhere")), \
                    mock.patch.object(programs, "usual_places", return_value=[]):
                provider = provider_class()
                with mock.patch.dict(os.environ, {"PATH": str(on_path)}):
                    self.assertEqual(Path(provider.executable()).parent, on_path, name)
                provider = provider_class()
                provider.cli_places = lambda: [str(folder / "gone" / exe)]
                _no_app(provider)
                with mock.patch.dict(os.environ, {"PATH": str(folder / "nowhere")}):
                    self.assertIsNone(provider.executable(), name)
                    self.assertEqual(provider.get_auth_status().state, CredentialState.NOT_CONFIGURED)
                    self.assertEqual(provider.check_availability("default").state,
                                     AvailabilityState.PROVIDER_UNAVAILABLE)
                    methods = provider.describe_auth_methods()
                    self.assertFalse(methods[0].available)
                    self.assertIn(provider.install_command(), methods[0].remedy, "how to install it, never run")

    def test_their_install_places_and_commands_are_the_documented_ones(self) -> None:
        kimi, qwen = KimiCodeProvider(), QwenCodeProvider()
        if os.name == "nt":
            self.assertTrue(kimi.cli_places()[-1].endswith(os.path.join(".kimi-code", "bin", "kimi.exe")))
            self.assertTrue(qwen.cli_places()[0].endswith(os.path.join("qwen-code", "bin", "qwen.cmd")))
            self.assertEqual(kimi.install_command(), "irm https://code.kimi.com/kimi-code/install.ps1 | iex")
            self.assertIn("install-qwen-standalone.ps1", qwen.install_command())
        else:
            self.assertTrue(kimi.cli_places()[-1].endswith(os.path.join(".kimi-code", "bin", "kimi")))
            self.assertTrue(qwen.cli_places()[0].endswith(os.path.join(".local", "bin", "qwen")))
            self.assertIn("install.sh", kimi.install_command())
            self.assertIn("install-qwen-standalone.sh", qwen.install_command())

    def test_a_desktop_app_found_where_it_is_put_and_said_not_to_share(self) -> None:
        folder = Path(tempfile.mkdtemp(prefix="pa-cli-app-"))
        self.addCleanup(shutil.rmtree, folder, True)
        (folder / "KimiCode.exe").write_bytes(b"")
        kimi = KimiCodeProvider()
        kimi.desktop_places = lambda: [str(folder / "KimiCode.exe")]
        found = kimi.desktop_app()
        self.assertEqual((found["found"], found["name"], found["shares_sign_in"]), (True, "Kimi Code Desktop", False))
        self.assertIn("not documented", found["note"], "it says it does not know of a shared sign-in")
        qwen = QwenCodeProvider()
        qwen.desktop_places = lambda: [str(folder / "Qwen Code.exe")]
        self.assertFalse(qwen.desktop_app()["found"])


class KimiTests(_Kimi):
    def test_signed_in_by_its_credential_file_never_read(self) -> None:
        self.assertEqual(self.provider.get_auth_status().state, CredentialState.AUTHENTICATION_REQUIRED)
        self.assertEqual(self.fake.calls(), [], "a cheap probe: nothing started")
        self.sign_in()
        status = self.provider.get_auth_status()
        self.assertEqual(status.state, CredentialState.AUTHENTICATED)
        self.assertIn("stores no credential", status.detail)
        self.assertEqual(self.provider.get_auth_methods(), [AuthMethod.ACCOUNT_LOGIN], "its key goes to Moonshot's API")

    def test_a_call_s_text_its_agent_file_and_its_usage(self) -> None:
        self.sign_in()
        response = self.provider.invoke(_request(), "kimi-code/k3.1-pro")
        self.assertEqual((response.text, response.provider), ("fake kimi answer", "kimi_code"))
        call = self.fake.calls()[-1]
        args = call["args"]
        self.assertEqual(args[args.index("--output-format") + 1], "stream-json")
        self.assertEqual(args[args.index("--model") + 1], "kimi-code/k3.1-pro")
        self.assertIn("User: Hello", args[args.index("-p") + 1])
        for never in ("--yolo", "--plan", "--auto"):
            self.assertNotIn(never, args)
        self.assertIn("tools: []", call["agent"], "none of its own tools")
        self.assertIn("Be brief.", call["agent"], "the system text is its agent file's body")
        self.assertTrue(str(Path(call["cwd"]).resolve()).startswith(str(self.data.resolve())), "its own folder")
        self.assertGreater(response.usage.input_tokens, 0, "its usage, estimated: its lines say none")
        self.assertEqual(response.usage.output_tokens, (len("fake kimi answer") + 3) // 4)
        self.assertEqual(list((self.data / "clients" / "kimi_code" / "agents").glob("*.md")), [], "agent file gone")

    def test_signed_out_and_a_limit_as_the_app_s_states(self) -> None:
        with self.assertRaises(ModelInvocationError) as said:
            self.provider.invoke(_request(), "default")
        self.assertEqual(said.exception.availability.state, AvailabilityState.AUTHENTICATION_REQUIRED)
        self.sign_in()
        self.fake.set(mode="quota")
        with mock.patch.object(usage_budget, "BUDGET", None), self.assertRaises(ModelInvocationError) as said:
            self.provider.invoke(_request(), "default")
        verdict = said.exception.availability
        self.assertEqual(verdict.state, AvailabilityState.RATE_LIMITED)
        from personalized_agent.models.manager import switches
        self.assertTrue(switches(verdict), "a limit hands the call to the next on the list")
        self.assertEqual(self.provider.translate("Your credit balance is insufficient").state,
                         AvailabilityState.SUBSCRIPTION_REQUIRED)
        self.assertEqual(self.provider.translate("Your current subscription does not have access to k3").state,
                         AvailabilityState.SUBSCRIPTION_REQUIRED)

    def test_its_small_model_is_a_highspeed_one_it_lists(self) -> None:
        self.assertEqual(self.provider.small_model_for("kimi-code/k3.1-pro"), "kimi-code/k3.1-pro",
                         "nothing listed by it yet: never a name of the picker's hints")
        (self.fake.home / "config.toml").write_text(
            '[models."kimi-code/k3.1-pro"]\n[models."kimi-code/k3.1-pro-highspeed"]\n'
            '[models."kimi-code/kimi-for-coding-highspeed"]\n', encoding="utf-8")
        self.sign_in()
        self.provider.refresh_models()
        self.assertIn("kimi-code/k3.1-pro-highspeed", [one.id for one in self.provider.list_models()])
        self.assertEqual(self.provider.small_model_for("kimi-code/k3.1-pro"), "kimi-code/k3.1-pro-highspeed",
                         "the same version's highspeed")

    def test_the_sign_in_shows_its_link_and_its_code(self) -> None:
        opened = []
        with mock.patch.object(cli_client, "terminal_transport", _pipes), \
                mock.patch.object(cli_client, "PROBE_EVERY", 0.3), \
                mock.patch.object(cli_client.webbrowser, "open", side_effect=lambda url: opened.append(url)):
            said = self.provider.start_account_login()
            self.addCleanup(self.provider.cancel_account_login)
            self.assertEqual(said["authorization_url"], "https://auth.kimi.example.test/device")
            self.assertTrue(_wait(lambda: self.provider.account_login_status()["state"]
                                  == account_login.LoginState.COMPLETED))
        self.assertEqual(self.provider.account_login_status()["user_code"], "ABCD-1234")
        self.assertEqual(opened, ["https://auth.kimi.example.test/device"], "its page opened once")
        self.assertEqual(self.fake.calls()[0]["args"], ["login"], "kimi login")
        self.assertEqual(self.provider.get_auth_status().state, CredentialState.AUTHENTICATED)
        status = self.provider.logout()
        self.assertEqual(status.state, CredentialState.NOT_CONFIGURED, status.detail)
        self.assertFalse((self.fake.home / "credentials" / "kimi-code.json").exists(), "its credential let go")


class QwenTests(_Qwen):
    def test_signed_in_by_its_file_its_settings_or_a_key(self) -> None:
        self.assertEqual(self.provider.get_auth_status().state, CredentialState.AUTHENTICATION_REQUIRED)
        (self.fake.home / "settings.json").write_text(json.dumps({"security": {"auth": {"selectedType": "openai"}}}),
                                                      encoding="utf-8")
        self.provider.forget()
        self.assertEqual(self.provider.get_auth_status().state, CredentialState.AUTHENTICATED)
        (self.fake.home / "settings.json").unlink()
        self.sign_in()
        self.assertEqual(self.provider.get_auth_status().state, CredentialState.AUTHENTICATED)
        self.assertEqual(self.fake.calls(), [], "a cheap probe: nothing started")

    def test_a_call_s_text_and_usage_with_none_of_its_tools(self) -> None:
        self.sign_in()
        response = self.provider.invoke(_request(), "qwen3.7-max")
        self.assertEqual((response.text, response.provider), ("fake qwen answer", "qwen_code"))
        self.assertEqual((response.usage.input_tokens, response.usage.cached_input_tokens,
                          response.usage.output_tokens), (200, 1000, 30))
        call = self.fake.calls()[-1]
        args = call["args"]
        self.assertEqual(args[args.index("-o") + 1], "json")
        self.assertEqual(args[args.index("--system-prompt") + 1], "Be brief.")
        self.assertEqual(args[args.index("-m") + 1], "qwen3.7-max")
        self.assertEqual(args[args.index("--approval-mode") + 1], "default")
        excluded = [args[n + 1] for n, one in enumerate(args) if one == "--exclude-tools"]
        for tool in ("run_shell_command", "write_file", "edit", "read_file"):
            self.assertIn(tool, excluded)
        self.assertNotIn("--yolo", args)
        self.assertIn("User: Hello", call["stdin"], "the conversation on its input")

    def test_signed_out_and_a_limit_as_the_app_s_states(self) -> None:
        with self.assertRaises(ModelInvocationError) as said:
            self.provider.invoke(_request(), "default")
        self.assertEqual(said.exception.availability.state, AvailabilityState.AUTHENTICATION_REQUIRED)
        self.sign_in()
        self.fake.set(mode="quota")
        with mock.patch.object(usage_budget, "BUDGET", None), self.assertRaises(ModelInvocationError) as said:
            self.provider.invoke(_request(), "default")
        self.assertEqual(said.exception.availability.state, AvailabilityState.RATE_LIMITED)
        self.assertEqual(self.provider.translate("hour allocated quota exceeded").state, AvailabilityState.RATE_LIMITED)
        self.assertEqual(self.provider.translate("Qwen OAuth free tier was discontinued on 2026-04-15. Run /auth to "
                                                 "switch to Coding Plan").state,
                         AvailabilityState.AUTHENTICATION_REQUIRED)

    def test_an_api_key_kept_and_handed_to_it(self) -> None:
        status = self.provider.authenticate({"method": "api_key", "api_key": "sk-sp-fake"})
        self.assertEqual(status.state, CredentialState.AUTHENTICATED)
        self.assertEqual(self.creds.get("qwen_code.api_key"), "sk-sp-fake", "in the Credential Manager")
        self.assertEqual(self.provider.invoke(_request(), "default").text, "fake qwen answer")
        call = self.fake.calls()[-1]
        self.assertEqual((call["key"], call["base"]), ("sk-sp-fake", qc.CODING_PLAN_URL))
        self.assertEqual(call["args"][call["args"].index("--auth-type") + 1], "openai")
        self.assertTrue(self.provider.capability_model()["stores_no_credential"] is False)
        self.provider.logout()
        self.assertIsNone(self.creds.get("qwen_code.api_key"), "its key let go")

    def test_its_small_model_from_the_models_it_named(self) -> None:
        self.assertEqual(self.provider.small_model_for("qwen3.7-max"), "qwen3.7-max", "nothing listed yet: itself")
        self.sign_in()
        self.provider.invoke(_request(), "qwen3.7-max")
        self.assertEqual(self.provider.small_model_for("qwen3.7-max"), "qwen3.8-flash", "a flash one it named")

    def test_the_sign_in_types_auth_and_takes_its_first_entry(self) -> None:
        with mock.patch.object(cli_client, "terminal_transport", _pipes), \
                mock.patch.object(cli_client, "PROBE_EVERY", 0.3), \
                mock.patch.object(cli_client.webbrowser, "open", side_effect=lambda url: None):
            self.provider.start_account_login()
            self.addCleanup(self.provider.cancel_account_login)
            self.assertTrue(_wait(lambda: self.provider.account_login_status()["state"]
                                  == account_login.LoginState.COMPLETED))
        said = self.provider.account_login_status()
        self.assertEqual((said["authorization_url"], said["user_code"]),
                         ("https://auth.qwen.example.test/device", "WXYZ-9876"))


class FallbackAndPlanTests(unittest.TestCase):
    """A limit passes the call on; the plan read into windows; 93% of the week pauses (the user, 2026-11-23)."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("usage_keep_for_me", 30)
        usage_budget.BUDGET = self.app.usage_budget
        self.kimi_fake = _Fake(FAKE_KIMI, "KIMI_CODE_HOME")
        self.addCleanup(self.kimi_fake.close)
        self.qwen_fake = _Fake(FAKE_QWEN, "QWEN_HOME")
        self.addCleanup(self.qwen_fake.close)
        data = str(self.app.paths.data_dir)
        self.kimi = _no_app(self.kimi_fake.attach(KimiCodeProvider(_Creds(), data_dir=data)))
        self.qwen = _no_app(self.qwen_fake.attach(QwenCodeProvider(_Creds(), data_dir=data)))
        (self.kimi_fake.home / "credentials").mkdir()
        (self.kimi_fake.home / "credentials" / "kimi-code.json").write_text("{}", encoding="utf-8")
        (self.qwen_fake.home / "subscription_credentials.json").write_text("{}", encoding="utf-8")
        self.app.models.register(self.kimi)
        self.app.models.register(self.qwen)

    def test_a_limit_passes_the_call_to_the_next_and_the_room_closes(self) -> None:
        models = self.app.models
        for fake, provider_id in ((self.kimi_fake, "kimi_code"), (self.qwen_fake, "qwen_code")):
            fake.set(mode="quota")
            models.set_chain([{"provider": provider_id, "model": "default"},
                              {"provider": "offline", "model": "offline-1"}])
            response = models.invoke(ModelRequest(messages=[{"role": "user", "content": "hi"}],
                                                  task="agent_instruction"))
            self.assertEqual(response.provider, "offline", provider_id)
            self.assertEqual(self.app.usage_budget.level(provider=provider_id), "blocked", provider_id)
            self.assertEqual(self.app.usage_budget.standing(provider=provider_id)["window"], "7d", provider_id)
        self.assertEqual(self.app.usage_budget.level(provider="claude_code"), "normal", "Claude Code's untouched")

    def test_kimi_s_windows_read_and_93_percent_of_its_week_pauses(self) -> None:
        self.app.models.set_chain([{"provider": "kimi_code", "model": "default"}])
        said = self.kimi.read_plan()
        self.assertTrue(said["read"], said)
        self.assertEqual(self.kimi_fake.calls()[-1]["args"][:2], ["-p", "/usage"])
        self.assertAlmostEqual(said["windows"]["7d"]["share"], 0.93)
        self.assertAlmostEqual(said["windows"]["5h"]["share"], 0.10)
        self.assertEqual(self.app.usage_budget.level(), "pause", "the level of the provider the calls go to")
        self.assertIn("background", self.app.usage_budget.check("list grouping"))
        self.assertEqual(self.app.usage_budget.check("agent_instruction"), "", "the user's own always goes")
        from personalized_agent.api.routes import build_routes
        routes = build_routes(self.app)

        class Request(dict):
            def require(self, key):
                return self[key]
        line = routes[("GET", "/api/usage/budget")](Request())
        self.assertEqual((line["applies"], line["provider"], line["level"], line["window"]),
                         (True, "kimi_code", "pause", "7d"))
        self.assertEqual(line["provider_name"], "Kimi Code CLI")
        said = routes[("POST", "/api/models/client/refresh")](Request(provider="kimi_code"))
        self.assertTrue(said["plan"]["read"])

    def test_qwen_says_what_it_cannot_read(self) -> None:
        said = self.qwen.read_plan()
        self.assertFalse(said["read"])
        self.assertIn("headless", said["how"])
        self.assertIn("console", self.qwen.capability_model()["cli_client"]["plan"])

    def test_the_side_panel_s_model_line_knows_them(self) -> None:
        from personalized_agent.api.routes import build_routes
        routes = build_routes(self.app)
        (self.qwen_fake.home / "subscription_credentials.json").unlink()
        self.qwen.forget()
        self.app.models.set_chain([{"provider": "qwen_code", "model": "default"}])
        said = routes[("GET", "/api/models/attention")]({})
        self.assertEqual(said["first"], "qwen_code")
        self.assertEqual(said["client"], {"provider": "qwen_code", "name": "Qwen Code", "installed": True,
                                          "signed_in": False, "desktop_app": False, "shares_sign_in": False})

    def test_the_manager_offers_their_small_models(self) -> None:
        (self.kimi_fake.home / "config.toml").write_text(
            '[models."kimi-code/k3"]\n[models."kimi-code/k3.1-pro"]\n[models."kimi-code/k3.1-pro-highspeed"]\n',
            encoding="utf-8")
        self.kimi.refresh_models()
        self.app.models.set_chain([{"provider": "kimi_code", "model": "kimi-code/k3.1-pro"}])
        row = self.app.models.describe()["chain"][0]
        self.assertEqual(row["small_default"], "kimi-code/k3.1-pro-highspeed")
        self.assertEqual(self.app.models.chain("fast_reply")[0].model_id, "kimi-code/k3.1-pro-highspeed")
        self.assertFalse(row["sees_images"])
        ids = {one["provider"]: one for one in self.app.models.describe()["providers"]}
        self.assertEqual((ids["kimi_code"]["kind"], ids["qwen_code"]["kind"]), ("client", "client"))


class SettingsRowsTests(unittest.TestCase):
    PAGE = support.ROOT / "personalized_agent" / "api" / "web" / "app.js"

    def _draw(self, provider: dict) -> str:
        node = shutil.which("node")
        if not node:
            self.skipTest("no node to draw the row with")
        page = self.PAGE.read_text(encoding="utf-8")
        start = page.index("const CLI_CLIENTS = ")
        end = page.index("document.addEventListener", start)
        ready = "true" if provider.get("auth_status", {}).get("state") == "authenticated" else "false"
        script = ("const escapeHtml = (s) => String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/\"/g,'&quot;');\n"
                  + page[start:end] + "\nprocess.stdout.write(cliClientStateHtml(" + json.dumps(provider)
                  + ") + '\\n' + cliClientChainButtons(" + json.dumps(provider) + ", " + ready + "));")
        done = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_installed_and_signed_in_with_its_own_sign_in(self) -> None:
        html = self._draw({"provider": "kimi_code", "auth_status": {"state": "authenticated"}, "cli_client": {
            "cli": "kimi", "installed": True, "cli_path": "C:/k/kimi.exe", "signed_in_how": "account",
            "desktop_app": {"found": True, "name": "Kimi Code Desktop", "path": "C:/K.exe", "shares_sign_in": False},
            "plan": "its windows"}})
        self.assertIn("yes, with kimi", html)
        self.assertIn("It does not share its sign-in with the CLI", html)
        self.assertIn('data-cli-logout="kimi_code"', html)
        self.assertNotIn("data-cli-signin", html)

    def test_not_installed_shows_how_to_install_it(self) -> None:
        html = self._draw({"provider": "qwen_code", "auth_status": {"state": "not_configured"}, "cli_client": {
            "cli": "qwen", "installed": False, "desktop_app": {"found": False, "name": "Qwen Code Desktop"},
            "install_command": qc.INSTALL["windows"], "install_url": qc.DOCS_URL}})
        self.assertIn("Install qwen, its command-line client, to use it here.", html)
        self.assertIn(f'data-agy-copy="{qc.INSTALL["windows"]}"', html)
        self.assertIn(qc.DOCS_URL, html)
        self.assertNotIn("data-cli-signin", html)

    def test_signed_out_offers_sign_in(self) -> None:
        html = self._draw({"provider": "qwen_code", "auth_status": {"state": "authentication_required"},
                           "cli_client": {"cli": "qwen", "installed": True, "desktop_app": {}}})
        self.assertIn('data-cli-signin="qwen_code"', html)
        self.assertIn('data-cli-refresh="qwen_code"', html)


class ChineseWordsTests(unittest.TestCase):
    def test_every_new_word_has_its_chinese(self) -> None:
        """The words the Settings rows added for the coding clients, each in the zh table (api/web/lang/zh.json)."""
        sys.path.insert(0, str(support.ROOT / "scripts"))
        import interface_words
        table = interface_words.tables()["zh"]
        texts = interface_words.source_texts()
        ours = {text for text in texts if text in CLIENT_WORDS}
        self.assertEqual(sorted(CLIENT_WORDS - ours), [], "each is a word of the page")
        self.assertEqual(sorted(text for text in ours if text not in table), [])


#: The words the coding clients' rows added (app.js cliClientStateHtml, cliClientChainButtons, the hints).
CLIENT_WORDS = {"{0} CLI:", "It shares its sign-in with the CLI: signed in there, it is signed in here.",
                "It does not share its sign-in with the CLI: sign in to the CLI here.",
                "yes, with an API key kept in the credential manager", "Signed in through the {0} app - {1} uses it",
                "yes, with {0}", "no - press Sign in, or give an API key",
                "Install {0}, its command-line client, to use it here.", "Its plan:",
                "Ask it for its models, whether it is signed in, and its plan's limits",
                "Sign in with its own sign-in: your browser opens",
                "Signs out with its own sign-out, and lets go of an API key given here",
                "Sign out of it here? Its own sign-out is used, and an API key given here is let go.",
                "Read its balance", "Read its account's balance now: a low balance is counted as a limit",
                "Signs in through the client's own command-line sign-in: your browser opens to sign in with your "
                "account, and where it asks for a code, paste it below. The sign-in is the client's own, kept where it "
                "keeps it. This application stores no credential.",
                "The key is stored by the credential manager (OS keychain when available), never shown again, and "
                "handed to the client in its environment for each call - billed by the token to that key's account."}


if __name__ == "__main__":
    unittest.main()
