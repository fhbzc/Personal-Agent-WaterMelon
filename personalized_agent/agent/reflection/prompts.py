"""THE REFLECTION'S PROMPTS, as the trials that chose them had them (2026-12-20; the user: "reflection按照C5版本替换"):
- the SCENES (trial F, on the small model: "summary 场景 ... 用小模型做");
- the PORTRAIT, weekly and daily (trial C3 - who the user is first, long: "你可以让他写长点吧" - written from the
  scenes alone, as trial C4 had it: no tidy step between);
- THE PEOPLE, a line and a paragraph each (trial C4: "一句话summary + 一段话，每次是2个都更新"; trial C5: their character,
  what is open with them, guesses: "你应该允许模型对信息进行推测和猜想");
- THE THINGS TO BRING UP (trial P2: "我觉得你的haiku也能看到state, （和你想说的事情)"; "想说的事情是每天固定的，因为是
  reflection加的").
Each built the way the trial built it - the earlier prompt and the same replacements, checked to have taken - so the
words are the trial's own."""

from __future__ import annotations

# -- the scenes (trial F's prompt_f.SCENE_PROMPT) --------------------------------------------------------------------
SCENE_PROMPT = """You are building the user's personal agent's own structure of what it knows. Below are candidate groups of \
the user's records. A "c" group ended up together when the records were grouped mechanically by how they are linked \
(similar words, the same time, the same window or chat, the same person or matter); the grouping does not say why, \
and some groups are coincidences. A "u" group is records the agent itself used together for one task. A record may \
itself be an entity the agent wrote earlier from other records.

For each group, look at all its records TOGETHER and write the SCENE they tell: what happened - one episode or \
matter told whole: who, what, when, how it stood or ended, what is still owed or comes next. It is a better record \
than any one member, for the agent to find later. Write scenes only: what the scenes say about the user is written \
later, from all of them together. A group may give one scene, several, or nothing.

Each scene:
- title: one short line.
- insight: what happened, in one or two sentences, with its dates and the user's local times.
- members: the records it rests on, at least two.
- chat: if it is worth the agent bringing up with the user in a chat it starts itself, when and how, in one line; \
else "".

Rules:
- Do not restate the members one by one.
- A group that shows nothing beyond its members, or is a coincidence of time: leave it out of the answer.
- Like the agent's other records, write in English, keep names as they are written, and use the user's local times.

Answer with JSON only, no other text:
{"results": [{"group": "<c1 / u1 ...>", "entities": [{"level": "scene", "title": "...", "insight": "...", \
"people": ["<names>"], "matters": ["<short>"], "members": ["m1", "m4", ...], "chat": ""}]}]}

"""

