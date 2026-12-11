"""A KEY SET ELSEWHERE, SAID AS ITSELF (the user, 2026-11-24: "要加"): Claude Code's browser login taken over by a key
or token set in the environment or in a settings file ("env" block, "apiKeyHelper") - found by name only, never by
value; when calls are refused for it, said plainly with where it is and how to remove it; when calls work, shown
quietly; nothing found, everything said as before. Fictional homes, paths and values only."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import support  # noqa: F401

from personalized_agent.common import children
from personalized_agent.models.base import AvailabilityState, ModelInvocationError, ModelRequest
from personalized_agent.models.providers import claude_login_override as override
from personalized_agent.models.providers.claude_code_provider import ClaudeCodeProvider

#: Fictional values: none of them may ever be seen in what is said or logged.
TOKEN = "fake-stale-token-1234567890"
KEY = "sk-fake-key-0987654321"
RELAY = "https://relay.example.invalid/v1"
SIGNED_IN = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty"}
OAUTH_TOKEN = {"loggedIn": True, "authMethod": "oauth_token", "apiProvider": "firstParty"}
NOT_LOGGED_IN = "Not logged in · Please run /login"
WARNING = ("⚠ claude.ai connectors are disabled because ANTHROPIC_API_KEY or another auth source is set and takes "
           "precedence over your claude.ai login · Unset it to load your organization's connectors")
ZH = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web" / "lang" / "zh.json"


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class _Home(unittest.TestCase):
    """A fake home folder, a fake managed folder, and an environment without any of the names."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="pa-login-override-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.home = self.root / "home"
        self.home.mkdir()
        self.managed = self.root / "managed"
        self.settings = self.home / ".claude" / "settings.json"

    def found(self, status=None, environ=None):
        return override.login_overrides(status or {}, home=self.home, environ=environ or {},
                                        managed=[self.managed])

    def assertNoValue(self, text) -> None:
        for value in (TOKEN, KEY, RELAY):
            self.assertNotIn(value, str(text))


class FoundByNameTests(_Home):

    def test_a_token_in_the_settings_env_block_found_by_name_never_by_value(self) -> None:
        _write(self.settings, {"env": {"ANTHROPIC_AUTH_TOKEN": TOKEN, "OTHER": "x"}, "model": "opus"})
        found = self.found(SIGNED_IN)
        self.assertEqual(found, [{"where": str(self.settings), "name": "ANTHROPIC_AUTH_TOKEN", "kind": "key",
                                  "managed": False}])
        message = override.refused_message(found, system="win32")
        self.assertIn(f"Claude Code is using a key set in {self.settings} (ANTHROPIC_AUTH_TOKEN) instead of your "
                      f"Claude login, and that key is not accepted.", message)
        self.assertIn(f"Remove ANTHROPIC_AUTH_TOKEN from {self.settings}: delete its line in the file's \"env\" "
                      f"block, then press Check again.", message)
        self.assertNoValue(json.dumps(found) + message + override.info_message(found) + override.log_line(found))

    def test_an_environment_variable_with_how_to_remove_it_on_each_system(self) -> None:
        found = self.found(SIGNED_IN, {"ANTHROPIC_API_KEY": KEY, "PATH": "/bin"})
        self.assertEqual([(one["where"], one["name"]) for one in found], [("environment", "ANTHROPIC_API_KEY")])
        windows = override.refused_message(found, system="win32")
        self.assertIn("your environment (ANTHROPIC_API_KEY)", windows)
        self.assertIn("Edit environment variables for your account", windows)
        self.assertIn("quit and start this application again", windows)
        mac = override.refused_message(found, system="darwin")
        self.assertIn("export ANTHROPIC_API_KEY=...", mac)
        self.assertIn("~/.zshrc", mac)
        self.assertNoValue(windows + mac)

    def test_an_empty_variable_is_not_set(self) -> None:
        self.assertEqual(self.found(SIGNED_IN, {"ANTHROPIC_API_KEY": "  "}), [])

    def test_an_api_key_helper_and_a_managed_file_and_its_drop_in(self) -> None:
        _write(self.home / ".claude" / "settings.local.json", {"apiKeyHelper": "/opt/fake/get-key.sh"})
        _write(self.managed / "managed-settings.json", {"env": {"CLAUDE_CODE_OAUTH_TOKEN": TOKEN}})
        _write(self.managed / "managed-settings.d" / "10-relay.json", {"env": {"ANTHROPIC_BASE_URL": RELAY}})
        found = self.found(SIGNED_IN)
        self.assertEqual(sorted((one["name"], one["kind"]) for one in found),
                         [("ANTHROPIC_BASE_URL", "context"), ("CLAUDE_CODE_OAUTH_TOKEN", "key"),
                          ("apiKeyHelper", "helper")])
        message = override.refused_message(found)
        local = self.home / ".claude" / "settings.local.json"
        self.assertIn(f"Remove the \"apiKeyHelper\" line from {local}, then press Check again.", message)
        self.assertIn("(a managed settings file: editing it needs administrator rights)", message)
        self.assertNotIn("ANTHROPIC_BASE_URL", message)          # where calls go is never the fault
        self.assertNoValue(json.dumps(found) + message)
        self.assertNotIn("/opt/fake/get-key.sh", json.dumps(found) + message)   # the helper's command, never read out

    def test_how_the_status_signs_in(self) -> None:
        self.assertEqual(self.found(SIGNED_IN), [])
        self.assertEqual([(one["name"], one["kind"]) for one in self.found(OAUTH_TOKEN)],
                         [("oauth_token", "method")])
        self.assertEqual(self.found({"loggedIn": False, "authMethod": "none"}), [])

    def test_every_sentence_is_in_the_chinese_table(self) -> None:
        table = json.loads(ZH.read_text(encoding="utf-8"))
        # As api/web/i18n.js tries them: the most particular (most words of its own) first.
        keys = sorted((key for key in table if re.search(r"\{\d+\}", key)),
                      key=lambda key: -len(re.sub(r"\{\d+\}", "", key)))
        patterns = [re.compile("^" + re.sub(r"\\\{\d+\\\}", "(.*)", re.escape(key)) + "$", re.S) for key in keys]
        found = [{"where": "environment", "name": "ANTHROPIC_API_KEY", "kind": "key"}]
        sentences = [override.info_message(found), override.info_message(
            [{"where": "/x/settings.json", "name": "ANTHROPIC_BASE_URL", "kind": "context"}]),
            override.info_message([{"where": "claude auth status", "name": "oauth_token", "kind": "method"}])]
        for system in ("win32", "darwin"):
            sentences += override._fixes(found, system)
        sentences += override._fixes([{"where": "/x/s.json", "name": "ANTHROPIC_AUTH_TOKEN", "kind": "key"},
                                      {"where": "/x/s.json", "name": "apiKeyHelper", "kind": "helper"}])
        sentences += override._fixes([{"where": "/m/managed-settings.json", "name": "ANTHROPIC_AUTH_TOKEN",
                                       "kind": "key", "managed": True}])
        for message in (override.refused_message(found),
                        override.refused_message([{"where": "claude auth status", "name": "oauth_token",
                                                   "kind": "method"}]),
                        override.refused_message([], precedence=True)):
            head = next((p.match(message) for p in patterns if p.match(message)), None)
            self.assertIsNotNone(head, message)
            sentences.append(head.groups()[-1])              # the fix after the head, a sentence of its own
        for sentence in sentences:
            self.assertTrue(any(p.match(sentence) for p in patterns), sentence)


