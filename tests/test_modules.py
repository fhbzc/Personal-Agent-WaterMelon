"""The modules (common/modules.py): what runs by itself, each of which can be
turned off to spend fewer tokens - its steps not run, its clock not ticking -
and every model call counted under its module."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from support import TemporaryAgent

from personalized_agent.common import modules


class WhichModuleTests(unittest.TestCase):

    def test_each_call_to_its_module(self) -> None:
        # THE AGENT HEARTBEAT, APART FROM THE STATE HEARTBEAT (the user, 2026-11-24: "我记得我本来是state heartbeat和
        # heartbeat分开的" - "可以的"): its steps - the states, the calendar's reminders, the next steps ticked - its own
        # class; the state heartbeat's tasks and projects the core's.
        self.assertEqual(modules.module_of("heartbeat:step_state"), "agent_heartbeat")
        self.assertEqual(modules.module_of("heartbeat:step_people"), "connections")
        self.assertEqual(modules.module_of("heartbeat:step_notify"), "agent_heartbeat")
        self.assertEqual(modules.module_of("heartbeat_trigger"), "agent_heartbeat")
        self.assertEqual(modules.module_of("heartbeat:step_todo"), "agent_heartbeat")
        self.assertEqual(modules.module_of("heartbeat:a_step_not_named"), "agent_heartbeat")
        self.assertEqual(modules.module_name("agent_heartbeat"), "Heartbeat (screen and reminders)")
        for task in ("state_heartbeat", "state_heartbeat_english", "list_grouping", "project_round"):
            self.assertEqual(modules.module_of(task), "core", task)
        self.assertEqual(modules.module_name("core"), "State heartbeat (tasks and projects)")
        # The screen's step and the state heartbeat's tasks never in one class again (the user, 2026-11-24: "我记得我本来是
        # state heartbeat和heartbeat分开的").
        self.assertNotEqual(modules.module_of("heartbeat:step_state"), modules.module_of("state_heartbeat"))
        # The contacts looked up: Contacts'. A recommendation of the Monitor's (the scam judge's second look too): a
        # feature taken out - the Monitor deleted (the user, 2026-11-23), its old calls kept readable.
        self.assertEqual(modules.module_of("connections"), "connections")
        self.assertEqual(modules.module_name("connections"), "Contacts")
        self.assertEqual(modules.module_of("monitor_recommend"), "other")
        self.assertEqual(modules.module_name("other"), "Features taken out")
        # EVERY LESSON LEARNED FROM WHAT THE USER DID (the user, 2026-11-10): Learning's - the work's lessons too,
        # and their patterns.
        for task in ("lessons_work", "lessons_connections", "lessons_notifications",
                     "lessons_general", "lessons_recommendations", "lessons_groups",
                     "notification_lessons", "learning_answers", "lessons_other"):
            self.assertEqual(modules.module_of(task), "learning", task)
        self.assertEqual(modules.module_of("lessons_package"), "manual_lessons", "the user's")
        # The day's plan, retired, its own; what a to-do leaves behind, the agent heartbeat's; back to a
        # project left a while, the Monitor's.
        for task in ("agenda_words", "agenda_triage", "agenda_build", "agenda_review", "agent_check",
                     "own_work_done", "choose work to take on for the user"):
            self.assertEqual(modules.module_of(task), "agenda", task)
        self.assertEqual(modules.module_name("agenda"), "The day's plan (retired)")
        self.assertEqual(modules.module_of("after_todo"), "agent_heartbeat")
        self.assertEqual(modules.module_of("monitor_old_project"), "other")
        self.assertNotIn("heartbeat:step_nature", modules.TASK_MODULE, "the step is gone")
        # Natures grouped beside a round run by themselves - Learning's; a task learned
        # into stages, and natures merged, the user starts.
        self.assertEqual(modules.module_of("experience"), "learning")
        self.assertEqual(modules.module_of("experience_stages"), "experience_manual")
        self.assertEqual(modules.module_of("experience_merge"), "experience_manual")
        # The learning's own steps (learning/): Learning's - and those it had before the
        # learning list went (2026-11-22), their old calls still counted there.
        for task in ("learning_read", "learning_reasons", "learning_terms", "learning_examples"):
            self.assertEqual(modules.TASK_MODULE[task], "learning", task)
        for task in ("learning_folders", "learning_plan", "learning_split", "learning_interests"):
            self.assertNotIn(task, modules.TASK_MODULE, task)
            self.assertEqual(modules.module_of(task), "learning", task)
        self.assertEqual(modules.module_of("heartbeat"), "heartbeat (before modules)")
        # The report and its events: the notification model's; a card's thread: the main chat's.
        for task in ("report_events", "report_order", "approvals_done"):
            self.assertEqual(modules.module_of(task), "notification_model", task)
        self.assertEqual(modules.module_of("event_thread"), "manual_chat")
        # The Monitor's systems, deleted with it (2026-11-23): the older heads-up, co-play, the missed chances, the
        # learning questions, step_monitor - features taken out; the old information queue's judge its own, retired;
        # a briefing the day's plan's; a reminder still so the calendar's.
        for task in ("heads_up_missed", "missed_chances", "co_play", "learning_question", "heartbeat:step_monitor",
                     "monitor_morning", "monitor_evening"):
            self.assertEqual(modules.module_of(task), "other", task)
        self.assertEqual(modules.module_of("information_queue_judge"), "information_queue")
        self.assertEqual(modules.module_name("information_queue"), "When to tell you (retired)")
        # The briefing in a row of its own (2026-11-24: "its own row"); the activity hung on its matters, the heartbeat's.
        self.assertEqual(modules.module_of("brief the user"), "briefing")
        self.assertEqual(modules.module_of("hang activity on its matters"), "agent_heartbeat")
        self.assertEqual(modules.module_of("check a reminder is still so"), "agent_heartbeat")
        for gone in ("monitor", "heads_up", "co_play", "learning_questions"):
            self.assertNotIn(gone, modules.BY_KEY, gone)
            self.assertNotIn(gone, modules.CLASS_BY_KEY, gone)
        # The "lessons at every decision" hook went (2026-11-22): its calendar's and contacts' calls are history.
        for task in ("calendar_lessons_query", "connections_lessons_query"):
            self.assertEqual(modules.module_of(task), "other", task)

    def test_the_classes_follow_the_new_pipeline(self) -> None:
        """THE USER, 2026-11-22 (the redesign's sections 39-40): the classes in the pipeline's order, then what is
        left of the old while its code runs, the user's own runs, and the features taken out."""
        names = [one["name"] for one in modules.CLASSES]
        self.assertEqual(names[:17], ["Heartbeat (screen and reminders)", "State heartbeat (tasks and projects)",
                                      "Project pictures", "Work scheduler", "Work sessions",
                                      "Notification model", "Briefing (retired)", "Judgment system", "Society checker",
                                      "Contacts",
                                      "Main chat", "Instruction", "Learning from your work and feedback", "Question agent", "Play",
                                      "Growth", "Diagnostics"])
        self.assertNotIn("Monitor (retired)", names, "deleted (the user, 2026-11-23): its calls are features taken out")
        self.assertIn("When to tell you (retired)", names)
        self.assertIn("The day's plan (retired)", names)
        self.assertEqual(names[-1], "Features taken out")
        # Every task in a class, every class's tasks somewhere.
        known = {one["key"] for one in modules.CLASSES} | {"heartbeat (before modules)"}
        self.assertEqual({key for key in modules.TASK_MODULE.values()} - known, set())
        # The small batch, the reviewer and the design loop's looks inside the work sessions (the feedback router's
        # call cut - the user, 2026-11-23).
        for task in ("work_small_batch", "work_session_reviewer", "work_session_urgent_reviewer",
                     "work_session", "work_session_urgent"):
            self.assertEqual(modules.module_of(task), "work_sessions", task)
        self.assertNotIn("work_feedback_router", modules.TASK_MODULE)
        # Every module key - a switch's, or one a run is marked with - counted in a class.
        for one in modules.MODULES:
            self.assertIn(one["key"], modules.KEY_CLASS, one["key"])
        self.assertEqual(modules.module_of("work_run", module="work_sessions"), "work_sessions")
        self.assertEqual(modules.module_of("work_run", module="agenda_work"), "agenda")
        # Each class's tiers, from the tiers of its calls.
        self.assertEqual(modules.tiers_of("work_sessions"), ["important", "background"])
        self.assertEqual(modules.tiers_of("project_picture"), ["important"])
        self.assertEqual(modules.tiers_of("question_agent"), ["optional"])
        self.assertIn("foreground", modules.tiers_of("manual_chat"))

    def test_exactly_six_can_be_turned_off(self) -> None:
        """The user, 2026-11-22: "这些都是在setting里可以关闭" - work sessions, the judgment system, the Society checker,
        contacts, the question agent, Play; ALL OTHERS CANNOT."""
        said = modules.described(None, {})
        # And the growth's one call a day, a seventh (2026-12-03: agent/growth.py).
        self.assertEqual([one["key"] for one in said["modules"]],
                         ["work_sessions", "judgment", "society_checker", "connections", "question_agent",
                          "play_world", "growth"])
        self.assertEqual([one["name"] for one in said["modules"]],
                         ["Work sessions", "Judgment system", "Society checker", "Contacts", "Question agent", "Play",
                          "Growth"])
        for one in said["modules"]:
            self.assertTrue(one["what"] and one["off"] and one["setting"], one["key"])
        self.assertEqual([one["name"] for one in said["always_on"]],
                         ["Heartbeat (screen and reminders)", "State heartbeat (tasks and projects)",
                          "Project pictures", "Work scheduler", "Notification model", "Main chat", "Instruction",
                          "Learning from your work and feedback"],
                         "the briefing no longer begun; the Instruction tab its own class (2026-12-03)")
        for one in said["always_on"]:
            self.assertNotIn("setting", one, "no switch")
            self.assertTrue(one["what"], one["key"])
        # The old switches kept as settings, not shown: the day's plan, the plan's work, the information queue, the
        # lessons - and learning's own, read as on.
        hidden = {one["key"]: one for one in said["hidden"]}
        for key in ("agenda", "agenda_work", "information_queue", "learning", "experience", "tasks", "calendar"):
            self.assertIn(key, hidden, key)
            self.assertTrue(hidden[key]["why"], key)
        self.assertTrue(hidden["experience"]["read_as_on"], "learning loses its old switch")
        self.assertTrue(hidden["tasks"]["read_as_on"], "the state heartbeat cannot be turned off")
        self.assertFalse(hidden["calendar"]["read_as_on"], "kept as it was set")

    def test_learning_and_the_state_heartbeat_always_on(self) -> None:
        class Config(dict):
            def get(self, key, default=None):
                return super().get(key, default)
        off = Config(module_experience_enabled=False, module_tasks_enabled=False, module_calendar_enabled=False,
                     module_learning_enabled=False)
        self.assertTrue(modules.enabled(off, "experience"), "learning's old switch read as on")
        self.assertTrue(modules.own_switch(off, "experience"))
        self.assertTrue(modules.enabled(off, "tasks"), "the state heartbeat's")
        self.assertFalse(modules.enabled(off, "calendar"), "kept as it was set")
        self.assertFalse(modules.enabled(off, "learning"), "the lessons' hidden switch kept as it was set")
        self.assertTrue(modules.class_on(off, "learning"), "the class is always on")
        self.assertTrue(modules.class_on(off, "core"))
        self.assertFalse(modules.class_on(off, "other"), "what was taken out asks nothing")
        self.assertFalse(modules.class_on(Config(), "agenda"), "the day's plan no longer runs by itself")
        self.assertFalse(modules.class_on(Config(module_play_world_enabled=False), "play_world"))

    def test_the_plans_own_work_is_counted_as_its_own(self) -> None:
        """The user, 2026-11-10: the work the plan starts by itself is not "Started by you"."""
        self.assertEqual(modules.module_of("work_run"), "manual_work")
        # The plan's own work, counted in the day's plan (retired) now.
        self.assertEqual(modules.module_of("work_run", module="agenda_work"), "agenda")
        self.assertEqual(modules.module_of("work_draft", by_user=True, module="agenda_work"),
                         "agenda")
        self.assertEqual(modules.module_of("work_run", module="no such module"), "manual_work")
        # And the work stage's sessions (agent/work_stage/, 2026-11-22): Work sessions'.
        # What the agent carries on apart (source "agenda", app._work_apart) is Work sessions' since 2026-11-24 ("可以的");
        # what the day's plan started before keeps its "agenda_work", above.
        self.assertEqual(modules.STARTED_BY_SOURCE, {"agenda": "work_sessions", "work_session": "work_sessions"})

    def test_a_part_of_a_module_is_off_with_it(self) -> None:
        """The user, 2026-11-10: "大功能关了子功能也关，但是允许子功能关大功能不关"."""
        class Config(dict):
            def get(self, key, default=None):
                return super().get(key, default)
        on = Config()
        self.assertTrue(modules.enabled(on, "agenda_work"))
        alone = Config(module_agenda_work_enabled=False)
        self.assertTrue(modules.enabled(alone, "agenda"), "the part off, the plan on")
        self.assertFalse(modules.enabled(alone, "agenda_work"))
        whole = Config(module_agenda_enabled=False)
        self.assertFalse(modules.enabled(whole, "agenda_work"), "off with the plan")
        self.assertTrue(modules.own_switch(whole, "agenda_work"), "its own switch kept")
        # Not shown any more (the day's plan no longer runs by itself): kept as a setting.
        said = {one["key"]: one for one in modules.described(whole, {})["hidden"]}
        self.assertIn("agenda_work", said)
        self.assertNotIn("agenda_work", [one["key"] for one in modules.described(whole, {})["modules"]])

    def test_nothing_spends_unseen_under_other(self) -> None:
        # The data heartbeat and knowledge library, removed from the
        # application: Other - their calls stay in the chart's month.
        for task in ("data_heartbeat", "library_compaction", "library_relabel"):
            self.assertEqual(modules.module_of(task), "other", task)
        self.assertEqual(modules.module_name("other"), "Features taken out")
        # And the Newspaper, its reading log and the recommendations made ready ahead (2026-11-22).
        for task in ("newspaper", "reading", "recommendation_prepare", "recommendation_judge"):
            self.assertEqual(modules.module_of(task), "other", task)
        self.assertNotIn("recommend", modules.BY_KEY)
        self.assertNotIn("recommendation", modules.BY_KEY)
        # A task in no module, by its own name - even run by the user.
        self.assertEqual(modules.module_of("brand_new_step"), "task:brand_new_step")
        self.assertEqual(modules.module_of("brand_new_step", by_user=True),
                         "task:brand_new_step")
        self.assertEqual(modules.module_name("task:brand_new_step"),
                         "Not in a module: brand_new_step")
        self.assertEqual(modules.module_of(""), "other")

    def test_what_the_user_started_each_kind_apart(self) -> None:
        for task, key in (("work_run", "manual_work"), ("agent_instruction", "manual_chat"),
                          ("chat_followup", "manual_chat"), ("scheduled_task", "manual_scheduled"),
                          ("task_completion", "manual_scheduled"),
                          ("lessons_package", "manual_lessons"), ("diagnostic", "manual_other")):
            self.assertEqual(modules.module_of(task), key, task)
            self.assertTrue(modules.is_manual(key))
        self.assertEqual(modules.module_name("manual_chat"), "Main chat")
        self.assertEqual(modules.module_name("manual_other"), "Diagnostics")
        self.assertEqual(modules.module_name("manual_work"), "Started by you: Work runs")

    def test_a_function_run_with_a_button_is_apart(self) -> None:
        self.assertEqual(modules.module_of("connections", by_user=True), "connections:by_you")
        self.assertTrue(modules.is_manual("connections:by_you"))
        self.assertEqual(modules.module_name("connections:by_you"),
                         "Contacts (started by you)")
        # What the user starts anyway is not "by you" twice.
        self.assertEqual(modules.module_of("work_run", by_user=True), "manual_work")

    def test_each_says_what_turning_it_off_means(self) -> None:
        for one in modules.MODULES:
            self.assertTrue(one["what"] and one["off"], one["key"])
        # The contacts are Connections', from the screen (the Newspaper taken out, 2026-11-22); nothing looked up on
        # the web since 2026-11-25, and its words say so (the user, 2026-12-03).
        self.assertIn("on your screen", modules.BY_KEY["connections"]["what"])
        self.assertIn("No one is looked up on the web", modules.BY_KEY["connections"]["what"])
        self.assertNotIn("web", modules.BY_KEY["connections"]["off"])
        self.assertNotIn("Newspaper", " ".join(one["what"] + one["off"] for one in modules.MODULES))


class TurnedOffTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app

    def tearDown(self) -> None:
        self.agent.cleanup()

    def _off(self, key):
        self.app.config.set(modules.BY_KEY[key]["setting"], False)

    def test_a_heartbeat_step_of_a_module_off_is_not_run(self) -> None:
        from personalized_agent.heartbeat.core.heartbeat import _step_on
        for step in ("step_state", "step_people", "step_notify"):
            self.assertTrue(_step_on(self.app.config, step))
        self._off("calendar")
        self._off("connections")
        self._off("tasks")
        self.assertTrue(_step_on(self.app.config, "step_state"), "the core is always on")
        self.assertFalse(_step_on(self.app.config, "step_notify"))
        self.assertFalse(_step_on(self.app.config, "step_people"))
        # And calendar management's triggers - the meeting invitation and the time agreed, plain rules (the Monitor
        # deleted, 2026-11-23): none run with Calendar off.
        self.assertFalse(self.app.triggers.enabled())

    def test_each_heartbeat_step_is_counted_under_its_own_function(self) -> None:
        """Every step's calls carry the step's own tag - one tag for all four
        put every call under the core, and the functions near nothing."""
        self.app.heartbeat.run_once(trigger="manual_debug")
        tags = {row["task"] for row in self.app.db.query(
            "SELECT DISTINCT task FROM model_calls WHERE task LIKE 'heartbeat:%'")}
        self.assertTrue(tags, "the round asked a model")
        self.assertGreater(len(tags), 1, f"one tag for every step: {tags}")
        self.assertTrue({"heartbeat:step_notify", "heartbeat:step_people"} & tags, tags)
        self.assertEqual({modules.module_of(tag) for tag in tags} - {"agent_heartbeat", "core", "calendar",
                                                                     "connections", "tasks"},
                         set())
        # The round's steps are the agent heartbeat's, apart from the state heartbeat (the user, 2026-11-24).
        self.assertEqual(modules.module_of("heartbeat:step_notify"), "agent_heartbeat")

    def test_the_one_kind_of_lesson_learned_by_its_module(self) -> None:
        engine = self.app.lessons
        engine.record("notifications", "calact_1", "The user deleted this event.",
                      action="delete")
        engine.record("connections", "cact_1", "The user deleted Ana.", action="delete")
        engine.record("work", "stage_1", "A made-up stage of the user's work.", action="stage")
        # ONLY THE WORK IS LEARNED (the user, 2026-11-22); the others are kept, not learned, whatever is on - and
        # learning cannot be turned off now: Work learning's old switch, off, is read as on.
        self.assertEqual(engine.due(), ["work"])
        self._off("experience")
        self.assertEqual(engine.due(), ["work"])
        # The lessons' own hidden switch is kept as it was set.
        self.app.config.set("module_learning_enabled", False)
        self.assertEqual(engine.due(), [])

    def test_connections_off_no_round_by_itself(self) -> None:
        tz = datetime.now().astimezone().tzinfo
        at_nine = datetime.now(tz).replace(hour=9, minute=0)
        # A time set: the contacts looked up by themselves.
        self.app.config.set("connections_times", "08:00")
        self.assertTrue(self.app.connections_clock.due(at_nine))
        self._off("connections")
        self.assertFalse(self.app.connections_clock.due(at_nine))

    def test_the_page_says_each_and_what_it_spent(self) -> None:
        from personalized_agent.api.routes import build_routes
        now = datetime.now(timezone.utc).isoformat()
        for task, tokens in (("heartbeat:step_notify", 1000), ("heartbeat_trigger", 500),
                             ("state_heartbeat", 300), ("work_run", 7000),
                             ("heartbeat", 100), ("experience_stages", 2000)):
            self.app.db.execute(
                "INSERT INTO model_calls (id, created_at, provider, model, task, input_tokens, "
                "output_tokens, total_tokens, latency_ms, ok, estimated_cost) VALUES "
                "(?, ?, 'p', 'm', ?, ?, 0, ?, 1, 1, 0.01)",
                (f"call_{task}", now, task, tokens, tokens))
        self._off("connections")

        class _Req:
            def int_param(self, key, default):
                return default

        said = build_routes(self.app)[("GET", "/api/modules")](_Req())
        self.assertEqual(said["hours"], 72)
        always = {one["key"]: one for one in said["always_on"]}
        # The calendar's step and its trigger - the agent heartbeat's; the state heartbeat apart (the user, 2026-11-24:
        # "我记得我本来是state heartbeat和heartbeat分开的").
        self.assertEqual(always["agent_heartbeat"]["spent"]["total_tokens"], 1500)
        self.assertEqual(always["core"]["spent"]["total_tokens"], 300)
        # Each one's share of the cost: of what every function spent by itself
        # (0.02 and 0.01 of 0.04), and of everything, the user's own work too (of 0.06).
        self.assertEqual(always["agent_heartbeat"]["spent"]["of_automatic"], 50.0)
        self.assertEqual(always["agent_heartbeat"]["spent"]["of_all"], 33.3)
        self.assertEqual(always["core"]["spent"]["of_automatic"], 25.0)
        self.assertEqual(always["core"]["spent"]["of_all"], 16.7)
        # What the user started: a work run and a task learned into stages,
        # together - neither a function's share.
        self.assertEqual(said["manual"]["of_all"], 33.4)
        self.assertEqual(said["manual"]["total_tokens"], 9000)
        # The heartbeat from before its steps were counted apart, shown too.
        self.assertEqual([(one["key"], one["name"], one["of_automatic"]) for one in said["unassigned"]],
                         [("heartbeat (before modules)", "Agent heartbeat (before modules)", 25.0)])
        self.assertEqual(said["manual"]["of_automatic"], 0.0)
        by_key = {one["key"]: one for one in said["modules"]}
        self.assertFalse(by_key["connections"]["enabled"])
        self.assertTrue(by_key["judgment"]["enabled"])
        self.assertEqual(said["core"]["name"], "State heartbeat (tasks and projects)")


class ByTheUserTests(unittest.TestCase):
    """A function's run started with a button: its calls the user's - in the
    log, and not in the function's own share."""

    def setUp(self) -> None:
        from personalized_agent.common.observability import started
        self.started = started
        started.clear()
        self.agent = TemporaryAgent()
        self.app = self.agent.app

    def tearDown(self) -> None:
        self.started.clear()
        self.agent.cleanup()

    def test_a_window_while_the_run_goes(self) -> None:
        going = [True]
        self.started.STARTING, before = 0.0, self.started.STARTING
        try:
            self.started.while_running(("connections", "reading"), lambda: going[0])
            self.assertTrue(self.started.by_user("connections"))
            self.assertTrue(self.started.by_user("reading"))
            self.assertFalse(self.started.by_user("state_heartbeat"))
            going[0] = False
            self.assertFalse(self.started.by_user("connections"), "closed with the run")
            with self.started.now(("heartbeat:",)):
                self.assertTrue(self.started.by_user("heartbeat:step_notify"))
            self.assertFalse(self.started.by_user("heartbeat:step_notify"))
        finally:
            self.started.STARTING = before

    def test_made_for_a_module_by_its_process_its_thread_or_its_run(self) -> None:
        from types import SimpleNamespace
        asked = SimpleNamespace(metadata={"run": "run_1"})
        self.assertEqual(self.started.module_for(asked), "")
        self.started.mark("run", "run_1", "agenda_work")
        self.assertEqual(self.started.module_for(asked), "agenda_work", "by its run")
        self.assertEqual(self.started.module_for(SimpleNamespace(metadata={})), "")
        with self.started.on_behalf("agenda_work"):
            self.assertEqual(self.started.module_for(SimpleNamespace(metadata=None)),
                             "agenda_work", "by its thread")
        self.assertEqual(self.started.module_for(SimpleNamespace(metadata=None)), "")
        self.started.for_this_process("agenda_work")
        self.assertEqual(self.started.module_for(SimpleNamespace(metadata=None)), "agenda_work",
                         "by its process")

    def test_a_call_made_for_the_plan_is_counted_under_it(self) -> None:
        from personalized_agent.models.base import ModelRequest
        with self.started.on_behalf("agenda_work"):
            try:
                self.app.models.invoke(ModelRequest(messages=[{"role": "user", "content": "hi"}],
                                                    task="work_run"), role="primary")
            except Exception:
                self.skipTest("no model to call here")
        row = self.app.db.query_one("SELECT module FROM model_calls WHERE task = 'work_run'")
        self.assertEqual(row["module"], "agenda_work")
        spent = modules.shares(self.app.db, 72)
        self.assertIn("agenda", spent, "the day's plan's (retired) class")
        self.assertNotIn("manual_work", spent, "not Started by you")

    def test_the_call_records_it_and_the_share_leaves_it_out(self) -> None:
        from personalized_agent.models.base import ModelRequest
        with self.started.now(("connections",)):
            try:
                self.app.models.invoke(ModelRequest(messages=[{"role": "user",
                                                               "content": "hi"}],
                                                    task="connections"), role="primary")
            except Exception:
                self.skipTest("no model to call here")
        row = self.app.db.query_one("SELECT by_user FROM model_calls WHERE task = 'connections'")
        self.assertEqual(int(row["by_user"]), 1)
        spent = modules.shares(self.app.db, 72)
        self.assertIn("connections:by_you", spent)
        self.assertEqual(spent["connections:by_you"]["of_automatic"], 0.0)
        said = modules.described(self.app.config, spent)
        self.assertIn("Contacts (started by you)",
                      [one["name"] for one in said["manual_parts"]])


class TheUsagePanelPerClassTests(unittest.TestCase):
    """THE USAGE PANEL PER CLASS (the user, 2026-11-22, the redesign's section 39: "the usage panel shows calls / input
    / cache read / output / cost / tier per class" - "work sessions ALSO per project"; Play by cause). Made up."""

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.app = self.agent.app

    def tearDown(self) -> None:
        self.agent.cleanup()

    def _call(self, task, *, module="", run="", project="", by_user=0, fresh=100, cached=0, written=0, out=10,
              cost=0.01):
        self.app.db.execute(
            "INSERT INTO model_calls (id, created_at, provider, model, task, input_tokens, output_tokens, "
            "total_tokens, latency_ms, ok, estimated_cost, cached_input_tokens, cache_written_tokens, by_user, "
            "module, run, project) VALUES (?, ?, 'p', 'm', ?, ?, ?, ?, 1, 1, ?, ?, ?, ?, ?, ?, ?)",
            (f"call_{len(self.app.db.query('SELECT id FROM model_calls'))}", datetime.now(timezone.utc).isoformat(),
             task, fresh, out, fresh + out, cost, cached, written, by_user, module, run, project))

    def _made_up(self):
        self._call("state_heartbeat", fresh=50, cached=2000, written=100, out=300, cost=0.04)
        self._call("heartbeat:step_notify", fresh=20, cached=1000, out=50, cost=0.02)
        self._call("work_session", module="work_sessions", run="run_a", fresh=100, cached=8000, out=400, cost=0.3)
        self._call("work_session_urgent", module="work_sessions", run="run_b", fresh=10, cached=900, out=40,
                   cost=0.2)
        # A run's final check, made for the session (its module): with its project.
        self._call("work_quality_check", module="work_sessions", run="run_a", fresh=5, cached=100, out=5,
                   cost=0.01)
        self._call("work_small_batch", fresh=30, out=30, cost=0.05)
        # A call with its project and no run (the feedback router's was, till it was cut - 2026-11-23).
        self._call("work_session_reviewer", project="p2", fresh=40, out=20, cost=0.02)
        self._call("work_session", module="work_sessions", run="run_gone", fresh=1, out=1, cost=0.001)
        self._call("play_world_room:grown", fresh=10, out=10, cost=0.03)
        self._call("play_world_room:grown", fresh=10, out=10, cost=0.03)
        self._call("play_world_room:new", fresh=10, out=10, cost=0.02)
        self._call("play_world_conceive", fresh=10, out=10, cost=0.01)
        self._call("connections", by_user=1, fresh=10, out=10, cost=0.01)
        self._call("information_queue_judge", fresh=10, out=10, cost=0.01)

    def test_each_class_its_figures_its_cache_reads_and_its_tiers(self) -> None:
        self._made_up()
        said = modules.by_class(self.app.db, 24, config=self.app.config,
                                runs={"run_a": "p1", "run_b": "p1"}, titles={"p1": "Harbour survey",
                                                                             "p2": "Orchard soil"})
        by = {one["key"]: one for one in said["classes"]}
        keys = [one["key"] for one in said["classes"]]
        # The new pipeline's classes always, in its order; an old one only when it spent.
        self.assertEqual(keys[:15], ["agent_heartbeat", "core", "project_picture", "work_scheduler", "work_sessions",
                                     "notification_model", "judgment", "society_checker", "connections",
                                     "manual_chat", "instruction", "learning", "question_agent", "play_world",
                                     "growth"])
        self.assertEqual(keys[15:], ["information_queue"], "an old one shown because it spent; the diagnostics did not "
                                                           "nor the briefing, retired (2026-12-03)")
        self.assertNotIn("agenda", keys, "spent nothing: not shown")
        self.assertNotIn("other", keys)
        # The agent heartbeat's step and the state heartbeat, each in its own class (the user, 2026-11-24: "我记得我本来是
        # state heartbeat和heartbeat分开的").
        beat = by["agent_heartbeat"]
        self.assertEqual((beat["name"], beat["calls"], beat["cached_tokens"], beat["output_tokens"]),
                         ("Heartbeat (screen and reminders)", 1, 1000, 50))
        self.assertEqual(beat["input_tokens"], 20 + 1000)
        self.assertAlmostEqual(beat["estimated_cost"], 0.02)
        self.assertEqual(beat["tiers"], ["important"])
        core = by["core"]
        self.assertEqual((core["name"], core["calls"], core["cached_tokens"], core["output_tokens"]),
                         ("State heartbeat (tasks and projects)", 1, 2000, 300))
        self.assertEqual(core["input_tokens"], 50 + 2000 + 100, "all it read, its cache reads among it")
        self.assertAlmostEqual(core["estimated_cost"], 0.04)
        self.assertEqual(core["tiers"], ["important"])
        self.assertEqual(by["project_picture"]["calls"], 0, "shown with nothing spent")
        self.assertEqual(by["project_picture"]["tiers"], ["important"], "its tiers from its calls' kinds")
        # Work sessions, per project: the runs the work stage kept for each; a call by its project; the small
        # batch together; a run no longer known apart.
        work = by["work_sessions"]
        self.assertEqual(work["calls"], 6)
        self.assertEqual(work["tiers"], ["important", "background"])
        self.assertEqual(work["switch"], "module_work_sessions_enabled")
        parts = [(one["name"], one["calls"], one["cached_tokens"]) for one in work["parts"]]
        self.assertEqual(parts, [("Harbour survey", 3, 9000), ("Orchard soil", 1, 0),
                                 ("The small items, together", 1, 0), ("Not known to be one project's", 1, 0)])
        # Play by cause.
        play = {one["name"]: one["calls"] for one in by["play_world"]["parts"]}
        self.assertEqual(play, {"room (grown)": 2, "room (new)": 1, "conceive": 1})
        # What the user ran with a button, in its class.
        self.assertEqual(by["connections"]["calls"], 1)
        self.assertEqual(by["connections"]["name"], "Contacts")
        self.assertEqual(by["information_queue"]["name"], "When to tell you (retired)")
        self.assertEqual(said["total"]["calls"], 14)
        self.assertEqual(said["total"]["cached_tokens"], 2000 + 1000 + 8000 + 900 + 100)

    def test_a_class_switched_off_says_so(self) -> None:
        self.app.config.set("module_play_world_enabled", False)
        said = {one["key"]: one for one in modules.by_class(self.app.db, 24, config=self.app.config)["classes"]}
        self.assertFalse(said["play_world"]["on"])
        self.assertTrue(said["work_sessions"]["on"])
        self.assertTrue(said["learning"]["on"], "always on")

    def test_the_route_per_project_by_the_work_stages_sessions(self) -> None:
        from unittest import mock
        from personalized_agent.api.routes import build_routes
        self._made_up()

        class _Req:
            def int_param(self, key, default):
                return 24

        kept = [{"project": "p1", "title": "Harbour survey", "run": "run_b", "runs": ["run_a", "run_b"]}]
        with mock.patch.object(self.app.work_stage.sessions, "all", return_value=kept):
            said = build_routes(self.app)[("GET", "/api/usage/classes")](_Req())
        self.assertEqual(said["hours"], 24)
        work = next(one for one in said["classes"] if one["key"] == "work_sessions")
        self.assertEqual(work["parts"][0]["name"], "Harbour survey")
        self.assertEqual(work["parts"][0]["calls"], 3)

    def test_a_call_keeps_the_run_and_the_project_it_was_made_in(self) -> None:
        from personalized_agent.models.base import ModelRequest
        try:
            self.app.models.invoke(ModelRequest(messages=[{"role": "user", "content": "hi"}], task="work_session",
                                                metadata={"run": "run_9", "project": "p9"}), role="primary")
        except Exception:
            self.skipTest("no model to call here")
        row = self.app.db.query_one("SELECT run, project FROM model_calls WHERE task = 'work_session'")
        self.assertEqual((row["run"], row["project"]), ("run_9", "p9"))


class TheChartByModuleTests(unittest.TestCase):
    """The Overview's token chart, by module: each module its own line, and
    still after the page refreshes - the refresh used to set the colours
    back to the kinds of work, and every module was drawn as "Other"."""

    def setUp(self) -> None:
        from test_panels import _javascript_engine
        self.kind, self.engine = _javascript_engine()
        if self.kind != "chrome":
            self.skipTest("no browser available to render the page")

    def test_modules_stay_modules_after_a_refresh(self) -> None:
        from test_connections_panel import _render
        today = datetime.now().date().isoformat()
        by_task = {f"task_{n}": {} for n in range(9)}
        rows = [{"day": today, "task": task, "module": module, "calls": 1,
                 "input_tokens": 10, "output_tokens": 10, "total_tokens": tokens,
                 "estimated_cost": 0.01}
                for task, module, tokens in (("work_run", "manual", 900),
                                             ("state_heartbeat", "core", 300),
                                             ("connections", "connections", 200),
                                             ("monitor_morning", "monitor", 100))]
        stub = {"/api/debugger": {"model_metrics": {"by_task": by_task,
                                                    "tokens_over_time": []}},
                "/api/debugger/tokens_by_day": {"days": [today], "rows": rows},
                # The Overview's own routes since 0.2.8.
                "/api/tokens": {"by_task": by_task, "tokens_over_time": []},
                "/api/tokens/by_day": {"days": [today], "rows": rows},
                "/api/modules": modules.described(None, {})}
        # BY MODULE ALONE (the user, 2026-11-02): no choice of grouping left.
        # In Settings > Functions since the Overview went (v4-light, 2026-11-25): opened, as the user does.
        steps = ("out.choice=Boolean(document.querySelector('#dbg-tokens-group'));"
                 "document.querySelector('#tabs button[data-tab=\"settings\"]').click();settingsView('modules');"
                 "await wait(300);await loadTokenUsage();await wait(300);"
                 "out.legend=text(document.querySelector('#dbg-tokens-legend'));")
        result = _render(self.engine, stub, steps)
        self.assertEqual(result["err"], "")
        self.assertFalse(result["out"]["choice"], "no 'kind of work' to choose")
        legend = result["out"]["legend"]
        # BY CLASS (the user, 2026-11-22, the redesign's section 39).
        for name in ("Started by you", "State heartbeat", "Contacts", "Monitor (retired)"):
            self.assertIn(name, legend)
        self.assertNotIn("Other", legend)


if __name__ == "__main__":
    unittest.main()
