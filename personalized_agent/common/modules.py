"""THE AGENT'S MODULES AND THE CLASSES ITS TOKENS ARE COUNTED IN.

THE CLASSES FOLLOW THE NEW PIPELINE (the user, 2026-11-22, the redesign's sections 39-40: "小事合并，审核员，设计循环都是
放在工作会话里" - "这些都是在setting里可以关闭"): state heartbeat, project pictures, work scheduler, work sessions (the small
batch, the reviewer and the design loop inside it; also per project), the notification model (the daily report and the
summaries with it), the judgment system, the Society checker, contacts, the main chat, learning, the question agent,
Play (by cause), diagnostics - and, while their code still runs, what is left of the old (the old information queue's
and the day's plan's, "retired"), the user's own runs, and the features taken out (kept for history: the Monitor's -
its recommendations, step_monitor, the older heads-up, co-play, the missed chances, the learning questions - deleted
2026-11-23, their old calls counted there).

Each model call says what it was for (its `task`); `module_of` says which class that is, so the tokens are counted per
class (tests/test_every_call_has_a_module.py: a call with none fails).

THE SWITCHES (Settings > Modules): EXACTLY SIX can be turned off - work sessions, the judgment system, the Society
checker, contacts, the question agent, Play - and, since 2026-12-03, the growth's one call a day (agent/growth.py), a
seventh. ALL OTHERS CANNOT (the heartbeat, project pictures, the work scheduler,
the notification model, the main chat, learning - learning loses its old switch). The old modules' switches are kept
as settings (MODULES, read by the code that runs them, `enabled`) but no longer shown; the one that belongs to what
cannot be turned off now is read as on (FORCED_ON).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

#: (THE STATE HEARTBEAT'S ROW - "State heartbeat (tasks and projects)" - is gone, the user, 2026-12-21: "代码都要删干净":
#: its tasks and projects, its project round and the lists' grouping no longer run; their old calls are Features taken
#: out's.)
#: THE AGENT HEARTBEAT, COUNTED APART FROM THE STATE HEARTBEAT (the user, 2026-11-24: "我记得我本来是state heartbeat和
#: heartbeat分开的" - asked whether to split the line, "可以的"): its steps - the screen read into states, the calendar's
#: reminders, the to-do list ticked - were counted under "State heartbeat", which made it look like the state heartbeat
#: (its tasks and projects, under $1 a day) spent what the screen's reading did (~$20 a day).
AGENT_HEARTBEAT = {"key": "agent_heartbeat", "name": "Heartbeat (screen and reminders)",
                   "what": "What is on your screen read into states every few minutes, with your calendar's reminders "
                           "kept up and your to-do list checked.",
                   "off": ""}

#: THE SWITCHES AS SETTINGS - every module that ever had one, NOTHING DELETED: the code that runs each reads its switch
#: through `enabled`. Only SWITCHES are shown (Settings > Modules); the rest are hidden (`hidden` says why).
MODULES: List[Dict[str, str]] = [
    # THE DAY'S PLAN (heartbeat/agenda/), apart from Task organisation (the user, 2026-11-10: "auto
    # work, 包括planning那一整条都是可以关掉的"; "planning是大功能，auto-work是planning下的一个子功能，大功能关了
    # 子功能也关，但是允许子功能关大功能不关"). No longer started (2026-11-22), and DELETED (the user, 2026-11-23: "好的"):
    # its two switches kept as settings, hidden, read by nothing.
    {"key": "agenda", "setting": "module_agenda_enabled", "name": "The day's plan",
     "hidden": "the day's plan was deleted (the work stage plans and works instead)",
     "what": "Everything on your plate sorted - what the agent can do and what needs you - and "
             "planned into your day and the days ahead, adjusted as the day goes; a reminder as "
             "each block begins, what is waiting for your approval, and a break when you usually "
             "take one; what has gone away cleared from your lists.",
     "off": "No plan is made or followed: no block reminders, and no work handed to the agent. "
            "Your to-dos and calendar stay as they are; Plan now still works."},
    {"key": "agenda_work", "parent": "agenda", "setting": "module_agenda_work_enabled",
     "name": "Work the plan hands to the agent",
     "hidden": "the day's plan was deleted (the work stage plans and works instead)",
     "what": "The plan's things the agent can do, started by themselves when their time comes - "
             "as it would do them fully on its own, except that it acts only in its own work "
             "folder: when one is done you are told at once, to look at it before anything else "
             "is done.",
     "off": "The plan is still made and still reminds you, but the agent starts none of it: its "
            "part stays on the plan, for you."},
    {"key": "calendar", "setting": "module_calendar_enabled", "name": "Calendar management",
     "hidden": "counted in the heartbeat; kept as it was set (the user to say whether it may still be off)",
     "what": "The agent heartbeat's notification step - reminders added, filled in and "
             "closed, and what waits for a time; invitations and agreed times acted on at "
             "once; the notification lessons learned.",
     "off": "The agent puts nothing on your calendar and closes nothing; reminders you "
            "added still ring. What waits for a time is no longer looked after."},
    # CONTACTS (the redesign's section 40: one of the six switches).
    {"key": "connections", "setting": "module_connections_enabled", "name": "Contacts",
     # Nothing looked up on the web since 2026-11-25 (heartbeat/connections/round.py; the user, 2026-12-03:
     # "说明你功能页没更新").
     "what": "The agent heartbeat finds the people in what is on your screen and adds or "
             "updates them in your contacts - who each is to you, what you did together lately, "
             "what they know about; the connection lessons learned. No one is looked up on the web.",
     "off": "Contacts are no longer added or updated from your screen."},
    # (THE MONITOR AND THE SYSTEMS UNDER IT - the older heads-up, co-play, the learning questions - WERE DELETED: the
    # user, 2026-11-23: "monitor删掉，但是现在你已经有新的每60s check一下，这个已经可以做recommendation了吧". Their switches
    # are gone; their old calls are "Features taken out".)
    {"key": "information_queue", "setting": "module_information_queue_enabled",
     "name": "When to tell you",
     "hidden": "the notification model decides when now",
     "what": "Each thing ready to be told weighed by the main model - now, at a better moment, or not at all - "
             "and told in your way of talking; what is held worked into the chat while you are talking.",
     "off": "Everything is told the moment it is ready, as it was made; no model is asked when."},
    # THE JUDGMENT SYSTEM (heartbeat/judgment/; the user, 2026-11-22, the redesign's sections 6 and 40): its own module
    # and switch, not the Monitor's - "judgment system ... 这些都是在setting里可以关闭"; off, no look at all. The
    # morning recommendations (agent/notify_model/morning_news.py) are its too, and go with it.
    {"key": "judgment", "setting": "module_judgment_enabled", "name": "Judgment system",
     "what": "A look at your screen about once a minute, when it has changed: a heads-up when there is something you "
             "should know now, a recommendation looked up on the web when one is worth it, and a warning at once "
             "when something looks like a scam. And each morning, after the morning summary, recommendations in "
             "the chat: news you may care about and have not seen yet, looked up on the web.",
     "off": "Your screen is not looked at for these and no model is asked for them; nothing warns of a scam, and "
            "there are no morning recommendations."},
    # THE PLAY WORLD (the user, 2026-11-17: "切换到一个play view之后，你的agent会根据他对你的理解和看法，生成不同的场景") -
    # agent/playworld.py, api/web/play.js.
    {"key": "play_world", "setting": "module_play_world_enabled", "name": "Play",
     "what": "Growing the world in the side panel's Play view from your days: drawn first from what you already "
             "did, a fortnight at a time, then once a day - rooms and things, each with why the agent made it, your "
             "pictures framed on its walls; the rooms made finer while your days go on as before, new places when "
             "they change, and lands of their own once the agent knows you. Its tokens are counted here.",
     "off": "The world stays as it is - you can still walk in it - but it does not grow; no model is asked for it."},
    # HOW YOU ARE GROWING (agent/growth.py; the user, 2026-12-03: "属性值每天评价一次，可以的" - one new call a day): the six
    # attributes (the Achievements tab's Growth view since 2026-12-03), and the agent's evaluation of each day at the computer.
    {"key": "growth", "setting": "module_growth_enabled", "name": "Growth",
     "what": "Once a day, the day before at the computer read by the agent - your time there, what you did and "
             "finished - and a short evaluation of it written for the Achievements tab's Growth view, your six attributes (focus, output, "
             "social, learning, creating, rhythm) each moved a little by it. One model call a day, only after a day "
             "you were at the computer.",
     "off": "No day is evaluated and no model is asked for it. The Growth view still shows your attributes as your own "
            "data counts them, with what the agent gave before."},
    # THE WORK SESSIONS (agent/work_stage/; the user, 2026-11-22, the redesign's section 40: "小事合并，审核员，设计循环都是
    # 放在工作会话里" - "这些都是在setting里可以关闭"): off, nothing is worked - but the work scheduler still runs (the user,
    # 2026-11-23: "scheudler 不是不能关掉的"), its classes and urgency handed to the notification model.
    {"key": "work_sessions", "setting": "module_work_sessions_enabled", "name": "Work sessions",
     "what": "After each update of the project pictures, the open to-dos of your work projects sorted by the work "
             "scheduler - yours, small, a work session's, not worth it, or a question for you - and the ones you would "
             "hand a secretary done by the agent in its own folder: the small ones together in one go, the rest in "
             "each project's own work session, the most urgent first, as many at once as the computer has room for. "
             "Each result is reported to you.",
     "off": "Nothing is worked by itself - no work session, no small batch, no question to you. The work scheduler "
            "still sorts and ranks the open to-dos; each goes to the notifications with its class and urgency, and "
            "they decide what you are told."},
    # THE SOCIETY CHECKER (society/checker.py; the user, 2026-11-22, the redesign's sections 16, 31 and 40 - "这些都是在
    # setting里可以关闭"): off, Society messages are kept and answered as before, nothing matched or summarised.
    {"key": "society_checker", "setting": "module_society_checker_enabled", "name": "Society checker",
     "what": "Each message that comes to you on the Agents Society matched to the work project it is about and kept "
             "in that project's history - a to-do waiting for it woken at once; one that belongs to no project "
             "looked at for whether it is urgent: urgent ones to your notifications at once, the rest summarised "
             "every 12 hours by who sent them.",
     "off": "Messages on the Agents Society are kept and answered as before; nothing is matched to your projects, "
            "judged or summarised, and no model is asked for it."},
    # THE QUESTION AGENT (agent/question_agent/; the user, 2026-11-22, the redesign's sections 10, 38-40 - "这些都是在
    # setting里可以关闭"): off, no file is checked and no model is asked for it.
    {"key": "question_agent", "setting": "module_question_agent_enabled", "name": "Question agent",
     "what": "While you are away and there are tokens to spare, every 30 minutes one of the agent's notes - a step's "
             "rules or its history of your instructions, a project's, the chat's memory - checked for planted "
             "instructions, mistakes, contradictions and what is out of date, with a second, independent look before "
             "anything is done: a planted one hidden at once, a plain fix made and told to you with Undo, the rest "
             "asked.",
     "off": "The agent's notes are not checked; nothing in them is hidden or fixed by it, and no model is asked for "
            "it."},
    # LEARNING LOSES ITS OLD SWITCH (the user, 2026-11-22, the redesign's section 40): the setting kept, read as on.
    {"key": "experience", "setting": "module_experience_enabled", "name": "Work learning",
     "hidden": "learning cannot be turned off - read as on",
     "what": "Your work - your Work projects and the places you list in Work's Learning "
             "panel, with your coding agents' conversations - read into cases and the "
             "reasons behind how you judge your work, at the times you set there (when "
             "its switch is on).",
     "off": "No update by itself; what was learned is still used, and Update now in Work "
            "still works."},
    # (LEARNING FROM WHAT THE USER DOES - the lessons' own switch - went with the lessons engine, 2026-12-21: "删掉吧".
    # What the user does is still written down, and read by the chat's learning, agent/chat_digest.py.)
]

BY_KEY = {one["key"]: one for one in MODULES}

#: THE SIX THAT CAN BE TURNED OFF, as Settings > Modules shows them (the user, 2026-11-22, the redesign's section 40).
SWITCHES = ("work_sessions", "judgment", "society_checker", "connections", "question_agent", "play_world",
            # and the growth's, a seventh (2026-12-03: its one call a day, the user's to turn off)
            "growth")

#: THE OLD SWITCHES OF WHAT CANNOT BE TURNED OFF NOW, READ AS ON whatever they hold (the user, 2026-11-22: the state
#: heartbeat and learning "cannot be turned off" - "learning loses its old switch"): the settings kept, not shown.
FORCED_ON = ("experience",)

#: ALWAYS ON, WITH NO SWITCH (the user, 2026-11-22: "ALL OTHERS CANNOT be turned off"): each counts its own tokens, as a
#: switch's does, and is listed as always on.
ALWAYS_ON: List[Dict[str, str]] = [
    AGENT_HEARTBEAT,
    {"key": "project_picture", "name": "Project pictures",
     "what": "After each update of your tasks, at most every 4 hours: for each work project with something new, a "
             "picture of where it stands - what was done on it lately and where, its resources, what is open under "
             "it, its to-dos with their deadlines, what changed and what is unclear, each with where it is - and "
             "the project's history kept beside it, for the agent's work to read.",
     "off": ""},
    # THE WORK SCHEDULER (agent/work_stage/scheduler.py; the user, 2026-11-22: it "cannot be switched off" - and it runs
    # with Work sessions off too, 2026-11-23: "scheudler 不是不能关掉的"; its classes then go to the notification model).
    {"key": "work_scheduler", "name": "Work scheduler",
     "what": "After each update of the project pictures, one look over every open to-do of your work projects: "
             "which are yours, which are small, which a work session does, which are not worth it or not the "
             "agent's, and which to ask you about - ranked by urgency, by your rules for each project and for all "
             "work.",
     "off": ""},
    # THE NOTIFICATION MODEL (agent/notify_model/; the user, 2026-11-22, the redesign's sections 39-40: "notification
    # model + daily report (important)" - it cannot be switched off).
    {"key": "notification_model", "name": "Notification model",
     "what": "The one place deciding whether and when you are told something: your agent's finished work, to-dos "
             "whose time matters, and what the heartbeat noticed that belongs to no task - told now, kept for your "
             "report, or not told (and why) - each checked again right before it is told; the daily report as a "
             "page; a question when a to-do's time went by with no sign it was done; and a short summary at the "
             "start and near the end of your usual day.",
     "off": ""},
    # THE BRIEFING (agent/briefing.py; its own row since 2026-11-24 - the user: "its own row"): moved out of the day's
    # plan; NO LONGER BEGUN (the user, 2026-12-03: "我说的就是这种不需要了" - app.py BRIEFING_RUNS), its old calls
    # still counted here, shown while they fall in the span looked at.
    # THE MAIN CHAT (the redesign's sections 8 and 40): what the user talks to - always theirs to start.
    {"key": "manual_chat", "name": "Main chat",
     "what": "Your conversations with the agent - the side panel, the Chat page and a card's thread - each answer, "
             "and after it what you said written where it belongs; the conversation's own summaries.",
     "off": ""},
    # THE INSTRUCTION CHAT (agent/instruction/; the user, 2026-12-03: "这个功能要做一个专门的token consuption的记录"): its
    # answers, and the one look at its notes after an update - counted apart from the main chat.
    {"key": "instruction", "name": "Instruction",
     "what": "The Instruction tab of the side panel: answers about how to use the app, from its manual, and its notes "
             "of what you asked looked at once after each update.",
     "off": ""},
    # LEARNING (learning/; the redesign's sections 5 and 40 - "learning loses its old switch").
    # Its name says what it learns from (the user, 2026-11-23: "learning是啥，现在还有learning吗").
    {"key": "learning", "name": "Learning from your work and feedback",
     "what": "Every 12 hours, your work read for how you do it - the folders your work projects name, with your "
             "coding agents' conversations in them - and the library of your own examples kept up.",
     "off": ""},
    # THE REFLECTION (agent/reflection/; the user, 2026-12-14: "反思系统要有专门的token调用情况"; 2026-12-20: "reflection按照
    # C5版本替换"): once a day the day before grouped into scenes, the portrait of the user, a line and a paragraph of each
    # person, what to bring up; and a new work's first look at the earlier ones.
    {"key": "reflection", "name": "Reflection",
     "what": "Once a day, after 06:00 (when the app was off then, at its next start - three days back at most), "
             "the day before read: its records grouped, and each group's scene written by the small model; once a "
             "week the last 30 days' too. From them the large model writes its portrait of you - who you are first, "
             "then how you have been, your tastes, the matters on your mind, the people around you, its guesses - "
             "weekly and daily; a line and a paragraph of each person the scenes name; and what it means to bring up "
             "with you in the chats it starts. Each step has its own model calls and its own tokens. When a work "
             "begins with no rules of its own yet, the earlier works looked at for what may help it are counted here "
             "too.",
     "off": ""},
    # THE AGENT STARTING A CHAT (heartbeat/judgment/agent_chat.py; the user, 2026-12-14: "大模型不需要一个单独的
    # recommendation, 全部都是chat from agent"): the minute's look says whether (its share of that call stays the judgment
    # system's), the large model writes it - a topic kept for the user, or something found on the web - counted here.
    {"key": "agent_chat", "name": "Agent starts a chat",
     "what": "When the minute's look at your screen finds it a good moment, your agent starts a chat with you of its "
             "own, at the end of the side panel's chat - about a topic it kept for you, or something it found on the "
             "web for what you are doing (what was a recommendation) - written by the large model, or nothing said "
             "when nothing is worth it. Only while the judgment system is on.",
     "off": ""},
]
ALWAYS_ON_KEYS = tuple(one["key"] for one in ALWAYS_ON)

#: WHAT THE USER STARTS, counted apart from the functions and from one another, but not a function: no switch, and no
#: share of what the functions spent. The main chat among them (always on, listed with those that are).
MANUAL_GROUPS = [
    ("manual_work", "Work runs"),
    ("manual_chat", "Main chat"),
    ("manual_scheduled", "Scheduled tasks"),
    ("manual_lessons", "Past activity"),
    ("experience_manual", "Work: tasks into stages"),
    ("manual_other", "Diagnostics"),
]
MANUAL_KEYS = tuple(key for key, _name in MANUAL_GROUPS)
#: A function that runs by itself, run by the user with a button: its own
#: key with this after it, counted with what the user started.
BY_YOU = ":by_you"

#: THE CLASSES, IN THE PIPELINE'S ORDER (the user, 2026-11-22, the redesign's sections 39-40) - each with the modules
#: (switch keys) whose calls it counts (`parts`), how it is turned off (`kind`: "switch" - one of the six; "always";
#: "manual" - what the user starts; "retired" - old, counted while its code still runs; "taken_out" - history only).
#: `parts_by`: what the usage panel breaks it down by - Work sessions per project, Play by cause.
CLASSES: List[Dict[str, Any]] = [
    {"key": "agent_heartbeat", "kind": "always", "parts": ("agent_heartbeat", "calendar")},
    {"key": "project_picture", "kind": "always"},
    {"key": "work_scheduler", "kind": "always"},
    {"key": "work_sessions", "kind": "switch", "parts_by": "project"},
    {"key": "notification_model", "kind": "always"},
    {"key": "briefing", "kind": "retired", "name": "Briefing (retired)", "runs_by_itself": False},
    {"key": "judgment", "kind": "switch"},
    {"key": "society_checker", "kind": "switch"},
    {"key": "connections", "kind": "switch"},
    {"key": "manual_chat", "kind": "always"},
    {"key": "instruction", "kind": "always"},
    {"key": "learning", "kind": "always", "parts": ("experience", "learning")},
    {"key": "reflection", "kind": "always"},
    {"key": "agent_chat", "kind": "always"},
    {"key": "question_agent", "kind": "switch"},
    {"key": "play_world", "kind": "switch", "parts_by": "cause"},
    {"key": "growth", "kind": "switch"},
    {"key": "manual_other", "kind": "manual"},
    # WHAT IS LEFT OF THE OLD, WHILE ITS CODE STILL RUNS (the redesign's section 39: "old classes go with their
    # features"): the old information queue (what it held before still judged); the day's plan - its code deleted
    # (the user, 2026-11-23: "好的"), its old calls counted here, and the briefings and the activity hung on its matters
    # that moved out of it (agent/briefing.py, agent/linking.py). (The Monitor's went with it, 2026-11-23: "Features
    # taken out".)
    {"key": "information_queue", "kind": "retired", "name": "When to tell you (retired)"},
    {"key": "agenda", "kind": "retired", "name": "The day's plan (retired)", "parts": ("agenda", "agenda_work"),
     # Planned and worked by itself no more - deleted, 2026-11-23.
     "runs_by_itself": False},
    {"key": "manual_work", "kind": "manual"},
    {"key": "manual_scheduled", "kind": "manual"},
    {"key": "manual_lessons", "kind": "manual"},
    {"key": "experience_manual", "kind": "manual"},
    # REMOVED FROM THE APPLICATION (the user's choice, 2026-10-06: their calls kept under Other, for history).
    {"key": "other", "kind": "taken_out", "name": "Features taken out"},
]

#: What each module key (a switch, or the module a call's run was marked with) is counted in.
KEY_CLASS = {part: one["key"] for one in CLASSES for part in one.get("parts", (one["key"],))}

#: What each model call was for, and THE CLASS it is counted in (the redesign's sections 39-40: a mapping change,
#: nothing deleted); "heartbeat" alone is the agent heartbeat from before its steps were told apart.
TASK_MODULE = {
    # THE AGENT HEARTBEAT (AGENT_HEARTBEAT, counted apart since 2026-11-24): its steps - the states, the calendar's
    # reminders, the next steps ticked.
    "heartbeat:step_state": "agent_heartbeat",
    "heartbeat:step_people": "connections",
    # The item types' tidy (agent/states/items.py; the user, 2026-11-25): with step_people, on the small model.
    "heartbeat:item_types_tidy": "agent_heartbeat",
    # The notifications step - deleted 2026-12-15; its calls already counted.
    "heartbeat:step_notify": "agent_heartbeat",
    "heartbeat:step_todo": "agent_heartbeat",
    # What a to-do leaving the list leaves behind (agent/feedback/after_todo.py).
    "after_todo": "agent_heartbeat",
    # The to-do list looked over (heartbeat/core/todo_check.py), and the day's agenda
    # (heartbeat/agenda/, deleted 2026-11-23): its things sorted, the day built and reviewed - the day's plan, retired.
    "todo_check": "agent_heartbeat",
    "todo_check_words": "agent_heartbeat",
    "agenda_words": "agenda",
    "agenda_triage": "agenda",
    "agenda_build": "agenda",
    "agenda_review": "agenda",
    # THE STATE HEARTBEAT'S, THE PROJECT ROUND'S AND THE LISTS' GROUPING'S OLD CALLS (gone, 2026-12-21): taken out.
    "state_heartbeat_english": "other",
    "heartbeat:same_notification": "agent_heartbeat",
    "heartbeat_trigger": "agent_heartbeat",
    # THE MONITOR, DELETED (the user, 2026-11-23: "monitor删掉") - its old calls kept readable, as "Features taken out":
    # a recommendation (the scam judge's second look too), back to a project left a while, the older side watch (each
    # trigger its own task) and what they may have missed, the missed chances looked back over, co-play.
    "monitor_recommend": "other",
    "monitor_old_project": "other",
    "heads_up_assistant": "other",
    "heads_up_message": "other",
    "heads_up_document": "other",
    "heads_up_missed": "other",
    "missed_chances": "other",
    "co_play": "other",
    # PLAY, BY CAUSE (agent/playworld.py DESIGN_CAUSES - "play_world_room:grown").
    "play_world_grow": "play_world",
    # Play reading the days itself (agent/playdigest.py; v4-light): the day's summary and threads, its milestones.
    "play_day_summary": "play_world",
    "play_milestones": "play_world",
    "play_world_look": "play_world",
    "play_world_pick": "play_world",
    "play_world_themes": "play_world",
    "play_world_conceive": "play_world",
    "play_world_mood": "play_world",          # the feeling's two calls, gone 2026-11-24 - kept for the usage before
    "play_world_mood_scene": "play_world",
    "play_world_land_check": "play_world",    # the land's look, once in fifteen days of their life (2026-11-24)
    "play_world_moods_look": "play_world",    # the stretches felt before given their looks, once (2026-12-02)
    "play_world_muse": "play_world",
    "play_world_room": "play_world",
    "play_world_room_look": "play_world",
    "play_world_translate": "play_world",
    "play_world_tree": "play_world",
    "play_world_transport": "play_world",
    "play_world_events": "play_world",
    "play_world_great_survey": "play_world",
    "play_world_great_plan": "play_world",
    "play_world_piece": "play_world",
    "play_world_piece_look": "play_world",
    # A picture found for a thing on the web (agent/playfind.py).
    "play_world_find": "play_world",
    "play_world_find_look": "play_world",   # a found picture looked at before it is hung (2026-11-20)
    "play_world_aesthetics": "play_world",  # the world's looks as a whole: joins, road edges, the night (2026-11-20)
    "play_world_make": "play_world",
    # EVERY THING A KEEPSAKE (agent/playkeepsakes.py; the user, 2026-11-24): the moments worth one chosen, each painted,
    # made from its painting and looked at once - Play's, background (models/usage_budget.py BACKGROUND); their calls
    # tagged with the keepsake's size ("play_world_keepsake_paint:large" - PlayWorld.KEEPSAKE_CAUSES).
    "play_world_keepsake_conceive": "play_world",
    # The paintings its design starts from, found on the web by its associations (the user, 2026-11-24: "只找画").
    "play_world_keepsake_find": "play_world",
    "play_world_keepsake_paint": "play_world",
    "play_world_keepsake_pixels": "play_world",
    "play_world_keepsake_look": "play_world",
    # The Monitor's evening and morning reports, and the moment said again in English before its lessons were looked
    # for - taken out with it (2026-11-23); the calendar's and the contacts' went with the "lessons at every decision"
    # hook (2026-11-22). Their old calls are history.
    "monitor_evening": "other",
    "monitor_morning": "other",
    "monitor_lessons_query": "other",
    "calendar_lessons_query": "other",
    "connections_lessons_query": "other",
    "heartbeat:step_monitor": "other",
    # Every lesson learned from what the user did: Learning's.
    "notification_lessons": "learning",
    "lessons_notifications": "learning",
    "lessons_connections": "learning",
    "lessons_recommendations": "learning",
    "lessons_general": "learning",
    "lessons_work": "learning",
    "lessons_groups": "learning",
    # The reasons behind the user's answers (learning/reasons.py: predict, across).
    "learning_answers": "learning",
    "experience_stages": "experience_manual",
    "experience_merge": "experience_manual",
    "state_heartbeat": "other",
    # WHAT THE BROWSER EXTENSION READ, SUMMED UP AFTER 30 DAYS (heartbeat/activity/web_records.py; the user, 2026-11-23:
    # "summary") - the activity input's own, batched, on the background tier (models/usage_budget.py tier_of).
    "web_records_summary": "agent_heartbeat",
    # THE CONTACTS LOOKED UP (heartbeat/connections/round.py).
    "connections": "connections",
    "experience": "learning",
    # THE LEARNING (learning/): its units read, its reasons found, its words kept. (Its folder
    # map, the learning list's plans and splits and the heartbeat's look for what the user
    # endorses went with that list, 2026-11-22 - their old calls counted here still, below.)
    "learning_read": "learning",
    "learning_reasons": "learning",
    "learning_terms": "learning",
    # THE EXAMPLE LIBRARY'S TAGS (learning/examples.py, item 9; the user, 2026-11-22): one small-model call a batch of
    # new examples, at the end of each learning update - the learning's.
    "learning_examples": "learning",
    # THE GROUPS OF ITS TAGS' VALUES (learning/examples.py `regroup`; the user, 2026-12-13): one large-model call after
    # the tagging, only when values came that no group holds - the learning's too.
    "learning_example_groups": "learning",
    "heartbeat": "heartbeat (before modules)",
    "work_run": "manual_work",
    # The two final checks of a run: kinds of their own, in Work runs.
    "work_quality_check": "manual_work",
    "work_privacy_check": "manual_work",
    # The quick way's monitor (2026-10-31): the user's own work too.
    "work_monitor": "manual_work",
    "work_monitor:lean": "manual_work",       # the A/B's lean half (2026-11-25..28): its recorded calls
    # Whether a name read on a mail page is who a reply is for (handed.py).
    "reply_person": "manual_work",
    "agent_instruction": "manual_chat",
    # The Instruction chat (agent/instruction/chat.py, 2026-12-03) - its own class.
    "instruction_chat": "instruction",
    "instruction_update": "instruction",
    # Its steps shown on the user's screen - the Instruction tab's (the user, 2026-12-03: "这个算使用说明").
    "instruction_screen": "instruction",
    # The work on the user's screen, by a call of its own (agent/screen_worker.py, 2026-12-02) - the chat's.
    "screen_steps": "manual_chat",
    # Whether a command the chat runs in the background needs the user's click (agent/chat_commands.py, 2026-12-10).
    "chat_command": "manual_chat",
    # Whether a step the chat takes in the user's Chrome needs their click (runtime/chrome_guard.py, 2026-12-21).
    "chat_browser": "manual_chat",
    "chat_fast": "manual_chat",
    # The words of an automatic search, written by the small model (agent/search/query_words.py, 2026-12-21).
    "search_query": "manual_chat",
    # Whether a message goes on with the one above it, not answered yet (agent/chat_queue.py, 2026-12-11).
    "chat_goes_on": "manual_chat",
    "chat_followup": "manual_chat",
    "chat_history_summary": "manual_chat",
    # The agent judging when to tell what it holds (agent/information_queue.py) - no longer deciding: retired, its own
    # class now the Monitor it was counted under is deleted (2026-11-23).
    "information_queue_judge": "information_queue",
    # The chat summarised and learned from while quiet (agent/chat_digest.py).
    "chat_digest": "manual_chat",
    # A summary point of the chat, made while quiet (agent/chat_digest.py `_point`, 2026-11-24).
    "chat_summary_point": "manual_chat",
    # ITEM 7b (agent/chat_writes.py; the user, 2026-11-22): after each answer, what the user said written where it
    # belongs; the background summary's folds of the steps' history docs and its promotions - the main chat's.
    "chat_after_answer": "manual_chat",
    "chat_steps_fold": "manual_chat",
    "chat_steps_promote": "manual_chat",
    "chat_picture_summary": "manual_chat",
    # A question about what was learned (heartbeat/lessons/questions.py) - deleted with the Monitor, 2026-11-23.
    "learning_question": "other",
    # A summary document of answers the user ticked (agent/chat_summary.py).
    "chat_summary_document": "manual_chat",
    "scheduled_task": "manual_scheduled",
    "list_grouping": "other",
    "verification": "manual_scheduled",
    "task_completion": "manual_scheduled",
    # THE LEARNING PACKAGE WENT (the user, 2026-12-22: "这个功能先删掉（代码也先删掉)"): its old calls, taken out.
    "lessons_package": "other",
    "lessons": "manual_lessons",
    "diagnostic": "manual_other",
    # REMOVED from the application on 2026-10-06 - the data heartbeat and
    # the knowledge library - and their calls still in the chart's month:
    # Other ("Features taken out"), the user's choice; they take no colour from what still runs.
    # (A function only switched off is not this: it keeps its own.)
    "data_heartbeat": "other",
    "library_compaction": "other",
    "library_relabel": "other",
    # And on 2026-11-22 the Newspaper, its reading log and the recommendations made ready ahead.
    "newspaper": "other",
    "reading": "other",
    "recommendation_prepare": "other",
    "recommendation_judge": "other",
    # EVERY CALL IN A MODULE (the user, 2026-11-22: "可以的" - ~$280 of 14 days was under no module): the calls that
    # named none, each where it belongs (tests/test_every_call_has_a_module.py holds it).
    # The agent's own checks and follow-ups, on the agenda's clock (agent/checks.py, deleted with it 2026-11-23).
    "agent_check": "agenda",
    "agent_follow_up": "agenda",
    "agent_follow_up_plan": "agenda",
    # THE REPORT AND ITS EVENTS (agent/events.py, reports.py, approvals.py): the notification model's - "notification
    # model + daily report"; a card's thread is the user talking with the agent: the main chat's.
    "approvals_done": "notification_model",
    # A drafted letter summed up for the report (approvals.py _summed; the user, 2026-11-23).
    "approval_letter_summary": "notification_model",
    "report_events": "notification_model",
    "report_grouped": "notification_model",
    "report_merge": "notification_model",
    "report_order": "notification_model",
    "report_progress": "notification_model",
    "event_thread": "manual_chat",
    # The agenda's own looks (deleted with it, 2026-11-23): done already? what the user waits for; and the activity hung
    # on its matters (agent/linking.py, moved out of it and still running).
    "check a deadline": "agenda",
    "check a deadline's thing is done already": "agenda",
    "know what the user waits for": "agenda",
    "look for the answer the user waits for": "agenda",
    # (counted with the heartbeat since 2026-11-24: one of its steps, as the user meant it - "和其他heartbeat的step相同")
    "hang activity on its matters": "agent_heartbeat",
    "choose work to take on for the user": "agenda",
    "own_work_done": "agenda",
    # A timed reminder still so (scheduler/still_so.py) - the calendar's; a briefing - the day's plan's
    # (agent/briefing.py, moved out of it 2026-11-23, still running). Counted under the Monitor until it was deleted.
    "check a reminder is still so": "agent_heartbeat",
    # The briefing counted in a row of its own since 2026-11-24 (the user: "its own row") - not the day's plan's.
    "brief the user": "briefing",
    "judge whether to brief": "briefing",
    # The heartbeat's notifications and instant triggers - the calendar step's (heartbeat:step_notify). Deleted
    # 2026-12-15; kept here for their calls already counted.
    "heartbeat_notify": "agent_heartbeat",
    "trigger": "agent_heartbeat",
    "project_round": "other",
    # The Agents Society's replies - the contacts'.
    "society_reply": "connections",
    "society_rewrite": "connections",
    "society_group_reply": "connections",
    "society_who_is_it": "connections",
    "society_calendar_act": "connections",
    "society_group_write": "connections",
    "society_calendar_answer": "connections",
    # Play's crossings; the model client's own check that it answers.
    "play_world_crossing": "play_world",
    "model_check": "manual_other",
    # A model passed over asked again whether it answers (models/manager.py `recheck`; the user, 2026-12-03: "修").
    "model_recheck": "manual_other",
    # THE PROJECT PICTURES (heartbeat/pictures/; the user, 2026-11-22): each picture's update and the summary of the
    # project's change log - one class, always on. Its words translated for the Overview no longer (the user,
    # 2026-11-23: written in the display language at once): that call's old ones counted here still.
    "project_picture": "project_picture",
    "project_picture_translate": "project_picture",
    "project_context_summary": "project_picture",
    # THE WORK STAGE (agent/work_stage/; the user, 2026-11-22): the scheduler's call - always on; a session's runs
    # (urgent, and the rest) and the round's small batch - Work sessions'.
    "work_scheduler": "work_scheduler",
    # v4-light (agent/things/): the work step in the scheduler's place, and the waiting check, counted with it.
    "work_step": "work_scheduler",
    "hanging_check": "work_scheduler",
    # The Society's own loop (agent/things/society_step.py), counted with the Society checker.
    "society_loop": "society_checker",
    "work_session_urgent": "work_sessions",
    "work_session": "work_sessions",
    "work_small_batch": "work_sessions",
    # THE SMALL BATCH'S REFERENCE FOLLOW-UP (agent/work_stage/references.py; the user, 2026-11-23: every task a judged
    # reference) - one call for the round's items with none fitting: the small batch's own module and tier.
    "work_small_reference": "work_sessions",
    # ITEM 2b (agent/work_stage/; the user, 2026-11-22: "小事合并，审核员，设计循环都是放在工作会话里"): a session's reviewer -
    # at each outside step and its final deliverable; the design loop's looking is the session's own turns. (The
    # feedback router's call is cut - the user, 2026-11-23: "cut the feedback router".)
    "work_session_reviewer": "work_sessions",
    # the review of a held reminder, event or to-do the work approves itself (agent/approvals.py, 2026-11-27)
    "approval_by_agent": "work_sessions",
    "work_session_urgent_reviewer": "work_sessions",
    # THE JUDGMENT SYSTEM (heartbeat/judgment/; the user, 2026-11-22): the minute's look - one small-model call judging a
    # heads-up, a recommendation and a scam - and the large model's recommendation it flags.
    "judgment_look": "judgment",
    # a heads-up held, looked at again after the heartbeat (2026-11-29)
    "judgment_recheck": "judgment",
    "judgment_recommendation": "judgment",
    # THE MORNING RECOMMENDATIONS (agent/notify_model/morning_news.py; the user, 2026-11-23: "早间recommendation"): the
    # large model's, with the web - after the morning summary; off with the judgment system.
    "judgment_morning_news": "judgment",
    # THE MORNING AND EVENING SUMMARIES (agent/notify_model/summaries.py; the user, 2026-11-22, the redesign's section
    # 7): built in, the notification model's - one small call each at most.
    "notify_model_summary": "notification_model",
    # THE NOTIFICATION MODEL (agent/notify_model/; the user, 2026-11-22): the batch's one call, the report's notices read
    # again before it is made, the small model's "the same thing?" at the outlet, a to-do's done-already evidence.
    "notify_model": "notification_model",
    "notify_model_check": "notification_model",
    "notify_model_same": "notification_model",
    "notify_done_check": "notification_model",
    # THE SOCIETY CHECKER (society/checker.py; the user, 2026-11-22): a message's urgency looked at, its project picked
    # among candidates, the held ones summarised every 12 hours.
    "society_checker_urgency": "society_checker",
    "society_checker_match": "society_checker",
    "society_checker_summary": "society_checker",
    # THE QUESTION AGENT (agent/question_agent/; the user, 2026-11-22): its first look at one file, and the independent
    # second look at a suspicious entry.
    "question_agent_look": "question_agent",
    "question_agent_second_look": "question_agent",
    # HOW YOU ARE GROWING (agent/growth.py; the user, 2026-12-03): the day before evaluated, once a day.
    "growth_evaluation": "growth",
    # THE REFLECTION (the user, 2026-12-14: "反思系统要有专门的token调用情况"; 2026-12-20: "你要注意reflection的token统计放到
    # 新的里"): every task of the new reflection is named here, as "reflection". The old 12-hour reflection's tasks -
    # these below, its search shortening's and its wander's - were deleted 2026-12-20 with it: kept so their calls of
    # before are counted where they were. A new work's look at the earlier ones (agent/work/cold_start.py) is counted
    # here too.
    # THE NEW REFLECTION'S (agent/reflection/run.py; the user, 2026-12-20: "reflection按照C5版本替换"): the day's scenes
    # and the week's (the small model), the weekly and the daily portrait, the people, what to bring up (the large one).
    "reflection_scenes": "reflection",
    "reflection_week_scenes": "reflection",
    "reflection_week": "reflection",
    "reflection_day": "reflection",
    "reflection_people": "reflection",
    "reflection_bring_up": "reflection",
    # The hours' things set out with their evidence, before both looks (happenings.py; the user, 2026-12-17).
    "reflection_sort": "reflection",
    "reflection_sort_settle": "reflection",
    "reflection_find": "reflection",
    "reflection_edit": "reflection",
    # Where each trouble is fixed - the lessons and the searches' proposals brought together (the user, 2026-12-15).
    "reflection_plan": "reflection",
    # THE RANDOM WANDER in its run (the old reflection's wander.py; the user, 2026-12-16: "v5就行"): a lesson's words
    # translated and its pool read by the small model, its marks reviewed by the large one. The things it looks for
    # picked by the large model from the hours (the user, 2026-12-16: "所有state -> 事情-> 漫游结果").
    "reflection_wander_pick": "reflection",
    "reflection_wander_translate": "reflection",
    "reflection_wander_small": "reflection",
    "reflection_wander_review": "reflection",
    "work_cold_start": "reflection",
    # THE SEARCH SHORTENING (the old reflection's search_tuning.py; the user, 2026-12-14): its own calls in the
    # reflection's run - its analysis, and its changes as the plan says - their tokens their own tasks'.
    "search_tuning": "reflection",
    "search_tuning_apply": "reflection",
    # THE AGENT STARTING A CHAT (heartbeat/judgment/agent_chat.py): the large model's, in the recommendation's place.
    "agent_chat_open": "agent_chat",
}
#: A REVIEW OF A CALL, OR ITS REWRITE, IS THE CALL'S OWN MODULE ("heartbeat_notify_review", "trigger_revise",
#: "after_todo_words": the outside reviewer's and the rewriter's calls, named after the call they look at).
TASK_SUFFIXES = ("_review", "_revise", "_words")
#: A task named in no module is shown by its own name, so nothing spends
#: unseen under "Other": this before it.
UNNAMED = "task:"
#: Kept for the token chart's older readers: every task the user starts.
MANUAL_TASKS = tuple(task for task, key in TASK_MODULE.items() if key in MANUAL_KEYS)

#: What each is called where it is shown: each class by its own name (a switch's as Settings shows it); what the user
#: starts as "Started by you: ..." - the main chat and the diagnostics by their own.
_OWN_NAMES = {"manual_chat", "manual_other"}
NAMES = dict([(key, name if key in _OWN_NAMES else f"Started by you: {name}") for key, name in MANUAL_GROUPS]
             + [(one["key"], one["name"]) for one in ALWAYS_ON]
             + [(key, BY_KEY[key]["name"]) for key in SWITCHES]
             + [(one["key"], one["name"]) for one in CLASSES if one.get("name")]
             + [("heartbeat (before modules)", "Agent heartbeat (before modules)")])
for _one in CLASSES:
    _one.setdefault("name", NAMES.get(_one["key"], _one["key"]))
CLASS_BY_KEY = {one["key"]: one for one in CLASSES}


def is_manual(key: str) -> bool:
    """Whether what a key counts was started by the user."""
    return key in MANUAL_KEYS or str(key).endswith(BY_YOU)


def module_of(task: Any, by_user: bool = False, module: str = "") -> str:
    """The class a model call's task is counted in - and, for a function that runs by itself, whether the user ran it
    this time (`by_user`). `module`: the module the call was made for, where it was said (common/observability/
    started.py: a work session's run, the plan's own work) - counted in that module's class."""
    task = str(task or "")
    if module and module in KEY_CLASS:
        return KEY_CLASS[module]
    if task in TASK_MODULE:
        key = TASK_MODULE[task]
    elif task.startswith("heartbeat:"):
        key = "agent_heartbeat"
    elif any(task.endswith(one) and task[:-len(one)] in TASK_MODULE for one in TASK_SUFFIXES):
        key = TASK_MODULE[next(task[:-len(one)] for one in TASK_SUFFIXES
                               if task.endswith(one) and task[:-len(one)] in TASK_MODULE)]
    elif ":" in task and task.split(":", 1)[0] in TASK_MODULE:
        # A CALL TAGGED WITH WHY IT WAS MADE ("play_world_room:grown" - agent/playworld.py DESIGN_CAUSES; the user,
        # 2026-11-22): its task's own class, the cause kept in the task for what it cost to be summed by.
        key = TASK_MODULE[task.split(":", 1)[0]]
    elif task.startswith("lessons_"):
        key = "learning"
    elif task.startswith("work"):
        key = "manual_work"
    elif task.startswith("learning_"):
        # The learning's calls of before (learning_folders, learning_plan, ...): Learning's.
        key = "learning"
    elif task:
        key = UNNAMED + task
    else:
        key = "other"
    if by_user and not is_manual(key) and key not in ("other", "heartbeat (before modules)") \
            and not key.startswith(UNNAMED):
        return key + BY_YOU
    return key


