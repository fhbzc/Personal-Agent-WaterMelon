"""THE MORNING RECOMMENDATIONS, IN THE CHAT (the user, 2026-11-23: "现在每天早上时间，除了summary还要有个早间recommendation
(和之前报纸的逻辑一样，但是直接在chat里给), 找一些user可能感兴趣但是还没看过的新闻"). Once at the morning time, right after
the summary; its interests from the project pictures and the pages read; an item already seen, one with a link not
found, one with too little new in it left out; none worth it - nothing; the switch off - nothing; one message in parts
to the chat. Fake models and a fake web; every project, page and story here is made up."""

from __future__ import annotations

import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.agent.notify_model import NotificationModel
from personalized_agent.agent.notify_model import morning_news as mn
from personalized_agent.agent.notify_model.summaries import DaySummaries
from personalized_agent.common import modules
from personalized_agent.common.events.models import ListenerEvent
from personalized_agent.common.step_notes import StepNotes, steps_root
from personalized_agent.models import usage_budget

OPENED_URL = "https://example.org/news/pier-pilings-rot"
GOOD_URL = "https://example.org/news/tide-gauges-open"
SEEN_TITLE_URL = "https://example.net/storm-drift"
LOW_URL = "https://example.com/tide-basics"


class _Model:
    """Answers by the task each call is made under (a callable is given the request); keeps every call."""

    def __init__(self):
        self.by_task, self.asked = {}, []

    def answer(self, task, *texts):
        self.by_task.setdefault(task, []).extend(texts)

    def invoke(self, request, role=None):
        self.asked.append((request, role))
        queue = self.by_task.get(request.task) or []
        said = queue.pop(0) if queue else ""
        if callable(said):
            said = said(request)
        return SimpleNamespace(text=said, usage=SimpleNamespace(input_tokens=100, output_tokens=10),
                               stop_reason="end_turn", tool_calls=[], raw_content=None)

    def calls(self, task):
        return [(request, role) for request, role in self.asked if request.task == task]


def _point(head, url, text="Follows your harbour survey; new readings", gain=4, published=""):
    return {"head": head, "text": text, "url": url, "gain": gain, "published": published}


class MorningNewsTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.app.config.set("display_language", "en")
        self.root = steps_root(self.app.paths.data_dir)
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        self.model = _Model()
        self.told, self.queries = [], []
        self.notify = NotificationModel(
            self.app.config, self.model, lambda step: StepNotes(step, self.root),
            Path(self.app.paths.data_dir) / "notify_news_test", pictures=self.app.project_pictures,
            relay=self._relay, notifications=self.app.notifications, scheduler=self.app.scheduler,
            waiting_for_user=lambda: [{"title": "Approve the letter to the harbour office"}],
            did_since=lambda since: [], clock=lambda: self.now)
        self.day = (self.now + timedelta(days=1)).astimezone()

    # -- made up ------------------------------------------------------------------------------------------------
    def _relay(self, sender, title, message, **said):
        ident = f"note_{len(self.told) + 1}"
        self.told.append({"sender": sender, "title": title, "message": message, "id": ident, **said})
        return SimpleNamespace(id=ident)

    def _search(self, query):
        self.queries.append(query)
        return {"results": [{"title": "Open tide-gauge data for the North Sea", "url": GOOD_URL, "snippet": "hourly"},
                            {"title": "Pier pilings rot faster", "url": OPENED_URL, "snippet": "pilings"},
                            {"title": "Why tide tables drift after storms", "url": SEEN_TITLE_URL, "snippet": "drift"},
                            {"title": "Tide basics", "url": LOW_URL, "snippet": "basics"}]}

    def _project(self, ident="proj_harbour", title="Harbour survey"):
        picture = {"v": 1, "project_id": ident, "title": title, "updated_at": self.now.isoformat(),
                   "one_line": "Charting the harbour's tides for the pier survey",
                   "status": {"state": "active", "text": "tide charts drafted"},
                   "activity": [], "resources": [], "linked": [], "todos": [], "changes": [], "questions": [],
                   "folders": []}
        self.app.project_pictures.folders.write_picture(ident, picture, f"# {title}\n")

    def _page(self, title, url, days_ago=1.0):
        self.app.raw_store.add_event(ListenerEvent(
            event_type="browser.navigation", source="browser", application="chrome",
            timestamp=self.day.astimezone(timezone.utc) - timedelta(days=days_ago),
            data={"title": title, "url": url, "browser": "chrome"}))

    def _summaries(self, running=True, **more):
        recommendations = mn.MorningRecommendations(self.notify, self._relay, search=self._search,
                                                    fetch=lambda url: {"url": url, "text": "a page"},
                                                    later=lambda job: job(), running=lambda: running, **more)
        return DaySummaries(self.notify, lambda: self.signals, self._relay, clock=lambda: self.now,
                            recommendations=recommendations)

    def _at(self, hour, **signals):
        when = self.day.replace(hour=int(hour), minute=int(round(hour % 1 * 60)), second=0, microsecond=0)
        self.signals = dict({"present": True, "day": when.date().isoformat(), "hour": hour, "day_hour": hour,
                             "day_started_at": when.replace(hour=6, minute=0).isoformat()}, **signals)
        return when

    def _answers(self, parts, headline="New on your harbour tides."):
        def answer(request):
            request.tool_runner("web_search", {"query": "open tide gauge data"})   # through the app's web tool
            return json.dumps({"headline": headline, "parts": parts})
        self.model.answer(mn.TASK_MORNING_NEWS, answer)

    # -- the tests ----------------------------------------------------------------------------------------------
    def test_once_at_the_morning_time_after_the_summary_from_the_pictures_and_the_reading(self) -> None:
        self._project()
        self._page("Storm surge and harbour tides - Coastal Notes", "https://example.edu/coast/storm-surge?u=7")
        StepNotes("agent_chat", self.root).write_md("Pages over videos.", "the user said so")
        # Of the agent's own chat notes, what interests them and what finds fit them (the user, 2026-12-15).
        from personalized_agent.heartbeat.judgment.chat_notes import chat_notes_of
        kept = chat_notes_of(self.root)
        kept.write("tides", "They follow harbour tides", "interest", "Tide gauges, storm surge.")
        kept.write("how-to-open", "How to open with them", "how", "Short and plain.")
        self._answers([{"label": "Tide modelling", "points": [
            _point("Open tide-gauge data for the North Sea", GOOD_URL, published="")]}])
        summaries = self._summaries()
        self.assertEqual(summaries.look(self._at(6.0, usual_start_hour=9.5)), {}, "not before the morning's time")
        self.assertEqual(self.model.calls(mn.TASK_MORNING_NEWS), [])
        morning = summaries.look(self._at(8.75, usual_start_hour=9.5))["morning"]
        self.assertTrue(morning["recommendations"]["said"])
        self.assertEqual([one["sender"] for one in self.told], ["morning", "summary", "judgment"],
                         "the summary, its report, then the recommendations - as the judgment system")
        [(request, role)] = self.model.calls(mn.TASK_MORNING_NEWS)
        self.assertEqual(role, "primary", "the large model")
        self.assertIn("web_search", [tool.name for tool in request.tools])
        self.assertEqual(self.queries, ["open tide gauge data"], "searched live through the app's web tool")
        given = json.loads(request.messages[0]["content"])
        self.assertEqual(given["their_work"][0]["project"], "Harbour survey", "interests from the pictures")
        self.assertIn("pier survey", given["their_work"][0]["one_line"])
        self.assertEqual(given["their_reading"][0]["title"], "Storm surge and harbour tides - Coastal Notes")
        self.assertEqual(given["their_reading"][0]["address"], "https://example.edu/coast/storm-surge",
                         "an address without what follows it")
        self.assertIn("Pages over videos.", given["recommendation_notes"], "the agent chat's rules")
        self.assertIn("Tide gauges, storm surge.", given["recommendation_notes"], "its notes of what interests them")
        self.assertNotIn("Short and plain.", given["recommendation_notes"], "only those of interests and finds")
        self.assertIn("EXAMPLE (display language: English)", request.system, "a made-up example, as the summaries")
        told = self.told[-1]
        self.assertTrue(told["wait"], "waits in the list - the side panel does not open by itself")
        meta = told["metadata"]
        self.assertTrue(meta["recommended"])
        self.assertEqual(meta["structured"]["parts"][0]["points"][0],
                         {"head": "Open tide-gauge data for the North Sea",
                          "text": "Follows your harbour survey; new readings", "url": GOOD_URL})
        self.assertIn(GOOD_URL, told["message"], "the link in its plain words too")
        # ONCE THAT DAY: the next look makes none.
        self.assertEqual(summaries.look(self._at(10.0, usual_start_hour=9.5)), {})
        self.assertEqual(len(self.model.calls(mn.TASK_MORNING_NEWS)), 1)
        self.assertEqual(summaries.recommendations.after_morning(self.signals["day"])["skipped"], "made already today")

    def test_what_was_seen_a_link_not_found_and_too_little_new_are_left_out(self) -> None:
        self._project()
        self._page("Pier pilings rot faster", OPENED_URL, days_ago=12)                 # opened, by its address
        self._page("Why tide tables drift after storms | Harbour Weekly - Google Chrome", "https://example.net/x")
        self._answers([{"label": "Tide modelling", "points": [
            _point("Pier pilings rot faster, a study finds", OPENED_URL),
            _point("Why tide tables drift after storms", SEEN_TITLE_URL),            # read, by its title
            _point("A tide story never searched for", "https://example.org/made-up-story"),
            _point("Tide basics", LOW_URL, gain=1),
            _point("An old tide story", GOOD_URL + "-old", published="2020-01-01"),
            _point("Open tide-gauge data for the North Sea", GOOD_URL)]}])
        summaries = self._summaries()
        said = summaries.look(self._at(8.75, usual_start_hour=9.5))["morning"]["recommendations"]
        self.assertEqual(said["items"], 1)
        whys = {one["title"]: one["why"] for one in said["left_out"]}
        self.assertEqual(whys["Pier pilings rot faster, a study finds"], "opened or recommended already")
        self.assertEqual(whys["Why tide tables drift after storms"], "read or recommended already, by its title")
        self.assertEqual(whys["A tide story never searched for"], "a link it did not find")
        self.assertEqual(whys["Tide basics"], "too little new in it")
        self.assertEqual(whys["An old tide story"], "a link it did not find")
        points = self.told[-1]["metadata"]["structured"]["parts"][0]["points"]
        self.assertEqual([one["url"] for one in points], [GOOD_URL])
        # RECOMMENDED ONCE, NEVER AGAIN: the next morning the same story is left out.
        self.now += timedelta(days=1)
        self.day += timedelta(days=1)
        self._answers([{"label": "Tide modelling", "points": [_point("Open tide-gauge data, again", GOOD_URL)]}])
        told = len(self.told)
        said = summaries.look(self._at(8.75, usual_start_hour=9.5))["morning"]["recommendations"]
        self.assertEqual(said["why"], "nothing worth it")
        self.assertEqual(said["left_out"][0]["why"], "opened or recommended already")
        self.assertNotIn("judgment", [one["sender"] for one in self.told[told:]])
        given = json.loads(self.model.calls(mn.TASK_MORNING_NEWS)[-1][0].messages[0]["content"])
        self.assertIn("Open tide-gauge data for the North Sea", given["recommended_before"])

    def test_an_old_one_by_its_own_date_is_left_out(self) -> None:
        self._project()
        old = (self.day - timedelta(days=mn.FRESH_DAYS + mn.LATE_DAYS + 2)).date().isoformat()
        self._answers([{"label": "Tides", "points": [_point("Open tide-gauge data", GOOD_URL, published=old)]}])
        said = self._summaries().look(self._at(8.75, usual_start_hour=9.5))["morning"]["recommendations"]
        self.assertEqual((said["why"], said["left_out"][0]["why"]), ("nothing worth it", "not recent"))

    def test_none_worth_it_nothing_is_told(self) -> None:
        self._project()
        self._answers([], headline="")
        said = self._summaries().look(self._at(8.75, usual_start_hour=9.5))["morning"]["recommendations"]
        self.assertEqual(said["why"], "nothing worth it")
        self.assertNotIn("judgment", [one["sender"] for one in self.told])

    def test_nothing_to_go_on_no_call(self) -> None:
        said = self._summaries().look(self._at(8.75, usual_start_hour=9.5))["morning"]["recommendations"]
        self.assertEqual(said["why"], "nothing to go on")
        self.assertEqual(self.model.calls(mn.TASK_MORNING_NEWS), [])

    def test_the_switch_off_private_mode_or_not_running_nothing(self) -> None:
        self._project()
        self.app.config.set("module_judgment_enabled", False)
        self.assertFalse(modules.enabled(self.app.config, "judgment"))
        said = self._summaries().look(self._at(8.75, usual_start_hour=9.5))["morning"]["recommendations"]
        self.assertEqual(said["skipped"], "switched off")
        self.app.config.set("module_judgment_enabled", True)
        from personalized_agent.common.privacy_folders import MODE_SETTING
        self.app.config.set(MODE_SETTING, True)
        self.assertEqual(self._summaries().recommendations.after_morning("2030-01-01")["skipped"], "private mode")
        self.app.config.set(MODE_SETTING, False)
        # A notification model that only is built (a test, before the application starts): none.
        built = DaySummaries(self.notify, lambda: {}, self._relay, clock=lambda: self.now)
        self.assertEqual(built.recommendations.after_morning("2030-01-02")["skipped"],
                         "the notification model is not running")
        self.assertEqual(self.model.calls(mn.TASK_MORNING_NEWS), [])
        self.assertNotIn("judgment", [one["sender"] for one in self.told])

    def test_delivered_to_the_chat_in_parts_with_its_links(self) -> None:
        self._project()
        self._answers([{"label": "Tide modelling", "points": [_point("Open tide-gauge data", GOOD_URL)]}])
        news = mn.MorningRecommendations(self.notify, lambda *said, **more: self.app.delivery.send(*said, **more),
                                         search=self._search, fetch=lambda url: {}, later=lambda job: job(),
                                         running=lambda: True)
        said = news.make("2030-01-03", self.now)
        self.assertTrue(said["said"], said)
        row = self.app.notifications.get(said["notification"])
        meta = row["metadata"] if isinstance(row["metadata"], dict) else json.loads(row["metadata"])
        self.assertEqual(meta["delivery"]["sender"], "judgment", "the judgment system's switch")
        self.assertEqual(meta["structured"]["parts"][0]["points"][0]["url"], GOOD_URL)
        from personalized_agent.common.notifications import category_of
        self.assertEqual(category_of(row), "Recommended content")
        message = next((one for one in self.app.conversations.stretch(self.app.notes_conversation())
                        if (one.get("metadata") or {}).get("notification_id") == said["notification"]), None)
        self.assertIsNotNone(message, "said in the side panel's chat")
        self.assertEqual(message["metadata"]["structured"]["parts"][0]["points"][0]["head"], "Open tide-gauge data")
        # The card: each item's title its link (notes.js sideStructuredHtml).
        root = Path(__file__).resolve().parents[1] / "personalized_agent"
        notes = (root / "api" / "web" / "notes.js").read_text(encoding="utf-8")
        self.assertIn("${sidePointHead(one)}", notes)
        self.assertIn('target="_blank" rel="noopener noreferrer" title="${escapeHtml(link)}">${head}</a>', notes)
        words = json.loads((root / "api" / "web" / "lang" / "zh.json").read_text(encoding="utf-8"))
        self.assertIn(mn.TITLE, words)
        self.assertIn(mn.REASON, words)

    def test_a_link_found_whole_or_on_a_site_a_client_search_named(self) -> None:
        from personalized_agent.runtime.web_guard import WebGuard
        guard = WebGuard()
        guard.know("they read https://example.edu/coast/storm-surge", "user")
        before = (set(guard.known_addresses), set(guard.known_hosts))
        self.assertFalse(mn._found(guard, "https://example.edu/coast/storm-surge", before), "theirs, not found")
        guard.found(["example.org"])                    # a client's own search names only the sites (Codex)
        self.assertTrue(mn._found(guard, GOOD_URL, before))
        guard.know(f"results: {SEEN_TITLE_URL}", "web")  # whole addresses found: only those
        self.assertTrue(mn._found(guard, SEEN_TITLE_URL, before))
        self.assertFalse(mn._found(guard, GOOD_URL, before))

    def test_its_module_and_tier(self) -> None:
        self.assertEqual(modules.module_of(mn.TASK_MORNING_NEWS), "judgment", "off with the judgment system")
        self.assertEqual(usage_budget.tier_of(mn.TASK_MORNING_NEWS), "background")


if __name__ == "__main__":
    unittest.main()
