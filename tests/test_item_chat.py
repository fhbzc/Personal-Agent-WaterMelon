"""A chat for each thing in the report, this thing only (the user, 2026-11-22: "每个item都要有个chat的地方，我可以对这个item (this
item only进行chat, 然后模型做对应的操作和回复)"), and its quick answer shown at once ("让按钮先反应再处理后台的东西").
Everything here is made up."""

from __future__ import annotations

import threading
import unittest
from datetime import datetime, timezone
from unittest import mock

import support  # noqa: F401
from support import TemporaryAgent

WEB = support.ROOT / "personalized_agent" / "api" / "web"
REF = "agenda:ag_lighthouse"


class ItemChatTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        now = datetime.now(timezone.utc).isoformat()
        self.app.db.execute("INSERT INTO report_events (id, title, created_at, updated_at) VALUES "
                            "('ev_light', 'Lighthouse logbook copy', ?, ?)", (now, now))
        self.app.db.execute("INSERT INTO report_event_items (key, event_id, title, added_at) VALUES "
                            "(?, 'ev_light', 'Send the logbook copy to the keeper', ?)", ("approve:" + REF, now))
        self.assertTrue(self.app.agent.tools.has("report_item_answer"))

    def _run(self, args):
        return self.app.agent.tools._handlers["report_item_answer"](args)

    def test_the_tool_answers_only_a_thing_waiting_in_the_report(self) -> None:
        with mock.patch.object(self.app.approvals, "decide", return_value={"done": True}) as decided:
            self.assertIn("error", self._run({"ref": "agenda:someone_else", "how": "approve"}))
            decided.assert_not_called()
            self.assertTrue(self._run({"ref": REF, "how": "approve"})["done"])
            decided.assert_called_with(REF, True, "", already=False)
            self._run({"ref": REF, "how": "already"})
            decided.assert_called_with(REF, False, "", already=True)
            self.assertIn("error", self._run({"ref": REF, "how": "reply"}), "a reply needs the user's words")

    def test_acting_from_a_thread_is_reviewed(self) -> None:
        self.assertIn("report_item_answer", self.app.EVENT_ACTING_TOOLS)

    def test_a_chat_goes_to_the_agent_never_taken_for_a_no(self) -> None:
        from personalized_agent.api.routes import build_routes
        routes = build_routes(self.app)

        class Request(dict):
            def require(self, key):
                return self[key]
        held = {"id": "ev_light", "items": [{"key": "approve:" + REF, "ref": REF, "kind": "approve",
                                             "title": "Send the logbook copy to the keeper"}]}
        fronts = []
        done = threading.Event()

        def handled(text, conversation, front=""):
            fronts.append(front)
            done.set()
            return {"answer": "It is the copy for the keeper."}
        with mock.patch.object(self.app.reports, "latest_issue", return_value={"tabs": {"needs_you": [held]}}), \
                mock.patch.object(self.app.approvals, "decide") as decided, \
                mock.patch.object(self.app.agent, "handle_message", side_effect=handled):
            said = routes[("POST", "/api/report/event/reply")](Request(
                id="ev_light", ref=REF, item="approve:" + REF, text="What is this one?", chat=True))
            self.assertTrue(said["going"])
            self.assertTrue(done.wait(10))
            decided.assert_not_called()
        self.assertIn(f'its key is "{REF}"', fronts[0])
        self.assertIn("A question about it: answer it, and do nothing.", fronts[0])

    def test_the_side_panel_answers_at_once_and_has_a_chat_per_thing(self) -> None:
        notes = (WEB / "notes.js").read_text(encoding="utf-8")
        click = notes[notes.index('const at = event.target.closest("[data-side-answer]");'):]
        self.assertLess(click.index("holder.textContent = `✓ ${words}`;"), click.index('await api.post("/api/report/event/answer"'),
                        "shown before it goes")
        self.assertIn("holder.innerHTML = before;", click, "put back when it could not be done")
        # "Chat about this" (2026-11-28): no box of its own
        self.assertIn('sideChatAboutHtml({ kind: "report_ask", event: String(one.id || "")', notes)
        self.assertIn("text, chat: true });", notes)


if __name__ == "__main__":
    unittest.main()