def module_name(key: str) -> str:
    """What a class key is called where it is shown."""
    key = str(key or "")
    if key.startswith(UNNAMED):
        return f"Not in a module: {key[len(UNNAMED):]}"
    if key.endswith(BY_YOU):
        return f"{NAMES.get(key[:-len(BY_YOU)], key[:-len(BY_YOU)])} (started by you)"
    return NAMES.get(key, key)


def enabled(config: Any, key: str) -> bool:
    """Whether a module is on - what cannot be turned off now is (FORCED_ON)."""
    if config is None:
        return True
    if key in FORCED_ON:
        return True                        # learning's old switch, read as on
    one = BY_KEY.get(key)
    if one is None:
        return True
    if one.get("parent") and not enabled(config, one["parent"]):
        return False                       # a part of a module turned off is off with it
    return own_switch(config, key)


def own_switch(config: Any, key: str) -> bool:
    """A module's own switch, whatever its parent's."""
    one = BY_KEY.get(key)
    if config is None or one is None or key in FORCED_ON:
        return True
    return bool(config.get(one["setting"], True))


def class_on(config: Any, key: str) -> bool:
    """WHETHER A CLASS ASKS ANYTHING BY ITSELF NOW: one of the six by its switch; a retired one while any of its parts
    is on (and the day's plan not at all - deleted, 2026-11-23); what was taken out never; the rest always."""
    one = CLASS_BY_KEY.get(str(key))
    if one is None:
        return True
    if one["kind"] == "taken_out":
        return False
    if one["kind"] == "switch":
        return enabled(config, key)
    if one["kind"] == "retired":
        if one.get("runs_by_itself") is False:
            return False
        return any(enabled(config, part) for part in one.get("parts", (key,)))
    return True