# -- the portrait (trial C3's para_chain3.py, as trial C4's para_chain4.py turned it to the scenes) --------------------
#: LONGER, ITS GUESSES ITS OWN TO KEEP, CHANGE OR DROP (the user, 2026-12-22: "image其实可以写长一点"; "你就当做是对的，有否定
#: 证据再reject" - then, the guesses only growing when only a refuted or a past one could go: "让模型自己可以选择修改/删除/增加
#: 猜测"; which came true not said: "不需要写明吧，他就包括就行了"); guesses from what they buy, who they talk to, how they sound; "引导他有现实世界的感受" - what small
#: things put together say of their health and life). Each guess is said as one, with what it rests on - whether to take it as
#: true is the reader's own judgement ("prompt里不需要说什么猜的不要当事实，你告诉他猜的就行了").
#: IN SEVEN PARTS, ITS GUESSES READ MORE THAN ONE WAY (trials C7, C8; the user, 2026-12-22: "你说的话当作"你选择表现出来的"，
#: 结合性格和处境去猜背后的意思"; "这样对我的侧写应该有几个dimension ... 这个有没有更systematic的方法" - the three layers: traits;
#: what matters, touches them and how they cope, with how they tend to react; the chapter of life they are in - and "比如
#: 让模型对一个猜想能猜好几个direction"; "这些都可以，改吧"). Replayed on 12-20 and 12-21: about 4,600-5,000 words (was 2,600).
#: THEIR CIRCLES (the user, 2026-12-23: "圈子在reflection里写"; of writing them into the portrait, no call of their own: "A"):
#: asked where to eat with a group, the chat answered from the friends' past dinners only when a trial put a write-up of
#: the group in front of it - its own searches looked at the last two days. The weekly piece writes them whole from the
#: 30 days' scenes, each day's keeps every time together and adds the day's.
WHAT = ("a long piece of prose (about 3,000 to 5,000 words - take the room it needs - in English, in paragraphs, "
        "no lists), under these plain headings, in this order. WHO THEY ARE: their lasting traits - how open to "
        "the new, how careful and thorough, how outgoing, how warm or sharp with people, how steady under strain "
        "- each where it shows and where it does not, with one or two things seen that show it, and no type "
        "labels. WHAT MATTERS TO THEM AND WHAT TOUCHES THEM: what drives them and what they need - to decide for "
        "themselves, to be good at what they do, to be close to people - what they value, what hurts, annoys or "
        "worries them and what lifts them, and how they deal with it when something does. HOW THEY TEND TO REACT:"
        " in what kind of situation they are likely to feel or do what, as the agent has seen it; and how what "
        "they say stands to what they mean. What they say and write is what they chose to show: read it with who "
        "they are and what was happening, and say what likely lies behind it. Where a moment may have meant more "
        "to them than it showed, or less, give more than one reading - the two or three ways it may have gone for"
        " them, what each rests on and which seems likelier - rather than settling on one. THEIR RHYTHM AND "
        "HABITS: how their days and weeks go - when they work, rest, eat and sleep, what they turn to between "
        "things - as far as can be seen. THEIR TASTES AND INTERESTS: what they like, how deep it goes, and where "
        "it has been moving. WHERE THEY ARE IN LIFE: where they come from as far as is known, the chapter they "
        "are in now, its pressures and hopes; how they have been lately - their state and mood, and where it "
        "comes from; and the few big matters on their mind now, one sentence each - what it is, how they stand to"
        " it, what holds it - with no dates, amounts or step-by-step progress, which are looked up in the records"
        " when needed. THE PEOPLE AROUND THEM: each, and how they stand with them. THEIR CIRCLES: each group of "
        "people they spend time or talk with together - a group chat, a lab, friends who keep turning up together - "
        "who is in it and how the user stands in it; what they have done together before, each time with when, "
        "where, who came and what came of it (how it went, what was said of it after); the circle's ways - how "
        "they choose, pay and get there, who arranges and who drives - and its tastes; and what is being planned "
        "or is open in it now. WHAT THE AGENT GUESSES: each "
        "said as a guess, with what it rests on; where it could go more than one way, its two or three readings "
        "and which seems likelier. Guess as a perceptive friend would of their life off the screen: put small "
        "things together - what they bought, booked or looked up, who they talk to more or less, how their words "
        "sound - into what these say of their body and health, home and family, money, plans and feelings (a "
        "cough medicine bought, a clinic booked and fewer late nights: they may be unwell); how what happened to "
        "them lately may have landed, given who they are; and what they may want, feel or do next. Say what was "
        "seen and what is only likely. Write the piece only.")
_WEEK_C3 = ("You write the agent's weekly picture of its user, at its weekly review. You are given all the high-level "
            "memories the agent now holds - patterns and guesses, each dated, the later ones newer - and last week's piece "
            "when there is one. Write " + WHAT + " The part on who they are is written here, at the weekly review, and "
            "kept through the week. Their circles are written whole here: every time they did something together "
            "that the memories show, and those last week's piece had that the memories no longer reach. Where "
            "memories disagree, the later one stands.")
_DAY_C3 = ("You write the agent's picture of its user as it stands today, for the agent's main chat to read before "
           "every answer. You are given yesterday's piece, this week's piece (written at the weekly review from all "
           "the agent's long-term memories) and today's new memories (scenes, patterns and guesses written from "
           "today's records). Write today's piece: keep what this week's piece says of who they are, unless today's "
           "scenes plainly contradict it; bring the rest up to today; go through what yesterday's piece said of how "
           "they tend to react and what it guessed, and keep, change, merge or drop each as you judge - of a guess "
           "read more than one way, let one reading win as the days bring more, keep them open, or drop one - and "
           "add new ones; of their circles, keep every time together that yesterday's piece or this week's has, and "
           "add today's. Write " + WHAT)
WEEK_SYS = _WEEK_C3.replace(
    "all the high-level memories the agent now holds - patterns and guesses, each dated, the later ones newer -",
    "the scenes the agent wrote at this weekly review from the last 30 days of the user's records - each a matter, a "
    "stretch of time, what was seen -")
