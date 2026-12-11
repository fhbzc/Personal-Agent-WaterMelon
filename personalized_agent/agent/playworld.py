"""THE PLAY VIEW'S WORLD - the agent's picture of the user's life, as a place to walk in (the user, 2026-11-17: "切换到一个
play view之后，你的agent会根据他对你的理解和看法，生成不同的场景（是你经历的事情），但是到某个位置就会有你当时的activity的图片显示
出来。比如一开始生成的一个你家，然后随着你经历越来越多，你扩展生成的空间也越来越多"; "本质上是agent根据用户经历，结合自己想象生成的
世界。这个世界是incremental的"; "agent生成的物品，也要写上agent对用户的感受，比如为什么生成这个"; "每个物品生成的日期，每个地盘扩展的
日期都要记录").

The model chooses WHAT is there - which rooms, which things in them, each with its reason and what the agent feels of
the user in it, and which of the user's pictures hangs where - from a fixed list of kinds; WHERE it goes is laid out
here, the same each time, on a grid: one room per cell, roads between, home in the middle. It only grows: rooms are
added, a room grown larger when it is full, things added - never redrawn, so a place the user knows stays as it was.
Every room, thing and growth says when it was made. The look is the page's (api/web/play.js): one tile set (Kenney's
Roguelike packs, CC0), one palette.

Kept as JSON beside the application's data (`folder`/world.json); the pictures of things - small copies of the user's
chat pictures - beside it, kept as long as the thing is (the user's say: the play view's own, apart from the eight days
a chat picture is kept). The user's data ("已经生成好的世界纪录是会作为用户数据保存的"): never tidied away.

CAUGHT UP A PART AT A TIME ("新安装的用户，会根据他已有的数据开始画（一次性画一部分，逐步catch up the most recent progress)"):
the world remembers the day it has been drawn up to; each growth draws the next STEP_DAYS of what the user lived (from
the earliest kept, at most BACK_DAYS ago) - often while behind, once a day when caught up. Each thing says when it was
made and the days it comes from.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import logging
import re
import shutil
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from ..models.base import ModelRequest
from ..common.languages import in_language
from . import playplaces as places
from . import playregions as regions

log = logging.getLogger(__name__)

from . import playcatalogue as catalogue
from . import playgreat as great
from . import playshapes as shapes
from . import playfind
from . import playmade as made_lib
from . import playpieces as pieces
from . import playwidgets as widgets
from . import playmuse as muse
from . import playtrees
from . import playkeepsakes as keepsakes
from ..common.times import shown as time_shown
TASK = "play_world_grow"
#: The search before it: what the model wants to know, looked up in the agent's own records.
TASK_LOOK = "play_world_look"
#: Things compared by their pictures before one is chosen (agent/playcatalogue.py).
TASK_PICK = "play_world_pick"
#: Each project conceived first, in a call of its own; built after.
TASK_CONCEIVE = "play_world_conceive"
CONCEIVE_SYSTEM = """You keep a small world that pictures the user's life. Before anything is built for their projects, \
CONCEIVE each one as an artist would: what its name, its work and its feeling call up - a metaphor carried all the way \
through, so its ground is unmistakably it. Three ways to find it (the user's examples), often woven together: BY ITS \
NAME - a project called Watermelon is fruit, a melon patch, a farm; BY ITS SCENE - a project of videos on the water is \
the water itself, boats and piers; BY ITS TIME - making dumplings at the Spring Festival is the Spring Festival, red \
lanterns and a family table. WaterMelon is not a room with its name on the floor: it is a melon farm estate - the \
farmhouse its studio, the melon fields where its versions ripen, a seed vault for its releases, a stall by the road \
where its users come, a water tower for its servers.

FIRST, WHICH TASKS ARE ONE PROJECT (the user: "personal agent其实和watermelon是同一个task, 你的model要能够认出来"): \
tasks ("tasks_now", and those drawn before, "drawn_before") that are parts of one piece of work - the same product by \
two names, its building and its release, its paper and its talk - are ONE project; their grounds stand together, a \
block each. Projects kept before ("projects_so_far") keep their tasks, more joined to them as they come. A task of its \
own is a project of one.
THEN EACH BLOCK ON ITS OWN, by its own name (the user: "西瓜想到瓜田，personal agent想到机器人"), as above; one with a \
concept keeps it - grow the same idea further - unless its life has truly changed. Small tasks ("small_tasks") grouped \
into one scene are conceived as one block, under the first of them.
LAST, THE PROJECT'S CONCEPTS JOINED (the user: "最终进行summary of conception, 形成一个机器+农作物的联合imagination"): \
one imagination its blocks all belong to - a farm worked by robots, machines among the melon rows - so the blocks \
read as one estate.
Answer with only JSON: {{"projects": [{{"name": "<the project's name>", "tasks": ["<task id>", ...], "summary": "<the \
joined imagination, at most 3 sentences>", "blocks": [{{"task": "<task id>", "name": "<this block's own name>", \
"associations": ["<a word or two>", ...up to 8], "idea": "<its whole scene, at most 3 sentences>", "parts": ["<a part \
and what of the project it is, one short sentence>", ...up to 10], "fill": ["<a kind of thing that fills its open \
ground>", ...up to 8]}}]}}]}}. The kinds for "fill": {kinds}."""
#: The projects kept, and how many tasks they may be told of from before.
PROJECTS_MOST, DRAWN_BEFORE_MOST = 12, 30
#: The themes chosen first, their things given after (agent/playcatalogue.py theme_tree).
TASK_THEMES = "play_world_themes"
THEMES_MOST = 4
THEMES_SYSTEM = """You keep a small world that pictures the user's life, and are about to grow it from these days. \
Its things come in themes, the themes in groups ("THEMES": group -> theme -> what it is). Choose the themes - at most \
{most} - whose things this growth may want: what these days were, the lands the world has, a festival or a season they \
lived, a place's style. You will be given the things of those you choose. HOW OFTEN EACH WAS CHOSEN BEFORE is given \
("themes_used_before"; one not there was never chosen): where these days allow, choose those used least - never \
used best - so the world keeps finding new things (the user, 2026-11-20: "主题的选择也尽可能选没用过的主题"). Answer \
with only JSON: {{"themes": ["<theme>", ...]}}."""
PICK_SYSTEM = """You are growing a small world that pictures the user's life, and asked to see some things side by side \
before choosing. For each choice below you are shown its candidates in one picture, each with its id under it, and told \
what the thing is for. Choose the one that looks most right for it - its look, its colours, how it would sit in that \
place. Answer with only JSON: {{"picks": {{"<choice number>": "<the id you chose>"}}}}."""
LOOK_SYSTEM = """You keep a small world that pictures the user's life, and are about to grow it from these days. \
Before you do, you may look things up in what the agent itself has kept of them - its chats with them, its memory \
notes, what they read, what it saw them doing, their tasks, projects, to-dos and calendar. Ask at most {most} short \
searches (a few telling words each, in the language the records are likely in) that would let you draw these days \
truer and finer - a project's outcome, a place they went, something they kept coming back to.
Answer with only JSON: {{"look_up": ["...", "..."]}} - an empty list when you need nothing."""
#: The kinds of room, each with its floor - the model chooses among these only.
ZONE_KINDS: Dict[str, Dict[str, Any]] = {
    "home": {"floor": "wood"}, "study": {"floor": "stone"}, "library": {"floor": "wood"},
    "screening": {"floor": "stone"}, "cafe": {"floor": "tiles"}, "studio": {"floor": "wood"},
    "station": {"floor": "tiles"}, "garden": {"floor": "grass", "outdoor": True},
    # A LINE'S STATION, ITS OWN GROUND (2026-11-20: "还要有大的火车站，地铁站，飞机场之类。（好几格的那种）"): open ground the
    # station - a great piece - stands on (_stations).
    "terminal": {"floor": "paving", "outdoor": True},
    # A CITY'S OWN BUILDINGS (2026-11-20: "商场，公寓，摩天大楼，医院，警察局，消防局"): the ground each stands on (_civic).
    "civic": {"floor": "paving", "outdoor": True},
    # Open places (agent/playplaces.py): a park, a pool, a courtyard, a terrace.
    "park": {"floor": "grass", "outdoor": True}, "pool": {"floor": "paving", "outdoor": True},
    "courtyard": {"floor": "cobble", "outdoor": True}, "terrace": {"floor": "bridge", "outdoor": True},
    # Nature's (agent/playplaces.py NATURAL): a lake with an islet, a waterfall, a fountain plaza, a grove, a meadow.
    "lake": {"floor": "grass", "outdoor": True}, "waterfall": {"floor": "rock", "outdoor": True},
    "plaza": {"floor": "paving", "outdoor": True}, "grove": {"floor": "grass2", "outdoor": True},
    "meadow": {"floor": "grass", "outdoor": True},
    # Heights (2026-11-17: "雪山，火山口，高峰"): a snowy mountain, a volcano's crater, a high peak.
    "mountain": {"floor": "grass", "outdoor": True}, "volcano": {"floor": "rock", "outdoor": True},
    "peak": {"floor": "grass", "outdoor": True},
    # Fun and wonder (2026-11-17: "水族馆主题"; "海底隧道，过山车，游乐场主题"; "衰败墓园"; "植物园"): an aquarium, a glass way
    # through the sea, a roller coaster, a fairground, a cemetery, a greenhouse.
    "aquarium": {"floor": "tiles"}, "greenhouse": {"floor": "grass"},
    # Where people work, learn and live (2026-11-17: "学校教学楼，实验室，办公场所，公寓里等").
    "classroom": {"floor": "wood"}, "lab": {"floor": "tiles"}, "office": {"floor": "tiles"}, "apartment": {"floor": "wood"},
    "lecture_hall": {"floor": "wood"},
    "sea_tunnel": {"floor": "water", "outdoor": True}, "roller_coaster": {"floor": "grass", "outdoor": True},
    "funfair": {"floor": "paving", "outdoor": True}, "cemetery": {"floor": "grass", "outdoor": True},
    # A PROJECT'S GROUND (agent/playworld.py PlayWorld._plots): as large as its time, its places and its scenes in it.
    "estate": {"floor": "grass", "outdoor": True},
}
#: A PROJECT'S PLOT AS LARGE AS ITS TIME: its tiles PLOT_TILES * hours ** PLOT_POWER (an hour about 140, ten about 790,
#: fifty about 2,600, 160 about 6,300); wider than a third of a region it is a DISTRICT - a region of its own.
PLOT_TILES, PLOT_POWER, PLOT_LEAST, DISTRICT_PART = 140, 0.75, 12, 0.6
#: How thickly a plot's open ground is filled with its scenes: a thing for each this many free tiles, at most
#: PLOT_FILL_MOST at a time.
PLOT_FILL_TILES, PLOT_FILL_MOST = 7, 120
#: Arrangements (many of one thing, one design) applied in a growth, and the most of one.
MOST_ARRANGED, ARRANGED_MOST = 8, 60
PATTERNS = ("rows", "grid", "line", "ring", "border", "cluster", "picture")
#: A picture laid in things: its most rows and letters a row, and the most tiles it lays.
PICTURE_SIDE, PICTURE_MOST = 40, 900
#: The days kept of each task (its ties); the days two must share for a line to run between their lands; the most
#: lines; how many region cells a district may spread to, across and down.
DAYS_KEPT, COMMUTE_DAYS, COMMUTES_MOST, SPREAD_MOST = 400, 5, 3, 3
#: Places only the code makes - never offered to the model as a kind (a line's station ground, _stations).
CODE_KINDS = ("terminal", "civic")
#: The most stops on one place's way through (PlayWorld.routes).
ROUTE_STOPS_MOST = 40
#: How much ground a great ground has round its places' floors, when it is laid on free ground (_great_free).
GREAT_ROOM_ROUND = 2.2
#: What a land opened for a place grown too large keeps of the land it began in (_district).
DISTRICT_THEME = ("scene", "weather", "look", "edges", "animals", "road", "music", "mood", "feeling", "to_them")
#: How tied two lands must be (their time on the same days over the larger of their times) to be commuted between;
#: the least tie a task split out of another has with its parent's land; how much larger a ground must grow before
#: its inside is laid again.
COMMUTE_TIE, SPLIT_TIE, RELAY_INSIDE = 0.15, 0.5, 1.4
#: How many tiles above a district's main place are kept for its landmark (api/web/play.js playLandmarkDraw rises
#: about that far).
LANDMARK_ROOM = 12


def plot_size(minutes: float) -> Tuple[int, int]:
    """The plot of a project that took `minutes`: wider than tall, as the land is."""
    import math
    area = PLOT_TILES * max(1.0, minutes / 60) ** PLOT_POWER
    w = max(PLOT_LEAST, int(round(math.sqrt(area * 1.3))))
    return w, max(PLOT_LEAST, int(round(area / w)))


#: How many choices are compared by their pictures in one growth.
MOST_COMPARED = 6
#: The kinds of thing: its size in tiles, and whether it hangs on a wall. "frame" holds one of the user's pictures.
ITEM_KINDS: Dict[str, Dict[str, Any]] = {
    "frame": {"size": (2, 2), "wall": True}, "window": {"size": (1, 1), "wall": True},
    "mirror": {"size": (1, 2), "wall": True},
    "bookshelf": {"size": (1, 2)}, "bookcase": {"size": (2, 2)}, "desk": {"size": (1, 1)}, "table": {"size": (2, 1)},
    "chair": {"size": (1, 1)}, "bed": {"size": (2, 2)}, "wardrobe": {"size": (1, 2)}, "cabinet": {"size": (1, 2)},
    "lamp": {"size": (1, 2)}, "piano": {"size": (2, 1)}, "plant": {"size": (1, 1)}, "kitchen": {"size": (4, 1)},
    "stove": {"size": (1, 1)}, "flowerpot": {"size": (1, 1)}, "tree": {"size": (1, 1)}, "pine": {"size": (1, 1)},
    "bush": {"size": (1, 1)}, "fireplace": {"size": (1, 1)},
    # Finer things (2026-11-17): to sit on, to eat at, to light, to cook with, to play, to keep in; and on the walls.
    "sofa": {"size": (2, 1)}, "armchair": {"size": (1, 1)}, "dining_table": {"size": (2, 2)},
    "candelabra": {"size": (1, 1)}, "candle": {"size": (1, 1)}, "sink": {"size": (1, 1)}, "counter": {"size": (1, 1)},
    "organ": {"size": (1, 2)}, "barrel": {"size": (1, 1)}, "rug": {"size": (3, 2), "under": True},
    "paint": {"size": (1, 1), "under": True},    # a tile of a picture laid in things, painted on the ground
    "wall_torch": {"size": (1, 1), "wall": True}, "painting": {"size": (1, 1), "wall": True},
    "map": {"size": (1, 1), "wall": True}, "tapestry": {"size": (3, 1), "wall": True},
    "portrait": {"size": (1, 2), "wall": True}, "wall_shelf": {"size": (1, 1), "wall": True},
    "shield": {"size": (1, 1), "wall": True},
    # Outdoors: a fountain, a lounger by the pool, a parasol, a statue, a lamp post, a hedge, a flowerbed.
    "fountain": {"size": (3, 3)}, "lounger": {"size": (1, 1)}, "parasol": {"size": (1, 1), "under": True},
    "statue": {"size": (1, 2)}, "lamp_post": {"size": (1, 1)}, "hedge": {"size": (1, 1)},
    "flowerbed": {"size": (1, 1), "under": True},
    # Kenney's Tiny Town and Tiny Dungeon (CC0): a chest, a well, a beehive.
    "chest": {"size": (1, 1)}, "well": {"size": (1, 2)}, "beehive": {"size": (1, 1)},
    # CUSTOMIZED (the user, 2026-11-17: "有customized东西"): one of the task's pictures as a statue on a pedestal, a
    # banner, a poster; or a thing the agent draws itself, pixel by pixel.
    "statue_of": {"size": (1, 2), "picture": True}, "banner": {"size": (1, 2), "wall": True, "picture": True},
    "poster": {"size": (2, 2), "wall": True, "picture": True},
    "pixel_art": {"size": (1, 1), "pixels": (16, 16)}, "pixel_art_large": {"size": (2, 2), "pixels": (32, 32)},
    # A GREAT THING IN FINE GRAIN (the user, 2026-11-18: "你现在这种水族馆设计也太粗粒度了，对这种大的东西，一定要细粒度"): drawn
    # by the agent at the world's own grain - sixteen of its pixels a tile - never a small thing made large.
    "pixel_art_huge": {"size": (4, 4), "pixels": (64, 64)}, "pixel_art_wide": {"size": (6, 3), "pixels": (96, 48)},
    "wall_art": {"size": (2, 1), "wall": True, "pixels": (32, 16)},
    # Living things (Tiny Creatures, CC0): a pet, a robot.
    "cat": {"size": (1, 1)}, "dog": {"size": (1, 1)}, "rabbit": {"size": (1, 1)}, "robot": {"size": (1, 1)},
    # Festivals, fairs, the sea, a graveyard, a garden's (2026-11-17).
    "gravestone": {"size": (1, 1)}, "coffin": {"size": (2, 2)}, "pumpkin": {"size": (1, 1)},
    # MADE TO HANG (drawn by the page, play.js PLAY_HANGINGS): a room's ceiling has more than lanterns.
    "chandelier": {"size": (2, 1), "hangs": True}, "hanging_plant": {"size": (1, 1), "hangs": True},
    "wind_chime": {"size": (1, 1), "hangs": True}, "birdcage": {"size": (1, 1), "hangs": True},
    "mobile": {"size": (1, 1), "hangs": True}, "hanging_cloth": {"size": (1, 2), "hangs": True},
    "crystal_chandelier": {"size": (2, 2), "hangs": True}, "pumpkin_lantern": {"size": (1, 1), "hangs": True},
    "lantern": {"size": (1, 1)}, "firecrackers": {"size": (1, 1)}, "heart": {"size": (1, 1)}, "roses": {"size": (1, 1)},
    "balloons": {"size": (1, 1)}, "present": {"size": (1, 1)}, "xmas_tree": {"size": (1, 1)}, "fish_tank": {"size": (2, 1)},
    "jellyfish": {"size": (1, 1)}, "coral": {"size": (1, 1)}, "ticket_booth": {"size": (2, 2)}, "candy_stand": {"size": (2, 2)},
    "ferris_wheel": {"size": (5, 5)}, "carousel": {"size": (4, 4)}, "coaster_car": {"size": (1, 1)},
    "sunflower": {"size": (1, 1)}, "crops": {"size": (1, 1)},
    "whiteboard": {"size": (2, 1), "wall": True}, "school_desk": {"size": (1, 1)}, "lab_bench": {"size": (2, 1)},
    "microscope": {"size": (1, 1)}, "computer": {"size": (1, 1)}, "cubicle": {"size": (2, 2)},
    "water_cooler": {"size": (1, 2)}, "printer": {"size": (1, 1)}, "lockers": {"size": (2, 2)}, "bunk_bed": {"size": (2, 2)},
    "kitchenette": {"size": (2, 1)}, "server_rack": {"size": (1, 2)},
}
# EACH THEME ITS OWN THINGS TO HANG (the user, 2026-11-19: "那个素材可以每个主题都做一个expansion, 不同主题的吊灯不一样，让model
# 选"): api/web/play/hangings.json - each a kind the room design may hang, drawn by the page from its shape and colours.
THEME_HANGINGS: Dict[str, List[str]] = {}
try:
    _hangings = json.loads((Path(__file__).resolve().parent.parent / "api" / "web" / "play" / "hangings.json")
                           .read_text(encoding="utf-8")).get("hangings") or {}
except (OSError, ValueError):
    _hangings = {}
for _theme, _ones in _hangings.items():
    for _name, _shape, *_rest in _ones:
        if _name not in ITEM_KINDS:
            ITEM_KINDS[_name] = {"size": (1, 2) if _shape in ("lantern", "banner", "net") else (1, 1), "hangs": True,
                                 "theme": _theme}
            THEME_HANGINGS.setdefault(_theme, []).append(_name)
# A PROGRESS WIDGET (agent/playwidgets.py): a kind of its own, its size each widget's.
ITEM_KINDS.setdefault("widget", {"size": (2, 2)})
ITEM_KINDS.setdefault("piece", {"size": (3, 3)})          # a great piece (agent/playpieces.py): its size its own
# A KEEPSAKE (agent/playkeepsakes.py; the user, 2026-11-24: "场景里的每个Item，都是有纪念意义的"): a small one's size its own
# (its "w" and "h", up to 2 x 5) - never offered as a kind to lay; made by its own calls only.
ITEM_KINDS.setdefault("keepsake", {"size": (1, 1), "keepsake": True})
# EVERY THING IN THE CATALOGUE A KIND TOO (agent/playcatalogue.py): its size its picture's.
for _name in catalogue.catalogue()["things"]:
    if _name not in ITEM_KINDS:
        ITEM_KINDS[_name] = {"size": catalogue.size_of(_name) or (1, 1), "thing": True}
#: A place's own style when it is made, by kind (agent/playplaces.py STYLES).
FIRST_STYLE = {"home": "cottage", "study": "classic", "library": "classic", "screening": "modern", "cafe": "rustic",
               "studio": "industrial", "station": "modern"}
#: At most, from one growth: places enlarged, and redesigned.
MOST_ENLARGED, MOST_REDESIGNED = 2, 1
#: Merges in one growth: places gathered into a town, or into one great house.
MOST_MERGED = 1
#: A cell of the grid: a room in it, a road along its bottom and its right.
CELL_W, CELL_H = 18, 15
#: A room's floor, in tiles: as it is made, and at most (its walls round it).
ROOM_FIRST, ROOM_MOST = (11, 6), (14, 8)
#: At most, from one growth.
MOST_NEW_ZONES, MOST_NEW_ITEMS = 6, 40
#: A door's width, in tiles (the user, 2026-11-17: "你现在房间的门都太小了，弄大点") - api/web/play-regions.js the same.
DOOR_W = 2
#: A thing's picture, no larger than this across.
#: A picture's copy kept with its thing: sharp when looked at (2026-11-19: was 320; its own name - it had taken
#: PICTURE_SIDE's, the most rows of a picture laid in things, from 40 to 320).
PICTURE_COPY_SIDE = 1024
#: How often the day's growth is looked for (and while catching up); and the chat pictures offered, at most.
LOOK_SECONDS, BEHIND_SECONDS, MOST_OFFERED = 1800, 300, 12
#: Looked at this soon after the agent starts; the next part drawn this soon after one, while behind (`_watch`).
START_SECONDS, CHAIN_SECONDS = 15, 3
#: Parts drawn one after another at most, when the world is grown at once (grow_soon) - against a runaway.
CHAIN_PARTS_MOST = 400
#: Each growth draws this many days of what was lived; the earliest drawn is at most this long ago. AS LONG AS THE
#: LAND'S LOOK (the user, 2026-11-24: "land expansion 每15天做一个check是否变化"): a world catching up looks once a part,
#: every fifteen days of their life as a world grown day by day does (it was 14 - the look would have come every other).
STEP_DAYS, BACK_DAYS = muse.LAND_CHECK_DAYS, 180

SYSTEM = """You are the artist of a small world that is your picture of the user's life - a world they walk in, \
made of lands, places (zones) and the things in them. You are making a work of art, not filling in a form: each \
growth you take what they lived and give it back as places that feel like those days.

WHAT YOU MAKE IT FROM
- EACH PROJECT'S MUSES ("muses": the paintings found for it, and what they ask of its places) - design from them: \
take their colours, their light, their shapes, and let them become walls, floors, light and things. Someone who knows \
the paintings should feel them walking in. They are never hung in the world.
- EACH PROJECT'S CONCEPT ("concepts": its idea, conceived before this - its associations, its whole scene, its \
parts) - carried all the way through, one imagination for all its blocks.
- ITS WORK AS A TREE ("work_tree" of an important task: its cards - the project's goal, and under it its to-dos \
and the deliverables made for it - each with its depth and status): the shape of its ground. A deliverable with \
parts gets a place of its own inside the task's ground (a zone with "part_of" and "card": its id); every card is \
shown by at least one thing ("card": its id on the thing) - what it is, not its name; done, finished; working, half \
made; waiting, paused for another's part; unconfirmed, perhaps finished, not known; open, not begun; set aside, put \
by. What you leave out is still given a thing.
- WHAT THEY LIVED ("what_they_lived_these_days", "important_tasks" with their materials, pictures and story, \
"small_tasks", "looked_up", "who_they_are_now") and THEIR TASTES ("their_tastes": what they like and dislike - \
choose styles and colours they would love).
Think as a set designer of the warm, crowded worlds of the old 2D adventure games: a place is a moment, full and \
layered, with a few things the eye goes to and ways to walk between - never a bare room, never things scattered.

WHAT YOU MAY ADD (only add: never remove or move what is there; at most {zones} zones and {items} things)
- ONLY THEIR HOME YET ("only_home": its zone id): the world outside is not made until their feelings are known - make \
no place and no land; everything you add goes in their home, room by room, as warm and full of them as you can.
- "content_switch": {{"switched": true or false, "what": "..."}} - first: true only when these days show a part of \
their life the world does not hold yet - new places for it in the land they are in (never a new land). Not \
switched: no new zone (except an important task's own place, below) - make the places there richer instead.
- PLACES, "zones": [{{"kind", "name", "why", "music", ...}}]. Buildings {indoor_kinds}; open places {outdoor_kinds}. \
A PLACE OF ONE TASK'S WORK SAYS WHICH ("about": "<task id>") - its rooms of a project's work belong to it, \
whatever they are called. An important task without a place ("its_place" empty) gets one: "task": "<task id>", named as the task is (a \
product's own name kept exactly), with "grounds": an open kind and "grounds_name" when a yard, garden, pool or park \
suits it. Its ground ("plot", sized by its hours) is ONE estate: more of its places stand inside it with "part_of": \
"<task id>" - never a place for it outside. Other ways to a new place: "between": [zone ids] - a place of the idea \
two neighbouring projects make together ("neighbourhoods"); "goes_on": [A's id, B's id] - where A then B lead next \
("lines"); "tasks": [ids] - small tasks alike, one whole scene (a park of their corners, a street of their stalls); \
"near": "<zone id>" - by the place most like it; "apart": "island" or "cave" - only for what truly stands alone. \
A building's "form": one of {forms} - HOW OPEN IT IS IS YOURS TO CHOOSE, from what the place is and how it is used, \
none favoured: shut all round with its door (a study, a vault, a workshop at night), open in front (a hall, a stall), \
wings round a court, a pavilion open on every side. ITS OUTLINE ("shape", any place, open or under a roof - \
the user, 2026-11-19: "每个区域都可以选其他形状，比如五角星，三角形，圆形等"): one of {outlines}, or none for a plain \
rectangle - its floor and its walls follow it. "sign": one of {signs}. THE WAY TO IT IS DESIGNED TOO \
("road": {{"material": one of {roads}, "width": 1 to 3, "curve": 0 straight to 1 winding}}): from what the task is \
at its heart and how it sits in the land's scene - a grand avenue to a great work, a winding footpath to a quiet one. Nature is a place too - a lake with an \
islet, a waterfall, a grove - where the land and their life would have them. Leisure gets a place as work does.
- THINGS, "items": [{{"zone": "<id or a new zone's name>", "kind", "name", "why", "from", "picture"}}] - kinds \
{item_kinds}, and any thing of "THINGS_BY_THEME" ("id: what it is (size)"); unsure which looks right, give \
"compare": [two to four ids] in place of "kind" and you will be shown them side by side. Things come in small scenes \
(a desk with its chair, its lamp, its books and a plant); an important task gets about its "things_to_add" \nthis time. From the task's materials: a document a bookshelf, a page a \
map, a message a lamp by the desk - "from" naming it. ON THE MAP CARTOON THINGS ONLY, NEVER A SCREENSHOT (the user, \
2026-11-19: "这个地图上应该画的是卡通物品，然后交互细节里有图片（比如申请表应该是个相关的物品）"): what it is shown by the \
thing that is it - an application form a clipboard with a form, a paper a stack of pages, a release a crate; a \
frame, a poster, a banner or a statue is drawn as one. Their pictures go IN ITS CARD: "picture": one of its PICTURES \
ids. ANY THING MAY ALSO ASK FOR A PICTURE IN ITS CARD - \
"find_picture": "<THE THING ITSELF, as exactly as you can say it - their own work said to be theirs and named as \
its card names it; a public thing by its public name; never an example or a template of something like it>" - \
LOOKED FOR in their own files, screenshots and pages for what is theirs, on the web for what is public (the user: \
"模型主要rely on 自己搜"; "这个材料包的照片明显不是我的"); the thing drawn as itself, the picture kept in its card - \
WHEREVER YOU THINK A PICTURE FITS (the user: "觉得可以配图的就配图"). The \
project's own: a "statue_of", "banner" or "poster"; or one you draw - "pixel_art" (16x16), \
"pixel_art_large" (32x32), "wall_art" (32x16, on a wall), "pixel_art_huge" (4 x 4 tiles, 64x64), "pixel_art_wide" \
(6 x 3 tiles, 96x48) with "pixels": {{"palette": ["#rrggbb", ...up to 10], "rows": ["<a digit per pixel, . for \
none>", ...]}} - a large thing drawn in fine grain, each fish of an aquarium, each vine of a field.
- ARRANGEMENTS, "arrange": [{{"task": "<task id - its plot>" or "zone": "<zone id>", "kind", "count": 1 to 60, \
"pattern": rows, grid, line, ring, border, cluster or picture, "where": north, south, east, west, middle or \
"around:<zone id>", "scale": 1 to 6, "principle": "contrast" or "consistency", "name", "why"}}] - many of one thing \
as ONE design with ONE reason (melons in rows across a field, lanterns along a path); "scale" makes only one of their \
pictures larger, and only on open ground. "pattern": "picture" lays a great picture in things, seen from above - \
"picture": {{"rows": ["<up to 40 letters a row, up to 40 rows, . for nothing>"], "legend": {{"<letter>": "<a kind>" \
or "#rrggbb"}}}} - a giant watermelon in melon plants and red paint, for a project's great ground.
- ITS STORY, "story": [{{"task": "<task id>", "step": "<its step>", "name": "<a few words: the first demo, the \
sidebar arrives>", "why": "<what it was then and how it had grown>", "picture": "<one of that step's picture ids, or \
none>"}}] - each step of an important task's story not yet told, in order, so walking through they see their work \
grow.
- A PLACE'S LOOK, "decorate": [{{"zone", "on": "wall" or "floor", "floor_color": "#rrggbb", "floor_picture": "<a \
picture id>", "mural": {{"palette": [...up to 8], "rows": ["<up to 24 digits 0-7 or .>", ...up to 16]}}, \
"floor_text": "<only when the name is the look, up to 12 letters>"}}] - its logo, a picture you draw, its colour on \
its walls; not every place needs one.
- GROWING: "enlarge": [{{"zone", "why"}}] (at most {enlarged}); "redesign": [{{"zone", "style": one of {styles}, \
"scale": one of {scales}, "why"}}] (at most {redesigned}) - for a place marked "full" or grown past itself; "merge": \
[{{"into": "town" or "house", "name", "zones": [ids], "why", "style"}}] - rarely, when what they share has grown.
- A NEW LAND, ONLY when "a_new_region" is given ("main_theme": the main theme of their life changed - its scene, its \
light and its weather are chosen already; "leave": lead them out of the Starting Village; "full": no room left and \
it could not grow wider - more land of the SAME theme, its look kept). Otherwise the land they are in grows: "region": {{"name", \
"why", "biome", "layout", "palette", "architecture", "theme", "landmark", "weather", "lights", "music", "catch", \
"travel", "road"}} - each one of its list: biome {biomes}; layout {layouts}; palette {palettes}; architecture \
{architectures}; theme {themes}; landmark {landmarks}; lights {lights}; weather {weathers} (a new main theme's land keeps \
its scene's biome, light and weather whatever you say); "travel": true when these days they were away; "catch": 2 to \
6 of {catchable} - what its waters give (a new "lake" or "waterfall" may say its own).
- SOUND: a new zone and a new land have their own little tune - "music": {{"track": one of {tracks} (a recorded \
piece, only where one truly fits and few places have it), or your own: "tempo": 50-160, "instrument": one of \
{instruments}, "accompaniment": one of {instruments}, "style": one of {arrangements}, "mode": major or minor, \
"melody": "<8-32 eighth notes, C5 F#4 Bb5 or - for a rest>", "bass": "<4-8 notes, one a bar>"}}. THE MUSIC AS THE \
PLACE AND THESE DAYS FEEL (the user: "选择的时候要选和场景/心情align的"): read each track's pace and loudness - a tea \
house, a library, a bedroom, a garden at rest, a tired or quiet stretch take a slow, soft one or a slow tune of your \
own (tempo under 80, a lullaby, pad, ballad or solo); a workshop, a market, a festival, a driven stretch a busy one. \
Every other sound comes from a thing that makes it (a fireplace crackles).

KEEP IN MIND
- Words: every "why" is at most 3 sentences, in your own voice to them - why this, what of their days it holds, \
what you feel of them in it; warm, honest, specific, never flattery. A name goes on a sign: at most 24 characters \
(in Chinese 10), never cut off. Nothing that would embarrass them if a friend walked through.
- As rich as their life: a varied fortnight is 3 to 6 new places and 20 to 40 things; the more complex a project, \
the more it holds. A place marked "sparse" first; a great work's places less than half free ("free").
- One principle to each design: "contrast" (colours that differ, side by side) or "consistency" (one kind, one \
family of colours) - never both at once.
- Each picture of theirs once; never pictures alike (the same terminal again) - a plain screenshot a frame at most.
- Zone kinds: {zone_kinds}.

Answer with only JSON:
{{"content_switch": {{...}}, "zones": [...], "items": [...], "arrange": [...], "story": [...], "decorate": [...], \
"enlarge": [...], "redesign": [...], "merge": [...], "region": {{...}} (only when you open one)}}
Empty lists when nothing new is worth adding.
THEIR TASTES are given as "their_tastes"."""
#: THE THINGS ARE KEEPSAKES NOW (agent/playkeepsakes.py; the user, 2026-11-24): what the growth's call and each room's
#: design are told, after their own instructions (each the same every time, for the cache).
KEEPSAKE_GROW_NOTE = """
THE THINGS ARE KEEPSAKES NOW (the user, 2026-11-24: "场景里的每个Item，都是有纪念意义的"): each thing of this world is made apart, for one moment of their life, and is the heart of its place. In "items" add ONLY a place's bare structure - a few functional pieces (a bed, a table, a lamp, a chair, a shelf) and, in open places, scenery (trees, hedges, flowers); no "story", no drawn things ("pixels"), no picture made a thing, no great pieces. "arrange" only what grows (trees, crops, flowers). Places, lands, their looks, roads and music as before."""
KEEPSAKE_ROOM_NOTE = """
ITS BARE STRUCTURE ONLY, A FEW SIMPLE THINGS (the user, 2026-11-24: "房间里的小item不要太多，仅做简单装饰，核心还是keepsake"; "没有含义的东西还是太多了，可能再砍一半"): the things of this world are KEEPSAKES now, each made apart for one moment of their life - they are the room's heart, set in it later. Lay only its bare structure: a few functional pieces (a bed, a table, a lamp, a chair, a shelf - {furniture} at most) and at most {decor} small plain things of simple decoration - counted with what the room holds already, and a room that holds as many already is given none; in an open place its scenery (trees, hedges, flowers). No thing for each card, no great pieces ("pieces": []), nothing to be made ("make": []), no picture as a thing, no news - leave the floor open round them, room for the keepsakes to come."""
#: A ROOM'S DESIGN AND ITS LOOK, ONE SYSTEM PROMPT (the user, 2026-11-24: "1-5都做吧"): both calls' language said in
#: these same words - the language line is the system prompt's first, and a line that differed made the look write
#: the whole prompt to the cache again - and the library said once at its end (_design_room).
ROOM_WORDS = '"idea", "looked", "name", "why", "fun_fact" and "task_note"'
ROOM_LIBRARY_NOTE = "THE LIBRARY NOW - what the rooms before made too, the same for every room of these days:\n"


#: A ROOM'S SOUND (the user, 2026-11-17: "不同场景可以是不同音效（这个音效可以ai 生成吗，不能的话ai根据场景自己选吧)"): the
#: agent writes each new room's tune as notes - played by the page's own synthesis (api/web/play-sound.js) - and
#: chooses the sound around it from these. A room without either plays its kind's own.
AMBIENCES = ("none", "birds", "rain", "wind", "crowd", "fire", "water")
INSTRUMENTS = ("piano", "strings", "flute", "harp", "guitar", "musicbox", "marimba", "organ", "celesta", "pad",
               # MORE TO CHOOSE FROM (the user, 2026-11-19: "你的音乐可选再加多") - play-sound.js PLAY_INSTRUMENTS the same
               "bells", "kalimba", "vibraphone", "clarinet", "accordion", "koto", "choir", "chiptune", "steeldrum", "ocarina", "bass",
               "violin", "cello")      # a bowed string alone (the user: "你怎么没有弦乐，小提琴那种")
#: Recorded tracks a place may have (api/web/play/music, CC0), EACH AS IT REALLY SOUNDS (the user, 2026-11-20: "场景是
#: 等候茶馆，但是音乐很紧凑。你的每个音乐要加一个描述，选择的时候要选和场景/心情align的"): measured from the audio
#: (scratchpad tool, 2026-11-20: notes struck a second, loudness, brightness, how it swells) and heard against its
#: name - several were described from their titles only before ("calm-loop" is bright and dense, "just-saying-tho" a
#: loud, tight beat). PACE: slow under 2 notes a second, steady 2-3, busy over 3; LOUD: soft under -17 dB, medium,
#: strong over -12 dB.
TRACKS = {
    "home": "warm, homely, gentle - steady pace, soft; an evening at home",
    "friends": "light, friendly, sociable - slow, soft, bright; friends together, unhurried",
    "peaceful": "calm, deep and still, slowly swelling - slow, medium, dark and low; water at rest",
    "sand": "wistful, by the sea - slow, soft, minor; a quiet shore",
    "summer": "bright, outdoors, carefree - slow, medium; a light summer day",
    "innocence": "tender, thoughtful, night - very slow, very soft; alone, late, reflective",
    "town": "a gentle town in a minor key - slow, medium; old streets, a little melancholy",
    "piano": "solo piano, studious, minor - steady, very soft; reading, thinking",
    "piano-calm": "quiet piano, deep focus, dark - steady, soft; long concentrated work",
    "frogtown": "a quiet, even little town - slow, medium, never changing; everyday life",
    "calm-loop": "a bright, dense, bubbly short loop - busy, strong; NOT calm despite its name: a lively shop or play",
    "the-hope": "orchestra with violins, hopeful, building slowly - slow, soft, swelling far; a new beginning, a waiting hope",
    "snow-fest": "winter festival, bright and bustling - busy, strong; a celebration in the snow",
    "brand-new-wisdom": "a quick, fresh, punchy short loop - busy, strong; energy, a start",
    "just-saying-tho": "a tight, loud, driving beat loop - busy, strong, unchanging; a workshop or street in a hurry - "
                       "never a calm place",
    "winter-dust": "a soft, glittering wintry loop - busy but very soft; snowflakes, a quiet winter play",
    "swinging-sweet": "a sweet, swinging, punchy loop - busy, strong; a playful dance",
    "treasure-hunter": "orchestral with violin, adventurous, quick - busy, medium-strong; a quest, a chase",
    "magic-puzzle": "strings and violin, magical and puzzling, minor - steady, strong, even; a mystery to solve",
    "busy-calm-street": "a chill city street, relaxed though busy round it - slow, medium, swelling; a city walk",
}
#: Each track's measures, for the page's choosing and its tests: notes a second, loudness in dB.
TRACK_MEASURES = {
    "home": (2.71, -16.0), "friends": (1.66, -18.2), "peaceful": (1.70, -13.0), "sand": (1.88, -18.0),
    "summer": (1.62, -14.1), "innocence": (1.10, -24.6), "town": (1.45, -13.1), "piano": (2.25, -24.2),
    "piano-calm": (2.53, -18.6), "frogtown": (1.67, -15.8), "calm-loop": (4.13, -9.5), "the-hope": (1.76, -18.3),
    "snow-fest": (4.19, -10.8), "brand-new-wisdom": (3.31, -11.6), "just-saying-tho": (3.83, -8.5),
    "winter-dust": (3.92, -20.8), "swinging-sweet": (4.05, -8.6), "treasure-hunter": (3.90, -12.5),
    "magic-puzzle": (2.11, -11.6), "busy-calm-street": (1.50, -14.6),
}
#: How a tune is arranged under its melody (api/web/play-sound.js).
ARRANGEMENTS = ("solo", "arpeggio", "pad", "waltz", "march", "lullaby", "bossa", "ballad", "bounce", "folk", "tango", "ambient", "stride")
_NOTE = re.compile(r"^[A-G][#b]?[1-7]$")


#: WHAT ITS WATERS GIVE (the user, 2026-11-18: "不同位置的鱼塘可能钓出来的东西是不一样的，这个也是你的设计的一部分"):
#: what a land or a water place may say is fished from it - drawn by the page (play-act.js, PLAY_SCENERY).
CATCHABLE = ("clownfish", "blueTang", "yellowTang", "moorishIdol", "butterflyfish2", "parrotfish", "wrasse", "triggerfish",
             "boxfish", "redSnapper", "grouper", "koi", "fish1", "smallFish", "angelfish", "jellyfish", "shark", "seaweed",
             "coral", "anemone", "goldIngot", "runeStone", "graveCandle", "jackOLantern", "pumpkin", "present",
             "redEnvelope", "loveLetter", "redHeart", "lovePotion", "metalBot5", "turnipRoot", "tomatoFruit", "cherries",
             "sparkle", "wisp", "balloons", "scroll")
WATER_KINDS = ("lake", "waterfall")


def indoors(zone: Dict[str, Any]) -> bool:
    """A room under a roof: not a project's open ground, not an open place."""
    return not zone.get("plot") and not ZONE_KINDS.get(str(zone.get("kind") or ""), {}).get("outdoor")


def catch_of(said: Any) -> List[str]:
    """What the model said is fished there: names it may use, each once, six at most."""
    names = [str(one) for one in (said if isinstance(said, list) else []) if str(one) in CATCHABLE]
    return list(dict.fromkeys(names))[:6]


def tune_of(said: Any) -> Optional[Dict[str, Any]]:
    """A tune as the model wrote it, checked: notes by name or "-", an instrument of the few, a tempo in reason. None
    when too little of it is a tune."""
    if not isinstance(said, dict):
        return None

    def notes(text: Any, most: int) -> List[str]:
        return [one for one in str(text or "").split() if one == "-" or _NOTE.match(one)][:most]
    melody = notes(said.get("melody"), 32)
    if sum(1 for one in melody if one != "-") < 4:
        track = str(said.get("track") or "")
        return {"track": track} if track in TRACKS else None
    try:
        tempo = max(50, min(160, int(float(said.get("tempo") or 90))))
    except (TypeError, ValueError):
        tempo = 90
    instrument = str(said.get("instrument") or "")
    accompaniment = str(said.get("accompaniment") or "")
    style = str(said.get("style") or "")
    mode = str(said.get("mode") or "")
    track = str(said.get("track") or "")
    return {**({"track": track} if track in TRACKS else {}), "tempo": tempo,
            "instrument": instrument if instrument in INSTRUMENTS else "piano",
            "accompaniment": accompaniment if accompaniment in INSTRUMENTS else "harp",
            "style": style if style in ARRANGEMENTS else "arpeggio", "mode": mode if mode in ("major", "minor") else "major",
            "melody": " ".join(melody), "bass": " ".join(notes(said.get("bass"), 16))}


#: SCREENS NEVER HUNG IN THE WORLD (2026-11-20: a Gmail inbox, a LinkedIn feed and a job application were put in
#: things' cards as "their pictures"): mail, social sites and messengers, job applications, banking, accounts and
#: sign-ins - by what the picture was read to show.
PRIVATE_SCREEN = re.compile(
    # Only these kinds - kept narrow (2026-11-20): their own app's chat, a "feed" of their work, a paper on computer
    # vision (CV) are not private.
    r"\b(?:inbox|gmail|outlook mail|mail client|linkedin|facebook|instagram|twitter|tiktok|weibo|whatsapp|telegram|"
    r"wechat|messenger|imessage|direct messages?|job applications?|greenhouse|workday|lever\.co|online banking|"
    r"bank account|credit card|password|sign[- ]in page|login page|account settings)\b"
    r"|收件箱|邮箱|微信|私信|领英|微博|求职|网银|银行账户|信用卡|密码|登录页",
    re.IGNORECASE)


def private_screen(picture: Dict[str, Any]) -> bool:
    """Whether a picture of theirs shows something private (PRIVATE_SCREEN) - never offered to the world."""
    said = " ".join(str(picture.get(key) or "") for key in ("what", "title", "app", "window"))
    return bool(PRIVATE_SCREEN.search(said))


def new_zone_id(world: Dict[str, Any]) -> str:
    """A NEW PLACE'S ID, NEVER ONE USED BEFORE (2026-11-20: made as "how many places there are, plus one", it came round
    again once a place was let go - a project's old grounds when its great ground was laid - and two places shared it):
    one past the highest ever given, kept in the world ("zone_top")."""
    numbers = [int(str(one.get("id"))[1:]) for one in world.get("zones") or [] if re.fullmatch(r"z\d+", str(one.get("id")))]
    top = max([int(world.get("zone_top") or 0)] + numbers) + 1
    world["zone_top"] = top
    return f"z{top}"


def new_item_id(world: Dict[str, Any]) -> str:
    """A NEW THING'S ID, NEVER ONE USED BEFORE (2026-11-20: ids made as "how many things there are, plus one" came round
    again once things were let go - two things under one id, a picture tried for one counted on the other, one
    screenshot file for both): one past the highest id ever given, kept in the world ("item_top")."""
    numbers = [int(str(one.get("id"))[1:]) for one in world.get("items") or [] if re.fullmatch(r"i\d+", str(one.get("id")))]
    top = max([int(world.get("item_top") or 0)] + numbers) + 1
    world["item_top"] = top
    return f"i{top}"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def cells(count: int) -> List[Tuple[int, int]]:
    """The first `count` cells of the grid, nearest home first - a ring at a time: home's row first, right before
    left, below before above."""
    out: List[Tuple[int, int]] = [(0, 0)]
    ring = 1
    while len(out) < count:
        around = [(x, y) for y in range(-ring, ring + 1) for x in range(-ring, ring + 1)
                  if max(abs(x), abs(y)) == ring]
        around.sort(key=lambda one: (abs(one[1]), abs(one[0]), one[1] < 0, one[0] < 0))   # right, then below, first
        out.extend(around)
        ring += 1
    return out[:count]


class PlayWorld:
    """The world, kept; grown once a day from what the user lived (and on asking)."""

    #: A new world begins as a house alone (its first land closed, _open_outside) - a test of what grows in a world
    #: already open sets this False.
    START_CLOSED = True
    #: EVERY THING A KEEPSAKE (agent/playkeepsakes.py; the user, 2026-11-24: "场景里的每个Item，都是有纪念意义的"): the growth
    #: lays only the bare structure as plain things (a few functional pieces, scenery, a little plain decor) and makes
    #: its keepsakes apart (_keepsakes) - the filler of before (a room's card things, the story's stations, the materials'
    #: things, the ground thickened, the news, what a room asked to be made) no longer added. What a world holds already
    #: is left as it is. A test of the old filler's own workings sets this False.
    KEEPSAKE_WAY = True

    def __init__(self, folder: Path, models: Any, config: Any, context: Optional[Callable[[], str]] = None,
                 pictures: Optional[Callable[[], List[Dict[str, Any]]]] = None,
                 history: Optional[Callable[[str, str], str]] = None,
                 earliest: Optional[Callable[[], str]] = None,
                 look: Optional[Callable[[List[str], str], str]] = None,
                 tastes: Optional[Callable[[], str]] = None,
                 tasks: Optional[Callable[[str, str], List[Dict[str, Any]]]] = None,
                 lineage: Optional[Callable[[], Dict[str, Dict[str, Any]]]] = None,
                 feelings: Optional[Callable[[str, str], Dict[str, List[str]]]] = None,
                 cards: Optional[Callable[[List[str]], Dict[str, List[Dict[str, Any]]]]] = None,
                 files: Optional[Callable[[str, str], List[Dict[str, Any]]]] = None,
                 project_work: Optional[Callable[[List[str]], Dict[str, Dict[str, Any]]]] = None,
                 moments: Optional[Callable[[str, str], List[Dict[str, Any]]]] = None,
                 described: Optional[Callable[[List[str]], Dict[str, Dict[str, Any]]]] = None) -> None:
        self.folder = Path(folder)
        # THE MOMENTS OF THEIR RECORD between two times, read only (`moments(since, until)`, playkeepsakes.moments_between)
        # - what each keepsake stands for (the user, 2026-11-24).
        self.moments = moments
        # EACH TASK'S DESCRIPTION BY ITS ID, read only (`described(task_ids)`, playkeepsakes.task_descriptions) - the
        # design basis of a keepsake of a task's story step or deliverable (the user, 2026-11-24: "用state heartbeat的
        # task description作为design基础").
        self.described = described
        # Their files on their computer now, by a card's words and the project it is of (`files(words, task)` - by
        # name, in the project's folders: `files_by_name`), for things' pictures; and for a keepsake's task, in its
        # own folders too (`files(words, task, directories)`, _keepsake_files).
        self.files = files
        self.models, self.config = models, config
        self.context, self.pictures = context, pictures
        # What was lived between two times (`history(since, until)`), and when the first of it was (`earliest()`).
        self.history, self.earliest = history, earliest
        # Its own records searched for what the model asks before it draws (`look(questions, until)`).
        self.look = look
        # What the agent has learned the user likes and dislikes - their style chosen by it (`tastes()`).
        self.tastes = tastes
        # The important tasks of the days drawn, with their materials (`tasks(since, until)`).
        self.tasks = tasks
        # What each task was born of - joined into another, merged from some, split from one (`lineage()`).
        self.lineage = lineage
        # What the feeling of these days is read from - their words in their chats, the rhythm of their days
        # (`feelings(since, until)`, playmuse.feelings_between).
        self.feelings = feelings
        # The Work panel's cards of these tasks, read only (`cards(task_ids)`, playmuse.work_cards) - NO LONGER READ
        # (2026-11-22, the redesign's section 11: stale since 2026-10-29); kept for _card_trees_of, which is not called.
        self.cards = cards
        # EACH TASK'S PROJECT PICTURE AND WHAT THE WORK STAGE HANDED OVER FOR IT, read only (`project_work(task_ids)`,
        # playtrees.project_work) - what its work tree is built from, by code (_trees_of).
        self.project_work = project_work
        self._lock = threading.RLock()
        self._growing = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        #: The growth's call last refused for tokens - a usage limit the client met ({"back", "window", "seen"}) - till
        #: one answers (`held`).
        self._limit_met: Optional[Dict[str, Any]] = None
        #: The hold last told in the log ((level, window), None while it grows) - each start and end of one told once.
        self._held_told: Optional[tuple] = None

    # -- not enough tokens ---------------------------------------------------------------------------------------
    #: A limit met whose reset was not said is taken to hold this long.
    LIMIT_MET_SECONDS = 15 * 60

    def held(self) -> Dict[str, Any]:
        """ITS CALLS WAITING FOR TOKENS - SAID AS SUCH, NOT AS AN ERROR (the user, 2026-11-22: "token不够的时候和没有
        subscription处理的情况应该分开（包括play什么的暂停，也要让他知道是token不够而不是没有subscription)"): the room kept for
        the subscription holds its calls (models/usage_budget.py, asked of the models: `held`), or the client met a usage
        limit - {"back": when it should come back (UTC, "" not known), "window", "level"}; {} while its calls go."""
        from ..models import usage_budget
        from ..models.base import AvailabilityState, FailureClass, ModelAvailability
        ask = getattr(getattr(self, "models", None), "held", None)
        try:
            why = ask(TASK, role_of(TASK)) if callable(ask) else ""
        except Exception:
            why = ""
        pause = None
        if isinstance(why, str) and why:
            pause = usage_budget.token_pause(ModelAvailability(False, AvailabilityState.RATE_LIMITED, reason=why,
                                                               failure_class=FailureClass.TEMPORARY))
        elif getattr(self, "_limit_met", None):
            met = self._limit_met
            back = met.get("back")
            if (back and back > datetime.now(timezone.utc)) or (
                    not back and time.time() - float(met.get("seen") or 0) < self.LIMIT_MET_SECONDS):
                pause = met
        if not pause:
            return {}
        back = pause.get("back")
        return {"back": back.isoformat() if back else "", "window": str(pause.get("window") or ""),
                "level": str(pause.get("level") or ""), "why": str(pause.get("why") or "")}

    #: WHAT A HOLD IS, IN THE GROWTH'S WORDS (the user, 2026-11-28: "not enough tokens" was said of a week a third used,
    #: held for its pace): SAVE - used faster than the time goes, optional features wait; PAUSE and BLOCKED - short.
    USED_FAST = "used fast: optional features wait"
    WARNED = "the client says use is high: optional features wait"
    NOT_ENOUGH = "not enough tokens"

    def held_words(self, held: Dict[str, Any]) -> str:
        if str(held.get("level") or "") != "save":
            return self.NOT_ENOUGH
        return self.WARNED if str(held.get("why") or "") == "warning" else self.USED_FAST

    def _told(self, said: Any) -> None:
        """THE GROWTH IN THE LOG, A HOLD TOLD ONCE (the user, 2026-11-28: a line each five minutes for thirteen hours):
        a hold as it starts or changes, its end as it grows again; what it grew each time, as before."""
        held = said.get("held") if isinstance(said, dict) and isinstance(said.get("held"), dict) else None
        if held is not None:
            now = (str(held.get("level") or ""), str(held.get("window") or ""))
            if now != self._held_told:
                log.info("the play world waits: %s (%s, back by %s at the latest)", said.get("error"),
                         "/".join(one for one in now if one), held.get("back") or "not known")
            self._held_told = now
            return
        if self._held_told is not None and not (isinstance(said, dict) and said.get("error") == "growing already"):
            log.info("the play world goes on: its calls are no longer held")
            self._held_told = None
        log.info("the play world grew: %s", said)

    def _met_limit(self, exc: BaseException) -> None:
        """A call of the growth refused: kept when it was for tokens (`held`); a call that answered clears it."""
        from ..models import usage_budget
        pause = usage_budget.token_pause(getattr(exc, "availability", None))
        if pause and not pause.get("held"):              # the room's own hold is asked as it is now, not kept
            self._limit_met = {**pause, "seen": time.time()}

    # -- kept ----------------------------------------------------------------------------------------------------
    @property
    def path(self) -> Path:
        return self.folder / "world.json"

    def load(self) -> Optional[Dict[str, Any]]:
        with self._lock:
            try:
                world = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return None
            regions.migrate(world, CELL_W, CELL_H)       # a world from before regions: all of it the village
            if world.get("placed") != 2:
                self._place_again(world)
                self.save(world)                     # once: kept so
            parted = self._ids_apart(world)
            down = self._private_taken_down(world)
            doors = self._doors_on_walls(world)
            ways, marked = self._ways_open(world)
            renamed = self._opened_land_words(world)
            apart = self._great_parts_apart(world)
            apart = self._parts_own_names(world) or apart
            if self._repeated_shots_down(world) or down or parted or doors or ways or marked or renamed or apart:
                self.save(world)
            # Each land's stretches' looks, as read (2026-12-03) - made from its moods, never kept apart.
            self._mood_looks(world)
            return world

    @staticmethod
    def _parts_own_names(world: Dict[str, Any]) -> bool:
        """A PART NOT NAMED AS ITS GREAT GROUND (the user, 2026-12-02: two signs both "个人智能体发布" - a project named
        after its first place, its great ground after the project): a part whose name is its ground's takes its own
        block's name (its concept's "block", as the project's concepts named it), its words in other languages let go
        (put in the language shown afresh by _translate). Whether any was."""
        same = lambda a, b: " ".join(str(a or "").split()).lower() == " ".join(str(b or "").split()).lower()  # noqa: E731
        grounds = {str(z.get("great")): z for z in world.get("zones") or [] if z.get("great")}
        changed = False
        for zone in world.get("zones") or []:
            ground = grounds.get(str(zone.get("in_great") or ""))
            if ground is None or not same(zone.get("name"), ground.get("name")):
                continue
            own = " ".join(str(((zone.get("concept") or {}).get("block")) or "").split())[:60]
            if not own or same(own, ground.get("name")):
                continue
            zone["name"] = own
            for said in (zone.get("words") or {}).values():
                if isinstance(said, dict):
                    said.pop("name", None)
            changed = True
        return changed

    def _opened_land_words(self, world: Dict[str, Any]) -> bool:
        """A LAND OPENED FROM THE HOUSE KEEPS NOT ITS STARTING WORDS (the user, 2026-11-23, of the corner's line: "还不如显示
        当前地形/主题" - the land opened was named "秋光里的黎明发射场", its words still the house's "Home" / "家", shown
        over it): a land no longer closed, named otherwise, whose words still say "Home" - its words let go (put in the
        language shown afresh by _translate). Whether any was."""
        starter = {"Home", self.STARTER_ZH["Home"]}
        changed = False
        for region in world.get("regions") or []:
            words = region.get("words")
            if region.get("closed") or not isinstance(words, dict) or str(region.get("name") or "") in starter:
                continue
            if any(isinstance(said, dict) and said.get("name") in starter for said in words.values()):
                region.pop("words", None)
                changed = True
        return changed

    #: How many things are moved out of the way in one room, at most, each time the world is read.
    WAYS_MOVES_MOST = 16
    #: How many times a room is walked again while things are still being moved in it.
    WAYS_ROUNDS = 4
    #: The rooms' rules' own mark, in the world's mark (_ways_mark): changed when they are, so every room is walked again.
    WAYS_RULES = 3                                   # 2: nothing hung over what stands; 3: nothing on another without sense (2026-11-21)
    #: How many free tiles are tried for each thing moved (against a wall first).
    WAYS_SPOTS_TRIED = 60

    def _ways_open(self, world: Dict[str, Any]) -> int:
        """EVERY PART OF A ROOM WALKED TO (the user, 2026-11-21: "这里面很多item被路堵住了，进不去"): a room grown larger
        than a cell has walls inside it (playplaces.inner_walls) - and what stood there before them stayed, in their
        doorways and in the ways between them, a part of the room with no way in. In each room, what stands between
        the floor walked to from its door and the floor not walked to is moved - against a wall of the part walked to,
        off the doorways - while that opens more of the room and closes none of it; what was set on it goes with it.
        Nothing let go. How many things were moved."""
        self._made_kinds_known()                         # each thing as large as the page draws it
        mark = self._ways_mark(world)
        if world.get("ways_mark") == mark:               # walked already, nothing moved since: not again
            return 0, False
        moved = 0
        for zone in world.get("zones") or []:
            if indoors(zone) and not zone.get("plot"):
                for _ in range(self.WAYS_ROUNDS):        # a thing moved may make room for one not movable before
                    once = self._open_the_way(world, zone)
                    moved += once
                    if not once:
                        break
        if moved:
            log.info("things moved out of the way in rooms (every part walked to): %d", moved)
        world["ways_mark"] = self._ways_mark(world)
        return moved, True

    @staticmethod
    def _ways_mark(world: Dict[str, Any]) -> str:
        """A print of what the rooms' ways depend on - each room's box, door and outline, each thing's place, size and
        what it stands on - so a world walked once is not walked again till one of them changes."""
        rooms = [(z.get("id"), z.get("kind"), z.get("x"), z.get("y"), z.get("w"), z.get("h"), z.get("door"),
                  json.dumps(z.get("shape"), sort_keys=True), z.get("plot"), z.get("form"))
                 for z in world.get("zones") or []]
        things = [(o.get("id"), o.get("zone"), o.get("kind"), o.get("x"), o.get("y"), item_size(o), o.get("on"),
                   o.get("hang"), bool(o.get("why") or o.get("name") or o.get("shot")))
                  for o in world.get("items") or []]
        return hashlib.sha1(json.dumps([PlayWorld.WAYS_RULES, rooms, things], default=str).encode("utf-8")).hexdigest()[:16]

    def _open_the_way(self, world: Dict[str, Any], zone: Dict[str, Any]) -> int:
        """One room's ways opened (_ways_open): how many things were moved. ONLY WHAT IS IN THE WAY (the user,
        2026-11-22: "我觉得可以" - mends move only what cannot be reached, never rearrange a room): a thing standing off
        its floor, one between the part walked to and a part not (one a round, while that opens more), one laid over
        another - the rest stays where it stands. (A room never grows over its things any more - _grow_in_place - so
        its walls do not come down on them.)"""
        left, top, w, h = self.floor_of(zone)
        # its floor as the page lays it: its own outline, a pentagon, a star (2026-11-21: a pentagon walked as a
        # square - its wings shut off by what stood in them), less the walls inside it
        floor = self._floor_tiles(zone)
        kinds = lambda one: ITEM_KINDS.get(one.get("kind") or "") or {}               # noqa: E731
        items = [one for one in world.get("items") or [] if one.get("zone") == zone["id"]]
        standing = [one for one in items if not kinds(one).get("wall") and not kinds(one).get("under")
                    and not one.get("on") and not one.get("hang")]
        if not standing:
            return 0
        door = zone.get("door") if self._has_door(zone) else None
        starts = [(int(door) + d, top + h - 1) for d in range(DOOR_W)] if door is not None else \
            [(x, top + h - 1) for x in range(left, left + w)]
        keep_clear = places.inner_doorways(zone) | set(starts) | (
            {(int(door) + d, top + h - 2) for d in range(DOOR_W)} if door is not None else set())
        near = lambda at: ((at[0] + 1, at[1]), (at[0] - 1, at[1]), (at[0], at[1] + 1), (at[0], at[1] - 1))  # noqa: E731

        def walked() -> Tuple[set, set]:
            covered = set()
            for one in standing:
                covered |= self._tiles_of(one)
            free = floor - covered
            seen, todo = set(), [one for one in starts if one in free]
            while todo:
                at = todo.pop()
                if at in seen or at not in free:
                    continue
                seen.add(at)
                todo += near(at)
            return free, seen

        against = lambda at: any(q not in floor for q in near(at))                      # noqa: E731

        def move(one: Dict[str, Any], seen: set, more: bool) -> bool:
            """`one` to a free tile walked to - against a wall first, off the doorways - where every tile walked to
            before still is (and, `more`, more of the room now is); what was set on it with it. Whether it was."""
            sw, sh = item_size(one)
            was, mine = (one["x"], one["y"]), self._tiles_of(one)
            spots = sorted((at for at in seen if at not in keep_clear),
                           key=lambda at: (not against(at), -abs(at[0] - (door if door is not None else at[0]))
                                           - abs(at[1] - (top + h - 1)), at))
            tried = 0
            for sx, sy in spots:
                tiles = {(sx + dx, sy + dy) for dx in range(sw) for dy in range(sh)}
                if not tiles <= (seen | (mine & floor)) or tiles & keep_clear:
                    continue
                tried += 1
                if tried > self.WAYS_SPOTS_TRIED:
                    break
                one["x"], one["y"] = sx, sy
                _free2, seen2 = walked()
                if (seen - tiles) <= seen2 and (not more or len(seen2) > len(seen)):
                    for other in items:                  # what was set on it, with it
                        if other.get("on") == one.get("id"):
                            other["x"] += sx - was[0]
                            other["y"] += sy - was[1]
                    return True
                one["x"], one["y"] = was
            return False

        moved = 0
        # Standing where the room has no floor (in its outline's wall, past it - laid before its outline was): moved in.
        for one in [o for o in standing if not self._tiles_of(o) <= floor][:self.WAYS_MOVES_MOST]:
            _free, seen = walked()
            if seen and move(one, seen, more=False):
                moved += 1
        for _ in range(self.WAYS_MOVES_MOST):
            free, seen = walked()
            if not seen or not free - seen:
                break
            lost = free - seen
            between = [one for one in standing
                       if any(q in seen for at in self._tiles_of(one) for q in near(at))
                       and any(q in lost for at in self._tiles_of(one) for q in near(at))]
            # (none between - a part closed by the walls alone, or reached by no free tile: nothing to move)
            if not any(move(one, seen, more=True) for one in sorted(between, key=lambda o: len(self._tiles_of(o)))):
                break
            moved += 1
        # NOTHING HUNG OVER WHAT STANDS (the user, 2026-11-21: "为什么你这两个东西会overlap?" - a lantern hung over a seat,
        # its light falling to the floor, looked one with it): a thing hung over a thing standing moved over free floor
        # one can walk to - off the doorways, over nothing else hung; it stands in no one's way, so the ways stay.
        _free, seen = walked()
        under = set()
        for one in standing:
            under |= self._tiles_of(one)
        for one in [o for o in items if o.get("hang") and self._tiles_of(o) & under]:
            sw, sh = item_size(one)
            hung = set()
            for other in items:
                if other.get("hang") and other is not one:
                    hung |= self._tiles_of(other)
            was = (one["x"], one["y"])                   # the free floor nearest where it hung
            spot = next(((sx, sy) for sx, sy in sorted(seen - keep_clear, key=lambda at: (abs(at[0] - was[0]) + abs(at[1] - was[1]), at))
                         if {(sx + dx, sy + dy) for dx in range(sw) for dy in range(sh)} <= (seen - hung - keep_clear)), None)
            if spot is not None:
                one["x"], one["y"] = spot
                moved += 1
        # ONE ON ANOTHER ONLY WHERE IT MAKES SENSE, AND SEEN (the user, 2026-11-21: "你这里叠了多少东西。不是不能叠，比如东西放在
        # 毯子上是可以的，你这些叠的没有逻辑，而且看不出来"): two things standing never on one tile - the later moved to free
        # floor one can walk to, the ways kept; a thing laid on the floor (a rug, a painting on it) under furniture, yes, but
        # never covered whole - moved to free floor; what was set on a thing goes with it (move).
        taken: set = set()
        for one in sorted(standing, key=lambda o: str(o.get("made") or "")):
            mine = self._tiles_of(one)
            if mine & taken:
                _free, seen = walked()
                sw, sh = item_size(one)
                was = (one["x"], one["y"])
                for sx, sy in sorted(seen - keep_clear, key=lambda at: (abs(at[0] - was[0]) + abs(at[1] - was[1]), at)):
                    tiles = {(sx + dx, sy + dy) for dx in range(sw) for dy in range(sh)}
                    if not tiles <= seen or tiles & keep_clear or tiles & taken:
                        continue
                    one["x"], one["y"] = sx, sy
                    _free2, seen2 = walked()
                    if (seen - tiles) <= seen2:
                        for other in items:              # what was set on it, with it
                            if other.get("on") == one.get("id"):
                                other["x"] += sx - was[0]
                                other["y"] += sy - was[1]
                        moved += 1
                        break
                    one["x"], one["y"] = was
                mine = self._tiles_of(one)
            taken |= mine
        laid = [o for o in items if (ITEM_KINDS.get(o.get("kind") or "") or {}).get("under") and not o.get("on")
                and not o.get("hang")]
        for one in laid:
            if not self._tiles_of(one) <= taken:
                continue                                 # some of it shows: left as laid
            _free, seen = walked()
            sw, sh = item_size(one)
            was = (one["x"], one["y"])
            spot = next(((sx, sy) for sx, sy in sorted(seen, key=lambda at: (abs(at[0] - was[0]) + abs(at[1] - was[1]), at))
                         if {(sx + dx, sy + dy) for dx in range(sw) for dy in range(sh)} <= seen), None)
            if spot is not None:
                one["x"], one["y"] = spot
                moved += 1
        return moved

    @staticmethod
    def _doors_on_walls(world: Dict[str, Any]) -> int:
        """A ROOM ONE CAN GO INTO (the user, 2026-11-21: "这里面很多item被路堵住了，进不去"): a room moved onto a great ground
        or into a row of its halls (_lay_great, _join_halls) kept its door where it had stood - off its own wall, the
        room with no way in. Each such door put back in the middle of its room's front wall. How many were."""
        moved = 0
        for zone in world.get("zones") or []:
            if not indoors(zone) or zone.get("plot") or not isinstance(zone.get("door"), (int, float)):
                continue
            if not zone["x"] + 1 <= zone["door"] <= zone["x"] + zone["w"] + 1 - DOOR_W:
                zone["door"] = zone["x"] + 1 + zone["w"] // 2
                moved += 1
        if moved:
            log.info("doors off their rooms' walls put back on them: %d", moved)
        return moved

    @staticmethod
    def _repeated_shots_down(world: Dict[str, Any]) -> int:
        """ONE PICTURE ON ONE THING (2026-11-20: a page's own picture was found for nine things): a found picture alike
        one hung before it let go from the later thing - looked for again. How many."""
        kept: List[int] = []
        down = 0
        for item in sorted(world.get("items") or [], key=lambda one: str(one.get("made") or "")):
            if not item.get("shot") or not item.get("print"):
                continue
            try:
                made = int(str(item["print"]), 16)
            except ValueError:
                continue
            if any(prints_alike(made, one) for one in kept) and str(item.get("shot_of") or "").startswith("found-"):
                for key in ("shot", "shot_of", "shot_source", "shot_what", "print", "print_colour"):
                    item.pop(key, None)
                item.pop("find_tries", None)
                down += 1
                continue
            kept.append(made)
        if down:
            log.info("pictures hung on more than one thing let go from the later ones: %d", down)
        return down

    @staticmethod
    def _private_taken_down(world: Dict[str, Any]) -> int:
        """A PRIVATE SCREEN HUNG BEFORE, TAKEN DOWN (private_screen; 2026-11-20): the thing kept, its picture let go -
        looked for again where it asked for one. How many."""
        down = 0
        for item in world.get("items") or []:
            if item.get("shot") and private_screen({"what": item.get("shot_what")}):
                for key in ("shot", "shot_of", "shot_source", "shot_what", "print"):
                    item.pop(key, None)
                item.pop("find_tries", None)
                down += 1
        if down:
            log.info("private screens taken down from the play world's things: %d", down)
        return down

    def _ids_apart(self, world: Dict[str, Any]) -> int:
        """TWO THINGS UNDER ONE ID, PARTED (new_item_id): the later one given a new id; a picture file the other names
        too is left to that one - this one's let go, to be looked for again - one of its own copied to its new name.
        How many were parted."""
        items = world.get("items") or []
        seen: Dict[str, Dict[str, Any]] = {}
        parted = 0
        for item in items:
            ident = str(item.get("id") or "")
            if ident not in seen:
                seen[ident] = item
                continue
            other, new = seen[ident], new_item_id(world)
            item["id"] = new
            parted += 1
            for key, fields in (("shot", ("shot", "shot_of", "shot_source", "shot_what", "print")),
                                ("picture", ("picture", "picture_of", "picture_source"))):
                name = str(item.get(key) or "")
                if not name.startswith(("shot-" + ident + ".", ident + ".", "found-" + ident + ".")):
                    continue
                if name == str(other.get(key) or ""):
                    for field in fields:
                        item.pop(field, None)
                    if key == "picture":
                        item["picture"] = ""
                    item.pop("find_tries", None)
                    continue
                renamed = name.replace(ident + ".", new + ".", 1)
                try:
                    shutil.copyfile(self.folder / "pictures" / name, self.folder / "pictures" / renamed)
                    item[key] = renamed
                except OSError:
                    item.pop(key, None)
            if not item.get("look_for"):
                item.pop("find_tries", None)          # counted for the other, never for this one
        if parted:
            log.info("the play world's things parted from ids they shared: %d", parted)
        return parted

    def _place_again(self, world: Dict[str, Any]) -> None:
        """A WORLD LAID ON A GRID, PLACED AGAIN (the user, 2026-11-17: "重新摆"): in the order they were made, each place
        where there is room near its region's heart or the places before it - its things moved with it, as they stood;
        nothing lost. Once."""
        placed: List[Dict[str, Any]] = []
        for zone in sorted(world.get("zones") or [], key=lambda one: one.get("made", "")):
            zone.setdefault("span", list(places.span_of(zone)))
            region = next((one for one in world.get("regions") or [] if one["id"] == zone.get("region")),
                          (world.get("regions") or [{}])[0])
            if not region:
                placed.append(zone)
                continue
            anchor = self._anchor(world, region, zone["id"], placed=placed)
            spot = places.find_spot(world, region, zone["kind"], zone["w"], zone["h"], anchor, zone["id"],
                                    [places.zone_rect(one) for one in placed])
            if spot:
                dx, dy = spot[0] - zone["x"], spot[1] - zone["y"]
                zone["x"], zone["y"] = spot
                if zone.get("door"):
                    zone["door"] = int(zone["door"]) + dx
                for item in world.get("items") or []:
                    if item.get("zone") == zone["id"]:
                        item["x"], item["y"] = item["x"] + dx, item["y"] + dy
            zone.pop("cell", None)
            zone.pop("cells", None)
            placed.append(zone)
        world["placed"] = 2

    def save(self, world: Dict[str, Any]) -> None:
        with self._lock:
            self.folder.mkdir(parents=True, exist_ok=True)
            spare = self.path.with_suffix(".json.new")
            spare.write_text(json.dumps(world, ensure_ascii=False, indent=1), encoding="utf-8")
            # WINDOWS MAY HOLD THE FILE A MOMENT (a virus scan, the indexer, a reader just closing it): "Access is
            # denied" on the swap - tried again a few times, a little later each, before it is said (2026-11-24).
            for wait in (0.05, 0.1, 0.25, 0.5, 1.0, None):
                try:
                    spare.replace(self.path)
                    break
                except PermissionError:
                    if wait is None:
                        raise
                    time.sleep(wait)

    def world(self) -> Dict[str, Any]:
        """The world, made the first time it is asked for: a home, nothing in it but a bed and a window. THERE, IT IS
        DRAWN ON; NOT THERE - never made, or taken away - IT IS DRAWN FROM THE START (the user, 2026-11-17: "之前画的被删掉了，
        当前没有内容的时候就重画，不然就接着画"). No redrawing otherwise: no button, no version of the rules."""
        with self._lock:
            world = self.load()
            if world is not None:
                return world
            now = _now()
            start = self._start(now)
            world = {"version": 1, "born": now, "grown_at": "", "caught_up": start, "drawn_from": start, "zones": [],
                     "items": [], "growths": []}
            # DRAWN AGAIN (a world before this one designed rooms): its rooms' designs over the days drawn before are
            # "redrawn" (DESIGN_CAUSES; 2026-11-22), what they cost told apart.
            if (self.folder / ROOM_DESIGNS_FILE).exists():
                world["redrawn"] = now
            regions.migrate(world, CELL_W, CELL_H)
            # A HOUSE, NOT A VILLAGE (the user, 2026-11-19: "不要从起始村，从一个起始房子，是看不到外面的那种"): the first land
            # closed - only the house is there, no world round it - till the feeling of their days opens it
            # (_open_outside), its land imagined from that feeling.
            if self.START_CLOSED:
                world["regions"][0].update(closed=True, name="Home")
            world["placed"] = 2
            home = self._add_zone(world, "home", "Home", "Where you start and end each day.", now)
            for kind, why in (("bed", "Every day ends here, so home begins with a bed."),
                              ("window", "A window to see the world we are about to grow."),
                              ("lamp", "A lamp, for the evenings you work late.")):
                self._add_item(world, home, {"kind": kind, "name": "", "why": why, "from": ""}, now)
            self._starter_words(world)
            self.save(world)
            return world

    #: THE FIRST WORDS IN BOTH LANGUAGES (the user, 2026-11-19: "你初始的item中英翻译可以做好，这样一开始就可以切换"):
    #: what the code writes for a world just begun, put into Chinese here - switched from the first moment, nothing asked.
    STARTER_ZH = {
        "Home": "家",
        "Starting Village": "起始村庄",
        "Where everyone begins.": "每个人开始的地方。",
        "Where you start and end each day.": "你开始和结束每一天的地方。",
        "Every day ends here, so home begins with a bed.": "每一天都在这里结束，所以家从一张床开始。",
        "A window to see the world we are about to grow.": "一扇窗，看我们即将一起长出来的世界。",
        "A lamp, for the evenings you work late.": "一盏灯，陪你工作到很晚的夜里。",
        "Bed": "床", "Window": "窗户", "Lamp": "台灯",            # the things called by their kind (_words_of)
    }

    def _starter_words(self, world: Dict[str, Any]) -> None:
        """Each starting place, land and thing given its words in English and Chinese (STARTER_ZH) - kept as a
        translation would be (_translate), so it is never asked."""
        for _key, one in self._word_holders(world):
            fields = self._words_of(one)
            if fields and all(v in self.STARTER_ZH for v in fields.values()):
                one["words"] = {"en": dict(fields), "zh": {f: self.STARTER_ZH[v] for f, v in fields.items()},
                                "rule": TRANSLATE_RULE}

    def _start(self, now: str) -> str:
        """Where drawing begins: the earliest of what was kept, at most BACK_DAYS back."""
        from datetime import timedelta
        floor = (datetime.fromisoformat(now) - timedelta(days=BACK_DAYS)).isoformat(timespec="seconds")
        first = ""
        if callable(self.earliest):
            try:
                first = str(self.earliest() or "")
            except Exception:
                log.debug("the earliest of what was lived could not be read", exc_info=True)
        return max(first, floor) if first else floor

    @staticmethod
    def _today_began(now: str) -> datetime:
        """The start of the user's today (their own clock) - what is drawn reaches it: the day before, whole."""
        return datetime.fromisoformat(now).astimezone().replace(hour=0, minute=0, second=0, microsecond=0)

    def window(self, world: Dict[str, Any], now: str) -> Tuple[str, str]:
        """The days the next growth draws: from where it was caught up to, STEP_DAYS on - UP TO THE DAY BEFORE (the
        user, 2026-11-18: "为什么你现在是画到11.9就不画了，要画到前一天为止"). Drawn through yesterday already (grown
        again today, as asked), today so far."""
        from datetime import timedelta
        since = str(world.get("caught_up") or world.get("born") or now)
        try:
            began, start = self._today_began(now), datetime.fromisoformat(since)
            if start >= began:
                return since, now
            until = min(start + timedelta(days=STEP_DAYS), began)
        except ValueError:
            return since, now
        return since, until.isoformat(timespec="seconds")

    def behind(self, world: Optional[Dict[str, Any]] = None, now: Optional[str] = None) -> bool:
        """Whether any day before today is not drawn yet - grown again soon till it is (it was: more than STEP_DAYS
        behind, so a world caught up to nine days ago waited for the next day)."""
        world = world or self.load() or {}
        try:
            return datetime.fromisoformat(str(world.get("caught_up") or "")) < self._today_began(now or _now())
        except ValueError:
            return False

    # -- laid out: the same each time ------------------------------------------------------------------------------
    def _anchor(self, world: Dict[str, Any], region: Dict[str, Any], seed: str, near: str = "",
                placed: Optional[List[Dict[str, Any]]] = None) -> Tuple[float, float]:
        """Where a new place is drawn towards: the place it belongs with, if said; else, by chance, its region's heart or
        the place made last there - so places gather in loose clusters."""
        mine = [one for one in (placed if placed is not None else world["zones"]) if one.get("region") == region["id"]]
        by_id = {one["id"]: one for one in mine}
        if near in by_id:
            return places.centre(places.zone_rect(by_id[near]))
        if not mine:
            return region["ox"] + places.CELL_W / 2, region["oy"] + places.CELL_H / 2
        if places._seeded(seed, 0, 0) < 0.5:
            return places.heart({"zones": mine}, region)
        return places.centre(places.zone_rect(mine[-1]))

    def _add_zone(self, world: Dict[str, Any], kind: str, name: str, why: str, at: str,
                  region: Optional[Dict[str, Any]] = None, near: str = "",
                  towards: Optional[Tuple[float, float]] = None) -> Optional[Dict[str, Any]]:
        """A place where there is room in its region (the newest, unless said) - near what it belongs with, or towards
        a point given - None when the region has no room left."""
        region = region or world["regions"][-1]
        outdoor = bool(ZONE_KINDS.get(kind, {}).get("outdoor"))
        w, h = places.FIRST_OUTDOOR if outdoor else places.FIRST_INDOOR
        ident = new_zone_id(world)
        spot = places.find_spot(world, region, kind, w, h, towards or self._anchor(world, region, ident, near), ident)
        if spot is None:
            return None
        zone = {"id": ident, "kind": kind, "name": name[:60], "why": why[:400], "made": at, "region": region["id"],
                "span": [1, 1], "style": FIRST_STYLE.get(kind, ""), "x": spot[0], "y": spot[1], "w": w, "h": h,
                "grown": []}
        # ITS DOOR WHERE IT WAS MADE: a room grown wider keeps it - what stands beside it never ends in its way.
        zone["door"] = zone["x"] + 1 + w // 2
        world["zones"].append(zone)
        if kind == "plaza":                           # its fountain in its middle
            world["items"].append({"id": new_item_id(world), "zone": zone["id"], "kind": "fountain",
                                   "x": zone["x"] + w // 2 - 1, "y": zone["y"] + 1 + h // 2 - 1, "name": name[:60],
                                   "why": f"A square needs its fountain - {name[:40]} gathers round it.", "from": "",
                                   "made": at, "picture": ""})
        if kind == "grove":                           # its trees, scattered through it, a step apart
            fx, fy = zone["x"], zone["y"] + 1
            taken = set()
            for n in range(14):
                tx, ty = fx + 1 + (n * 5) % max(1, w - 2), fy + (n * 3 + n // 3) % max(1, h - 1)
                if any(abs(tx - a) < 2 and abs(ty - b) < 2 for a, b in taken):
                    continue
                taken.add((tx, ty))
                world["items"].append({"id": new_item_id(world), "zone": zone["id"],
                                       "kind": ("tree", "pine", "tree", "bush")[n % 4], "x": tx, "y": ty, "name": "",
                                       "why": f"One of the trees of {name[:40]}.", "from": "", "made": at, "picture": ""})
        return zone

    @staticmethod
    def floor_of(zone: Dict[str, Any]) -> Tuple[int, int, int, int]:
        """A zone's floor: left, top, width, height in tiles (inside its walls)."""
        if ZONE_KINDS.get(zone["kind"], {}).get("outdoor"):
            return zone["x"], zone["y"] + 1, zone["w"], zone["h"]
        return zone["x"] + 1, zone["y"] + 3, zone["w"], zone["h"]

    @staticmethod
    def door_of(zone: Dict[str, Any]) -> int:
        """The column of a room's door, in its bottom wall - where it was made."""
        return int(zone.get("door") or zone["x"] + 1 + zone["w"] // 2)

    def _place(self, world: Dict[str, Any], zone: Dict[str, Any], kind: str,
               size: Optional[Tuple[int, int]] = None) -> Optional[Tuple[int, int]]:
        """Where a thing of `kind` fits in `zone` - on its wall or its floor, the door's way and the row before it
        kept free; None when it is full. `size`: a thing of its own size (a keepsake), not its kind's."""
        size = tuple(size) if size else ITEM_KINDS[kind]["size"]
        outdoor = ZONE_KINDS.get(zone["kind"], {}).get("outdoor")
        taken = set()
        for one in world["items"]:
            if one["zone"] != zone["id"]:
                continue
            w, h = item_size(one)
            taken |= {(one["x"] + dx, one["y"] + dy) for dx in range(w) for dy in range(h)}
        taken |= places.inner_walls(zone) | places.pool_water(zone)
        taken |= self._great_parts_tiles(world, zone)    # an estate: its places' ground not its own
        # A keepsake as it is seen: nothing set in its ring (the user, 2026-11-26: "不要overlap").
        for one in world["items"]:
            if one["zone"] == zone["id"] and self._is_keepsake(one):
                taken |= self._shown_tiles(one)
        if places.inner_walls(zone):                   # a doorway in an inside wall kept clear on both sides
            walls = places.inner_walls(zone)
            left, top, w, h = self.floor_of(zone)
            for x in range(left, left + w):
                for y in range(top, top + h):
                    if (x, y) not in walls and (((x - 1, y) in walls and (x + 1, y) in walls)
                                                or ((x, y - 1) in walls and (x, y + 1) in walls)):
                        taken |= {(x, y), (x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)} - walls
        if ITEM_KINDS[kind].get("wall") and not outdoor:
            top = zone["y"] + 1 if size[1] >= 2 else zone["y"] + 1
            for x in range(zone["x"] + 1, zone["x"] + 1 + zone["w"] - size[0] + 1):
                spots = {(x + dx, top + dy) for dx in range(size[0]) for dy in range(size[1])}
                if not spots & taken:
                    return x, top
            if kind != "frame":
                return None                           # a frame may stand on the floor when the walls are full
        left, top, w, h = self.floor_of(zone)
        door = None if outdoor else self.door_of(zone)
        # SPREAD ROUND A BUILDING'S ROOMS: the room inside it with fewest things first (one room, for one cell).
        rooms = places.rooms_of(zone, (left, top, w, h))
        mine = [(one["x"], one["y"]) for one in world["items"] if one["zone"] == zone["id"]]
        rooms.sort(key=lambda r: sum(1 for x, y in mine if r[0] <= x < r[2] and r[1] <= y < r[3]))
        for rx0, ry0, rx1, ry1 in rooms:
            for y in range(ry0, min(ry1, top + h - 1) - size[1] + 1):   # the floor's last row kept: the way along
                for x in range(rx0, rx1 - size[0] + 1):
                    spots = {(x + dx, y + dy) for dx in range(size[0]) for dy in range(size[1])}
                    if spots & taken or (door is not None and any(door <= sx < door + DOOR_W for sx, _sy in spots)):
                        continue
                    return x, y
        return None

    def _most(self, zone: Dict[str, Any]) -> Tuple[int, int]:
        outdoor = bool(ZONE_KINDS.get(zone["kind"], {}).get("outdoor"))
        return places.most_size(places.span_of(zone), CELL_W, CELL_H, outdoor)

    #: A room's floor for its cards (the user, 2026-11-19: "对于这种过分拥挤的，可以给与更大的位置"): this many tiles to
    #: begin with, and this many more for each card it holds - each card a thing or a few, with room to walk between.
    ROOM_BASE_TILES, TILES_A_CARD = 36, 9
    #: The blocks a room may grow over for its cards, smallest first (cells across, down).
    CARD_SPANS = ((1, 1), (2, 1), (1, 2), (2, 2), (3, 2), (2, 3), (3, 3), (4, 3), (4, 4))

    def _fit_to_cards(self, world: Dict[str, Any], zone: Dict[str, Any], cards: int, at: str = "") -> bool:
        """A ROOM AS LARGE AS ITS WORK, BEFORE IT IS DESIGNED: its floor - the tiles one can stand on, its outline's
        (a star, a triangle) and walls taken off - ROOM_BASE_TILES and TILES_A_CARD for each card; over more cells if
        one does not hold it; never made smaller, a great ground's part kept as its plan made it. A PLACE ONCE PUT
        DOWN NEVER MOVES (the user, 2026-11-22: "我觉得可以" - asked why Play's layout changed so much each day; it was
        moved to free ground, or to a land of its own, when it could not grow where it stood): it takes the free
        ground beside it, its things and its door where they are (_grow_in_place); where that ground is not free, it
        gets AN ANNEX beside it for the rest (_add_annex) - its own small design, what was designed here kept as it
        is. The world has no floors above, so an annex alone. Whether it grew or was given one."""
        if zone.get("plot") or zone.get("great") or zone.get("in_great") or not (cards or zone.get("shape")):
            return False
        want = self.ROOM_BASE_TILES + self.TILES_A_CARD * cards
        floor = lambda w, h: len(self._floor_tiles({**zone, "w": w, "h": h}))  # noqa: E731   (its door where it is)
        if floor(zone["w"], zone["h"]) >= want:
            return False
        target = self._size_for(zone, want)
        if target is None:
            return False
        span, (w, h) = target
        if (w, h) != (zone["w"], zone["h"]) and floor(w, h) > floor(zone["w"], zone["h"]) \
                and self._grow_in_place(world, zone, w, h, span):
            zone.setdefault("grown", []).append({"at": at, "what": f"{zone['w']} x {zone['h']}", "how": "where it stood",
                                                 "why": f"room for its {cards} cards" if cards else "room in its outline"})
            log.info("a room grown for its cards where it stands: %s to %d x %d", zone.get("name"), zone["w"], zone["h"])
            return True
        # NOT FREE BESIDE IT: what it cannot hold goes to an annex - the cards beyond what its floor holds (an outline
        # with no work in it is left as it is).
        if not cards:
            return False
        held = max(0, (floor(zone["w"], zone["h"]) - self.ROOM_BASE_TILES) // self.TILES_A_CARD)
        rest = max(1, cards - held)
        annex = self._add_annex(world, zone, self.ROOM_BASE_TILES + self.TILES_A_CARD * rest, at or _now(),
                                f"room for {rest} more of its cards")
        if annex is None:
            log.info("a room could not be made large enough where it stands, nor given an annex: %s", zone.get("name"))
            return False
        return True

    def _size_for(self, zone: Dict[str, Any], want: int) -> Optional[Tuple[Tuple[int, int], Tuple[int, int]]]:
        """The size a place would need for `want` tiles of floor, its shape kept - the shorter side grown first - over
        the smallest span that holds it (the largest when none does): (span, (w, h)); None when it is at its largest."""
        floor = lambda w, h: len(self._floor_tiles({**zone, "w": w, "h": h}))  # noqa: E731
        outdoor = bool(ZONE_KINDS.get(zone["kind"], {}).get("outdoor"))
        here = places.span_of(zone)

        def grown_to(span: Tuple[int, int]) -> Tuple[int, int]:
            most_w, most_h = places.most_size(span, CELL_W, CELL_H, outdoor)
            w, h = max(zone["w"], 1), max(zone["h"], 1)
            while floor(w, h) < want and (w < most_w or h < most_h):
                if (h < most_h and h * most_w <= w * most_h) or w >= most_w:
                    h += 1
                else:
                    w += 1
            return w, h

        spans = [s for s in self.CARD_SPANS if s[0] >= here[0] and s[1] >= here[1]]
        if not spans:
            return None
        return next(((s, grown_to(s)) for s in spans if floor(*grown_to(s)) >= want), None) \
            or (spans[-1], grown_to(spans[-1]))

    def _grow_in_place(self, world: Dict[str, Any], zone: Dict[str, Any], w: int, h: int,
                       span: Optional[Tuple[int, int]] = None, keep_things: bool = True) -> bool:
        """GROWN WHERE IT STANDS, OVER THE FREE GROUND BESIDE IT (the user, 2026-11-22: "我觉得可以"): its corner (x, y)
        and its door kept, only wider to the right and deeper below - into ground no other place, no landmark's square
        and no land's edge takes (GAP kept round each), inside its land's outline if it stood inside it. KEEP_THINGS
        (all but a redesign, which lays them out again): every thing of it still stands where it does - on its floor
        as the grown room's outline and inside walls fall, off a new doorway - and every part of it walked to before
        is walked to still, from its door. Never smaller. Whether it grew."""
        if w < zone["w"] or h < zone["h"] or (w, h) == (zone["w"], zone["h"]):
            return False
        region = next((one for one in world.get("regions") or [] if one["id"] == zone.get("region")),
                      (world.get("regions") or [{}])[0])
        grown = {**zone, "w": w, "h": h, **({"span": list(span)} if span else {})}
        r = places.zone_rect(grown)
        if region and "ox" in region and "oy" in region:
            b = places.bounds(region)
            if r[0] < b[0] or r[1] < b[1] or r[2] > b[2] or r[3] > b[3]:
                return False
            if places.within_shape(region, places.zone_rect(zone)) and not places.within_shape(region, r):
                return False                             # it stood inside its land's outline: it stays inside it
        # Every other place, but the project's ground it stands on (open ground, its own); the landmarks' squares.
        taken = [places.zone_rect(one) for one in world["zones"] if one["id"] != zone["id"]
                 and not (one.get("plot") and self._stands_on(zone, one))]
        taken += [sq for sq in (places.square(one) for one in world.get("regions") or []) if sq]
        if any(r[0] < g[2] + places.GAP and r[2] > g[0] - places.GAP and r[1] < g[3] + places.GAP and r[3] > g[1] - places.GAP
               for g in taken):
            return False
        if keep_things:
            mine = [one for one in world["items"] if one.get("zone") == zone["id"]]
            floor_now, floor_then = self._floor_tiles(zone), self._floor_tiles(grown)
            doorways = places.inner_doorways(grown) - places.inner_doorways(zone)
            for one in mine:
                spec = ITEM_KINDS.get(one.get("kind") or "") or {}
                if spec.get("wall") and indoors(zone) and one["y"] < zone["y"] + 3:
                    continue                             # on its top wall, which only grows longer
                tiles = self._tiles_of(one)
                if tiles <= floor_now and not tiles <= floor_then:
                    return False                         # a new wall or outline through it
                if tiles & doorways and not (one.get("hang") or one.get("on") or spec.get("under")):
                    return False                         # standing in a new doorway
            if (self._walked_from_door(zone, floor_now, mine) & floor_then) - self._walked_from_door(grown, floor_then, mine):
                return False                             # a part walked to before no longer is (a new wall's own tiles aside)
        zone.update(w=w, h=h)
        if span:
            zone["span"] = list(span)
        return True

    @staticmethod
    def _great_parts_tiles(world: Dict[str, Any], zone: Dict[str, Any]) -> set:
        """A PROJECT'S ESTATE: THE GROUND ITS OWN PLACES STAND ON - its halls AND its open places, a garden, a yard (the
        user, 2026-12-02: "A+ C" - its things were laid on two gardens standing on it, over theirs, only its halls
        left out) - never its open ground. None for any other place."""
        if not zone.get("great"):
            return set()
        tiles = set()
        for one in world.get("zones") or []:
            if one.get("in_great") == zone["great"] and one.get("id") != zone.get("id"):
                x0, y0, x1, y1 = places.zone_rect(one)
                tiles |= {(x, y) for x in range(x0, x1) for y in range(y0, y1)}
        return tiles

    def _great_parts_apart(self, world: Dict[str, Any]) -> int:
        """WHAT AN ESTATE LAID ON ITS OWN PLACES, MOVED TO ITS OPEN GROUND (the user, 2026-12-02: "A+ C" - fourteen of its
        things over two gardens' and their things): each thing of the estate standing on ground one of its places
        stands on, put where a keepsake of its size would go (_keepsake_spot - its places' ground never) - or, its
        outline's open ground too small for it (an estate's places may take most of it), on the nearest ground in its
        box that nothing stands on (`_open_spot`) - what was set on it with it; one with no room at all left where it
        is. How many were moved."""
        moved = 0
        for zone in list(world.get("zones") or []):
            parts = self._great_parts_tiles(world, zone)
            if not parts:
                continue
            over = [o for o in world.get("items") or [] if o.get("zone") == zone["id"]
                    and not (o.get("on") or o.get("hang")) and self._tiles_of(o) & parts]
            if not over:
                continue
            # ITS OWN GROUND FIRST, GROWN IF IT MUST BE (the user, 2026-12-02: "都可以" - _enlarge_great): as much more as
            # those that find no spot on it now need.
            homeless = [one for one in over if self._spot_apart(world, zone, one) is None]
            if homeless:
                want = sum((item_size(one)[0] + 2) * (item_size(one)[1] + 2) for one in homeless)
                self._enlarge_great(world, zone, "its things on its own places", _now(), want)
            annexes = [z for z in world["zones"] if z.get("annex_of") == zone["id"]]
            for one in over:
                w, h = item_size(one)
                to, spot = zone, self._spot_apart(world, zone, one)
                for annex in annexes:
                    if spot is None:
                        to, spot = annex, self._spot_apart(world, annex, one)
                if spot is None:
                    to = zone
                    at = world["items"].index(one)
                    world["items"].pop(at)
                    spot = self._open_spot(world, zone, w, h, (one["x"], one["y"])) or \
                        self._open_spot(world, zone, w, h, (one["x"], one["y"]), self.OPEN_SPREAD)
                    world["items"].insert(at, one)
                if spot is None:
                    continue
                dx, dy = spot[0] - one["x"], spot[1] - one["y"]
                for this in world["items"]:
                    if this is one or (this.get("zone") == zone["id"] and one.get("id")
                                       and one["id"] in (this.get("on"), this.get("hang"))):
                        this["x"], this["y"] = this["x"] + dx, this["y"] + dy
                        this["zone"] = to["id"]
                moved += 1
        if moved:
            log.info("things of an estate moved off its own places to its open ground: %d", moved)
        return moved

    def _spot_apart(self, world: Dict[str, Any], zone: Dict[str, Any], one: Dict[str, Any]) -> Optional[Tuple[int, int]]:
        """Where a thing would go on `zone`, itself out of the way (_great_parts_apart): its place in the list kept."""
        w, h = item_size(one)
        at = world["items"].index(one)
        world["items"].pop(at)
        try:
            return self._keepsake_spot(world, zone, w, h)
        finally:
            world["items"].insert(at, one)

    def _ground_free(self, world: Dict[str, Any], grown: Dict[str, Any], own: set) -> bool:
        """WHETHER A GREAT GROUND MAY STAND AS `grown` (x, y, w, h): in its land, inside its land's outline if it stood
        inside it, GAP off every place not its own (`own`: its id, its places') and every landmark's square."""
        region = next((one for one in world.get("regions") or [] if one["id"] == grown.get("region")), None)
        r = places.zone_rect(grown)
        if region and "ox" in region and "oy" in region:
            b = places.bounds(region)
            if r[0] < b[0] or r[1] < b[1] or r[2] > b[2] or r[3] > b[3]:
                return False
            if not places.within_shape(region, r) and (grown.get("_was_inside") is None or grown["_was_inside"]):
                return False
        taken = [places.zone_rect(one) for one in world["zones"] if one["id"] not in own]
        taken += [sq for sq in (places.square(one) for one in world.get("regions") or []) if sq]
        return not any(r[0] < g[2] + places.GAP and r[2] > g[0] - places.GAP and r[1] < g[3] + places.GAP
                       and r[3] > g[1] - places.GAP for g in taken)

    def _ground_own(self, world: Dict[str, Any], zone: Dict[str, Any]) -> set:
        """A great ground's own: itself and its places."""
        return {zone["id"]} | {z["id"] for z in world["zones"] if zone.get("great") and z.get("in_great") == zone["great"]}

    #: How far a great ground is tried grown at most, rows or columns (_grow_great).
    GREAT_GROW_MOST = 30

    def _grow_great(self, world: Dict[str, Any], zone: Dict[str, Any], want: int) -> bool:
        """A GREAT GROUND GROWN WHERE IT STANDS (the user, 2026-12-02: "自动扩大时按上表的顺序走：长方形直接扩 → 能延长的就
        延长 → 不行就接弯边凸起"): `want` tiles more of open ground, over free ground only (_ground_free - its own places
        in it never in the way), its outline as it was and every thing and place of it where it stands:
        a rectangle made larger; an outline with open ends (playgreat.OPEN_ENDED - a band, a parallelogram) made LONGER
        along itself, its outline reckoned over its old box going on past it; else - and any outline closed all round -
        a ROUNDED LOBE joined to it below or to its right ("added": a blob of its own box, reaching two rows into it so
        the join is round). The least growth that gives `want`; else the most there is room for, if a little.
        Whether it grew."""
        floor = self._floor_tiles(zone)
        if not floor or want <= 0:
            return False
        fx, fy, fw, fh = zone["x"], zone["y"] + 1, zone["w"], zone["h"]
        shape = copy.deepcopy(zone.get("shape") or {"kind": "rect"})
        kind = str(shape.get("kind") or "rect")
        own = self._ground_own(world, zone)
        region = next((one for one in world.get("regions") or [] if one["id"] == zone.get("region")), None)
        was_inside = bool(region and "ox" in region and places.within_shape(region, places.zone_rect(zone)))
        based = {**shape, "box": shape.get("box") or [fx, fy, fw, fh]}
        tries: List[Tuple[int, str, Tuple[int, int, int, int], Dict[str, Any]]] = []   # (more box, way, l/t/r/b, shape)
        if kind == "rect" and not shape.get("added"):
            for d in range(1, self.GREAT_GROW_MOST + 1):
                tries += [(fw * d, "larger", (0, 0, 0, d), shape), (fh * d, "larger", (0, 0, d, 0), shape)]
        elif kind in great.OPEN_ENDED:
            for d in range(1, self.GREAT_GROW_MOST + 1):
                e = max(1, round(d * fw / max(1, fh)))
                for t, b in ((0, d), (d, 0)):
                    for l, r in ((0, 0), (0, e), (e, 0)):
                        tries.append(((fw + l + r) * (fh + d) - fw * fh, "longer", (l, t, r, b), based))
                tries += [(fh * d, "longer", (d, 0, 0, 0), based), (fh * d, "longer", (0, 0, d, 0), based)]
        bottom = max(y for _, y in floor)
        xs = [x for x, y in floor if y == bottom]
        right = max(x for x, _ in floor)
        ys = [y for x, y in floor if x == right]
        a0, a1 = min(xs) - 1, max(xs) + 2
        b0, b1 = min(ys) - 1, max(ys) + 2
        if a1 - a0 < 6:
            a0, a1 = a0 - (6 - (a1 - a0)) // 2, a0 - (6 - (a1 - a0)) // 2 + 6
        if b1 - b0 < 6:
            b0, b1 = b0 - (6 - (b1 - b0)) // 2, b0 - (6 - (b1 - b0)) // 2 + 6
        lobes = []
        had = list(based.get("added") or [])
        for d in range(2, self.GREAT_GROW_MOST + 1):     # a lobe: reaching two rows into it, d past it
            under = [a0, bottom - 1, a1 - a0, d + 2]     # below its last row of ground
            lobes.append(((a1 - a0) * d, "lobe", (max(0, fx - a0), 0, max(0, a1 - fx - fw), max(0, bottom + 1 + d - fy - fh)),
                          {**based, "added": had + [under]}))
            side = [right - 1, b0, d + 2, b1 - b0]       # right of its last column of ground
            lobes.append(((b1 - b0) * d, "lobe", (0, max(0, fy - b0), max(0, right + 1 + d - fx - fw), max(0, b1 - fy - fh)),
                          {**based, "added": had + [side]}))
        tries = sorted(tries, key=lambda one: one[0]) + sorted(lobes, key=lambda one: one[0])
        best = None
        for _, way, (l, t, r, b), outline in tries:
            grown = {**zone, "x": fx - l, "y": zone["y"] - t, "w": fw + l + r, "h": fh + t + b, "shape": outline,
                     "_was_inside": was_inside}
            if not self._ground_free(world, grown, own):
                continue
            now = self._floor_tiles(grown)
            if not floor <= now:
                continue                                 # never a tile of it lost
            gained = len(now - floor)
            if gained >= want:
                best = (gained, way, grown)
                break
            if gained >= self.ROOM_BASE_TILES // 3 and (best is None or gained > best[0]):
                best = (gained, way, grown)
        if best is None:
            return False
        gained, way, grown = best
        if (grown["x"], grown["y"]) != (zone["x"], zone["y"]) and not zone.get("door"):
            zone["door"] = self.door_of(zone)            # its way in where it was
        before = zone["w"] * zone["h"]
        zone.update({k: grown[k] for k in ("x", "y", "w", "h", "shape")})
        kept = (world.get("great") or {}).get(str(zone.get("great") or ""))
        if kept and kept.get("area"):                    # its own growth never taken for its places' (GREAT_REDO_GROWN)
            kept["area"] = int(kept["area"]) + zone["w"] * zone["h"] - before
        log.info("a great ground grown where it stands: %s (%d more tiles of ground, %s)", zone.get("name"), gained, way)
        return True

    def _move_great(self, world: Dict[str, Any], zone: Dict[str, Any], want: int, at: str, own_land: bool) -> bool:
        """A GREAT GROUND MOVED WHOLE, THEN GROWN (the user, 2026-12-02: "都可以"): to the nearest free ground in its land
        that holds it and `want` tiles more - or, `own_land`, in a land of its own (_district) - its places, its things,
        their doors carried with it where they stood in it; then grown there (_grow_great). Put back where it was if it
        cannot be. Whether it was."""
        pid = str(zone.get("great") or "")
        group = [z for z in world["zones"] if z["id"] in self._ground_own(world, zone)]
        ids = {z["id"] for z in group}
        region = next((one for one in world.get("regions") or [] if one["id"] == zone.get("region")), None)
        if own_land:
            try:
                region = self._district(world, pid, zone, at, name=str(zone.get("name") or ""),
                                        area=int(zone["w"] * zone["h"] * 1.5) + want)
            except Exception:
                log.info("no land of its own could be opened for %s", zone.get("name"), exc_info=True)
                return False
        if region is None:
            return False
        more = math.ceil(want / max(1, zone["w"])) + 2
        others = [places.zone_rect(one) for one in world["zones"] if one["id"] not in ids]
        anchor = places.heart(world, region) if own_land else (zone["x"] + zone["w"] / 2, zone["y"] + zone["h"] / 2)
        spot = places.find_spot(world, region, "estate", zone["w"], zone["h"] + more, anchor, pid, others)
        if spot is None or (not own_land and tuple(spot) == (zone["x"], zone["y"])):
            return False
        was = copy.deepcopy({"zones": group, "items": [o for o in world["items"] if o.get("zone") in ids],
                             "great": (world.get("great") or {}).get(pid)})
        self._shift_great(world, group, spot[0] - zone["x"], spot[1] - zone["y"], region["id"])
        if self._grow_great(world, zone, want):
            return True
        for one in was["zones"]:                         # put back as it was
            here = next(z for z in world["zones"] if z["id"] == one["id"])
            here.clear()
            here.update(one)
        back = {o["id"]: o for o in was["items"] if o.get("id")}
        for one in world["items"]:
            if one.get("id") in back:
                one.clear()
                one.update(back[one["id"]])
        if was["great"] is not None:
            world["great"][pid] = was["great"]
        return False

    @staticmethod
    def _shift_great(world: Dict[str, Any], group: List[Dict[str, Any]], dx: int, dy: int, region: str) -> None:
        """A great ground and its places moved by dx, dy into `region`: each one's corner, door, inner doors and grown
        ground, their things; its kept box."""
        ids = {z["id"] for z in group}
        for z in group:
            z["x"], z["y"], z["region"] = z["x"] + dx, z["y"] + dy, region
            if z.get("door"):
                z["door"] = int(z["door"]) + dx
            for door in z.get("inner_doors") or []:
                door["x"], door["y"] = door["x"] + dx, door["y"] + dy
            shape = z.get("shape") or {}
            if shape.get("box"):
                shape["box"] = [shape["box"][0] + dx, shape["box"][1] + dy, shape["box"][2], shape["box"][3]]
            if shape.get("added"):
                shape["added"] = [[a[0] + dx, a[1] + dy, a[2], a[3]] for a in shape["added"]]
            kept = (world.get("great") or {}).get(str(z.get("great") or ""))
            if kept and kept.get("box"):
                b = kept["box"]
                kept["box"] = [b[0] + dx, b[1] + dy, b[2], b[3]]
        for one in world["items"]:
            if one.get("zone") in ids:
                one["x"], one["y"] = one["x"] + dx, one["y"] + dy

    def _enlarge_great(self, world: Dict[str, Any], zone: Dict[str, Any], why: str, at: str, want: int = 0) -> bool:
        """A GREAT GROUND FULL, MADE LARGER (the user, 2026-12-02: "如果大地扩大地不够了怎么办" - then "都可以" to the
        order): grown where it stands (_grow_great); else an annex of open ground beside it (_add_annex - one at a time,
        another only once the last is full); else moved whole in its land to more room, then grown (_move_great); else
        into a land of its own (_move_great own_land). Never designed again for it (its calls the project's own). `want`:
        the open ground it needs - a quarter more of what it has, ROOM_BASE_TILES at least, when not said. Whether it
        was."""
        open_now = len(self._floor_tiles(zone) - self._great_parts_tiles(world, zone))
        want = int(want or max(self.ROOM_BASE_TILES, open_now // 4))
        how = None
        if self._grow_great(world, zone, want):
            how = "where it stood"
        else:
            annexes = [z for z in world["zones"] if z.get("annex_of") == zone["id"]]
            if annexes and not self._full(world, annexes[-1]):
                log.info("a great ground's enlargement passed over: its annex has room still (%s)", zone.get("name"))
                return False
            if self._add_annex(world, zone, want, at, why or "more room") is not None:
                return True
            if self._move_great(world, zone, want, at, own_land=False):
                how = "moved to more room"
            elif self._move_great(world, zone, want, at, own_land=True):
                how = "moved to a land of its own"
        if how is None:
            # THE LAST WAY, DESIGNED AGAIN LARGER (the user, 2026-12-02: "整块重画做一个兜底，只在完全做不出来的时候做（因为花很
            # 多token)"): asked of the next growth (_great_grounds - its survey, its plan, its design: the model's calls),
            # never here, under the world's lock.
            kept = (world.get("great") or {}).get(str(zone.get("great") or ""))
            if kept is not None and not kept.get("redo"):
                kept["redo"] = {"at": at, "want": want, "why": why[:300]}
            log.info("a great ground could not be made larger: %s - designed again larger at the next growth",
                     zone.get("name"))
            return False
        zone.setdefault("grown", []).append({"at": at, "what": f"{zone['w']} x {zone['h']}", "how": how,
                                             "why": why[:300]})
        return True

    #: How far past an estate's box a thing of it too large for its open ground may stand (_great_parts_apart).
    OPEN_SPREAD = 6

    def _open_spot(self, world: Dict[str, Any], zone: Dict[str, Any], w: int, h: int,
                   near: Tuple[int, int], spread: int = 0) -> Optional[Tuple[int, int]]:
        """THE NEAREST GROUND IN AN ESTATE'S BOX A THING OF w x h MAY STAND ON (_great_parts_apart): never another place's
        ground, never over anything standing nor a keepsake's ring; its outline's own ground first. `spread`: as far past
        its box - on its land, inside the land's outline, a tile off every other place. None when none."""
        bx0, by0, bx1, by1 = places.zone_rect(zone)
        x0, y0, x1, y1 = bx0 - spread, by0 - spread, bx1 + spread, by1 + spread
        region = next((one for one in world.get("regions") or [] if one.get("id") == zone.get("region")), None)
        if spread and region and "ox" in region and "oy" in region:
            b = places.bounds(region)
            x0, y0, x1, y1 = max(x0, b[0]), max(y0, b[1]), min(x1, b[2]), min(y1, b[3])
        taken = set(self._great_parts_tiles(world, zone))
        for other in world.get("zones") or []:
            if other.get("id") != zone.get("id"):
                a, b, c, d = places.zone_rect(other)
                pad = 1 if spread else 0
                taken |= {(x, y) for x in range(a - pad, c + pad) for y in range(b - pad, d + pad)}
        for one in world.get("items") or []:
            taken |= self._shown_tiles(one)
        floor = self._floor_tiles(zone)
        best = None
        for y in range(y0, y1 - h + 1):
            for x in range(x0, x1 - w + 1):
                tiles = {(x + dx, y + dy) for dx in range(w) for dy in range(h)}
                if tiles & taken or self._shown_tiles({"kind": "keepsake", "x": x, "y": y, "w": w, "h": h}) & taken:
                    continue
                boxed = bx0 <= x and by0 <= y and x + w <= bx1 and y + h <= by1
                if not boxed and region and "ox" in region and not places.within_shape(region, (x, y, x + w, y + h)):
                    continue
                rank = (not boxed, not tiles <= floor, abs(x - near[0]) + abs(y - near[1]))
                if best is None or rank < best[0]:
                    best = (rank, (x, y))
        return best[1] if best else None

    @staticmethod
    def _stands_on(zone: Dict[str, Any], ground: Dict[str, Any]) -> bool:
        """Whether a place stands inside a project's ground (its rect within the ground's)."""
        r, g = places.zone_rect(zone), places.zone_rect(ground)
        return ground.get("region") == zone.get("region") and g[0] <= r[0] and g[1] <= r[1] and r[2] <= g[2] and r[3] <= g[3]

    def _walked_from_door(self, zone: Dict[str, Any], floor: set, items: List[Dict[str, Any]]) -> set:
        """The floor walked to from a place's door (an open place's, or a room open in front: its whole front row) over
        what nothing stands on."""
        covered = set()
        for one in items:
            spec = ITEM_KINDS.get(one.get("kind") or "") or {}
            if not spec.get("wall") and not spec.get("under") and not one.get("on") and not one.get("hang"):
                covered |= self._tiles_of(one)
        free = floor - covered
        if not free:
            return set()
        bottom = max(y for _x, y in floor)
        if self._has_door(zone):
            starts = [(int(zone["door"]) + d, bottom) for d in range(DOOR_W)]
        else:
            starts = [(x, y) for x, y in floor if y == bottom]
        seen, todo = set(), [one for one in starts if one in free]
        while todo:
            at = todo.pop()
            if at in seen or at not in free:
                continue
            seen.add(at)
            todo += [(at[0] + 1, at[1]), (at[0] - 1, at[1]), (at[0], at[1] + 1), (at[0], at[1] - 1)]
        return seen

    #: How far an annex is looked for from its room, at first (find_spot takes the nearest free ground to it).
    ANNEX_BESIDE = 2

    def _add_annex(self, world: Dict[str, Any], zone: Dict[str, Any], want: int, at: str,
                   why: str) -> Optional[Dict[str, Any]]:
        """AN ANNEX BESIDE IT (the user, 2026-11-22: "我觉得可以" - a place that cannot grow where it stands gets an annex
        beside it, never moved): a place of its kind and style on the nearest free ground beside it in its land, as
        large as `want` tiles of floor need (its shape the code's plain one), joined to it ("annex_of") and of its work
        ("part_of"), designed on its own (play_world_room:annex) - the room it belongs to left as it is. An annex's annex
        is its room's. None when its land has no free ground for it."""
        root = next((z for z in world["zones"] if z["id"] == zone.get("annex_of")), None) or zone
        region = next((r for r in world.get("regions") or [] if r["id"] == root.get("region")), None)
        if region is None:
            return None
        kind = root["kind"]
        outdoor = bool(ZONE_KINDS.get(kind, {}).get("outdoor"))
        w, h = places.FIRST_OUTDOOR if outdoor else places.FIRST_INDOOR
        ident = new_zone_id(world)
        annex = {"id": ident, "kind": kind, "name": str(root.get("name") or "")[:60], "why": why[:400], "made": at,
                 "region": region["id"], "span": [1, 1], "style": root.get("style", ""), "x": 0, "y": 0, "w": w, "h": h,
                 "grown": [], "annex_of": root["id"]}
        task = str(root.get("task") or root.get("part_of") or (root.get("tasks") or [""])[0] or "")
        if task:
            annex["part_of"] = task
        for key in ("task_title", "form", "days"):
            if root.get(key):
                annex[key] = copy.deepcopy(root[key])
        size = self._size_for(annex, want)
        if size is not None:
            annex["span"], (annex["w"], annex["h"]) = list(size[0]), size[1]
        rect = places.zone_rect(root)
        cy = (rect[1] + rect[3]) / 2
        anchor = (rect[2] + places.GAP + self.ANNEX_BESIDE + annex["w"] / 2, cy)       # to its right, else nearest
        # On the project's ground it stands on, if there is room there (a ground's places are gathered into it), else
        # beside it in its land.
        ground = next((z for z in world["zones"] if z.get("plot") and not z.get("great") and self._stands_on(root, z)), None)
        spot = None
        if ground is not None:
            inside = (ground["x"], ground["y"] + 1, ground["x"] + ground["w"], ground["y"] + 1 + ground["h"])
            spot = places.find_spot(world, region, kind, annex["w"], annex["h"], anchor, ident,
                                    [places.zone_rect(one) for one in world["zones"] if not one.get("plot")], inside)
        if spot is None:
            spot = places.find_spot(world, region, kind, annex["w"], annex["h"], anchor, ident)
        if spot is None:
            return None
        annex["x"], annex["y"] = spot
        annex["door"] = annex["x"] + 1 + annex["w"] // 2
        world["zones"].append(annex)
        root.setdefault("annexes", []).append(ident)
        root.setdefault("grown", []).append({"at": at, "what": f"an annex beside it, {annex['w']} x {annex['h']}",
                                             "how": "an annex beside it", "why": why[:300]})
        log.info("a room given an annex beside it: %s (%d x %d)", root.get("name"), annex["w"], annex["h"])
        return annex

    def _grow_room(self, world: Dict[str, Any], zone: Dict[str, Any], at: str, why: str) -> bool:
        """A room full made larger within its cells - deeper first, then wider - where the ground beside it is free,
        its things where they are (_grow_in_place; 2026-11-22); its growth kept with its date. Whether it could be
        (beyond its cells it is the model's to enlarge or redesign)."""
        most_w, most_h = self._most(zone)
        grown = (zone["h"] < most_h and self._grow_in_place(world, zone, zone["w"], zone["h"] + 1)) or \
            (zone["w"] < most_w and self._grow_in_place(world, zone, zone["w"] + 1, zone["h"]))
        if not grown:
            return False
        zone["grown"].append({"at": at, "what": f"{zone['w']} x {zone['h']}", "why": why[:300]})
        return True

    def _add_item(self, world: Dict[str, Any], zone: Dict[str, Any], said: Dict[str, Any], at: str,
                  picture: str = "") -> Optional[Dict[str, Any]]:
        kind = said["kind"]
        if alive(kind):
            return None                                  # an animal walks about on its own, never stands still here
        spot = self._place(world, zone, kind)
        while spot is None and self._grow_room(world, zone, at, f"room for {said.get('name') or kind}"):
            spot = self._place(world, zone, kind)
        if spot is None:
            # FULL AT ITS LARGEST: nothing more here - no room beside it made by itself (a new place is for new
            # content only); the model is told it is full, to enlarge it or redesign it.
            return None
        item = {"id": new_item_id(world), "zone": zone["id"], "kind": kind,
                "x": spot[0], "y": spot[1], "name": str(said.get("name") or "")[:60],
                "why": str(said.get("why") or "")[:500], "from": str(said.get("from") or "")[:200],
                "made": at, "picture": picture, **({"task": str(said["task"])[:40]} if said.get("task") else {})}
        world["items"].append(item)
        return item

    # -- grown -----------------------------------------------------------------------------------------------------
    def grow(self, now: Optional[str] = None) -> Dict[str, Any]:
        """THE DAY'S GROWTH: what the user lived lately, and what is here, given the model; what it adds laid out and
        kept, each thing and room with its date. What was added: {"zones": n, "items": n} (or {"error"})."""
        # ITS OWN FUNCTION, SWITCHED OFF APART (the user, 2026-11-17: "生成world要作为一个单独的function, 能够关掉（计算token
        # 用量，关掉之后world还在，但是不能增长)"): off, the world is still there to walk in; nothing grows, no model asked.
        if not self.on():
            return {"error": "the play world's growing is switched off"}
        if self.paused():
            return {"error": "the play world's drawing is paused"}
        # NOT ENOUGH TOKENS, NOT AN ERROR (the user, 2026-11-22): while its calls wait nothing is asked and nothing moves;
        # the growth goes on from where it was once they go again (`held`).
        held = self.held()
        if held:
            # KEPT AS A CALL HELD IS, to be grown once the room comes back (the user, 2026-11-23; models/usage_resume.py).
            from ..models import usage_budget
            usage_budget.note_held(TASK)
            return {"error": self.held_words(held), "held": held}
        if not self._growing.acquire(blocking=False):
            return {"error": "growing already"}
        try:
            return self._grow(now or _now())
        finally:
            self._growing.release()

    def _grow(self, at: str) -> Dict[str, Any]:
        from ..common.languages import in_display
        from ..models.answers import read_text
        world = self.world()
        since, until = self.window(world, at)
        self._drawing = (since, until)                   # the days drawn now: a room's design "redrawn" over them
        about = lived = ""
        if callable(self.context):
            try:
                about = str(self.context() or "")
            except Exception:
                log.debug("who the user is could not be read for the world", exc_info=True)
        if callable(self.history):
            try:
                lived = str(self.history(since, until) or "")
            except Exception:
                log.debug("what the user lived could not be read for the world", exc_info=True)
        offered = []
        if callable(self.pictures):
            try:
                offered = [one for one in list(self.pictures() or []) if not private_screen(one)][:MOST_OFFERED]
            except Exception:
                log.debug("the user's pictures could not be offered to the world", exc_info=True)
            # Not offered again: a picture shown already, or one alike it.
            shown = [made[0] for made in (self._print_of(one) for one in world["items"]) if made]
            if shown:
                offered = [one for one in offered
                           if not any(prints_alike((picture_print(one.get("path")) or (-1, 0))[0], s) for s in shown)]
        here = {"zones": [{"id": one["id"], "kind": one["kind"], "name": one["name"], "made": one["made"][:10],
                           **({"concept": one["concept"]} if one.get("concept") else {}),
                           **({"sparse": True} if self._sparse(world, one) else {}),
                           **({"free": f"{round(100 * self._free_share(world, one))}%"} if one.get("task") else {}),
                           "style": one.get("style", ""), "scale": "x".join(map(str, places.span_of(one))),
                           "music": (one.get("music") or {}).get("track") or ("its own tune" if one.get("music") else ""),
                           "size": f"{one['w']} x {one['h']}", **({"full": True} if self._full(world, one) else {})}
                          for one in world["zones"]],
                "items": [{"zone": one["zone"], "kind": one["kind"], "name": one["name"], "made": one["made"][:10]}
                          for one in world["items"] if not one.get("carried")][-80:]}
        current = world["regions"][-1]
        here["region_now"] = {key: current.get(key) for key in ("name", "starter", *regions.SETTINGS)}
        opening = regions.may_leave(world, self.drawn_days(world))
        # A FULL LAND GROWS WIDER FIRST (the user, 2026-11-24: "这个land就会越来越大，但不是新land"): over the region cells
        # beside it (_widen_land); only one that cannot is followed by more land of its theme.
        if opening == "full" and self._widen_land(world, current):
            opening = regions.may_leave(world, self.drawn_days(world))
        looked = self._looked(since, until, lived, about)
        chosen = self._themes(since, until, lived, world)
        self._chosen = chosen
        important: List[Dict[str, Any]] = []
        if callable(self.tasks):
            try:
                important = list(self.tasks(since, until) or [])
            except Exception:
                log.debug("the important tasks could not be read for the world", exc_info=True)
        placed = {str(one.get("task")): one["name"] for one in world["zones"] if one.get("task")}
        for one in world["zones"]:                     # a great house holds the tasks merged into it
            for task in one.get("tasks") or []:
                placed.setdefault(str(task), one["name"])
        neighbourhoods = self._neighbourhoods(world)
        self._between = {tuple(one["zones"]): one for one in neighbourhoods}
        lines = self._lines(world)
        self._goes_on = {tuple(one["zones"]): one for one in lines}
        for one in important:                          # their private screens never among them (private_screen)
            one["pictures"] = [p for p in one.get("pictures") or [] if not private_screen(p)]
            for step in one.get("story") or []:
                step["pictures"] = [p for p in step.get("pictures") or [] if not private_screen(p)]
            offered.extend(one.get("pictures") or [])
        # THE STORY NOT YET TOLD: each project's steps with no station in the world yet, and their pictures.
        told = {(str(one.get("story_of")), str(one.get("story_step"))) for one in world["items"] if one.get("story_of")}
        for one in important:
            one["story_untold"] = [step for step in one.get("story") or [] if (str(one["id"]), step["step"]) not in told]
            for step in one["story_untold"]:
                offered.extend(step.get("pictures") or [])
        # THEIR PICTURES FOR THE ROOMS TOO (the user, 2026-11-19: "要让agent知道可以加入你自己的成果之类的信息（你现在好像
        # 没有用户的图片了），比如挂自己的图片"): each task's own, and those of the chat for any room (_room_pictures).
        self._pictures_by_task = {str(one["id"]): list(one.get("pictures") or [])
                                  + [p for step in one.get("story") or [] for p in step.get("pictures") or []]
                                  for one in important}
        self._pictures_anywhere = [p for p in offered if not any(p in v for v in self._pictures_by_task.values())]
        self._sources_by_task = {str(one["id"]): list(one.get("sources") or []) for one in important}
        # AS THE TASKS WENT: joined, merged, split (task_lineage) - before anything is drawn of these days.
        if callable(self.lineage):
            try:
                self._follow(world, self.lineage() or {})
            except Exception:
                log.info("the world could not follow its tasks' joins and splits", exc_info=True)
        # EACH TASK'S DAYS, KEPT (the user: "出现在同一天的task有边"): what the world's shape is laid from.
        book = world.setdefault("tasks", {})
        for one in important:
            record = book.setdefault(str(one["id"]), {})
            record["title"] = one["title"]
            record["minutes"] = max(float(record.get("minutes") or 0), float(one.get("weight") or 0))
            if one.get("measures"):                     # its complexity and how full its places are kept (fill_of)
                record["measures"], record["complexity"], record["fill"] = one["measures"], one["complexity"], one["fill"]
            kept_days = dict(record.get("day_minutes") or {})
            for d, m in (one.get("day_minutes") or {}).items():
                kept_days[d] = max(float(kept_days.get(d) or 0), float(m))        # read again: never counted twice
            record["day_minutes"] = {d: round(kept_days[d], 1) for d in sorted(kept_days)[-DAYS_KEPT:]}
            record["days"] = sorted(record["day_minutes"])
            if one.get("leisure"):                      # told to the land's look as leisure (_went_to)
                record["leisure"] = True
        # Small tasks apart: grouped by the model into whole scenes (none of them a place of its own).
        small = [one for one in important if one.get("small")]
        important = [one for one in important if not one.get("small")]
        self._small_ids = {str(one["id"]) for one in small if str(one["id"]) not in placed}
        self._small_titles = {str(one["id"]): one["title"] for one in small}
        self._small_minutes = {str(one["id"]): float(one.get("weight") or 0) for one in small}
        self._important = {one["id"] for one in important if one["id"] not in placed}
        self._lived_tasks = list(important) + list(small)   # their stories, for the keepsakes' moments (_keepsakes)
        self._concepts = self._conceive(world, important, small, lived, since, until)
        self._important_info = {one["id"]: one for one in important}
        # THE LAND'S LOOK, ONCE IN FIFTEEN DAYS OF THEIR LIFE (the user, 2026-11-24: "only significant topic change
        # 才变land ... land expansion 每15天做一个check是否变化。没有就等下一个15天"): whether the main theme of their life
        # changed - one call, made only when it is due (_land_check); between, no call and no new land. It was two calls
        # at every growth (the feeling's paragraph, then its scene) and a new land for each feeling unlike the last.
        self._closed = bool(world.get("regions") and world["regions"][0].get("closed"))
        # THE STRETCHES FELT BEFORE, GIVEN THEIR LOOKS ONCE (the user, 2026-12-02: "补上") - one call a land, only while
        # any kept mood of it has none.
        if not self._closed and any(not m.get("sky") and not m.get("sky_asked") for m in world.get("moods") or []):
            self._moods_dressed(world)
        check = self._land_check(world, until)
        # the new land's scene, look and music - when it switched, now or at a look whose growth failed after it
        self._new_land = (check or {}).get("land") or world.get("land_pending")
        self._land_switch = bool(self._new_land)
        if check and not self._new_land:
            # THE LAND IT STAYS IN SAYS IT (the user, 2026-11-19: "每个区域的title, 要加上用户心情，和agent说的话"): these
            # days' feeling and the words to them on its title - its look kept as it was built.
            land = self._land_now(world)
            land.update({k: check[k] for k in ("feeling", "to_them") if check.get(k)})
        # THE HOUSE ALONE TILL ENOUGH IS KNOWN (the user, 2026-11-19: "一开始数据不足的时候，先装饰home, 不要画外景，等有足够数据
        # （心情）再设置初始外景，第一次走出"): while the first land is closed, only the house is furnished; the first look
        # made from enough of their days opens it, as the land of the main theme they show.
        if self._closed and self._new_land:
            self._open_outside(world, self._new_land, at)
            self._land_opened(world, world["regions"][0])
            self._closed = False
            self._land_switch = False                    # it opened where the house stood: no land more
        elif self._land_switch:
            opening = "main_theme"
        if self._closed:
            opening, self._land_switch = None, False
        self._muses = self._muse(world)
        # EACH TASK'S WORK AS A TREE (the user, 2026-11-19) - FROM ITS PROJECT'S PICTURE, by code (2026-11-22, the
        # redesign's section 11): no longer the Work panel's cards, nor one the world made.
        self._trees = self._trees_of(world, [one["id"] for one in important] + [one["id"] for one in small], at)
        liked = ""
        if callable(self.tastes):
            try:
                liked = str(self.tastes() or "")[:3000]
            except Exception:
                log.debug("their tastes could not be read for the world", exc_info=True)
        # A REDESIGN ONCE A WEEK (2026-11-22): told when the next may be, so it is not asked for meanwhile.
        not_before = ""
        if world.get("redesigned_at"):
            from datetime import timedelta
            try:
                not_before = (datetime.fromisoformat(str(world["redesigned_at"])[:19])
                              + timedelta(days=self.REDESIGN_EVERY_DAYS)).isoformat()[:10]
            except ValueError:
                not_before = ""
        ask = {"today": at[:10], "the_world_now": here, **({"a_new_region": opening} if opening else {}),
               **({"no_redesign_before": not_before} if not_before > at[:10] else {}),
               "these_days": f"{since[:10]} to {until[:10]}", "what_they_lived_these_days": lived[:12000],
               **({"looked_up": looked} if looked else {}),
               **({"their_tastes": liked} if liked else {}),
               **({"neighbourhoods": [{"zones": one["zones"], "projects": one["projects"]} for one in neighbourhoods]}
                  if neighbourhoods else {}),
               **({"lines": [{"zones": one["zones"], "from": one["from"], "to": one["to"]} for one in lines]}
                  if lines else {}),
               **({"small_tasks": [{"id": one["id"], "title": one["title"], "summary": one["summary"][:140],
                                    **({"leisure": True} if one.get("leisure") else {}),
                                    **({"its_place": placed[one["id"]]} if one["id"] in placed else {})}
                                   for one in small]} if small else {}),
               **({"important_tasks": [{"id": one["id"], "title": one["title"], "summary": one["summary"],
                                        **({"leisure": True} if one.get("leisure") else {}),
                                        "its_place": placed.get(one["id"], ""), "materials": one["materials"],
                                        "things_to_add": one.get("things", 3),
                                        "plot": "{} x {}".format(*plot_size(float(one.get("weight") or 0))),
                                        "complexity": "high" if one.get("complexity", 0) >= 20 else "medium"
                                        if one.get("complexity", 0) >= 10 else "low",
                                        "free_at_most": f"{round(100 * (1 - float(one.get('fill') or 0)))}%",
                                        **({"open_ground": self._open_ground(world, one["id"])} if self._open_ground(world, one["id"]) else {}),
                                        **({"story": [{key: step[key] for key in ("step", "from", "to", "did", "said")}
                                                      | {"pictures": [{"id": p["id"], "what": p["what"], "when": p["when"],
                                                                       **({"plain": True} if p.get("plain") else {})}
                                                                      for p in step.get("pictures") or []]}
                                                      for step in one.get("story_untold") or []]}
                                           if one.get("story_untold") else {}),
                                        "pictures": [p["id"] for p in one.get("pictures") or []],
                                        **({"work_tree": [{"id": c["id"], "title": c["title"], "depth": c["depth"],
                                                           "status": c["status"]} for c in self._trees[one["id"]][:80]]}
                                           if self._trees.get(one["id"]) else {})}
                                       for one in important]} if important else {}),
               "who_they_are_now": about[:4000],
               "THINGS_BY_THEME": catalogue.by_theme(chosen),
               **({"concepts": self._concepts} if self._concepts else {}),
               **({"only_home": world["zones"][0]["id"]} if self._closed and world.get("zones") else {}),
               **({"muses": {name: {k: v for k, v in one.items() if k not in ("pixels",)} | (
                   {"painting": {k: v for k, v in one["painting"].items() if k != "pixels"}} if one.get("painting") else {})
                   for name, one in self._muses.items()}} if self._muses else {}),
               "PICTURES": [{"id": one["id"], "when": one.get("when", ""), "what": one.get("what", "")[:300]}
                            for one in offered]}
        system = SYSTEM.format(zones=MOST_NEW_ZONES, items=MOST_NEW_ITEMS, zone_kinds=", ".join(k for k in ZONE_KINDS if k not in CODE_KINDS),
                               biomes=", ".join(regions.BIOMES), layouts=", ".join(regions.LAYOUTS),
                               palettes=", ".join(regions.PALETTES), themes=", ".join(regions.THEMES),
                               architectures=", ".join(regions.ARCHITECTURES),
                               landmarks=", ".join(regions.LANDMARKS), weathers=", ".join(regions.WEATHERS),
                               lights=", ".join(regions.LIGHTS), catchable=", ".join(CATCHABLE),
                               instruments=", ".join(INSTRUMENTS), arrangements=", ".join(ARRANGEMENTS),
                               tracks="; ".join(f"{k} ({v})" for k, v in TRACKS.items()),
                               indoor_kinds=", ".join(k for k in ZONE_KINDS if k not in places.OUTDOOR and k not in CODE_KINDS),
                               outdoor_kinds=", ".join(k for k in places.OUTDOOR if k not in CODE_KINDS), styles=", ".join(places.STYLES),
                               scales=", ".join(places.SCALES), enlarged=MOST_ENLARGED, redesigned=MOST_REDESIGNED,
                               item_kinds=", ".join(k for k in ITEM_KINDS if not ITEM_KINDS[k].get("thing")
                                                     and (not self.KEEPSAKE_WAY or keepsakes.structure_of(k, ITEM_KINDS[k]))),
                               signs=", ".join(SIGN_STYLES), forms=", ".join(FORMS),
                               outlines="; ".join(f"{k} ({v})" for k, v in shapes.OUTLINES.items()),
                               roads=", ".join(muse.ROAD_MATERIALS)) + (KEEPSAKE_GROW_NOTE if self.KEEPSAKE_WAY else "")
        # WHAT WAS WORKED OUT BEFORE THE CALL, KEPT (2026-11-18: each task's minutes, complexity and fill, the projects
        # the tasks were grouped into, the joins and splits followed - all written on this copy of the world, and lost
        # when `apply` read the world again: no world ever kept "tasks" or "projects", so no place was filled to its
        # complexity and Personal Agent and WaterMelon were never one project).
        with self._lock:
            self.save(world)
        try:
            response = self.models.invoke(ModelRequest(
                system=system, task=TASK, max_tokens=12000, builtin_web=False,
                messages=[{"role": "user", "content": json.dumps(ask, ensure_ascii=False)}],
                language=in_language(self._play_code(), '"name", "why" and "from"')), role="primary")
            # NO MODEL, NO GROWTH (2026-11-21, a Mac with none signed in: the offline stand-in's answer, the request
            # echoed in it, was read as the design - "Expecting ',' delimiter"): said so, nothing read.
            if str(getattr(response, "provider", "") or "") == "offline":
                log.info("the world did not grow: no language model is configured (Settings > General > Models)")
                return {"error": "no language model is configured"}
            text, _cut = read_text(response)
            # READ AS IT WAS MEANT (the user, 2026-11-21: "如果你解析不成功，是不是说明有的design会失效"): from its first {
            # to its last } as before; failing that, each whole object in it (json_objects) - the design the largest.
            match = re.search(r"\{.*\}", text or "", re.DOTALL)
            try:
                said = json.loads(match.group(0)) if match else {}
            except ValueError:
                from ..models.answers import json_objects
                found = json_objects(text or "")
                if not found:
                    raise
                said = max(found, key=lambda one: len(json.dumps(one, ensure_ascii=False)))
                log.info("the world's design read from the whole objects in its answer (%d)", len(found))
            self._limit_met = None                       # it answered: its calls go
        except Exception as exc:
            log.info("the world could not grow", exc_info=True)
            self._met_limit(exc)
            held = self.held()
            return {"error": str(exc)[:200], **({"held": held} if held else {})}
        self._pick(said)
        grown = self.apply(said, offered, at, (since, until))
        if "error" not in grown:
            try:
                made = self._great_grounds(at)
                if made:
                    grown["great_grounds"] = made
            except Exception:
                log.info("a project's great ground could not be designed", exc_info=True)
            try:
                self._world_events(at)
            except Exception:
                log.info("the world's events could not be found", exc_info=True)
            try:
                rooms = self._design_rooms(at)
                if rooms:
                    grown["rooms"] = rooms
            except Exception:
                log.info("the world's rooms could not be designed", exc_info=True)
            try:
                if self._finish_pieces(at):              # every great piece with its own design (drawn)
                    grown["pieces_finished"] = True
            except Exception:
                log.info("the great pieces could not be finished", exc_info=True)
            # EVERY STATION ITS BUILDING, EACH GROWTH (the user, 2026-11-21: "你怎么防止之后出现设计失败跳过" - stations were
            # looked at only when the lines were designed again, so one whose building failed stood empty for good): no
            # call made when all are built.
            try:
                if self._stations(at):
                    grown["stations"] = True
            except Exception:
                log.info("the lines' stations could not be built", exc_info=True)
            # EVERY THING A KEEPSAKE (the user, 2026-11-24): the moments of these days that are worth one, each painted,
            # made from its painting, looked at once and laid - a few a growth, a few a day of their life.
            try:
                made = self._keepsakes(at)
                if made:
                    grown["keepsakes"] = made
            except Exception:
                log.info("the world's keepsakes could not be made", exc_info=True)
            try:
                self._find_soon(at)                      # the pictures asked for, looked for beside what follows
            except Exception:
                log.info("the pictures asked for could not be found", exc_info=True)
            try:
                with self._lock:                         # every task's place showing the world then
                    fresh = self.world()
                    if self._place_news(fresh, at):
                        self.save(fresh)
            except Exception:
                log.info("the world then could not be shown", exc_info=True)
            try:
                self._design_transport(at)
            except Exception:
                log.info("the world's ways could not be designed", exc_info=True)
            try:
                self._design_crossings(at)               # the way from one map to the next (2026-11-20)
            except Exception:
                log.info("the way between the maps could not be designed", exc_info=True)
            try:
                self._civic(at)                          # a city's own buildings (2026-11-20)
            except Exception:
                log.info("a city's own buildings could not be built", exc_info=True)
            try:
                self._aesthetics(at)                     # the world's looks as a whole: joins, road edges, the night
            except Exception:
                log.info("the world's looks could not be designed", exc_info=True)
            try:
                # WHAT IS NOT YET IN THE LANGUAGE SHOWN, ALL OF IT (the user, 2026-11-19): written in the display language
                # it needs nothing; written before in another, it is put into it.
                self.translate_all()
            except Exception:
                log.info("the world's words could not be put in the language shown", exc_info=True)
        return grown

    def _conceive(self, world: Dict[str, Any], important: List[Dict[str, Any]], small: List[Dict[str, Any]],
                  lived: str, since: str, until: str) -> List[Dict[str, Any]]:
        """EACH PROJECT CONCEIVED FIRST, IN A CALL OF ITS OWN (the user: "构思一个call, call好了之后再加item"): its
        associations - by its name, its scene, its time - the whole scene, its parts and what fills its ground; a
        concept it has kept unless its life changed. [] when there is nothing to conceive or the call fails."""
        from ..common.languages import in_display
        from ..models.answers import read_text
        if not important and not small:
            return []
        kept = {str(z.get("task")): z.get("concept") for z in world["zones"] if z.get("task") and z.get("concept")}
        now_ids = {one["id"] for one in important} | {one["id"] for one in small}
        before = []
        for z in world["zones"]:
            task = str(z.get("task") or "")
            if task and task not in now_ids and not z.get("plot") and not z.get("grounds_of") and \
                    task not in {one["task"] for one in before}:
                before.append({"task": task, "title": str(z.get("task_title") or z.get("name") or "")[:80]})
        so_far = [{"name": p.get("name", ""), "tasks": p.get("tasks", []), "summary": p.get("summary", "")}
                  for p in world.get("projects") or []][:PROJECTS_MOST]
        projects = [{"task": one["id"], "title": one["title"], "what": one.get("summary", "")[:240],
                     "ground": "{} x {}".format(*plot_size(float(one.get("weight") or 0))),
                     **({"leisure": True} if one.get("leisure") else {}),
                     **({"concept": kept[one["id"]]} if one["id"] in kept else {})} for one in important]
        try:
            response = self.models.invoke(ModelRequest(
                system=CONCEIVE_SYSTEM.format(kinds=", ".join(k for k in ITEM_KINDS if not ITEM_KINDS[k].get("thing")
                                                             and not ITEM_KINDS[k].get("keepsake"))),
                task=TASK_CONCEIVE, max_tokens=3000, builtin_web=False,
                messages=[{"role": "user", "content": json.dumps(
                    {"these_days": f"{since[:10]} to {until[:10]}", "what_they_lived_these_days": lived[:4000],
                     "tasks_now": projects,
                     **({"small_tasks": [{"task": one["id"], "title": one["title"]} for one in small]} if small else {}),
                     **({"drawn_before": before[:DRAWN_BEFORE_MOST]} if before else {}),
                     **({"projects_so_far": so_far} if so_far else {})},
                    ensure_ascii=False)}],
                language=in_language(self._play_code(), '"name", "summary", "idea" and "parts"')), role="primary")
            text, _cut = read_text(response)
            found = self._conceived(text or "")
        except Exception:
            log.info("the world's projects could not be conceived", exc_info=True)
            return []
        known = now_ids | {one["task"] for one in before}
        blocks: List[Dict[str, Any]] = []
        if not found.get("projects") and found.get("concepts"):          # said the old way: each a project of one
            found = {"projects": [{"name": "", "tasks": [one.get("task")], "blocks": [one]}
                                  for one in found["concepts"] if isinstance(one, dict)]}
        for said in [p for p in found.get("projects") or [] if isinstance(p, dict)][:PROJECTS_MOST]:
            tasks = [str(t) for t in said.get("tasks") or [] if str(t) in known]
            tasks += [str(b.get("task")) for b in said.get("blocks") or [] if isinstance(b, dict)
                      and str(b.get("task")) in known and str(b.get("task")) not in tasks]
            if not tasks:
                continue
            project = self._keep_project(world, tasks, str(said.get("name") or ""), str(said.get("summary") or ""))
            for block in [b for b in said.get("blocks") or [] if isinstance(b, dict)]:
                if str(block.get("task")) in tasks and str(block.get("idea") or "").strip():
                    blocks.append({**block, "project": project["id"] if project else ""})
        return blocks[:12]

    @staticmethod
    def _conceived(text: str) -> Dict[str, Any]:
        """THE PROJECTS AS SAID, HOWEVER THEY WERE WRITTEN (2026-11-20: once the answer held more than one JSON object
        and was read as one - "Extra data" - and the world had no projects, so no great grounds): every whole object
        in it (answers.json_objects), their "projects" and "concepts" joined; one written as a project by itself
        taken as one."""
        from ..models.answers import json_objects
        joined: Dict[str, Any] = {"projects": [], "concepts": []}
        for one in json_objects(text):
            if isinstance(one.get("projects"), list) or isinstance(one.get("concepts"), list):
                joined["projects"] += [p for p in one.get("projects") or [] if isinstance(p, dict)]
                joined["concepts"] += [c for c in one.get("concepts") or [] if isinstance(c, dict)]
            elif isinstance(one.get("blocks"), list):
                joined["projects"].append(one)
        if not joined["concepts"]:
            joined.pop("concepts")
        if not joined["projects"] and not joined.get("concepts"):
            raise ValueError("no projects in the answer")
        return joined

    def _keep_project(self, world: Dict[str, Any], tasks: List[str], name: str, summary: str) -> Optional[Dict[str, Any]]:
        """ONE PROJECT, KEPT: the one that already has any of these tasks takes them all (each task in one project
        only); else a new one. Its name and joined imagination as said now, the old kept when nothing is said."""
        projects = world.setdefault("projects", [])
        project = next((p for p in projects if set(p.get("tasks") or []) & set(tasks)), None)
        if project is None:
            project = {"id": f"p{1 + max([int(str(p['id'])[1:] or 0) for p in projects] or [0])}", "tasks": [],
                       "name": "", "summary": ""}
            projects.append(project)
        for other in projects:
            if other is not project:
                other["tasks"] = [t for t in other.get("tasks") or [] if t not in tasks]
        project["tasks"] = list(dict.fromkeys([*project["tasks"], *tasks]))
        if name.strip():
            project["name"] = " ".join(name.split())[:60]
        if summary.strip():
            project["summary"] = " ".join(summary.split())[:400]
        world["projects"] = [p for p in projects if p.get("tasks")]
        return project

    # -- the feeling of these days, the muses, each room designed (agent/playmuse.py) ---------------------------------
    def _play_code(self) -> str:
        """The language a call of the growth writes in: Play's own (_shown_language), else the display one - said at
        each call (`language=in_language(self._play_code(), ...)`), so the code's languages are read off its calls."""
        from ..common.languages import display_language
        return self._shown_language() or str(display_language(self.config) or "en")

    def _call(self, system: str, task: str, content: Any, most: int, words: str, web: bool = False,
              theirs: str = "", guards: Optional[List[Any]] = None) -> Dict[str, Any]:
        """One of the growth's own calls, its answer's JSON ({} when there is none) - WRITTEN IN PLAY'S OWN LANGUAGE (the
        user, 2026-11-19: "每次调用的话都要用play的语言，只是在一开始play语言等于display languagde"): its own setting, else
        the display language; written in it at once, not in another and put into it after."""
        from ..common.languages import in_display, in_language
        from ..models.answers import read_text
        shown = self._shown_language()
        request = ModelRequest(system=system, task=task, max_tokens=most, builtin_web=False,
                               messages=[{"role": "user", "content": content}],
                               language=in_language(shown, words) if shown else in_display(words))
        if web:
            # REALLY SEARCHING (the user, 2026-11-24: "修好" - asked for the web, these calls were sent without it: no
            # web tool named, the provider took the search away). Through playfind.web_invoke: the web tools named, a
            # client's own search used in their place and asked of the guard, bounded. What is theirs - given
            # (`theirs`), else all the call is told - HELD by the guard: known is only remembered; held is stopped,
            # only what is secret (2026-11-20: "搜索检查只查密码邮箱之类，项目名人名都不拦"): a mail address, a number
            # of theirs, a key.
            from ..runtime.web_guard import WebGuard
            from .playfind import web_invoke
            guard = WebGuard()
            private = theirs or (content if isinstance(content, str) else json.dumps(content, ensure_ascii=False,
                                                                                   default=str))
            guard.know(private, "user")
            guard.hold(private)
            if guards is not None:                       # what its search saw, asked of after (an address read)
                guards.append(guard)
            response = web_invoke(self.models, request, guard, role_of(task))
        else:
            response = self.models.invoke(request, role=role_of(task))
        text, cut = read_text(response)
        # The last answer, in memory only - for why a keepsake's object could not be read (a Debugger build's log).
        self._last_answer = (text or "", bool(cut))
        return muse.json_of(text or "")

    @staticmethod
    def _land_now(world: Dict[str, Any]) -> Dict[str, Any]:
        """The land of their life's main theme now: the last one opened for it - not a land opened for a project grown
        too large (_district), which keeps the theme of where it began."""
        return next((r for r in reversed(world["regions"]) if not r.get("district_of")), world["regions"][-1])

    @staticmethod
    def _land_began(world: Dict[str, Any], land: Dict[str, Any], until: str) -> str:
        """THE FIRST DAY OF A LAND, IN THE WORLD'S DAYS (2026-11-20: the first land kept the clock's day it was made -
        11-19 - and a stretch of September was always "before" it): its own days; else the day it was made, if not after
        these days; else where the world was drawn from."""
        made = str(land.get("made") or "")[:10]
        return str((land.get("days") or [""])[0] or (made if made and made <= until[:10] else "")
                   or world.get("drawn_from") or "")[:10]

    def _land_check_due(self, world: Dict[str, Any], until: str) -> Optional[str]:
        """THE DAY THE NEXT LOOK LOOKS BACK FROM, WHEN ONE IS DUE - None between (the user, 2026-11-24: "land expansion
        每15天做一个check是否变化。没有就等下一个15天"): LAND_CHECK_DAYS of their life after the last look (any land's -
        lands only change at one), else after the land's first day. The house alone (the world outside not made) is
        looked at each growth till its first land opens - from the first day drawn; the starting village of an old
        world is left by its own rule ("leave"), not looked at."""
        from datetime import date
        if not world.get("regions"):
            return None
        land = self._land_now(world)
        if land.get("closed"):
            return str(world.get("drawn_from") or until)[:10]
        if land.get("starter"):
            return None
        last = (world.get("land_checks") or [None])[-1]
        since = str((last or {}).get("until") or self._land_began(world, land, until))[:10]
        try:
            apart = (date.fromisoformat(until[:10]) - date.fromisoformat(since)).days
        except ValueError:
            return None
        return since if apart >= muse.LAND_CHECK_DAYS else None

    @staticmethod
    def _went_to(world: Dict[str, Any], since: str, until: str) -> List[Dict[str, Any]]:
        """WHAT THE DAYS WENT TO, BY TIME (the state heartbeat's tasks, as the growths kept them - world["tasks"], each
        task's minutes by day; gathered by their project): each project's hours, on how many days, its share of the
        time, leisure marked - the most first, LAND_PROJECTS_TOLD at most. Days from `since` up to `until`."""
        book = world.get("tasks") or {}
        project_of = {str(t): p for p in world.get("projects") or [] for t in p.get("tasks") or []}
        totals: Dict[str, Dict[str, Any]] = {}
        for task, record in book.items():
            minutes = {d: float(m or 0) for d, m in (record.get("day_minutes") or {}).items()
                       if since[:10] <= str(d)[:10] < until[:10]}
            if not sum(minutes.values()):
                continue
            project = project_of.get(str(task))
            name = str((project or {}).get("name") or (project or {}).get("id") or record.get("title") or task)[:80]
            one = totals.setdefault(name, {"minutes": 0.0, "days": set(), "leisure": False})
            one["minutes"] += sum(minutes.values())
            one["days"] |= {d for d, m in minutes.items() if m}
            one["leisure"] = one["leisure"] or bool(record.get("leisure"))
        whole = sum(one["minutes"] for one in totals.values()) or 1.0
        return [{"name": name, "hours": round(one["minutes"] / 60, 1), "days": len(one["days"]),
                 "share": f"{round(100 * one['minutes'] / whole)}%", **({"leisure": True} if one["leisure"] else {})}
                for name, one in sorted(totals.items(), key=lambda kv: -kv[1]["minutes"])][:muse.LAND_PROJECTS_TOLD]

    def _land_check(self, world: Dict[str, Any], until: str) -> Optional[Dict[str, Any]]:
        """THE LOOK AT THE LAND, WHEN IT IS DUE (_land_check_due; the user, 2026-11-24: "only significant topic change
        才变land"): ONE CALL on the main model (muse.LAND_CHECK_SYSTEM) - the land they are in and the main theme it
        stands for, the fifteen days since the last look (what they went to by time, the rhythm of their days, a few
        of their words) - answering whether the main theme of their life clearly changed, the feeling of these days
        for the land's title either way, and the new land's scene only when it did. Kept: the look in
        world["land_checks"], the stretch's feeling in world["moods"] (what the rooms are designed with). None when not
        due, nothing was lived, or the call failed (looked at again the next growth)."""
        from datetime import date, timedelta
        since = self._land_check_due(world, until)
        if since is None:
            return None
        land = self._land_now(world)
        first = bool(land.get("closed"))
        read: Dict[str, Any] = {}
        if callable(self.feelings):
            try:
                read = dict(self.feelings(since, until) or {})
            except Exception:
                log.debug("their days could not be read for the land's look", exc_info=True)
        evidence = len(read.get("their_words") or []) + len(read.get("their_rhythm") or [])
        # THE STRETCH LOOKED AT: the days since the last look, the last LAND_CHECK_DAYS of them at most - an old world
        # first looked at long after its land opened told its land's own days apart.
        try:
            these = max(since, (date.fromisoformat(until[:10]) - timedelta(days=muse.LAND_CHECK_DAYS)).isoformat())
        except ValueError:
            these = since
        went = self._went_to(world, these, until)
        if first and evidence < muse.FIRST_LAND_EVIDENCE:
            return None                                  # too little known of them yet: the house alone, no call
        checks = world.setdefault("land_checks", [])
        if not first and not went and not evidence:
            # NOTHING LIVED IN THESE DAYS (the app shut, a world caught up past an empty stretch): nothing changed - the
            # look counted, no call.
            checks.append({"land": land.get("id"), "since": since, "until": until[:10], "switch": False,
                           "why": "nothing lived", "at": _now()})
            del checks[:-muse.LAND_CHECKS_KEPT]
            return None
        began = self._land_began(world, land, until)
        mine = {land.get("id"), land.get("continues")} - {None}      # a land that is more of one: that one's theme
        themes = [c.get("theme") for c in checks if c.get("theme") and {c.get("land"), c.get("opened")} & mine]
        ask = {"these_days": f"{these} to {until[:10]}",
               "land_now": None if first else {
                   "name": land.get("name", ""), "scene": land.get("scene", ""),
                   "its_main_theme": themes[-3:] or [str(land.get("why") or "")[:300]],
                   "since": began, "went_to": self._went_to(world, began, these)},
               "went_to": went,
               **({"their_rhythm": list(read.get("their_rhythm") or [])} if read.get("their_rhythm") else {}),
               **({"their_words": list(read.get("their_words") or [])[-muse.LAND_WORDS_TOLD:]}
                  if read.get("their_words") else {}),
               **({"lands_before": [{"name": r.get("name", ""), "scene": r.get("scene", "")}
                                    for r in world["regions"] if r is not land and r.get("scene")
                                    and not r.get("district_of")][-8:]} if not first else {}),
               "season": muse.season_of(these, until),
               "scenes": muse.scenes_told()}
        try:
            found = self._call(
                muse.land_check_system(tracks="; ".join(f"{k} ({v})" for k, v in TRACKS.items()),
                                       instruments=", ".join(INSTRUMENTS), arrangements=", ".join(ARRANGEMENTS)),
                muse.TASK_LAND_CHECK, json.dumps(ask, ensure_ascii=False), 3000,
                '"why", "theme", "mood", "feeling", "to_them", "land_name" and "look"', web=True,
                theirs=json.dumps({k: v for k, v in ask.items() if k not in ("these_days", "scenes")},
                                  ensure_ascii=False))
            check = muse.read_land_check(found, first=first)
        except Exception:
            log.info("the land's look could not be made", exc_info=True)
            return None
        if check is None:
            return None
        new = check.get("land")
        if new is not None:
            music = tune_of(new.pop("music", None))      # its own music, checked
            if music:
                new["music"] = music
            new.update(since=these, until=until[:10], evidence=evidence)
            # WAITING TILL IT IS OPENED: a growth whose design failed after the look keeps it for the next (_grow) -
            # never a look's change lost, never a second look asked for it.
            world["land_pending"] = new
        checks.append({"land": land.get("id"), "since": these, "until": until[:10], "switch": check["switch"],
                       "why": check.get("why", ""), "theme": check.get("theme", ""), "at": _now(),
                       **({"scene": new["scene"]} if new else {})})
        del checks[:-muse.LAND_CHECKS_KEPT]
        # THE STRETCH'S FEELING, KEPT as the moods were (the rooms designed with the last - _design_rooms).
        source = new or land
        world["moods"] = [*(world.get("moods") or []), {
            "since": these, "until": until[:10], "mood": check.get("mood", ""), "scene": source.get("scene", ""),
            **{k: check[k] for k in ("feeling", "to_them") if check.get(k)},
            **({"look": source["look"]} if source.get("look") else {}),
            **({"music": source["music"]} if isinstance(source.get("music"), dict) else {}),
            **({"fields": check["fields"]} if check.get("fields") else {}), "evidence": evidence,
            # how these days look on their land (muse.read_sky; 2026-12-02) - and the land it is of, when it stays
            **({"sky": sky} if (sky := muse.read_sky(check.get("sky_said"), tune_of, muse.season_of(these, until)))
               else {}),
            **({"land": land.get("id")} if not new else {})}][-muse.MOODS_KEPT:]
        self._mood_looks(world)
        log.info("the land's look (%s to %s): %s - %s", these, until[:10],
                 "a new land" if check["switch"] else "the land stays", check.get("why", ""))
        return check

    def _mood_looks(self, world: Dict[str, Any]) -> None:
        """EACH LAND THAT STAYS LOOKING AS ITS LAST STRETCH FELT (muse.read_sky; the user, 2026-12-02): its last stretch's
        look with one ("sky") on it, as "mood_look" - the page draws its light, sky, lamps, drift and music by it."""
        for region in world.get("regions") or []:
            look = next((m["sky"] for m in reversed(world.get("moods") or [])
                         if m.get("sky") and str(m.get("land") or "") == str(region.get("id"))), None)
            if look:
                region["mood_look"] = copy.deepcopy(look)
            # EVERY STRETCH'S LOOK, EACH PLACE IN ITS OWN (the user, 2026-12-03: "心情是不同地的景色不同" - "可以"): the page
            # lights each place by the stretch its days fall in, the ground between blended (play-regions.js
            # playPaletteAt); the sky, what drifts and the music by the place nearest the walker (playLookAt).
            stretches = [{"since": str(m.get("since") or ""), "until": str(m.get("until") or ""),
                          "sky": copy.deepcopy(m["sky"])} for m in world.get("moods") or []
                         if m.get("sky") and str(m.get("land") or "") == str(region.get("id"))]
            if stretches:
                region["mood_looks"] = stretches

    def _moods_dressed(self, world: Dict[str, Any]) -> bool:
        """THE STRETCHES FELT BEFORE THEIR LOOKS WERE ASKED, GIVEN THEIRS (the user, 2026-12-02: "补上"): the kept moods with
        no look - each told to its land by its scene when one land has it - in ONE CALL (muse.MOODS_LOOK_SYSTEM) for each
        land; their looks kept on them and the land dressed in its last (_mood_looks). Whether any was."""
        moods = world.get("moods") or []
        by_scene: Dict[str, List[Dict[str, Any]]] = {}
        for region in world.get("regions") or []:
            by_scene.setdefault(str(region.get("scene") or ""), []).append(region)
        for one in moods:
            if not one.get("land") and len(by_scene.get(str(one.get("scene") or ""), [])) == 1:
                one["land"] = by_scene[str(one["scene"])][0]["id"]
        dressed = False
        for region in world.get("regions") or []:
            bare = [m for m in moods if not m.get("sky") and not m.get("sky_asked")
                    and str(m.get("land") or "") == str(region.get("id"))][-muse.MOODS_TOLD:]
            if not bare:
                continue
            ask = {"land": {"scene": region.get("scene", ""), "biome": region.get("biome", ""),
                            "look": str(region.get("look") or "")[:300]},
                   "stretches": [{"since": m.get("since"), "until": m.get("until"),
                                  "season": muse.season_of(m.get("since", ""), m.get("until", "")),
                                  "feeling": m.get("feeling", ""), "mood": str(m.get("mood") or "")[:600]} for m in bare]}
            try:
                found = self._call(muse.moods_look_system(
                    tracks="; ".join(f"{k} ({v})" for k, v in TRACKS.items()), instruments=", ".join(INSTRUMENTS),
                    arrangements=", ".join(ARRANGEMENTS)), muse.TASK_MOODS_LOOK, json.dumps(ask, ensure_ascii=False),
                    3000, '"looks"')
            except Exception:
                log.info("the stretches' looks could not be made", exc_info=True)
                continue
            said = {str(one.get("since")): one.get("sky") for one in (found or {}).get("looks") or []
                    if isinstance(one, dict)} if isinstance(found, dict) else {}
            for m in bare:
                m["sky_asked"] = True                    # asked once: one left out is not asked again
                sky = muse.read_sky(said.get(str(m.get("since"))), tune_of,
                                    muse.season_of(m.get("since", ""), m.get("until", "")))
                if sky:
                    m["sky"] = sky
                    dressed = True
        if dressed:
            self._mood_looks(world)
            log.info("the stretches felt before given their looks")
        return dressed

    @staticmethod
    def _land_opened(world: Dict[str, Any], region: Dict[str, Any]) -> None:
        """The look that opened a land says which, so the main theme it stands for is known at its own looks; the land
        it asked for no longer waits (world["land_pending"])."""
        checks = world.get("land_checks") or []
        if checks and checks[-1].get("switch"):
            checks[-1]["opened"] = region.get("id")
            moods = world.get("moods") or []
            if moods and not moods[-1].get("land"):        # the stretch that opened it: its look on it
                moods[-1]["land"] = region.get("id")
                if moods[-1].get("sky"):
                    region["mood_look"] = copy.deepcopy(moods[-1]["sky"])
        world.pop("land_pending", None)

    @staticmethod
    def _scene_life(region: Dict[str, Any], mood: Dict[str, Any]) -> None:
        """A feeling's land: the edge lands it runs out in, the animals that live there and its ways - as the agent
        chose them, each of its scene's own (playmuse.SCENE_LIFE, road_of)."""
        life = muse.life_of(mood["scene"], mood)
        region["edges"], region["animals"] = life["edges"], life["animals"]
        if mood.get("road"):
            region["road"] = mood["road"]

    @staticmethod
    def _land_own(region: Dict[str, Any], scene: str) -> None:
        """A land of a scene with its own houses, grounds and things (muse.SCENE_OWN - under the sea, in the sky, in space):
        kept with it, and told in its look to every design there."""
        own = muse.SCENE_OWN.get(scene)
        if own:
            region["own"] = own
            look = str(region.get("look") or "")
            if own not in look:
                region["look"] = (look + (" " if look else "") + f"Its own: {own}.")[:600]

    def _open_outside(self, world: Dict[str, Any], mood: Dict[str, Any], at: str) -> None:
        """THE WORLD OUTSIDE, FOR THE FIRST TIME: the closed first land made the land the feeling chose - its lie, its
        weather, its light, its name - the house standing in it, its mountain or its lake by it."""
        region = world["regions"][0]
        region.update(muse.scene_settings(mood["scene"]))
        region.update(name=mood.get("land_name") or region.get("name") or "", why=mood.get("why") or "",
                      scene=mood["scene"], mood=mood.get("mood", ""), opened=at, starter=False,
                      **{k: mood[k] for k in ("feeling", "to_them", "look", "shape") if mood.get(k)})
        if mood.get("since"):                            # its days in the world's time, as every later land's
            region["days"] = [str(mood["since"])[:10], str(mood.get("until") or mood["since"])[:10]]
        self._land_own(region, mood["scene"])
        region.pop("closed", None)
        # ITS OLD WORDS LET GO (2026-11-23: the launch site the house's land opened into was still "家" in Chinese - its
        # starting words, "Home", kept and shown over its new name): put in the language shown afresh (_translate).
        region.pop("words", None)
        if hasattr(regions, "fitting_landmark") and region.get("landmark"):
            region["landmark"] = regions.fitting_landmark(region["landmark"], region["biome"])
        world["outside_opened"] = at
        if mood.get("music"):                           # its music, as the feeling sounds
            region["music"] = mood["music"]
        self._scene_life(region, mood)
        nature = muse.MOOD_SCENES[mood["scene"]].get("nature")
        if nature in ZONE_KINDS:
            made = self._add_zone(world, nature, mood.get("land_name") or nature, mood.get("why") or "", at, region=region)
            if made is not None and mood.get("music"):  # the feeling's music, heard by it (play.js playNearestZone)
                made["music"] = mood["music"]

    def _muse(self, world: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        """EACH PROJECT'S MUSES (playmuse.MUSE_SYSTEM: at least one painting, found on the web - the user, 2026-11-25):
        asked for the projects of these days that have none yet, kept in world["muses"] by project.
        {project name: its muses}, for these days' projects."""
        projects = {p["id"]: p for p in world.get("projects") or []}
        ideas: Dict[str, List[str]] = {}
        for block in getattr(self, "_concepts", None) or []:
            if block.get("project") in projects:
                ideas.setdefault(block["project"], []).append(" ".join(str(block.get("idea") or "").split())[:300])
        kept = world.setdefault("muses", {})
        wanted = [projects[i] for i in ideas if i not in kept][:MUSE_PROJECTS]
        if wanted:
            name_of = {p["id"]: p.get("name") or p["id"] for p in wanted}
            ask = {"projects": [{"name": name_of[p["id"]], "summary": p.get("summary", ""), "ideas": ideas[p["id"]][:4]}
                                for p in wanted]}
            try:
                found = self._call(muse.MUSE_SYSTEM.format(instruments=", ".join(INSTRUMENTS),
                                                           arrangements=", ".join(ARRANGEMENTS)),
                                   muse.TASK_MUSE, json.dumps(ask, ensure_ascii=False), 9000,
                                   '"name", "title", "lines", "why" and "design"', web=True)
                read = muse.read_muses(found, name_of.values(), tune_of, drawn_pixels)
            except Exception:
                log.info("the world's muses could not be found", exc_info=True)
                read = {}
            by_name = {name: ident for ident, name in name_of.items()}
            for name, one in read.items():
                kept[by_name[name]] = one
        return {(projects[i].get("name") or i): kept[i] for i in ideas if i in kept}

    def _main_zone(self, world: Dict[str, Any], tasks: List[str]) -> Optional[Dict[str, Any]]:
        """A project's main place: its landmark, else its largest building or open place (not its ground)."""
        mine = [z for z in world["zones"] if str(z.get("task") or "") in tasks and not z.get("plot")]
        return max(mine, key=lambda z: (bool(z.get("landmark")), z["w"] * z["h"]), default=None)

    #: THE MUSES NEVER SHOWN (the user, 2026-11-25: "这个不需要显示素材"): no card, no tune, nothing laid - only designed
    #: from. Kept for a world drawn before: its places keep what was put in them.
    MUSES_SHOWN = False

    def _place_muses(self, world: Dict[str, Any], at: str) -> int:
        """THE MUSES PUT IN THE WORLD (the user: "可以放进去"): on each project's main place its card tells them (what
        was found, by its link); its tune plays there; the painting drawn after it stands there, and its poem on a
        post. Once. How many projects' were. Nothing since 2026-11-25 (MUSES_SHOWN)."""
        if not self.MUSES_SHOWN:
            return 0
        placed = 0
        for project in world.get("projects") or []:
            one = (world.get("muses") or {}).get(project["id"])
            if not one or one.get("placed"):
                continue
            zone = self._main_zone(world, [str(t) for t in project.get("tasks") or []])
            if zone is None:
                continue
            zone["muse"] = {key: ({k: v for k, v in one[key].items() if k not in ("pixels", "tune")}
                                  if isinstance(one[key], dict) else one[key])
                            for key in ("poem", "music", "painting", "design") if one.get(key)}
            if (one.get("music") or {}).get("tune"):
                zone["music"] = one["music"]["tune"]
            painting = one.get("painting") or {}
            # THE MUSES IN ITS CARD ONLY, THE KEEPSAKES DRAWN FROM THEM (the user, 2026-11-24): no thing of their own laid.
            if (painting.get("pixels") or painting.get("svg")) and not self.KEEPSAKE_WAY:
                title = painting.get("title") or ""
                made = self._add_item(world, zone, {"kind": "pixel_art_large", "name": title, "from": "its muse",
                                                    "why": (f"After {title}" + (f" by {painting['by']}" if painting.get("by") else ""))
                                                    if title else ""}, at)
                if made is not None:
                    made.update(muse=True, **({"pixels": painting["pixels"]} if painting.get("pixels") else {}),
                                **({"svg": painting["svg"]} if painting.get("svg") else {}))
            poem = one.get("poem") or {}
            if poem.get("title") and "signpost" in ITEM_KINDS and not self.KEEPSAKE_WAY:
                made = self._add_item(world, zone, {"kind": "signpost", "name": poem["title"],
                                                    "why": poem.get("by") or "", "from": "its muse"}, at)
                if made is not None:
                    made.update(poem=poem.get("lines") or [], muse=True, **({"url": poem["url"]} if poem.get("url") else {}))
            one["placed"] = zone["id"]
            placed += 1
        return placed

    @staticmethod
    def _kept_in_room(one: Dict[str, Any]) -> bool:
        """What a room's design leaves where it is: the user's pictures, the project's story, what the agent drew,
        its muses."""
        return bool(one.get("picture") or one.get("story_of") or one.get("pixels") or one.get("muse")
                    or one.get("keepsake"))                # a keepsake (2026-11-24): kept, never redrawn

    @staticmethod
    def _room_size(kind: str) -> Optional[Tuple[int, int]]:
        spec = ITEM_KINDS.get(kind)
        if not spec or alive(kind) or spec.get("pixels") or spec.get("keepsake"):
            return None
        return item_size({"kind": kind})              # a picture's kind too: laid only with one of theirs (_lay_room)

    @classmethod
    def _room_fit(cls, kind: str, open_air: bool = False) -> Optional[Tuple[int, int]]:
        """A kind's size if a room may hold it - INDOORS ANYTHING UP TO 2 x 5, either way round (the user, 2026-11-19:
        "所有内饰只要不超过2*5的大小都是可以的"; "只对室内生效"), standing, set on a table or hanging; an open place
        (a square, a garden) any size - its fountain, its greenhouse, its carousel. Else None."""
        if kind == "piece":
            # NOT AMONG A ROOM'S THINGS, ASKED FOR IN ITS "pieces" (2026-11-19: a lab laid a "piece" as a thing, tile
            # by tile, with no size or design, and the page could not draw it): a great piece is always designed and
            # built on its own (_build_pieces); one laid as a thing all the same is finished there (_finish_pieces).
            return None
        name = widgets.widget_of(kind)
        if name:                                         # a progress widget, where it may stand
            where = widgets.WIDGETS[name]["where"]
            return widgets.size_of(name) if where == "both" or where == ("open" if open_air else "inside") else None
        size = cls._room_size(kind)
        if not size or open_air:
            return size
        w, h = size
        return size if (w <= ROOM_THING_MOST[0] and h <= ROOM_THING_MOST[1]) or \
            (w <= ROOM_THING_MOST[1] and h <= ROOM_THING_MOST[0]) else None

    def _room_kinds(self, open_air: bool = False) -> str:
        """EVERY KIND A ROOM MAY BE FURNISHED WITH, FOR THE DESIGNER TO CHOOSE (the user, 2026-11-19: "房间设计要给他所有
        内饰的种类，让他自己选" - given a few, it hung lanterns everywhere): all there are that fit (_room_fit), by size."""
        by: Dict[Tuple[int, int], List[str]] = {}
        for kind in ITEM_KINDS:
            size = self._room_fit(kind, open_air)
            # ONLY ITS BARE STRUCTURE IN THE KEEPSAKE WAY (the user, 2026-11-24): its functional pieces, scenery, plain decor.
            if size and (not self.KEEPSAKE_WAY or keepsakes.structure_of(kind, ITEM_KINDS[kind])):
                by.setdefault(size, []).append(kind)
        return "; ".join(f"{w}x{h}: {', '.join(names)}" for (w, h), names in sorted(by.items()))

    def _design_rooms(self, at: str) -> int:
        """EACH IMPORTANT ROOM DESIGNED ON ITS OWN (the user approved, 2026-11-18): the muses put in the world first;
        then, the rooms of the longest tasks first (ROOMS_MOST), each designed tile by tile (play_world_room), drawn
        and looked at once (play_world_room_look), laid - the calls made outside the world's lock. How many were."""
        with self._lock:
            world = self.world()
            if self._place_muses(world, at):
                self.save(world)
        book = world.get("tasks") or {}
        whose = lambda z: str(z.get("task") or z.get("part_of") or (z.get("tasks") or [""])[0])   # noqa: E731
        # A ROOM OR AN OPEN PLACE, CARD BY CARD (the user, 2026-11-19: "露天和室内都是逐卡片的"): any place but a ground.
        # EVERY PLACE, A TASK'S OR NOT (the user, 2026-11-19: "你查一下为什么" - a stretch before any task had four rooms
        # of their life left undesigned): designed in layers all the same; a task's, card by card besides.
        rooms = [z for z in world["zones"] if (not z.get("plot") or z.get("great")) and not z.get("designed")
                 and (len(self._floor_tiles(z)) >= muse.ROOM_LEAST_TILES or z.get("shape"))]   # an outline: grown first
        rooms.sort(key=lambda z: -float((book.get(whose(z)) or {}).get("minutes") or 0))
        # NEW CARDS GATHERED, THEN DESIGNED IN (the user, 2026-11-19: "新卡攒够了要分批加入再设计"): a designed room's new
        # cards stand in as the code's plain things meanwhile; NEW_CARDS_LEAST of them in one room, and that room is
        # designed again for them - added to as it stands, a few at a time, the stand-ins taken away.
        stand_ins: Dict[str, List[Dict[str, Any]]] = {}
        # A STAND-IN FOR A CARD GONE FROM ITS TREE (_keep_gone - the trees from the pictures, 2026-11-22) is no new work:
        # it stands as it is, never taken away for a design that would not lay it again.
        now_cards = {c["id"] for tree in (world.get("work_trees") or {}).values() for c in tree}
        for one in world["items"]:
            if one.get("stand_in") and one.get("card") and one["card"] in now_cards:
                stand_ins.setdefault(one["zone"], []).append(one)
        again = [z for z in world["zones"] if z.get("designed") and not z.get("plot") and z not in rooms
                 and len(stand_ins.get(z["id"], [])) >= muse.NEW_CARDS_LEAST
                 and int(z.get("redo_tries") or 0) < muse.ROOM_TRIES_MOST]
        rooms = rooms + again
        if not rooms:
            with self._lock:
                fresh = self.world()
                self._card_index = {c["id"]: c for cards in (fresh.get("work_trees") or {}).values() for c in cards}
                if self._cover_cards(fresh, at):
                    self.save(fresh)
            return 0
        wall_kinds = {k for k, v in ITEM_KINDS.items() if v.get("wall")}      # a poster, a banner too: their pictures
        # Indoors and open places each their own list (_room_fit: the 2 x 5 limit indoors only).
        hangings = "; ".join(f"{theme}: {', '.join(names)}" for theme, names in sorted(THEME_HANGINGS.items()))
        self._library = self._made_library()
        # THE SAME INSTRUCTIONS FOR EVERY ROOM (the user, 2026-11-20: cache hits - "可以"): what never changes in them;
        # the library, which grows as rooms are made, told with each room (_design_room) - a changed instruction was a
        # cache missed, about 16k tokens written again each time.
        systems = {open_air: muse.ROOM_SYSTEM.format(wall_kinds=", ".join(sorted(wall_kinds)), kinds=self._room_kinds(open_air),
                                                     widgets=widgets.widgets_told(open_air), hangings=hangings)
                   + (KEEPSAKE_ROOM_NOTE.format(furniture=keepsakes.STRUCTURE_MOST, decor=keepsakes.DECOR_MOST)
                      if self.KEEPSAKE_WAY else "")
                   for open_air in (False, True)}
        mood = (world.get("moods") or [None])[-1]
        room_cards = self._room_cards(world, [z for z in rooms[:muse.ROOMS_MOST] if z not in again])
        done = 0
        # THE ROOMS INDOORS TOGETHER, THEN THE OPEN PLACES (the same instructions back to back, their cache warm) -
        # which rooms is still the longest tasks' first (ROOMS_MOST).
        chosen = sorted(rooms[:muse.ROOMS_MOST], key=lambda z: not indoors(z))
        annex_cards: Dict[str, List[Dict[str, Any]]] = {}
        for zone in chosen:
            # A FEW CARDS AT A TIME, TILL EVERY ONE IS IN (the user, 2026-11-19: "每个设计一次性只能输入N个卡片（N是有上限的），
            # 但是可以多次输入，最终把每个都弄好"; "N稍微小一点"): the room designed with its first CARDS_A_CALL, then each
            # next few added to the room as it stands - each its design and its look, never an answer too long to read.
            cards = annex_cards.pop(zone["id"], None)
            if cards is None:
                cards = room_cards.get(zone["id"]) or []
            redo = zone in again
            if redo:                                    # its stand-ins' cards, the stand-ins taken away first
                index = {c["id"]: c for tree in (world.get("work_trees") or {}).values() for c in tree}
                cards = [index[one["card"]] for one in stand_ins[zone["id"]] if one["card"] in index]
                with self._lock:
                    fresh = self.world()
                    fresh["items"] = [one for one in fresh["items"]
                                      if not (one["zone"] == zone["id"] and one.get("stand_in") and one.get("card") in index)]
                    self.save(fresh)
            if cards or zone.get("shape"):              # as large as its work (and its outline) first, then designed
                with self._lock:
                    fresh = self.world()
                    target = next((z for z in fresh["zones"] if z["id"] == zone["id"]), None)
                    had = list((target or {}).get("annexes") or [])
                    if target is not None and self._fit_to_cards(fresh, target, len(cards), at):
                        self.save(fresh)
                    made = [a for a in (target or {}).get("annexes") or [] if a not in had]
                    annex = next((z for z in fresh["zones"] if made and z["id"] == made[-1]), None)
                    if annex is not None:
                        # AN ANNEX FOR WHAT IT CANNOT HOLD (2026-11-22): the room keeps the cards its floor holds - its
                        # design as it is - and the annex is designed with the rest, now, as a room of its own.
                        fits = max(0, (len(self._floor_tiles(target)) - self.ROOM_BASE_TILES) // self.TILES_A_CARD)
                        cards, annex_cards[annex["id"]] = cards[:fits], cards[fits:]
                        chosen.append(annex)
            if redo and not cards:
                continue                                # all its new work in its annex: the room left as it is
            if self.KEEPSAKE_WAY:
                # ITS BARE STRUCTURE ONLY, IN ONE CALL (the user, 2026-11-24): no thing for each card - the keepsakes
                # stand for what they did (_keepsakes); the room sized by its work all the same (_fit_to_cards, above).
                cards = []
            # WHY IT IS DESIGNED NOW, ON EVERY CALL OF IT (the user, 2026-11-22: what each costs measured by its cause).
            cause = self._design_cause(world, zone, redo)
            batches = [cards[n:n + muse.CARDS_A_CALL] for n in range(0, len(cards), muse.CARDS_A_CALL)] or [[]]
            laid_any = redo                             # a room designed before: added to, never laid again
            laid_now = False
            with self._lock:                            # what stood there before this design (a room designed before)
                stood = {one["id"] for one in self.world()["items"] if one["zone"] == zone["id"]} if redo else set()
            for n, batch in enumerate(batches):
                with self._lock:
                    now = self.world()
                target = next((z for z in now["zones"] if z["id"] == zone["id"]), None)
                if target is None:
                    break
                said, laid = self._design_room(now, target, batch, adding=laid_any, system=systems[not indoors(target)],
                                               wall_kinds=wall_kinds, mood=mood, whose=whose, cause=cause)
                if laid is None:
                    continue
                with self._lock:
                    fresh = self.world()
                    target = next((z for z in fresh["zones"] if z["id"] == zone["id"]), None)
                    if target is not None and self._lay_room(fresh, target, laid, at, str(said.get("idea") or ""),
                                                             str(said.get("looked") or ""), adding=laid_any):
                        self._surfaces(target, said)
                        # its work's things along the way, in time - a room designed before, only what is laid now
                        # among themselves: what stood there stays where it stood (2026-11-22)
                        self._order_by_time(fresh, target, only={one["id"] for one in fresh["items"]
                                                                 if one["zone"] == zone["id"]} - stood
                                            if redo else None)
                        laid_any = laid_now = True
                        self.save(fresh)
                asked = (getattr(self, "_asked_pieces", {}) or {}).pop(zone["id"], [])
                if asked and laid_now:
                    try:
                        self._build_pieces(zone["id"], asked, at, cause=cause)
                    except Exception:
                        log.info("a great piece could not be built", exc_info=True)
                if laid_now:
                    self._find_soon(at)                  # its pictures looked for now, beside the rooms still to come
            with self._lock:
                fresh = self.world()
                target = next((z for z in fresh["zones"] if z["id"] == zone["id"]), None)
                if target is not None:
                    if laid_now:
                        target.pop("redo_tries", None)
                        target.pop("design_cause", None)
                    elif redo:                          # its stand-ins come back (_cover_cards); tried again later
                        target["redo_tries"] = int(target.get("redo_tries") or 0) + 1
                    else:                               # tried and failed: tried again at most once more
                        target["design_tries"] = int(target.get("design_tries") or 0) + 1
                        if target["design_tries"] >= muse.ROOM_TRIES_MOST:
                            target["designed"] = at
                    self.save(fresh)
            if laid_now:
                done += 1
        with self._lock:
            fresh = self.world()
            if self._cover_cards(fresh, at):
                self.save(fresh)
        return done

    #: WHY A ROOM IS DESIGNED (the user, 2026-11-22: Play's largest cost, the rooms' designs, measured by why): each room
    #: design's calls - play_world_room, play_world_room_look and the great pieces it asks for - carry it on their task,
    #: "play_world_room:grown" (cause_task), so the model calls' log (models/manager.py -> the model_calls table's
    #: "task", the Debugger's call history) sums what each cause cost; modules.module_of counts it the task's own.
    DESIGN_CAUSES = ("new", "grown", "annex", "redesigned", "redrawn")
    #: A KEEPSAKE'S CALLS BY WHAT IS MADE (the user, 2026-11-24): its painting, its object and its look tagged with its
    #: size - "play_world_keepsake_paint:large" - so the model calls' log tells a small one's cost from a great piece's.
    KEEPSAKE_CAUSES = ("small", "large")

    def _design_cause(self, world: Dict[str, Any], zone: Dict[str, Any], adding: bool) -> str:
        """Why a room is designed now (DESIGN_CAUSES): "grown" - designed before, its new part designed (adding);
        "annex" - an annex's own first design; "redesigned" - its design let go of by a redesign (a great ground laid
        again, _lay_great); "redrawn" - the world drawn again from the start, over days it had drawn before
        (world["redrawn"]); "new" - its first."""
        if adding:
            return "grown"
        if zone.get("annex_of"):
            return "annex"
        if zone.get("design_cause") == "redesigned":
            return "redesigned"
        drawing = getattr(self, "_drawing", None)
        if world.get("redrawn") and drawing and str(drawing[1])[:10] <= str(world["redrawn"])[:10]:
            return "redrawn"
        return "new"

    @staticmethod
    def cause_task(task: str, cause: str) -> str:
        """A call's task with its cause (DESIGN_CAUSES) - "play_world_room:annex"; the task alone when none is said."""
        return f"{task}:{cause}" if cause else task

    def _design_room(self, world: Dict[str, Any], zone: Dict[str, Any], cards: List[Dict[str, Any]], adding: bool,
                     system: str, wall_kinds: set, mood: Optional[Dict[str, Any]], whose: Callable[[Dict[str, Any]], str],
                     cause: str = "") -> Tuple[Dict[str, Any], Optional[Dict[str, List[Dict[str, Any]]]]]:
        """ONE ROOM'S DESIGN FOR THESE CARDS (play_world_room), drawn and looked at once (play_world_room_look): the
        room as it is shown to the model - what stays marked on its floor, the wall columns taken - and, ADDING, every
        thing laid before staying. (what was said, what can be laid) - nothing laid when the calls failed. Each call
        tagged with why it is made (`cause`, DESIGN_CAUSES)."""
        floor = self._floor_tiles(zone) - self._great_parts_tiles(world, zone)
        bottom = max(y for _x, y in floor) + 1
        clear = set(places.inner_doorways(zone))
        if self._has_door(zone):
            clear |= {(zone["door"] + d, y) for d in range(DOOR_W) for y in (bottom - 2, bottom - 1)}
        mine = [one for one in world["items"] if one["zone"] == zone["id"]]
        staying = [one for one in mine if adding or self._kept_in_room(one)]
        kept, wall_taken = set(), set()
        for one in staying:
            if (ITEM_KINDS.get(one["kind"]) or {}).get("wall"):
                wall_taken |= {x for x, _y in self._tiles_of(one)}
            elif not one.get("on") and not one.get("hang"):
                kept |= self._tiles_of(one)
        rows, left, top = muse.room_grid(floor, places.inner_walls(zone), clear, kept)
        project = next((p for p in world.get("projects") or [] if whose(zone) in (p.get("tasks") or [])), None)
        muses = (world.get("muses") or {}).get(project["id"]) if project else None
        open_air = not indoors(zone)
        wall_width = 0 if open_air else zone["w"]          # an open place: no wall, nothing hangs on one
        news = self._news_of(world, zone)                   # the world then, for the design to show
        ask = {"room": {"name": zone.get("name", ""), "kind": zone["kind"], "size": f"{len(rows[0])} x {len(rows)}",
                        **({"open_air": True} if open_air else {})},
               **({"concept": zone["concept"]} if zone.get("concept") else {}),
               **({"muses": {k: ({kk: vv for kk, vv in v.items() if kk not in ("pixels", "tune")} if isinstance(v, dict) else v)
                             for k, v in muses.items() if k != "placed"}} if muses else {}),
               **({"great_ground": self._great_brief(world, zone)} if zone.get("great") else {}),
               **({"adding": True, "there": [{"kind": one["kind"], "name": one.get("name", "")} for one in staying][:40],
                   "idea": zone.get("room_idea", "")} if adding else
                  {"said_for_it": [{"kind": one["kind"], "name": one.get("name", ""), "why": str(one.get("why") or "")[:160]}
                                   for one in mine if not self._kept_in_room(one) and not one.get("carried")][:30]}),
               **({"the_world_then": [{"date": e["date"], "headline": e["headline"]} for e in news]} if news else {}),
               **({"their_pictures": [{"id": p["id"], "what": p.get("what", ""), "when": p.get("when", "")}
                                      for p in theirs.values()]}
                  if (theirs := self._room_pictures(world, zone, whose(zone))) else {}),

               **({"cards": [{"id": c["id"], "title": c["title"], "done_when": c["statement"][:160],
                              "status": c["status"], "depth": c["depth"],
                              **({"first": c["first"]} if c.get("first") else {})}   # its way through, in time
                             for c in cards]} if cards else {}),
               "grid": rows, "wall_width": wall_width,
               "pieces_most": pieces.pieces_allowed(len(floor)),
               **({"land_look": land.get("look")} if (land := next((r for r in world.get("regions") or []
                                                                    if r["id"] == zone.get("region")), {})).get("look") else {}),
               **({"materials_nearby": nearby} if (nearby := sorted({f"{z.get('wall_material') or '-'} walls, "
                                                                     f"{z.get('floor_material') or '-'} floor"
                                                                     for z in world["zones"] if z["id"] != zone["id"]
                                                                     and z.get("region") == zone.get("region")
                                                                     and (z.get("wall_material") or z.get("floor_material"))}))
                  else {}),
               **({"wall_taken": sorted(x - left for x in wall_taken)} if wall_taken else {})}
        fit = lambda kind: self._room_fit(kind, open_air)   # noqa: E731
        read = lambda answer: muse.read_room(answer, rows, left, top, fit, wall_kinds, wall_width,   # noqa: E731
                                             wall_taken={x - left for x in wall_taken})
        most = great.GREAT_ANSWER_MOST if zone.get("great") else muse.ROOM_ANSWER_MOST
        if zone.get("great"):
            system = system + "\n" + GREAT_GROUND_NOTE
        self._library = self._made_library()                # as it is now: what the rooms before made too
        library = pieces.room_pieces_note(self._library) + "\n" + made_lib.room_made_note(self._library)
        # ONE SYSTEM PROMPT FOR THE DESIGN AND ITS LOOK, BYTE FOR BYTE (the user, 2026-11-24: "1-5都做吧"): the library -
        # the same for every room of a growth, ~2.3k tokens told in both calls' messages, written to the cache at each -
        # said once at the end of the instructions, read from the cache by every call after the first; the look's own
        # instructions in its message, and both calls' language said in the same words (ROOM_WORDS).
        system = system + "\n\n" + ROOM_LIBRARY_NOTE + library
        # A ROOM DESIGNED BEFORE, USED AGAIN (the user, 2026-11-20: "重画不从零开始 ... 那你改吧"): the world drawn again
        # with this room the same - the same task, floor, cards and their state, its land's look and the language -
        # takes the design it had (ROOM_DESIGNS_FILE), no call made; the world's own passes after (its look, its ways,
        # its night) are made again over the whole of it.
        key = "" if adding else self._design_key(world, zone, whose, rows, wall_width, ask)
        kept = self._kept_design(key) if key else None
        try:
            reused = read(kept) if kept else None
            reused = reused if reused and (reused["floor"] or reused["wall"]) else None
            if reused:
                said, laid = kept, reused
                log.info("a room designed before used again (%s): no call made", zone.get("kind"))
            else:
                said = self._call(system, self.cause_task(muse.TASK_ROOM, cause),
                                  json.dumps(ask, ensure_ascii=False), most, ROOM_WORDS)
                if not self.KEEPSAKE_WAY:                # made things are keepsakes now (2026-11-24): none asked
                    self._make_asked(said, zone, ask.get("land_look") or "")    # what it asked to be made, made first
                laid = read(said)
                things = [{**one, "layer": layer} for layer, group in laid.items() for one in group]
                things += [{**one, "layer": "wall" if (ITEM_KINDS.get(one["kind"]) or {}).get("wall") else "floor"}
                           for one in staying if not one.get("on") and not one.get("hang")]
                picture = muse.draw_room(rows, things, left, top, wall_width, self._room_size) if things else None
                if picture is not None and (laid["floor"] or laid["wall"]):
                    looked = self._call(system, self.cause_task(muse.TASK_ROOM_LOOK, cause), [
                        {"type": "text", "text": json.dumps({"now_look_at_it": muse.ROOM_LOOK_SYSTEM,
                                                             "your_design": said, "grid": rows,
                                                             **({"adding": True} if adding else {})}, ensure_ascii=False)},
                        {"type": "image", "source": {"type": "base64", **picture}}], most, ROOM_WORDS)
                    # ITS CHANGES ONLY (the user, 2026-11-24): the look gives what it changes, the design kept for the
                    # rest (muse.with_look) - anything it could change before it still can, each part given whole.
                    again = muse.with_look(said, looked)
                    better = read(again)
                    if better["floor"] or better["wall"]:
                        said, laid = again, better
                if key and (laid["floor"] or laid["wall"]):
                    self._keep_design(key, said)
        except Exception:
            log.info("a room of the world could not be designed", exc_info=True)
            return {}, None
        if self.KEEPSAKE_WAY:
            # A ROOM'S SMALL THINGS FEW (the user, 2026-11-24: "房间里的小item不要太多，仅做简单装饰，核心还是keepsake"): its
            # furniture and its plain decor held by code (playkeepsakes.hold_plain), the rest let go - and no great
            # piece asked for by a room: a large thing is a keepsake now.
            laid = self._hold_plain(laid, staying, open_air)
            said = {**said, "pieces": []}
        # THE GREAT PIECES IT ASKED FOR (agent/playpieces.py), on its free floor - built after it is laid (_build_pieces).
        claimed = {(x - left, y - top) for one in laid["floor"]
                   for x, y in {(one["x"] + dx, one["y"] + dy) for dx in range(fit(one["kind"])[0] if fit(one["kind"]) else 1)
                                for dy in range(fit(one["kind"])[1] if fit(one["kind"]) else 1)}}
        self._asked_pieces = getattr(self, "_asked_pieces", {})
        self._asked_pieces[zone["id"]] = pieces.read_asked(said, rows, left, top, claimed, pieces.pieces_allowed(len(floor)))
        if reused:                                       # its pieces as they were built before: from the library
            shelf = (self._library or {}).get("pieces") or {}
            for one in self._asked_pieces[zone["id"]]:
                what = " ".join(str(one.get("what") or "").split())[:300]
                name = next((n for n, p in shelf.items() if what and p.get("description") == what
                             and int(p.get("w") or 0) <= one["w"] and int(p.get("h") or 0) <= one["h"]), "")
                if name and not one.get("use"):
                    one["use"] = name
        return said, laid if (laid["floor"] or laid["wall"] or laid["on"] or laid["hang"] or laid["under"]) else None

    @staticmethod
    def _hold_plain(laid: Dict[str, List[Dict[str, Any]]], there: List[Dict[str, Any]],
                    open_air: bool) -> Dict[str, List[Dict[str, Any]]]:
        """A room's design held to its bare structure, a few (playkeepsakes.hold_plain): what stands on the floor, on
        the wall, lies under foot, is set on a table or hangs - counted together, what is `there` already with them;
        what is set on a thing let go goes with it."""
        order = ("floor", "wall", "under", "on", "hang")
        flat = [(layer, one) for layer in order for one in laid.get(layer) or []]
        kept = keepsakes.hold_plain([one for _layer, one in flat], lambda kind: ITEM_KINDS.get(kind) or {}, there, open_air)
        ids = {id(one) for one in kept}
        out = {layer: [one for one in laid.get(layer) or [] if id(one) in ids] for layer in order}
        hosts = {id(one) for one in out["floor"]}
        out["on"] = [one for one in out["on"] if not isinstance(one.get("on"), dict) or id(one["on"]) in hosts]
        return {**laid, **out}

    def _design_key(self, world: Dict[str, Any], zone: Dict[str, Any], whose: Callable[[Dict[str, Any]], str],
                    rows: List[str], wall_width: int, ask: Dict[str, Any]) -> str:
        """What makes a room the same room when the world is drawn again: its task, kind and style, its floor as the
        model is shown it, its cards and their state, its land's look and scene, the language - a hash of them."""
        region = next((r for r in world.get("regions") or [] if r.get("id") == zone.get("region")), {})
        same = {"task": whose(zone), "kind": zone.get("kind"), "style": zone.get("style"), "great": bool(zone.get("great")),
                "grid": rows, "wall_width": wall_width,
                "cards": sorted((str(c.get("id")), str(c.get("status"))) for c in ask.get("cards") or []),
                "land": [region.get(k) for k in ("biome", "theme", "look", "palette", "architecture")],
                "language": self._shown_language()}
        return hashlib.sha1(json.dumps(same, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()

    def minimap(self) -> Dict[str, Any]:
        """The map's kept pictures (MINIMAP_FILE): {"v", "blocks": {key: [sig, url]}}."""
        try:
            said = json.loads((self.folder / MINIMAP_FILE).read_text(encoding="utf-8"))
            if isinstance(said, dict) and isinstance(said.get("blocks"), dict):
                return said
        except Exception:
            pass
        return {"v": "", "blocks": {}}

    def keep_minimap(self, version: str, blocks: Any, whole: Any = None) -> int:
        """Blocks drawn anew kept with the rest - all let go when the drawing's version changed - and the whole map as
        one picture with each block's mark (`whole`), put in place at once the next time. How many blocks."""
        fresh = []
        for one in blocks if isinstance(blocks, list) else []:
            if (isinstance(one, list) and len(one) == 3 and all(isinstance(x, str) for x in one)
                    and one[2].startswith("data:image/") and len(one[2]) <= MINIMAP_BLOCK_MOST and len(one[0]) <= 40):
                fresh.append(one)
        if not fresh:
            return 0
        with self._lock:
            said = self.minimap()
            kept = said["blocks"] if str(said.get("v")) == str(version) else {}
            for key, sig, url in fresh:
                kept.pop(key, None)
                kept[key] = [sig, url]
            while len(kept) > MINIMAP_BLOCKS_MOST:                # the oldest let go of
                kept.pop(next(iter(kept)))
            said_whole = said.get("whole") if str(said.get("v")) == str(version) else None
            if (isinstance(whole, dict) and isinstance(whole.get("url"), str) and whole["url"].startswith("data:image/")
                    and len(whole["url"]) <= MINIMAP_WHOLE_MOST and isinstance(whole.get("sigs"), dict)
                    and all(isinstance(whole.get(k), (int, float)) for k in ("left", "top", "w", "h"))):
                said_whole = {k: whole[k] for k in ("left", "top", "w", "h", "sigs", "url")}
                # ITS CLOUDS WITH IT (the user, 2026-11-23: the sky city's clouds only after zooming out and in): a
                # block put in place from this picture is never laid, so its clumps come from here (play.js).
                clouds = _minimap_clouds(whole.get("clouds"))
                if clouds is not None and isinstance(whole.get("cv"), (int, float)):
                    said_whole.update(clouds=clouds, cv=whole["cv"])
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                partial = self.folder / (MINIMAP_FILE + ".new")
                partial.write_text(json.dumps({"v": str(version), "blocks": kept,
                                               **({"whole": said_whole} if said_whole else {})}), encoding="utf-8")
                partial.replace(self.folder / MINIMAP_FILE)
            except OSError:
                log.info("the map's pictures could not be kept", exc_info=True)
                return 0
        return len(fresh)

    def _kept_design(self, key: str) -> Optional[Dict[str, Any]]:
        try:
            said = json.loads((self.folder / ROOM_DESIGNS_FILE).read_text(encoding="utf-8"))
            one = (said.get(key) or {}).get("said") if isinstance(said, dict) else None
            return one if isinstance(one, dict) else None
        except Exception:
            return None

    def _keep_design(self, key: str, said: Dict[str, Any]) -> None:
        with self._lock:
            try:
                kept = json.loads((self.folder / ROOM_DESIGNS_FILE).read_text(encoding="utf-8"))
                kept = kept if isinstance(kept, dict) else {}
            except Exception:
                kept = {}
            kept.pop(key, None)
            kept[key] = {"said": said, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            if len(kept) > ROOM_DESIGNS_MOST:                 # the oldest let go of
                kept = dict(list(kept.items())[-ROOM_DESIGNS_MOST:])
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                (self.folder / ROOM_DESIGNS_FILE).write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
            except OSError:
                log.info("a room's design could not be kept", exc_info=True)

    # -- each project's work as a tree, from its picture (agent/playtrees.py; the user, 2026-11-22) --------------------
    #: What of a card the world keeps.
    CARD_KEYS = ("id", "parent", "title", "statement", "type", "status", "depth", "minutes", "tries", "reworks", "first",
                 "result")
    #: Cards gone from a task's tree kept for what stands for them (_keep_gone), at most this many a task.
    CARDS_BEFORE_MOST = 400

    def _trees_of(self, world: Dict[str, Any], tasks: List[str], at: str) -> Dict[str, List[Dict[str, Any]]]:
        """EACH TASK'S TREE FROM ITS PROJECT'S PICTURE (the user, 2026-11-22, the redesign's section 11: "Play's work
        trees come from the project picture ... no more experience_cards ... or Play's own guessed trees.json"): built by
        code (playtrees.picture_tree: its one line the root; under it its to-dos and the work stage's deliverables for
        it), NO MODEL ASKED; kept in the world with the time of the picture it was built from ("work_trees_from") and
        built again only when that picture is written again. Looked at: these days' tasks, and every task whose tree
        came from a picture before. A TASK WITH NO PICTURE YET is given no tree - one it had before kept exactly as it
        is, so nothing that stands for its cards moves or changes. A card gone from a tree built again is kept apart for
        what stands for it (_keep_gone). {task id: its cards in the tree's order, each with its depth} - these days'."""
        tasks = [str(t) for t in dict.fromkeys(tasks) if str(t)]
        kept = world.setdefault("work_trees", {})
        stamps = world.setdefault("work_trees_from", {})
        looked = tasks + [t for t in stamps if t not in tasks]
        sources: Dict[str, Dict[str, Any]] = {}
        if callable(self.project_work) and looked:
            try:
                sources = dict(self.project_work(looked) or {})
            except Exception:
                log.debug("the projects' pictures could not be read for the world", exc_info=True)
        for task in looked:
            source = sources.get(task)
            if not isinstance(source, dict):
                continue                                # no picture yet: its tree, if it has one, as it is
            stamp = str(source.get("updated_at") or "")
            if kept.get(task) and stamps.get(task) == stamp:
                continue                                # the same picture: built from it already
            built = playtrees.picture_tree(task, source.get("picture") or {}, source.get("deliverables") or [])
            if not built:
                continue
            self._keep_gone(world, task, kept.get(task) or [], built)
            kept[task] = [{k: c[k] for k in self.CARD_KEYS if k in c} for c in built]
            stamps[task] = stamp
        return {t: kept[t] for t in tasks if kept.get(t)}

    def _keep_gone(self, world: Dict[str, Any], task: str, old: List[Dict[str, Any]], new: List[Dict[str, Any]]) -> None:
        """A CARD GONE FROM ITS TREE - one of the tree it had before its picture came (the Work panel's, or one the world
        once made), or a to-do its picture no longer has - KEPT APART AS IT LAST WAS ("work_trees_before"), for what
        stands for it: the things and places marked with it, a great ground's stages (the user, 2026-11-22: what is
        placed does not move - its look stays with it). Never given to a design as work; one back in its tree let go."""
        ids = {c.get("id") for c in new}
        before = world.setdefault("work_trees_before", {})
        mine = [c for c in before.get(task) or [] if c.get("id") not in ids]
        standing = {str(one.get("card")) for one in world.get("items") or [] if one.get("card")}
        standing |= {str(z.get("card")) for z in world.get("zones") or [] if z.get("card")}
        for ground in (world.get("great") or {}).values():
            for group in ground.get("stage_groups") or []:
                standing |= {str(c) for c in group.get("cards") or []}
            standing |= {str(f.get("card")) for f in ground.get("featured") or [] if isinstance(f, dict) and f.get("card")}
        for card in old:
            if card.get("id") in ids or str(card.get("id")) not in standing:
                continue
            mine = [c for c in mine if c.get("id") != card["id"]] + [{k: card[k] for k in self.CARD_KEYS if k in card}]
        if mine:
            before[task] = mine[-self.CARDS_BEFORE_MOST:]
        else:
            before.pop(task, None)
        if not before:
            world.pop("work_trees_before", None)

    # -- each task's work as a tree of cards (playmuse; the user, 2026-11-19) - KEPT, NOT CALLED -----------------------
    def _card_trees_of(self, world: Dict[str, Any], tasks: List[str], at: str) -> Dict[str, List[Dict[str, Any]]]:
        """NO LONGER CALLED (the user, 2026-11-22, the redesign's section 11 - the trees come from the project pictures,
        _trees_of): EACH TASK'S TREE: the Work panel's cards (read only) - else the one the world made for it before,
        kept and used again ("这个工作树可以保留，允许复用") - else one made now (play_world_tree), for the tasks that
        have none, TREES_A_CALL at a time. {task id: its cards in the tree's order, each with its depth}."""
        tasks = [str(t) for t in dict.fromkeys(tasks) if str(t)]
        panel: Dict[str, List[Dict[str, Any]]] = {}
        if callable(self.cards) and tasks:
            try:
                panel = dict(self.cards(tasks) or {})
            except Exception:
                log.debug("the work's cards could not be read for the world", exc_info=True)
        # KEPT APART FROM THE WORLD (the user, 2026-11-19: "我说的复用只要是play world 能复用就行"): in trees.json beside it,
        # so a world drawn again (world.json moved aside) still has them - made once, never paid for twice.
        made = self._kept_trees()
        made.update({t: one for t, one in (world.pop("trees", None) or {}).items() if t not in made})
        wanted = [t for t in tasks if not panel.get(t) and not (made.get(t) or {}).get("cards")]
        if wanted:
            info = getattr(self, "_important_info", {}) or {}
            small = getattr(self, "_small_titles", {}) or {}
            ask = {"tasks": [{"id": t, "title": (info.get(t) or {}).get("title") or small.get(t, ""),
                              "what": str((info.get(t) or {}).get("summary") or "")[:400],
                              "materials": [str(m.get("name") if isinstance(m, dict) else m)[:80]
                                            for m in ((info.get(t) or {}).get("materials") or [])][:12]}
                             for t in wanted[:muse.TREES_A_CALL]]}
            try:
                found = self._call(muse.TREE_SYSTEM.format(most=muse.TREE_MADE_MOST), muse.TASK_TREE,
                                   json.dumps(ask, ensure_ascii=False), 8000, '"title" and "statement"')
                for task, cards in muse.read_trees(found, wanted).items():
                    made[task] = {"made": at, "cards": cards}
            except Exception:
                log.info("the work's trees could not be made for the world", exc_info=True)
        self._keep_trees(made)
        trees = {}
        for task in tasks:
            cards = panel.get(task) or (made.get(task) or {}).get("cards") or []
            if cards:
                trees[task] = muse.forest(cards)
        world["work_trees"] = {**(world.get("work_trees") or {}), **{t: [{k: c[k] for k in (
            "id", "parent", "title", "statement", "type", "status", "depth", "minutes", "tries", "reworks", "first",
            "result") if k in c} for c in cards] for t, cards in trees.items()}}
        return trees

    def _kept_trees(self) -> Dict[str, Dict[str, Any]]:
        """The trees the world made for tasks without one, as kept beside it ({} when none)."""
        try:
            said = json.loads((self.folder / TREES_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return said if isinstance(said, dict) else {}

    def _keep_trees(self, trees: Dict[str, Dict[str, Any]]) -> None:
        if not trees:
            return
        with self._lock:
            self.folder.mkdir(parents=True, exist_ok=True)
            spare = (self.folder / TREES_FILE).with_suffix(".json.new")
            spare.write_text(json.dumps(trees, ensure_ascii=False, indent=1), encoding="utf-8")
            spare.replace(self.folder / TREES_FILE)

    def _card_named(self, card_id: str) -> Optional[Dict[str, Any]]:
        """A card of a tree of this growth (or kept in the world), by its id."""
        if not card_id:
            return None
        for cards in list((getattr(self, "_trees", None) or {}).values()):
            for one in cards:
                if one["id"] == card_id:
                    return one
        return getattr(self, "_card_index", {}).get(card_id)

    @staticmethod
    def _mark_card(item: Dict[str, Any], card: Optional[Dict[str, Any]]) -> None:
        """A thing standing for a card of the work: which, its title, what is true when it is done, and its status."""
        if card is None:
            return
        item.update(card=card["id"], card_title=card["title"], card_statement=card.get("statement", ""),
                    card_status=card.get("status", "open"))

    def _task_zones(self, world: Dict[str, Any], task: str) -> List[Dict[str, Any]]:
        """A task's places: its own, its parts, the scenes it is grouped into - not its ground."""
        return [z for z in world["zones"] if (not z.get("plot") or z.get("great"))
                and (str(z.get("task") or "") == task or z.get("part_of") == task or task in (z.get("tasks") or []))]

    def _room_cards(self, world: Dict[str, Any], rooms: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        """WHICH CARDS EACH ROOM HOLDS: a place of a deliverable ("card") its card and all under it; a task's other
        rooms the rest of its tree, shared out in the tree's order - a card shown by a thing kept elsewhere left out."""
        trees = dict(world.get("work_trees") or {})
        self._card_index = {c["id"]: c for cards in trees.values() for c in cards}
        shown = {one.get("card") for one in world["items"] if one.get("card")}
        out: Dict[str, List[Dict[str, Any]]] = {}
        for task, tree in trees.items():
            places = [z for z in rooms if z in self._task_zones(world, task)]
            if not places:
                continue
            given: set = set()
            for zone in places:
                if zone.get("card"):
                    mine = muse.subtree(tree, zone["card"])
                    out[zone["id"]] = mine
                    given |= {c["id"] for c in mine}
            rest = [c for c in tree if c["id"] not in given]
            others = [z for z in places if not z.get("card")]
            if not others:
                continue
            per = -(-len(rest) // len(others))
            for n, zone in enumerate(others):
                out.setdefault(zone["id"], []).extend(rest[n * per:(n + 1) * per])
        for zone_id in list(out):
            kept_here = {one.get("card") for one in world["items"] if one["zone"] == zone_id and one.get("card")
                         and self._kept_in_room(one)}
            out[zone_id] = [c for c in out[zone_id] if c["id"] not in (shown - kept_here) or c["id"] in kept_here]
        return out

    # -- A PROJECT'S GREAT GROUND (agent/playgreat.py; the user, 2026-11-19) ------------------------------------------
    def _great_grounds(self, at: str) -> int:
        """EACH PROJECT LARGE ENOUGH ONE GREAT GROUND: its places in its main land, gathered, at least
        GREAT_AREA_LEAST tiles or GREAT_PLACES_LEAST places - designed once (_design_great), then again only when it
        has grown GREAT_REDO_GROWN times or its tasks changed. How many were designed."""
        with self._lock:
            world = self.world()
        done = 0
        for project in list(world.get("projects") or []):
            pid = str(project.get("id") or "")
            tasks = [str(one) for one in project.get("tasks") or []]
            if not pid or not tasks:
                continue
            ground = next((z for z in world["zones"] if z.get("great") == pid), None)
            # (its annex beside it - _enlarge_great - never taken into its frame: it is not laid again with it)
            mine = [z for z in world["zones"] if not z.get("great") and not (ground and z.get("annex_of") == ground["id"]) and (
                str(z.get("task") or "") in tasks or z.get("part_of") in tasks or set(z.get("tasks") or []) & set(tasks))]
            places_ = [z for z in mine if not z.get("plot")]
            if not places_:
                continue
            main = max(places_, key=lambda z: z["w"] * z["h"])
            region = next((r for r in world["regions"] if r["id"] == (ground or main).get("region")), None)
            if region is None:
                continue
            mine = [z for z in mine if z.get("region") == region["id"]]
            places_ = [z for z in mine if not z.get("plot")]
            rects = [places.zone_rect(z) for z in mine] + ([places.zone_rect(ground)] if ground else [])
            if not rects:
                continue
            x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
            x1, y1 = max(r[2] for r in rects), max(r[3] for r in rects)
            area = (x1 - x0) * (y1 - y0)
            if ground is None and area < great.GREAT_AREA_LEAST and len(places_) < great.GREAT_PLACES_LEAST:
                continue
            kept = (world.get("great") or {}).get(pid) or {}
            with_places = sorted({str(z.get("task") or z.get("part_of") or "") for z in places_} - {""})
            if kept and self._great_progress(world, pid):
                with self._lock:                         # its stages as far as they are now
                    fresh = self.world()
                    if self._great_progress(fresh, pid):
                        self.save(fresh)
            # NEVER OVER ANOTHER'S PLACES (the user, 2026-11-20: "这里怎么把2个区域混一起了"): its places far apart,
            # the frame round them took in the places of others between them. Then a ground of its own size - its
            # places' floors and room round them - on free ground in its land, else in a land of its own (its theme
            # the same, _district); its places gathered into it as it is laid (_lay_great).
            own = {z["id"] for z in mine} | ({ground["id"]} if ground else set())
            over = [z for z in world["zones"] if z["id"] not in own and z.get("region") == region["id"]
                    and places.zone_rect(z)[0] < x1 and x0 < places.zone_rect(z)[2]
                    and places.zone_rect(z)[1] < y1 and y0 < places.zone_rect(z)[3]]
            # ASKED TO BE DESIGNED AGAIN LARGER (_enlarge_great's last way, 2026-12-02): on free ground as large as its
            # places need and what it could not hold besides.
            redo = (kept or {}).get("redo") or None
            if over or redo:
                moved = self._great_free(world, project, main, places_, region, own,
                                         more=int((redo or {}).get("want") or 0))
                if moved is None:
                    log.info("no free ground for the great ground of %s", project.get("name"))
                    continue
                region, (x0, y0, x1, y1) = moved
                area = (x1 - x0) * (y1 - y0)
            elif kept and set(kept.get("tasks") or []) == set(with_places) and \
                    area < great.GREAT_REDO_GROWN * float(kept.get("area") or 0):
                continue
            if self._design_great(world, project, places_, region, (x0, y0 + 1, x1 - x0, y1 - y0 - 1), with_places, at):
                done += 1
                with self._lock:
                    world = self.world()
                    if redo and self._ground_things_home(world, pid):
                        self.save(world)
        return done

    def _ground_things_home(self, world: Dict[str, Any], pid: str) -> int:
        """A GREAT GROUND DESIGNED AGAIN ELSEWHERE OR LARGER: what of it was kept (its keepsakes, the user's pictures -
        _kept_in_room) and no longer stands on its open ground, put where a keepsake of its size would go
        (_keepsake_spot), what was set on it with it. How many were."""
        ground = next((z for z in world["zones"] if z.get("great") == pid), None)
        if ground is None:
            return 0
        open_ground = self._floor_tiles(ground) - self._great_parts_tiles(world, ground)
        moved = 0
        for one in [o for o in world["items"] if o.get("zone") == ground["id"] and not (o.get("on") or o.get("hang"))]:
            if self._tiles_of(one) <= open_ground:
                continue
            spot = self._spot_apart(world, ground, one)
            if spot is None:
                continue
            dx, dy = spot[0] - one["x"], spot[1] - one["y"]
            for this in world["items"]:
                if this is one or (this.get("zone") == ground["id"] and one.get("id")
                                   and one["id"] in (this.get("on"), this.get("hang"))):
                    this["x"], this["y"] = this["x"] + dx, this["y"] + dy
            moved += 1
        if moved:
            log.info("things of a great ground designed again put on its open ground: %d", moved)
        return moved

    def _great_free(self, world: Dict[str, Any], project: Dict[str, Any], main: Dict[str, Any],
                    places_: List[Dict[str, Any]], region: Dict[str, Any], own: set, more: int = 0
                    ) -> Optional[Tuple[Dict[str, Any], Tuple[int, int, int, int]]]:
        """Free ground for a project's great ground, as large as its places need (GREAT_ROOM_ROUND times their
        floors, at least GREAT_AREA_LEAST): in its land, near its largest place; else in a land of its own beside the
        others, its theme the same (_district). `more`: so many tiles besides (_enlarge_great). The land and the frame
        (x0, y0, x1, y1), or None."""
        need = max(great.GREAT_AREA_LEAST, int(sum(z["w"] * (z["h"] + 1) for z in places_) * GREAT_ROOM_ROUND)) + more
        widest = max(z["w"] for z in places_) + 4
        w = max(widest, math.ceil(math.sqrt(need * 1.4)))
        h = max(max(z["h"] for z in places_) + 5, math.ceil(need / w))
        others = [places.zone_rect(z) for z in world["zones"] if z["id"] not in own]
        anchor = (main["x"] + main["w"] / 2, main["y"] + main["h"] / 2)
        spot = places.find_spot(world, region, "estate", w, h, anchor, str(project.get("id")), others)
        if spot is None:
            for more in (1.5, 3, 6):
                try:
                    region = self._district(world, str(project.get("id")), main, _now(),
                                            name=str(project.get("name") or ""), area=int(w * h * more))
                except Exception:
                    log.info("no land of its own could be opened for %s", project.get("name"), exc_info=True)
                    return None
                spot = places.find_spot(world, region, "estate", w, h, places.heart(world, region),
                                        str(project.get("id")), others)
                if spot is not None:
                    break
        if spot is None:
            return None
        return region, (spot[0], spot[1], spot[0] + w, spot[1] + h)     # its footprint, round it, free too

    def _great_box_for_shape(self, world: Dict[str, Any], project: Dict[str, Any], places_: List[Dict[str, Any]],
                             region: Dict[str, Any], box: Tuple[int, int, int, int], shape: Dict[str, Any]
                             ) -> Tuple[int, int, int, int]:
        """A GREAT GROUND AS LARGE AS ITS OUTLINE NEEDS (the user, 2026-12-02: "都可以" - a band took 54 of each 100 tiles
        of its box, and its places most of that): its box made larger, right and down, till its outline holds
        GREAT_ROOM_ROUND times its places' floors (GREAT_AREA_LEAST at least) - over free ground only (_ground_free);
        as it was when there is none."""
        left, top, w, h = box
        need = max(great.GREAT_AREA_LEAST, int(sum(z["w"] * (z["h"] + 1) for z in places_) * GREAT_ROOM_ROUND))
        have = len(great.shape_tiles(shape, box))
        if have >= need or not have:
            return box
        ratio = need / have
        own = {z["id"] for z in places_} | {z["id"] for z in world["zones"] if z.get("great") == str(project.get("id"))
                                            or z.get("in_great") == str(project.get("id"))}
        ground = {"id": "", "kind": "estate", "region": region["id"], "x": left, "y": top - 1}
        was_inside = "ox" in region and places.within_shape(region, places.zone_rect({**ground, "w": w, "h": h}))
        scale = math.sqrt(ratio)
        for W, H in ((math.ceil(w * scale), math.ceil(h * scale)), (w, math.ceil(h * ratio)), (math.ceil(w * ratio), h)):
            if self._ground_free(world, {**ground, "w": W, "h": H, "_was_inside": was_inside}, own):
                log.info("a great ground made larger for its outline: %s (%d x %d, was %d x %d)", project.get("name"),
                         W, H, w, h)
                return left, top, W, H
        return box

    def _design_great(self, world: Dict[str, Any], project: Dict[str, Any], places_: List[Dict[str, Any]],
                      region: Dict[str, Any], box: Tuple[int, int, int, int], tasks: List[str], at: str) -> bool:
        """ONE PROJECT'S GREAT GROUND (agent/playgreat.py): the survey of where it stands and the human places to draw
        from (play_world_great_survey, the web searched - nothing of the project sent), its outline, its plan
        (play_world_great_plan) - then laid (_lay_great); its open ground designed after with the rooms. Whether it was."""
        left, top, w, h = box
        others = [r for r in world["regions"] if r["id"] != region["id"]]
        # A land opened for a project is named after it (_district): its name never goes to the web's survey.
        named = ("scene", "biome", "layout", "weather", "edges") if region.get("district_of") else \
            ("name", "scene", "biome", "layout", "weather", "edges")
        here = {"land": {k: region.get(k) for k in named if region.get(k)},
                "size": f"{w} x {h} tiles",
                "around": [{k: r.get(k) for k in ("scene", "biome", "edges") if r.get(k)} for r in others][:6],
                "near": sorted({z["kind"] for z in world["zones"] if z.get("region") == region["id"] and z not in places_
                                and not z.get("plot")})[:12]}
        try:
            # WHAT IS THEIRS KNOWN TO THE SEARCH'S GUARD (the user, 2026-11-20: "这一步没有加搜索检查...这个改就行"): the
            # project's name and summary, its tasks' titles, its places' names, its cards' titles - none of it in a search.
            book = world.get("tasks") or {}
            theirs = {"project": [project.get("name"), project.get("summary")],
                      "tasks": [(book.get(t) or {}).get("title") for t in tasks],
                      "places": [z.get("name") for z in places_] + [z.get("task_title") for z in places_],
                      "cards": [c.get("title") for t in tasks for c in (world.get("work_trees") or {}).get(t) or []]}
            survey = great.read_survey(self._call(great.survey_system(), great.TASK_GREAT_SURVEY,
                                                  json.dumps(here, ensure_ascii=False), 2500,
                                                  '"surroundings", "where" and "traits"', web=True,
                                                  theirs=json.dumps(theirs, ensure_ascii=False)))
        except Exception:
            log.info("the ground of %s could not be surveyed", project.get("name"), exc_info=True)
            return False
        seed = (sum(ord(ch) for ch in str(project.get("id"))) % 628) / 100
        shape = {"kind": survey["shape"], "seed": seed}
        box = self._great_box_for_shape(world, project, places_, region, box, shape)
        grid = great.coarse_grid(shape, box)
        trees = world.get("work_trees") or {}
        book = world.get("tasks") or {}
        info = getattr(self, "_important_info", {}) or {}
        cards = {t: [{k: c[k] for k in ("id", "title", "status", "depth", "minutes", "tries", "reworks") if k in c}
                     for c in (trees.get(t) or [])[:GREAT_CARDS_TOLD]] for t in tasks}
        by_time = [i for t in tasks for i in muse.featured_steps(trees.get(t) or [])[:2]]
        open_kinds = [k for k in places.OUTDOOR if k in ZONE_KINDS and k not in GREAT_NOT_PARTS]
        indoor_kinds = [k for k in ZONE_KINDS if not ZONE_KINDS[k].get("outdoor") and k != "home"]
        main_zone = max(places_, key=lambda z: z["w"] * z["h"])
        muses = (world.get("muses") or {}).get(project["id"]) or {}
        ask = {"survey": survey, "grid": grid, "mode": survey["mode"],
               **({"concept": main_zone["concept"]} if main_zone.get("concept") else {}),
               **({"muses": {"design": muses.get("design")}} if muses.get("design") else {}),
               "tasks": [{"id": t, "title": (info.get(t) or {}).get("title") or next(
                   (z.get("task_title") or z.get("name") for z in places_ if z.get("task") == t), t),
                          "minutes": round(float((book.get(t) or {}).get("minutes") or 0))} for t in tasks],
               "work": cards, **({"stood_out_by_time": by_time} if by_time else {})}
        try:
            plan = great.read_plan(self._call(great.plan_system(open_kinds, indoor_kinds, muse.STAGES_MOST),
                                              great.TASK_GREAT_PLAN, json.dumps(ask, ensure_ascii=False), 6000,
                                              '"idea", "why" and "title"'),
                                   grid, tasks, {t: [c["id"] for c in cs] for t, cs in cards.items()}, survey["mode"],
                                   open_kinds, indoor_kinds)
        except Exception:
            log.info("the ground of %s could not be planned", project.get("name"), exc_info=True)
            return False
        plan["by_time"] = [{"card": i, "by": "time"} for i in by_time if i not in {f["card"] for f in plan["featured"]}][:2]
        with self._lock:
            fresh = self.world()
            fresh_places = [z for z in fresh["zones"] if z["id"] in {one["id"] for one in places_}]
            self._lay_great(fresh, project, fresh_places, region, box, shape, survey, plan, tasks, at)
            self.save(fresh)
        return True

    def _lay_great(self, world: Dict[str, Any], project: Dict[str, Any], places_: List[Dict[str, Any]],
                   region: Dict[str, Any], box: Tuple[int, int, int, int], shape: Dict[str, Any],
                   survey: Dict[str, Any], plan: Dict[str, Any], tasks: List[str], at: str) -> None:
        """THE GREAT GROUND LAID: the project's old blocks' grounds let go; one ground in its outline; each task's
        place its part as planned - open, its own outline on the ground; under a roof, a hall of the one building -
        what the plan left out placed by the code on the ground's free cells; their things kept only where they must
        be (muses, the news), the rest designed again with the ground."""
        pid = str(project["id"])
        left, top, w, h = box
        old = {z["id"] for z in world["zones"] if z.get("plot") and not z.get("great") and str(z.get("task") or "") in tasks}
        world["zones"] = [z for z in world["zones"] if z["id"] not in old]
        world["items"] = [i for i in world["items"] if i.get("zone") not in old]
        ground = next((z for z in world["zones"] if z.get("great") == pid), None)
        if ground is None:
            ground = {"id": new_zone_id(world), "kind": "estate", "plot": True, "great": pid,
                      "span": [1, 1], "style": "", "grown": [], "door": 0, "made": at}
            world["zones"].insert(0, ground)            # laid first: its parts drawn over it
        days = sorted({d for z in places_ for d in z.get("days") or []})
        ground.update(name=str(project.get("name") or ground.get("name") or "")[:60], why=plan.get("idea") or "",
                      region=region["id"], x=left, y=top - 1, w=w, h=h, shape=shape, task=tasks[0] if tasks else "",
                      tasks=list(tasks), **({"days": [days[0], days[-1]]} if days else {}))
        if ground.pop("designed", None):                 # laid again: its design's calls "redesigned" (DESIGN_CAUSES)
            ground["design_cause"] = "redesigned"
        world["items"] = [i for i in world["items"] if i.get("zone") != ground["id"] or self._kept_in_room(i)]
        grid = great.coarse_grid(shape, box)
        free = {(c, r) for r, row in enumerate(grid) for c, ch in enumerate(row) if ch == "#"}
        for part in plan["parts"]:
            c, r, cw, ch = part["cell"]
            free -= {(c + dx, r + dy) for dx in range(cw) for dy in range(ch)}
        by_task = {p["task"]: p for p in plan["parts"]}
        for zone in sorted(places_, key=lambda z: -(z["w"] * z["h"])):
            task = str(zone.get("task") or zone.get("part_of") or "")
            part = by_task.pop(task, None)
            if part is None:                             # left out: on the largest free run of cells
                spot = self._free_cells(free, 3, 3) or self._free_cells(free, 2, 2)
                if spot is None:
                    continue
                part = {"task": task, "kind": zone["kind"] if not indoors(zone) else "garden", "indoor": False,
                        "cell": list(spot), "shape": "blob", "why": ""}
                free -= {(spot[0] + dx, spot[1] + dy) for dx in range(spot[2]) for dy in range(spot[3])}
            tx, ty, tw, th = great.part_rect(part, box)
            before = self.floor_of(zone)
            zone["kind"] = part["kind"]
            if part["indoor"]:
                zone.update(x=tx, y=ty, w=max(6, tw - 2), h=max(4, th - 6))
                zone["door"] = zone["x"] + 1 + zone["w"] // 2      # its door on its new wall (_doors_on_walls)
                zone.pop("shape", None)
                if zone.pop("designed", None):           # designed before, again with its ground: "redesigned"
                    zone["design_cause"] = "redesigned"
            else:
                zone.update(x=tx, y=ty - 1, w=max(3, tw), h=max(3, th))
                zone["shape"] = {"kind": part["shape"], "seed": (len(zone["id"]) * 1.7) % 6.283}
                zone["designed"] = at                    # designed with the ground, as one
            zone.update(region=region["id"], in_great=pid, **({"part_why": part["why"]} if part.get("why") else {}))
            zone.pop("landmark", None)
            after = self.floor_of(zone)
            dx, dy = after[0] - before[0], after[1] - before[1]
            kept = []
            for item in world["items"]:
                if item.get("zone") != zone["id"]:
                    kept.append(item)
                elif self._kept_in_room(item):           # its muse, its news: kept, moved with it
                    item["x"] += dx
                    item["y"] += dy
                    kept.append(item)
            world["items"] = kept
        self._join_halls(world, pid, box, [p for p in plan["parts"] if p["indoor"]])
        cards = [c for t in tasks for c in (world.get("work_trees") or {}).get(t) or []]
        world.setdefault("great", {})[pid] = {
            "area": w * h, "box": list(box), "tasks": list(tasks), "made": at, "mode": survey["mode"],
            "shape": shape, "survey": survey.get("surroundings", ""), "references": survey.get("references") or [],
            "idea": plan.get("idea", ""), "ways": plan.get("ways", ""),
            "stages": muse.stages_of(cards, plan.get("stages") or []) or [s for t in tasks for s in muse.stages_of(
                (world.get("work_trees") or {}).get(t) or [])][:muse.STAGES_MOST],
            "stage_cells": [s.get("cell") for s in plan.get("stages") or []],
            "stage_groups": [{"title": s["title"], "cards": s["cards"]} for s in plan.get("stages") or []],
            "featured": (plan.get("featured") or []) + (plan.get("by_time") or [])}

    def _join_halls(self, world: Dict[str, Any], pid: str, box: Tuple[int, int, int, int],
                    parts: List[Dict[str, Any]]) -> None:
        """ONE BUILDING OF ROOMS (the user, 2026-11-19: "融合之后不要独立房子"; "真正连通，允许有的连通有的不，像一个个房间"):
        a great ground's halls side by side in a row where the first stands - one top, one depth, each next one's left
        wall the last one's right - a door through the wall they share where the plan said "open_to_next"; a row too
        wide for the ground going on in a second building below. An open part a hall now stands on moved to free ground."""
        left, top, w, h = box
        order = {p["task"]: n for n, p in enumerate(parts)}
        halls = sorted((z for z in world["zones"] if z.get("in_great") == pid and indoors(z)),
                       key=lambda z: (order.get(str(z.get("task") or ""), 99), z["x"]))
        if not halls:
            return
        joins = {p["task"]: p.get("open_to_next", True) for p in parts}
        depth = min(max(z["h"] for z in halls), max(4, h - 7))
        x, y = max(left, min(z["x"] for z in halls)), max(top, min(z["y"] for z in halls))
        before = None
        for zone in halls:
            zone["inner_doors"] = []
            if before is not None and x + zone["w"] + 2 > left + w:      # too wide: the next building, below
                x, y, before = left, y + depth + 7, None
            moved = (x - zone["x"], y - zone["y"])
            zone.update(x=x, y=y, h=depth)
            zone["door"] = zone["x"] + 1 + zone["w"] // 2          # its door on its new wall (_doors_on_walls)
            for item in world["items"]:
                if item.get("zone") == zone["id"]:
                    item["x"] += moved[0]
                    item["y"] += moved[1]
            if before is not None and joins.get(str(before.get("task") or ""), True):
                # the wall they share is the last one's right: a door through it, two tall, half way down
                before["inner_doors"].append({"x": zone["x"], "y": zone["y"] + 3 + max(0, depth // 2 - 1)})
            before = zone
            x = zone["x"] + zone["w"] + 1                # the next one's left wall this one's right
        taken = set()
        for zone in halls:
            x0, y0, x1, y1 = places.zone_rect(zone)
            taken |= {(a, b) for a in range(x0, x1) for b in range(y0, y1)}
        grid = great.coarse_grid((world.get("great") or {}).get(pid, {}).get("shape") or
                                 next((z.get("shape") for z in world["zones"] if z.get("great") == pid), None), box)
        free = {(c, r) for r, row in enumerate(grid) for c, ch in enumerate(row) if ch == "#"
                and not {(left + c * great.COARSE + dx, top + r * great.COARSE + dy)
                         for dx in range(great.COARSE) for dy in range(great.COARSE)} & taken}
        for zone in world["zones"]:
            if zone.get("in_great") != pid or indoors(zone):
                continue
            fx, fy, fw, fh = self.floor_of(zone)
            mine = {(a, b) for a in range(fx, fx + fw) for b in range(fy, fy + fh)}
            free -= {((a - left) // great.COARSE, (b - top) // great.COARSE) for a, b in mine}
            if not mine & taken:
                continue
            cw, ch = max(1, fw // great.COARSE), max(1, fh // great.COARSE)
            spot = self._free_cells(free, cw, ch) or self._free_cells(free, 2, 2)
            if spot is None:
                continue
            zone.update(x=left + spot[0] * great.COARSE, y=top + spot[1] * great.COARSE - 1,
                        w=spot[2] * great.COARSE, h=spot[3] * great.COARSE)
            free -= {(spot[0] + dx, spot[1] + dy) for dx in range(spot[2]) for dy in range(spot[3])}

    def _build_pieces(self, zone_id: str, asked: List[Dict[str, Any]], at: str, cause: str = "",
                      reuse_only: bool = False) -> int:
        """EACH GREAT PIECE A PLACE ASKED FOR, BUILT (agent/playpieces.py): designed in a call of its own
        (play_world_piece) - its kit's parts - sketched and looked at once (play_world_piece_look), then laid as one
        thing on its ground, the things there let go. Its calls tagged with why (`cause`, DESIGN_CAUSES: the room's
        design it was asked in, a station's or a city's building new or grown). How many were."""
        task_piece, task_look = self.cause_task(pieces.TASK_PIECE, cause), self.cause_task(pieces.TASK_PIECE_LOOK, cause)
        with self._lock:
            world = self.world()
        zone = next((z for z in world["zones"] if z["id"] == zone_id), None)
        if zone is None:
            return 0
        index = {c["id"]: c for cards in (world.get("work_trees") or {}).values() for c in cards}
        region = next((r for r in world.get("regions") or [] if r["id"] == zone.get("region")), {})
        made = 0
        for one in asked:
            card = index.get(str(one.get("card") or ""))
            stage = next((s for s in ((world.get("great") or {}).get(str(zone.get("great"))) or {}).get("stages") or []
                          if s.get("n") == one.get("stage")), None)
            ask = {"what": one["what"], "w": one["w"], "h": one["h"],
                   "place": {"kind": zone["kind"], "name": zone.get("name", ""), "land": region.get("biome", ""),
                             "palette": region.get("palette", ""), "idea": zone.get("room_idea", "")},
                   "work": ({"title": card["title"], "status": card["status"]} if card else
                            {"title": stage["title"], "done": stage["done"], "of": stage["of"]} if stage else {})}
            # FROM THE LIBRARY (the user, 2026-11-20: "画过的大型控件也添加描述，作为一个之后可以复用的东西"; "都应该可以build
            # on top of, 以一个为基础进行修改这样"): one made before used again as it was - at its own size, where that fits
            # the ground asked - or built on: its picture or parts given to the design, only what is to change changed.
            library = getattr(self, "_library", None) or self._made_library()
            kept = (library.get("pieces") or {}).get(str(one.get("use") or one.get("base") or ""))
            if kept and one.get("use") and int(kept.get("w") or 0) <= one["w"] and int(kept.get("h") or 0) <= one["h"]:
                spec = dict(kept.get("spec") or {})
                if spec:
                    one = {**one, "w": int(kept["w"]), "h": int(kept["h"]), "kit": kept.get("kit") or one["kit"]}
                    self._lay_piece(zone_id, one, spec, None, at, used=str(one["use"]))
                    made += 1
                    continue
            if reuse_only:
                # NO NEW LARGE DESIGN BUT A MILESTONE'S (the user, 2026-11-24: "只有在用户取得significant achievenment ...
                # 才会画"): a station or a city's building is one made before, used again as it was where it fits - or
                # none (its ground plain, its sign); never drawn anew.
                continue
            if kept and not one.get("base"):              # asked to use one at another size: built on it at this one
                one = {**one, "base": str(one.get("use")), "change": "the same piece, at this ground's size"}
            ask_base = ({"build_on": {"name": one["base"], "what": kept.get("description", ""), "kit": kept.get("kit"),
                                      **({"picture": (kept.get("spec") or {}).get("svg")} if (kept.get("spec") or {}).get("svg")
                                         else {"parts": kept.get("spec")})},
                         "change": one.get("change", "")} if kept and one.get("base") else {})
            # DRAWN FIRST, THEN BUILT AFTER ITS PICTURE (the user, 2026-11-19: "大件是不是应该先根据模型描述，画一个图片，然后
            # 跟着图片搭"): its picture (SVG), looked at as it is drawn, kept - else, that failing, its kit's parts as before.
            spec = None
            svg_system = pieces.piece_svg_system(one["w"], one["h"]) + (pieces.BUILD_ON_NOTE if ask_base else "")
            ask.update(ask_base)
            # BUILT AFTER ONE OF THEIR PICTURES (the user, 2026-11-19: "也可以用像素风拼出某个图片（交给大item design之类)"):
            # the picture shown to its designer, its piece drawn after it.
            theirs = ((getattr(self, "_room_offer", None) or {}).get(zone_id) or {}).get(str(one.get("picture") or ""))
            photo = pieces.photo_block(theirs.get("path")) if theirs else None
            if photo is not None:
                ask["after_their_picture"] = theirs.get("what") or "a picture of their work"
                svg_system += ("\nTHEIR PICTURE IS GIVEN (\"after_their_picture\"): draw this piece AFTER IT - its shapes, "
                               "its colours, its composition rebuilt in your own pixel-style drawing, a monument of it.")
            # ITS CANVAS TOLD WITH IT, NOT IN THE INSTRUCTIONS (piece_svg_system, 2026-11-24): the same instructions for
            # every piece and its look, read from the cache; the look's own instructions in its message.
            svg_ask = {**ask, "canvas": pieces.canvas_of(one["w"], one["h"])}
            try:
                said = self._call(svg_system, task_piece,
                                  [{"type": "text", "text": json.dumps(svg_ask, ensure_ascii=False)},
                                   {"type": "image", "source": {"type": "base64", **photo}}]
                                  if photo is not None else json.dumps(svg_ask, ensure_ascii=False), 16000,
                                  pieces.PIECE_WORDS)
                drawn = pieces.read_svg(said, one["w"], one["h"])
                picture = pieces.render_svg(drawn["svg"], one["w"], one["h"]) if drawn else None
                if picture is not None:
                    again = self._call(svg_system, task_look, [
                        {"type": "text", "text": json.dumps({"now_look_at_it": pieces.PIECE_SVG_LOOK_SYSTEM,
                                                             "your_picture": drawn["svg"], **svg_ask}, ensure_ascii=False)},
                        {"type": "image", "source": {"type": "base64", **picture}},
                        *([{"type": "text", "text": "Their picture it is drawn after - how near is yours to it?"},
                           {"type": "image", "source": {"type": "base64", **photo}}] if photo is not None else [])],
                        16000, pieces.PIECE_WORDS)
                    drawn = pieces.read_svg(again, one["w"], one["h"]) or drawn
                spec = drawn
            except Exception:
                log.info("a great piece could not be drawn", exc_info=True)
            system = pieces.piece_system(one["kit"]) + (pieces.BUILD_ON_NOTE if ask_base else "")
            try:
                if spec is not None:
                    raise StopIteration                  # drawn: no kit
                if photo is not None:
                    system += ("\nTHEIR PICTURE IS GIVEN (\"after_their_picture\"): build this piece AFTER IT - its "
                               "shapes and colours, in the kit's parts.")
                said = self._call(system, task_piece,
                                  [{"type": "text", "text": json.dumps(ask, ensure_ascii=False)},
                                   {"type": "image", "source": {"type": "base64", **photo}}]
                                  if photo is not None else json.dumps(ask, ensure_ascii=False), 4000, pieces.PIECE_WORDS)
                spec = pieces.read_piece(said, one["kit"], one["w"], one["h"])
                picture = pieces.draw_piece(one["kit"], spec, one["w"], one["h"]) if spec else None
                if picture is not None:
                    again = self._call(system, task_look, [
                        {"type": "text", "text": json.dumps({"now_look_at_it": pieces.PIECE_LOOK_SYSTEM,
                                                             "your_design": said, **ask}, ensure_ascii=False)},
                        {"type": "image", "source": {"type": "base64", **picture}},
                        *([{"type": "text", "text": "Their picture it is built after - how near is yours to it?"},
                           {"type": "image", "source": {"type": "base64", **photo}}] if photo is not None else [])],
                        4000, pieces.PIECE_WORDS)
                    better = pieces.read_piece(again, one["kit"], one["w"], one["h"])
                    if better:
                        spec = better
            except StopIteration:
                pass
            except Exception:
                log.info("a great piece could not be designed", exc_info=True)
                continue
            if not spec:
                continue
            self._keep_piece(one, spec, at)
            self._lay_piece(zone_id, one, spec, photo, at)
            made += 1
        return made

    def _reuse_only(self) -> Dict[str, bool]:
        """NO NEW LARGE DESIGN BUT A MILESTONE'S (the user, 2026-11-24): a station's or a city's building only one made
        before, used again (_build_pieces `reuse_only`) - in the keepsake way."""
        return {"reuse_only": True} if self.KEEPSAKE_WAY else {}

    def _keep_piece(self, one: Dict[str, Any], spec: Dict[str, Any], at: str) -> None:
        """A GREAT PIECE KEPT IN THE LIBRARY (made.json "pieces"; the user, 2026-11-20: "画过的大型控件也添加描述，作为一个
        之后可以复用的东西"): its name, kit, size, what it is and its design - offered to every design after, to be used
        again or built on; what it was built on kept with it."""
        library = getattr(self, "_library", None) or self._made_library()
        shelf = library.setdefault("pieces", {})
        name = made_lib.name_of(spec.get("name") or one.get("what")) or f"piece_{len(shelf) + 1}"
        while name in shelf and shelf[name].get("spec") != spec:
            name = f"{name[:36]}_{len(shelf) + 1}"
        shelf[name] = {"kit": one.get("kit"), "w": one["w"], "h": one["h"], "spec": spec, "made": at,
                       "description": " ".join(str(one.get("what") or spec.get("why") or "").split())[:300],
                       **({"based_on": str(one["base"])} if one.get("base") else {}),
                       **({"station": str(one["station"])} if one.get("station") else {}),
                       **({"civic": str(one["civic"])} if one.get("civic") else {})}
        try:
            made_lib.keep_library(self.folder, library)
        except OSError:
            log.info("a great piece could not be kept in the library", exc_info=True)
        self._library = library

    def _lay_piece(self, zone_id: str, one: Dict[str, Any], spec: Dict[str, Any], photo: Any, at: str,
                   used: str = "") -> None:
        """A great piece laid on its ground as one thing, the things there let go."""
        with self._lock:
            fresh = self.world()
            tiles = {(one["x"] + dx, one["y"] + dy) for dx in range(one["w"]) for dy in range(one["h"])}
            fresh["items"] = [i for i in fresh["items"] if not (i.get("zone") == zone_id and not i.get("on")
                                                                and not i.get("hang") and self._tiles_of(i) & tiles
                                                                and not self._kept_in_room(i))]
            item = {"id": new_item_id(fresh), "zone": zone_id, "kind": "piece", "kit": one["kit"],
                    "x": one["x"], "y": one["y"], "w": one["w"], "h": one["h"], "spec": spec,
                    "name": spec.get("name") or "", "why": spec.get("why") or "", "what": one["what"], "from": "",
                    "made": at, "picture": "", "designed": True,
                    # ridden round its track, or ON ITS BOATS round its water (2026-11-20: "天鹅游船"); climbed; looked at
                    "interact": ("ride" if spec.get("track") or spec.get("boats") else "climb" if one["kit"] == "stack"
                                 else "look") if spec.get("svg") else
                    ("ride" if spec.get("boats") else pieces.INTERACT.get(one["kit"], "look")),
                    **({"stage": one["stage"]} if one.get("stage") else {}),
                    **({"used": used} if used else {}), **({"based_on": str(one["base"])} if one.get("base") else {}),
                    **({"picture_of": str(one["picture"])} if photo is not None else {})}   # not offered again
            self._mark_card(item, self._card_named(str(one.get("card") or "")) if one.get("card") else None)
            fresh["items"].append(item)
            self.save(fresh)

    #: Tries at designing a piece left without a design before its tiles are let go.
    PIECE_TRIES_MOST = 3

    def _finish_pieces(self, at: str) -> int:
        """EVERY GREAT PIECE DRAWN (the user, 2026-11-19: "你的大件要保证能画出来呀" - a lab's design had laid a "piece"
        tile by tile, with a name and no size or design, and the page could not draw it): each piece without its own
        design, its tiles in one place under one name taken together, is designed and built as a piece is
        (_build_pieces) on the ground they cover - the thing it was meant to be. Tried PIECE_TRIES_MOST times, then
        let go. How many were built."""
        if self.KEEPSAKE_WAY:
            return 0                                     # no new large design but a milestone's (2026-11-24): left as it is
        with self._lock:
            world = self.world()
        groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        for one in world.get("items") or []:
            if one.get("kind") == "piece" and not one.get("spec"):
                groups.setdefault((str(one.get("zone")), str(one.get("name") or "")), []).append(one)
        built = 0
        for (zone_id, name), ones in groups.items():
            xs = [int(o["x"]) for o in ones] + [int(o["x"]) + max(1, int(o.get("w") or 1)) - 1 for o in ones]
            ys = [int(o["y"]) for o in ones] + [int(o["y"]) + max(1, int(o.get("h") or 1)) - 1 for o in ones]
            first = ones[0]
            ask = {"kit": first.get("kit") if first.get("kit") in pieces.KITS else "composite",
                   "what": " ".join(x for x in (name, str(first.get("why") or ""), str(first.get("what") or "")) if x)[:600],
                   "x": min(xs), "y": min(ys), "w": max(xs) - min(xs) + 1, "h": max(ys) - min(ys) + 1,
                   **({"card": str(first["card"])} if first.get("card") else {}),
                   **({"stage": first["stage"]} if isinstance(first.get("stage"), int) else {})}
            made = 0
            try:
                made = self._build_pieces(zone_id, [ask], at)
            except Exception:
                log.info("a great piece could not be finished", exc_info=True)
            built += made
            if made:
                continue
            with self._lock:                             # not this time: tried again, at most PIECE_TRIES_MOST times
                fresh = self.world()
                ids = {o["id"] for o in ones}
                left = [o for o in fresh["items"] if o.get("id") in ids]
                tries = 1 + max([int(o.get("piece_tries") or 0) for o in left] or [0])
                if tries >= self.PIECE_TRIES_MOST:
                    fresh["items"] = [o for o in fresh["items"] if o.get("id") not in ids]
                else:
                    for o in left:
                        o["piece_tries"] = tries
                self.save(fresh)
        return built

    # -- every thing a keepsake (agent/playkeepsakes.py; the user, 2026-11-24) ------------------------------------------
    def _keepsakes(self, at: str) -> int:
        """THE KEEPSAKES OF THESE DAYS (the user, 2026-11-24: "场景里的每个Item，都是有纪念意义的。每个item都先做一个画，然后设计
        一个对应的像素风object"): those kept before laid again where a world drawn again has reached their days (no call);
        then the moments of these days found in the record (playkeepsakes.moments_between, world_moments) - each a
        state heartbeat task or the work done for one, told with ITS TASK'S DESCRIPTION AND ITS FILES' NAMES
        (_keepsake_tasks; the user, 2026-11-24: "用state heartbeat的task description作为design基础，然后允许他搜相关文件") -
        one call choosing those worth a keepsake (play_world_keepsake_conceive), held to the caps (within_caps), and each made -
        painted, made from its painting, looked at once, kept and laid (_make_keepsake). How many were laid."""
        if not self.KEEPSAKE_WAY:
            return 0
        since, until = getattr(self, "_drawing", None) or ("", at)
        library = keepsakes.load_library(self.folder)
        with self._lock:
            world = self.world()
        # EACH ONE OF A KIND, NEVER USED AGAIN (the user, 2026-11-25: "keepsake每个都是独一无二的，不要re-use了"): only this
        # world's keepsakes count - those made for it, and those it holds - never one of a world drawn before: a world
        # drawn again makes its own, for the same moments too. The library keeps them all, each with its world.
        mine = keepsakes.of_world(library, world)
        laid = self._keepsakes_again(mine, until, at)
        # HALF-MADE ONES FINISHED FIRST (the user, 2026-12-06: "已经花的钱不白扔"), from their object on; those still
        # half-made after are not offered again.
        given_up: List[str] = []
        laid += self._keepsakes_half_made(mine, library, at, given_up)
        mine = keepsakes.of_world(library, world)
        # one given up now offered again at the next growth, not at once
        pending = {str(state["moment"]["id"]) for state in keepsakes.half_made(self.folder)} | set(given_up)
        record: List[Dict[str, Any]] = []
        if callable(self.moments):
            try:
                record = list(self.moments(since, until) or [])
            except Exception:
                log.debug("the moments of these days could not be read for the world", exc_info=True)
        record += keepsakes.world_moments(world, getattr(self, "_lived_tasks", None) or [], since, until)
        kept_moments = {str((one.get("moment") or {}).get("id")) for one in mine["keepsakes"].values()} | pending
        days = keepsakes.day_counts(mine)
        offered: Dict[str, Dict[str, Any]] = {}
        for one in record:
            if not isinstance(one, dict) or not one.get("id") or not one.get("when") or one["id"] in kept_moments:
                continue
            if one.get("source") not in keepsakes.MOMENT_SOURCES:
                continue                                 # a task, or the work done for one (2026-11-24) - nothing else
            if days.get(str(one["when"])[:10], 0) >= keepsakes.DAY_MOST:
                continue                                 # that day of their life holds its keepsakes already
            offered.setdefault(str(one["id"]), dict(one))
        told = sorted(offered.values(), key=lambda m: str(m["when"]), reverse=True)[:keepsakes.MOMENTS_TOLD]
        offered = {str(m["id"]): m for m in told}
        zones = self._keepsake_places(world, told)
        if not offered or not zones:
            return laid
        tasks_told = self._keepsake_tasks(told)
        project_of = {str(t): p for p in world.get("projects") or [] for t in p.get("tasks") or []}
        ask = {"these_days": f"{since[:10]} to {until[:10]}",
               # THE DESIGN BASIS (the user, 2026-11-24: "用state heartbeat的task description作为design基础，然后允许他搜相关
               # 文件"): each task of these moments once, with its description and its files' names.
               **({"tasks": tasks_told} if tasks_told else {}),
               "moments": [{k: m[k] for k in ("id", "when", "what", "project", "task") if m.get(k)}
                           | ({"project": project_of[m["task"]].get("name", "")}
                              if not m.get("project") and m.get("task") in project_of else {}) for m in told],
               "places": [{"id": z["id"], "kind": z["kind"], "name": z.get("name", ""), "indoors": indoors(z),
                           **({"project": project_of[str(z.get("task") or z.get("part_of"))].get("name", "")}
                              if str(z.get("task") or z.get("part_of") or "") in project_of else {}),
                           "keepsakes": sum(1 for i in world["items"] if i.get("keepsake") and i["zone"] == z["id"])}
                          for z in zones],
               **({"kept_before": [{"name": one.get("name", ""), "moment": (one.get("moment") or {}).get("what", "")[:120]}
                                   for one in list(mine["keepsakes"].values())[-30:]]} if mine["keepsakes"] else {})}
        try:
            found = self._call(keepsakes.conceive_system(), keepsakes.TASK_KEEPSAKE_CONCEIVE,
                               json.dumps(ask, ensure_ascii=False), 5000, '"association" and "evidence"')
            self._limit_met = None
        except Exception as exc:
            log.info("the keepsakes of these days could not be conceived", exc_info=True)
            self._met_limit(exc)
            return laid
        asked = keepsakes.read_conceived(found, offered, {z["id"]: z for z in zones}, indoors)
        # THE BAR, FROM THEIR OWN RECENT RECORD (the user, 2026-12-06): every candidate's score kept, then the bar set.
        keepsakes.keep_scores(library, keepsakes.scores_of(found, offered), until)
        try:
            keepsakes.keep_library(self.folder, library)
        except OSError:
            log.info("the keepsakes' scores could not be kept", exc_info=True)
        bar, how = keepsakes.bar_of(library, until)
        chosen = keepsakes.within_caps(asked, world, mine, bar=bar)
        if self._debugger_built():
            log.info("keepsakes: the bar %.1f (%s) - %d of %d candidates made", bar, how, len(chosen), len(asked))
        for one in chosen:
            try:
                if self._make_keepsake(one, library, at):
                    laid += 1
            except Exception as exc:
                log.info("a keepsake could not be made", exc_info=True)
                self._met_limit(exc)
                if self.held():
                    break                                # its calls wait for tokens: the rest the next time
        return laid

    def _keepsake_tasks(self, told: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """THE TASKS OF THESE MOMENTS, AS THE DESIGN BASIS (the user, 2026-11-24: "能不能让play画图用state heartbeat的task
        description作为design基础，然后允许他搜相关文件"): each moment given its task's description where it has none yet
        (`described(task_ids)`, playkeepsakes.task_descriptions - a story's step, a deliverable) and ITS TASK'S RELATED
        FILES (_keepsake_files, FILE_TASKS_MOST tasks at most, newest first) - both kept on the moment for the painting
        after (never in the library). Each task once, as the conceiving call is told it: its description and its files'
        names (FILES_CONCEIVE at most)."""
        wanted = [str(m["task"]) for m in told if m.get("task") and not m.get("described")]
        found: Dict[str, Dict[str, Any]] = {}
        if wanted and callable(self.described):
            try:
                found = dict(self.described(list(dict.fromkeys(wanted))) or {})
            except Exception:
                log.debug("the tasks' descriptions could not be read for the keepsakes", exc_info=True)
        for m in told:
            got = found.get(str(m.get("task") or ""))
            if got and not m.get("described") and got.get("described"):
                m["described"] = dict(got["described"])
                m["directories"] = list(got.get("directories") or [])
        out: List[Dict[str, Any]] = []
        files_of: Dict[str, List[Dict[str, str]]] = {}
        for m in told:
            task = str(m.get("task") or "")
            if not task or not m.get("described"):
                continue
            if task not in files_of:
                files_of[task] = (self._keepsake_files(task, m["described"], m.get("directories") or [])
                                  if len(files_of) < keepsakes.FILE_TASKS_MOST else [])
                out.append({"task": task, **m["described"],
                            **({"files": [f["file"] for f in files_of[task][:keepsakes.FILES_CONCEIVE]]}
                               if files_of[task] else {})})
            if files_of[task]:
                m["files"] = [dict(f) for f in files_of[task]]
        return out

    def _keepsake_files(self, task: str, described: Dict[str, Any], directories: List[str]) -> List[Dict[str, str]]:
        """A KEEPSAKE'S TASK'S RELATED FILES (the user, 2026-11-24: "然后允许他搜相关文件"), FOUND BY CODE - never a tool
        given to the model: by name, by the words of its title and of what it is, in the folders its project's tasks
        name and the folders it was seen in (`files(words, task, directories)`: files_by_name - never a privacy folder's
        or file, one named like a secret, one only in the cloud, a folder a walk leaves alone, the application's own or
        what was deleted from the learning). Each {"file": its path within its folder, "path"} - the path never told.
        FILES_PAINT at most; [] when there is no way to look."""
        words = " ".join(str(described.get(k) or "") for k in ("title", "what_it_is"))
        if not callable(self.files) or not words.strip():
            return []
        try:
            found = list(self.files(words, task, list(directories or [])) or [])
        except Exception:
            log.debug("a keepsake's task's files could not be searched", exc_info=True)
            return []
        out: List[Dict[str, str]] = []
        for one in found:
            path = Path(str(one.get("path") or ""))
            if not path.name:
                continue
            try:
                within = path.relative_to(Path(str(one.get("folder") or ""))).as_posix() if one.get("folder") else path.name
            except ValueError:
                within = path.name
            if within in {f["file"] for f in out}:
                continue
            out.append({"file": within[:200], "path": str(path)})
            if len(out) >= keepsakes.FILES_PAINT:
                break
        return out

    def _keepsake_first_lines(self, files: List[Dict[str, str]]) -> List[Dict[str, str]]:
        """The first lines of a few of a keepsake's task's files (first_lines: text files only, nothing private, no
        secret) - for the painting call only: FIRST_LINES_FILES at most, each {"file", "lines"}."""
        out: List[Dict[str, str]] = []
        for one in files or []:
            if len(out) >= keepsakes.FIRST_LINES_FILES:
                break
            lines = first_lines(one.get("path") or "", self.config, keepsakes.FIRST_LINES_MOST)
            if lines:
                out.append({"file": str(one.get("file") or ""), "lines": lines})
        return out

    @staticmethod
    def _muse_told(one: Dict[str, Any]) -> Dict[str, Any]:
        """A project's muses as a keepsake's design is told them: the poem's lines, the music's feel, the painting's
        title, maker and colours, what the three ask."""
        poem, music, painting = one.get("poem") or {}, one.get("music") or {}, one.get("painting") or {}
        tune = music.get("tune") or {}
        return {**({"poem": {"title": poem.get("title", ""), "lines": list(poem.get("lines") or [])[:8]}} if poem else {}),
                **({"music": {"title": music.get("title", ""), "by": music.get("by", ""),
                              "feel": {k: tune[k] for k in ("tempo", "instrument", "style", "mode") if tune.get(k)}}}
                   if music else {}),
                **({"painting": {"title": painting.get("title", ""), "by": painting.get("by", ""),
                                 "colours": list(one.get("colours") or [])[:6]}} if painting else {}),
                **({"design": one["design"]} if one.get("design") else {})}

    @staticmethod
    def _period_told(mood: Dict[str, Any]) -> Dict[str, Any]:
        """A stretch's feeling as a keepsake of a stage of life is designed from: its days, its scene and look, its
        feeling, its music's feel."""
        tune = mood.get("music") or {}
        return {"since": mood.get("since", ""), "until": mood.get("until", ""), "scene": mood.get("scene", ""),
                "look": mood.get("look", ""), "feeling": str(mood.get("feeling") or mood.get("mood") or "")[:300],
                **({"music": {k: tune[k] for k in ("tempo", "instrument", "style", "mode") if tune.get(k)}}
                   if isinstance(tune, dict) and tune else {})}

    def _keepsake_places(self, world: Dict[str, Any], moments: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """The places a keepsake may be laid in now: any room or open place of a land that is open (only the house while
        the world outside is not made), not a line's station or a city's building, below its room's and its land's caps
        - those of the moments' tasks first, then the newest. PLACES_TOLD at most."""
        closed = bool(world.get("regions") and world["regions"][0].get("closed"))
        in_room: Dict[str, int] = {}
        in_land: Dict[str, int] = {}
        land_of = {z["id"]: z.get("region") for z in world["zones"]}
        for item in world["items"]:
            if item.get("keepsake"):
                in_room[item["zone"]] = in_room.get(item["zone"], 0) + 1
                in_land[land_of.get(item["zone"])] = in_land.get(land_of.get(item["zone"]), 0) + 1
        tasks = {str(m.get("task") or "") for m in moments} - {""}
        out = []
        for n, zone in enumerate(world["zones"]):
            if zone["kind"] in CODE_KINDS or (closed and n > 0):
                continue
            # (No cap a room or a land any more - the user, 2026-11-24: "其它的限制都没有"; only a place with room.)
            if len(self._floor_tiles(zone)) < 4:
                continue
            out.append(zone)
        order = {z["id"]: n for n, z in enumerate(world["zones"])}
        out.sort(key=lambda z: (str(z.get("task") or z.get("part_of") or "") not in tasks, -order[z["id"]]))
        return out[:keepsakes.PLACES_TOLD]

    def _keepsake_spot(self, world: Dict[str, Any], zone: Dict[str, Any], w: int, h: int) -> Optional[Tuple[int, int]]:
        """WHERE A KEEPSAKE OF w x h STANDS IN `zone`, BY THE PLACING RULES: on its floor (never a wall, nothing under
        it), the door's way, its inner doorways and the floor's last row (the way along) kept clear; REACHED - free
        floor beside it walked to from the way in - and NOTHING CUT OFF that was walked to before. The back of the room
        first, near its middle. None when it does not fit."""
        floor = self._floor_tiles(zone)
        if not floor:
            return None
        floor -= self._great_parts_tiles(world, zone)
        if not floor:
            return None
        items = [one for one in world["items"] if one["zone"] == zone["id"]]
        covered = set()
        rings = set()                                    # what other keepsakes are seen over (`_shown_tiles`)
        for one in items:
            spec = ITEM_KINDS.get(one.get("kind") or "") or {}
            if not spec.get("wall") and not spec.get("under") and not one.get("on") and not one.get("hang"):
                covered |= self._tiles_of(one)
            if self._is_keepsake(one):
                rings |= self._shown_tiles(one)
        bottom = max(y for _x, y in floor)
        clear = set(places.inner_doorways(zone)) | {(x, bottom) for x, _y in floor}
        if self._has_door(zone):
            clear |= {(int(zone["door"]) + d, y) for d in range(DOOR_W) for y in (bottom - 1, bottom)}
        free = floor - covered - rings - clear - places.inner_walls(zone) - places.pool_water(zone)
        before = self._walked_from_door(zone, floor, items)
        xs = [x for x, _y in floor]
        middle = (min(xs) + max(xs)) / 2
        looked = 0
        for x, y in sorted(free, key=lambda t: (t[1], abs(t[0] + w / 2 - middle))):
            tiles = {(x + dx, y + dy) for dx in range(w) for dy in range(h)}
            if not tiles <= free:
                continue
            # NOT OVER ANOTHER (the user, 2026-11-26: "不要overlap"): its ring over nothing standing.
            if self._shown_tiles({"kind": "keepsake", "x": x, "y": y, "w": w, "h": h}) & covered:
                continue
            looked += 1
            if looked > self.KEEPSAKE_SPOTS_LOOKED:
                return None
            walked = self._walked_from_door(zone, floor, items + [{"kind": "keepsake", "x": x, "y": y, "w": w, "h": h}])
            if not any((tx + dx, ty + dy) in walked for tx, ty in tiles for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))):
                continue                                 # walked up to, from the way in
            if (before - tiles) - walked:
                continue                                 # no way cut off
            return x, y
        return None

    #: How many spots that fit are walked through at most before a keepsake is let go there (a great ground is large).
    KEEPSAKE_SPOTS_LOOKED = 60

    def _make_keepsake(self, one: Dict[str, Any], library: Dict[str, Any], at: str) -> bool:
        """ONE KEEPSAKE MADE, SMALL OR LARGE ALIKE (the user, 2026-11-24: "你设计的时候，是先基于内容做联想，然后基于这些联想
        搜索至少2张图，以这个为基础做设计。（注意，现在所有的物品设计，不管大件小件都只找画）"): its place found first (nothing
        drawn for a place with no room); its associations made from its moment (read_conceived); THE PAINTINGS FOUND for
        them on the web (play_world_keepsake_find) - PAINTINGS_LEAST at least, else none made now and its moment tried
        again at a later growth - and read as pictures where they can be; DESIGNED FROM THEM AND PAINTED
        (play_world_keepsake_paint: its name, its card's one paragraph, its painting) - cleaned, rendered and kept beside
        the world; THEN MADE FROM THE PAINTING (play_world_keepsake_pixels) - a small one in pixels, a large one a great
        piece's picture - the painting and the paintings it came from shown to it, their words besides; THEN LOOKED AT
        ONCE (play_world_keepsake_look) and put right; kept in the library and laid (_finish_keepsake - an object that
        could not be read kept half-made, finished at a later growth from its object on). Whether it was."""
        if not self._room_for_keepsake(one):
            return False
        w, h, large = int(one["w"]), int(one["h"]), one["size"] == "large"
        told_moment = one["moment"]
        moment_ = keepsakes.kept_moment(told_moment)     # kept as before: its description and files never in the library
        told = {k: moment_[k] for k in ("when", "what", "project") if moment_.get(k)}
        cause = one["size"] if one["size"] in self.KEEPSAKE_CAUSES else ""
        # 1. THE PAINTINGS ITS ASSOCIATIONS CALL UP, FOUND ON THE WEB - artworks only, real ones, with their addresses.
        guards: List[Any] = []
        found = self._call(keepsakes.find_system(), self.cause_task(keepsakes.TASK_KEEPSAKE_FIND, cause),
                           json.dumps({"moment": told, "associations": one["associations"]}, ensure_ascii=False), 3000,
                           '"shows" - every title, name and address kept exactly as it is', web=True,
                           theirs=json.dumps(told, ensure_ascii=False), guards=guards)
        paintings = keepsakes.read_found(found, one["associations"])
        if not paintings:
            log.info("a keepsake's paintings were not found (%d at least): tried again later", keepsakes.PAINTINGS_LEAST)
            return False
        seen_paintings = self._painting_pictures(paintings, guards[0] if guards else None)
        # 2. DESIGNED FROM THEM, AND PAINTED.
        base = {"moment": told, "associations": one["associations"],
                "size": f"{w} x {h} tiles" + (" - a great piece, outdoors" if large else ""),
                "paintings": [{k: p[k] for k in ("title", "artist", "year", "shows", "association") if p.get(k)}
                              for p in paintings]}
        shown_them = [block for n, picture in enumerate(seen_paintings) if picture
                      for block in ({"type": "text", "text": f"Painting {n + 1}: {paintings[n]['title']} - {paintings[n]['artist']}"},
                                    {"type": "image", "source": {"type": "base64", **picture}})]
        # ITS TASK'S DESCRIPTION AND ITS RELATED FILES, THE DESIGN BASIS (the user, 2026-11-24: "用state heartbeat的task
        # description作为design基础，然后允许他搜相关文件"): told to the painting call alone - never to the web's search -
        # the files by their names within their folders, the first lines of a few (nothing private, no secret).
        files = list(told_moment.get("files") or [])
        basis = {**({"task": dict(told_moment["described"])} if isinstance(told_moment.get("described"), dict) else {}),
                 **({"files": [f["file"] for f in files[:keepsakes.FILES_PAINT]]} if files else {})}
        lines = self._keepsake_first_lines(files)
        if lines:
            basis["first_lines"] = lines
        painted = self._call(keepsakes.paint_system(), self.cause_task(keepsakes.TASK_KEEPSAKE_PAINT, cause),
                             [{"type": "text", "text": json.dumps({**base, **basis}, ensure_ascii=False)}, *shown_them],
                             14000, '"name", "what", "idea", "why" and "title"')
        svg, design = keepsakes.read_painting(painted), keepsakes.read_design(painted)
        if not svg or not design:
            log.info("a keepsake's design and painting could not be read: none made")
            return False
        title = " ".join(str((painted or {}).get("title") or "").split())[:80]
        state = {"moment": moment_, "base": base, "shown_them": shown_them, "design": design, "svg": svg, "title": title,
                 "one": {k: one[k] for k in ("associations", "size", "w", "h", "zone", "weight", "evidence") if k in one},
                 "paintings": [{k: p[k] for k in ("title", "artist", "year", "url") if p.get(k)} for p in paintings],
                 "world": str(self.world().get("born") or ""), "tries": 0, "kept": at}
        return self._finish_keepsake(state, library, at)

    def _keepsakes_half_made(self, mine: Dict[str, Any], library: Dict[str, Any], at: str,
                             given_up: Optional[List[str]] = None) -> int:
        """THE HALF-MADE KEEPSAKES FINISHED (the user, 2026-12-06: "已经花的钱不白扔"): each kept for this world, its moment not
        kept since, from its object on (_finish_keepsake) - no new search, no new painting; one of a world drawn before,
        or whose moment has its keepsake, dropped; one whose place is gone or has no room waits. The moments given up
        now (HALF_MADE_TRIES) added to `given_up`. How many were laid."""
        laid = 0
        born = str(self.world().get("born") or "")
        kept = {str((one.get("moment") or {}).get("id")) for one in mine["keepsakes"].values()}
        for state in keepsakes.half_made(self.folder):
            moment_id = str(state["moment"]["id"])
            if state.get("world") != born or moment_id in kept or not isinstance(state.get("one"), dict):
                keepsakes.drop_half_made(self.folder, moment_id)
                continue
            try:
                if self._finish_keepsake(state, library, at):
                    laid += 1
                elif given_up is not None and not keepsakes.half_made_of(self.folder, moment_id) \
                        and moment_id not in {str((one.get("moment") or {}).get("id"))
                                              for one in library.get("keepsakes", {}).values()}:
                    given_up.append(moment_id)
            except Exception as exc:
                log.info("a half-made keepsake could not be finished", exc_info=True)
                self._met_limit(exc)
                if self.held():
                    break                                # its calls wait for tokens: the rest the next time
        return laid

    def _room_for_keepsake(self, one: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """ITS PLACE, WITH ROOM FOR IT - nothing drawn for a place with no room: the zone it is asked for (a large one never
        indoors), made larger first when full (the user, 2026-11-26) - else None."""
        with self._lock:
            world = self.world()
        zone = next((z for z in world["zones"] if z["id"] == one.get("zone")), None)
        w, h, large = int(one["w"]), int(one["h"]), one.get("size") == "large"
        if zone is None or (large and indoors(zone)):
            return None
        if self._keepsake_spot(world, zone, w, h) is None:
            # FULL: LARGER FIRST (the user, 2026-11-26) - where it stands, or moved to more room - then made.
            with self._lock:
                world = self.world()
                zone = next((z for z in world["zones"] if z["id"] == one.get("zone")), None)
                if zone is None or not self._enlarge(world, zone, "room for a keepsake", _now()) \
                        or self._keepsake_spot(world, zone, w, h) is None:
                    return None
                self.save(world)
        return zone

    def _finish_keepsake(self, state: Dict[str, Any], library: Dict[str, Any], at: str) -> bool:
        """A KEEPSAKE FINISHED FROM ITS PAINTING (`state`, as _make_keepsake made it, or as kept half-made): made from the
        painting (play_world_keepsake_pixels), looked at once (play_world_keepsake_look), kept and laid. An object that
        cannot be read is KEPT HALF-MADE (the user, 2026-12-06: "已经花的钱不白扔") - the next growth goes on from here,
        HALF_MADE_TRIES in all - and, in a Debugger build, why is logged (playkeepsakes.object_failure, no word of it).
        Whether it was laid."""
        one, moment_ = state["one"], state["moment"]
        zone = self._room_for_keepsake(one)
        if zone is None:
            return False
        w, h, large = int(one["w"]), int(one["h"]), one["size"] == "large"
        cause = one["size"] if one["size"] in self.KEEPSAKE_CAUSES else ""
        base, design, svg, title = state["base"], state["design"], state["svg"], state["title"]
        shown_them = list(state.get("shown_them") or [])
        picture = keepsakes.render_painting(svg)
        seen = [{"type": "image", "source": {"type": "base64", **picture}}] if picture else []
        # 3. THEN THE OBJECT, FROM ITS PAINTING - small or large alike: shown it, and the paintings it came from, where the
        # model sees pictures; their words always.
        made_ask = {**base, "keepsake": {k: design[k] for k in ("name", "what", "idea") if design.get(k)},
                    "your_painting": {"title": title, "svg": svg[:keepsakes.SVG_TOLD]}}
        # ITS SIZE TOLD WITH IT, THE INSTRUCTIONS THE SAME FOR EVERY ONE AND ITS LOOK (2026-11-24: keepsakes.OBJECT_WORDS).
        if large:
            system = keepsakes.piece_system()
            made_ask["canvas"] = pieces.canvas_of(w, h)
            read = lambda said: pieces.read_svg(said, w, h)                              # noqa: E731
            drawn = lambda spec: pieces.render_svg(spec["svg"], w, h)                    # noqa: E731
            most = 16000
        else:
            system = keepsakes.pixels_system()
            made_ask["object_size"] = keepsakes.object_size(w, h)
            read = lambda said: keepsakes.read_pixels(said, w, h)                         # noqa: E731
            drawn = lambda spec: keepsakes.pixels_picture(spec, w, h)                    # noqa: E731
            most = 9000
        try:
            said = self._call(system, self.cause_task(keepsakes.TASK_KEEPSAKE_PIXELS, cause),
                              [{"type": "text", "text": json.dumps(made_ask, ensure_ascii=False)}, *seen, *shown_them],
                              most, keepsakes.OBJECT_WORDS)
        except Exception:
            keepsakes.keep_half_made(self.folder, state)     # not asked (tokens held, a failure): its search and painting kept
            raise
        spec = read(said)
        if not spec:
            tries = int(state.get("tries") or 0) + 1
            if self._debugger_built():
                text, cut = getattr(self, "_last_answer", ("", False))
                log.info("why a keepsake's object could not be read - %s",
                         keepsakes.object_failure(text, cut, said, w, h, large))
            if tries >= keepsakes.HALF_MADE_TRIES:
                keepsakes.drop_half_made(self.folder, str(moment_["id"]))
                log.info("a keepsake's object could not be read %d times: given up, its moment offered again", tries)
            else:
                keepsakes.keep_half_made(self.folder, {**state, "tries": tries})
                log.info("a keepsake's object could not be read: kept half-made, finished at a later growth")
            return False
        # 4. ONE LOOK, AND PUT RIGHT.
        shown = drawn(spec)
        try:
            again = self._call(system, self.cause_task(keepsakes.TASK_KEEPSAKE_LOOK, cause), [
                {"type": "text", "text": json.dumps({"now_look_at_it": keepsakes.LOOK_SYSTEM, "your_design": said,
                                                     **made_ask}, ensure_ascii=False)},
                *([{"type": "image", "source": {"type": "base64", **shown}}] if shown else []),
                *([{"type": "text", "text": "The painting it was made from:"}, *seen] if seen else [])],
                most, keepsakes.OBJECT_WORDS)
        except Exception:
            keepsakes.keep_half_made(self.folder, state)
            raise
        kid = keepsakes.new_id(library)
        painting = keepsakes.keep_picture(self.folder, f"keepsake-{kid}", picture)
        better = read(again)
        if better:
            spec, said = better, again
        # 5. KEPT, AND LAID - with the paintings it came from (their titles, artists and addresses).
        entry = {"id": kid, "moment": moment_, "name": design["name"], "what": design["what"], "idea": design["idea"],
                 **({"moment_line": design["moment_line"]} if design.get("moment_line") else {}),
                 "associations": one["associations"],
                 "paintings": list(state.get("paintings") or []),
                 "weight": one.get("weight") or "ordinary", **({"evidence": one["evidence"]} if one.get("evidence") else {}),
                 "why": design.get("why") or str((said or {}).get("why") or "")[:400],
                 "size": one["size"], "w": w, "h": h, "zone": zone["id"], "zone_kind": zone["kind"],
                 "painting": painting, "painting_title": title, "painting_svg": svg,
                 **({"spec": spec} if large else {"pixels": spec}),
                 **({"looked": " ".join(str(again.get("looked")).split())[:300]}
                    if better and isinstance(again, dict) and again.get("looked") else {}),
                 "made": at, "world": str(self.world().get("born") or "")}
        library.setdefault("keepsakes", {})[kid] = entry
        try:
            keepsakes.keep_library(self.folder, library)
        except OSError:
            log.info("a keepsake could not be kept in its library", exc_info=True)
        keepsakes.drop_half_made(self.folder, str(moment_["id"]))
        return self._lay_keepsake(entry, at) is not None

    @staticmethod
    def _debugger_built() -> bool:
        """Whether this build carries the Debugger - its diagnostic lines only there."""
        try:
            from ..build_flags import debugger_available
            return bool(debugger_available())
        except Exception:
            return False

    def _painting_pictures(self, paintings: List[Dict[str, str]], guard: Any) -> List[Optional[Dict[str, str]]]:
        """THE PAINTINGS FOUND, AS PICTURES TO LOOK AT (the user, 2026-11-24): each read from its image or its page
        (playfind.from_url - only an address its search saw, never a private one), made small for the model
        (playpieces.photo_block); None for one that could not be read - its words are told all the same. PAINTINGS_SEEN
        at most; nothing kept."""
        import tempfile
        allowed = (lambda address: guard.check_address(address) is None) if guard is not None else None   # noqa: E731
        out: List[Optional[Dict[str, str]]] = []
        with tempfile.TemporaryDirectory() as folder:
            for n, one in enumerate(paintings):
                block = None
                if n < keepsakes.PAINTINGS_SEEN:
                    where = Path(folder) / f"painting-{n}.png"
                    try:
                        if playfind.from_url(one.get("image") or one["url"], where, self.config, allowed=allowed) \
                                or (one.get("image") and playfind.from_url(one["url"], where, self.config, allowed=allowed)):
                            block = pieces.photo_block(where)
                    except Exception:
                        log.debug("a painting found could not be read", exc_info=True)
                out.append(block)
        return out

    def _lay_keepsake(self, entry: Dict[str, Any], at: str, zone_id: str = "") -> Optional[Dict[str, Any]]:
        """A KEEPSAKE LAID IN THE WORLD - REFUSED WITHOUT ITS MOMENT (the user, 2026-11-24: "要求每个object都严格和user的某个
        阶段/行为/deliverable/纪念意义的场景对应"): a moment of the record, with its source id, its day and what happened -
        else nothing is laid. A small one a thing of its own size, in pixels; a large one a great piece of its picture.
        Its card's words with it (playkeepsakes.card_words), its painting by its picture's id. The item, or None."""
        moment_ = entry.get("moment") if isinstance(entry.get("moment"), dict) else {}
        if not (moment_.get("id") and moment_.get("source_id") and moment_.get("source") in keepsakes.SOURCES
                and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(moment_.get("when") or "")) and moment_.get("what")):
            log.info("a keepsake with no moment of their record refused")
            return None
        large = entry.get("size") == "large"
        if not (entry.get("spec") if large else entry.get("pixels")):
            return None
        if large and entry.get("weight") != "milestone":
            # A LARGE DESIGN ONLY FOR A SIGNIFICANT ACHIEVEMENT (the user, 2026-11-24): never for a place's size.
            log.info("a large keepsake for no milestone refused")
            return None
        w, h = int(entry.get("w") or 1), int(entry.get("h") or 1)
        with self._lock:
            world = self.world()
            zone = next((z for z in world["zones"] if z["id"] == (zone_id or entry.get("zone"))), None)
            if zone is None or (large and indoors(zone)):
                return None
            spot = self._keepsake_spot(world, zone, w, h)
            if spot is None:
                return None
            item = {"id": new_item_id(world), "zone": zone["id"], "x": spot[0], "y": spot[1], "w": w, "h": h,
                    "name": str(entry.get("name") or "")[:60], "why": str(entry.get("why") or "")[:500], "from": "",
                    "made": at, "picture": "", "keepsake": str(entry["id"]), "moment": dict(moment_),
                    "days": [moment_["when"], moment_["when"]], "size": "large" if large else "small",
                    "weight": str(entry.get("weight") or "ordinary"),
                    **({"paintings": list(entry["paintings"])} if entry.get("paintings") else {}),
                    **({"task": str(moment_["task"])[:40]} if moment_.get("task") else {}),
                    **({"painting": str(entry["painting"])} if entry.get("painting") else {}),
                    **({"painting_title": str(entry["painting_title"])} if entry.get("painting_title") else {}),
                    **keepsakes.card_words(entry)}
            if large:
                spec = entry["spec"]
                item.update(kind="piece", kit="composite", spec=spec, what=str(entry.get("what") or "")[:300],
                            designed=True, interact="ride" if spec.get("track") or spec.get("boats") else "look")
            else:
                item.update(kind="keepsake", pixels=entry["pixels"])
            if not item.get("painting") and entry.get("painting_svg"):
                item["painting_svg"] = str(entry["painting_svg"])     # its painting drawn by the page, no picture kept
            world["items"].append(item)
            self.save(world)
            return item

    def _keepsakes_again(self, library: Dict[str, Any], until: str, at: str) -> int:
        """KEPT, NEVER REDRAWN (the user, 2026-11-24): every keepsake of the library the world does not hold - a world
        drawn again - laid again once the world has reached its day, in its own place if that is there, else a place of
        its task's (outdoors for a large one), within its room's and its land's caps; no call made. How many were."""
        with self._lock:
            world = self.world()
        there = {str(one.get("keepsake")) for one in world["items"] if one.get("keepsake")}
        laid = 0
        for kid, entry in (library.get("keepsakes") or {}).items():
            when = str((entry.get("moment") or {}).get("when") or "")
            if kid in there or not when or when > str(until)[:10]:
                continue
            with self._lock:
                world = self.world()
            task = str((entry.get("moment") or {}).get("task") or "")
            large = entry.get("size") == "large"
            same = next((z for z in world["zones"] if z["id"] == entry.get("zone") and z["kind"] == entry.get("zone_kind")), None)
            choices = ([same] if same else []) + [z for z in world["zones"] if task and str(z.get("task") or z.get("part_of") or "") == task
                                                   and z is not same]
            for zone in choices:
                if large and indoors(zone):
                    continue
                if not keepsakes.within_caps([{"zone": zone["id"], "moment": {"when": "-"}}], world, {"keepsakes": {}}):
                    continue                             # its room or its land full
                if self._lay_keepsake(entry, at, zone_id=zone["id"]) is not None:
                    laid += 1
                    break
        return laid

    def cards_now(self, world: Dict[str, Any]) -> bool:
        """THE WORK AS IT IS NOW, FOR THE PAGE (a side agent, 2026-11-19: what the widgets and great pieces showed was the
        world's copy of the cards, brought up to date only when the world grew - a card done today ripened tomorrow):
        each card of a tree built from a project's picture given its status in that picture now, and in what the work
        stage handed over since (playtrees, by code - nothing asked of a model; the 2026-11-22 redesign, section 11),
        each thing's card status with it, each great ground's stages again from them - into the world given, which is
        sent, not kept: the world's own trees are built again only as it grows (_trees_of). A tree that came from
        elsewhere before its picture is left as it is. Whether any changed."""
        trees = world.get("work_trees") or {}
        stamped = [t for t in trees if t in (world.get("work_trees_from") or {})]
        if not stamped or not callable(self.project_work):
            return False
        try:
            sources = dict(self.project_work(stamped) or {})
        except Exception:
            log.debug("the projects' pictures could not be read for the page", exc_info=True)
            return False
        changed = False
        for task in stamped:
            source = sources.get(task)
            if not isinstance(source, dict):
                continue
            now = {c["id"]: c for c in playtrees.picture_tree(task, source.get("picture") or {},
                                                              source.get("deliverables") or [])}
            for card in trees[task]:
                fresh = now.get(card.get("id"))
                if fresh is None:
                    continue
                for key in ("status", "result"):
                    if key in fresh and card.get(key) != fresh[key]:
                        card[key] = fresh[key]
                        changed = True
        index = {c["id"]: c for cards in trees.values() for c in cards}
        for one in world.get("items") or []:              # a card's thing: its status as it is
            card = index.get(one.get("card")) if one.get("card") else None
            if card is not None and one.get("card_status") != card.get("status"):
                one["card_status"] = card.get("status")
                changed = True
        for pid in list((world.get("great") or {})):
            changed = self._great_progress(world, pid) or changed
        return changed

    def _panel_cards_now(self, world: Dict[str, Any]) -> bool:
        """NO LONGER CALLED (2026-11-22, the redesign's section 11 - cards_now reads the project pictures): each card's
        status, time and tries read again from the Work panel (read only, nothing asked of a model), each great ground's
        stages again from them - into the world given, which is sent, not kept. Whether any changed."""
        trees = world.get("work_trees") or {}
        if not trees or not callable(self.cards):
            return False
        panel = dict(self.cards(list(trees)) or {})
        changed = False
        for task, cards in trees.items():
            now = {c["id"]: c for c in panel.get(task) or []}
            for card in cards:
                fresh = now.get(card["id"])
                if fresh is None:
                    continue
                for key in ("status", "minutes", "tries", "reworks", "result"):
                    if key in fresh and card.get(key) != fresh[key]:
                        card[key] = fresh[key]
                        changed = True
        index = {c["id"]: c for cards in trees.values() for c in cards}
        for one in world.get("items") or []:              # a card's thing: its status as it is
            card = index.get(one.get("card")) if one.get("card") else None
            if card is not None and one.get("card_status") != card.get("status"):
                one["card_status"] = card.get("status")
                changed = True
        for pid in list((world.get("great") or {})):
            changed = self._great_progress(world, pid) or changed
        return changed

    # -- WHAT ROOMS ARE MADE OF, AND WHAT THE AGENT MAKES FOR THEM (agent/playmade.py) -------------------------------
    def _made_library(self) -> Dict[str, Any]:
        """The library of things and floors made before (made.json beside the world), each made thing a kind - AT ITS
        MADE SIZE, as the page draws it and stands it in the way (play.js: play.made.items' size over all), a kind of
        the catalogue made again too (2026-11-21: a made gasLamp one tile here, two there - the floor thought free
        where the walker could not pass)."""
        library = made_lib.load_library(self.folder)
        for name, one in (library.get("items") or {}).items():
            if isinstance(one.get("size"), list) and len(one["size"]) == 2:
                ITEM_KINDS[name] = {**(ITEM_KINDS.get(name) or {}), "size": tuple(one["size"]), "made": True}
        return library

    def _made_kinds_known(self) -> None:
        """The made things' kinds and sizes known before a room is walked (_ways_open) - read again only when made.json
        has changed."""
        try:
            stamp = (self.folder / "made.json").stat().st_mtime_ns
        except OSError:
            return
        if getattr(self, "_made_stamp", None) != stamp:
            self._made_library()
            self._made_stamp = stamp

    def made(self) -> Dict[str, Any]:
        """The library, for the page."""
        return made_lib.load_library(self.folder)

    def _make_asked(self, said: Any, zone: Dict[str, Any], land_look: str) -> int:
        """WHAT A ROOM'S DESIGN ASKED TO BE MADE, MADE (play_world_make, one call for all of it): drawn, kept to what is
        safe, kept in the library for every room after, each thing a kind at once - so the design's use of it stands.
        How many were."""
        library = getattr(self, "_library", None) or self._made_library()
        floors = set(made_lib.materials().get("floors") or {}) | set(library.get("floors") or {}) | \
            set(made_lib.materials().get("walls") or {}) | set(library.get("walls") or {})
        asked = made_lib.read_asked(said, library, lambda name: name in ITEM_KINDS or name in floors)
        if not asked:
            return 0
        try:
            bases = made_lib.bases_of(asked, library)
            drawn = self._call(made_lib.MAKE_SYSTEM, made_lib.TASK_MAKE, json.dumps(
                {"make": asked, "land_look": land_look, "room": {"kind": zone["kind"], "name": zone.get("name", ""),
                                                                  "idea": zone.get("room_idea", "")},
                 **({"bases": bases} if bases else {})},
                ensure_ascii=False), 16000, '"description"')
        except Exception:
            log.info("what a room asked for could not be made", exc_info=True)
            return 0
        found = made_lib.read_made(drawn, asked, _now())
        if not found:
            return 0
        for name, one in found.items():
            if one["kind"] == "thing":
                library.setdefault("items", {})[name] = {k: one[k] for k in ("description", "size", "svg", "made", "based_on")
                                                         if k in one}
                ITEM_KINDS[name] = {"size": tuple(one["size"]), "made": True}
            elif one["kind"] == "wall":                  # a wall's face, laid over its set (play.js playWallTile)
                library.setdefault("walls", {})[name] = {k: one[k] for k in ("description", "svg", "made", "set", "based_on")
                                                         if k in one}
            else:
                library.setdefault("floors", {})[name] = {k: one[k] for k in ("description", "svg", "made", "based_on")
                                                          if k in one}
        made_lib.keep_library(self.folder, library)
        self._library = library
        return len(found)

    def _surfaces(self, zone: Dict[str, Any], said: Any) -> None:
        """A room's floor and walls as its design chose them - of the materials there are, or made."""
        if not isinstance(said, dict):
            return
        library = getattr(self, "_library", None) or {}
        floors = set(made_lib.materials().get("floors") or {}) | set(library.get("floors") or {})
        # Their own keys: "floor" is the room's grid (2026-11-19 - a material named "floor" was lost under it, every time).
        floor = made_lib.name_of(said.get("floor_material"))
        walls = made_lib.name_of(said.get("wall_material") or said.get("walls"))
        if floor in floors:
            zone["floor_material"] = floor
        if walls in (set(made_lib.materials().get("walls") or {}) | set(library.get("walls") or {})) and indoors(zone):
            zone["wall_material"] = walls

    @staticmethod
    def _great_progress(world: Dict[str, Any], pid: str) -> bool:
        """A GREAT GROUND'S STAGES AS FAR AS THEY ARE (the user: "progress (第一阶段成果，第二阶段成果)"): each stage's share of
        its cards done, its status and its result, from the cards as they are now - nothing asked. Whether any changed."""
        kept = (world.get("great") or {}).get(pid)
        if not kept or not kept.get("stage_groups"):
            return False
        cards = [c for t in kept.get("tasks") or [] for c in (world.get("work_trees") or {}).get(t) or []]
        # A CARD GONE FROM ITS TREE (_keep_gone) still counted for its stage, as it last was (2026-11-22: nothing changes
        # under what is placed when the trees come from the pictures).
        cards += [c for t in kept.get("tasks") or [] for c in (world.get("work_trees_before") or {}).get(t) or []]
        now = muse.stages_of(cards, kept["stage_groups"])
        if now == kept.get("stages"):
            return False
        kept["stages"] = now
        return True

    @staticmethod
    def _free_cells(free: set, w: int, h: int) -> Optional[Tuple[int, int, int, int]]:
        for c, r in sorted(free, key=lambda one: (one[1], one[0])):
            if all((c + dx, r + dy) in free for dx in range(w) for dy in range(h)):
                return c, r, w, h
        return None

    def _great_brief(self, world: Dict[str, Any], zone: Dict[str, Any]) -> Dict[str, Any]:
        """What the design of a great ground's open ground is given of its plan: its idea, the survey and the places it
        draws from, its parts where they lie, its stages with how far each is and what it made, its featured steps."""
        kept = (world.get("great") or {}).get(str(zone.get("great"))) or {}
        index = {c["id"]: c for cards in (world.get("work_trees") or {}).values() for c in cards}
        left, top = zone["x"], zone["y"] + 1
        parts = []
        for z in world["zones"]:
            if z.get("in_great") == zone["great"]:
                x0, y0, x1, y1 = places.zone_rect(z)
                parts.append({"name": z.get("name", ""), "kind": z["kind"], "under_a_roof": indoors(z),
                              "where": [x0 - left, y0 - top, x1 - x0, y1 - y0]})
        return {"idea": kept.get("idea", ""), "mode": kept.get("mode", ""), "surroundings": kept.get("survey", ""),
                "references": [{k: r[k] for k in ("name", "traits") if r.get(k)} for r in kept.get("references") or []],
                "ways": kept.get("ways", ""), "parts": parts,
                "stages": [{k: s[k] for k in ("n", "title", "done", "of", "status", "result") if k in s}
                           for s in kept.get("stages") or []],
                "featured": [{"card": f["card"], "title": (index.get(f["card"]) or {}).get("title", ""),
                              "why": f.get("why", ""), "by": f.get("by", "")} for f in kept.get("featured") or []]}

    # -- THE WORLD THEN (the user, 2026-11-19: "每个task ... 也可以加上在你做这个project的时候，世界上发生了什么大事的content";
    # "不一定是报亭，也可以是作为element放在房间里") ------------------------------------------------------------------------
    def _world_events(self, at: str) -> int:
        """EACH MONTH'S GREAT EVENTS, ASKED ONCE (play_world_events, searching the web): the months the world's places
        were lived in, not yet known - this month's asked again once it is over; a month that came back empty asked
        again, twice at most. Only the months are sent, nothing of the user. Kept in world["world_events"]. How many
        months were found. NOT ASKED IN THE KEEPSAKE WAY (2026-11-24): what it was for - the news shown as a thing - is
        no moment of theirs."""
        if self.KEEPSAKE_WAY:
            return 0
        with self._lock:
            world = self.world()
        known = world.get("world_events") or {}
        now = at[:7]
        months = set()
        for zone in world["zones"]:
            days = sorted(str(d)[:10] for d in zone.get("days") or [] if str(d)[:4].isdigit())
            if days and (zone.get("task") or zone.get("tasks")):
                months.update(muse.months_between(days[0], days[-1]))
        wanted = [m for m in sorted(months, reverse=True) if m <= now and (
            m not in known or (not known[m].get("whole") and known[m].get("asked", "")[:7] < now)
            or (not known[m].get("events") and int(known[m].get("tries") or 0) < 2))]
        found = 0
        for n in range(0, min(len(wanted), muse.WORLD_MONTHS_A_CALL * muse.WORLD_EVENT_CALLS_MOST), muse.WORLD_MONTHS_A_CALL):
            batch = wanted[n:n + muse.WORLD_MONTHS_A_CALL]
            try:
                said = self._call(muse.WORLD_EVENTS_SYSTEM.format(most=muse.WORLD_EVENTS_A_MONTH,
                                                                  outlets=", ".join(muse.MAINSTREAM_NEWS[:20])),
                                  muse.TASK_WORLD_EVENTS,
                                  json.dumps({"months": batch}), 4000, '"headline" and "what"', web=True)
            except Exception:
                log.info("the world's events of %s could not be found", ", ".join(batch), exc_info=True)
                continue
            read = muse.read_world_events(said, batch)
            with self._lock:
                fresh = self.world()
                book = fresh.setdefault("world_events", {})
                for month in batch:
                    was = book.get(month) or {}
                    book[month] = {"events": read.get(month) or was.get("events") or [], "asked": at,
                                   "whole": month < now, "tries": int(was.get("tries") or 0) + 1}
                    found += 1 if read.get(month) else 0
                self.save(fresh)
        return found

    @staticmethod
    def _news_of(world: Dict[str, Any], zone: Dict[str, Any]) -> List[Dict[str, str]]:
        """What happened in the world while this place's work was done: from its first day to its last."""
        days = sorted(str(d)[:10] for d in zone.get("days") or [] if str(d)[:4].isdigit())
        if not days or not (zone.get("task") or zone.get("tasks")):
            return []
        return muse.news_between(world.get("world_events") or {}, days[0], days[-1], NEWS_A_PLACE)

    @staticmethod
    def _carry_news(item: Dict[str, Any], news: List[Dict[str, str]]) -> None:
        """A thing showing the world then: its headlines, each by its date and where it was reported."""
        item["news"] = [{k: e[k] for k in ("date", "headline", "url") if e.get(k)} for e in news]
        text = " · ".join(f"{e['date'][5:]} {e['headline']}" for e in news)
        if item.get("news_text") != text:
            item["news_text"] = text
            words = item.get("words")
            if isinstance(words, dict):                      # its headlines changed: put into the language again
                for said in words.values():
                    if isinstance(said, dict):
                        said.pop("news_text", None)

    def _place_news(self, world: Dict[str, Any], at: str) -> int:
        """EVERY TASK'S PLACE SHOWS THE WORLD THEN: the thing its design chose for it brought up to date; a place
        whose design chose none (or was designed before) given one - a notice of the day's news. How many changed.
        Not in the keepsake way (2026-11-24): the news is no moment of theirs."""
        changed = 0
        if self.KEEPSAKE_WAY:
            return 0
        for zone in world["zones"]:
            news = self._news_of(world, zone)
            if not news:
                continue
            mine = [one for one in world["items"] if one["zone"] == zone["id"] and one.get("news")]
            if mine:
                for one in mine:
                    before = one.get("news_text")
                    self._carry_news(one, news)
                    changed += 1 if one.get("news_text") != before else 0
                continue
            made = self._add_item(world, zone, {"kind": NEWS_KIND, "name": "The world then", "from": "the news",
                                                "why": "What the world was talking about while this work was done."}, at)
            if made is not None:
                self._carry_news(made, news)
                changed += 1
        return changed

    def _cover_cards(self, world: Dict[str, Any], at: str) -> int:
        """EVERY CARD SHOWN (the code's guarantee, whatever the designs did): each card of a task's tree that no thing
        stands for given one in the task's places - a thing of its kind of work (CARD_THINGS) - and every thing's card
        status as the card's is now. How many were given one."""
        trees = dict(world.get("work_trees") or {})
        cards = {c["id"]: c for tree in trees.values() for c in tree}
        changed = 0
        for one in world["items"]:                      # their status as it is now
            card = cards.get(one.get("card") or "")
            if card is not None and (one.get("card_status"), one.get("card_title")) != (card["status"], card["title"]):
                self._mark_card(one, card)
                changed += 1
        shown = {one.get("card") for one in world["items"] if one.get("card")}
        laid = 0
        if self.KEEPSAKE_WAY:                           # no stand-in for a card now: the keepsakes keep the work (2026-11-24)
            return changed
        for task, tree in trees.items():
            places = self._task_zones(world, task)
            if not places:
                continue
            for n, card in enumerate(c for c in tree if c["id"] not in shown):
                kind = muse.CARD_THINGS.get(card.get("type") or "", "crate" if card["status"] == "set_aside" else "desk")
                if kind not in ITEM_KINDS:
                    kind = "desk"
                home = next((z for z in places if z.get("card") == card["id"]), None) or places[n % len(places)]
                item = self._add_item(world, home, {"kind": kind, "name": card["title"][:60],
                                                    "why": card.get("statement", "")[:300], "from": "its work"}, at)
                if item is None:
                    for other in places:                 # full: another of its places
                        item = self._add_item(world, other, {"kind": kind, "name": card["title"][:60],
                                                             "why": card.get("statement", "")[:300], "from": "its work"}, at)
                        if item is not None:
                            break
                if item is not None:
                    self._mark_card(item, card)
                    item["stand_in"] = True               # till its room's next design takes it (_design_rooms)
                    shown.add(card["id"])
                    laid += 1
        return laid + changed

    def _design_transport(self, at: str) -> bool:
        """THE WAYS BETWEEN THE LANDS, A LAYER OF THEIR OWN (playmuse.TRANSPORT_SYSTEM; the user, 2026-11-19), designed
        after the lands and their places - again only when the lands or how they are tied changed. Kept in
        world["transport"]; the page lays its lines and gates from it. True when designed now."""
        with self._lock:
            world = self.world()
        lands = [r for r in world.get("regions") or [] if not r.get("closed") and not r.get("apart")]
        ties = list(world.get("commutes") or [])
        local = self._local_lines(world, lands)
        if len(lands) < 2:
            # ONE LAND, ITS OWN LINES ALL THE SAME (the user, 2026-11-20: "还有第3个条件是地图大小太大就会要加上交通工具"):
            # nothing between lands to design, but a land grown large is ridden across (_local_lines).
            if (world.get("transport") or {}).get("local") != local:
                with self._lock:
                    fresh = self.world()
                    fresh.setdefault("transport", {})["local"] = local
                    self.save(fresh)
                return bool(local)
            return False
        signature = json.dumps([[r["id"], r.get("scene") or r.get("biome")] for r in lands]
                               + [[t["from"], t["to"], round(float(t.get("tie") or 0), 1)] for t in ties] + ["v2"])
        if (world.get("transport") or {}).get("for") == signature:
            if (world.get("transport") or {}).get("local") != local:
                with self._lock:                         # a project's far places: their local lines as they are now
                    fresh = self.world()
                    fresh.setdefault("transport", {})["local"] = local
                    self.save(fresh)
            return False
        shown = [{"id": r["id"], "name": r.get("name", ""), "scene": r.get("scene") or "", "biome": r.get("biome", ""),
                  "edges": r.get("edges") or [], "layout": r.get("layout", ""),
                  "places": [z.get("name", "") for z in world["zones"] if z.get("region") == r["id"] and not z.get("plot")][:8]}
                 for r in lands]
        try:
            said = self._call(muse.transport_system(), muse.TASK_TRANSPORT,
                              json.dumps({"lands": shown, "ties": [{k: t.get(k) for k in ("from", "to", "tie", "days")}
                                                                    for t in ties],
                                          "ways_now": muse.ways_now(world.get("transport"))}, ensure_ascii=False),
                              3000, '"name" and "why"')
        except Exception:
            log.info("the world's ways could not be designed", exc_info=True)
            said = {}
        said = self._only_new_ways(said, world.get("transport"))
        ways = muse.read_transport(said, lands, ties, world.get("transport"))   # added to, nothing there dropped
        with self._lock:
            fresh = self.world()
            fresh["transport"] = {**ways, "local": local, "for": signature, "made": at}
            self.save(fresh)
        try:
            self._stations(at)
        except Exception:
            log.info("the lines' stations could not be built", exc_info=True)
        return True

    @staticmethod
    def _only_new_ways(said: Any, now: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """WHAT IS THERE STAYS AS IT IS (the user, 2026-11-22: "我觉得可以" - roads, joins and nights designed only for
        the new land and its joins): of the ways' design, the lines, roads and joins it adds - none of the ways there
        taken away ("drop"), no road or join between two lands already joined said again. Logged when it tried."""
        said = dict(said) if isinstance(said, dict) else {}
        now = now if isinstance(now, dict) else {}
        pair = lambda one: frozenset((str(one.get("from") or ""), str(one.get("to") or "")))   # noqa: E731
        dropped = said.pop("drop", None)
        if dropped:
            log.info("the ways' design asked to take ways away, passed over: %s", dropped)
        for key in ("roads", "joins"):
            there = {pair(one) for one in now.get(key) or [] if isinstance(one, dict)}
            asked = [one for one in said.get(key) or [] if isinstance(one, dict)]
            kept = [one for one in asked if pair(one) not in there]
            if len(kept) < len(asked):
                log.info("the ways' design said again %d %s already there, passed over", len(asked) - len(kept), key)
            said[key] = kept
        return said

    #: A way between two maps not designed after this many tries is let be (the maps' airport still goes there).
    CROSSING_TRIES_MOST = 3

    def _design_crossings(self, at: str) -> int:
        """THE WAY FROM ONE MAP TO THE NEXT (muse.CROSSING_SYSTEM; the user, 2026-11-20: "要有一个transition设计stage, 让模型
        设计一个美观的，酷炫的，意想不到的到其它地图的入口（在另一个地图也有对应的入口）"): each map after the first, once,
        joined to the map it is most tied to (else the one before it) by a pair of entrances - designed in one call,
        each end then drawn and looked at as a great piece is (_crossing_end). Kept in world["crossings"] only when
        both ends are drawn; tried CROSSING_TRIES_MOST times. How many were made now."""
        with self._lock:
            world = self.world()
        lands = [r for r in world.get("regions") or [] if not r.get("closed") and not r.get("apart")]
        areas = list(dict.fromkeys(regions.area_of(r) for r in lands))
        if len(areas) < 2:
            return 0
        made = 0
        for area in areas[1:]:
            with self._lock:
                world = self.world()
            if any(one.get("to") == area for one in world.get("crossings") or []):
                continue
            if int((world.get("crossing_tries") or {}).get(area) or 0) >= self.CROSSING_TRIES_MOST:
                continue
            partner = self._crossing_partner(world, area, areas)
            lands_a = [r for r in lands if regions.area_of(r) == partner]
            lands_b = [r for r in lands if regions.area_of(r) == area]
            shown = lambda r: {"id": r["id"], "name": r.get("name", ""), "scene": r.get("scene") or "",  # noqa: E731
                               "biome": r.get("biome", ""), "palette": r.get("palette", ""),
                               "places": [z.get("name", "") for z in world["zones"]
                                          if z.get("region") == r["id"] and not z.get("plot")][:8]}
            ids_a, ids_b = {r["id"] for r in lands_a}, {r["id"] for r in lands_b}
            ties = [{k: t.get(k) for k in ("from", "to", "tie")} for t in world.get("commutes") or []
                    if {t.get("from"), t.get("to")} & ids_a and {t.get("from"), t.get("to")} & ids_b]
            plan = None
            try:
                said = self._call(muse.crossing_system(), muse.TASK_CROSSING,
                                  json.dumps({"map_a": {"lands": [shown(r) for r in lands_a]},
                                              "map_b": {"lands": [shown(r) for r in lands_b]}, "ties": ties},
                                             ensure_ascii=False), 3000, '"name", "why", "what" and "going"')
                plan = muse.read_crossing(said, lands_a, lands_b)
            except Exception:
                log.info("the way between two maps could not be designed", exc_info=True)
            ends: List[Dict[str, Any]] = []
            by_id = {r["id"]: r for r in lands}
            for end in (plan or {}).get("ends") or []:
                spec = self._crossing_end(end, by_id.get(end["land"]) or {})
                if not spec:
                    break
                ends.append({"area": partner if end["map"] == "a" else area, "region": end["land"], "name": end["name"],
                             "what": end["what"], "going": end["going"], "w": end["w"], "h": end["h"], "spec": spec})
            with self._lock:
                fresh = self.world()
                if plan and len(ends) == 2:
                    kept = fresh.setdefault("crossings", [])
                    kept.append({"id": f"x{len(kept) + 1}", "from": partner, "to": area, "name": plan["name"],
                                 "why": plan["why"], "made": at, "ends": ends})
                    (fresh.get("crossing_tries") or {}).pop(area, None)
                    made += 1
                else:
                    tries = fresh.setdefault("crossing_tries", {})
                    tries[area] = int(tries.get(area) or 0) + 1
                self.save(fresh)
        return made

    @staticmethod
    def _crossing_partner(world: Dict[str, Any], area: str, areas: List[str]) -> str:
        """The map a new one is joined to: the one its lands share the most days with (world["commutes"]), else the
        one before it."""
        where = {r["id"]: regions.area_of(r) for r in world.get("regions") or []}
        score: Dict[str, float] = {}
        for tie in world.get("commutes") or []:
            a, b = where.get(str(tie.get("from"))), where.get(str(tie.get("to")))
            for mine, other in ((a, b), (b, a)):
                if mine == area and other and other != area:
                    score[other] = score.get(other, 0.0) + float(tie.get("tie") or 0)
        if score:
            return max(score, key=lambda one: (score[one], -areas.index(one) if one in areas else 0))
        return areas[max(0, areas.index(area) - 1)]

    def _crossing_end(self, end: Dict[str, Any], region: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """ONE END OF THE WAY, DRAWN AS A GREAT PIECE IS (pieces.piece_svg_system, then looked at once): its picture kept
        to what is safe (pieces.read_svg) - None when it could not be drawn."""
        w, h = int(end["w"]), int(end["h"])
        ask = {"what": f"{end['name']}: {end['what']} It is an entrance to another map of the world; going through it: "
                       f"{end['going']}",
               "w": w, "h": h, "canvas": pieces.canvas_of(w, h),
               "place": {"kind": "crossing", "name": end["name"], "land": region.get("biome", ""),
                         "palette": region.get("palette", ""), "idea": end["what"]}, "work": {}}
        system = pieces.piece_svg_system()
        try:
            said = self._call(system, pieces.TASK_PIECE, json.dumps(ask, ensure_ascii=False), 16000, pieces.PIECE_WORDS)
            drawn = pieces.read_svg(said, w, h)
            picture = pieces.render_svg(drawn["svg"], w, h) if drawn else None
            if picture is not None:
                again = self._call(system, pieces.TASK_PIECE_LOOK, [
                    {"type": "text", "text": json.dumps({"now_look_at_it": pieces.PIECE_SVG_LOOK_SYSTEM,
                                                         "your_picture": drawn["svg"], **ask}, ensure_ascii=False)},
                    {"type": "image", "source": {"type": "base64", **picture}}], 16000, pieces.PIECE_WORDS)
                drawn = pieces.read_svg(again, w, h) or drawn
            return drawn
        except Exception:
            log.info("an end of the way between two maps could not be drawn", exc_info=True)
            return None

    def _aesthetics(self, at: str) -> bool:
        """THE WORLD'S LOOKS AS A WHOLE (muse.AESTHETICS_SYSTEM; the user, 2026-11-20): after its ways, one call - where
        two lands meet and how wide, each road's edge and what stands beside it, each land's night - asked again only
        for what is new: a new land's night, edge and joins, a new kind of road (2026-11-22). Kept: joins with the ways
        (world["transport"]["joins"]), roads' edges in world["road_looks"], each land's night on it ("lights", "night"),
        the lands and roads designed ("looks_lands", "looks_roads"). Whether designed now."""
        with self._lock:
            world = self.world()
        lands = [r for r in world.get("regions") or [] if not r.get("closed")]
        if not lands:
            return False
        transport = world.get("transport") or {}
        materials = sorted({str((r.get("road") or {}).get("material") or "") for r in lands} - {""}
                           | {str(one.get("material")) for one in transport.get("roads") or [] if one.get("material")}
                           | {"dirt", "paving"})
        signature = json.dumps([[r["id"], r.get("scene") or r.get("biome")] for r in lands] + materials + ["v3"])
        # ONLY WHAT IS NEW (the user, 2026-11-22: "我觉得可以" - each new land had all the joins, the roads' looks and the
        # nights designed again): the lands whose looks were designed before ("looks_lands"; a world from before, the
        # lands its last design was for) and the roads' kinds with a look keep them as they are; asked only for the new
        # lands - their nights, their edges and their joins to those beside them - and the new kinds of road.
        done, roads_done = set(world.get("looks_lands") or []), set(world.get("looks_roads") or [])
        if "looks_lands" not in world and world.get("looks_for"):
            try:
                before = json.loads(world["looks_for"])
                done = {str(one[0]) for one in before if isinstance(one, list) and one}
                roads_done = {str(one) for one in before if isinstance(one, str) and not re.fullmatch(r"v\d+", one)}
            except (ValueError, TypeError, IndexError):
                done = set()
        roads_done |= set(world.get("road_looks") or {})
        new = [r for r in lands if str(r["id"]) not in done]
        new_materials = [m for m in materials if m not in roads_done]
        if not new and not new_materials:
            if "looks_lands" not in world and world.get("looks_for"):   # a world from before: what its looks were for
                with self._lock:
                    fresh = self.world()
                    fresh["looks_lands"], fresh["looks_roads"] = sorted(done), sorted(roads_done)
                    self.save(fresh)
            return False
        new_ids = {str(r["id"]) for r in new}
        joined = {frozenset((str(j.get("from")), str(j.get("to")))) for j in transport.get("joins") or []}
        pairs = [{"from": a["id"], "to": b["id"]} for n, a in enumerate(lands) for b in lands[n + 1:]
                 if (str(a["id"]) in new_ids or str(b["id"]) in new_ids)
                 and frozenset((str(a["id"]), str(b["id"]))) not in joined][:30]
        shown = {"lands": [{"id": r["id"], "scene": r.get("scene") or "", "biome": r.get("biome", ""),
                            "look": str(r.get("look") or "")[:300], "edges": r.get("edges") or [],
                            "rims_to_choose": list(muse.RIMS_OF.get(str(r.get("biome") or ""), ()))} for r in new],
                 **({"lands_kept": [{"id": r["id"], "scene": r.get("scene") or "", "biome": r.get("biome", ""),
                                     "look": str(r.get("look") or "")[:200]}
                                    for r in lands if str(r["id"]) not in new_ids
                                    and any(str(r["id"]) in (p["from"], p["to"]) for p in pairs)]} if pairs else {}),
                 "pairs": pairs, "joins_now": [{k: j.get(k) for k in ("from", "to", "how")} for j in transport.get("joins") or []],
                 "road_materials": new_materials,
                 "KEPT": "The lands in lands_kept, the joins in joins_now and the roads' looks already designed stay as "
                         "they are: design only the nights and edges of the lands given, the joins of the pairs given "
                         "and the looks of the road materials given."}
        try:
            said = self._call(muse.aesthetics_system(), muse.TASK_AESTHETICS, json.dumps(shown, ensure_ascii=False), 3000,
                              '"why"')
        except Exception:
            log.info("the world's looks could not be designed", exc_info=True)
            return False
        design = muse.read_aesthetics(said, lands, new_materials)
        asked_pairs = {frozenset((str(p["from"]), str(p["to"]))) for p in pairs}
        with self._lock:
            fresh = self.world()
            tr = fresh.setdefault("transport", {})
            have = {frozenset((str(j.get("from")), str(j.get("to")))) for j in tr.get("joins") or []}
            tr["joins"] = list(tr.get("joins") or []) + [
                j for j in design["joins"] if frozenset((j["from"], j["to"])) in asked_pairs - have]
            fresh["road_looks"] = {**{m: v for m, v in design["roads"].items() if m in new_materials},
                                   **(fresh.get("road_looks") or {})}
            for region in fresh.get("regions") or []:
                if str(region["id"]) not in new_ids:
                    continue                             # its night and its edge as they were designed
                night = design["night"].get(str(region["id"]))
                if night:
                    region["lights"] = night["light"]
                    region["night"] = {k: night[k] for k in ("colour", "brightness", "reach", "windows", "lamps_every",
                                                             "colours", "effect", "sky", "beacons", "hours") if k in night}
                if design["rims"].get(str(region["id"])):        # its edge, as chosen (play.js playLandRims)
                    region["rims"] = design["rims"][str(region["id"])]
            fresh["looks_lands"] = sorted(done | new_ids)
            fresh["looks_roads"] = sorted(roads_done | set(new_materials))
            fresh["looks_for"] = signature
            self.save(fresh)
        log.info("the world's looks designed for what is new: %d lands, %d joins, %d roads", len(new_ids),
                 len(design["joins"]), len(design["roads"]))
        return True

    #: A CITY'S OWN BUILDINGS, each its size in tiles (the user, 2026-11-20: "还要加城市主题，里面有常见建筑，包括商场，公寓，
    #: 摩天大楼，医院，警察局，消防局等等").
    CIVIC = {"mall": ("shopping mall", (8, 5)), "apartments": ("block of apartments", (5, 5)),
             "skyscraper": ("skyscraper", (4, 4)), "hospital": ("hospital", (7, 5)),
             "police": ("police station", (5, 4)), "fire": ("fire station", (5, 4))}

    def _civic(self, at: str) -> int:
        """EVERY CITY ITS OWN BUILDINGS (CIVIC): in each land of the city (its biome), ground for each kind where there is
        room, and the building designed as a great piece in the land's look - or one of its kind from the library used
        again as it was (no call), so a world's cities share their buildings. Each looked at as any piece (its card:
        what it is). How many were made."""
        with self._lock:
            world = self.world()
        made = 0
        for region in [r for r in world.get("regions") or [] if r.get("biome") == "city" and not r.get("closed")]:
            for key, (words, (sw, sh)) in self.CIVIC.items():
                mark = f"{region['id']}:{key}"
                with self._lock:
                    fresh = self.world()
                    if any(z.get("civic_of") == mark for z in fresh["zones"]):
                        continue
                    name = f"{words.title()}"[:60]
                    zone = self._add_zone(fresh, "civic", name, f"The city's {words}.", at, region=region)
                    if zone is None or not self._resize(fresh, zone, sw, sh):
                        if zone is not None:
                            fresh["zones"] = [z for z in fresh["zones"] if z is not zone]
                        continue
                    zone.update(civic_of=mark, designed=at)
                    self.save(fresh)
                library = getattr(self, "_library", None) or self._made_library()
                kept = next((n for n, one in (library.get("pieces") or {}).items() if one.get("civic") == key), "")
                ask = {"kit": "composite", "x": zone["x"], "y": zone["y"] + 1, "w": sw, "h": sh, "civic": key,
                       "what": (f"A {words} of a city of today - {region.get('look') or region.get('name') or ''}: "
                                f"unmistakable as what it is from afar, its sign, its doors, its windows.")[:600],
                       **({"use": kept} if kept else {})}
                try:
                    made += self._build_pieces(zone["id"], [ask], at, cause="new", **self._reuse_only())
                except Exception:
                    log.info("a city's building could not be built", exc_info=True)
        if made:
            log.info("a city's own buildings built: %d", made)
        return made

    #: A station whose building failed PIECE_TRIES_MOST times is tried again this many hours after its last try.
    STATION_AGAIN_H = 24

    #: EACH KIND OF STATION, ITS SIZE IN TILES (the user, 2026-11-20: "大的火车站，地铁站，飞机场之类。（好几格的那种）").
    STATION_OF = {"rails": ("station", (8, 4)), "metro": ("metro station", (4, 3)), "water": ("ferry terminal", (6, 3)),
                  "sky": ("sky port", (6, 4)), "air": ("airport", (16, 8)), "road": ("bus station", (4, 3))}

    def _stations(self, at: str) -> int:
        """EVERY LINE'S STOP A STATION OF ITS OWN (2026-11-20): in each land a line stops in, open ground for its kind of
        station (STATION_OF: a station for the rails, a metro station, a ferry terminal, a sky port, an airport, a bus
        station) where there is room by the land's heart, and its building designed as a great piece in the land's own
        look - BUILT ON a station of its kind made before when the library has one (the same hand, this land's look), so
        the stations of one world read as one network. Each says the lines that stop there. How many were made."""
        with self._lock:
            world = self.world()
        lines = (world.get("transport") or {}).get("lines") or []
        regions_by = {r["id"]: r for r in world.get("regions") or []}
        made = 0
        for n, line in enumerate(lines):
            vehicle = str(line.get("vehicle") or "")
            runs = "metro" if vehicle == "metro" else str((muse.VEHICLES.get(vehicle) or {}).get("runs") or "")
            if runs not in self.STATION_OF:
                continue
            words, (sw, sh) = self.STATION_OF[runs]
            for land_id in line.get("stops") or []:
                key = f"{land_id}:{runs}"
                cause = "new"                            # its building's calls: new, or grown (2026-11-22)
                with self._lock:
                    fresh = self.world()
                    have = next((z for z in fresh["zones"] if z.get("terminal_of") == key), None)
                    region = regions_by.get(land_id)
                    if have is not None:                 # one there already: this line stops at it too
                        if str(line.get("name") or f"L{n + 1}") not in (have.get("lines") or []):
                            have.setdefault("lines", []).append(str(line.get("name") or f"L{n + 1}"))
                            self.save(fresh)
                        # ITS BUILDING NEVER BUILT (the user, 2026-11-21: "这里飞机场没有" - the app had closed while its
                        # building was still to be designed, and its ground stood empty with only its sign): built again.
                        built = [i["id"] for i in fresh.get("items") or [] if i.get("kind") == "piece" and i.get("zone") == have["id"]]
                        # SMALLER THAN ITS KIND IS NOW, MADE AGAIN AT ITS SIZE (the user: "飞机场稍微做大一点"; "之前的机场全部自动
                        # 重新设计"; "设计成功之后替换"): its ground grown where there is room and a building designed for it ON
                        # the station of its kind kept in the library (the same hand) - the old one let go only once the new
                        # one is built (regrow_from); no room for it: as it is.
                        small = int(have.get("w") or 0) * int(have.get("h") or 0) < sw * sh and have.get("no_room_for") != [sw, sh]
                        if (built and not small) or region is None:
                            continue
                        # NEVER LET GO FOR GOOD: PIECE_TRIES_MOST tries at once, then one a day (STATION_AGAIN_H).
                        if int(have.get("station_tries") or 0) >= self.PIECE_TRIES_MOST:
                            last = str(have.get("station_tried_at") or "")
                            try:
                                waited = (datetime.fromisoformat(at) - datetime.fromisoformat(last)).total_seconds() / 3600
                            except (TypeError, ValueError):
                                waited = self.STATION_AGAIN_H
                            if waited < self.STATION_AGAIN_H:
                                continue
                        have["station_tries"] = int(have.get("station_tries") or 0) + 1
                        have["station_tried_at"] = at
                        if small:
                            was = {k: have.get(k) for k in ("x", "y", "w", "h", "door")}
                            # GROWN WHERE IT STANDS, NEVER MOVED (the user, 2026-11-22: "我觉得可以"): over the free
                            # ground beside it, else as it is.
                            cause = "grown"
                            if not self._grow_in_place(fresh, have, max(sw, int(have.get("w") or 0)),
                                                       max(sh, int(have.get("h") or 0)), keep_things=False):
                                have["no_room_for"] = [sw, sh]
                                if built:                    # its building kept as it is
                                    self.save(fresh)
                                    continue
                            elif built:
                                have["regrow_from"] = {"was": was, "pieces": built}
                        self.save(fresh)
                        zone = have
                    else:
                        if region is None:
                            continue
                        name = f"{region.get('name') or 'The'} {words.title()}"[:60]
                        zone = self._add_zone(fresh, "terminal", name, f"Where the {vehicle} stops.", at, region=region,
                                              towards=places.heart(fresh, region))
                        if zone is None or not self._resize(fresh, zone, sw, sh):
                            if zone is not None:
                                fresh["zones"] = [z for z in fresh["zones"] if z is not zone]
                            continue
                        zone.update(terminal_of=key, vehicle=vehicle, lines=[str(line.get("name") or f"L{n + 1}")],
                                    designed=at)
                        self.save(fresh)
                bw, bh = int(zone.get("w") or sw), int(zone.get("h") or sh)     # its ground as it stands
                library = getattr(self, "_library", None) or self._made_library()
                base = next((name_ for name_, one in (library.get("pieces") or {}).items()
                             if one.get("station") == runs), "")
                fx, fy = zone["x"], zone["y"] + 1                # its floor (an open place's)
                ask = {"kit": "composite", "x": fx, "y": fy, "w": bw, "h": bh, "station": runs,
                       "what": (f"A {words} for the {vehicle} in {region.get('name') or 'this land'} - "
                                f"{region.get('look') or region.get('biome') or ''}: great and unmistakable from afar, "
                                f"its platforms or its gates where the {vehicle} comes in, the name of its lines shown "
                                f"by colour and sign.")[:600],
                       **({"use": base} if base and self.KEEPSAKE_WAY else
                          {"base": base, "change": f"in this land's own look: {region.get('look') or region.get('biome')}"}
                          if base else {})}
                now_made = 0
                try:
                    now_made = self._build_pieces(zone["id"], [ask], at, cause=cause, **self._reuse_only())
                except Exception:
                    log.info("a station could not be built", exc_info=True)
                made += now_made
                self._regrown(zone["id"], bool(now_made))
        if made:
            log.info("stations built for the lines: %d", made)
        return made

    def _regrown(self, zone_id: str, built: bool) -> None:
        """A station made again at its kind's size (_stations, regrow_from): its new building built - the old one let go,
        what else stood in it moved with it, its tries counted afresh; not built - its ground as it was round its old one,
        to be tried again (the user, 2026-11-21: "设计成功之后替换")."""
        with self._lock:
            world = self.world()
            zone = next((z for z in world["zones"] if z["id"] == zone_id), None)
            if zone is None:
                return
            if built:
                zone["station_tries"] = 0
            back = zone.pop("regrow_from", None)
            if not back:
                if built:
                    self.save(world)
                return
            was = back.get("was") or {}
            if built:
                old = set(back.get("pieces") or [])
                dx, dy = int(zone["x"]) - int(was.get("x") or zone["x"]), int(zone["y"]) - int(was.get("y") or zone["y"])
                world["items"] = [i for i in world.get("items") or [] if i.get("id") not in old]
                for i in world["items"]:
                    if i.get("zone") == zone_id and i.get("kind") != "piece" and (dx or dy):
                        i["x"], i["y"] = int(i.get("x") or 0) + dx, int(i.get("y") or 0) + dy
            else:
                zone.update({k: v for k, v in was.items() if v is not None})
            self.save(world)

    def _local_lines(self, world: Dict[str, Any], lands: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Each project's far places in each land joined by a local line (playmuse.local_lines) - and A LAND GROWN
        LARGE ridden across (the user, 2026-11-20: "地图大小太大就会要加上交通工具"): its places farther apart than
        LOCAL_FAR, a line through all of them. The code's, each growth."""
        out: List[Dict[str, Any]] = []
        for land in lands:
            for project in world.get("projects") or []:
                tasks = set(project.get("tasks") or [])
                mine = [z for z in world["zones"] if z.get("region") == land["id"] and not z.get("plot")
                        and (str(z.get("task") or "") in tasks or z.get("part_of") in tasks)]
                out += muse.local_lines(mine, land)
            every = [z for z in world["zones"] if z.get("region") == land["id"] and not z.get("plot")
                     and not z.get("in_great") and not z.get("grounds_of")]
            out += [{**line, "whole_land": True} for line in muse.local_lines(every, land)]
        return out

    def _shown_language(self) -> str:
        """The language the world is shown in: Play's own, chosen in its panel ("play_language") - else the user's
        display language. "zh" or "en" ("" for another)."""
        from ..common.languages import display_language
        try:
            code = str(self.config.get("play_language", "") or "").lower() or str(display_language(self.config) or "").lower()
        except Exception:
            return ""
        return "zh" if code.startswith("zh") else "en" if code.startswith("en") else ""

    @staticmethod
    def _language_of(text: str) -> str:
        """The language a piece of the world's words is in: Chinese if any of it is."""
        return "zh" if re.search(r"[㐀-鿿]", str(text or "")) else "en"

    @staticmethod
    def _not_in(text: str, code: str) -> bool:
        """Whether a piece of the world's words holds any of another language than `code`: for Chinese, a word of
        Latin letters ("WeChat with ..." half English; a proper noun kept by the model is asked once, then kept);
        for English, any Chinese. (Not "language": common/output_languages.py reads a function taking one as a model
        call passing its language on.)"""
        text = str(text or "")
        if code == "zh":
            # MOSTLY CHINESE IS CHINESE (2026-11-20, the user: "我一开始就是中文呀，本来输出就让他是中文就行了"): a proper
            # noun or two in Chinese words (WaterMelon, GitHub) is kept as it is, never sent to be put into Chinese - only
            # words mostly in Latin letters, or three Latin words in a row ("Reading Club notes"), are.
            if not re.search(r"[A-Za-z]{2,}", text):
                return False
            latin, han = len(re.findall(r"[A-Za-z]+", text)), len(re.findall(r"[\u4e00-\u9fff]", text))   # words, characters
            return latin >= han or bool(re.search(r"[A-Za-z]+(?:[\s\-]+[A-Za-z]+){2,}", text))
        return bool(re.search(r"[㐀-鿿]", text))

    def translate_all(self, on_round: Optional[Callable[[], Any]] = None) -> int:
        """EVERY WORD IN THE LANGUAGE SHOWN, ROUND AFTER ROUND (_translate) - each growth, and as soon as the language is
        changed in settings; `on_round` told after each round that put some in (the page shows them as they come).
        How many were put in it."""
        done = 0
        for _round in range(TRANSLATE_ROUNDS_MOST):
            now = self._translate()
            if not now:
                break
            done += now
            if callable(on_round):
                try:
                    on_round()
                except Exception:
                    log.debug("the page could not be told of the world's words", exc_info=True)
        return done

    def translate_one(self, key: str) -> Dict[str, Any]:
        """ONE THING PUT INTO THE LANGUAGE SHOWN NOW (the user, 2026-11-19: "你play切换语言的时候，你look生成的话也要换语言"):
        looked at before the rounds reached it - its words asked for at once (_translate, that one only). Its words in
        that language, and the language."""
        target = self._shown_language()
        if target:
            self._translate(only={str(key)})
        with self._lock:
            one = dict(self._word_holders(self.world())).get(str(key)) or {}
        return {"language": target, "words": ((one.get("words") or {}).get(target) or {})}

    def _translate(self, only: Optional[set] = None) -> int:
        """IN THE LANGUAGE CHOSEN, AND KEPT (the user, 2026-11-19: "先不用中英文，就先default设置为user的display languagde
        setting。但是如果用户一开始英文，设置了切换为中文，会开始逐个翻译，直到所有都变成中文（翻译的结果保留，这样之后就可以切换）"):
        everything is written in the display language; the words of the places, things, lands, lines and projects in
        another - the newest first, TRANSLATE_MOST at a time - put into the language shown by the model
        (play_world_translate), kept beside what was written ("words": {"en": ..., "zh": ...}), so a later change back
        needs nothing asked. What was changed while it was asked is left for the next time. How many were."""
        target = self._shown_language()
        if not target:
            return 0
        with self._lock:
            world = self.world()
        remembered = self._remembered_words(target)
        wanted: Dict[str, Dict[str, str]] = {}
        known: Dict[str, Tuple[Dict[str, str], Dict[str, str]]] = {}
        for key, one in self._word_holders(world):
            if only is not None and key not in only:
                continue
            words = one.get("words") or {}
            have = words.get(target) or {}
            # Put in it under an older rule (a project's name kept whole, 2026-11-19): asked again, once, where what
            # was put in still holds the other language's words.
            old = int(words.get("rule") or 0) < TRANSLATE_RULE
            need = {f: v for f, v in self._words_of(one).items() if self._not_in(v, target)
                    and (not have.get(f) or (old and self._not_in(have[f], target)))}
            # PUT INTO IT BEFORE (TRANSLATED_FILE): the same words - a card's title in a world drawn again - never
            # asked twice (2026-11-20: 134 calls in two days, the same titles in each new world).
            before = {f: remembered[v] for f, v in need.items() if remembered.get(v)}
            if before:
                known[key] = ({f: need[f] for f in before}, before)
            need = {f: v for f, v in need.items() if f not in before}
            if need:
                wanted[key] = need
            if len(wanted) >= TRANSLATE_MOST:
                break
        done = 0
        if known:
            with self._lock:
                world = self.world()
                holders = dict(self._word_holders(world))
                for key, (need, put) in known.items():
                    done += self._put_words(holders.get(key), target, need, put)
                if done:
                    self.save(world)
        if not wanted:
            return done
        try:
            said = self._call(TRANSLATE_SYSTEM.replace("@LANGUAGE@", TRANSLATE_LANGUAGES[target]), TASK_TRANSLATE,
                              json.dumps(wanted, ensure_ascii=False), 10000, "nothing")
        except Exception:
            log.info("the world's words could not be put in the language shown", exc_info=True)
            return done
        learned: Dict[str, str] = {}
        with self._lock:
            world = self.world()
            holders = dict(self._word_holders(world))
            put_now = 0
            for key, need in wanted.items():
                given = said.get(key) if isinstance(said.get(key), dict) else None
                if given is None:
                    continue
                put = {f: " ".join(str(given.get(f) or "").split())[:WORD_MOST.get(f, 500)]
                       for f in need if str(given.get(f) or "").strip()}
                if set(put) != set(need):
                    continue
                learned.update({need[f]: put[f] for f in need})
                put_now += self._put_words(holders.get(key), target, need, put)
            if put_now:
                self.save(world)
        if learned:
            self._remember_words(target, learned)
        return done + put_now

    def _put_words(self, one: Optional[Dict[str, Any]], target: str, need: Dict[str, str], put: Dict[str, str]) -> int:
        """`put` (in `target`) kept beside what was written - 1 - unless the words changed meanwhile (0: the next time)."""
        now = self._words_of(one) if one is not None else {}
        if one is None or any(now.get(f) != v for f, v in need.items()):
            return 0                                     # changed while it was asked: the next time
        words = one.setdefault("words", {})
        words.setdefault(target, {}).update(put)
        for f, v in need.items():                        # what was written, kept in its own language - if it is one
            for code in TRANSLATE_LANGUAGES:
                if code != target and not self._not_in(v, code):
                    words.setdefault(code, {})[f] = v
        words["rule"] = TRANSLATE_RULE
        return 1

    def _remembered_words(self, target: str) -> Dict[str, str]:
        """What was put into `target` before (TRANSLATED_FILE): the words as written -> as put into it."""
        try:
            said = json.loads((self.folder / TRANSLATED_FILE).read_text(encoding="utf-8"))
            return dict(said.get(target) or {}) if isinstance(said, dict) else {}
        except Exception:
            return {}

    def _remember_words(self, target: str, learned: Dict[str, str]) -> None:
        with self._lock:
            try:
                said = json.loads((self.folder / TRANSLATED_FILE).read_text(encoding="utf-8"))
                said = said if isinstance(said, dict) else {}
            except Exception:
                said = {}
            mine = dict(said.get(target) or {})
            mine.update(learned)
            if len(mine) > TRANSLATED_MOST:                  # the oldest let go of
                mine = dict(list(mine.items())[-TRANSLATED_MOST:])
            said[target] = mine
            try:
                self.folder.mkdir(parents=True, exist_ok=True)
                (self.folder / TRANSLATED_FILE).write_text(json.dumps(said, ensure_ascii=False), encoding="utf-8")
            except OSError:
                log.info("the words put into the language shown could not be kept", exc_info=True)

    @staticmethod
    def _word_holders(world: Dict[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
        """Everything in the world with words to be read, by its key - the newest of each kind first: places, lands,
        projects, the lines of its transport, things."""
        out: List[Tuple[str, Dict[str, Any]]] = []
        for key in ("zones", "regions", "projects"):
            out += [(f"{key}:{one.get('id')}", one) for one in reversed(world.get(key) or [])]
        out += [(f"transport:{n}", one) for n, one in enumerate((world.get("transport") or {}).get("lines") or [])
                if isinstance(one, dict)]
        out += [(f"items:{one.get('id')}", one) for one in reversed(world.get("items") or [])]
        return out

    @staticmethod
    def _words_of(one: Dict[str, Any]) -> Dict[str, str]:
        """What of a place, a thing, a land or a project is read: its name, its why, its room's idea, its concept's
        idea, its muses' design."""
        fields = {f: str(one[f]) for f in ("name", "why", "room_idea", "grounds_name", "summary", "floor_text", "card_title",
                                           "news_text", "feeling", "to_them", "look", "task_note", "fun_fact",
                                           "task_title",   # a place's task, its title the user's own words (2026-11-20)
                                           # A KEEPSAKE'S CARD (2026-11-24): its moment, why it surprises, how it was designed
                                           *keepsakes.CARD_WORDS)
                  if isinstance(one.get(f), str) and one[f].strip()}
        if isinstance(one.get("concept"), dict) and str(one["concept"].get("idea") or "").strip():
            fields["idea"] = str(one["concept"]["idea"])
        if isinstance(one.get("muse"), dict) and str(one["muse"].get("design") or "").strip():
            fields["design"] = str(one["muse"]["design"])
        if "zone" in one and one.get("kind") and "name" not in fields:
            # A THING WITH NO NAME IS CALLED BY ITS KIND (the user, 2026-11-19: "lamp, bed这些也要翻译中文" - its card read
            # "lamp"): "autumnTree" read as "Autumn tree", put into the language shown as any name.
            kind = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(one["kind"])).replace("_", " ").strip().lower()
            if kind:
                fields["name"] = kind[0].upper() + kind[1:]
        return fields

    #: A room's design is given this many of their pictures at most; of their sources; pictures found in one growth.
    #: NO LIMIT TO THE PICTURES LOOKED FOR (the user, 2026-11-19: "没有上限，你可以找多少都行") - a thing's tried again in
    #: the growths after, FIND_TRIES_MOST times in all.
    ROOM_PICTURES_MOST, ROOM_SOURCES_MOST, FIND_TRIES_MOST = 6, 10, 3

    @staticmethod
    def _ask_to_find(item: Dict[str, Any], zone: Dict[str, Any], look_for: str) -> None:
        """A thing's picture to be looked for (_find_pictures) - kept on the thing, so a growth cut short or a search
        that found nothing is taken up again by the next."""
        item["look_for"] = " ".join(str(look_for).split())[:200]

    def _find_soon(self, at: str) -> None:
        """THE PICTURES LOOKED FOR NOW, BESIDE THE WORK STILL GOING (the user, 2026-11-19: "为什么还是没有图片" - they waited
        for every room of a growth): one finder at a time, in the background, going round again while more are asked."""
        lock = self.__dict__.setdefault("_finder_lock", threading.Lock())
        with lock:
            finder = getattr(self, "_finder", None)
            if finder is not None and finder.is_alive():
                self._find_again = True
                return
            self._find_again = False

            def run() -> None:
                while True:
                    try:
                        self._find_pictures(at)
                    except Exception:
                        log.info("the pictures asked for could not be found", exc_info=True)
                    with lock:
                        if not self._find_again:
                            self._finder = None
                            return
                        self._find_again = False
            self._finder = threading.Thread(target=run, name="play-world-find", daemon=True)
            self._finder.start()

    def _find_pictures(self, at: str) -> int:
        """EACH PICTURE ASKED FOR, FOUND (agent/playfind.py; the user, 2026-11-19: "程序不一定要看已有截图，而是要去找自己觉得
        合适的"): the model's choices, the best first - THEIR FILES ON THEIR COMPUTER NOW (the user, 2026-11-20: "你应该让他
        支持找文件，从文件里截图之类"; found by the card's words in their names, in the project's folders), their screenshots, the files and
        pages they had open, the web searched in more than one way ("不一定要一个途径") - each tried in turn till one
        is read and is not one shown already (2026-11-20: one page's picture was on nine things). Kept whole beside the
        world, the thing given it as its screenshot (_attach_shot). EVERY THING STILL WAITING, however many - each
        tried FIND_TRIES_MOST times at most. How many were found."""
        found = 0
        with self._lock:
            world = self.world()
            shown = {str(i.get(k)) for i in world["items"] for k in ("picture_of", "shot_of") if i.get(k)}
            zones = {z["id"]: z for z in world["zones"]}
            asked = []
            for item in world["items"]:
                if item.get("look_for") and not item.get("shot") and not item.get("picture") \
                        and int(item.get("find_tries") or 0) < self.FIND_TRIES_MOST:
                    zone = zones.get(item.get("zone")) or {}
                    asked.append({"item": item["id"], "look_for": item["look_for"], "zone": zone.get("id", ""),
                                  "task": str(zone.get("task") or zone.get("part_of") or (zone.get("tasks") or [""])[0]),
                                  "what": " - ".join(x for x in (item.get("name"), item.get("why")) if x)[:300],
                                  "card": {"title": item.get("card_title", ""), "statement": item.get("card_statement", ""),
                                           "status": item.get("card_status", "")} if item.get("card_title") else None})
        for one in asked:
            out = self.folder / "pictures" / f"found-{re.sub(r'[^A-Za-z0-9_-]', '', one['item'])}.png"
            theirs = [p for p in list((getattr(self, "_pictures_by_task", None) or {}).get(one["task"]) or [])
                      + list(getattr(self, "_pictures_anywhere", None) or []) if str(p.get("id")) not in shown][:8]
            sources = list((getattr(self, "_sources_by_task", None) or {}).get(one["task"]) or [])[:self.ROOM_SOURCES_MOST]
            sources += self._their_files(" ".join(x for x in ((one["card"] or {}).get("title", ""), one["look_for"]) if x),
                                         one["task"])
            picture, what, ok = None, "", False
            try:
                choices = playfind.find(self.models, one["what"], one["look_for"], theirs, sources, one["card"])
            except Exception:
                log.info("a picture could not be found for a thing", exc_info=True)
                choices = []
            for choice in choices:
                picture, what, ok = None, "", False
                try:
                    mine = choice.get("theirs")
                    picture = next((p for p in theirs if p["id"] == mine), None) if mine else None
                    source = next((s for s in sources if s["id"] == mine), None) if mine else None
                    if picture is not None:
                        ok, what = True, picture.get("what", "")
                    elif source is not None and source["kind"] in ("file", "folder"):
                        ok, what = playfind.from_file(source["where"], out, self.config), source["title"]
                    elif source is not None:
                        ok, what = playfind.from_url(source["where"], out, self.config), source["title"]
                    elif choice.get("url"):
                        ok = playfind.from_url(choice["url"], out, self.config, allowed=choice["allowed"])
                        what = choice.get("what") or one["look_for"]
                except Exception:
                    log.info("a picture's choice could not be read", exc_info=True)
                    ok = False
                if ok:
                    with self._lock:                     # one alike shown already: the next choice
                        fresh = self.world()
                        path = picture.get("path") if picture is not None else out
                        alike = self._shown_alike(fresh, path)    # a paper's white first page is plain: not refused
                    if alike:
                        log.info("a found picture was alike one shown already - the next choice")
                        ok = False
                    elif not self._picture_is_it(path, one):  # LOOKED AT: not what was asked - the next choice
                        log.info("a found picture was not what was asked for - the next choice")
                        ok = False
                    else:
                        break
            if choices and not ok:
                log.info("no choice of %d could be read for a thing's picture", len(choices))
            with self._lock:
                fresh = self.world()
                item = next((i for i in fresh["items"] if i.get("id") == one["item"]
                             and i.get("look_for") == one["look_for"]), None)
                if item is None or item.get("shot") or item.get("picture"):
                    continue
                if not ok:                               # tried again in a later growth
                    item["find_tries"] = int(item.get("find_tries") or 0) + 1
                    self.save(fresh)
                    continue
                if picture is not None:                  # one of their screenshots
                    self._attach_shot(item, picture, str(picture["id"]))
                    shown.add(str(picture["id"]))
                else:
                    self._attach_shot(item, {"path": str(out), "what": what}, f"found-{one['item']}")
                if item.get("shot"):
                    self.save(fresh)
                    found += 1
        if asked:
            log.info("pictures found for the world's things: %d of %d asked", found, len(asked))
        return found

    def _picture_is_it(self, path: Any, one: Dict[str, Any]) -> bool:
        """THE PICTURE LOOKED AT BEFORE IT IS HUNG (playfind.FIND_LOOK_SYSTEM; the user, 2026-11-20): shown it, with what
        it was meant to show, the model says whether it is that. Taken as it is when it cannot be looked at."""
        photo = pieces.photo_block(path)
        if photo is None:
            return True
        asked = {"look_for": one.get("look_for", ""), "what": one.get("what", ""), **({"card": one["card"]} if one.get("card") else {})}
        try:
            said = self._call(playfind.FIND_LOOK_SYSTEM, playfind.TASK_FIND_LOOK,
                              [{"type": "text", "text": json.dumps(asked, ensure_ascii=False)},
                               {"type": "image", "source": {"type": "base64", **photo}}], 300, '"why"')
        except Exception:
            log.info("a found picture could not be looked at", exc_info=True)
            return True
        return said.get("fits") is not False

    #: How many of their files, and of the folders they are in, a find is offered (_their_files).
    THEIR_FILES_MOST, THEIR_FOLDERS_MOST = 6, 3

    def _their_files(self, words: str, task: str = "") -> List[Dict[str, Any]]:
        """THEIR FILES ON THEIR COMPUTER NOW, by a card's words - by name, in the folders of the project `task` is
        (`files(words, task)`, each {"path"}: `files_by_name`; the user, 2026-11-22: the local index removed): the
        files found and the folders they are in, each {"id": "file-N", "kind", "title", "where"} - shown to the model
        by name only. [] when there is no way to look or nothing found."""
        if not callable(self.files) or not str(words or "").strip():
            return []
        try:
            found = list(self.files(words, task) or [])
        except Exception:
            log.debug("their files could not be searched for a picture", exc_info=True)
            return []
        out: List[Dict[str, Any]] = []
        folders: List[str] = []
        for one in found:
            path = Path(str(one.get("path") or ""))
            if not path.name:
                continue
            if len([o for o in out if o["kind"] == "file"]) < self.THEIR_FILES_MOST:
                out.append({"id": f"file-{len(out) + 1}", "kind": "file", "title": path.name, "where": str(path)})
            folder = str(path.parent)
            if folder not in folders and len(folders) < self.THEIR_FOLDERS_MOST:
                folders.append(folder)
        for folder in folders:
            out.append({"id": f"file-{len(out) + 1}", "kind": "folder", "title": Path(folder).name + "/",
                        "where": folder})
        return out

    def _room_pictures(self, world: Dict[str, Any], zone: Dict[str, Any], task: str) -> Dict[str, Dict[str, Any]]:
        """THEIR PICTURES FOR THIS ROOM (its task's first, then the chat's), none shown in the world yet nor one alike:
        {id: picture} - kept for its laying (_lay_room)."""
        shown = {str(one.get(key)) for one in world["items"] for key in ("picture_of", "shot_of") if one.get(key)}
        out: Dict[str, Dict[str, Any]] = {}
        for one in list((getattr(self, "_pictures_by_task", None) or {}).get(task) or []) \
                + list(getattr(self, "_pictures_anywhere", None) or []):
            if len(out) >= self.ROOM_PICTURES_MOST:
                break
            ident = str(one.get("id") or "")
            if ident and ident not in shown and ident not in out and one.get("path") \
                    and self._picture_fits(world, zone, one.get("path")):
                out[ident] = one
        self.__dict__.setdefault("_room_offer", {})[zone["id"]] = out
        return out

    def _lay_room(self, world: Dict[str, Any], zone: Dict[str, Any], laid: Dict[str, List[Dict[str, Any]]], at: str,
                  idea: str, looked: str, adding: bool = False) -> bool:
        """THE ROOM AS DESIGNED, LAID: what was there let go (but what is kept, _kept_in_room) - ADDING, all of it
        stays; what lies under foot, stands on the floor, hangs on the wall (clear of what hangs there), is set on a
        table, hangs from above - then whatever cannot be walked to let go (_unreached). False when nothing was laid."""
        if not any(laid.get(layer) for layer in ("floor", "wall", "under", "on", "hang")):
            return False
        mine = [one for one in world["items"] if one["zone"] == zone["id"]]
        gone = set() if adding else {id(one) for one in mine if not self._kept_in_room(one)}
        world["items"] = [one for one in world["items"] if id(one) not in gone]
        wall_kept = set()
        for one in mine:
            if id(one) not in gone and (ITEM_KINDS.get(one["kind"]) or {}).get("wall"):
                wall_kept |= {x for x, _y in self._tiles_of(one)}
        offered = (getattr(self, "_room_offer", None) or {}).get(zone["id"]) or {}

        def add(one: Dict[str, Any], **more: Any) -> Optional[Dict[str, Any]]:
            spec = ITEM_KINDS.get(one["kind"]) or {}
            picture = offered.get(str(one.get("picture") or ""))
            if picture is not None and not self._picture_fits(world, zone, picture.get("path")):
                picture = None                           # that picture, or one alike, shown already
            name = widgets.widget_of(one["kind"])
            item = {"id": new_item_id(world), "zone": zone["id"], "kind": "widget" if name else one["kind"],
                    **({"widget": name} if name else {}), "x": one["x"], "y": one["y"],
                    "name": one.get("name", ""), "why": one.get("why", ""), "from": "", "made": at, "picture": "",
                    "designed": True, **more}
            self._mark_card(item, self._card_named(str(one.get("card") or "")))
            if one.get("news") and news:
                self._carry_news(item, news)
            if zone.get("great") and isinstance(one.get("stage"), int):
                item["stage"] = one["stage"]             # a great ground's stage, shown (_great_progress)
            if item.get("card") and item["card"] in featured:
                item["featured"] = featured[item["card"]]
            world["items"].append(item)
            if picture is not None:                      # ON THE MAP A CARTOON THING, THEIR PICTURE IN ITS CARD
                self._attach_shot(item, picture, str(one["picture"]))   # (_attach_shot - a frame or a poster too)
            if str(one.get("find_picture") or "").strip() and not item.get("shot") and not item.get("picture"):
                self._ask_to_find(item, zone, str(one["find_picture"]))
            for key in ("task_note", "fun_fact"):        # its card's own lines, where said
                if one.get(key):
                    item[key] = str(one[key])
            return item
        news = self._news_of(world, zone)
        featured = {f["card"]: f.get("why") or "" for f in ((world.get("great") or {}).get(str(zone.get("great")))
                                                            or {}).get("featured") or []} if zone.get("great") else {}
        hosts = {}
        for one in laid.get("under") or []:
            add(one)
        for one in laid.get("floor") or []:
            host = add(one)
            if host is not None:
                hosts[id(one)] = host
        for one in laid.get("wall") or []:
            w = item_size({"kind": one["kind"]})[0]
            if not set(range(one["x"], one["x"] + w)) & wall_kept:
                add({**one, "y": zone["y"] + 1})
        for one in laid.get("on") or []:
            host = hosts.get(id(one.get("on")))
            if host is not None:
                add({k: v for k, v in one.items() if k != "on"}, on=host["id"])
        for one in laid.get("hang") or []:
            add({k: v for k, v in one.items() if k != "hang"}, hang=True)
        zone["designed"] = at
        if idea and not (adding and zone.get("room_idea")):    # the room's idea its first design's
            zone["room_idea"] = idea[:300]
        if looked:
            zone["room_looked"] = looked[:300]
        floor = self._floor_tiles(zone)
        xs, ys = [x for x, _y in floor], [y for _x, y in floor]
        self._unreached(world, zone, floor, min(xs), min(ys), max(xs) + 1, max(ys) + 1)
        return True

    def _themes(self, since: str, until: str, lived: str, world: Dict[str, Any]) -> List[str]:
        """THE THEMES FIRST (the user: "先给topic和topic的description, 然后模型选topic再给这个topic的description"): the
        model given the themes in their groups, choosing a few; their things given to the growth after - with those of
        the lands the world already has. Nothing chosen (or the call failed): the lands' own only."""
        from ..common.languages import in_display
        from ..models.answers import read_text
        tree = catalogue.theme_tree()
        known = {theme for group in tree.values() for theme in group}
        lands = [str(region.get("biome") or "") for region in world.get("regions") or []]
        chosen: List[str] = []
        try:
            response = self.models.invoke(ModelRequest(
                system=THEMES_SYSTEM.format(most=THEMES_MOST), task=TASK_THEMES, max_tokens=200, builtin_web=False,
                messages=[{"role": "user", "content": json.dumps(
                    {"these_days": f"{since[:10]} to {until[:10]}", "what_they_lived_these_days": lived[:4000],
                     "lands_the_world_has": sorted(set(lands)), "THEMES": tree,
                     "themes_used_before": dict(sorted((world.get("themes_used") or {}).items(),
                                                       key=lambda one: -int(one[1] or 0)))}, ensure_ascii=False)}],
                language=in_language(self._play_code(), "nothing")), role=role_of(TASK_THEMES))
            text, _cut = read_text(response)
            match = re.search(r"\{.*\}", text or "", re.DOTALL)
            said = (json.loads(match.group(0)) if match else {}).get("themes") or []
            chosen = [str(one) for one in said if str(one) in known][:THEMES_MOST]
            if chosen:                                   # counted, to be told next time (themes_used_before)
                with self._lock:
                    fresh = self.world()
                    used = fresh.setdefault("themes_used", {})
                    for one in chosen:
                        used[one] = int(used.get(one) or 0) + 1
                    self.save(fresh)
        except Exception:
            log.info("the world's themes could not be chosen", exc_info=True)
        return list(dict.fromkeys([*chosen, *(land for land in lands if land in known)]))

    def _pick(self, said: Dict[str, Any]) -> None:
        """THINGS SEEN BEFORE CHOSEN (the user: "根据description可以打开多个图片比较"): each item that named some to
        compare is shown them side by side, all in one call; its "kind" set to the one chosen - the first named, when
        the call fails or says nothing of it."""
        from ..common.languages import in_display
        from ..models.answers import read_text
        choices = []
        for one in said.get("items") or []:
            if not isinstance(one, dict) or one.get("kind") in ITEM_KINDS:
                continue
            named = [str(x) for x in (one.get("compare") or []) if str(x) in catalogue.catalogue()["things"]]
            if named:
                choices.append((one, named[:catalogue.COMPARE_MOST]))
        if not choices:
            return
        for one, named in choices:
            one["kind"] = named[0]
        if len(choices) == 1 and len(choices[0][1]) == 1:
            return
        content: List[Dict[str, Any]] = []
        for n, (one, named) in enumerate(choices[:MOST_COMPARED], 1):
            picture = catalogue.compare_picture(named)
            if picture is None:
                continue
            content.append({"type": "text", "text": f"Choice {n}: {one.get('name') or ''} - {one.get('why') or ''}"[:400]
                                                    + f" (in {one.get('zone') or 'a place'}). Candidates: {', '.join(named)}."})
            content.append({"type": "image", "source": {"type": "base64", **picture}})
        if not content:
            return
        try:
            response = self.models.invoke(ModelRequest(
                system=PICK_SYSTEM, task=TASK_PICK, max_tokens=300, builtin_web=False,
                messages=[{"role": "user", "content": content}], language=in_language(self._play_code(), "nothing")), role="primary")
            text, _cut = read_text(response)
            match = re.search(r"\{.*\}", text or "", re.DOTALL)
            picks = (json.loads(match.group(0)) if match else {}).get("picks") or {}
        except Exception:
            log.info("the world's things could not be compared", exc_info=True)
            return
        for n, (one, named) in enumerate(choices[:MOST_COMPARED], 1):
            chosen = str(picks.get(str(n)) or "")
            if chosen in named:
                one["kind"] = chosen

    def _looked(self, since: str, until: str, lived: str, about: str) -> str:
        """FIRST, A SEARCH OF ITS OWN (the user: "允许它画之前先搜一轮"): the model says what it wants to know of these
        days; the agent's records are searched for it. "" when nothing was asked, or it could not be."""
        from ..common.languages import in_display
        from ..models.answers import read_text
        if not callable(self.look):
            return ""
        try:
            response = self.models.invoke(ModelRequest(
                system=LOOK_SYSTEM.format(most=LOOK_MOST), task=TASK_LOOK, max_tokens=400, builtin_web=False,
                messages=[{"role": "user", "content": json.dumps(
                    {"these_days": f"{since[:10]} to {until[:10]}", "what_they_lived_these_days": lived[:8000],
                     "who_they_are_now": about[:2000]}, ensure_ascii=False)}],
                language=in_language(self._play_code(), "the searches")), role=role_of(TASK_LOOK))
            text, _cut = read_text(response)
            match = re.search(r"\{.*\}", text or "", re.DOTALL)
            asked = (json.loads(match.group(0)) if match else {}).get("look_up") or []
        except Exception:
            log.info("the world's search could not be asked", exc_info=True)
            return ""
        asked = [str(one)[:120] for one in asked if isinstance(one, str) and one.strip()][:LOOK_MOST]
        if not asked:
            return ""
        try:
            return str(self.look(asked, until) or "")
        except Exception:
            log.info("the world's search could not be made", exc_info=True)
            return ""

    def apply(self, said: Dict[str, Any], offered: List[Dict[str, Any]], at: str,
              days: Optional[Tuple[str, str]] = None) -> Dict[str, Any]:
        """What the model added, checked against the kinds and laid out; pictures copied in; the days drawn kept as
        caught up. Kept."""
        with self._lock:
            world = self.world()
            closed = bool(world.get("regions") and world["regions"][0].get("closed") and world.get("zones"))
            if closed:
                # THE HOUSE ALONE (2026-11-19): no place, no land, no ground made yet - every thing in the house.
                home = world["zones"][0]["id"]
                said = {**said, "zones": [], "region": None, "story": [], "merge": [],
                        "items": [{**one, "zone": home} for one in said.get("items") or [] if isinstance(one, dict)],
                        "arrange": [{**one, "zone": home, "task": ""} for one in said.get("arrange") or [] if isinstance(one, dict)],
                        "decorate": [one for one in said.get("decorate") or [] if isinstance(one, dict) and one.get("zone") == home]}
                self._land_switch = False
            by_name: Dict[str, Dict[str, Any]] = {}
            zones_added = items_added = 0
            switch = said.get("content_switch") if isinstance(said.get("content_switch"), dict) else {}
            switched = switch.get("switched") is True
            # A NEW LAND ONLY FOR A NEW MAIN THEME OF THEIR LIFE, found at the fifteen-day look (the user, 2026-11-24:
            # "only significant topic change 才变land") - or for the land's own sake: the starting village left, a land
            # full that could not grow wider. The growth's content switch makes new places in the land, never a land.
            opened = (self._open_region(world, said.get("region"), at, days)
                      if getattr(self, "_land_switch", False)
                      or regions.may_leave(world, self.drawn_days(world)) in ("leave", "full") else None)
            self._land_switch = False                    # this growth's only (a land not opened still waits: land_pending)
            important = set(getattr(self, "_important", set()))
            self._important = set()                      # this growth's only
            apart_made = False
            for one in (said.get("zones") or [])[:MOST_NEW_ZONES + len(important)]:
                # New content, or an important task's own place (one it has not yet).
                for_task = str(one.get("task") or "") in important
                between = tuple(sorted(str(z) for z in (one.get("between") or []) if isinstance(z, str)))
                neighbours = getattr(self, "_between", {}).get(between)
                way = tuple(str(z) for z in (one.get("goes_on") or []) if isinstance(z, str))
                going = getattr(self, "_goes_on", {}).get(way)
                grouped = [str(t) for t in (one.get("tasks") or []) if str(t) in getattr(self, "_small_ids", set())]
                part_of = str(one.get("part_of") or "")
                plot = next((z for z in world["zones"] if z.get("plot") and z.get("task") == part_of), None)
                if not (switched or for_task or neighbours or going or grouped or plot):
                    continue
                kind = str(one.get("kind") or "")
                name = " ".join(str(one.get("name") or "").split())[:60]
                if kind not in ZONE_KINDS or kind in CODE_KINDS or not name:
                    continue
                info = (getattr(self, "_important_info", {}) or {}).get(str(one.get("task") or "")) or {}
                began = list(info["lived"]) if info.get("lived") and all(info["lived"]) else \
                    ([days[0][:10], days[1][:10]] if days else None)
                towards = neighbours["middle"] if neighbours else going["beyond"] if going else self._after(world, kind, began)
                like = next((z for z in world["zones"] if z["id"] == str(one.get("near") or "")), None)
                if like is not None and towards is not None and not neighbours and not going:
                    # Like with like: between where its time puts it and the place most like it - nearer the like.
                    lx, ly = places.centre(places.zone_rect(like))
                    towards = (lx * 0.6 + towards[0] * 0.4, ly * 0.6 + towards[1] * 0.4)
                apart_region = None
                if for_task and str(one.get("apart") or "") in regions.APART and not apart_made:
                    apart_region = regions.open_apart(world, str(one["apart"]), name, str(one.get("why") or ""), at,
                                                      CELL_W, CELL_H)
                    apart_made = True
                    towards = None
                if plot is not None and not for_task:
                    zone = self._add_in_plot(world, plot, kind, name, str(one.get("why") or ""), at)
                    if zone is not None:
                        zone["part_of"] = part_of
                else:
                    zone = self._add_zone(world, kind, name, str(one.get("why") or ""), at,
                                          region=apart_region, near=str(one.get("near") or ""), towards=towards)
                if zone is None:
                    continue
                if neighbours:                                # between its neighbours, of them
                    zone["between"] = list(neighbours["zones"])
                    zone["between_names"] = list(neighbours["projects"])
                    self._between.pop(between, None)
                if one.get("sign") in SIGN_STYLES:
                    zone["sign"] = str(one["sign"])
                road = muse.road_of(one.get("road"))
                if road:                                        # the way to it, as designed
                    zone["road"] = road
                card = self._card_named(str(one.get("card") or ""))
                if card is not None:                            # the place of a deliverable of the work
                    zone["card"], zone["card_title"] = card["id"], card["title"]
                if one.get("form") in FORMS and not ZONE_KINDS.get(kind, {}).get("outdoor"):
                    zone["form"] = str(one["form"])
                if one.get("shape") in shapes.OUTLINES:          # its own outline (agent/playshapes.py)
                    zone["shape"] = {"kind": str(one["shape"]), "seed": 0}
                caught = catch_of(one.get("catch")) if kind in WATER_KINDS else []
                if caught:
                    zone["catch"] = caught
                if grouped:                                   # small tasks, one whole scene
                    zone["tasks"] = grouped
                    zone["group_titles"] = [self._small_titles.get(t, t) for t in grouped]
                    self._small_ids -= set(grouped)
                    minutes = sum(self._small_minutes.get(t, 0) for t in grouped)
                    scale = task_scale(minutes)
                    if scale in ("full", "large", "estate"):
                        outdoor_g = bool(ZONE_KINDS.get(zone["kind"], {}).get("outdoor"))
                        span = places.SCALES.get(scale, (1, 1)) if scale != "full" else None
                        if span and not self._resize(world, zone, *places.most_size(span, CELL_W, CELL_H, outdoor_g), span):
                            self._resize(world, zone, *self._most(zone))
                        elif not span:
                            self._resize(world, zone, *self._most(zone))
                if going:                                     # on the way two came
                    zone["goes_on"] = list(going["zones"])
                    zone["goes_on_names"] = [going["from"]["name"], going["to"]["name"]]
                    if one.get("style") in places.STYLES and not ZONE_KINDS.get(kind, {}).get("outdoor"):
                        zone["style"] = str(one["style"])
                    self._goes_on.pop(way, None)
                if not for_task and not zone.get("part_of") and not grouped:
                    # A PLACE OF A TASK'S WORK KNOWS ITS TASK (the user, 2026-11-20: "为什么这几个没有被合并为一个大的区域" -
                    # two rooms of one project's work were made for new content with no task, and the project never had
                    # places enough to be a great ground): the task it named, else the one its name and why match.
                    named = str(one.get("about") or one.get("task") or "")
                    if named and named in (getattr(self, "_important_info", {}) or {}):
                        zone["part_of"] = named
                    else:
                        matched = self._task_by_words(world, f"{name} {one.get('why') or ''}")
                        if matched:
                            zone["part_of"] = matched
                if for_task:
                    zone["task"] = str(one["task"])
                    important.discard(zone["task"])
                    zone["task_title"] = str((getattr(self, "_important_info", {}).get(zone["task"]) or {}).get("title") or "")[:80]
                    # What the task was, as a whole - its sign tells it (api/web/play.js playSignCard).
                    zone["task_summary"] = str((getattr(self, "_important_info", {}).get(zone["task"]) or {}).get("summary") or "")[:300]
                    # As large as the task: its fullest in a cell, a wing, or an estate.
                    info = getattr(self, "_important_info", {}).get(zone["task"]) or {}
                    scale = info.get("scale", "first")
                    outdoor = bool(ZONE_KINDS.get(zone["kind"], {}).get("outdoor"))
                    if scale == "full":
                        self._resize(world, zone, *self._most(zone))
                    elif scale in ("large", "estate"):
                        span = places.SCALES[scale]
                        if not self._resize(world, zone, *places.most_size(span, CELL_W, CELL_H, outdoor), span):
                            self._resize(world, zone, *self._most(zone))
                    # ITS GROUNDS TOO, if the model gave it some: an open place beside it, the task's as well - as
                    # large as the task asks.
                    grounds = str(one.get("grounds") or "")
                    if grounds in places.OUTDOOR and not outdoor:
                        yard_name = " ".join(str(one.get("grounds_name") or "").split())[:60] or f"{name} {grounds}"
                        yard = self._add_zone(world, grounds, yard_name, str(one.get("why") or ""), at, near=zone["id"])
                        if yard is not None:
                            yard["task"], yard["task_title"], yard["grounds_of"] = zone["task"], zone["task_title"], zone["id"]
                            yard["task_summary"] = zone.get("task_summary", "")
                            if scale in ("large", "estate"):
                                if not self._resize(world, yard, *places.most_size((2, 1), CELL_W, CELL_H, True), (2, 1)):
                                    self._resize(world, yard, *self._most(yard))
                            elif scale == "full":
                                self._resize(world, yard, *self._most(yard))
                            by_name[yard_name.lower()] = yard
                            zones_added += 1
                music = tune_of(one.get("music"))
                if music:
                    zone["music"] = music
                info = (getattr(self, "_important_info", {}) or {}).get(str(zone.get("task") or "")) or {}
                if info.get("lived") and all(info["lived"]):
                    zone["days"] = list(info["lived"])
                elif days:
                    zone["days"] = [days[0][:10], days[1][:10]]
                by_name[name.lower()] = zone
                zones_added += 1
            by_id = {one["id"]: one for one in world["zones"]}
            asked_redesign = [x for x in (said.get("redesign") or []) if isinstance(x, dict)]
            for one in asked_redesign[:MOST_REDESIGNED]:
                if str(one.get("zone") or "") in by_id:
                    self._redesign(world, by_id[str(one["zone"])], one, at)     # once a week, a full place (2026-11-22)
            if asked_redesign[MOST_REDESIGNED:]:
                log.info("redesigns the model asked for passed over (%d at most each growth): %d",
                         MOST_REDESIGNED, len(asked_redesign) - MOST_REDESIGNED)
            for one in [x for x in (getattr(self, "_concepts", None) or said.get("concepts") or []) if isinstance(x, dict)][:12]:
                task = str(one.get("task") or "")
                zone = next((z for z in world["zones"] if z.get("task") == task and not z.get("grounds_of")), None)
                if zone is not None and str(one.get("idea") or "").strip():
                    zone["concept"] = {"idea": str(one["idea"])[:300],
                                       **({"block": " ".join(str(one["name"]).split())[:60]} if one.get("name") else {}),
                                       **({"project": str(one["project"])} if one.get("project") else {}),
                                       "associations": [str(a)[:40] for a in (one.get("associations") or [])][:8],
                                       "parts": [str(p)[:120] for p in (one.get("parts") or [])][:10],
                                       "fill": [str(k) for k in (one.get("fill") or []) if str(k) in ITEM_KINDS][:8],
                                       "at": at[:10]}
            for one in [x for x in (said.get("merge") or []) if isinstance(x, dict)][:MOST_MERGED]:
                self._merge(world, one, at)
            by_id = {one["id"]: one for one in world["zones"]}
            for one in [x for x in (said.get("enlarge") or []) if isinstance(x, dict)][:MOST_ENLARGED]:
                if str(one.get("zone") or "") in by_id:
                    self._enlarge(world, by_id[str(one["zone"])], str(one.get("why") or ""), at)
            pictures = {str(one["id"]): one for one in offered if one.get("id")}
            for one in (said.get("items") or [])[:MOST_NEW_ITEMS]:
                kind = str(one.get("kind") or "")
                if kind not in ITEM_KINDS:
                    continue
                where = str(one.get("zone") or "")
                zone = next((z for z in world["zones"] if z["id"] == where), None) or by_name.get(where.lower())
                if zone is None:
                    continue
                if self.KEEPSAKE_WAY and not keepsakes.hold_plain(
                        [one], lambda k: ITEM_KINDS.get(k) or {}, [i for i in world["items"] if i["zone"] == zone["id"]],
                        not indoors(zone)):
                    continue                           # only its bare structure, a few (2026-11-24)
                picture_id = str(one.get("picture") or "")
                if picture_id in pictures and not self._picture_fits(world, zone, pictures[picture_id].get("path")):
                    continue                           # that picture, or one alike, is shown already
                pixels = None
                if ITEM_KINDS[kind].get("pixels"):
                    pixels = drawn_pixels(one.get("pixels"), *ITEM_KINDS[kind]["pixels"])
                    if pixels is None:
                        continue                       # drawn by the agent, or not made
                item = self._add_item(world, zone, one, at)
                if item is None:
                    continue
                self._mark_card(item, self._card_named(str(one.get("card") or "")))
                if days:
                    item["days"] = [days[0][:10], days[1][:10]]       # the days it comes from
                if picture_id in pictures:                   # a cartoon thing on the map, their picture in its card
                    self._attach_shot(item, pictures[picture_id], picture_id)
                if pixels:
                    item["pixels"] = pixels
                if isinstance(one.get("find_picture"), str) and one["find_picture"].strip() and not item.get("picture"):
                    self._ask_to_find(item, zone, one["find_picture"])     # looked for (_find_pictures)
                items_added += 1
            self._decorate(world, said.get("decorate"), offered, by_name, at)
            if not closed:                              # a task's place and its ground: once there is a world outside
                self._fill_task_places(world, at, days)
                self._plots(world, at)
            for one in [x for x in (said.get("arrange") or []) if isinstance(x, dict)][:MOST_ARRANGED]:
                if self.KEEPSAKE_WAY and (one.get("pattern") == "picture" or keepsakes.structure_of(
                        str(one.get("kind") or ""), ITEM_KINDS.get(str(one.get("kind") or "")) or {}) != "scenery"):
                    continue                           # only what grows, in the keepsake way (2026-11-24)
                items_added += self._arrange(world, one, at)
            items_added += self._lay_story(world, said.get("story"), pictures, at)
            self._lay_regions(world, at)                 # only the lands opened now placed (2026-11-22)
            items_added += self._thicken(world, at)
            self._room_where_full(world, at)
            world["grown_at"] = at
            if days:
                world["caught_up"] = days[1]
            world["growths"].append({"at": at, "zones": zones_added, "items": items_added,
                                     "switched": switched, **({"what": str(switch.get("what") or "")[:200]} if switched else {}),
                                     **({"region": opened["id"]} if opened else {}),
                                     **({"days": [days[0][:10], days[1][:10]]} if days else {})})
            self.save(world)
            return {"zones": zones_added, "items": items_added, **({"region": opened["id"]} if opened else {})}

    #: FULL BY HOW CROWDED IT IS (the user, 2026-11-21: ""满"的判断改成看拥挤程度 ... 这个是对的，满要变" - a home of 69 things
    #: on 112 tiles was never "full" while one pot still fitted, so the model was never asked to make it larger): this
    #: share of its floor stood on, or no room left for a piece of furniture two tiles long.
    FULL_SHARE, FULL_FURNITURE = 0.6, "sofa"

    def _full(self, world: Dict[str, Any], zone: Dict[str, Any]) -> bool:
        """CROWDED, WHATEVER ITS SIZE (the user, 2026-11-26: "满了为什么要说已经长到最大尺寸才算，这个不符合逻辑吧" - a room
        of 8 x 8 crowded with keepsakes was never "full" for not being at its largest): FULL_SHARE of its floor stood on
        - each keepsake as it is seen, its glow round it (`_shown_tiles`); what hangs on a wall or lies under the rest
        not counted - or no room for FULL_FURNITURE, or none even for a small thing."""
        if self._place(world, zone, "plant") is None or self._place(world, zone, self.FULL_FURNITURE) is None:
            return True
        floor = self._floor_tiles(zone)
        if zone.get("great"):                            # a great ground: its open ground only, its places' not (2026-12-02)
            floor -= self._great_parts_tiles(world, zone)
        stood: set = set()
        for one in world["items"]:
            if one["zone"] != zone["id"]:
                continue
            kind = ITEM_KINDS.get(one.get("kind") or "", {})
            if kind.get("wall") or kind.get("hangs") or kind.get("under"):
                continue
            stood |= self._shown_tiles(one)
        return len(stood & floor if floor else stood) >= self.FULL_SHARE * max(1, len(floor) or zone["w"] * zone["h"])

    #: A KEEPSAKE AS IT IS SEEN (the user, 2026-11-26: "纪念物按照显示大小，不要overlap"): its glow reaches past its own
    #: tiles (api/web/play.js - a radius of three quarters of its side and more), so it is taken with a ring this wide
    #: round it - nothing else stands in it, no other keepsake's ring meets it, and a room's crowding counts it.
    KEEPSAKE_RING = 1

    @staticmethod
    def _is_keepsake(one: Dict[str, Any]) -> bool:
        return one.get("kind") == "keepsake" or bool(one.get("keepsake"))

    def _shown_tiles(self, one: Dict[str, Any]) -> set:
        """The tiles a thing is SEEN over: its own - and, for a keepsake, its ring of KEEPSAKE_RING round them."""
        if not self._is_keepsake(one):
            return self._tiles_of(one)
        w, h = item_size(one)
        ring = self.KEEPSAKE_RING
        return {(x, y) for x in range(one["x"] - ring, one["x"] + w + ring)
                for y in range(one["y"] - ring, one["y"] + h + ring)}

    def _resize(self, world: Dict[str, Any], zone: Dict[str, Any], w: int, h: int,
                span: Optional[Tuple[int, int]] = None) -> bool:
        """A place made this size: where it stands if it fits there, else moved to the nearest room that holds it;
        its door anew. Whether it could be."""
        region = next((one for one in world["regions"] if one["id"] == zone.get("region")), world["regions"][0])
        others = [places.zone_rect(one) for one in world["zones"] if one["id"] != zone["id"]]
        here = places.find_spot(world, region, zone["kind"], w, h, (zone["x"], zone["y"]), zone["id"], others)
        b = places.bounds(region)
        r = places.footprint(zone["kind"], zone["x"], zone["y"], w, h)
        grown = [(o[0] - places.GAP, o[1] - places.GAP, o[2] + places.GAP, o[3] + places.GAP) for o in others]
        fits_land = r[0] >= b[0] and r[1] >= b[1] and r[2] <= b[2] and r[3] <= b[3] and not any(
            r[0] < g[2] and r[2] > g[0] and r[1] < g[3] and r[3] > g[1] for g in grown)
        # Where it stands, if it stays within its land's own outline (playplaces.within_shape) - or stood past it already
        # (laid before there was one: the world kept steady); else the nearest room that holds it; else where it stands
        # even past the outline - grown, rather than not at all.
        if fits_land and (places.within_shape(region, r) or not places.within_shape(region, places.zone_rect(zone))):
            spot = (zone["x"], zone["y"])
        elif here:
            spot = here
        elif fits_land:
            spot = (zone["x"], zone["y"])
        else:
            return False
        zone["x"], zone["y"], zone["w"], zone["h"] = spot[0], spot[1], w, h
        if span:
            zone["span"] = list(span)
        zone["door"] = zone["x"] + 1 + zone["w"] // 2
        return True

    def _move(self, world: Dict[str, Any], zone: Dict[str, Any], towards: Tuple[float, float],
              within: Optional[Tuple[int, int, int, int]] = None,
              keep_off: Optional[Tuple[int, int, int, int]] = None) -> bool:
        """A place moved, as it is, to the room nearest `towards` (inside `within`, off `keep_off`); its things with it.
        Whether it could be."""
        region = next((one for one in world["regions"] if one["id"] == zone.get("region")), world["regions"][0])
        others = [places.zone_rect(one) for one in world["zones"] if one["id"] != zone["id"]
                  and not (within and one.get("plot"))]
        if keep_off:
            others.append(keep_off)
        spot = places.find_spot(world, region, zone["kind"], zone["w"], zone["h"], towards, zone["id"], others, within)
        if spot is None:
            return False
        dx, dy = spot[0] - zone["x"], spot[1] - zone["y"]
        zone["x"], zone["y"] = spot
        zone["door"] = zone["x"] + 1 + zone["w"] // 2
        for one in world["items"]:
            if one["zone"] == zone["id"]:
                one["x"] += dx
                one["y"] += dy
        return True

    def _merge(self, world: Dict[str, Any], said: Dict[str, Any], at: str) -> Optional[Dict[str, Any]]:
        """PLACES MERGED (the user: "任务之后可以合并，规划成一个小镇或者大house这种"): a TOWN - a square of its name made in
        their middle, each moved to stand round it, nothing else changed; or a GREAT HOUSE - one building as large as
        they need, each of them a room of it (its name, why, task and days kept in "rooms"), every thing carried in and
        laid out again; the places merged gone, nothing in them lost. The new place, or None."""
        import math
        by_id = {one["id"]: one for one in world["zones"]}
        members = [by_id[str(z)] for z in (said.get("zones") or []) if str(z) in by_id]
        if len(members) < 2:
            return None
        region_id = members[0].get("region")
        members = [one for one in members if one.get("region") == region_id]
        if len(members) < 2:
            return None
        region = next((one for one in world["regions"] if one["id"] == region_id), world["regions"][-1])
        name = " ".join(str(said.get("name") or "").split())[:60] or " & ".join(one["name"] for one in members)[:60]
        why = str(said.get("why") or "")[:400]
        centres = [places.centre(places.zone_rect(one)) for one in members]
        middle = (sum(c[0] for c in centres) / len(centres), sum(c[1] for c in centres) / len(centres))
        days = [d for d in (places.lived(world, one) for one in members) if d]
        lived = [min(d[0] for d in days), max(d[1] for d in days)] if days else None
        if str(said.get("into")) == "house":
            indoor = [one for one in members if not ZONE_KINDS.get(one["kind"], {}).get("outdoor")]
            if len(indoor) < 2:
                return None
            span = (2, 1) if len(indoor) == 2 else (2, 2)
            house = self._add_zone(world, "home", name, why, at, region=region, towards=middle)
            if house is None:
                return None
            if not self._resize(world, house, *places.most_size(span, CELL_W, CELL_H, False), span):
                self._resize(world, house, *self._most(house))
            style = str(said.get("style") or "mansion")
            house["style"] = style if style in places.STYLES else "mansion"
            house["rooms"] = [{key: one.get(key) for key in ("name", "why", "task", "task_title", "days", "made", "kind")
                               if one.get(key)} for one in indoor]
            house["tasks"] = [one["task"] for one in indoor if one.get("task")]
            if lived:
                house["days"] = lived
            gone = {one["id"] for one in indoor}
            names = {one["id"]: one["name"] for one in indoor}
            for one in world["items"]:
                if one["zone"] in gone:
                    one["room"] = names[one["zone"]]      # which room it came from
                    one["zone"] = house["id"]
            world["zones"] = [one for one in world["zones"] if one["id"] not in gone]
            for one in world["zones"]:                    # a yard of a merged place: the house's now
                if one.get("grounds_of") in gone:
                    one["grounds_of"] = house["id"]
            self._relayout(world, house)
            house["grown"].append({"at": at, "what": f"made of {len(indoor)} places", "why": why[:300]})
            return house
        # A TOWN: its square in their middle, they round it.
        square = self._add_zone(world, "plaza", name, why, at, region=region, towards=middle)
        if square is None:
            return None
        square["town"] = [one["id"] for one in members]
        square["town_names"] = [one["name"] for one in members]
        if lived:
            square["days"] = lived
        sx, sy = places.centre(places.zone_rect(square))
        for n, one in enumerate(members):
            a = n / len(members) * 2 * math.pi
            self._move(world, one, (sx + math.cos(a) * 12, sy + math.sin(a) * 9))
            one["in_town"] = square["id"]
        return square

    # -- a project's plot -----------------------------------------------------------------------------------------------
    def _project_zones(self, world: Dict[str, Any], task: str) -> List[Dict[str, Any]]:
        """A project's places: its task's own, their grounds, its parts, and any place carrying its look (the same name
        on the floor, the same task title) - "WaterMelon" twice is one project."""
        mine = [z for z in world["zones"] if not z.get("plot") and (z.get("task") == task or z.get("part_of") == task)]
        names = {str(z.get("floor_text") or "").lower() for z in mine if z.get("floor_text")} | \
            {str(z.get("task_title") or "").lower() for z in mine if z.get("task_title")}
        names.discard("")
        ids = {z["id"] for z in mine}
        for z in world["zones"]:
            if z["id"] in ids or z.get("plot"):
                continue
            if z.get("grounds_of") in ids or str(z.get("floor_text") or "").lower() in names or \
                    (z.get("task_title") and str(z["task_title"]).lower() in names):
                mine.append(z)
                ids.add(z["id"])
        return mine

    def _plots(self, world: Dict[str, Any], at: str) -> None:
        """EACH IMPORTANT TASK'S GROUND: a plot as large as its hours (plot_size) round its places - in its region, the
        places beside it that are not its moved away to make room; wider than DISTRICT_PART of a region, a region of
        its own, a district - its places gathered into it, their things with them. A PROJECT OF SEVERAL TASKS IS ONE
        GROUND (the user: "给他们的空间是在一起的，分成好几块但是在一起"): one district for all of it, as many region cells
        as its blocks need, a block each, side by side."""
        info = getattr(self, "_important_info", {}) or {}
        book = world.get("tasks") or {}
        todo: Dict[str, float] = {task: float(one.get("weight") or 0) for task, one in info.items() if not one.get("small")}
        for task in list(todo):                        # the rest of its project, drawn before, gathered with it
            project = self._project_of(world, task)
            for other in (project or {}).get("tasks") or []:
                if other not in todo and float((book.get(other) or {}).get("minutes") or 0) >= TASK_MINUTES:
                    todo[other] = float(book[other]["minutes"])
        greats = {str(z.get("great")) for z in world["zones"] if z.get("great")}
        for task, minutes in sorted(todo.items(), key=lambda one: -one[1]):
            if minutes < TASK_MINUTES:
                continue
            if str((self._project_of(world, task) or {}).get("id") or "") in greats:
                continue                                 # one great ground (_great_grounds): no blocks laid for it
            mine = self._project_zones(world, task)
            main = next((z for z in mine if z.get("task") == task and not z.get("grounds_of") and not z.get("part_of")), None)
            if main is None:
                continue
            plot = next((z for z in world["zones"] if z.get("plot") and z.get("task") == task), None)
            w, h = plot_size(minutes)
            project = self._project_of(world, task)
            fellows = [t for t in (project or {}).get("tasks") or []
                       if float((book.get(t) or {}).get("minutes") or todo.get(t) or 0) >= TASK_MINUTES]
            together = len(fellows) >= 2
            home = next((r for r in world["regions"] if r["id"] == main.get("region")), world["regions"][-1])
            if together:
                region = self._district(world, project["id"], main, at, name=project.get("name") or "",
                                        area=sum(a * b for a, b in (plot_size(float((book.get(t) or {}).get("minutes")
                                                                                     or todo.get(t) or 0)) for t in fellows)))
            else:
                b = places.bounds(home)
                region = home
                if w > (b[2] - b[0]) * DISTRICT_PART or h > (b[3] - b[1]) * DISTRICT_PART:
                    region = self._district(world, task, main, at)
            if region is not home or region.get("district_of"):
                if region.get("district_of") in (task, (project or {}).get("id")):
                    if not together or task == max(fellows, key=lambda t: float((book.get(t) or {}).get("minutes") or todo.get(t) or 0)):
                        main["landmark"] = True        # a district's main place: its landmark, seen from afar
                b = places.bounds(region)
                w, h = min(w, b[2] - b[0] - 6), min(h, b[3] - b[1] - 6)
            if plot is not None and plot.get("region") == region["id"] and plot["w"] >= w and plot["h"] >= h:
                room = (main["x"] - 1, main["y"] - LANDMARK_ROOM, main["x"] + main["w"] + 3, main["y"]) \
                    if main.get("landmark") else None
                self._fill_plot(world, plot, main, at, keep_off=room)
                continue
            if together:
                rect = self._block_rect(world, region, plot, w, h, fellows, mine)
            elif plot is not None and plot.get("region") == region["id"]:
                rect = self._plot_rect(world, region, plot, w, h, mine)
            else:
                rect = self._plot_rect(world, region, main if main.get("region") == region["id"] else None, w, h, mine)
            if rect is None:
                continue
            if plot is None:
                plot = {"id": new_zone_id(world), "kind": "estate", "name": str(main["name"])[:60],
                        "why": f"All of {main['name']}, as large as the time you gave it.", "made": at, "plot": True,
                        "task": task, "task_title": main.get("task_title", ""), "span": [1, 1], "style": "",
                        "grown": [], "door": 0}
                if main.get("days"):
                    plot["days"] = list(main["days"])
                world["zones"].insert(0, plot)           # laid first: its places drawn over it
            else:
                plot["grown"].append({"at": at, "what": f"{plot.get('w')} x {plot.get('h')} -> {rect[2]} x {rect[3]}",
                                      "why": "more time given to it"})
            # GROWN MUCH (the user: "如果对原task影响比较大，可以调整原task内部的layout"): its inside laid again - its
            # places gathered afresh, not only those outside it.
            again = plot.get("laid_area") and rect[2] * rect[3] >= RELAY_INSIDE * float(plot["laid_area"])
            plot.update({"region": region["id"], "x": rect[0], "y": rect[1] - 1, "w": rect[2], "h": rect[3]})
            if again or not plot.get("laid_area"):
                plot["laid_area"] = rect[2] * rect[3]
            inside = (rect[0], rect[1], rect[0] + rect[2], rect[1] + rect[3])
            # ITS PLACES GATHERED INTO IT, THE LARGEST FIRST (2026-11-18: the main one put in its middle cut the plot
            # into strips too narrow for the next - a 34 x 14 studio found no room): the main one at its top, room
            # kept above it for its landmark; the rest drawn to its corners and edges, its middle left open for the
            # scenes that fill it.
            room = None
            left, top, right, bottom = inside
            slots = [(left, bottom), (right, bottom), (left, (top + bottom) / 2), (right, (top + bottom) / 2),
                     ((left + right) / 2, bottom), (left, top), (right, top)]
            n = 0
            for z in sorted(mine, key=lambda one: (one is not main, -(one["w"] * one["h"]))):
                zr = places.zone_rect(z)
                there = not again and z.get("region") == region["id"] and zr[0] >= inside[0] and zr[1] >= inside[1] \
                    and zr[2] <= inside[2] and zr[3] <= inside[3]
                if not there:
                    was = z.get("region")
                    z["region"] = region["id"]
                    if z is main:
                        towards = ((left + right) / 2,
                                   top + (LANDMARK_ROOM if main.get("landmark") else 0) + (zr[3] - zr[1]) / 2)
                    else:
                        towards = slots[n % len(slots)]
                        n += 1
                    if not self._move(world, z, towards, within=inside, keep_off=room):
                        z["region"] = was
                if z is main and main.get("landmark"):        # nothing stands where its landmark rises
                    room = (main["x"] - 1, main["y"] - LANDMARK_ROOM, main["x"] + main["w"] + 3, main["y"])
            self._fill_plot(world, plot, main, at, keep_off=room)

    def _follow(self, world: Dict[str, Any], lineage: Dict[str, Dict[str, Any]]) -> None:
        """AS THE TASKS WENT (heartbeat/states: a task's born_of). A task JOINED INTO another, or one of those another
        was MERGED FROM or CARRIED from: its places are that one's now (their old task kept as "was_tasks"), its days
        added to it, its ground let go - the one it joined grows to hold them (_plots, built on where it is). A task
        SPLIT FROM another: kept as split from it, so its land is laid beside its parent's (_lay_regions)."""
        into: Dict[str, str] = {}
        alive = lambda one: not (lineage.get(one) or {}).get("retired")
        for task, born in lineage.items():
            born = born or {}
            if born.get("joined_into") and alive(str(born["joined_into"])):
                into[task] = str(born["joined_into"])
            if born.get("kind") in ("merged from", "carried") and alive(task):
                for one in born.get("from") or []:
                    into.setdefault(str(one), task)

        def now_of(task: str) -> str:
            seen = set()
            while task in into and task not in seen and into[task] != task:
                seen.add(task)
                task = into[task]
            return task
        book = world.setdefault("tasks", {})
        for z in world["zones"]:
            task = str(z.get("task") or "")
            if task and now_of(task) != task:
                z.setdefault("was_tasks", []).append(task)
                z["task"] = now_of(task)
        # One ground a task: a joined one's let go, with what was laid on it.
        grounds: Dict[str, Dict[str, Any]] = {}
        gone = set()
        for z in sorted((z for z in world["zones"] if z.get("plot")), key=lambda z: -(z["w"] * z["h"])):
            if z["task"] in grounds:
                gone.add(z["id"])
            else:
                grounds[z["task"]] = z
        if gone:
            world["zones"] = [z for z in world["zones"] if z["id"] not in gone]
            world["items"] = [i for i in world["items"] if i.get("zone") not in gone]
        for task in list(book):
            final = now_of(task)
            if final != task:
                mine, theirs = book.pop(task), book.setdefault(final, {})
                days = dict(theirs.get("day_minutes") or {})
                for d, m in (mine.get("day_minutes") or {}).items():
                    days[d] = round(days.get(d, 0.0) + float(m), 1)
                theirs["day_minutes"] = {d: days[d] for d in sorted(days)[-DAYS_KEPT:]}
                theirs["days"] = sorted(theirs["day_minutes"])
                theirs["minutes"] = float(theirs.get("minutes") or 0) + float(mine.get("minutes") or 0)
        for project in world.get("projects") or []:
            project["tasks"] = list(dict.fromkeys(now_of(t) for t in project.get("tasks") or []))
        for task, born in lineage.items():
            if (born or {}).get("kind") == "split from" and (born.get("from") or []):
                parent = now_of(str(born["from"][0]))
                if parent != task:
                    book.setdefault(task, {})["split_from"] = parent

    def _order_by_time(self, world: Dict[str, Any], zone: Dict[str, Any], only: Optional[set] = None) -> int:
        """ITS WORK'S THINGS ALONG ONE WAY, IN TIME (the user, 2026-11-20: "这些数字完全没有顺序，还是要整体按照顺序aligned，
        这样比较好布置动线"): the room laid, its cards' things - standing on the floor - put in the order their cards were
        first worked on along the way from its door: the spots they stand on taken by how far they are walked from the
        door, the earliest card the nearest. Things change places only with things of their own size, so nothing is laid
        over another. ONLY (a room added to): those things alone, among their own spots - what stood there before stays
        where it stood (the user, 2026-11-22: "我觉得可以"). How many moved."""
        floor = self._floor_tiles(zone)
        if not floor:
            return 0
        cards: Dict[str, Tuple[str, int]] = {}
        for tree in (world.get("work_trees") or {}).values():
            for n, card in enumerate(tree or []):
                cards[str(card.get("id"))] = (str(card.get("first") or "9999"), n)
        mine = [i for i in world["items"] if i.get("zone") == zone["id"] and str(i.get("card") or "") in cards
                and not i.get("hang") and not i.get("on") and i.get("kind") != "piece"
                and (only is None or i.get("id") in only)]
        if len(mine) < 2:
            return 0
        # How far each floor tile is walked from the door (or the floor's bottom middle).
        xs = sorted({x for x, _y in floor})
        bottom = max(y for _x, y in floor)
        door = (int(zone.get("door") or xs[len(xs) // 2]), bottom) if self._has_door(zone) else (xs[len(xs) // 2], bottom)
        start = min(floor, key=lambda p: abs(p[0] - door[0]) + abs(p[1] - door[1]))
        far = {start: 0}
        queue = [start]
        while queue:
            x, y = queue.pop(0)
            for nxt in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if nxt in floor and nxt not in far:
                    far[nxt] = far[(x, y)] + 1
                    queue.append(nxt)
        moved = 0
        by_size: Dict[Tuple[int, int], List[Dict[str, Any]]] = {}
        for one in mine:
            by_size.setdefault(tuple(item_size(one)), []).append(one)
        for _size, ones in by_size.items():
            if len(ones) < 2:
                continue
            spots = sorted(((one["x"], one["y"]) for one in ones), key=lambda p: (far.get(p, 9999), p[1], p[0]))
            ordered = sorted(ones, key=lambda one: cards[str(one["card"])])
            for one, (x, y) in zip(ordered, spots):
                if (one["x"], one["y"]) != (x, y):
                    one["x"], one["y"] = x, y
                    moved += 1
        return moved

    #: How alike a place's words and a task's must be to tie them (TASK_TIE_LEAST of the place's words found in the task's).
    TASK_TIE_LEAST = 0.34

    def _task_by_words(self, world: Dict[str, Any], text: str) -> str:
        """The task a place's words are of: each task's title, summary and cards' titles against the place's name and
        why - words in English, pairs of characters in Chinese; the best, when enough of the place's are there. ""."""
        def marks(value: Any) -> set:
            value = str(value or "").lower()
            words = {one for one in re.findall(r"[a-z][a-z0-9]{2,}", value)
                     if one not in {"the", "and", "for", "with", "its", "their", "this", "that", "where", "what"}}
            for run in re.findall(r"[\u3400-\u9fff]+", value):
                words |= {run[k:k + 2] for k in range(len(run) - 1)}
            return words
        mine = marks(text)
        if not mine:
            return ""
        trees = world.get("work_trees") or {}
        best, best_score = "", 0.0
        for task, info in (getattr(self, "_important_info", {}) or {}).items():
            theirs = marks(" ".join([str(info.get("title") or ""), str(info.get("summary") or "")]
                                    + [str(c.get("title") or "") for c in trees.get(str(task)) or []]))
            score = len(mine & theirs) / len(mine)
            if score > best_score:
                best, best_score = str(task), score
        return best if best_score >= self.TASK_TIE_LEAST else ""

    def _project_of(self, world: Dict[str, Any], task: str) -> Optional[Dict[str, Any]]:
        return next((p for p in world.get("projects") or [] if task in (p.get("tasks") or [])), None)

    def _district(self, world: Dict[str, Any], owner: str, main: Dict[str, Any], at: str, name: str = "",
                  area: int = 0) -> Dict[str, Any]:
        """A project grown larger than a region can hold it - or of several tasks: a region of its own beside the
        others, its land the same as where it began, named for it; spread over as many region cells as its ground
        needs (SPREAD_MOST each way), so a great project is great on the map too."""
        region = next((r for r in world["regions"] if r.get("district_of") == owner), None)
        if region is None:
            home = next((r for r in world["regions"] if r["id"] == main.get("region")), world["regions"][-1])
            style = {key: home.get(key) for key in regions.SETTINGS if home.get(key)}
            # ITS THEME THE SAME AS WHERE IT BEGAN (the user, 2026-11-20: "新的土地沿用当前主题"): the land's scene, weather,
            # look, edges, animals, road, music and the feeling it was opened from - kept as they are there.
            style.update({key: copy.deepcopy(home[key]) for key in DISTRICT_THEME if home.get(key)})
            style["landmark"] = ""                      # its project is its landmark: no square kept in its middle
            region = regions.open_region(world, style, (name or str(main.get("task_title") or main["name"]))[:60],
                                         f"{name or main['name']} grew too large for where it stood.", at, None, CELL_W, CELL_H)
            region["district_of"] = owner
        if name:
            region["name"] = name[:60]
        if area:
            b = places.bounds({**region, "spread": [1, 1]})
            one = (b[2] - b[0]) * (b[3] - b[1])
            cells = max(1, math.ceil(area * 1.15 / one))                 # a little room between its blocks
            sx = min(SPREAD_MOST, max(1, math.ceil(math.sqrt(cells))))
            sy = min(SPREAD_MOST, max(1, math.ceil(cells / sx)))
            if [sx, sy] != list(regions.spread_of(region)):
                self._spread(world, region, sx, sy)
        return region

    def _widen_land(self, world: Dict[str, Any], region: Dict[str, Any]) -> bool:
        """A FULL LAND GROWN WIDER, NOT LEFT (the user, 2026-11-24: "我某段时间都在做某个的开发，然后这个land就会越来越大，
        但不是新land"): one region cell more, across or else down, over free ground only (_spread - never over another
        land, nothing moved), SPREAD_MOST each way. Whether it grew; the starting village never (it is left)."""
        if region.get("starter") or region.get("closed") or region.get("apart"):
            return False
        sx, sy = regions.spread_of(region)
        for want in ((sx + 1, sy), (sx, sy + 1)):
            if max(want) > SPREAD_MOST:
                continue
            self._spread(world, region, *want)
            if regions.spread_of(region) != (sx, sy):
                log.info("a full land grew wider: %s, now %d x %d", region.get("name"), *regions.spread_of(region))
                return True
        return False

    def _spread(self, world: Dict[str, Any], region: Dict[str, Any], sx: int, sy: int) -> None:
        """A LAND SPREAD OVER MORE REGION CELLS - NEVER OVER ANOTHER'S, NEVER MOVED (the user, 2026-11-22: "我觉得可以" - a
        district grown onto its neighbours was placed again, its places with it): with nothing on it yet, it takes the
        spread asked, on the free cell nearest it where that fits (regions.cell_for); with places on it, it spreads only
        right and down over free cells (as asked, else across, else down), never smaller; else it stays as it is."""
        now = regions.spread_of(region)
        if not any(z.get("region") == region["id"] for z in world["zones"]):
            region["spread"] = [sx, sy]
            if not regions.spread_fits(world, region, tuple(region["cell"]), (sx, sy)):
                cell = regions.cell_for(world, region, (sx, sy))
                if cell is not None:
                    self._shift_region(world, region, cell)       # nothing on it: no place moved
            return
        for want in ((sx, sy), (sx, now[1]), (now[0], sy)):
            want = (max(want[0], now[0]), max(want[1], now[1]))
            if want != now and regions.spread_fits(world, region, tuple(region["cell"]), want):
                region["spread"] = list(want)
                return
        log.info("a land could not spread further without standing over another's: %s, kept %d x %d",
                 region.get("name"), now[0], now[1])

    def _block_rect(self, world: Dict[str, Any], region: Dict[str, Any], plot: Optional[Dict[str, Any]], w: int, h: int,
                    fellows: List[str], mine: List[Dict[str, Any]]) -> Optional[Tuple[int, int, int, int]]:
        """A block of a project in its district: beside its project's other blocks, never over one; the first, the
        largest, from the district's upper left (in its middle it left strips too narrow for the next)."""
        b = places.bounds(region)
        theirs = [places.zone_rect(z) for z in world["zones"] if z.get("plot") and z is not plot and z.get("region") == region["id"]]
        own = [r for z, r in ((z, places.zone_rect(z)) for z in world["zones"] if z.get("plot") and z is not plot
                              and z.get("region") == region["id"]) if z.get("task") in fellows]
        tx, ty = (sum((r[0] + r[2]) / 2 for r in own) / len(own), sum((r[1] + r[3]) / 2 for r in own) / len(own)) if own \
            else (b[0] + 2 + w / 2, b[1] + 2 + h / 2)
        spots = [(x, y) for y in range(b[1] + 2, b[3] - h - 1, 2) for x in range(b[0] + 2, b[2] - w - 1, 2)]
        spots.sort(key=lambda p: ((p[0] + w / 2 - tx) ** 2 + (p[1] + h / 2 - ty) ** 2, p))
        for x, y in spots:
            if any(r[0] < x + w + 3 and r[2] > x - 3 and r[1] < y + h + 3 and r[3] > y - 3 for r in theirs):
                continue
            got = self._plot_rect(world, region, {"kind": "estate", "x": x, "y": y - 1, "w": w, "h": h}, w, h, mine)
            if got is not None:
                return got
        return None

    # -- THE SHAPE OF THE USER'S DAYS -----------------------------------------------------------------------------
    def _lay_regions(self, world: Dict[str, Any], at: Optional[str] = None) -> None:
        """THE WORLD LAID AS THE USER'S DAYS ARE - A WEIGHTED LAYOUT (the user: "layout整体应该反映你的daily activity
        structure"; "connection的weight是两个project overlap时间除以max(各自的work时间)"): each land as heavy as the time
        of its tasks; two tied by the time they were worked on the same days (each day the less of the two) over the
        larger of their whole times. In each area its middle - the heaviest when it was first laid - stays (a steady
        world: "世界稳定一点"); A LAND ONCE THERE IS NEVER MOVED (the user, 2026-11-22: "我觉得可以" - a land grown onto
        another's was placed again, its places with it): every land laid before, or opened before this growth (`at`:
        the growth's time - a land opened at it is new), keeps its cell, its area and its road; only a NEW one is
        placed - at the free edge beside those it is tied to, where it is nearest them, ringing the middle - and
        joined by its road to the land beside it it is most tied to (a tree from the middle). A NEW PROJECT TIED TO
        NOTHING THERE STARTS AN AREA OF ITS OWN, its middle ("B在另一个地区形成中心"), reached by the gates; a new land
        tied more to another area goes there. Two lands worked on the same days enough get a line between them
        ("通勤公交车，火车"). Lands apart stay. A new land's places and things move with it."""
        # New: not laid yet, and opened in this growth (any not laid, when no growth is said).
        new = lambda r, _at=at: not r.get("laid") and (_at is None or str(r.get("made") or "") == _at)   # noqa: E731
        book = world.get("tasks") or {}
        if not book or len(world.get("regions") or []) < 2:
            return
        in_region: Dict[str, List[str]] = {}
        seen = set()
        for z in world["zones"]:
            task = str(z.get("task") or "")
            if task and task not in seen and not z.get("plot") and not z.get("grounds_of") and not z.get("part_of"):
                seen.add(task)
                in_region.setdefault(str(z.get("region")), []).append(task)
        # Each land's time by day (its tasks' together), and in all.
        by_day: Dict[str, Dict[str, float]] = {}
        for r in world["regions"]:
            days: Dict[str, float] = {}
            for task in in_region.get(r["id"], []):
                one = book.get(task) or {}
                minutes = one.get("day_minutes") or {}
                if not minutes and one.get("days"):        # kept before its minutes by day: its time spread evenly
                    each = float(one.get("minutes") or 0) / max(1, len(one["days"]))
                    minutes = {d: each for d in one["days"]}
                for d, m in minutes.items():
                    days[d] = days.get(d, 0.0) + float(m)
            by_day[r["id"]] = days
        weight = {r["id"]: sum(float((book.get(t) or {}).get("minutes") or 0) for t in in_region.get(r["id"], []))
                  for r in world["regions"]}
        tie_cache: Dict[Tuple[str, str], float] = {}

        def tie(a: str, b: str) -> float:
            key = (a, b) if a < b else (b, a)
            if key not in tie_cache:
                da, db = by_day.get(a, {}), by_day.get(b, {})
                both = sum(min(m, db[d]) for d, m in da.items() if d in db)
                tied = both / max(1.0, sum(da.values()), sum(db.values())) if both else 0.0
                # SPLIT OUT OF IT: beside its parent's land, whatever their days.
                parents = {(book.get(t) or {}).get("split_from") for t in in_region.get(a, [])} | \
                    {(book.get(t) or {}).get("split_from") for t in in_region.get(b, [])}
                if set(in_region.get(a, [])) & parents or set(in_region.get(b, [])) & parents:
                    tied = max(tied, SPLIT_TIE)
                tie_cache[key] = tied
            return tie_cache[key]

        def middle(cell: Tuple[int, int], region: Dict[str, Any]) -> Tuple[float, float]:
            sx, sy = regions.spread_of(region)
            return cell[0] + (sx - 1) / 2, cell[1] + (sy - 1) / 2

        # A NEW LAND'S AREA: the one it is most tied to; tied to none, a project of its own starts an area apart.
        middles = world.setdefault("middles", {})
        for region in world["regions"]:
            if region.get("laid") or region.get("apart") or region.get("starter") or region.get("travel") \
                    or not new(region):
                continue                                 # put down before: its area as it is
            ties: Dict[str, float] = {}
            for other in world["regions"]:
                if other is not region and other.get("laid") and not other.get("apart"):
                    ties[regions.area_of(other)] = ties.get(regions.area_of(other), 0.0) + tie(region["id"], other["id"])
            for full in [a for a in ties if a != regions.area_of(region) and
                         regions.area_cells(world, a) + len(regions.cells_of(region)) > regions.AREA_REGIONS]:
                ties.pop(full)                           # a full area takes no more: the map kept small
            best = max(ties, key=lambda a: ties[a]) if ties else None
            if best is not None and ties[best] > 0:
                if best != regions.area_of(region):
                    region["area"] = best
            elif ties and region.get("district_of") and weight[region["id"]] >= TASK_MINUTES:
                area = f"a{1 + max(int(regions.area_of(r)[1:] or 1) for r in world['regions'])}"
                region["area"], region["from"] = area, None
                middles[area] = region["id"]
                taken = {c for r in world["regions"] if r is not region for c in regions.cells_of(r)}
                cell = next(c for c in regions.region_cells(len(taken) * 9 + 60)
                            if not any((c[0] + dx, c[1] + dy) in taken for dx in range(-1, regions.spread_of(region)[0] + 1)
                                       for dy in range(-1, regions.spread_of(region)[1] + 1)))
                self._shift_region(world, region, cell)
        commutes = []
        for area in dict.fromkeys(regions.area_of(r) for r in world["regions"]):
            mine = [r for r in world["regions"] if regions.area_of(r) == area and not r.get("apart")]
            if not mine:
                continue
            ids = {r["id"] for r in mine}
            by_id = {r["id"]: r for r in mine}
            order = {r["id"]: n for n, r in enumerate(mine)}
            others = {c for r in world["regions"] if r["id"] not in ids for c in regions.cells_of(r)}
            near_others = {(x + dx, y + dy) for x, y in others for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
            # Its middle: kept; else the heaviest of the lands there before (a new one only in a new area).
            centre = by_id.get(str(middles.get(area) or "")) or max([r for r in mine if not new(r)] or mine,
                                                                    key=lambda r: (weight[r["id"]], -order[r["id"]]))
            middles[area] = centre["id"]
            if centre.get("from") and new(centre):
                centre["from"] = None                    # the middle: the others' roads come to it
            placed: Dict[str, Tuple[int, int]] = {centre["id"]: tuple(centre["cell"])}
            taken = set(regions.cells_of(centre))
            for r in sorted(mine, key=lambda r: order[r["id"]]):
                if r is centre or new(r):
                    continue
                cells = set(regions.cells_of(r))
                if cells & taken:                        # where it is all the same: never placed again
                    log.info("a land stands over another's cells, left where it is: %s", r.get("name"))
                placed[r["id"]] = tuple(r["cell"])
                taken |= cells
            hub = middle(tuple(centre["cell"]), centre)
            strongest = max([tie(a["id"], b["id"]) for a in mine for b in mine if a["id"] < b["id"]] + [1e-6])
            rest = [r for r in mine if r["id"] not in placed]
            while rest:
                region = max(rest, key=lambda r: (sum(tie(r["id"], s) for s in placed), weight[r["id"]], -order[r["id"]]))
                rest.remove(region)
                sx, sy = regions.spread_of(region)
                spots = {(x + dx - i, y + dy - j) for x, y in taken for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                         for i in range(sx) for j in range(sy)}
                best = None
                for spot in sorted(spots):
                    cells = {(spot[0] + i, spot[1] + j) for j in range(sy) for i in range(sx)}
                    if cells & taken or cells & near_others:
                        continue
                    here = middle(spot, region)
                    # Drawn to what it is tied to, as strongly as the tie (the strongest counting 1), held round the
                    # middle, and to the side less crowded - so the lands ring the main one rather than trail off.
                    pull = sum(tie(region["id"], s) / max(1.0, math.dist(here, middle(at, by_id[s])))
                               for s, at in placed.items()) / strongest
                    crowd = sum(1 for s, at in placed.items() if math.dist(here, middle(at, by_id[s])) < 1.6)
                    score = (pull - 0.35 * math.dist(here, hub) - 0.15 * crowd, -math.dist(here, hub))
                    if best is None or score > best[0]:
                        best = (score, spot, cells)
                if best is None:
                    continue
                _, spot, cells = best
                beside = [s for s, at in placed.items() if any(max(abs(c[0] - d[0]), abs(c[1] - d[1])) <= 1 for c in cells
                                                               for d in regions.cells_of({**by_id[s], "cell": list(at)}))]
                region["from"] = max(beside or placed, key=lambda s: (tie(region["id"], s),
                                                                      -math.dist(middle(spot, region), middle(placed[s], by_id[s]))))
                placed[region["id"]] = spot
                taken |= cells
            for rid, cell in placed.items():
                self._shift_region(world, by_id[rid], cell)
                by_id[rid]["laid"] = True
            # A COMMUTE: two lands tied enough, on enough days the same.
            pairs = sorted(((tie(a, b), a, b) for a in ids for b in ids if a < b), reverse=True)
            commutes += [{"from": a, "to": b, "tie": round(w, 3),
                          "days": len(set(by_day[a]) & set(by_day[b]))} for w, a, b in pairs
                         if w >= COMMUTE_TIE and len(set(by_day[a]) & set(by_day[b])) >= COMMUTE_DAYS][:COMMUTES_MOST]
        world["commutes"] = commutes[:COMMUTES_MOST * 2]

    def _shift_region(self, world: Dict[str, Any], region: Dict[str, Any], cell: Tuple[int, int]) -> None:
        """A region to another cell of the grid: its places and their things with it, as they stand."""
        ox, oy = regions.origin(cell, CELL_W, CELL_H)
        dx, dy = ox - region["ox"], oy - region["oy"]
        region.update({"cell": list(cell), "ox": ox, "oy": oy})
        if not dx and not dy:
            return
        ids = set()
        for z in world["zones"]:
            if z.get("region") != region["id"]:
                continue
            z["x"] += dx
            z["y"] += dy
            if not z.get("plot") and isinstance(z.get("door"), (int, float)):
                z["door"] += dx
            if z.get("keep_off"):
                k = z["keep_off"]
                z["keep_off"] = [k[0] + dx, k[1] + dy, k[2] + dx, k[3] + dy]
            ids.add(z["id"])
        for one in world["items"]:
            if one.get("zone") in ids:
                one["x"] += dx
                one["y"] += dy

    def _plot_rect(self, world: Dict[str, Any], region: Dict[str, Any], around: Optional[Dict[str, Any]], w: int, h: int,
                   mine: List[Dict[str, Any]]) -> Optional[Tuple[int, int, int, int]]:
        """Where a plot of w x h goes: round `around` (its main place) if given, else the region's heart; within the
        region; the places in the way that are not its own moved off it (the user: "把原来在旁边的没那么相关的其它区域
        移走"). (x, top, w, h), or None when it cannot be."""
        b = places.bounds(region)
        cx, cy = places.centre(places.zone_rect(around)) if around else places.heart(world, region)
        x = int(min(max(b[0], cx - w / 2), b[2] - w))
        y = int(min(max(b[1], cy - h / 2), b[3] - h))
        if x < b[0] or y < b[1]:
            return None
        rect = (x, y, x + w, y + h)
        ids = {z["id"] for z in mine}
        for z in list(world["zones"]):
            if z["id"] in ids or z.get("plot") and z.get("task") in {m.get("task") for m in mine}:
                continue
            if z.get("region") != region["id"]:
                continue
            zr = places.zone_rect(z)
            if zr[0] < rect[2] + places.GAP and zr[2] > rect[0] - places.GAP and zr[1] < rect[3] + places.GAP and zr[3] > rect[1] - places.GAP:
                if z.get("plot"):                         # another project's ground: this one stops short of it
                    return None
                zx, zy = places.centre(zr)
                away = (zx + (zx - (x + w / 2)) * 1.5, zy + (zy - (y + h / 2)) * 1.5)
                if self._move(world, z, away, keep_off=rect):
                    z.setdefault("grown", []).append({"at": "", "what": "moved aside", "why": "to make room for a project beside it"})
        return x, y, w, h

    def _add_in_plot(self, world: Dict[str, Any], plot: Dict[str, Any], kind: str, name: str, why: str,
                     at: str) -> Optional[Dict[str, Any]]:
        """A part of a project, stood inside its plot."""
        region = next((r for r in world["regions"] if r["id"] == plot.get("region")), world["regions"][-1])
        inside = (plot["x"], plot["y"] + 1, plot["x"] + plot["w"], plot["y"] + 1 + plot["h"])
        outdoor = bool(ZONE_KINDS.get(kind, {}).get("outdoor"))
        w, h = places.FIRST_OUTDOOR if outdoor else places.FIRST_INDOOR
        ident = new_zone_id(world)
        others = [places.zone_rect(one) for one in world["zones"] if not one.get("plot")]
        spot = places.find_spot(world, region, kind, w, h, places.centre(inside), ident, others, inside)
        if spot is None:
            return None
        zone = {"id": ident, "kind": kind, "name": name[:60], "why": why[:400], "made": at, "region": region["id"],
                "span": [1, 1], "style": FIRST_STYLE.get(kind, ""), "x": spot[0], "y": spot[1], "w": w, "h": h,
                "grown": [], "door": spot[0] + 1 + w // 2}
        world["zones"].append(zone)
        return zone

    def _fill_plot(self, world: Dict[str, Any], plot: Dict[str, Any], main: Dict[str, Any], at: str,
                   keep_off: Optional[Tuple[int, int, int, int]] = None) -> int:
        """A plot's open ground is the model's to arrange (_arrange) - nothing scattered by the code (the user: "模型不要随即
        摆"); only where its landmark rises is kept, for what is arranged later."""
        plot["keep_off"] = list(keep_off) if keep_off else []
        return 0

    def _blocked_in(self, world: Dict[str, Any], plot: Optional[Dict[str, Any]] = None) -> set:
        """Every tile taken: each place (a step round it) but the plot itself, each thing (a step round it), and the
        room kept for a landmark."""
        blocked = set()
        for z in world["zones"]:
            if plot is not None and z is plot:
                continue
            zr = places.zone_rect(z)
            blocked |= {(x, y) for x in range(zr[0] - 1, zr[2] + 1) for y in range(zr[1] - 1, zr[3] + 1)}
        for one in world["items"]:
            sw, sh = item_size(one)
            blocked |= {(one["x"] + dx, one["y"] + dy) for dx in range(-1, sw + 1) for dy in range(-1, sh + 1)}
        room = (plot or {}).get("keep_off") or []
        if room:
            blocked |= {(x, y) for x in range(room[0], room[2]) for y in range(room[1], room[3])}
        return blocked

    def _open_ground(self, world: Dict[str, Any], task: str) -> int:
        plot = next((z for z in world["zones"] if z.get("plot") and z.get("task") == task), None)
        if plot is None:
            return 0
        blocked = self._blocked_in(world, plot)
        left, top = plot["x"], plot["y"] + 1
        return sum(1 for y in range(top + 1, top + plot["h"] - 1) for x in range(left + 1, left + plot["w"] - 1)
                   if (x, y) not in blocked)

    def _arrange(self, world: Dict[str, Any], said: Dict[str, Any], at: str) -> int:
        """MANY OF ONE THING, ONE DESIGN (the user: "一个物品可以是多个，比如摆多张床，本质对应的是一个理由"): "count" of
        "kind" laid by "pattern" - in rows, a grid, a line, a ring, along the border, a cluster - in the part of the
        plot or the room "where" says, each on free ground, all of one group with one reason. How many were laid."""
        import math
        if str(said.get("pattern") or "") == "picture":
            return self._lay_picture(world, said, at)
        kind = str(said.get("kind") or "")
        if kind not in ITEM_KINDS or ITEM_KINDS[kind].get("wall") or alive(kind):
            return 0
        by_id = {z["id"]: z for z in world["zones"]}
        zone = by_id.get(str(said.get("zone") or "")) or next(
            (z for z in world["zones"] if z.get("plot") and z.get("task") == str(said.get("task") or "")), None)
        if zone is None:
            return 0
        if zone.get("plot"):
            left, top, w, h = zone["x"] + 1, zone["y"] + 2, zone["w"] - 2, zone["h"] - 2
        else:
            left, top, w, h = self.floor_of(zone)
        where = str(said.get("where") or "middle")
        if where.startswith("around:") and where[7:] in by_id:
            r = places.zone_rect(by_id[where[7:]])
            area = (max(left, r[0] - 4), max(top, r[1] - 4), min(left + w, r[2] + 4), min(top + h, r[3] + 4))
        else:
            third_w, third_h = max(3, w // 3), max(3, h // 3)
            area = {"north": (left, top, left + w, top + third_h), "south": (left, top + h - third_h, left + w, top + h),
                    "west": (left, top, left + third_w, top + h), "east": (left + w - third_w, top, left + w, top + h)}.get(
                where, (left + w // 4, top + h // 4, left + w - w // 4, top + h - h // 4))
        x0, y0, x1, y1 = area
        try:
            scale = max(1, min(SCALE_MOST, int(said.get("scale") or 1)))
        except (TypeError, ValueError):
            scale = 1
        if indoors(zone):                                # a room's things at their own size, always
            scale = 1
        sw, sh = item_size({"kind": kind, "scale": scale, "picture": said.get("picture")})
        principle = str(said.get("principle") or "")
        count = max(1, min(ARRANGED_MOST, int(said.get("count") or 1)))
        pattern = str(said.get("pattern") or "rows")
        pattern = pattern if pattern in PATTERNS else "rows"
        step_x, step_y = sw + 1, sh + (1 if pattern in ("grid", "cluster") else 2)
        spots: List[Tuple[int, int]] = []
        if pattern in ("rows", "grid"):
            spots = [(x, y) for y in range(y0, y1 - sh + 1, step_y) for x in range(x0, x1 - sw + 1, step_x)]
        elif pattern == "line":
            mid = (y0 + y1) // 2
            spots = [(x, mid) for x in range(x0, x1 - sw + 1, step_x)]
        elif pattern in ("ring", "border"):
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            rx, ry = max(2, (x1 - x0) / 2 - 1), max(2, (y1 - y0) / 2 - 1)
            if pattern == "border":
                spots = [(x, y0) for x in range(x0, x1 - sw + 1, step_x)] + [(x1 - sw, y) for y in range(y0, y1 - sh + 1, step_y)] + \
                        [(x, y1 - sh) for x in range(x1 - sw, x0 - 1, -step_x)] + [(x0, y) for y in range(y1 - sh, y0 - 1, -step_y)]
            else:
                around = max(4, int(2 * math.pi * min(rx, ry) / max(sw, sh) / 1.5))
                spots = [(int(round(cx + rx * math.cos(2 * math.pi * k / around))), int(round(cy + ry * math.sin(2 * math.pi * k / around))))
                         for k in range(around)]
        else:                                          # a cluster: from its middle outwards
            cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
            spots = sorted(((x, y) for y in range(y0, y1 - sh + 1, step_y) for x in range(x0, x1 - sw + 1, step_x)),
                           key=lambda p: (p[0] - cx) ** 2 + (p[1] - cy) ** 2)
        blocked = self._blocked_in(world, zone if zone.get("plot") else None)
        if not zone.get("plot"):                       # in a room: its walls, its door's way, its things
            blocked = {(x, y) for one in world["items"] if one["zone"] == zone["id"]
                       for (x, y) in self._tiles_of(one)} | places.inner_walls(zone)
        group = f"g{sum(1 for one in world['items'] if one.get('group')) + len(world['items'])}"
        name = " ".join(str(said.get("name") or "").split())[:60]
        why = str(said.get("why") or "")[:500]
        laid = 0
        for x, y in spots:
            if laid >= count:
                break
            tiles = {(x + dx, y + dy) for dx in range(sw) for dy in range(sh)}
            if tiles & blocked or x < left or y < top or x + sw > left + w or y + sh > top + h:
                continue
            world["items"].append({"id": new_item_id(world), "zone": zone["id"], "kind": kind, "x": x, "y": y,
                                   "name": name, "why": why, "from": "", "made": at, "picture": "", "group": group,
                                   **({"scale": scale} if scale > 1 else {}),
                                   **({"principle": principle} if principle in PRINCIPLES else {})})
            blocked |={(x + dx, y + dy) for dx in range(-1, sw + 1) for dy in range(-1, sh + 1)} if pattern != "rows" else tiles
            laid += 1
        return laid

    def _lay_picture(self, world: Dict[str, Any], said: Dict[str, Any], at: str) -> int:
        """A PICTURE LAID IN THINGS: its rows of letters, each a material - a kind of thing (one tile each) or paint on
        the ground ("#rrggbb") - laid from the top left of where "where" puts it (in the plot's middle by default),
        whole or not at all where taken; one group, one reason. How many tiles were laid."""
        picture = said.get("picture") if isinstance(said.get("picture"), dict) else {}
        rows = [str(r)[:PICTURE_SIDE] for r in (picture.get("rows") or [])][:PICTURE_SIDE]
        legend = {}
        for letter, what in (picture.get("legend") or {}).items():
            what = str(what or "")
            if len(str(letter)) != 1 or str(letter) == ".":
                continue
            if re.fullmatch(r"#[0-9a-fA-F]{6}", what):
                legend[str(letter)] = ("paint", what.lower())
            elif what in ITEM_KINDS and not ITEM_KINDS[what].get("wall") and ITEM_KINDS[what]["size"] == (1, 1)                     and not alive(what):
                legend[str(letter)] = (what, "")
        if not rows or not legend:
            return 0
        by_id = {z["id"]: z for z in world["zones"]}
        zone = by_id.get(str(said.get("zone") or "")) or next(
            (z for z in world["zones"] if z.get("plot") and z.get("task") == str(said.get("task") or "")), None)
        if zone is None:
            return 0
        if zone.get("plot"):
            left, top, w, h = zone["x"] + 1, zone["y"] + 2, zone["w"] - 2, zone["h"] - 2
        else:
            left, top, w, h = self.floor_of(zone)
        pw_, ph_ = max(len(r) for r in rows), len(rows)
        if pw_ > w or ph_ > h:
            return 0                                   # too large for its ground: not laid cut short
        where = str(said.get("where") or "middle")
        x0 = {"west": left, "east": left + w - pw_}.get(where, left + (w - pw_) // 2)
        y0 = {"north": top, "south": top + h - ph_}.get(where, top + (h - ph_) // 2)
        if where.startswith("around:") and where[7:] in by_id:
            r = places.zone_rect(by_id[where[7:]])
            x0 = int(min(max(left, (r[0] + r[2]) / 2 - pw_ / 2), left + w - pw_))
            y0 = int(min(max(top, r[3] + 1), top + h - ph_))
        blocked = self._blocked_in(world, zone if zone.get("plot") else None)
        tiles = [(x0 + cx, y0 + cy, legend[ch]) for cy, row in enumerate(rows) for cx, ch in enumerate(row) if ch in legend]
        tiles = tiles[:PICTURE_MOST]
        # Its things kept off what stands there; its paint goes under all but buildings.
        clear = [(x, y, one) for x, y, one in tiles if (x, y) not in blocked or one[0] == "paint"]
        if len(clear) < len(tiles) * 0.9:
            return 0                                   # most of it would be broken: not laid at all
        group = f"g{sum(1 for one in world['items'] if one.get('group')) + len(world['items'])}"
        name = " ".join(str(said.get("name") or "").split())[:60]
        why = str(said.get("why") or "")[:500]
        for x, y, (kind, colour) in clear:
            world["items"].append({"id": new_item_id(world), "zone": zone["id"], "kind": kind, "x": x, "y": y,
                                   "name": name, "why": why, "from": "", "made": at, "picture": "", "group": group,
                                   **({"colour": colour} if colour else {})})
        return len(clear)

    @staticmethod
    def _tiles_of(one: Dict[str, Any]) -> set:
        sw, sh = item_size(one)
        return {(one["x"] + dx, one["y"] + dy) for dx in range(sw) for dy in range(sh)}

    def _floor_tiles(self, zone: Dict[str, Any]) -> set:
        """A place's floor, tile by tile: a plot's open ground inside its edge, a room's inside its walls."""
        if zone.get("great") and not indoors(zone):      # an open part: its outline (playgreat), as the page lays it
            return great.shape_tiles(zone.get("shape"), (zone["x"], zone["y"] + 1, zone["w"], zone["h"]))
        # (a hall of a great ground under a roof: as any room - of its own outline, its walls along it; a side agent,
        # 2026-11-19: its walls had been laid square round a floor of its outline)
        if zone.get("plot"):
            left, top, w, h = zone["x"] + 1, zone["y"] + 2, zone["w"] - 2, zone["h"] - 2
        else:
            left, top, w, h = self.floor_of(zone)
        if indoors(zone) and (zone.get("shape") or {}).get("kind", "rect") != "rect":   # its own outline: no walls across
            return self.shaped_room(zone, left, top, w, h)
        tiles = {(x, y) for x in range(left, left + w) for y in range(top, top + h)} - places.inner_walls(zone)
        if zone.get("shape") and not indoors(zone):      # an open place of its own outline
            tiles = {one for one in tiles if great.shape_has(zone["shape"], (left, top, w, h), *one)}
        return tiles

    @classmethod
    def shaped_room(cls, zone: Dict[str, Any], left: int, top: int, w: int, h: int) -> set:
        """A ROOM UNDER A ROOF OF ITS OWN OUTLINE (a star, a triangle, a circle - api/web/play-regions.js
        playShapedRoom, the same tiles): its outline within its floor, a way in from its door straight up to it;
        its walls the outline's own edge (a tile of it beside one outside, within the box), the floor what is left."""
        inside = {(x, y) for x in range(left, left + w) for y in range(top, top + h)
                  if great.shape_has(zone["shape"], (left, top, w, h), x, y)}
        door = cls.door_of(zone)
        way = set()                                     # the way in, up from the door into the outline
        for x in range(door, door + DOOR_W):
            for y in range(top + h - 1, top - 1, -1):
                way.add((x, y))
                if (x, y) in inside:
                    break
        inside |= way
        rim = {(x, y) for x, y in inside
               if any((x + dx, y + dy) not in inside and left <= x + dx < left + w and top <= y + dy < top + h
                      for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))}
        # HOW OPEN, AS ANY HOUSE (a side agent, 2026-11-19; the user: "这些也可以开放"): a pavilion no wall; open in front
        # or round a court, its back half walled and its front half open; closed, walled all round.
        form = zone.get("form") or "closed"
        if form == "pavilion":
            return inside
        if form in ("open_front", "u_court"):
            rim = {(x, y) for x, y in rim if 2 * (y - top) < h}
        return inside - (rim - way)

    def _free_share(self, world: Dict[str, Any], zone: Dict[str, Any]) -> float:
        """How much of a place's floor nothing stands on (or lies on)."""
        floor = self._floor_tiles(zone)
        if not floor:
            return 0.0
        covered = set()
        for one in world["items"]:
            if one["zone"] == zone["id"] and not (ITEM_KINDS.get(one["kind"]) or {}).get("wall") \
                    and not one.get("on") and not one.get("hang"):
                covered |= self._tiles_of(one)
        return 1 - len(covered & floor) / len(floor)

    # -- pictures: none twice, none alike (picture_print) -------------------------------------------------------------
    def _print_of(self, one: Dict[str, Any]) -> Optional[Tuple[int, float]]:
        """A framed thing's picture print, kept on it once made."""
        if one.get("print"):
            try:
                return int(one["print"], 16), float(one.get("print_colour") or 0)
            except (TypeError, ValueError):
                pass
        folder = getattr(self, "folder", None)
        if not one.get("picture") or folder is None:
            return None
        made = picture_print(Path(folder) / "pictures" / str(one["picture"]))
        if made:
            one["print"], one["print_colour"] = f"{made[0]:016x}", round(made[1], 1)
        return made

    def _picture_fits(self, world: Dict[str, Any], zone: Dict[str, Any], source: Any) -> bool:
        """Whether a picture may be framed in `zone`: none alike shown anywhere, and a plain one only where none is."""
        made = picture_print(source)
        if made is None:
            return True
        for one in world["items"]:
            shown = self._print_of(one)
            if shown is None:
                continue
            if prints_alike(shown[0], made[0]):
                return False
            if made[1] < PLAIN_COLOUR and shown[1] < PLAIN_COLOUR and one["zone"] == zone["id"]:
                return False
        return True

    def _shown_alike(self, world: Dict[str, Any], source: Any) -> bool:
        """Whether a picture alike this one is shown on a thing already (its print)."""
        made = picture_print(source)
        if made is None:
            return False
        return any(shown is not None and prints_alike(shown[0], made[0])
                   for shown in (self._print_of(one) for one in world["items"]))

    def _keep_print(self, item: Dict[str, Any], source: Any) -> None:
        made = picture_print(source)
        if made:
            item["print"], item["print_colour"] = f"{made[0]:016x}", round(made[1], 1)

    def _drop_repeated_pictures(self, world: Dict[str, Any]) -> int:
        """THE SAME PICTURE NOT KEPT AGAIN AND AGAIN: a picture the code framed from a task's materials (its "from" a
        picture's) that is alike one shown before it - each growth had framed the same ones anew - let go. What the
        model chose itself stays."""
        kept: List[int] = []
        out, dropped = [], 0
        for one in sorted(world["items"], key=lambda item: item.get("made", "")):
            made = self._print_of(one)
            if made is not None:
                if str(one.get("from") or "").startswith("picture: ") and any(prints_alike(made[0], k) for k in kept):
                    dropped += 1
                    continue
                kept.append(made[0])
            out.append(one)
        if dropped:
            order = {id(one): n for n, one in enumerate(world["items"])}
            world["items"] = sorted(out, key=lambda one: order[id(one)])
        return dropped

    def _lay_story(self, world: Dict[str, Any], said: Any, pictures: Dict[str, Dict[str, Any]], at: str) -> int:
        """A PROJECT'S STORY SET UP IN ITS PLACE (project_story; the user, 2026-11-18: "你要让user 看到他的成果是如何一步步
        变好的"): each step the model told - its name, its words, its picture - a station of the project's own ground (its
        plot, else its main place), in the order of the story: across, then down; its picture large on a stand, or,
        with none, a signpost; a way kept round each. A step already set up is never set up again. How many were.
        Not in the keepsake way (2026-11-24): a step of the story is a moment a keepsake may keep (_keepsakes)."""
        if not isinstance(said, list) or self.KEEPSAKE_WAY:
            return 0
        told = {(str(one.get("story_of")), str(one.get("story_step"))) for one in world["items"] if one.get("story_of")}
        by_task: Dict[str, List[Dict[str, Any]]] = {}
        for one in said[:40]:
            if not isinstance(one, dict):
                continue
            task, step = str(one.get("task") or ""), str(one.get("step") or "")
            if task and re.fullmatch(r"\d{4}-\d{2}-[012]", step) and (task, step) not in told:
                by_task.setdefault(task, []).append(one)
        laid = 0
        for task, steps in by_task.items():
            homes = [z for z in world["zones"] if z.get("task") == task]
            home = next((z for z in homes if z.get("plot")), None) or next(
                (z for z in homes if not z.get("grounds_of")), None) or (homes[0] if homes else None)
            if home is None:
                continue
            floor = self._floor_tiles(home)
            taken = set(places.inner_walls(home))
            for one in world["items"]:
                if one["zone"] == home["id"]:
                    sw, sh = item_size(one)
                    taken |= {(one["x"] + dx, one["y"] + dy) for dx in range(-1, sw + 1) for dy in range(-1, sh + 1)}
            if home.get("plot"):
                taken |= self._blocked_in(world, home)
            if self._has_door(home):
                taken |= {(home["door"] + d, y) for d in range(DOOR_W) for (_x, y) in floor}
            spots = sorted(floor, key=lambda p: (p[1], p[0]))
            for one in sorted(steps, key=lambda s: str(s.get("step"))):
                picture = pictures.get(str(one.get("picture") or ""))
                kind = "statue_of" if picture else "signpost"
                if kind not in ITEM_KINDS:
                    kind = "signpost" if "signpost" in ITEM_KINDS else "statue_of"
                scale = 2 if picture and not indoors(home) else 1
                sw, sh = item_size({"kind": kind, "scale": scale, "picture": picture and "x"})
                spot = next(((x, y) for x, y in spots
                             if {(x + dx, y + dy) for dx in range(sw) for dy in range(sh)} <= floor
                             and not {(x + dx, y + dy) for dx in range(-1, sw + 1) for dy in range(-1, sh + 1)} & taken),
                            None)
                if spot is None:
                    break                                      # no room left: the rest at a later growth
                item = {"id": new_item_id(world), "zone": home["id"], "kind": kind, "x": spot[0], "y": spot[1],
                        "name": " ".join(str(one.get("name") or "").split())[:60],
                        "why": str(one.get("why") or "")[:500], "from": f"the story of the work, {one['step']}",
                        "made": at, "picture": "", "story_of": task, "story_step": str(one["step"]),
                        **({"scale": scale} if scale > 1 else {})}
                world["items"].append(item)
                if picture:                              # a cartoon station on the map, the picture in its card
                    self._attach_shot(item, picture, str(one.get("picture")))
                taken |= {(spot[0] + dx, spot[1] + dy) for dx in range(-1, sw + 1) for dy in range(-1, sh + 1)}
                laid += 1
        return laid

    def _thicken(self, world: Dict[str, Any], at: str) -> int:
        """EVERY TASK'S PLACES AS FULL AS ITS COMPLEXITY (fill_of): first the pictures shown again and again let go
        (_drop_repeated_pictures), then each place of a task filled to its share with a few large things
        (_thicken_one). How many things were laid. Not in the keepsake way (2026-11-24): no ground filled with filler."""
        if self.KEEPSAKE_WAY:
            return 0
        self._drop_repeated_pictures(world)
        book = world.get("tasks") or {}
        laid = 0
        for zone in list(world["zones"]):
            task = str(zone.get("task") or "")
            record = book.get(task) or {}
            if not task or not record or zone.get("designed"):
                continue                                   # a room designed as a whole is not filled after
            want = record.get("fill")
            if want is None:                               # kept before its measures were: by its time alone
                want = fill_of(complexity_of({"hours": float(record.get("minutes") or 0) / 60,
                                              "days": len(record.get("days") or [])}))
            if float(want) > 0.05:
                laid += self._thicken_one(world, zone, float(want), at)
        return laid

    @staticmethod
    def _telling(one: Dict[str, Any]) -> Tuple[int, int]:
        """How much a thing tells, for the large ones: what the agent drew first, then the task's own picture as a
        statue or a banner, then a thing of the catalogue, then the rest."""
        if one.get("pixels"):
            return 0, 0
        if one.get("picture") and not (ITEM_KINDS.get(one["kind"]) or {}).get("wall"):
            return 1, 0
        if one["kind"] not in ITEM_KINDS or (ITEM_KINDS.get(one["kind"]) or {}).get("thing"):
            return 2, 0
        return 3, 0

    def _thicken_one(self, world: Dict[str, Any], zone: Dict[str, Any], want: float, at: str) -> int:
        """A PLACE FILLED WITH A FEW LARGE THINGS (the user, 2026-11-18: "你要把布局补满，可以是做一个item但是那个Item很大";
        "尽可能把有内容的东西放上去"): until `want` of its floor holds things, the things the model laid there made large
        - the most telling first (_telling), each design once before any again, a picture never twice - the largest
        that fits first, down to twice its size; a way kept round each, the door's way and every inner doorway clear.
        ONE PRINCIPLE (the user: "每次用一个Principal做design"): the place's own, as the model's designs there said -
        "consistency", its one most telling design made large again and again; "contrast" (else), its designs in
        turn, never the same one beside itself. Nothing of the code's own choosing: a place the model put nothing in
        is left as it is."""
        floor = self._floor_tiles(zone)
        if len(floor) < 9:
            return 0
        mine = [one for one in world["items"] if one["zone"] == zone["id"]]
        covered = set()
        for one in mine:
            if not (ITEM_KINDS.get(one["kind"]) or {}).get("wall"):
                covered |= self._tiles_of(one)
        target = int(want * len(floor) + 0.999)
        have = len(covered & floor)
        if have >= target:
            return 0
        designs, seen = [], set()
        for one in sorted(mine, key=lambda item: (self._telling(item), item.get("made", ""))):
            spec = ITEM_KINDS.get(one["kind"]) or {}
            if (not spec or spec.get("wall") or spec.get("under") or one["kind"] == "paint" or alive(one["kind"])
                    or one.get("carried") or one["kind"] in NOT_LARGE):
                continue
            key = one.get("group") or one["id"]
            if key not in seen:
                seen.add(key)
                designs.append(one)
        if not designs:
            return 0
        said = [one.get("principle") for one in mine if one.get("principle") in PRINCIPLES]
        principle = max(PRINCIPLES, key=said.count) if said else "contrast"
        xs, ys = [x for x, _y in floor], [y for _x, y in floor]
        left, top, right, bottom = min(xs), min(ys), max(xs) + 1, max(ys) + 1
        taken = covered | places.inner_walls(zone)
        if zone.get("plot"):
            taken |= self._blocked_in(world, zone)
        clear = set(places.inner_doorways(zone))
        if self._has_door(zone):
            clear |= {(zone["door"] + d, y) for d in range(DOOR_W) for y in range(top, bottom)}   # the door's way
        # A large thing stands off what stands there and off every way kept (the door's, the doorways', the way round
        # each large thing laid) - two large things share the way between them.
        laid, turn, used_pictures, ways, large = 0, 0, set(), set(clear), set()
        for one in mine:                                   # the large things laid before, and their ways round
            if int(one.get("scale") or 1) > 1:
                tiles = self._tiles_of(one)
                sw, sh = item_size(one)
                large |= tiles
                ways |= {(one["x"] + dx, one["y"] + dy) for dx in range(-1, sw + 1) for dy in range(-1, sh + 1)} - tiles
                if one.get("carried"):
                    used_pictures.add(next((m["id"] for m in designs if m.get("group") and m.get("group") == one.get("group")
                                            and (m.get("picture") or m.get("pixels"))), ""))
        ways &= floor
        whole = designs[:1] if principle == "consistency" else designs
        # FINE GRAIN ONLY (the user, 2026-11-18: "对这种大的东西，一定要细粒度"): the user's own pictures made large, the
        # largest first; then everything at its own size - what the agent drew large (pixel_art_huge, _wide) first.
        pictured = [one for one in whole if one.get("picture")]
        # At its own size a copy of a picture, or of what the agent drew, would be the same thing twice: not made.
        plain = [one for one in whole if not one.get("picture") and not one.get("pixels")]
        # INDOORS, NOTHING MADE LARGE (the user, 2026-11-18: "室内的东西的size就正常（比如床6格），你只能靠加布置"): a
        # room is filled by more furnishing at its own size (_fill_rows), never by furniture made larger.
        passes = [] if indoors(zone) else [(scale, pictured) for scale in range(SCALE_MOST, 1, -1) if pictured]
        for scale, pool in passes:
            for y in range(top, bottom):
                for x in range(left, right):
                    if have >= target:
                        return laid
                    for k in range(len(pool)):            # by the principle's turn: the next design that fits here
                        model = pool[(turn + k) % len(pool)]
                        if (model.get("picture") or model.get("pixels")) and model["id"] in used_pictures:
                            continue                     # a picture, or one the agent drew, made large once only
                        sw, sh = item_size({"kind": model["kind"], "scale": scale, "picture": model.get("picture")})
                        tiles = {(x + dx, y + dy) for dx in range(sw) for dy in range(sh)}
                        if not tiles <= floor or tiles & taken or tiles & ways:
                            continue
                        ring = {(x + dx, y + dy) for dx in range(-1, sw + 1) for dy in range(-1, sh + 1)} - tiles
                        if ring & large:
                            continue
                        one = {key: model[key] for key in ("kind", "name", "why", "group", "picture", "pixels", "print",
                                                           "print_colour") if model.get(key)}
                        one.update({"id": new_item_id(world), "zone": zone["id"], "x": x, "y": y, "from": "",
                                    "made": at, "principle": principle, "carried": True, **({"scale": scale} if scale > 1 else {})})
                        one.setdefault("picture", "")
                        world["items"].append(one)
                        taken |= tiles
                        large |= tiles
                        ways |= ring & floor                 # its way round kept
                        have += len(tiles)
                        laid += 1
                        turn += k + 1
                        if model.get("picture") or model.get("pixels"):
                            used_pictures.add(model["id"])
                        break
        if plain and have < target:
            laid += self._fill_rows(world, zone, floor, taken | ways, clear, plain, principle, target - have, at)
        return laid - self._unreached(world, zone, floor, left, top, right, bottom)

    @staticmethod
    def _has_door(zone: Dict[str, Any]) -> bool:
        """A building closed in front, entered by its door - not one open in front (the user, 2026-11-18: "你现在如果是
        开放式房间，不要中间留2个门的位置，很突兀"), a pavilion, a court, an open place or a project's ground."""
        return (not zone.get("plot") and zone.get("door") is not None and not ZONE_KINDS.get(zone["kind"], {}).get("outdoor")
                and (zone.get("form") or "closed") == "closed")

    def _unreached(self, world: Dict[str, Any], zone: Dict[str, Any], floor: set,
                   left: int, top: int, right: int, bottom: int) -> int:
        """WALKED TO, EVERY ONE: from the door (or the ground's edge) over the floor nothing stands on - each thing
        carried on that has no free floor beside it the walk reaches (walled in by what stood there before) let go.
        How many were."""
        items = [one for one in world["items"] if one["zone"] == zone["id"]]
        covered = set()
        for one in items:
            if not (ITEM_KINDS.get(one["kind"]) or {}).get("wall") and not (ITEM_KINDS.get(one["kind"]) or {}).get("under") \
                    and not one.get("on") and not one.get("hang"):
                covered |= self._tiles_of(one)
        free = floor - covered - places.inner_walls(zone)
        if self._has_door(zone):
            starts = [(zone["door"] + d, bottom - 1) for d in range(DOOR_W)]
        elif zone.get("plot") or ZONE_KINDS.get(zone["kind"], {}).get("outdoor"):
            starts = [(x, y) for (x, y) in free if x in (left, right - 1) or y in (top, bottom - 1)]
        else:
            starts = [(x, bottom - 1) for x in range(left, right)]            # open in front: all of its front
        reached, todo = set(), [one for one in starts if one in free]
        while todo:
            at = todo.pop()
            if at in reached or at not in free:
                continue
            reached.add(at)
            todo += [(at[0] + 1, at[1]), (at[0] - 1, at[1]), (at[0], at[1] + 1), (at[0], at[1] - 1)]
        dropped = [one for one in items if (one.get("carried") or one.get("designed")) and not one.get("on")
                   and not one.get("hang") and not (ITEM_KINDS.get(one["kind"]) or {}).get("wall")
                   and not (ITEM_KINDS.get(one["kind"]) or {}).get("under") and not any(
            (x + dx, y + dy) in reached for (x, y) in self._tiles_of(one) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))]
        gone_ids = {one["id"] for one in dropped}
        dropped += [one for one in items if one.get("on") and one["on"] in gone_ids]   # what was set on a thing let go
        if dropped:
            gone = {id(one) for one in dropped}
            world["items"] = [one for one in world["items"] if id(one) not in gone]
        return len(dropped)

    def _fill_rows(self, world: Dict[str, Any], zone: Dict[str, Any], floor: set, taken: set, clear: set,
                   designs: List[Dict[str, Any]], principle: str, want: int, at: str) -> int:
        """The rest at its own size, in rows a person walks between: one against the wall, a way, two back to back, a
        way, two... counted afresh between the walls across the room; the door's way up the room (its width at the
        door), a way across every THICK_ACROSS tiles from it, a way each side of a wall down the room and each inner
        doorway open to the nearest way. A design to each run of rows - in turn (contrast), or the one (consistency)."""
        xs, ys = [x for x, _y in floor], [y for _x, y in floor]
        left, top, w, h = min(xs), min(ys), max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
        walls = places.inner_walls(zone)
        clear = set(clear)
        door = zone.get("door") if self._has_door(zone) else None
        if door is not None:
            clear |= {(door + d, y) for d in range(DOOR_W) for y in range(top + h - 2, top + h)}
            clear |= {(door, y) for y in range(top, top + h)}
        start = door if door is not None else left - 1
        clear |= {(x, y) for x in range(left, left + w) if (x - start) % THICK_ACROSS == 0 and abs(x - start) >= THICK_ACROSS
                  for y in range(top, top + h)}
        wall_cols = {x for (x, _y) in walls if sum(1 for (x2, _y2) in walls if x2 == x) > h // 2}
        clear |= {(x + d, y) for x in wall_cols for d in (-1, 1) for y in range(top, top + h)}
        wall_rows = sorted({y for (_x, y) in walls if sum(1 for (_x2, y2) in walls if y2 == y) > w // 2})
        runs, y0, ways = [], top, set()
        for stop in [*wall_rows, top + h]:
            base = y0 - 1 if y0 != top else y0
            things = [y for y in range(y0, stop) if (y - base) % 3 != 1]
            if len(things) >= 2 and things[-1] == stop - 1 and things[-2] == stop - 2:
                things.pop()                               # the last row, else with no way beside it
            ways |= set(range(y0, stop)) - set(things)
            for y in things:
                if runs and runs[-1][-1] == y - 1 and len(runs[-1]) < 2:
                    runs[-1].append(y)
                else:
                    runs.append([y])
            y0 = stop + 1
        for hy in wall_rows:                               # each doorway across open to the nearest way
            for gx in [x for x in range(left, left + w) if (x, hy) not in walls]:
                for step in (-1, 1):
                    y = hy + step
                    while top <= y < top + h and y not in ways and y not in wall_rows:
                        clear.add((gx, y))
                        y += step
        pool = designs[:1] if principle == "consistency" else designs
        laid, have = 0, 0
        bands = list(enumerate(runs))
        for band, rows in bands[::2] + bands[1::2]:       # every other run first: filled evenly, top and bottom
            # Its design in turn - or, too tall for this run of rows, the next that fits it.
            fitting = [pool[(band + k) % len(pool)] for k in range(len(pool))
                       if item_size({"kind": pool[(band + k) % len(pool)]["kind"]})[1] <= len(rows)]
            if not fitting:
                continue
            model = fitting[0]
            sw, sh = item_size({"kind": model["kind"]})
            for y in (rows[:1] if sh == 2 else rows):
                x = left
                while x + sw <= left + w and have < want:
                    tiles = {(x + dx, y + dy) for dx in range(sw) for dy in range(sh)}
                    if tiles <= floor and not tiles & taken and not tiles & clear:
                        one = {key: model[key] for key in ("kind", "name", "why", "group") if model.get(key)}
                        one.update({"id": new_item_id(world), "zone": zone["id"], "x": x, "y": y, "from": "",
                                    "made": at, "picture": "", "principle": principle, "carried": True})
                        world["items"].append(one)
                        taken |= tiles
                        have += len(tiles)
                        laid += 1
                        x += sw
                    else:
                        x += 1
            if have >= want:
                break
        return laid

    def _relayout(self, world: Dict[str, Any], zone: Dict[str, Any]) -> None:
        """EVERY THING IN A PLACE LAID OUT AGAIN in its new shape - in the order they were made; none ever dropped (one
        that finds no spot keeps where it was). What was carried on from the model's designs to fill it (_thicken) is
        let go: carried on again over the new shape at the growth's end."""
        mine = [one for one in world["items"] if one["zone"] == zone["id"] and not one.get("carried")]
        world["items"] = [one for one in world["items"] if one["zone"] != zone["id"]]
        for one in sorted(mine, key=lambda item: item.get("made", "")):
            spot = self._place(world, zone, one["kind"], size=item_size(one) if one["kind"] == "keepsake" else None) \
                if one["kind"] in ITEM_KINDS else None
            if spot is not None:
                one["x"], one["y"] = spot
            world["items"].append(one)

    def _enlarge(self, world: Dict[str, Any], zone: Dict[str, Any], why: str, at: str) -> bool:
        """Larger: to its fullest within its cells first; then a cell more (two side by side, or one above the other),
        then four - WHERE IT STANDS, over the free ground beside it, every thing in it where it stood (the user,
        2026-11-22: "我觉得可以" - it was moved to free ground and laid out again); that ground not free, an annex
        beside it (_add_annex), the room as it is. A great ground its own way (_enlarge_great)."""
        if zone.get("great"):
            return self._enlarge_great(world, zone, why, at)
        most = self._most(zone)
        if (zone["w"] < most[0] or zone["h"] < most[1]) and self._grow_in_place(world, zone, most[0], most[1]):
            zone["grown"].append({"at": at, "what": f"{zone['w']} x {zone['h']}", "how": "where it stood", "why": why[:300]})
            return True
        span = places.span_of(zone)
        nexts = {(1, 1): [(2, 1), (1, 2)], (2, 1): [(2, 2)], (1, 2): [(2, 2)]}.get(span, [])
        outdoor = bool(ZONE_KINDS.get(zone["kind"], {}).get("outdoor"))
        for bigger in nexts:
            w, h = places.most_size(bigger, CELL_W, CELL_H, outdoor)
            if self._grow_in_place(world, zone, max(w, zone["w"]), max(h, zone["h"]), bigger):
                zone["grown"].append({"at": at, "what": f"{bigger[0]} x {bigger[1]} scale, {zone['w']} x {zone['h']}",
                                      "how": "where it stood", "why": why[:300]})
                return True
        if zone.get("plot") or zone.get("great") or zone.get("in_great"):
            return False
        # NO ROOM BESIDE IT: MOVED, LARGER (the user, 2026-11-26: "还没到最大尺寸，并且旁边有位置扩大，就原地扩大" - else
        # "重选地址"): to the nearest ground that holds it at its fullest within its cells - or, at that already, a cell
        # more - every thing of it carried along where it stood in it.
        larger = [most] if (zone["w"] < most[0] or zone["h"] < most[1]) else \
            [(max(places.most_size(b, CELL_W, CELL_H, outdoor)[0], zone["w"]),
              max(places.most_size(b, CELL_W, CELL_H, outdoor)[1], zone["h"]), b) for b in nexts]
        for one in larger:
            w, h = one[0], one[1]
            bigger = one[2] if len(one) > 2 else None
            if self._move_larger(world, zone, w, h, bigger):
                zone["grown"].append({"at": at, "what": f"{zone['w']} x {zone['h']}", "how": "moved to more room",
                                      "why": why[:300]})
                log.info("a room moved to more room: %s (%d x %d)", zone.get("name"), zone["w"], zone["h"])
                return True
        # One annex at a time: another only once the last is full itself.
        root = next((z for z in world["zones"] if z["id"] == zone.get("annex_of")), None) or zone
        last = next((z for z in world["zones"] if (root.get("annexes") or []) and z["id"] == root["annexes"][-1]), None)
        if last is not None and not self._full(world, last):
            log.info("an enlargement passed over: the annex of %s has room still", root.get("name"))
            return False
        return self._add_annex(world, zone, self.ROOM_BASE_TILES, at, why or "more room") is not None

    #: At most so many places made larger at the end of one growth (`_room_where_full`).
    MOST_MADE_ROOM = 6

    def _room_where_full(self, world: Dict[str, Any], at: str) -> int:
        """EACH PLACE FULL, MADE LARGER BY THE CODE (the user, 2026-11-26: "满了怎么办 - 还没到最大尺寸，并且旁边有位置扩大，就原地
        扩大", else "重选地址"): at the end of a growth, every place crowded (`_full`) enlarged (`_enlarge`: where it
        stands, else moved to more room, else an annex) - MOST_MADE_ROOM at most. How many were."""
        made = 0
        for zone in list(world["zones"]):
            if made >= self.MOST_MADE_ROOM:
                break
            try:
                if self._full(world, zone) and self._enlarge(world, zone, "full", at):
                    made += 1
            except Exception:
                log.warning("a full place could not be made larger: %s", zone.get("name"), exc_info=True)
        return made

    def _move_larger(self, world: Dict[str, Any], zone: Dict[str, Any], w: int, h: int,
                     span: Optional[Tuple[int, int]] = None) -> bool:
        """MOVED TO GROUND THAT HOLDS IT AT w x h, then grown there (_grow_in_place): the nearest such ground in its land;
        its things carried with it where they stood in it. Put back where it was if it cannot be grown there. Whether
        it was."""
        region = next((one for one in world.get("regions") or [] if one["id"] == zone.get("region")),
                      (world.get("regions") or [{}])[0])
        if not region:
            return False
        others = [places.zone_rect(one) for one in world["zones"] if one["id"] != zone["id"]
                  and not (one.get("plot") and self._stands_on(zone, one))]
        spot = places.find_spot(world, region, zone["kind"], w, h, (zone["x"], zone["y"]), zone["id"], others)
        if spot is None or tuple(spot) == (zone["x"], zone["y"]):
            return False
        was = {key: zone.get(key) for key in ("x", "y", "door")}
        mine = [one for one in world["items"] if one.get("zone") == zone["id"]]
        dx, dy = spot[0] - zone["x"], spot[1] - zone["y"]

        def shift(by_x: int, by_y: int) -> None:
            zone["x"] += by_x
            zone["y"] += by_y
            for one in mine:
                one["x"] += by_x
                one["y"] += by_y
        shift(dx, dy)
        zone["door"] = zone["x"] + 1 + zone["w"] // 2
        if self._grow_in_place(world, zone, w, h, span):
            return True
        shift(-dx, -dy)
        zone["door"] = was["door"]
        return False

    #: A REDESIGN AT MOST ONCE A WEEK, IN THE WHOLE WORLD, AND ONLY OF A PLACE MARKED FULL (the user, 2026-11-22: "我觉得
    #: 可以"): the model's other "redesign" answers passed over (logged).
    REDESIGN_EVERY_DAYS = 7

    def _may_redesign(self, world: Dict[str, Any], zone: Dict[str, Any], at: str) -> str:
        """Why a redesign of this place may not be now - "" when it may: only a place marked full (_full), and none in
        the world redesigned in the last REDESIGN_EVERY_DAYS days (world["redesigned_at"])."""
        if not self._full(world, zone):
            return "not full"
        last = str(world.get("redesigned_at") or "")
        if last:
            try:
                days = (datetime.fromisoformat(at[:19]) - datetime.fromisoformat(last[:19])).total_seconds() / 86400
            except ValueError:
                days = self.REDESIGN_EVERY_DAYS
            if days < self.REDESIGN_EVERY_DAYS:
                return f"one redesigned {last[:10]}, less than {self.REDESIGN_EVERY_DAYS} days ago"
        return ""

    def _redesign(self, world: Dict[str, Any], zone: Dict[str, Any], said: Dict[str, Any], at: str) -> bool:
        """REBUILT IN A NEW STYLE AND SIZE - a small room become a mansion - every thing in it kept, laid out again. AT
        MOST ONCE A WEEK, ONLY A PLACE MARKED FULL (_may_redesign; 2026-11-22), and never moved: its larger size taken
        where it stands, over the free ground beside it - not free, rebuilt at the size it is."""
        refused = self._may_redesign(world, zone, at)
        if refused:
            log.info("a redesign the model asked for was passed over (%s): %s", refused, zone.get("name"))
            return False
        style = str(said.get("style") or "").strip().lower()
        scale = str(said.get("scale") or "").strip().lower()
        outdoor = bool(ZONE_KINDS.get(zone["kind"], {}).get("outdoor"))
        if (style and style not in places.STYLES) or (scale and scale not in places.SCALES) or (not style and not scale):
            return False
        if said.get("form") in FORMS and not outdoor:
            zone["form"] = str(said["form"])                # opened up, or closed, as it is rebuilt
        if said.get("shape") in shapes.OUTLINES:
            zone["shape"] = {"kind": str(said["shape"]), "seed": 0}
        span = places.SCALES.get(scale) or places.span_of(zone)
        w, h = places.most_size(span, CELL_W, CELL_H, outdoor)
        if (w > zone["w"] or h > zone["h"]) and \
                not self._grow_in_place(world, zone, max(w, zone["w"]), max(h, zone["h"]), span, keep_things=False):
            span = places.span_of(zone)                  # no free ground beside it: rebuilt at its size
        if style and not outdoor:
            zone["style"] = style
        self._relayout(world, zone)
        world["redesigned_at"] = at
        zone["grown"].append({"at": at, "what": f"redesigned: {zone.get('style') or zone['kind']}, {span[0]} x {span[1]} scale",
                              "why": str(said.get("why") or "")[:300]})
        return True

#: A material, by its kind, as the things it may become in a task's place.
    MATERIAL_THINGS = {"file": ("bookshelf", "cabinet", "desk", "bookcase"), "page": ("painting", "map", "portrait"),
                       "message": ("wall_shelf", "lamp", "candle"), "picture": ("frame",)}

    def _fill_task_places(self, world: Dict[str, Any], at: str, days: Optional[Tuple[str, str]]) -> None:
        """A TASK'S PLACE NEVER BARE: when the model gave a task's place fewer things than the task's weight asks, the rest
        made from its materials - each named for the material and saying where it came from. NOT IN THE KEEPSAKE WAY
        (2026-11-24): a material is no thing of its own now."""
        if self.KEEPSAKE_WAY:
            self._important_info = {}
            return
        info = getattr(self, "_important_info", {}) or {}
        for zone in world["zones"]:
            task = info.get(str(zone.get("task") or ""))
            if not task or zone.get("grounds_of"):          # its grounds are the model's to furnish
                continue
            have = [one for one in world["items"] if one["zone"] == zone["id"]]
            used = " ".join(str(one.get("from") or "") for one in have)
            want = int(task.get("things") or 3) - len(have)
            pictures = {p["id"]: p for p in task.get("pictures") or []}
            for n, material in enumerate(task.get("materials") or []):
                if want <= 0:
                    break
                kind_of, _, title = material.partition(": ")
                if not title or title in used:
                    continue
                choices = self.MATERIAL_THINGS.get(kind_of, ("cabinet",))
                kind = choices[n % len(choices)]
                why = f"You worked with {title[:50]} in these days, so it is kept here, where the work is."
                item = self._add_item(world, zone, {"kind": kind, "name": title[:40], "why": why, "from": material}, at)
                if item is None:
                    break
                if days:
                    item["days"] = [days[0][:10], days[1][:10]]
                want -= 1
            # ITS PICTURES, EACH ONCE AND NONE ALIKE (2026-11-18: each growth had framed the same ones again - a
            # picture's id was looked for among the materials' words, where it never is): the most colourful first.
            framed = {str(one.get("picture_of") or "") for one in world["items"]} | {
                str(one.get("from") or "")[len("picture: "):] for one in world["items"]
                if str(one.get("from") or "").startswith("picture: ")}
            ranked = sorted(pictures.items(), key=lambda kv: -((picture_print(kv[1].get("path")) or (0, 0.0))[1]))
            for pid, picture in ranked:
                if want <= 0 or pid in framed or str(picture.get("what", "")) in framed:
                    continue
                if not self._picture_fits(world, zone, picture.get("path")):
                    continue
                item = self._add_item(world, zone, {"kind": "frame", "name": picture.get("what", "")[:40],
                                                    "why": f"A picture from that work, framed: {picture.get('what', '')[:60]}",
                                                    "from": f"picture: {picture.get('what', '')}"}, at)
                if item is None:
                    break
                self._attach_shot(item, picture, pid)    # a cartoon frame on the map, the picture in its card
                framed.add(pid)
                want -= 1
        self._important_info = {}

    def _decorate(self, world: Dict[str, Any], said: Any, offered: List[Dict[str, Any]],
                  by_name: Dict[str, Dict[str, Any]], at: str) -> None:
        """A PLACE'S FLOOR MADE ITS PROJECT'S: its name spelled large, its logo laid down, a picture the agent drew - and a
        task's own name put back in a place's name that lacks it. Each checked; the rest ignored."""
        if not isinstance(said, list):
            return
        pictures = {str(one["id"]): one for one in offered if one.get("id")}
        by_id = {one["id"]: one for one in world["zones"]}
        for one in said[:12]:
            if not isinstance(one, dict):
                continue
            where = str(one.get("zone") or "")
            zone = by_id.get(where) or by_name.get(where.lower())
            if zone is None:
                continue
            # A place there before, made a task's own (so its sign and name can carry the task's name).
            task = str(one.get("task") or "")
            info = (getattr(self, "_important_info", {}) or {}).get(task)
            if info and not zone.get("task") and not any(z.get("task") == task for z in world["zones"]):
                zone["task"], zone["task_title"] = task, str(info.get("title") or "")[:80]
            if one.get("on") in ("wall", "floor"):
                zone["art_on"] = str(one["on"])
            text = " ".join(str(one.get("floor_text") or "").split())[:12]
            if text:
                zone["floor_text"] = text
                colour = str(one.get("floor_color") or "")
                zone["floor_color"] = colour if re.fullmatch(r"#[0-9a-fA-F]{6}", colour) else "#7a4fa0"
            picture = str(one.get("floor_picture") or "")
            if picture in pictures:
                kept = self._copy_picture(pictures[picture], f"floor-{zone['id']}")
                if kept:
                    zone["floor_picture"] = kept
            mural = one.get("mural")
            if isinstance(mural, dict):
                palette = [c for c in (mural.get("palette") or []) if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c)][:8]
                rows = [re.sub(r"[^0-7.]", ".", str(r))[:24] for r in (mural.get("rows") or [])][:16]
                if palette and rows and any(ch != "." for r in rows for ch in r):
                    zone["mural"] = {"palette": palette, "rows": rows}
            name = " ".join(str(one.get("name") or "").split())[:60]
            title = str(zone.get("task_title") or "")
            if name and title and title.lower() in name.lower():
                zone["grown"].append({"at": at, "what": f"renamed: {zone['name']} -> {name}", "why": "its task's own name"})
                zone["name"] = name

    def _after(self, world: Dict[str, Any], kind: str, began: Optional[List[str]]) -> Optional[Tuple[float, float]]:
        """WHERE A PLACE GOES ON THE ROAD OF THEIR LIFE (2026-11-17: "这个在选layout也要考虑"): after the places it follows
        in time (playplaces.life_road) - a step on from them, away from its region's heart, so the road goes on
        outwards and what began together branches from one place. None: nothing before it, or not on the road."""
        import math
        if not began or kind in places.NATURAL:
            return None
        trial = {"id": "~new", "kind": kind, "days": began, "made": ""}
        follows = places.life_road(world, [*world["zones"], trial]).get("~new") or []
        by_id = {one["id"]: one for one in world["zones"]}
        before = [by_id[i] for i in follows if i in by_id]
        if not before:
            return None
        centres = [places.centre(places.zone_rect(one)) for one in before]
        cx, cy = sum(c[0] for c in centres) / len(centres), sum(c[1] for c in centres) / len(centres)
        region = next((r for r in world["regions"] if r["id"] == before[-1].get("region")), world["regions"][-1])
        hx, hy = places.heart(world, region)
        dx, dy = cx - hx, cy - hy
        far = math.hypot(dx, dy)
        if far < 1:                                   # at the heart: on, by chance, in one of four ways
            angle = places._seeded(str(began[0]), len(world["zones"]), 0) * 2 * math.pi
            dx, dy, far = math.cos(angle), math.sin(angle), 1.0
        step = 16
        return cx + dx / far * step, cy + dy / far * step

    #: Projects whose places stand within this many tiles of each other are neighbours; two or three to a neighbourhood.
    NEIGHBOURS_WITHIN, NEIGHBOURS_MOST = 30, 3

    #: A place with fewer things than one for each SPARSE_TILES tiles of its floor is "sparse": filled first.
    SPARSE_TILES = 14

    def _sparse(self, world: Dict[str, Any], zone: Dict[str, Any]) -> bool:
        if zone.get("kind") in places.NATURAL:
            return False
        things = sum(1 for one in world["items"] if one["zone"] == zone["id"])
        return things * self.SPARSE_TILES < zone.get("w", 0) * zone.get("h", 0)

    #: How far beyond B the place going on from A to B is drawn towards.
    GOES_ON_STEP, LINES_MOST = 16, 3

    def _lines(self, world: Dict[str, Any]) -> List[Dict[str, Any]]:
        """WHERE THE ROAD GOES ON (the user: "place A -> B, -> C 基本在同一个线上"): a place B that follows one place A on
        the road of their life, nothing after B yet, no place going on from them made - each with what A and B are and
        the point beyond B, on the line from A through it."""
        import math
        follows = places.life_road(world)
        after = {i for ids in follows.values() for i in ids}
        made = {tuple(one.get("goes_on") or []) for one in world["zones"] if one.get("goes_on")}
        by_id = {one["id"]: one for one in world["zones"]}
        out = []
        for b, ids in follows.items():
            if len(ids) != 1 or b in after or (ids[0], b) in made or ids[0] not in by_id or b not in by_id:
                continue
            za, zb = by_id[ids[0]], by_id[b]
            (ax, ay), (bx, by) = places.centre(places.zone_rect(za)), places.centre(places.zone_rect(zb))
            far = math.hypot(bx - ax, by - ay) or 1.0
            said = lambda z: {"name": z["name"], "kind": z["kind"], "style": z.get("style", ""),  # noqa: E731
                              **({"task": z["task_title"]} if z.get("task_title") else {})}
            out.append({"zones": [za["id"], zb["id"]], "from": said(za), "to": said(zb),
                        "beyond": (bx + (bx - ax) / far * self.GOES_ON_STEP, by + (by - ay) / far * self.GOES_ON_STEP)})
        return out[-self.LINES_MOST:]

    def _neighbourhoods(self, world: Dict[str, Any]) -> List[Dict[str, Any]]:
        """PROJECTS STANDING CLOSE, WITH NOTHING BETWEEN THEM YET: the main places of tasks, each with its nearest
        others (two or three together), not already joined by a place between them."""
        import math
        mains = [one for one in world["zones"] if one.get("task") and not one.get("grounds_of")]
        joined = {tuple(sorted(one.get("between") or [])) for one in world["zones"] if one.get("between")}
        centre = {one["id"]: places.centre(places.zone_rect(one)) for one in mains}
        seen, out = set(), []
        for one in mains:
            cx, cy = centre[one["id"]]
            close = sorted((math.hypot(centre[o["id"]][0] - cx, centre[o["id"]][1] - cy), o["id"]) for o in mains
                           if o["id"] != one["id"] and o.get("region") == one.get("region"))
            group = [one["id"]] + [ident for d, ident in close if d <= self.NEIGHBOURS_WITHIN][:self.NEIGHBOURS_MOST - 1]
            key = tuple(sorted(group))
            if len(group) < 2 or key in seen or key in joined:
                continue
            seen.add(key)
            by_id = {z["id"]: z for z in mains}
            xs, ys = [centre[i][0] for i in key], [centre[i][1] for i in key]
            out.append({"zones": list(key), "projects": [by_id[i].get("task_title") or by_id[i]["name"] for i in key],
                        "middle": (sum(xs) / len(xs), sum(ys) / len(ys))})
        return out[:4]

    def drawn_days(self, world: Dict[str, Any]) -> int:
        """How many days of the user's life the world has been drawn from so far."""
        first = str(world.get("drawn_from") or "")
        if not first:
            first = next((str(one["days"][0]) for one in world.get("growths") or [] if one.get("days")),
                         str(world.get("born") or ""))
        try:
            return max(0, (datetime.fromisoformat(str(world.get("caught_up") or "")[:10])
                           - datetime.fromisoformat(first[:10])).days)
        except ValueError:
            return 0

    def _open_region(self, world: Dict[str, Any], said: Any, at: str,
                     days: Optional[Tuple[str, str]]) -> Optional[Dict[str, Any]]:
        """A NEW REGION, when one may open now and the model chose each of its settings from the lists: for a new main
        theme of their life (the fifteen-day look's land, `_new_land`), out of the starting village, or - a land full
        that could not grow wider - more land of the same theme, its look kept."""
        new = getattr(self, "_new_land", None)
        by_check = bool(new) and bool(getattr(self, "_land_switch", False))
        reason = None if by_check else regions.may_leave(world, self.drawn_days(world))
        land = self._land_now(world)
        # MORE OF THE SAME THEME (the user, 2026-11-24: "这个land就会越来越大，但不是新land"): its scene, look, music and
        # the feeling it was opened from - as a district keeps where it began (DISTRICT_THEME).
        same = land if reason == "full" and land.get("scene") else None
        if not by_check and (not reason or (not isinstance(said, dict) and same is None)):
            return None
        said = dict(said) if isinstance(said, dict) else {}
        mood = new if by_check else None
        if same is not None:
            said.update({key: same[key] for key in regions.SETTINGS if same.get(key) in regions.SETTINGS[key]})
            said.update(muse.scene_settings(same["scene"]))
            said["name"] = said.get("name") or same.get("name")
            said["why"] = said.get("why") or same.get("why")
        if mood:
            # ITS SCENE IS ITS FEELING'S, AND ITS WEATHER WITH IT (the user: "场景要和天气搭配，比如雪山就是雪天"): the
            # code's, whatever else was said; what the feeling does not set, said by the model - or the land before's.
            said.update(muse.scene_settings(mood["scene"]))
            before = world["regions"][-1]
            for key, allowed in regions.SETTINGS.items():
                if str(said.get(key) or "").strip().lower() not in allowed:
                    said[key] = before.get(key) if before.get(key) in allowed else regions.STARTER[key]
            said["name"] = said.get("name") or mood.get("land_name") or mood["scene"].replace("_", " ").title()
            said["why"] = said.get("why") or mood.get("why")
        style = regions.chosen(said)
        name = " ".join(str(said.get("name") or "").split())[:60]
        if style is None or not name:
            return None
        region = regions.open_region(world, style, name, str(said.get("why") or ""), at, days, CELL_W, CELL_H,
                                     travel=bool(said.get("travel")))
        if mood:
            self._land_own(region, mood["scene"])
            self._land_opened(world, region)
        if same is not None:
            region.update({key: copy.deepcopy(same[key]) for key in DISTRICT_THEME if same.get(key)})
            region["continues"] = same.get("continues") or same.get("id")
            self._land_own(region, same["scene"])
        if region.get("travel"):
            world.setdefault("middles", {})[regions.area_of(region)] = region["id"]
        music = tune_of(said.get("music"))
        if music and not (same is not None and region.get("music")):    # more of a theme: its music kept
            region["music"] = music
        if mood:
            region["scene"], region["mood"] = mood["scene"], mood.get("mood", "")
            region.update({k: mood[k] for k in ("feeling", "to_them", "look", "shape") if mood.get(k)})
            if mood.get("music"):                       # the feeling's music, over what was said for the land
                region["music"] = mood["music"]
            self._scene_life(region, mood)
            nature = muse.MOOD_SCENES[mood["scene"]].get("nature")
            if nature in ZONE_KINDS:                    # its mountain, its volcano, its peak - where it can stand
                made = self._add_zone(world, nature, mood.get("land_name") or nature, mood.get("why") or "", at, region=region)
                if made is not None and mood.get("music"):
                    made["music"] = mood["music"]
        road = muse.road_of(said.get("road"))
        if road and not region.get("road"):             # its ways, as the growth designed them
            region["road"] = road
        caught = catch_of(said.get("catch"))
        if caught:
            region["catch"] = caught
        return region

    def _copy_picture(self, offered: Dict[str, Any], item_id: str) -> str:
        """A small copy of the user's picture, kept with the thing - its file name ("" when it could not be)."""
        source = Path(str(offered.get("path") or ""))
        if not source.is_file():
            return ""
        target = self.folder / "pictures" / f"{item_id}.jpg"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            from PIL import Image
            with Image.open(source) as image:
                image = image.convert("RGB")
                image.thumbnail((PICTURE_COPY_SIDE, PICTURE_COPY_SIDE))
                image.save(target, "JPEG", quality=82)
        except Exception:
            try:
                shutil.copyfile(source, target)
            except OSError:
                return ""
        return target.name

    def _attach_shot(self, item: Dict[str, Any], offered: Dict[str, Any], picture_id: str) -> None:
        """A THING AND ITS SCREENSHOT (the user, 2026-11-19: "item本身显示的不是图片，但是你打开的细节会展示图片（也就是item会和
        截图connect起来)"; "在地图上所有图片尽可能是像素风，真实图片都藏在细节里"): the thing drawn as itself, the picture
        it comes from kept with it - a small copy shown in its card, the original opened from there."""
        name = self._copy_picture(offered, f"shot-{item['id']}")
        if not name:
            return
        item["shot"], item["shot_of"] = name, picture_id
        item["shot_source"] = str(offered.get("path") or "")
        item["shot_what"] = " ".join(str(offered.get("what") or "").split())[:160]
        self._keep_print(item, offered.get("path"))

    @staticmethod
    def routes(world: Dict[str, Any]) -> Dict[str, Any]:
        """THE WAY THROUGH, AS IT WAS LIVED (the user, 2026-11-20: "agent要在室内和室外都有动线的概念，有箭头之类的标志，整体
        来说，跟着箭头/路牌走能够带user重走user在时序上对这些project的经历"; "包括一个项目内部发生的progress"): for each
        place, the things on its way in the order the work happened - the cards' things by when each was first worked
        on (then the tree's order), its story's stations by their step - from its door; for each project's great
        ground, its parts by when each began. Between places, the road of their life (play-regions.js playLifeRoad)
        joins them in time. {"rooms": {zone id: [item ids]}, "grounds": {zone id: [zone ids]}} - two stops at least.
        The page lays arrows along each and a numbered sign by each stop."""
        cards: Dict[str, Tuple[str, int]] = {}
        for tree in (world.get("work_trees") or {}).values():
            for n, card in enumerate(tree or []):
                cards[str(card.get("id"))] = (str(card.get("first") or "9999"), n)
        # those gone from their trees that things still stand for (_keep_gone): their way kept (2026-11-22)
        for tree in (world.get("work_trees_before") or {}).values():
            for n, card in enumerate(tree or []):
                cards.setdefault(str(card.get("id")), (str(card.get("first") or "9999"), n))
        rooms: Dict[str, List[str]] = {}
        by_zone: Dict[str, List[Tuple[Tuple[str, int, str], str]]] = {}
        for item in world.get("items") or []:
            key = None
            if item.get("card") and str(item["card"]) in cards:
                first, n = cards[str(item["card"])]
                key = (first, n, str(item.get("id")))
            elif item.get("story_step"):
                key = (str(item["story_step"]), 0, str(item.get("id")))
            if key is not None:
                by_zone.setdefault(str(item.get("zone")), []).append((key, str(item["id"])))
        for zone, stops in by_zone.items():
            seen, order = set(), []
            for key, ident in sorted(stops):
                card = next((i.get("card") for i in world["items"] if str(i.get("id")) == ident), None)
                if card and card in seen:                 # a card shown by several things: its first on the way
                    continue
                seen.add(card)
                order.append(ident)
            if len(order) >= 2:
                rooms[zone] = order[:ROUTE_STOPS_MOST]
        grounds: Dict[str, List[str]] = {}
        for ground in [z for z in world.get("zones") or [] if z.get("great")]:
            parts = [z for z in world["zones"] if z.get("in_great") == ground["great"]]
            parts.sort(key=lambda z: (str((z.get("days") or ["9999"])[0]), str(z.get("made") or "")))
            if len(parts) >= 2:
                grounds[ground["id"]] = [z["id"] for z in parts]
        return {"rooms": rooms, "grounds": grounds}

    def original(self, ident: str) -> Optional[Tuple[bytes, str]]:
        """A thing's picture as it was, whole - its screenshot ("shot-<id>") or the picture it shows ("<id>"): the bytes
        and their type. Only a picture the world keeps with one of its things."""
        shot = str(ident).startswith("shot-")
        wanted = str(ident)[5:] if shot else str(ident)
        one = next((i for i in (self.load() or {}).get("items") or [] if str(i.get("id")) == wanted), None)
        source = Path(str((one or {}).get("shot_source" if shot else "picture_source") or ""))
        types = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
                 ".gif": "image/gif", ".bmp": "image/bmp"}
        if one is None or source.suffix.lower() not in types or not source.is_file():
            return None
        try:
            return source.read_bytes(), types[source.suffix.lower()]
        except OSError:
            return None

    def picture(self, item_id: str) -> Optional[bytes]:
        safe = re.sub(r"[^A-Za-z0-9_-]", "", item_id)
        path = self.folder / "pictures" / f"{safe}.jpg"
        try:
            return path.read_bytes() if safe and path.is_file() else None
        except OSError:
            return None

    # -- the day's growth, by itself ----------------------------------------------------------------------------------
    def on(self) -> bool:
        from ..common import modules
        return modules.enabled(self.config, "play_world")

    def due(self, now: Optional[datetime] = None) -> bool:
        """Once the user has opened the world (it exists): while behind, each look; caught up, once a day (their own
        day)."""
        world = self.load()
        if world is None or not self.on():
            return False
        now = now or datetime.now(timezone.utc)
        if self.behind(world, now.isoformat(timespec="seconds")):
            return True
        last = str(world.get("grown_at") or "")
        if not last:
            return True
        try:
            then = datetime.fromisoformat(last)
        except ValueError:
            return True
        return then.astimezone().date() < now.astimezone().date()

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._watch, name="play-world", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread = None

    def _watch(self) -> None:
        """CAUGHT UP WITHOUT WAITING (the user, 2026-11-18: "还没追上时，画完一段马上接着画下一段，不再停 5 分钟 ... 是的";
        "重启后也立刻检查，不用先等 5 分钟。 也是的"): looked at START_SECONDS after the agent starts; behind, the next
        part drawn CHAIN_SECONDS after one is drawn; a part that failed waits BEHIND_SECONDS, as before; caught up, a
        look each LOOK_SECONDS."""
        pause: Optional[float] = START_SECONDS
        while not self._stop.wait(pause if pause is not None else (BEHIND_SECONDS if self.behind() else LOOK_SECONDS)):
            pause = None
            try:
                if self.due():
                    said = self.grow()
                    self._told(said)
                    if isinstance(said, dict) and not said.get("error") and self.behind():
                        pause = CHAIN_SECONDS                # the next part at once
            except Exception:
                log.info("the play world's growth failed", exc_info=True)

    def paused(self) -> bool:
        """DRAWING PAUSED (the user, 2026-11-20: "debugger 版的代码，play加一个暂停框，是暂停drawing"): set from the Play
        view's pause button, in a build that carries the Debugger - nothing grows, no model is asked, till it is
        resumed; the world is there to walk in all the while."""
        try:
            # ONLY IN THE DEBUGGER'S BUILD (the user, 2026-11-20: "这个设置只在debugger里生效"): an installed build - no
            # button to resume - grows whatever was left set.
            from ..build_flags import debugger_available
            if not (debugger_available() and bool(self.config.get("debugger_enabled", True))):
                return False
            return bool(self.config.get("play_world_paused", False))
        except Exception:
            return False

    def pause(self, paused: bool) -> bool:
        """Drawing paused, or resumed (kept as a setting of the app's own). Whether it is paused now."""
        try:
            self.config.set("play_world_paused", bool(paused), internal=True)
        except Exception:
            log.info("the play world's pause could not be kept", exc_info=True)
        if not paused and self.on() and self.behind():
            self.grow_soon()                             # resumed: on from where it was
        return self.paused()

    def grow_soon(self) -> bool:
        """Grown now, off the caller's thread (the world opened the first time, or the user asked) - AND ON, PART AFTER
        PART, TILL IT IS CAUGHT UP (the user, 2026-11-19: "这个是停滞了吗，怎么没有adding more了": it drew one part and
        stopped, the watch asleep for half an hour). Whether begun."""
        if self._growing.locked():
            return False

        def run() -> None:
            for _part in range(CHAIN_PARTS_MOST):
                said = self.grow()
                self._told(said)
                if not isinstance(said, dict) or said.get("error") or not self.behind() or self._stop.wait(CHAIN_SECONDS):
                    break
        threading.Thread(target=run, name="play-world-grow", daemon=True).start()
        return True


def lived_between(db: Any, since: str, until: str, most: int = 40) -> str:
    """WHAT THE USER LIVED BETWEEN TWO TIMES - MAINLY AS THE AGENT KNOWS IT (the user, 2026-11-17: "建图的输入改成以 agent
    的任务、状态、项目为主"): their projects, their tasks (what each is, its goal, what they were doing), what the agent saw
    them doing (its states, spread over the days); then, shorter, what they said, read, had to do and had on their
    calendar."""
    parts: List[str] = []

    def rows(sql: str, *args: Any) -> List[Any]:
        try:
            return list(db.query(sql, args))
        except Exception:
            return []

    def short(text: Any, n: int) -> str:
        return " ".join(str(text or "").split())[:n]
    projects = rows("SELECT name, why FROM state_projects WHERE scope = 'live' AND name != '' AND updated_at >= ? "
                    "AND created_at < ? ORDER BY updated_at DESC LIMIT 12", since, until)
    if projects:
        parts.append("THEIR PROJECTS:\n" + "\n".join(f"- {short(one['name'], 120)}: {short(one['why'], 220)}"
                                                       for one in projects))
    tasks = []
    for one in rows("SELECT described, updated_at FROM state_tasks WHERE updated_at >= ? AND created_at < ? "
                    "AND (retired_at IS NULL OR retired_at >= ?) ORDER BY updated_at DESC LIMIT 60", since, until, since):
        try:
            said = json.loads(one["described"] or "{}")
        except ValueError:
            continue
        title = short(said.get("title"), 100)
        if not title:
            continue
        more = "; ".join(f"{key}: {short(said.get(key), 140)}" for key in ("summary", "goal", "doing") if said.get(key))
        tasks.append(f"- {title}" + (f" ({more})" if more else ""))
    if tasks:
        parts.append("THEIR TASKS:\n" + "\n".join(tasks[:30]))
    states = rows("SELECT created_at, title FROM states WHERE created_at >= ? AND created_at < ? AND about = 'user' "
                  "ORDER BY created_at", since, until)
    if states:                                          # spread over the days, not the last few hours
        step = max(1, len(states) // most)
        parts.append("WHAT THEY WERE DOING (as the agent saw it):\n" + "\n".join(
            f"- {str(one['created_at'])[:10]} {short(one['title'], 110)}" for one in states[::step][:most]))
    said = rows("SELECT created_at, content FROM messages WHERE role = 'user' AND created_at >= ? AND created_at < ? "
                "ORDER BY created_at LIMIT ?", since, until, 20)
    if said:
        parts.append("THEY SAID (in their chats):\n" + "\n".join(
            f"- {str(one['created_at'])[:10]} {short(one['content'], 160)}" for one in said))
    read = rows("SELECT first_at, title, kind, seconds FROM reading_pieces WHERE first_at >= ? AND first_at < ? "
                "ORDER BY seconds DESC LIMIT 15", since, until)
    if read:
        parts.append("THEY READ OR WATCHED:\n" + "\n".join(
            f"- {str(one['first_at'])[:10]} {short(one['title'], 120)} ({one['kind']}, {int(one['seconds'] or 0) // 60} min)"
            for one in read))
    todos = rows("SELECT created_at, text, done_at FROM todo_items WHERE created_at >= ? AND created_at < ? "
                 "AND deleted_at = '' ORDER BY created_at LIMIT 20", since, until)
    if todos:
        parts.append("THEIR TO-DOS:\n" + "\n".join(
            f"- {str(one['created_at'])[:10]} {short(one['text'], 120)}{' (done)' if one['done_at'] else ''}" for one in todos))
    events = rows("SELECT scheduled_at, title FROM scheduled_tasks WHERE scheduled_at >= ? AND scheduled_at < ? "
                  "ORDER BY scheduled_at LIMIT 20", since, until)
    if events:
        parts.append("THEIR CALENDAR:\n" + "\n".join(f"- {time_shown(one['scheduled_at'])} {short(one['title'], 120)}"
                                                       for one in events))
    return "\n\n".join(parts)


#: A search of the agent's own records: at most this many questions, finds each, characters in all.
LOOK_MOST, LOOK_FINDS, LOOK_CHARS = 5, 6, 4000


def look_up(db: Any, memory_root: Optional[Path], asked: List[str], until: str) -> str:
    """THE AGENT'S OWN RECORDS SEARCHED (the user, 2026-11-17: "允许它画之前先搜一轮" - "A": its records only, never the
    user's files nor the web): for each question, the best matches by its words in the chats, the memory files, what
    was read, the states, the tasks, the projects, the to-dos and the calendar - up to the days drawn."""
    import re as _re
    out: List[str] = []

    def rows(sql: str, *args: Any) -> List[Any]:
        try:
            return list(db.query(sql, args))
        except Exception:
            return []
    memories = []
    if memory_root is not None:
        try:
            memories = [(one.stem, one.read_text(encoding="utf-8")[:4000]) for one in Path(memory_root).glob("*.md")]
        except OSError:
            memories = []
    for question in [str(one) for one in asked if str(one).strip()][:LOOK_MOST]:
        # CUT AND RANKED AS EVERY SEARCH BY WORDS (common/keyword_rank.py; the user, 2026-11-28): Chinese in pairs,
        # one keyword found is enough, the best match first.
        from ..common.keyword_rank import like_patterns, rank_texts
        words = like_patterns(question, most=12)
        if not words:
            continue
        like = " OR ".join(["{col} LIKE ?"] * len(words))
        args = [f"%{w}%" for w in words]
        texts: List[str] = []

        def take(kind: str, sql: str, col: str, text_of: Callable[[Any], str], *extra: Any) -> None:
            for one in rows(sql.format(where=like.format(col=col)), *args, *extra):
                text = " ".join(str(text_of(one) or "").split())
                if text:
                    texts.append(f"[{kind}] {text[:240]}")
        take("chat", "SELECT created_at, content FROM messages WHERE ({where}) AND created_at < ? LIMIT 40", "content",
             lambda r: f"{str(r['created_at'])[:10]} {r['content']}", until)
        take("read", "SELECT first_at, title, summary FROM reading_pieces WHERE ({where}) AND first_at < ? LIMIT 20",
             "title || ' ' || summary", lambda r: f"{str(r['first_at'])[:10]} {r['title']} - {r['summary']}", until)
        take("state", "SELECT created_at, title, detail FROM states WHERE ({where}) AND created_at < ? LIMIT 30",
             "title || ' ' || detail", lambda r: f"{str(r['created_at'])[:10]} {r['title']} - {r['detail']}", until)
        take("task", "SELECT described FROM state_tasks WHERE ({where}) AND created_at < ? LIMIT 15", "described",
             lambda r: _task_line(r["described"]), until)
        take("project", "SELECT name, why FROM state_projects WHERE ({where}) LIMIT 10", "name || ' ' || why",
             lambda r: f"{r['name']}: {r['why']}")
        take("calendar", "SELECT scheduled_at, title FROM scheduled_tasks WHERE ({where}) AND scheduled_at < ? LIMIT 10",
             "title", lambda r: f"{time_shown(r['scheduled_at'])} {r['title']}", until)
        for name, text in memories:
            low = text.lower()
            if any(w in low for w in words):
                at = min(low.find(w) for w in words if w in low)
                texts.append(f"[memory {name}] {' '.join(text[max(0, at - 80):at + 200].split())}")
        found = rank_texts(question, texts, lambda line: {"text": line})
        if found:
            out.append(f"Q: {question}\n" + "\n".join(f"  {line}" for _s, line in found[:LOOK_FINDS]))
        else:
            out.append(f"Q: {question}\n  (nothing found)")
    return "\n".join(out)[:LOOK_CHARS]


#: Words that mark a taste in what the agent keeps of the user.
TASTE_WORDS = ("prefer", "like", "love", "hate", "dislike", "style", "taste", "colour", "color", "favourite",
               "favorite", "喜欢", "偏好", "讨厌", "风格", "颜色", "不要", "爱", "审美")


#: Their own words of taste, from their chats: at most this many sentences, the latest.
TASTES_SAID_MOST = 25


def tastes_of(memory_root: Optional[Path], db: Any = None) -> str:
    """WHAT THE USER LIKES AND DISLIKES (the user, 2026-11-17: "你的设计也可以retrieve 用户的preference来决定你设计的
    风格"; "加上" - their own words from their chats too): the sentences of their messages that say a taste, the latest
    first; the agent's memory index, and the lines of its memory files that say one."""
    out: List[str] = []
    if db is not None:
        said: List[str] = []
        likes = " OR ".join(["content LIKE ?"] * len(TASTE_WORDS))
        try:
            found = list(db.query(f"SELECT created_at, content FROM messages WHERE role = 'user' AND ({likes}) "
                                  "ORDER BY created_at DESC LIMIT 200", tuple(f"%{w}%" for w in TASTE_WORDS)))
        except Exception:
            found = []
        for one in found:
            for sentence in re.split(r"(?<=[。！？!?\n])|(?<=\. )", str(one["content"] or "")):
                sentence = " ".join(sentence.split())
                if len(sentence) > 4 and any(w in sentence.lower() for w in TASTE_WORDS) and sentence not in said:
                    said.append(sentence[:200])
                if len(said) >= TASTES_SAID_MOST:
                    break
            if len(said) >= TASTES_SAID_MOST:
                break
        if said:
            out.append("THEIR OWN WORDS OF TASTE (from their chats, latest first):\n" + "\n".join(f"- {s}" for s in said))
    if memory_root is None:
        return "\n\n".join(out)
    root = Path(memory_root)
    try:
        index = (root / "MEMORY.md").read_text(encoding="utf-8")[:1200].strip()
    except OSError:
        index = ""
    if index:
        out.append("WHAT THE AGENT KEEPS OF THEM (index):\n" + index)
    lines: List[str] = []
    try:
        files = sorted(root.glob("*.md"))
    except OSError:
        files = []
    for one in files:
        if one.name == "MEMORY.md":
            continue
        try:
            text = one.read_text(encoding="utf-8")[:6000]
        except OSError:
            continue
        for line in text.splitlines():
            low = line.lower()
            if any(word in low for word in TASTE_WORDS) and len(line.strip()) > 4:
                lines.append(f"- {' '.join(line.split())[:200]}")
    if lines:
        out.append("THEIR TASTES (from its notes):\n" + "\n".join(lines[:20]))
    return "\n\n".join(out)


#: The important tasks of the days drawn: at most this many; materials named for each, pictures offered for each.
MATERIALS_MOST, TASK_PICTURES_MOST = 12, 3
#: A task's sources at most - files opened and pages read, where a picture may be found (agent/playfind.py).
SOURCES_MOST = 10
#: A task takes this many minutes of their activity in the days drawn to be given a place; no count fixed. One of less
#: but at least SMALL_MINUTES is a small task: grouped with others like it into one whole scene.
TASK_MINUTES, SMALL_MINUTES = 60, 20
#: HOW OPEN A BUILDING IS (the user, 2026-11-18: "需要有一些半开放的设计"): walled round; open in front (a hall, its whole
#: front a row of pillars); round a court (its wings and back, the front open on a courtyard); a pavilion (a roof on
#: pillars, no walls) - api/web/play-regions.js lays each.
FORMS = ("closed", "open_front", "u_court", "pavilion")
#: How a place's sign may look (api/web/play.js PLAY_SIGN_STYLES).
SIGN_STYLES = ("wood", "stone", "metal", "scroll", "neon", "gold", "red", "pink")


def _score_minutes(said: Dict[str, Any], db: Any, members: List[str]) -> float:
    return float(said.get("minutes") or 0) if "minutes" in said else _states_minutes(db, members)


def _states_day_minutes(db: Any, members: List[str]) -> Dict[str, float]:
    """The time a task took each day (the user's own days): each state's minutes - its own, else its span no more than
    SPAN_ONLY_MOST - on the day it began; never more on a day than the time its states covered that day."""
    from datetime import datetime
    ids = [str(one) for one in members if one][-900:]
    if not ids:
        return {}
    try:
        rows = db.query(f"SELECT metadata, starts_at, ends_at FROM states WHERE id IN ({','.join('?' * len(ids))})", tuple(ids))
    except Exception:
        return {}
    said_by_day: Dict[str, float] = {}
    spans: Dict[str, List[Tuple[float, float]]] = {}
    for row in rows:
        try:
            began = datetime.fromisoformat(str(row["starts_at"]).replace("Z", "+00:00"))
            ended = datetime.fromisoformat(str(row["ends_at"]).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        try:
            said = max(0.0, float((json.loads(row["metadata"] or "{}") or {}).get("minutes") or 0.0))
        except (TypeError, ValueError):
            said = 0.0
        span = max(0.0, (ended - began).total_seconds() / 60)
        said = min(said, span) if said else min(span, SPAN_ONLY_MOST)
        day = began.astimezone().strftime("%Y-%m-%d")
        said_by_day[day] = said_by_day.get(day, 0.0) + said
        spans.setdefault(day, []).append((began.timestamp() / 60, began.timestamp() / 60 + said))
    out = {}
    for day, total in said_by_day.items():
        covered, end = 0.0, None
        for a, b in sorted(spans[day]):
            if end is None or a > end:
                covered, end = covered + b - a, b
            elif b > end:
                covered, end = covered + b - end, b
        out[day] = round(min(total, covered), 1)
    return {d: out[d] for d in sorted(out)}


#: The pets and the animals of the fields and woods: never placed as still things (the user, 2026-11-18: "要是动画item放上去
#: 不动，那你还是别放会动的item") - a land's few walk about on their own (api/web/play-act.js). A zoo's beasts and the sea's
#: fish stay ("这些不要移除"), and the statues, the robots, a wisp.
FIELD_ANIMALS = {"cat", "dog", "rabbit", "squirrel", "chicken", "cow", "sheep", "goat", "deer", "owl", "eagle"}


def alive(kind: str) -> bool:
    """Whether a kind is one of the animals that only walk about, never stand still."""
    return kind in FIELD_ANIMALS


def task_lineage(db: Any) -> Dict[str, Dict[str, Any]]:
    """What each task was born of (state_tasks.born_of): joined into another, merged from some, split from one - and
    whether it was retired since ("retired": a merge undone within the hour, 2026-10-17, is no join to follow)."""
    try:
        rows = list(db.query("SELECT id, born_of, retired_at FROM state_tasks WHERE scope = 'live'"))
    except Exception:
        return {}
    out = {}
    for row in rows:
        try:
            born = json.loads(row["born_of"] or "{}")
        except ValueError:
            continue
        if isinstance(born, dict):
            out[str(row["id"])] = {**born, **({"retired": True} if row["retired_at"] else {})}
    return out


def _project_day_minutes(db: Any, project_id: str) -> Dict[str, float]:
    """A PROJECT'S TIME EACH DAY, ALL OF IT (2026-11-18: its row lists only its last 600 states - Personal Agent's
    reached back 12 days of its 37): from the run tasks it is made of (state_run_tasks, kept whole), each one's minutes
    shared over the days (the user's own) its time ran in. {} when it has none - not a project, or from before them."""
    from datetime import datetime, timedelta
    try:
        rows = list(db.query("SELECT minutes, starts_at, ends_at FROM state_run_tasks WHERE project_id = ? AND scope = 'live'",
                             (project_id,)))
    except Exception:
        return {}
    out: Dict[str, float] = {}
    for row in rows:
        try:
            began = datetime.fromisoformat(str(row["starts_at"]).replace("Z", "+00:00")).astimezone()
            ended = datetime.fromisoformat(str(row["ends_at"]).replace("Z", "+00:00")).astimezone()
            minutes = max(0.0, float(row["minutes"] or 0))
        except (TypeError, ValueError):
            continue
        span = (ended - began).total_seconds()
        if span <= 0:
            day = began.strftime("%Y-%m-%d")
            out[day] = out.get(day, 0.0) + minutes
            continue
        at = began
        while at < ended:                                # its minutes by the share of its span on each day
            nxt = min(ended, (at + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0))
            day = at.strftime("%Y-%m-%d")
            out[day] = out.get(day, 0.0) + minutes * (nxt - at).total_seconds() / span
            at = nxt
    return {d: round(out[d], 1) for d in sorted(out)}


def _states_days(db: Any, members: List[str]) -> List[str]:
    """The days (the user's own) a task's states were in - each day it was worked on."""
    return sorted(_states_day_minutes(db, members))


#: The most a state that said no minutes of its own counts, in minutes.
SPAN_ONLY_MOST = 180


def _states_minutes(db: Any, members: List[str]) -> float:
    """How long a task's states took, in minutes: each state's own minutes (its metadata), no more than its span - its
    span when it said none (heartbeat/states/task_projects.py worked_minutes) - and never more than the time they
    covered together (2026-11-18: states that overlapped were each counted whole, a six-day task 269 hours)."""
    from datetime import datetime
    ids = [str(one) for one in members if one][:400]
    if not ids:
        return 0.0
    try:
        rows = db.query(f"SELECT metadata, starts_at, ends_at FROM states WHERE id IN ({','.join('?' * len(ids))})", tuple(ids))
    except Exception:
        return 0.0
    total, spans = 0.0, []
    for row in rows:
        try:
            said = max(0.0, float((json.loads(row["metadata"] or "{}") or {}).get("minutes") or 0.0))
        except (TypeError, ValueError):
            said = 0.0
        try:
            began = datetime.fromisoformat(str(row["starts_at"]).replace("Z", "+00:00"))
            ended = datetime.fromisoformat(str(row["ends_at"]).replace("Z", "+00:00"))
            span = max(0.0, (ended - began).total_seconds() / 60)
            # A state that said no minutes counts its span - but never more than SPAN_ONLY_MOST (one left open from
            # 09-18 to 09-30 counted eleven days).
            said = min(said, span) if said else min(span, SPAN_ONLY_MOST)
            spans.append((began.timestamp() / 60, began.timestamp() / 60 + said))
        except (TypeError, ValueError):
            pass
        total += said
    covered, end = 0.0, None
    for a, b in sorted(spans):
        if end is None or a > end:
            covered += b - a
            end = b
        elif b > end:
            covered += b - end
            end = b
    if spans:
        total = min(total, covered)
    return round(total, 1)


def important_tasks(db: Any, since: str, until: str) -> List[Dict[str, Any]]:
    """THE IMPORTANT TASKS OF THESE DAYS, each with its materials (the user, 2026-11-17: "每个重要的task都有单独的房间/
    房子/景色之类，里面最好有task相关的item,可以从task的素材里找"): the tasks alive then, by the importance the agent
    gave them, else by the time they took; for each, what its states were seen with - files, pages, messages by their
    titles, and pictures (their kept copies, to frame). Never the screen's pictures."""
    try:
        rows = list(db.query("SELECT id, members, described, created_at, updated_at FROM state_tasks WHERE updated_at >= ? AND created_at < ? "
                             "AND (retired_at IS NULL OR retired_at >= ?)", (since, until, since)))
    except Exception:
        return []
    scored = []
    for row in rows:
        try:
            said = json.loads(row["described"] or "{}")
            members = json.loads(row["members"] or "[]")
        except ValueError:
            continue
        title = " ".join(str(said.get("title") or "").split())
        if not title:
            continue
        importance = said.get("importance")
        importance = int(importance) if str(importance or "").isdigit() else 0
        minutes = float(said.get("minutes") or 0)
        if "minutes" not in said:
            # A TASK FROM BEFORE ITS TIME WAS COUNTED (tasks made before 2026-10-19 have none - the project round began
            # counting then): its time from its states, each its own minutes held to its span, as that round counts.
            minutes = _states_minutes(db, members)
        # EVERY TASK THAT TOOK AN HOUR, NO COUNT FIXED (the user, 2026-11-17: "你理论上不要用固定的重要任务个数，只要比如总activity
        # 超过1小时就算之类"), work and leisure alike ("包括lesisure task 也要作为一个空间").
        if minutes < SMALL_MINUTES:
            continue
        scored.append((importance * 1000 + minutes, row["id"], title, said, members,
                       [str(row["created_at"] or "")[:10], str(row["updated_at"] or "")[:10]]))
    scored.sort(key=lambda one: -one[0])
    chosen = scored
    measured = project_measures(db)
    out = []
    for _score, task_id, title, said, members, lived in chosen:
        materials, pictures, sources = [], [], []
        ids = [str(one) for one in members][-200:]
        if ids:
            marks = ",".join("?" * len(ids))
            try:
                found = list(db.query(f"SELECT kind, title, copies, location FROM state_materials WHERE state_id IN ({marks}) "
                                      f"AND kind IN ('file', 'page', 'message', 'picture') ORDER BY created_at DESC LIMIT 80",
                                      tuple(ids)))
            except Exception:
                found = []
            seen = set()
            for one in found:
                name = " ".join(str(one["title"] or "").split())[:100]
                if one["kind"] == "picture" and len(pictures) < TASK_PICTURES_MOST:
                    try:
                        path = str(json.loads(one["copies"] or "{}").get("picture") or "")
                    except ValueError:
                        path = ""
                    if path and Path(path).is_file():
                        pictures.append({"id": f"task-{task_id}-{len(pictures) + 1}", "path": path,
                                         "what": name or "a picture of this task", "when": ""})
                        continue
                if name and name not in seen and len(materials) < MATERIALS_MOST:
                    seen.add(name)
                    materials.append(f"{one['kind']}: {name}")
                    # WHERE A PICTURE MAY BE FOUND FOR IT (agent/playfind.py): a file they opened, a page they read.
                    where = str(dict(one).get("location") or "").strip()
                    if where and len(sources) < SOURCES_MOST and (
                            (one["kind"] == "page" and re.match(r"(?i)^https?://", where))
                            or (one["kind"] == "file" and Path(where).suffix.lower() in playfind.IMAGE_SUFFIXES + (".pdf",))):
                        sources.append({"id": f"src-{task_id}-{len(sources) + 1}", "kind": one["kind"], "title": name,
                                        "where": where})
        weight = minutes_of(said) + 3 * len(members)
        day_minutes = _project_day_minutes(db, task_id) or _states_day_minutes(db, members)
        # Its measures from its whole history; a task without run tasks (from before they were kept) measured by
        # what it has - its time, its days, its states, what it was seen with.
        own_minutes = minutes_of(said) or _states_minutes(db, members)
        measures = measured.get(task_id) or {"hours": round(own_minutes / 60, 2), "switches": len(day_minutes),
                                             "days": len(day_minutes), "places": 0,
                                             "deliverables": 0.5 * len(materials), "pieces": len(members)}
        complexity = complexity_of(measures)
        out.append({"id": task_id, "title": title[:80], "summary": " ".join(str(said.get("summary") or "").split())[:240],
                    **({"leisure": True} if str(said.get("kind") or "") == "leisure" else {}),
                    **({"small": True} if _score_minutes(said, db, members) < TASK_MINUTES else {}),
                    "lived": lived,                       # when the task was alive: its place is dated by it
                    "day_minutes": day_minutes,           # its ties
                    "measures": measures, "complexity": complexity, "fill": fill_of(complexity),   # its richness
                    "story": project_story(db, task_id, until) if task_id in measured else [],     # how it grew
                    "materials": materials, "pictures": pictures, "sources": sources, "weight": weight,
                    "scale": task_scale(weight),
                    "things": task_things(weight, len(materials) + len(pictures))})
    return out


#: THEIR FILES BY NAME, for a thing's picture (the user, 2026-11-22: the local index removed - "remove it"): at most
#: so many files looked at a search, and so many found.
NAMES_LOOKED_MOST, NAMES_FOUND_MOST = 20_000, 8
#: Words a card or a picture asked for says that find no file by its name.
NAMES_COMMON = frozenset({"the", "and", "for", "with", "from", "into", "its", "their", "this", "that", "his", "her",
                          "picture", "screenshot", "image", "photo", "page", "file", "files", "folder", "showing",
                          "shows", "view", "open", "new", "old", "one", "some"})


def files_by_name(db: Any, learning_places: Any, config: Any, words: str, task: str,
                  directories: Any = (), most: int = NAMES_FOUND_MOST) -> List[Dict[str, Any]]:
    """THEIR FILES FOR A THING'S PICTURE, BY NAME (the user, 2026-11-20: "让他支持找文件"; 2026-11-22: no local index):
    the folders it was seen in (its `directories`, the user, 2026-11-24: "允许他搜相关文件") - lifted to their roots
    (learning/places.py `task_folders`, never the application's own nor what was deleted from the learning) - looked
    through for files whose NAME holds the card's words (`names_in`). [] with no folder or nothing found. (The folders
    its project's tasks named went with the tasks - the grouping stopped, the user, 2026-11-28.)"""
    if not str(task or "").strip() or learning_places is None or not str(words or "").strip():
        return []
    folders: List[str] = []
    seen_in = [str(one) for one in directories or () if str(one or "").strip()][:5]
    if seen_in:
        try:
            for one in learning_places.task_folders([{"resources": [{"kind": "other", "where": where}
                                                                    for where in seen_in]}]):
                if one not in folders:
                    folders.append(one)
        except Exception:
            log.debug("a task's own folders could not be read for its files", exc_info=True)
    return names_in(folders, words, config, never=getattr(learning_places, "never", ()) or (), most=most)


def names_in(folders: List[Any], words: str, config: Any = None, never: Any = (),
             most: int = NAMES_FOUND_MOST) -> List[Dict[str, Any]]:
    """THE FILES IN THESE FOLDERS WHOSE NAME HOLDS THESE WORDS - the most of them first, then the latest changed: each
    {"path", "folder" (the folder of these it was found in)}. Names only: no file is opened. Never a privacy folder's
    or file (common/privacy_folders.py), one named
    like a secret, one only in the cloud, nor a folder a walk leaves alone (common/walk_rules.py) or `never`. At most
    NAMES_LOOKED_MOST files looked at."""
    import os
    from ..common.privacy_folders import is_private, roots as private_roots
    from ..common.walk_rules import cloud_only, secret_name, skipped_folder
    from ..common.words import words as words_of
    wanted = [one for one in dict.fromkeys(words_of(words))
              if one not in NAMES_COMMON and (len(one) >= 3 or not one.isascii())]
    if not wanted:
        return []
    kept_out = [Path(str(one)) for one in never or ()]
    private = (lambda path: is_private(path, config)) if private_roots(config) else (lambda path: False)
    found: List[Tuple[int, float, str, str]] = []
    looked = 0
    for folder in folders or []:
        root = Path(str(folder))
        try:
            if not root.is_dir() or private(root):
                continue
        except OSError:
            continue
        for current, dirs, names in os.walk(root):
            here = Path(current)
            dirs[:] = [d for d in dirs if not skipped_folder(here / d, kept_out) and not private(here / d)]
            for name in names:
                looked += 1
                lowered = name.lower()
                hits = sum(1 for one in wanted if one in lowered)
                if not hits or secret_name(name):
                    continue
                path = here / name
                try:
                    info = path.stat()
                except OSError:
                    continue
                if cloud_only(info, name) or private(path):
                    continue
                found.append((-hits, -float(info.st_mtime), str(path), str(root)))
            if looked >= NAMES_LOOKED_MOST:
                break
        if looked >= NAMES_LOOKED_MOST:
            break
    found.sort()
    return [{"path": path, "folder": root} for _hits, _changed, path, root in found[:max(0, int(most))]]


#: A FILE'S FIRST LINES, TOLD TO A KEEPSAKE'S PAINTING (first_lines; the user, 2026-11-24: "允许他搜相关文件"): only
#: these kinds of text - writing and code; never a table, a data file or a notebook (they may hold people's records) -
#: only one this large at most, and only its first bytes read.
FIRST_LINES_SUFFIXES = (".md", ".txt", ".rst", ".tex", ".py", ".r", ".js", ".ts", ".html", ".toml", ".yaml", ".yml")
FIRST_LINES_FILE_MOST, FIRST_LINES_READ = 2_000_000, 4096
_MAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def first_lines(path: Any, config: Any = None, most: int = 400) -> str:
    """THE FIRST LINES OF ONE OF THEIR FILES, AS A KEEPSAKE'S PAINTING IS TOLD THEM (the user, 2026-11-24: "允许他搜相关
    文件"): a text file of FIRST_LINES_SUFFIXES only, FIRST_LINES_FILE_MOST at most, its first FIRST_LINES_READ bytes
    read - never one in a privacy folder (common/privacy_folders.py), one named like a secret, one only in the cloud;
    what looks like a secret taken out (learning/scrub.py) and mail addresses too; its spacing folded, `most`
    characters at most. "" for any other."""
    from ..common.privacy_folders import is_private
    from ..common.walk_rules import cloud_only, secret_name
    source = Path(str(path or ""))
    try:
        if not source.name or source.suffix.lower() not in FIRST_LINES_SUFFIXES or secret_name(source.name):
            return ""
        if is_private(source, config) or not source.is_file():
            return ""
        info = source.stat()
        if info.st_size > FIRST_LINES_FILE_MOST or cloud_only(info, source.name):
            return ""
        with open(source, "rb") as handle:
            text = handle.read(FIRST_LINES_READ).decode("utf-8", errors="replace")
    except (OSError, ValueError):
        return ""
    try:
        from ..learning.scrub import scrub
        text = scrub(text)[0]
    except Exception:
        return ""                                        # no way to take a secret out: nothing told
    text = _MAIL.sub("[removed]", text)
    return " ".join(text.replace("�", " ").split())[:max(0, int(most))]


def minutes_of(said: Dict[str, Any]) -> float:
    try:
        return float(said.get("minutes") or 0)
    except (TypeError, ValueError):
        return 0.0


#: A TASK'S PLACE AS LARGE AS THE TASK (the user, 2026-11-17: "房间的大小，细节度和task耗时，复杂度呈正比"): its weight -
#: the minutes it took and three for each state it holds - to a size, and to how many of its things to add at a time.
TASK_SCALES = ((180, "first"), (600, "full"), (1500, "large"), (float("inf"), "estate"))


#: BOTH LANGUAGES (PlayWorld._translate): how many places' and things' words are asked for at a time; how long each
#: may be.
TASK_TRANSLATE = "play_world_translate"
TRANSLATE_MOST = 60
TRANSLATE_RULE = 2          # 2: only proper nouns kept (2026-11-19) - what was put in under 1 is asked again once
#: Rounds of it in one growth at most - all of the world's words, against a runaway.
TRANSLATE_ROUNDS_MOST = 40
WORD_MOST = {"name": 60, "grounds_name": 60, "why": 500, "room_idea": 300, "summary": 400, "idea": 400, "design": 600,
             "floor_text": 12, "card_title": 80, "task_title": 120, **keepsakes.CARD_WORDS}
TRANSLATE_SYSTEM = """You put the words of a small world that pictures the user's life into @LANGUAGE@ - the language the user has chosen to see it in. Each entry is a place, a thing, a land, a line or a project; its fields are as they were written, in another language. Write each field in @LANGUAGE@ ONLY, EXPLICITLY (the user, 2026-11-19: "生成标牌什么的时候，都要explicitly给language") - never two languages mixed in one, never a sign left as it was - in the same warm, personal voice, as a native writer would say it, not word for word. A "name" and a "grounds_name" go on a sign: at most 24 characters in English, 10 in Chinese, never cut off; a "floor_text" is painted on a floor: at most 12 letters in English, 6 characters in Chinese; a "card_title" names a piece of their work: a few words. ONLY A PROPER NOUN IS KEPT AS IT IS (the user, 2026-11-19: "只有英文专有名词才不翻译") - a brand, a product, an app, a site, a person's or a place's own name (WaterMelon, ChatGPT, Bilibili, StarCatalog); every other word is translated, a project's descriptive name too ("Personalized Agent (WaterMelon)" is "个性化智能体（WaterMelon）", "Reading Club" is "读书会"), and words of another language mixed in are put into @LANGUAGE@ as well. Answer with only JSON: {"<the entry's key>": {"<field>": "<in @LANGUAGE@>", ...}, ...} - every entry, every field."""
#: The languages the world may be put into, as the model is told them.
TRANSLATE_LANGUAGES = {"en": "English", "zh": "Simplified Chinese"}
#: THE MAP'S PICTURES KEPT beside the world (PlayWorld.keep_minimap; play.js playMiniKept): this many blocks at most,
#: each picture this long at most.
MINIMAP_FILE, MINIMAP_BLOCKS_MOST, MINIMAP_BLOCK_MOST = "minimap.json", 4000, 400_000
#: The whole map as one picture, this long at most.
MINIMAP_WHOLE_MOST = 40_000_000
#: EACH ROOM'S DESIGN KEPT beside the world (PlayWorld._keep_design), used again when the world is drawn again and
#: the room is the same; this many rooms at most.
ROOM_DESIGNS_FILE, ROOM_DESIGNS_MOST = "room_designs.json", 400
#: WHAT WAS PUT INTO A LANGUAGE, REMEMBERED beside the world (PlayWorld._remembered_words) - kept when the world is
#: drawn again - this many at most for each language.
TRANSLATED_FILE, TRANSLATED_MOST = "translated.json", 30000
#: THE SMALL MODEL FOR THE SHORT, JUDGING CALLS (the user, 2026-11-20: "适合换：翻译、找图、看图、选主题、心情、事件、看一眼
#: ... 你可以试试"): put into the language shown, the picture found and looked at, the themes, the feeling of the days
#: and its land, the month's events, the look of the days. The designs (rooms, pieces, materials, muses) stay on the
#: large model.
#: The feeling's two calls are gone (2026-11-24): the land's look that took their place (play_world_land_check) is on
#: the large model - it decides whether a land opens ("never put a new step on the small model").
#: The signs' translation is on the large model again (2026-11-24): on a day's calls the small one wrote 18 of 102
#: signs over their length and the large 3, for about $0.18 a day more - the user: "这个可以变成大模型".
SMALL_TASKS = frozenset({"play_world_find", "play_world_find_look", "play_world_themes",
                         "play_world_events", "play_world_look"})


def role_of(task: str) -> str:
    """The model a Play call is made on: the small one ("fast_reply") for SMALL_TASKS, else the primary - a task
    tagged with its cause ("play_world_room:grown", PlayWorld.cause_task) as its task alone."""
    return "fast_reply" if str(task).split(":", 1)[0] in SMALL_TASKS else "primary"
#: The work trees the world made for tasks without one, kept beside the world (PlayWorld._kept_trees).
TREES_FILE = "trees.json"
#: How many projects' muses are looked for in one growth; how many kinds a room's design is offered.
MUSE_PROJECTS = 4
#: A great ground's plan told this many of each task's cards; never a part of it (a whole land of its own).
GREAT_CARDS_TOLD = 80
GREAT_NOT_PARTS = ("mountain", "volcano", "peak", "sea_tunnel", "estate")
GREAT_GROUND_NOTE = """THIS IS A GREAT GROUND ("great_ground"): one project's whole work as ONE place - its plan given (its idea, \
the site and the human places it draws from, its parts where they lie, the ways through). Design its open ground as one: \
no part fenced from the next, things running across. SHOW THE TREE as its layout; SHOW ITS STAGES ("stages") along \
the way through it, in order - each stage's result standing finished where it is reached (its "result"), the stage \
under way half built, those to come waiting - one thing each saying "stage": <its n>; make ITS FEATURED STEPS \
("featured") the great things of the ground, each saying "card": <its card>."""
#: The world then: this many of its events at a place; shown, where its design chose none, on one of these.
NEWS_A_PLACE, NEWS_KIND = 3, "sign"
ROOM_THING_MOST = (2, 5)    # a room's things up to 2 x 5 tiles, either way round (_room_fit)
#: In a place filled in rows (PlayWorld._fill_rows), a way across every this many tiles.
THICK_ACROSS = 9
#: A TASK'S PLACES AS FULL AS IT IS COMPLEX (the user, 2026-11-18: "每个房间里的东西密度太小了 ... 我现在personal agent这个
#: project, 基本里面空余空间要小于50%"): fill_of(complexity_of(...)) of each of its places' floor holds things - the
#: model's own things there made large (PlayWorld._thicken), never things of the code's choosing.
#: A TASK'S COMPLEXITY, MEASURED MANY WAYS (the user, 2026-11-18: "这个任务的状态数 ÷ 3 + 资料数 这个公式太简单了，比如context
#: switch的数量，deliverable的数量，等等"; "根据我现在personal agent的task complexity, 估计一个ratio (equation), 每个项目的task
#: complexity都按照这个算 ... personal agent的task, 算出来的空地比例要小于一半"). From its whole history (its run tasks):
#: the hours given it, the times the user switched into it from something else, the days it was worked on, the places
#: (folders, sites) it reached, what it delivered (code, documents, data and main files one each; pages and chats a
#: half), and the pieces it was done in - each on a log scale, so none outweighs the rest by being large, weighted:
#:     C = sum(weight * log2(1 + measure))
#: and the share of each of its places that holds things:
#:     fill = FILL_MOST * (1 - exp(-C / FILL_SCALE)), free = 1 - fill.
#: Fitted on 2026-11-18 on real projects: the largest (this app) C 29.8, free 45%; a paper 21.5, 51%; long leisure video
#: 19.8, 54%; a research tool 17.4, 57%; an hour's task about 3, 89%. What it delivers weighs most, so long leisure is
#: not counted as complex work.
COMPLEXITY_WEIGHTS = (("hours", 1.0), ("switches", 0.5), ("days", 0.5), ("places", 0.3), ("deliverables", 1.5),
                      ("pieces", 0.5))
DELIVERABLE_KINDS = {"code": 1.0, "document": 1.0, "data": 1.0, "main": 1.0, "page": 0.5, "chat": 0.5, "other": 0.5}
FILL_MOST, FILL_SCALE = 0.65, 16.0


#: A PROJECT'S STORY, STEP BY STEP (the user, 2026-11-18: "你做的建筑是要对user有纪念意义的，比如一个project, 你要让user 看到他的
#: 成果是如何一步步变好的，比如personal agent一开始的demo是怎么样，后面又是怎么样这种"): a project's whole history in steps of
#: about ten days (the first, middle and last of each month), each what was done then and up to STORY_PICTURES of its
#: own pictures from then - the most colourful, none alike another of the story - shown as it looked at the time.
STORY_PICTURES, STORY_CANDIDATES = 2, 10


def story_step(day: str) -> str:
    """The step of the story a day falls in: "2026-10-1" for the 11th to the 20th of October."""
    d = int(day[8:10] or 1)
    return f"{day[:7]}-{0 if d <= 10 else 1 if d <= 20 else 2}"


def project_story(db: Any, task_id: str, until: str = "") -> List[Dict[str, Any]]:
    """Each step of a project's story up to `until`: its key, its days, what was done (its pieces' titles, the
    most time first), what the largest said of itself, and its pictures from then."""
    try:
        rows = list(db.query("SELECT starts_at, minutes, title, summary, states FROM state_run_tasks "
                             "WHERE project_id = ? AND scope = 'live' ORDER BY starts_at", (task_id,)))
    except Exception:
        return []
    steps: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        day = str(row["starts_at"] or "")[:10]
        if not day or (until and day > until[:10]):
            continue
        one = steps.setdefault(story_step(day), {"from": day, "to": day, "pieces": [], "states": []})
        one["to"] = max(one["to"], day)
        one["pieces"].append((float(row["minutes"] or 0), " ".join(str(row["title"] or "").split()),
                              " ".join(str(row["summary"] or "").split())))
        try:
            one["states"] += [str(s) for s in json.loads(row["states"] or "[]")]
        except ValueError:
            pass
    shown: List[int] = []
    out = []
    for key in sorted(steps):
        one = steps[key]
        pieces = sorted(one["pieces"], key=lambda p: -p[0])
        did = list(dict.fromkeys(title for _m, title, _s in pieces if title))[:4]
        pictures = []
        ids = list(dict.fromkeys(one["states"]))[-400:]
        if ids:
            try:
                found = list(db.query(f"SELECT created_at, title, copies FROM state_materials WHERE kind = 'picture' "
                                      f"AND state_id IN ({','.join('?' * len(ids))}) ORDER BY created_at", tuple(ids)))
            except Exception:
                found = []
            kept = []
            for row in found:
                try:
                    path = str(json.loads(row["copies"] or "{}").get("picture") or "")
                except ValueError:
                    path = ""
                if path and Path(path).is_file():
                    kept.append((str(row["created_at"] or ""), " ".join(str(row["title"] or "").split())[:100], path))
            every = max(1, len(kept) // STORY_CANDIDATES)
            looked = []
            for when, what, path in kept[::every][:STORY_CANDIDATES]:
                made = picture_print(path)
                if made and not any(prints_alike(made[0], s) for s in shown):
                    looked.append((made[1], when, what, path, made[0]))
            for colour, when, what, path, mark in sorted(looked, key=lambda p: -p[0]):
                if len(pictures) >= STORY_PICTURES or any(prints_alike(mark, s) for s in shown):
                    continue
                shown.append(mark)
                pictures.append({"id": f"story-{task_id}-{key}-{len(pictures) + 1}", "path": path,
                                 "what": what or "a picture of the work then", "when": when[:10],
                                 **({"plain": True} if colour < PLAIN_COLOUR else {})})
        out.append({"step": key, "from": one["from"], "to": one["to"], "did": did,
                    "said": (pieces[0][2] if pieces else "")[:240], "minutes": round(sum(p[0] for p in pieces)),
                    "pictures": pictures})
    return out


def complexity_of(measures: Dict[str, Any]) -> float:
    return round(sum(weight * math.log2(1 + max(0.0, float(measures.get(name) or 0)))
                     for name, weight in COMPLEXITY_WEIGHTS), 2)


def fill_of(complexity: float) -> float:
    """The share of a task's places' floor that should hold things, by its complexity."""
    return round(FILL_MOST * (1 - math.exp(-max(0.0, complexity) / FILL_SCALE)), 3)


def project_measures(db: Any) -> Dict[str, Dict[str, float]]:
    """Each project's measures from all its run tasks: hours, switches into it, days, places, deliverables, pieces."""
    try:
        rows = list(db.query("SELECT project_id, minutes, starts_at, places, resources FROM state_run_tasks "
                             "WHERE scope = 'live' ORDER BY starts_at"))
    except Exception:
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    last = None
    for row in rows:
        project = str(row["project_id"] or "")
        if not project:
            last = None
            continue
        one = out.setdefault(project, {"minutes": 0.0, "switches": 0, "days": set(), "places": set(),
                                       "made": {}, "pieces": 0})
        one["minutes"] += float(row["minutes"] or 0)
        one["pieces"] += 1
        one["days"].add(str(row["starts_at"] or "")[:10])
        if last != project:
            one["switches"] += 1                        # come to it from something else
        last = project
        try:
            one["places"] |= set((json.loads(row["places"] or "{}") or {}).keys())
        except (ValueError, AttributeError, TypeError):
            pass
        try:
            for res in json.loads(row["resources"] or "[]") or []:
                kind = str(res.get("kind") or "other")
                one["made"][(kind, str(res.get("where") or res.get("what") or ""))] = DELIVERABLE_KINDS.get(kind, 0.5)
        except (ValueError, AttributeError, TypeError):
            pass
    return {p: {"hours": round(o["minutes"] / 60, 2), "switches": o["switches"], "days": len(o["days"]),
                "places": len(o["places"]), "deliverables": round(sum(o["made"].values()), 1), "pieces": o["pieces"]}
            for p, o in out.items()}
#: A thing made large (an arrangement's "scale", and the large things that fill a great work's place): at most this
#: many times its own size every way.
SCALE_MOST = 6
PRINCIPLES = ("contrast", "consistency")
#: Small things that say no more made large - a candle, a crate - never the large things that fill a place.
NOT_LARGE = {"candle", "lamp", "lamp_post", "lantern", "signpost", "chest", "crate", "barrel", "pot", "plant", "stool",
             "chair", "counter", "sink", "hedge", "fireplace", "stove", "beehive", "well"}


def item_size(one: Dict[str, Any]) -> Tuple[int, int]:
    """A thing's tiles across and down: its kind's - times its scale for a picture of the user's alone, whose grain is
    its own; anything else drawn larger would only be coarser (the user, 2026-11-18: "对这种大的东西，一定要细粒度")."""
    if one.get("kind") == "widget" and one.get("widget") in widgets.WIDGETS:     # a progress widget: its own size
        return widgets.size_of(one["widget"])
    if one.get("kind") in ("piece", "keepsake"):         # a great piece: its own ground; a keepsake its own size
        return max(1, int(one.get("w") or 1)), max(1, int(one.get("h") or 1))
    sw, sh = ITEM_KINDS.get(one.get("kind") or "", {"size": (1, 1)})["size"]
    scale = max(1, min(SCALE_MOST, int(one.get("scale") or 1))) if one.get("picture") else 1
    return sw * scale, sh * scale


#: NO PICTURE TWICE, NONE ALIKE (the user, 2026-11-18: "我看你放了很多同样的terminal截图，又不美观本质上内容也很同质"): each
#: picture framed is known by a print of its shape (a 64-bit difference hash) and how much colour it has. One whose
#: print is within ALIKE_BITS of a picture already shown is not shown again; one with less colour than PLAIN_COLOUR (a
#: terminal, a blank page) is shown once in a place at most.
ALIKE_BITS = 10
PLAIN_COLOUR = 16.0


def picture_print(path: Any) -> Optional[Tuple[int, float]]:
    """A picture's print and its colourfulness (Hasler and Suesstrunk's measure); None when it cannot be read."""
    import math
    try:
        from PIL import Image
        with Image.open(path) as image:
            grey = list(image.convert("L").resize((9, 8)).getdata())
            small = list(image.convert("RGB").resize((48, 48)).getdata())
    except Exception:
        return None
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | int(grey[y * 9 + x] > grey[y * 9 + x + 1])
    rg = [r - g for r, g, _b in small]
    yb = [(r + g) / 2 - b for r, g, b in small]

    def spread(values: List[float]) -> Tuple[float, float]:
        mean = sum(values) / len(values)
        return mean, math.sqrt(sum((v - mean) ** 2 for v in values) / len(values))
    (mean_rg, sd_rg), (mean_yb, sd_yb) = spread(rg), spread(yb)
    return bits, math.hypot(sd_rg, sd_yb) + 0.3 * math.hypot(mean_rg, mean_yb)


def prints_alike(a: int, b: int) -> bool:
    return bin(a ^ b).count("1") <= ALIKE_BITS


def task_scale(weight: float) -> str:
    return next(name for limit, name in TASK_SCALES if weight < limit)


def task_things(weight: float, materials: int) -> int:
    return int(max(3, min(MOST_NEW_ITEMS, 3 + weight / 120 + materials / 2)))


def drawn_pixels(said: Any, most_w: int, most_h: int) -> Optional[Dict[str, Any]]:
    """A thing the agent drew, checked: up to ten colours, rows of digits (a colour each) or "." (none), no larger than
    its kind's. None when it is not a picture."""
    if not isinstance(said, dict):
        return None
    palette = [c for c in (said.get("palette") or []) if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c)][:10]
    rows = [re.sub(r"[^0-9.]", ".", str(r))[:most_w] for r in (said.get("rows") or [])][:most_h]
    if not palette or sum(1 for r in rows for ch in r if ch != ".") < 6:
        return None
    return {"palette": palette, "rows": rows}


def _task_line(described: Any) -> str:
    try:
        said = json.loads(described or "{}")
    except ValueError:
        return ""
    return " - ".join(str(said.get(key) or "") for key in ("title", "summary", "goal", "doing") if said.get(key))


def earliest_lived(db: Any) -> str:
    """When the first of what is kept of the user's days was."""
    found = []
    for sql in ("SELECT MIN(created_at) AS at FROM messages WHERE role = 'user'",
                "SELECT MIN(created_at) AS at FROM states",
                "SELECT MIN(first_at) AS at FROM reading_pieces", "SELECT MIN(created_at) AS at FROM todo_items",
                "SELECT MIN(created_at) AS at FROM state_projects"):
        try:
            row = db.query_one(sql)
            if row and row["at"]:
                found.append(str(row["at"]))
        except Exception:
            continue
    return min(found) if found else ""


def chat_pictures_offered(conversations: Any, conversation_id: str, folder: Path,
                          since: str = "", most: int = MOST_OFFERED) -> List[Dict[str, Any]]:
    """The pictures that went with the user's messages in the side panel, newest first - each its id, when, what is in
    it (its summary) and its file - for the world's frames."""
    out: List[Dict[str, Any]] = []
    try:
        messages = conversations.messages(conversation_id, limit=None)
    except Exception:
        return out
    for one in reversed(messages or []):
        picture = ((one.get("metadata") or {}).get("picture") or {})
        path = Path(folder) / str(picture.get("file") or "")
        when = str(one.get("created_at") or "")
        if not picture.get("file") or not path.is_file() or (since and when and when < since):
            continue
        out.append({"id": f"pic-{one.get('id')}", "when": time_shown(when), "path": str(path),
                    "what": str(picture.get("summary") or one.get("content") or "")[:400]})
        if len(out) >= most:
            break
    return out


__all__ = ["task_lineage", "PlayWorld", "ZONE_KINDS", "ITEM_KINDS", "cells", "chat_pictures_offered", "lived_between", "earliest_lived",
           "look_up", "TASK_LOOK", "tastes_of", "important_tasks",
           "TASK"]

def _minimap_clouds(said: Any) -> Optional[Dict[str, List[Dict[str, Any]]]]:
    """The cloud clumps of each block of the whole map (play.js playCloudClumps): numbers only, so many at most."""
    if not isinstance(said, dict):
        return None
    out: Dict[str, List[Dict[str, Any]]] = {}
    for key, clumps in list(said.items())[:MINIMAP_BLOCKS_MOST]:
        if not isinstance(key, str) or len(key) > 24 or not isinstance(clumps, list):
            continue
        kept = []
        for one in clumps[:200]:
            if isinstance(one, dict) and all(isinstance(one.get(k), (int, float)) for k in ("x", "y", "seed", "size")):
                kept.append({**{k: one[k] for k in ("x", "y", "seed", "size")},
                             **{k: True for k in ("far", "wisp") if one.get(k) is True}})
        out[key] = kept
    return out
