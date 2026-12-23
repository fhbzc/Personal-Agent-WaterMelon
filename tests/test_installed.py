"""What is installed, looked up by name (platform_layer/installed.py, agent/installed_tool.py) - and the notification
model and the work step offered it. The computer's own lists are never read here: each test gives its own."""

import json
import unittest
from types import SimpleNamespace
from unittest import mock

from personalized_agent.agent import installed_tool
from personalized_agent.agent.notify_model import decide
from personalized_agent.agent.things import work_step
from personalized_agent.platform_layer import installed

PROGRAMS = [{"name": "Harbour Viewer 15", "version": "15.84.8", "publisher": "Tidewater Ltd", "installed": "2026-12-15"},
            {"name": "Harbour Viewer Host", "version": "15.70.1", "publisher": "Tidewater Ltd", "installed": "2026-11-02"},
            {"name": "Ferry Timetables", "version": "2.1", "publisher": "Gull Co", "installed": ""}]


def _look(names, restart=None):
    asked = []

    def update(name):
        asked.append(name)
        return {"update": name.upper(), "installed": True, "tries": []}
    said = installed.look_up(names, programs=lambda: list(PROGRAMS), update=update,
                             restart=restart or (lambda: {"waits_for_restart": False}))
    return said, asked


class LookUpTests(unittest.TestCase):
    def test_a_program_by_its_name_gives_only_those_named(self):
        said, _ = _look(["harbour viewer"])
        found = said["found"]["harbour viewer"]
        self.assertEqual([one["version"] for one in found], ["15.84.8", "15.70.1"])
        self.assertNotIn("Ferry", json.dumps(said))

    def test_a_name_not_installed_says_so(self):
        said, _ = _look(["Lighthouse Clock"])
        self.assertIn("not installed", said["found"]["Lighthouse Clock"])

    def test_an_update_by_its_number_is_read_as_an_update(self):
        said, asked = _look(["kb5000001"])
        self.assertEqual(asked, ["kb5000001"])
        self.assertTrue(said["found"]["kb5000001"]["installed"])

    def test_whether_a_restart_waits_is_given(self):
        said, _ = _look(["Ferry"], restart=lambda: {"waits_for_restart": True, "says_so": ["RebootRequired"]})
        self.assertTrue(said["restart"]["waits_for_restart"])

    def test_never_everything_short_names_and_too_many_cut(self):
        said, _ = _look(["", "a", "ab"])
        self.assertIn("error", said)
        said, _ = _look(["Harbour", "Ferry", "Gull", "Tide", "Viewer", "Timetables"])
        self.assertEqual(len(said["found"]), installed.MOST_NAMES)

    def test_the_tool_takes_its_names(self):
        with mock.patch.object(installed, "look_up", return_value={"found": {}}) as looked:
            installed_tool.run({"names": ["Harbour Viewer"]})
        looked.assert_called_once_with(["Harbour Viewer"])


class _LookingModel:
    """Looks once with the tool, then answers."""

    def __init__(self, answer):
        self.answer, self.requests = answer, []

    def invoke(self, request, role=None):
        self.requests.append(request)
        usage = SimpleNamespace(input_tokens=100, output_tokens=10)
        if len(self.requests) == 1:
            call = SimpleNamespace(id="call_1", name=installed_tool.NAME, arguments={"names": ["Harbour Viewer"]})
            return SimpleNamespace(text="", usage=usage, stop_reason="tool_use", tool_calls=[call], raw_content=None)
        return SimpleNamespace(text=self.answer, usage=usage, stop_reason="end_turn", tool_calls=[], raw_content=None)


class NotificationModelTests(unittest.TestCase):
    def test_it_looks_before_it_decides_and_the_look_is_kept(self):
        model = _LookingModel(json.dumps({"decisions": [{"id": "e1", "decision": "drop",
                                                         "why": "Harbour Viewer is at 15.84.8 already"}]}))
        found = {"found": {"Harbour Viewer": [PROGRAMS[0]]}}
        with mock.patch.object(installed_tool, "run", return_value=found):
            said = decide.Decider(model).decide(
                [{"id": "e1", "kind": "other", "text": "Install the Harbour Viewer 15.84.8 update by 20:00"}], {})
        self.assertEqual(said["decisions"]["e1"]["decision"], "drop")
        self.assertEqual(said["decisions"]["e1"]["by"], "model")
        self.assertEqual([tool.name for tool in model.requests[0].tools], [installed_tool.NAME])
        result = model.requests[1].messages[-1]["content"][0]
        self.assertEqual(result["tool_use_id"], "call_1")
        self.assertIn("15.84.8", result["content"])
        self.assertEqual(said["looked"][0]["said"], found)

    def test_both_steps_are_told_to_look(self):
        self.assertIn(installed_tool.NAME, decide.SYSTEM)
        self.assertIn(installed_tool.NAME, work_step.SYSTEM)


if __name__ == "__main__":
    unittest.main()
