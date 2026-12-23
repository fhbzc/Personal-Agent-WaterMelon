"""THE CALENDAR ON THE SIDE PANEL'S RAIL (the user, 2026-11-24: "这排按钮加一个calender 按钮，显示agent现在manage的calender
(只有calender 页，不要是overview panel里那个calender, 单独一个页面，快速打开关闭的那种)").

- GET /api/calendar/agenda: the events calendar_read sees, by local day - today and the next 14 days, the past 7 apart
  as "earlier" - each with its state, how a closed one was closed, why, who added it and its project;
- with "from" and "to", the six weeks of a month's grid, the past days too;
- the rail's Calendar tab, opened as the other drawers open (out to the panel's left - the user, 2026-11-24: "弹在sidebar
  左边"), read again each time it opens;
- A CALENDAR AS THE CALENDAR PANEL'S (the user, 2026-11-24: "这个弹出来的calender要和calender panel里一样用日历"): the
  month's grid - today marked, each event a chip on its day, a closed one struck through - and the day pressed listed
  under it, an open event and a closed one (struck through, how it was closed, "Open again" in its details);
- its words in the Chinese table.
All people and places here are made up.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import unittest
from datetime import datetime, timedelta, timezone

import support  # noqa: F401
from support import TemporaryAgent
from personalized_agent.common.events.models import ScheduledTask
from personalized_agent.common.reason import BY_USER

ROOT = support.ROOT / "personalized_agent"
WEB = ROOT / "api" / "web"


def _day(moment: datetime) -> str:
    return moment.astimezone().date().isoformat()


# The page's linkify as these parts need it: a web address made a link (the whole one is notes.js's own).
LINKIFY = 'const linkify = (s) => s.replace(/https?:[/][/][^ <]+/g, (u) => `<a href="${u}">${u}</a>`);'


class TheAgendaRouteTests(unittest.TestCase):

    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.app = self.agent.app
        self.now = datetime.now(timezone.utc).replace(microsecond=0)
        scheduler = self.app.scheduler
        self.open = scheduler.create_task(ScheduledTask(
            title="Ferry office call", scheduled_at=self.now + timedelta(days=1), task_payload={"notify_user": True},
            description="Ask about the winter timetable", created_by="agent", reason="Agreed in the chat on Monday",
            metadata={"details": {"place": "Pier 3 office", "people": "Tess Marlow"},
                      "project_title": "Harbour survey", "added_by": "the chat"}))
        self.closed = scheduler.create_task(ScheduledTask(
            title="Buoy check", scheduled_at=self.now + timedelta(days=3), task_payload={"notify_user": True}))
        scheduler.close(self.closed.id, how="cancelled", why="the boat is in repair", by="the agent")
        self.mine = scheduler.create_task(ScheduledTask(
            title="Dentist", scheduled_at=self.now + timedelta(days=5), task_payload={"notify_user": True},
            created_by=BY_USER, reason="added by user"))
        self.past = scheduler.create_task(ScheduledTask(
            title="Tide table sent", scheduled_at=self.now + timedelta(hours=1), task_payload={"notify_user": True}))
        scheduler.store.update(self.past.id, scheduled_at=self.now - timedelta(days=3), status="completed")
        self.far = scheduler.create_task(ScheduledTask(
            title="Far away", scheduled_at=self.now + timedelta(days=20), task_payload={"notify_user": True}))

    def agenda(self):
        from personalized_agent.api.routes import build_routes
        return build_routes(self.app)[("GET", "/api/calendar/agenda")](None)

    def test_by_day_with_states_today_first_and_earlier_apart(self) -> None:
        said = self.agenda()
        today = _day(self.now)
        self.assertEqual(said["today"], today)
        self.assertEqual(said["days"][0]["day"], today, "today first, even with nothing on it")
        days = [one["day"] for one in said["days"]]
        self.assertEqual(days, sorted(days))
        ids = {event["id"]: (group["day"], event) for group in said["days"] for event in group["events"]}
        self.assertNotIn(self.far.id, ids, "only the next 14 days")
        self.assertEqual(ids[self.open.id][0], _day(self.open.scheduled_at))
        self.assertEqual(ids[self.closed.id][0], _day(self.closed.scheduled_at))
        event = ids[self.open.id][1]
        self.assertEqual((event["title"], event["state"], event["status"], event["where"], event["people"]),
                         ("Ferry office call", "open", "pending", "Pier 3 office", "Tess Marlow"))
        self.assertEqual(event["time"], self.open.scheduled_at.astimezone().strftime("%H:%M"))
        self.assertEqual((event["project"], event["by"], event["by_words"]), ("Harbour survey", "agent", "the chat"))
        self.assertEqual(event["why"], "Agreed in the chat on Monday")
        self.assertEqual(event["description"], "Ask about the winter timetable")
        self.assertFalse(event["past"])
        closed = ids[self.closed.id][1]
        self.assertEqual(closed["state"], "closed")
        self.assertEqual((closed["closed"]["how"], closed["closed"]["why"], closed["closed"]["by"]),
                         ("cancelled", "the boat is in repair", "the agent"))
        self.assertRegex(closed["closed"]["at"], r"^\d{4}-\d\d-\d\d \d\d:\d\d$", "on this computer's clock")
        mine = ids[self.mine.id][1]
        self.assertEqual((mine["by"], mine["why"]), ("user", ""), "the user's own: no \"added by user\" as a why")
        earlier = {event["id"]: event for group in said["earlier"] for event in group["events"]}
        self.assertEqual(list(earlier), [self.past.id], "the past week, apart")
        self.assertEqual(earlier[self.past.id]["status"], "completed")
        self.assertTrue(earlier[self.past.id]["past"])
        self.assertTrue(all(group["day"] < today for group in said["earlier"]))
        self.assertEqual(said["count"], 4)

    def test_a_closed_one_opened_again_is_open_on_it(self) -> None:
        from personalized_agent.api.routes import build_routes

        class _Ask:
            body = {"id": self.closed.id, "action": "reopen"}

            def get(self, key, default=None):
                return self.body.get(key, default)

            def require(self, key):
                return self.body[key]

        build_routes(self.app)[("POST", "/api/tasks/action")](_Ask())
        event = next(event for group in self.agenda()["days"] for event in group["events"]
                     if event["id"] == self.closed.id)
        self.assertEqual((event["state"], event.get("closed")), ("open", None))

    def test_what_its_edit_starts_from(self) -> None:
        """The user, 2026-12-03: "侧边栏的日历也要能edit" - its whole message, its repeat and the runs made."""
        from personalized_agent.common.events.models import ScheduledTask as Task
        weekly = self.app.scheduler.create_task(Task(
            title="Net mending", scheduled_at=self.now + timedelta(days=2), task_payload={"notify_user": True,
            "message": "Mend the nets on the jetty"}, recurrence={"every_seconds": 604800, "count": 4}))
        events = {event["id"]: event for group in self.agenda()["days"] for event in group["events"]}
        first = events[f"{weekly.id}#0"]                    # each of its times its own (test_calendar_series_scopes)
        self.assertEqual(first["message"], "Mend the nets on the jetty")
        self.assertEqual(first["recurrence"].get("every_seconds"), 604800)
        self.assertEqual(first["runs"], 0)
        self.assertEqual(events[self.open.id]["recurrence"], {}, "a one-off: no repeat")
        json.dumps(events, default=None)

    def test_a_months_grid_asked_by_from_and_to(self) -> None:
        """The six weeks of the drawer's grid (the user, 2026-11-24: "要和calender panel里一样用日历"): every day of them,
        the past too, none apart."""
        from personalized_agent.api.routes import ApiError, build_routes

        class _Ask:
            def __init__(self, body):
                self.body = body

            def get(self, key, default=None):
                return self.body.get(key, default)

        agenda = build_routes(self.app)[("GET", "/api/calendar/agenda")]
        first = (self.now - timedelta(days=10)).astimezone().date()
        last = (self.now + timedelta(days=25)).astimezone().date()
        said = agenda(_Ask({"from": first.isoformat(), "to": last.isoformat()}))
        self.assertEqual((said["from"], said["to"], said["earlier"]), (first.isoformat(), last.isoformat(), []))
        ids = {event["id"]: group["day"] for group in said["days"] for event in group["events"]}
        for task in (self.past, self.open, self.closed, self.mine, self.far):
            self.assertEqual(ids.get(task.id), _day(task.scheduled_at if task is not self.past
                                                    else self.now - timedelta(days=3)))
        self.assertEqual(said["count"], 5)
        days = [group["day"] for group in said["days"]]
        self.assertEqual(days, sorted(days))
        for bad in ({"from": "2026-11-01", "to": "2027-03-01"}, {"from": "2026-11-09", "to": "2026-11-01"},
                    {"from": "soon", "to": "2026-11-01"}):
            with self.assertRaises(ApiError):
                agenda(_Ask(bad))


class TheRailTabTests(unittest.TestCase):

    def setUp(self) -> None:
        self.notes = (WEB / "notes.js").read_text(encoding="utf-8")

    def test_a_tab_of_its_own_in_the_small_panel_read_as_it_opens(self) -> None:
        notes = self.notes
        self.assertIn('ongoing: "Work", calendar: "Calendar",', notes)
        self.assertIn('const SIDE_POP_DRAWERS = new Set(["handed", "actions", "ongoing", "calendar", "task"]);',
                      notes)
        # A clock's face since 2026-12-22 ("这个logo (日历)的换一个，看起来和work还有panel太像了").
        self.assertIn("    calendar: '<circle", notes, "its own icon")
        drawer = notes[notes.index("async function sideDrawer(which)"):notes.index("/* -- WHAT WAITS FOR THE USER'S CLICK")]
        self.assertIn('if (which === "calendar") sideCalendarBox();', drawer, "its box made before it is picked")
        self.assertIn('if (which === "calendar") sideCalendarList();', drawer)
        # Out to the panel's left (the user, 2026-11-24: "弹在sidebar左边"), the small panel where it cannot.
        self.assertIn("if (SIDE_POP_DRAWERS.has(which)) { if (await sideOpenAside()) return; }", drawer)
        # In the drawer's own window, the calendar read there (the user, 2026-11-24: "能不能有不闪的方法").
        self.assertIn('if (which === "calendar") sideCalendarList();',
                      notes[notes.index("function sideDrawerPageOpen("):notes.index("function sideDrawerPageShut(")])
        # The grid's six weeks read (the user, 2026-11-24: "要和calender panel里一样用日历").
        self.assertIn("api.get(`/api/calendar/agenda?from=${grid[0]}&to=${grid[grid.length - 1]}`)", notes)
        self.assertIn('{ id: reopen.dataset.calReopen, action: "reopen" }', notes)
        self.assertIn('line.addEventListener("notes", () => { loadNotes(); sideCalendarAgain(); });', notes)
        css = (WEB / "styles.css").read_text(encoding="utf-8")
        self.assertIn(".side-cal-event.closed .side-cal-title { text-decoration: line-through;", css)
        self.assertIn(".cal-chip.status-closed .cal-chip-title,", css, "a closed chip struck through, as the main window's")
        self.assertIn("body.side-playing .side-rail { display: none; }", css, "hidden during Play with the rest")
        page = (WEB / "notes.html").read_text(encoding="utf-8")
        self.assertIn('<link rel="stylesheet" href="/styles.css">', page, "the main window's calendar look, loaded here")

    def test_its_words_are_in_the_chinese_table(self) -> None:
        part = self.notes[self.notes.index("const SIDE_CAL_CLOSED"):self.notes.index("function sideDeliveredCard")]
        words = set(re.findall(r'sideWords\("([^"]+)"\)', part))
        for name in ("SIDE_CAL_CLOSED", "SIDE_CAL_STATES", "SIDE_CAL_BY"):
            table = part[part.index(f"const {name}"):part.index("};", part.index(f"const {name}"))]
            words |= set(re.findall(r':\s*"([^"]+)"', table))
        words |= {"Today", "Tomorrow", "Yesterday", "Closed", "Calendar"}
        zh = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        self.assertGreater(len(words), 20)
        self.assertEqual(sorted(one for one in words if not zh.get(one)), [])

    def test_the_month_grid_and_a_days_events_under_it(self) -> None:
        """The user, 2026-11-24: "这个弹出来的calender要和calender panel里一样用日历" - a month's grid as the main window's."""
        if not shutil.which("node"):
            self.skipTest("no node here")
        notes = self.notes
        part = notes[notes.index("const SIDE_CAL_CLOSED"):notes.index("async function sideCalendarList")]
        said = {"today": "2026-11-24", "from": "2026-10-26", "to": "2026-12-06", "earlier": [], "days": [
            {"day": "2026-11-20", "events": [
                {"id": "task_c3", "title": "Tide table sent", "time": "08:00", "status": "completed", "past": True}]},
            {"day": "2026-11-24", "events": [
                {"id": "task_a1", "title": "Ferry office call", "time": "15:00", "status": "pending", "state": "open",
                 "project": "Harbour survey", "people": "Tess Marlow", "where": "Pier 3 office", "by": "agent",
                 "by_words": "the chat", "why": "Agreed in the chat", "description": "Ask about the timetable"}]},
            {"day": "2026-11-25", "events": [
                {"id": "task_b2", "title": "Buoy check", "time": "09:30", "status": "closed", "state": "closed",
                 "by": "heartbeat", "closed": {"how": "cancelled", "why": "the boat is in repair",
                                                "by": "the agent", "at": "2026-11-23 18:00"}}]},
            {"day": "2026-11-27", "events": [
                {"id": f"task_d{n}", "title": f"Net mend {n}", "time": f"1{n}:00", "status": "pending"} for n in range(5)]}]}
        script = ("const document = {documentElement: {lang: 'en-US'}};"
                  "const escapeHtml = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;')"
                  ".replace(/\"/g, '&quot;');const sideWords = (s) => s;const $ = () => null;" + LINKIFY + "\n" + part + """
