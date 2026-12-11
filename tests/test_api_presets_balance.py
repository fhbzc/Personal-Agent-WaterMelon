"""DEEPSEEK, MOONSHOT'S KIMI AND ALIBABA'S QWEN BY THEIR OWN APIs (the user, 2026-11-23: "另外国内的agent是不是也有cli/desktop (比如
deepseek, kimi之类的)" - "你这些都加上。要注意要有对应的小模型，token plan extraction, 基于token plan的限制等等").

Their presets' addresses and models as their docs say them; the small model picked by code from what each lists; the
balance DeepSeek and Moonshot report to the key, read into the room kept per provider - a low one saves, a spent one
blocks; their errors as the app's states. No request leaves this process: the HTTP call is stood in for."""

from __future__ import annotations

import unittest
from unittest import mock

from support import TemporaryAgent

from personalized_agent.models import usage_budget
from personalized_agent.models.base import AvailabilityState, ModelDescriptor
from personalized_agent.models.providers import openai_compatible as oc
from personalized_agent.models.providers.openai_compatible import PRESETS, OpenAICompatibleProvider


class _Creds:
    def __init__(self, **kept) -> None:
        self.kept = dict(kept)

    def get(self, key):
        return self.kept.get(key)

    def set(self, key, value):
        self.kept[key] = value

    def delete(self, key):
        self.kept.pop(key, None)

    def has(self, key):
        return key in self.kept


def _preset(provider_id: str):
    return next(one for one in PRESETS if one.provider_id == provider_id)


def _provider(provider_id: str, listed=None) -> OpenAICompatibleProvider:
    provider = OpenAICompatibleProvider(_Creds(**{f"{provider_id}.api_key": "fake-key"}), _preset(provider_id))
    if listed is not None:
        provider._models = [ModelDescriptor(one, one) for one in listed]
    return provider


class PresetTests(unittest.TestCase):
    def test_their_addresses_and_models_as_their_docs_say(self) -> None:
        deepseek, moonshot, qwen = _preset("deepseek"), _preset("moonshot"), _preset("qwen")
        self.assertEqual(deepseek.base_url, "https://api.deepseek.com")
        self.assertEqual([one for one, _ in deepseek.models], ["deepseek-v4-pro", "deepseek-flash"])
        self.assertEqual(moonshot.base_url, "https://api.moonshot.cn/v1")
        self.assertIn("https://api.moonshot.ai/v1", moonshot.note)
        self.assertIn("kimi-k3.1-pro-highspeed", [one for one, _ in moonshot.models])
        self.assertEqual(qwen.base_url, "https://dashscope.aliyuncs.com/compatible-mode/v1")
        self.assertIn("dashscope-intl.aliyuncs.com", qwen.note)
        self.assertIn("coding.dashscope.aliyuncs.com", qwen.note)
        self.assertEqual([one for one, _ in qwen.models], ["qwen4-max", "qwen3.7-plus", "qwen3.8-flash"])
        self.assertEqual((deepseek.balance, moonshot.balance, qwen.balance),
                         (("/user/balance", "deepseek"), ("/users/me/balance", "moonshot"), ("", "")))

    def test_its_docs_names_offered_once_a_key_is_given_and_it_lists_none(self) -> None:
        provider = _provider("deepseek")
        with mock.patch.object(provider, "_request", return_value={"object": "list", "data": []}):
            self.assertEqual([one.id for one in provider.list_models()], ["deepseek-v4-pro", "deepseek-flash"])
        nokey = OpenAICompatibleProvider(_Creds(), _preset("deepseek"))
        with mock.patch.dict("os.environ", {"DEEPSEEK_API_KEY": ""}):
            self.assertEqual(nokey.list_models(), [], "no key: connect it first")

    def test_the_small_model_picked_from_what_it_lists(self) -> None:
        self.assertEqual(_provider("deepseek", ["deepseek-v4-pro", "deepseek-flash"]).small_model_for(
            "deepseek-v4-pro"), "deepseek-flash")
        self.assertEqual(_provider("moonshot", ["kimi-k3", "kimi-k3.1-pro", "kimi-k3.1-pro-highspeed"])
                         .small_model_for("kimi-k3.1-pro"), "kimi-k3.1-pro-highspeed")
        self.assertEqual(_provider("qwen", ["qwen4-max", "qwen3.7-plus", "qwen3.8-flash"]).small_model_for(
            "qwen4-max"), "qwen3.8-flash")
        self.assertEqual(_provider("deepseek", ["deepseek-v5-pro", "deepseek-v5-flash"]).small_model_for(
            "deepseek-v5-pro"), "deepseek-v5-flash", "a newer list: its own names, none written here")
        self.assertEqual(_provider("deepseek", ["deepseek-v4-pro"]).small_model_for("deepseek-v4-pro"),
                         "deepseek-v4-pro", "nothing fast listed: itself")
        self.assertEqual(_provider("openai", ["gpt-x"]).small_model_for("gpt-x"), "gpt-x", "no fast words: itself")
        self.assertEqual(_provider("deepseek", []).small_model_for("deepseek-v4-pro"), "deepseek-flash",
                         "listed nothing yet: its docs' names")

    def test_their_errors_as_the_app_s_states(self) -> None:
        with mock.patch.object(usage_budget, "BUDGET", None):
            self.assertEqual(_provider("deepseek")._verdict(402, "Insufficient Balance", None).state,
                             AvailabilityState.QUOTA_EXHAUSTED)
            self.assertEqual(_provider("deepseek")._verdict(429, "Rate Limit Reached", None).state,
                             AvailabilityState.RATE_LIMITED)
            self.assertEqual(_provider("moonshot")._verdict(
                429, "exceeded_current_quota_error Account balance is insufficient", None).state,
                AvailabilityState.QUOTA_EXHAUSTED)
            self.assertEqual(_provider("qwen")._verdict(
                429, "insufficient_quota You exceeded your current quota", None).state,
                AvailabilityState.RATE_LIMITED, "DashScope's tokens a minute: it passes")
            self.assertEqual(_provider("qwen")._verdict(403, "Arrearage Access denied", None).state,
                             AvailabilityState.QUOTA_EXHAUSTED)


class BalanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.budget = self.app.usage_budget
        usage_budget.BUDGET = self.budget

    def _first(self, provider: OpenAICompatibleProvider) -> None:
        self.app.models.register(provider)
        self.app.models.set_chain([{"provider": provider.provider_id, "model": "m"}])

    def test_its_shapes_read(self) -> None:
        said = oc.parse_balance({"is_available": True, "balance_infos": [
            {"currency": "CNY", "total_balance": "110.00", "granted_balance": "10.00", "topped_up_balance": "100.00"}]},
            "deepseek")
        self.assertEqual((said["read"], said["amount"], said["currency"], said["available"]),
                         (True, 110.0, "CNY", True))
        said = oc.parse_balance({"code": 0, "data": {"available_balance": 49.58894, "voucher_balance": 46.58893,
                                                     "cash_balance": 3.00001}, "scode": "0x0", "status": True},
                                "moonshot")
        self.assertAlmostEqual(said["amount"], 49.58894)
        self.assertFalse(oc.parse_balance({"data": {}}, "moonshot")["read"])

    def test_a_low_balance_saves_and_a_spent_one_blocks(self) -> None:
        deepseek = _provider("deepseek")
        self._first(deepseek)
        for answer, level in (({"is_available": True, "balance_infos": [{"currency": "CNY", "total_balance": "100"}]},
                               "normal"),
                              ({"is_available": True, "balance_infos": [{"currency": "CNY", "total_balance": "1.5"}]},
                               "save"),
                              ({"is_available": False, "balance_infos": [{"currency": "CNY", "total_balance": "0"}]},
                               "blocked")):
            with mock.patch.object(deepseek, "_request", return_value=answer) as asked:
                self.assertTrue(deepseek.read_plan()["read"])
            self.assertEqual(asked.call_args[0][:2], ("GET", "/user/balance"))
            self.assertEqual(self.budget.level(), level, answer)
        self.assertEqual(self.budget.standing()["window"], "balance")
        self.assertIn("background", self.budget.check("list grouping"))
        self.assertEqual(self.budget.check("agent_instruction"), "", "the user's own still goes")
        self.assertEqual(self.budget.status()["balance"]["amount"], 0.0)
        self.assertEqual(self.budget.level(provider="claude_code"), "normal")

    def test_a_402_closes_it_and_the_settings_button_reads_it(self) -> None:
        moonshot = _provider("moonshot")
        self._first(moonshot)
        moonshot._verdict(429, "exceeded_current_quota_error", None)
        self.assertEqual(self.budget.level(), "blocked")
        from personalized_agent.api.routes import build_routes
        routes = build_routes(self.app)

        class Request(dict):
            def require(self, key):
                return self[key]
        with mock.patch.object(moonshot, "_request", return_value={"data": {"available_balance": 30.0}}):
            said = routes[("POST", "/api/models/client/refresh")](Request(provider="moonshot"))
        self.assertTrue(said["plan"]["read"])
        self.assertEqual(self.budget.level(), "normal", "money in it again")
        line = routes[("GET", "/api/usage/budget")](Request())
        self.assertTrue(line["applies"])
        self.assertTrue(moonshot.capability_model()["balance_read"])

    def test_qwen_has_no_balance_to_read(self) -> None:
        said = _provider("qwen").read_plan()
        self.assertFalse(said["read"])
        self.assertIn("no balance", said["how"])


if __name__ == "__main__":
    unittest.main()