class _Provider(ClaudeCodeProvider):
    def __init__(self, status):
        super().__init__()
        self.status = dict(status)

    def executable(self):
        return "C:/fake/claude.exe"

    def _resolve(self):
        return "cli", "C:/fake/claude.exe", None

    def _ask_client(self, cli):
        return dict(self.status)


def _envelope(result: str, error: bool) -> str:
    return json.dumps({"type": "result", "is_error": error, "result": result, "usage": {}})


class ProviderTests(_Home):

    def setUp(self) -> None:
        super().setUp()
        clean = {name: value for name, value in os.environ.items()
                 if name not in override.KEY_NAMES + override.CONTEXT_NAMES + ("CLAUDE_CONFIG_DIR",)}
        clean.update(USERPROFILE=str(self.home), HOME=str(self.home))
        patcher = mock.patch.dict(os.environ, clean, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        managed = mock.patch.object(override, "managed_dirs", return_value=[self.managed])
        managed.start()
        self.addCleanup(managed.stop)

    def call(self, provider, stdout, stderr="", code=1):
        done = subprocess.CompletedProcess(args=[], returncode=code, stdout=stdout, stderr=stderr)
        with mock.patch.object(children, "run", return_value=done):
            return provider.invoke(ModelRequest(messages=[{"role": "user", "content": "hi"}]), "sonnet")

    def test_a_refused_call_says_where_the_key_is_and_how_to_remove_it(self) -> None:
        _write(self.settings, {"env": {"ANTHROPIC_AUTH_TOKEN": TOKEN}})
        written = self.settings.read_bytes()
        provider = _Provider(OAUTH_TOKEN)
        self.assertEqual(provider.check_availability("sonnet").state, AvailabilityState.AVAILABLE)
        with self.assertLogs("personalized_agent.models.providers.claude_code_provider", logging.DEBUG) as logs, \
                self.assertRaises(ModelInvocationError) as raised:
            self.call(provider, _envelope(NOT_LOGGED_IN, True), stderr=WARNING + "\n")
        verdict = raised.exception.availability
        self.assertEqual(verdict.state, AvailabilityState.CREDENTIAL_INVALID)
        self.assertTrue(verdict.requires_user_action())
        self.assertTrue(verdict.reason.startswith(
            f"Claude Code is using a key set in {self.settings} (ANTHROPIC_AUTH_TOKEN) instead of your Claude login"))
        self.assertIn("delete its line in the file's \"env\" block, then press Check again.", verdict.reason)
        warnings = [r.getMessage() for r in logs.records if r.levelno == logging.WARNING]
        self.assertTrue(any(verdict.reason in line for line in warnings), warnings)
        self.assertNoValue(verdict.reason + "\n".join(r.getMessage() for r in logs.records))
        # The status says it too, and the model is not offered till it is mended.
        self.assertEqual(provider.get_auth_status().detail, verdict.reason)
        self.assertEqual(provider.check_availability("sonnet").state, AvailabilityState.CREDENTIAL_INVALID)
        self.assertEqual(provider.capability_model()["login_override_note"], "")
        self.assertNoValue(json.dumps(provider.capability_model(), default=str))
        self.assertEqual(self.settings.read_bytes(), written)    # the user's file never changed: the fix is theirs
        # The line removed (the user's own act): let go once looked at again.
        _write(self.settings, {"env": {}})
        provider.status = dict(SIGNED_IN)
        provider._auth_status(force=True)
        provider.login_overrides(force=True)
        self.assertEqual(provider.check_availability("sonnet").state, AvailabilityState.AVAILABLE)
        self.assertTrue(provider.get_auth_status().detail.startswith("signed in to"))

    def test_the_warning_alone_still_explains_it(self) -> None:
        provider = _Provider(SIGNED_IN)
        provider.get_auth_status()
        with self.assertRaises(ModelInvocationError) as raised:
            self.call(provider, _envelope(NOT_LOGGED_IN, True), stderr=WARNING)
        reason = raised.exception.availability.reason
        self.assertTrue(reason.startswith("Claude Code says a key or token set elsewhere takes precedence"), reason)
        self.assertIn(str(self.settings), reason)

    def test_check_again_lets_it_go(self) -> None:
        _write(self.settings, {"env": {"ANTHROPIC_AUTH_TOKEN": TOKEN}})
        provider = _Provider(OAUTH_TOKEN)
        provider.get_auth_status()
        with self.assertRaises(ModelInvocationError):
            self.call(provider, _envelope(NOT_LOGGED_IN, True))
        self.assertEqual(provider.check_availability("sonnet").state, AvailabilityState.CREDENTIAL_INVALID)
        provider.forget()
        self.assertEqual(provider.check_availability("sonnet").state, AvailabilityState.AVAILABLE)

    def test_a_working_key_is_shown_quietly(self) -> None:
        _write(self.settings, {"env": {"ANTHROPIC_API_KEY": KEY, "ANTHROPIC_BASE_URL": RELAY}})
        provider = _Provider({"loggedIn": True, "authMethod": "api_key", "apiProvider": "firstParty"})
        before = provider.get_auth_status().detail
        answer = self.call(provider, _envelope("hello", False), code=0)
        self.assertEqual(answer.text, "hello")
        self.assertEqual(provider.capability_model()["login_override_note"],
                         f"Claude Code uses a key from {self.settings} (ANTHROPIC_API_KEY, ANTHROPIC_BASE_URL), "
                         f"not your Claude login.")
        self.assertEqual(provider.get_auth_status().detail, before)
        self.assertTrue(before.startswith("signed in to"))
        self.assertEqual(provider.check_availability("sonnet").state, AvailabilityState.AVAILABLE)
        self.assertNoValue(json.dumps(provider.capability_model(), default=str))

    def test_nothing_found_everything_said_as_before(self) -> None:
        provider = _Provider(SIGNED_IN)
        provider.get_auth_status()
        with self.assertRaises(ModelInvocationError) as raised:
            self.call(provider, _envelope(NOT_LOGGED_IN, True))
        verdict = raised.exception.availability
        self.assertEqual((verdict.state, verdict.reason), (AvailabilityState.AUTHENTICATION_REQUIRED, NOT_LOGGED_IN))
        self.assertEqual(provider.capability_model()["login_override_note"], "")
        self.assertEqual(provider.capability_model()["login_overrides"], [])
        self.assertTrue(provider.get_auth_status().detail.startswith("signed in to"))
        signed_out = _Provider({"loggedIn": False})
        self.assertEqual(signed_out.get_auth_status().detail, "Claude Code (command line) is not signed in.")
        self.assertEqual(signed_out.check_availability("sonnet").reason, ClaudeCodeProvider.SIGN_IN)

    def test_other_failures_are_left_alone(self) -> None:
        _write(self.settings, {"env": {"ANTHROPIC_AUTH_TOKEN": TOKEN}})
        provider = _Provider(OAUTH_TOKEN)
        with self.assertRaises(ModelInvocationError) as raised:
            self.call(provider, _envelope("You've hit your session limit · resets 11:50pm (Europe/Lisbon)", True))
        self.assertEqual(raised.exception.availability.state, AvailabilityState.RATE_LIMITED)


if __name__ == "__main__":
    unittest.main()