#: WHAT STARTED A PIECE OF WORK, by the work's source (agent/work/delegate.py), when it was not
#: the user: its calls are that module's, not "Started by you" (the user, 2026-11-10).
#: A work the agent carries on and hands apart keeps the source "agenda" (its own folder only, agent/work/delegate.py) -
#: counted with Work sessions since 2026-11-24 (the user, of "The day's plan (retired)" still counting: "可以的"); what
#: the day's plan itself started before 2026-11-23 stays as it was counted ("agenda_work").
STARTED_BY_SOURCE = {"agenda": "work_sessions", "work_session": "work_sessions"}

#: How a call is weighed in the subscription's room (models/usage_budget.py tier_of), most pressing first.
TIERS = ("foreground", "important", "background", "optional")


def _since(hours: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=max(1, int(hours or 1)))).isoformat()


def _rows(db: Any, since: str) -> List[Dict[str, Any]]:
    """Every call since `since`, summed by what it was for - its task, who started it, the module it was made for, and
    the run and project it was made in (where it said) - with what it read (the cache's reads among it), wrote and
    cost. An older table without the run's columns is read without them."""
    # The tokens: what was read however it was got - the cache's reads and writes too - and written, as the Debugger's
    # charts count them (the user, 2026-12-15); the stored `total_tokens` leaves the cache out.
    from .observability.model_calls import INPUT_SQL, TOTAL_SQL
    figures = (f"COUNT(*) AS calls, COALESCE(SUM({TOTAL_SQL}), 0) AS tokens, "
               f"COALESCE(SUM({INPUT_SQL}), 0) AS input, "
               f"COALESCE(SUM(COALESCE(cached_input_tokens, 0)), 0) AS cached, "
               f"COALESCE(SUM(output_tokens), 0) AS output, "
               f"COALESCE(SUM(estimated_cost), 0) AS cost")
    base = ("task, COALESCE(by_user, 0) AS by_user, COALESCE(module, '') AS module")
    group = "task, COALESCE(by_user, 0), COALESCE(module, '')"
    for extra, extra_group in ((", COALESCE(run, '') AS run, COALESCE(project, '') AS project",
                                ", COALESCE(run, ''), COALESCE(project, '')"), ("", "")):
        try:
            return [dict(row) for row in db.query(
                f"SELECT {base}{extra}, {figures} FROM model_calls WHERE created_at >= ? "
                f"GROUP BY {group}{extra_group}", (since,))]
        except Exception:
            continue
    return []