const said = %s;
const grid = sideCalGrid("2026-11");
const month = sideCalendarHtml(said);
sideCal.day = "2026-11-25";
const chosen = sideCalendarHtml(said);
sideCal.month = "2026-12"; sideCal.day = "2026-12-01";
const december = sideCalendarHtml(said);
sideCal.opened.add("task_b2");
const open = sideCalEventHtml(said.days[1].events[0], true);
const closed = sideCalEventHtml(said.days[2].events[0], true);
const shut = sideCalEventHtml(said.days[2].events[0], false);
const steps = [sideCalMonthStep("2026-11", 1), sideCalMonthStep("2026-01", -1), sideCalMonthStep("2026-12", 1)];
process.stdout.write(JSON.stringify({grid, month, chosen, december, open, closed, shut, steps}));""" % json.dumps(said))
        ran = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        out = json.loads(ran.stdout)
        grid = out["grid"]
        self.assertEqual((len(grid), grid[0], grid[-1]), (42, "2026-10-26", "2026-12-06"),
                         "six weeks from the Monday on or before the 1st")
        self.assertEqual(out["steps"], ["2026-12", "2025-12", "2027-01"])
        month = out["month"]
        self.assertIn('<div class="cal-grid month side-cal-grid">', month, "the main window's grid")
        self.assertEqual(month.count('class="cal-week"'), 6)
        self.assertEqual(month.count("data-cal-date="), 42)
        self.assertIn("<div>Mon</div>", month, "Monday first, as the main window's")
        self.assertIn("November 2026", month)
        for words in ('data-cal-step="-1"', 'data-cal-step="1"', "data-cal-today", "Previous month", "Next month"):
            self.assertIn(words, month)
        today = re.search(r'<div class="cal-day([^"]*)" data-cal-date="2026-11-24"[^>]*>', month)
        self.assertIsNotNone(today)
        self.assertIn(" today", today.group(1), "today marked")
        self.assertIn(" selected", today.group(1), "and chosen at first")
        self.assertIn('aria-current="date"', today.group(0))
        self.assertRegex(month, r'<div class="cal-day outside" data-cal-date="2026-10-26"', "another month's day apart")
        # Each event a chip on its day: a closed one struck through (.status-closed), as the main window's.
        def cell(html: str, day: str) -> str:
            at = html.index(f'data-cal-date="{day}"')
            return html[at:html.index('data-cal-date="', at + 20)] if html.find('data-cal-date="', at + 20) > 0 else html[at:]
        self.assertIn('<span class="cal-chip status-pending" data-cal-chip="task_a1"', cell(month, "2026-11-24"))
        self.assertIn('<span class="cal-chip-time">15:00</span>', cell(month, "2026-11-24"))
        self.assertIn('<span class="cal-chip status-closed" data-cal-chip="task_b2"', cell(month, "2026-11-25"))
        self.assertIn("status-completed", cell(month, "2026-11-20"))
        many = cell(month, "2026-11-27")
        self.assertEqual(many.count('class="cal-chip '), 3, "three a day, as the main window's month")
        self.assertIn('<span class="cal-more">+2</span>', many)
        # The day chosen: its events under the grid, with their details as the list had them.
        self.assertIn('<section class="side-cal-day today" data-cal-day="2026-11-24">', month)
        self.assertIn('data-cal-event="task_a1"', month.split('class="side-cal-list"')[1])
        self.assertNotIn('data-cal-event="task_b2"', month.split('class="side-cal-list"')[1])
        below = out["chosen"].split('class="side-cal-list"')[1]
        self.assertIn('data-cal-event="task_b2"', below)
        self.assertIn('<span class="side-cal-word">Tomorrow</span>', below)
        self.assertNotIn("Nothing on the calendar this month.", month)
        december = out["december"]
        self.assertIn("December 2026", december)
        self.assertIn("Nothing on the calendar this month.", december)
        self.assertIn("Nothing on the calendar</p>", december.split('class="side-cal-list"')[1], "the 1st, nothing on it")
        opened = out["open"]
        self.assertNotIn(" closed", opened.split(">")[0])
        for words in ("15:00", "Ferry office call", "Harbour survey", "Tess Marlow · Pier 3 office", "What it is:",
                      "Ask about the timetable", "Why:", "Agreed in the chat", "Added by the agent", "(the chat)"):
            self.assertIn(words, opened)
        self.assertIn('aria-expanded="true"', opened)
        self.assertNotIn("data-cal-reopen", opened)
        closed = out["closed"]
        self.assertTrue(closed.startswith('<div class="side-cal-event closed opened" data-cal-event="task_b2">'))
        self.assertIn('data-state="closed">Cancelled</span>', closed, "how it was closed, beside it")
        for words in ("Why closed:", "the boat is in repair", "Closed by:", "the agent, 2026-11-23 18:00",
                      "Added by the agent heartbeat", 'data-cal-reopen="task_b2"', "Open again"):
            self.assertIn(words, closed)
        shut = out["shut"]
        self.assertIn("Cancelled", shut)
        self.assertNotIn("side-cal-details", shut, "its details only when pressed")
        self.assertIn('aria-expanded="false"', shut)


    def test_an_event_edited_paused_or_deleted_from_its_details(self) -> None:
        """The user, 2026-12-03: "侧边栏的日历也要能edit" - what the Calendar tab's card did, in the drawer."""
        if not shutil.which("node"):
            self.skipTest("no node here")
        notes = self.notes
        part = notes[notes.index("const SIDE_CAL_CLOSED"):notes.index("async function sideCalendarList")]
        one = {"id": "task_a1", "title": "Ferry office call", "time": "15:00", "status": "pending", "state": "open",
               "at": "2026-11-24T15:00:00+00:00", "message": "Ask about the <timetable>",
               "recurrence": {"every_seconds": 172800, "count": 5}, "runs": 2}
        script = ("const document = {documentElement: {lang: 'en-US'}};"
                  "const escapeHtml = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;')"
                  ".replace(/\"/g, '&quot;');const sideWords = (s) => s;const $ = () => null;" + LINKIFY + "\n" + part + """
const one = %s;
const plain = sideCalEventHtml(one, true);
const paused = sideCalEventHtml({...one, status: "disabled"}, true);
const done = sideCalEventHtml({...one, status: "completed"}, true);
sideCal.editing = "task_a1";
const editing = sideCalEventHtml(one, true);
sideCal.editing = ""; sideCal.sure = "task_a1";
const sure = sideCalEventHtml(one, true);
process.stdout.write(JSON.stringify({plain, paused, done, editing, sure, repeat: sideCalRepeatOf(one)}));""" % json.dumps(one))
        ran = subprocess.run(["node", "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual(ran.returncode, 0, ran.stderr)
        out = json.loads(ran.stdout)
        for act in ("edit", "disable", "delete"):
            self.assertIn(f'data-cal-act="{act}" data-cal-id="task_a1"', out["plain"])
        self.assertIn('data-cal-act="enable"', out["paused"], "a paused one turned on again")
        self.assertNotIn('data-cal-act="disable"', out["paused"])
        self.assertNotIn('data-cal-act="edit"', out["done"], "one already reminded is not edited")
        editing = out["editing"]
        self.assertIn('<form class="side-cal-edit" data-cal-form="task_a1"', editing)
        for name in ("title", "message", "at", "repeat", "every", "unit", "end", "until", "count", "why"):
            self.assertIn(f'name="{name}"', editing)
        self.assertIn("Ask about the &lt;timetable>", editing, "its whole message, escaped")
        self.assertNotIn('data-cal-act="delete"', editing)
        self.assertEqual(out["repeat"], {"kind": "every", "amount": 2, "unit": "days", "end": "after", "count": 3},
                         "every two days, three runs still to come")
        self.assertIn("Delete it from the calendar?", out["sure"])
        self.assertIn('data-cal-act="delete"', out["sure"])
        self.assertIn('data-cal-act="keep"', out["sure"])
        # Only the user's own press, and the same action the card used.
        self.assertIn('api.post("/api/tasks/action", { id, action', notes)
        self.assertGreaterEqual(notes.count("if (!event.isTrusted) return;                    // the user's own press only"), 2)
        zh = json.loads((WEB / "lang" / "zh.json").read_text(encoding="utf-8"))
        block = notes[notes.index("const SIDE_CAL_EDITABLE"):notes.index("function sideCalRedraw")]
        words = set(re.findall(r'words\("([^"]+)"\)', block)) | set(re.findall(r'button\("[a-z]+", "([^"]+)"', block))
        words |= set(re.findall(r'\["[a-z]+", "([^"]+)"\]', block[:block.index("function sideCalScopeHtml")]))
        words |= {"Delete which? It will not remind you of what is deleted.", "Delete which?", "Change which?"}
        self.assertGreater(len(words), 20)
        self.assertEqual(sorted(one for one in words if not zh.get(one)), [])


if __name__ == "__main__":
    unittest.main()