DAY_SYS = _DAY_C3.replace(
    "today's new memories (scenes, patterns and guesses written from today's records)",
    "today's scenes (written from today's records - each a matter, a stretch of time, what was seen)")
assert WEEK_SYS != _WEEK_C3 and DAY_SYS != _DAY_C3

# -- the people (trial C4's person_chain.py, as trial C5's person_chain2.py changed it) --------------------------------
_PEOPLE_C4 = (
    "You keep the agent's notes on the people around its user, for its chat and work to read whenever one of them comes "
    "up. For each person you are given: their contact card (what the agent's contacts hold of them now, written before "
    "by another step, from what it saw then); the line and the paragraph the agent last wrote of them, with when, if "
    "any; and {what}. Write for each person, both every time:\n"
    "- \"line\": one sentence - who they are to the user and how things stand between them now.\n"
    "- \"paragraph\": a paragraph of prose (about 120 to 300 words, English) on how they stand with the user: how they "
    "know each other and since when, what the person is to the user, how they deal with each other - tone, how often, "
    "where - what is open between them now (promised, owed, waited on, asked of either), any friction or warmth, how "
    "the user seems to feel about them, and what may come next between them. Keep from the last paragraph what still "
    "holds, bring it up to today, and drop what the new records show is no longer so. Say what was seen and what is "
    "only likely. Write only from what is given.\n"
    "Answer with JSON only: {{\"people\": [{{\"id\": \"<their id>\", \"line\": \"...\", \"paragraph\": \"...\"}}]}}, one entry for "
    "each person given.")
PEOPLE_SYS = _PEOPLE_C4.replace(
    "and {what}. Write for each person, both every time:",
    "{what}; and the promises, asks and waits between them and the user from the last 30 days, each with the status of "
    "the to-do it became as of now. Write for each person, both every time:").replace(
    "and what may come next between them. Keep from the last paragraph",
    "and what may come next between them; what is still open between them and due - say it plainly, so the user can be "
    "reminded. Say too who the person is as a person - their character and temperament, how they talk and deal with "
    "others, what they care about, how they react - each with a thing seen that shows it. You may guess beyond what the "
    "records say - how the user really feels about them, whether the user is drawn to them, what lies under how they "
    "stand, what each may want of the other - each said as a guess, with what it rests on. Keep from the last paragraph").replace(
    "a paragraph of prose (about 120 to 300 words, English)", "a paragraph of prose (about 200 to 400 words, English)").replace(
    "Say what was seen and what is only likely. Write only from what is given.",
    "Say what was seen and what is only likely or guessed. Build only on what is given.")
assert (PEOPLE_SYS.count("each with the status") == 1 and "drawn to them" in PEOPLE_SYS and "200 to 400" in PEOPLE_SYS
        and "only likely or guessed" in PEOPLE_SYS)
PEOPLE_DAY_WHAT = ("today's scenes that name them (written from today's records - each a matter, a stretch of time, what "
                   "was seen)")
PEOPLE_WEEK_WHAT = ("the scenes that name them from the agent's weekly review of the last 30 days of the user's records "
                    "(each a matter, a stretch of time, what was seen)")

# -- the things to bring up (trial P2's proactive2.AGENDA_SYS) --------------------------------------------------------
BRING_UP_SYS = ("You are the agent's daily review. From what the agent now knows of its user - its picture of them, written "
                "this morning; how it stands with each person around them; what is open with each - write WHAT IT MEANS TO "
                "BRING UP with the user, of its own, in its side-panel chats over the coming days, at a good moment: "
                "reminders of what is due or slipping with a person or a matter; a guess of its own worth checking with them; "
                "a question worth asking them; something it thinks they would want to know or think of. Only what the user "
                "would welcome - kind, useful, true to who they are; never what they already have in hand. For each: \"name\" "
                "(topic-<a few words>), \"what\" (what to say, in a sentence or two), \"why\" (why it matters to them, from what "
                "is known), \"when\" (the moment it suits), \"until\" (a date after which it is not worth saying), \"people\" "
                "(the ids of the people in it). Answer with JSON only: {\"bring_up\": [...]} - five to fifteen.")

__all__ = ["SCENE_PROMPT", "WHAT", "WEEK_SYS", "DAY_SYS", "PEOPLE_SYS", "PEOPLE_DAY_WHAT", "PEOPLE_WEEK_WHAT",
           "BRING_UP_SYS"]