def _empty() -> Dict[str, Any]:
    return {"calls": 0, "total_tokens": 0, "input_tokens": 0, "cached_tokens": 0, "output_tokens": 0,
            "estimated_cost": 0.0}


def _add(into: Dict[str, Any], row: Dict[str, Any]) -> None:
    into["calls"] += int(row.get("calls") or 0)
    into["total_tokens"] += int(row.get("tokens") or 0)
    into["input_tokens"] += int(row.get("input") or 0)
    into["cached_tokens"] += int(row.get("cached") or 0)
    into["output_tokens"] += int(row.get("output") or 0)
    into["estimated_cost"] = round(into["estimated_cost"] + float(row.get("cost") or 0), 6)


def shares(db: Any, hours: int = 72) -> Dict[str, Dict[str, Any]]:
    """What each class spent in the last `hours` - calls, tokens, what was read (the cache's reads among it) and
    written, the estimated cost - and its share of what every function that runs by itself spent ("of_automatic"),
    and of everything ("of_all"), the user's own work too. By cost; where nothing has a cost (a subscription that is
    not billed by the token), by tokens."""
    out: Dict[str, Dict[str, Any]] = {}
    for row in _rows(db, _since(hours)):
        _add(out.setdefault(module_of(row["task"], bool(row["by_user"]), row["module"]), _empty()), row)
    by_cost = any(one["estimated_cost"] > 0 for one in out.values())
    measure = "estimated_cost" if by_cost else "total_tokens"
    automatic = sum(one[measure] for key, one in out.items() if not is_manual(key))
    everything = sum(one[measure] for one in out.values())
    for key, one in out.items():
        one["by"] = "cost" if by_cost else "tokens"
        one["of_automatic"] = (round(100.0 * one[measure] / automatic, 1)
                               if automatic and not is_manual(key) else 0.0)
        one["of_all"] = round(100.0 * one[measure] / everything, 1) if everything else 0.0
    return out


def tiers_of(key: str) -> List[str]:
    """The tiers a class's calls are weighed in (models/usage_budget.py tier_of), from every task it counts."""
    from ..models.usage_budget import tier_of
    held = {tier_of(task) for task, one in TASK_MODULE.items() if one == key}
    return [tier for tier in TIERS if tier in held]


#: EACH FEATURE'S OWN LINE UNDER ITS CLASS (the user, 2026-12-03: "包括之前新加的一些功能，也要加token使用记录"): a call's
#: task said as the feature it is for; one not named here said by its task's own words (`feature_name`).
FEATURES = {
    "agent_instruction": "Answers in the chat", "chat_fast": "Quick answers", "search_query": "Search words written", "chat_goes_on": "Which messages go together", "chat_followup": "Follow-ups",
    "screen_steps": "Work on your screen", "chat_command": "Commands checked before they run", "chat_browser": "Browser steps checked before they are taken", "chat_after_answer": "What you said, kept where it belongs",
    "chat_digest": "The chat's digest", "chat_summary_point": "The conversation's summary",
    "chat_history_summary": "The conversation's summary", "chat_picture_summary": "Pictures in the chat",
    "event_thread": "A card's thread",
    "instruction_chat": "Answers", "instruction_update": "Its notes after an update",
    "instruction_screen": "Shown on your screen",
    "notify_model": "Notifications decided", "notify_model_check": "Notifications checked",
    "notify_done_check": "Whether a thing is done", "notify_model_summary": "The report's summaries",
    "work_step": "The work step", "hanging_check": "The waiting check",
    "judgment_look": "Looks at your screen", "judgment_recommendation": "Recommendations",
    "judgment_morning_news": "Morning news", "judgment_recheck": "Judgments looked at again",
    "heartbeat:step_state": "The screen read into states", "heartbeat:step_notify": "Reminders (deleted)",
    "heartbeat:step_people": "The people step", "state_heartbeat": "Tasks and projects",
    "brief the user": "Briefings", "judge whether to brief": "Whether to brief",
    "growth_evaluation": "The day's evaluation",
    "reflection_scenes": "The day's scenes", "reflection_week_scenes": "The week's scenes",
    "reflection_week": "The weekly portrait", "reflection_day": "The portrait of the day",
    "reflection_people": "The people's lines", "reflection_bring_up": "What to bring up",
    "reflection_sort": "The hours' things set out",
    "reflection_sort_settle": "The unsure things looked up",
    "reflection_find": "Lessons found", "reflection_edit": "Rules written", "reflection_plan": "Lessons placed",
    "reflection_wander_pick": "Things picked for the wander",
    "reflection_wander_translate": "Things translated for the wander",
    "reflection_wander_small": "The wander's records read", "reflection_wander_review": "The wander's finds reviewed",
    "work_cold_start": "A new work's start", "agent_chat_open": "Chats started",
    "search_tuning": "Searches looked at", "search_tuning_apply": "Searches shortened",
}


def feature_name(task: str) -> str:
    """A call's feature, said plainly (FEATURES), else its task's words."""
    task = str(task or "")
    if task in FEATURES:
        return FEATURES[task]
    base = task.split(":", 1)[0] if not task.startswith("heartbeat:") else task
    if base in FEATURES:
        return FEATURES[base]
    words = task.replace("heartbeat:", "").replace("_", " ").replace(":", " - ").strip()
    return words[:1].upper() + words[1:] if words else "Other"


def _cause(task: str) -> str:
    """A Play call's cause, said plainly: "room (grown)" for "play_world_room:grown", "conceive" for its task alone."""
    base, _, cause = str(task or "").partition(":")
    base = base[len("play_world_"):] if base.startswith("play_world_") else base
    base = base.replace("_", " ").strip() or "play"
    return f"{base} ({cause})" if cause else base


def by_class(db: Any, hours: int = 168, config: Any = None, runs: Optional[Dict[str, str]] = None,
             titles: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """THE USAGE PANEL, PER CLASS (the user, 2026-11-22, the redesign's section 39: "the usage panel shows calls / in /
    cache-read / out / cost / tier per class"; "work sessions ALSO per project"): every class in the pipeline's order -
    its calls, what it read (`input_tokens`, the cache's reads among it: `cached_tokens`), what it wrote, the estimated
    cost, and the tiers its calls were weighed in; Work sessions per project (`runs`: each run's project, the work
    stage's sessions; `titles`: each project's name), Play by cause. What the user ran of a class with a button is
    the class's. The new pipeline's classes always; an old one only when it spent something."""
    from ..models.usage_budget import tier_of
    classes: Dict[str, Dict[str, Any]] = {}
    seen_tiers: Dict[str, Dict[str, int]] = {}
    parts: Dict[str, Dict[str, Dict[str, Any]]] = {}
    runs, titles = dict(runs or {}), dict(titles or {})
    total = _empty()
    for row in _rows(db, _since(hours)):
        key = module_of(row["task"], bool(row["by_user"]), row["module"])
        key = key[:-len(BY_YOU)] if key.endswith(BY_YOU) else key
        _add(classes.setdefault(key, _empty()), row)
        _add(total, row)
        tiers = seen_tiers.setdefault(key, {})
        tiers[tier_of(row["task"])] = tiers.get(tier_of(row["task"]), 0) + int(row.get("calls") or 0)
        one = CLASS_BY_KEY.get(key) or {}
        if one.get("parts_by") == "project":
            project = str(row.get("project") or "") or runs.get(str(row.get("run") or ""), "")
            if project:
                part, name = "project:" + project, titles.get(project) or project
            elif str(row["task"]) in ("work_small_batch", "work_small_reference"):
                part, name = "small", "The small items, together"
            else:
                part, name = "unknown", "Not known to be one project's"
            mine = parts.setdefault(key, {}).setdefault(part, dict(_empty(), key=part, name=name))
            _add(mine, row)
        elif one.get("parts_by") == "cause":
            part = str(row["task"])
            mine = parts.setdefault(key, {}).setdefault(part, dict(_empty(), key=part, name=_cause(part)))
            _add(mine, row)
        else:
            name = feature_name(row["task"])           # BY FEATURE (2026-12-03), one line a feature
            mine = parts.setdefault(key, {}).setdefault("feature:" + name, dict(_empty(), key="feature:" + name,
                                                                                name=name))
            _add(mine, row)
    out: List[Dict[str, Any]] = []
    known = [one["key"] for one in CLASSES]
    extra = sorted(key for key in classes if key not in known)
    for key in known + extra:
        one = CLASS_BY_KEY.get(key) or {"key": key, "kind": "unnamed"}
        spent = classes.get(key)
        if spent is None and one["kind"] not in ("always", "switch"):
            continue                        # an old one, only when it spent something
        spent = spent or _empty()
        held = seen_tiers.get(key) or {}
        row = dict(spent, key=key, name=module_name(key), kind=one["kind"],
                   tiers=[tier for tier in TIERS if held.get(tier)] or (tiers_of(key) if key in known else []),
                   on=class_on(config, key) if config is not None else True,
                   switch=BY_KEY[key]["setting"] if one["kind"] == "switch" else "",
                   parts_by=one.get("parts_by", "") or ("feature" if len(parts.get(key, {})) > 1 else ""))
        if row["parts_by"]:
            row["parts"] = sorted(parts.get(key, {}).values(),
                                  key=lambda part: (part["key"] in ("small", "unknown"),
                                                    -float(part["estimated_cost"]), -int(part["input_tokens"])))
        out.append(row)
    return {"hours": int(hours), "classes": out, "total": total}


def _together(parts: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Several of what was spent, as one."""
    out: Dict[str, Any] = {"calls": 0, "total_tokens": 0, "estimated_cost": 0.0,
                           "of_automatic": 0.0, "of_all": 0.0}
    for one in parts:
        out["calls"] += int(one.get("calls") or 0)
        out["total_tokens"] += int(one.get("total_tokens") or 0)
        out["estimated_cost"] = round(out["estimated_cost"] + float(one.get("estimated_cost") or 0), 6)
        out["of_all"] = round(out["of_all"] + float(one.get("of_all") or 0), 1)
        out["by"] = one.get("by", out.get("by"))
    return out


def described(config: Any, usage: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """SETTINGS > MODULES: the six that can be turned off, each with what it does, what turning it off means and what
    it spent lately; the ones always on, listed as such with what they do and spent; what the user started."""
    def spent(key: str) -> Dict[str, Any]:
        return usage.get(key) or {"calls": 0, "total_tokens": 0, "estimated_cost": 0.0}
    shown = set(SWITCHES) | set(ALWAYS_ON_KEYS)
    return {# EXACTLY THE SIX SWITCHES (the user, 2026-11-22, the redesign's section 40). `on`: its own switch, as its
            # box shows it.
            "modules": [dict(BY_KEY[key], enabled=enabled(config, key), on=own_switch(config, key),
                             spent=spent(key)) for key in SWITCHES],
            # ALWAYS ON, NO SWITCH ("ALL OTHERS CANNOT be turned off") - the main chat said as what the user starts.
            "always_on": [dict(one, enabled=True, manual=is_manual(one["key"]), spent=spent(one["key"]))
                          for one in ALWAYS_ON],
            # The old switches, kept as settings and no longer shown - and why (FORCED_ON: read as on).
            "hidden": [{"key": one["key"], "name": one["name"], "setting": one["setting"], "why": one.get("hidden", ""),
                        "read_as_on": one["key"] in FORCED_ON} for one in MODULES if one["key"] not in SWITCHES],
            # What the user started, all of it but the main chat (listed with what is always on) - and each kind of it
            # apart: their work, scheduled tasks, lessons, Experience learned, and the functions they ran with a button.
            "manual": _together([one for key, one in usage.items() if is_manual(key) and key not in shown]),
            "manual_parts": sorted(
                [dict(spent(key), key=key, name=module_name(key))
                 for key in usage if is_manual(key) and key not in shown],
                key=lambda one: (-float(one.get("estimated_cost") or 0),
                                 -int(one.get("total_tokens") or 0))),
            # What spent by itself and is none of these: the old ones while their code runs (the information queue's,
            # the day's plan's), the features taken out (the Monitor's among them), the agent heartbeat from before its
            # steps were counted apart - shown, so the shares add up.
            "unassigned": [dict(one, key=key, name=module_name(key)) for key, one in sorted(usage.items())
                           if key not in shown and not is_manual(key)],
            # For the token chart, to tell each call's class.
            "task_modules": dict(TASK_MODULE), "manual_tasks": list(MANUAL_TASKS),
            "names": dict(NAMES)}


__all__ = ["MODULES", "AGENT_HEARTBEAT", "ALWAYS_ON", "ALWAYS_ON_KEYS", "TASK_MODULE", "MANUAL_KEYS", "MANUAL_GROUPS", "BY_YOU",
           "module_of", "module_name", "is_manual", "enabled", "described", "BY_KEY", "CLASSES", "CLASS_BY_KEY",
           "KEY_CLASS", "SWITCHES", "FORCED_ON", "class_on", "by_class", "tiers_of", "TIERS",
           "NAMES", "own_switch", "STARTED_BY_SOURCE", "shares"]
