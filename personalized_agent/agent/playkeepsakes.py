"""EVERY THING A KEEPSAKE (the user, 2026-11-24: "你现在Play绘画的逻辑变一下。你现在的逻辑是有很多item,但是我现在希望场景里的每个
Item，都是有纪念意义的。每个item都先做一个画，然后设计一个对应的像素风object。允许场景里的item数量大大减少，但是每个都是很惊喜的，并且
要说明对应的意义，agent是如何设计的（设计的时候要参考muse的东西）"; then "还是允许大object, 我的意思是现在大小Object，每个object都有一个
agent设计的图片，然后要求每个object都严格和user的某个阶段/行为/deliverable/纪念意义的场景对应"; "另外要说明房间里的小item不要太多，
仅做简单装饰，核心还是keepsake"; "keepsake的东西每天的经历最多加3个，而不是画3个吧"; "那你所有的keepsakes需要有金光/高亮之类的").

WHAT A KEEPSAKE IS. Every thing the agent places in the world, small (in a room, up to 2 x 5 tiles) or large (a great
piece standing outdoors), but the room's bare structure: a few functional pieces of the catalogue (a bed, a table, a
lamp - `structure_of`), the walls, floors, roads, trees and other scenery, and a little plain decor held to a few a
room (DECOR_MOST). Each STRICTLY stands for ONE MOMENT OF THE USER'S OWN RECORD - a stage of their life, something they
did, a deliverable they made, a meaningful scene - taken from what the world already reads. It carries its `moment` -
what happened, when, which project or task, and the source id it came from. NO KEEPSAKE WITHOUT A MOMENT FOUND IN THE
RECORD: `read_conceived` refuses one, and the world lays none without it (PlayWorld._lay_keepsake).

ITS DESIGN BASIS IS THE STATE HEARTBEAT'S TASK DESCRIPTION (the user, 2026-11-24: "能不能让play画图用state heartbeat的task
description作为design基础，然后允许他搜相关文件"): a moment is A TASK of the state heartbeat (`moments_between`: each task
begun) or the work done for one (`world_moments`: its project's story steps, the deliverables handed over for it) -
told to the conceiving and painting calls WITH THAT TASK'S DESCRIPTION (`describe_task`: its title, what it is, its
summary, its line, its kind, its minutes, a short part of its to-do), and with THE NAMES OF ITS RELATED FILES (found
by code in the task's folders - PlayWorld._keepsake_files; the painting call the first lines of a few of them too).
The heartbeat's raw states, the calendar, their chat messages and the moods of the stretches are no longer moments
(their sources are kept in SOURCES only so that the keepsakes made from them before still load).

FEW, EACH A SURPRISE. One call a growth (play_world_keepsake_conceive) picks the moments worth one and says, for each,
what it is, why it will surprise, its size and the associations its paintings are searched for by (the muses are
paintings only since 2026-11-25; or the stretch's own feeling for a stage). Held by code (`within_caps`):
A BAR SET FROM THEIR OWN RECENT RECORD (`bar_of`, 2026-12-06) - every candidate's significance kept (`keep_scores`), the
bar the top BAR_SHARE of the last BAR_DAYS days' - a milestone always made; then at most DAY_MOST for each DAY OF THEIR
LIFE, a guard only - counted by the moment's own date, so a past day caught up on gets its own.

PAINTED FIRST, THEN MADE IN PIXELS FROM THE PAINTING, THEN LOOKED AT ONCE: play_world_keepsake_paint draws the moment
(SVG 128 x 128, in the muse's way - cleaned by playpieces.clean_svg, rendered by render_svg, kept as a picture beside
the world); play_world_keepsake_pixels designs the object from it (a small one in pixels, 16 a tile; a large one a
great piece's picture at playpieces' units); play_world_keepsake_look looks once and puts it right.

KEPT, NEVER REDRAWN: each in the world (its item) and in the keepsakes library beside it (KEEPSAKES_FILE, like
made.json), with the world it was made for. EACH ONE OF A KIND (the user, 2026-11-25: "不要re-use了"): a world drawn
again never lays one of a world before - it makes its own (`of_world`).
"""

from __future__ import annotations

import base64
import io
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import playcatalogue as catalogue
from . import playpieces as pieces

TASK_KEEPSAKE_CONCEIVE = "play_world_keepsake_conceive"
#: THE PAINTINGS ITS DESIGN STARTS FROM, FOUND ON THE WEB BY ITS ASSOCIATIONS (the user, 2026-11-24: "你设计的时候，是先基于内容
#: 做联想，然后基于这些联想搜索至少2张图，以这个为基础做设计。（注意，现在所有的物品设计，不管大件小件都只找画）").
TASK_KEEPSAKE_FIND = "play_world_keepsake_find"
TASK_KEEPSAKE_PAINT = "play_world_keepsake_paint"
TASK_KEEPSAKE_PIXELS = "play_world_keepsake_pixels"
TASK_KEEPSAKE_LOOK = "play_world_keepsake_look"
TASKS = (TASK_KEEPSAKE_CONCEIVE, TASK_KEEPSAKE_FIND, TASK_KEEPSAKE_PAINT, TASK_KEEPSAKE_PIXELS, TASK_KEEPSAKE_LOOK)
#: ITS ASSOCIATIONS, EACH TIED TO A WORD OF ITS MOMENT: at least, at most. ITS PAINTINGS FOUND: at least (none made
#: without them - tried again at a later growth), at most kept, and at most looked at as pictures.
ASSOCIATIONS_LEAST, ASSOCIATIONS_MOST = 2, 5
PAINTINGS_LEAST, PAINTINGS_MOST, PAINTINGS_SEEN = 2, 4, 3
KEEPSAKES_FILE = "keepsakes.json"
#: THE CAPS, HELD BY CODE (the user, 2026-11-24): about this many in one room (or open place), in one land; new in one
#: growth; for one day of their life (the moment's own date - "每天的经历最多加3个，而不是画3个").
#: ONE CAP ONLY: AT MOST DAY_MOST FOR EACH DAY OF THEIR LIFE (the user, 2026-11-24: "这个也太少了，我本来说的是每天最多3个"
#: - "其它的限制都没有"): no cap a room, a land or a growth any more (2, 8 and 3 before) - a growth catching up on a
#: stretch of STEP_DAYS keeps up to DAY_MOST for each of its days (GROWTH_MOST: that many asked at most, the days of a
#: catch-up stretch times DAY_MOST). Where a keepsake can stand is still found for each (a place with room for it).
#: NO LONGER THE DAY'S NUMBER BUT A GUARD (the user, 2026-12-06: fewer drawn in all, "但是不要强制限制每天（因为确实有的时候
#: 有的天就会有很多achievement, 有的天没有）" - the bar below decides; at most 5 a day only against a run gone wrong).
DAY_MOST = 5
GROWTH_MOST = DAY_MOST * 16          # a catch-up stretch is 15 days now (playworld STEP_DAYS), a day's spare
#: THE BAR, FROM THEIR OWN RECENT RECORD (the user, 2026-12-06: "能不能根据用户实际activity动态算threashold"): every
#: candidate the conceiving call lists is kept with its significance (library "scores", BAR_KEPT_DAYS days of their life);
#: the bar is the significance the top BAR_SHARE of the last BAR_DAYS days' candidates reach - more achievements, more
#: kept, a quiet stretch fewer - never under BAR_LEAST; a milestone always made. Till the scores reach back BAR_WARM_DAYS
#: days, the bar is BAR_START.
BAR_SHARE, BAR_DAYS, BAR_WARM_DAYS, BAR_KEPT_DAYS = 0.35, 30, 14, 60
BAR_START, BAR_LEAST = 7.0, 6.0
#: HALF-MADE, FINISHED LATER (the user, 2026-12-06: "已经花的钱不白扔"): a keepsake whose paintings were found and whose
#: painting was made, but whose object could not be read, is kept in HALF_MADE_DIR beside the world - its paintings'
#: pictures too - and the next growth goes on from its object, not from its search; HALF_MADE_TRIES tries in all, then
#: given up (its moment offered again as any other).
HALF_MADE_DIR, HALF_MADE_TRIES = "half_made", 3
# (Kept for what reads them: no longer caps.)
ROOM_MOST, LAND_MOST = 0, 0
#: A ROOM'S SMALL THINGS FEW (the user, 2026-11-24: "房间里的小item不要太多，仅做简单装饰，核心还是keepsake"; then
#: "没有含义的东西还是太多了，可能再砍一半" - halved, 8 and 4 before): its bare pieces (a bed, a table, a lamp among them) at
#: most STRUCTURE_MOST, its plain decor at most DECOR_MOST, counted with what is there - a room over them keeps what it
#: has and is given nothing more plain; scenery outdoors not counted.
STRUCTURE_MOST, DECOR_MOST = 4, 2
#: The painting's canvas; a small keepsake's size at most (a room's things: up to 2 x 5, either way round); a large
#: one's, in tiles (a great piece's ground).
PAINTING_SIDE = 128
SMALL_MOST = (2, 5)
LARGE_W, LARGE_H = (3, 8), (2, 6)
#: A MOMENT'S WEIGHT (the user, 2026-11-24: "画大件设计的时候，和场景大小/物品多少无关，只有在用户取得significant achievenment
#: (milestone deliverable, memorable achievement)才会画"): a LARGE keepsake only for a "milestone" - a deliverable that
#: marks a stage (a paper submitted, a release shipped, a project finished) or a memorable achievement - said with its
#: evidence; any other is "ordinary", and a large one asked for it is made small (`read_conceived`).
WEIGHTS = ("milestone", "ordinary")
#: Moments told to the conceiving call at most; places offered; a painting's SVG told to the next calls, at most.
MOMENTS_TOLD, PLACES_TOLD, SVG_TOLD = 40, 30, 14000
#: Where a moment comes from (its `source`) - every source a keepsake was ever made from, so that the old ones still
#: load and lay (PlayWorld._lay_keepsake).
SOURCES = ("task", "story", "deliverable", "state", "calendar", "mood", "chat",
           # v4-light: a day's milestone, as Play read it (agent/playdigest.py).
           "milestone")
#: WHERE A NEW MOMENT COMES FROM NOW (the user, 2026-11-24: "用state heartbeat的task description作为design基础"): a state
#: heartbeat task, or the work done for one - its story's steps and the deliverables handed over for it.
MOMENT_SOURCES = ("task", "story", "deliverable", "milestone")
#: What a moment keeps in the library and the world (its description and its files are told to the calls only).
MOMENT_KEPT = ("id", "source", "source_id", "when", "what", "project", "task")
#: A TASK'S DESCRIPTION AS IT IS TOLD (describe_task): each field at most so long; its to-do at most TODO_TOLD in all.
DESCRIBED_MOST = {"title": 100, "what_it_is": 300, "line": 300, "summary": 600}
TODO_TOLD = 600
#: ITS RELATED FILES (PlayWorld._keepsake_files): told to the conceiving call by name, at most FILES_CONCEIVE a task for
#: at most FILE_TASKS_MOST tasks; to the painting call at most FILES_PAINT by name, the first lines of at most
#: FIRST_LINES_FILES of them, FIRST_LINES_MOST characters each.
FILES_CONCEIVE, FILE_TASKS_MOST, FILES_PAINT, FIRST_LINES_FILES, FIRST_LINES_MOST = 5, 6, 8, 3, 400

#: THE BARE STRUCTURE (the user chose, 2026-11-24: "keep a few functional pieces (bed, table, lamp) from the catalogue as
#: the room's bare structure"): what may still be laid as a plain thing - a room's furniture, an open place's scenery.
FURNITURE = frozenset({"bed", "bunk_bed", "table", "dining_table", "desk", "school_desk", "chair", "armchair", "stool",
                       "sofa", "bench", "lamp", "lamp_post", "wardrobe", "cabinet", "bookshelf", "bookcase", "kitchen",
                       "kitchenette", "stove", "sink", "counter", "fireplace", "window", "rug", "lab_bench", "cubicle",
                       "lockers"})
SCENERY = frozenset({"tree", "pine", "bush", "hedge", "flowerbed", "plant", "flowerpot", "crops", "sunflower", "well"})
_FURNITURE_WORDS = re.compile(r"\b(bed|table|lamp|chair|stool|bench|desk|sofa|couch|wardrobe|cabinet|shelf|shelves|"
                              r"bookshelf|cupboard|dresser|counter|stove|sink)\b", re.I)
_SCENERY_WORDS = re.compile(r"\b(tree|trees|bush|hedge|grass|fern|rock|rocks|boulder|stone|shrub|flower|flowers|reed|"
                            r"reeds|log|stump|pine|palm|cactus|mushroom|weed|sapling|vine|plant|plants|sprout|crop|crops|"
                            r"wheat|corn)\b", re.I)
#: Never plain decor: what the agent draws or a picture of theirs makes (a keepsake's way now), a great piece, a widget.
NOT_PLAIN = frozenset({"frame", "statue_of", "banner", "poster", "pixel_art", "pixel_art_large", "pixel_art_huge",
                       "pixel_art_wide", "wall_art", "piece", "widget", "keepsake", "paint", "signpost"})


def structure_of(kind: str, spec: Optional[Dict[str, Any]] = None) -> str:
    """WHAT A PLAIN THING IS NOW: "furniture" (a room's bare piece), "scenery" (what grows and stands outdoors),
    "decor" (a little plain thing, few a room), or "" - not to be laid as a plain thing at all (a drawn thing, a
    picture made a thing, a piece, a widget: the keepsakes are those now)."""
    kind = str(kind or "")
    spec = spec or {}
    if kind in FURNITURE:
        return "furniture"
    if kind in SCENERY:
        return "scenery"
    if kind in NOT_PLAIN or spec.get("pixels") or spec.get("picture") or kind.startswith("widget"):
        return ""
    what = str(((catalogue.catalogue().get("things") or {}).get(kind) or {}).get("what") or "")
    if what and _SCENERY_WORDS.search(what):
        return "scenery"
    if what and _FURNITURE_WORDS.search(what):
        return "furniture"
    w, h = tuple(spec.get("size") or catalogue.size_of(kind) or (1, 1))
    return "decor" if w * h <= 2 else ""


def hold_plain(things: Iterable[Dict[str, Any]], spec_of: Any, there: Iterable[Dict[str, Any]] = (),
               open_air: bool = False) -> List[Dict[str, Any]]:
    """A ROOM'S PLAIN THINGS HELD FEW (the user, 2026-11-24): of `things` (each with its "kind") those that may be laid
    - its furniture to STRUCTURE_MOST and its decor to DECOR_MOST, counting what is `there` already; scenery in an open
    place not counted; anything else (a drawn thing, a piece) let go. In their order."""
    counts = {"furniture": 0, "decor": 0, "scenery": 0}
    for one in there:
        if one.get("keepsake"):
            continue
        made = structure_of(str(one.get("kind") or ""), spec_of(str(one.get("kind") or "")))
        if made:
            counts[made] += 1
    most = {"furniture": STRUCTURE_MOST, "decor": DECOR_MOST, "scenery": 10 ** 6 if open_air else STRUCTURE_MOST}
    kept = []
    for one in things:
        made = structure_of(str(one.get("kind") or ""), spec_of(str(one.get("kind") or "")))
        if not made or counts[made] >= most[made]:
            continue
        counts[made] += 1
        kept.append(one)
    return kept


# -- the moments of their record --------------------------------------------------------------------------------------
def _short(text: Any, most: int) -> str:
    return " ".join(str(text or "").split())[:most]


def _short_words(text: Any, most: int) -> str:
    """WORDS FOR THE CARD, at most `most` characters - and, when they must be cut, cut at the end of the last whole
    sentence (or word) within them, never in the middle of one (the user, 2026-11-24: "你好像被truncate了"). For prose
    only: a date or an id is cut by `_short`."""
    said = " ".join(str(text or "").split())
    if len(said) <= most:
        return said
    cut = said[:most]
    end = max(cut.rfind(mark) for mark in ("。", "！", "？", ". ", "! ", "? ", "；", "; "))
    if end >= most // 2:
        return cut[:end + 1].rstrip()
    space = cut.rfind(" ")
    return (cut[:space] if space >= most // 2 else cut).rstrip(" ,，、;；:") + "…"


def moment(source: str, ident: str, when: str, what: str, project: str = "", task: str = "") -> Optional[Dict[str, Any]]:
    """One moment as a keepsake keeps it - None when it says no time or nothing of what happened."""
    when, what = _short(when, 10), _short(what, 300)
    if source not in SOURCES or not ident or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", when) or not what:
        return None
    return {"id": f"{source}:{ident}"[:120], "source": source, "source_id": str(ident)[:100], "when": when,
            "what": what, **({"project": _short(project, 120)} if project else {}),
            **({"task": str(task)[:40]} if task else {})}


def kept_moment(one: Dict[str, Any]) -> Dict[str, Any]:
    """A moment as the library and the world keep it - its own fields (MOMENT_KEPT), never its task's description,
    its folders nor its files' names (told to the calls only): a keepsake's moment the same shape as before."""
    return {k: one[k] for k in MOMENT_KEPT if one.get(k)}


def describe_task(said: Any) -> Dict[str, Any]:
    """A STATE HEARTBEAT TASK'S DESCRIPTION, AS A KEEPSAKE'S DESIGN STARTS FROM IT (the user, 2026-11-24: "用state heartbeat
    的task description作为design基础"): from its `described` (heartbeat/states/project_round.py) - its title, what it is
    (its line, in the language shown), its summary, its line (in English) where that says something else, its kind
    (work or leisure), the minutes it took, and A SHORT PART OF ITS TO-DO (its steps, done ones marked; TODO_TOLD
    characters in all) - each field bounded. Never its folders (`directories`: code looks in them, the model is told
    only the files' names), nor its to-do's log. {} with no title."""
    if not isinstance(said, dict):
        return {}
    out: Dict[str, Any] = {}
    for key, most in DESCRIBED_MOST.items():
        text = _short(said.get(key) or (said.get("line_display") if key == "what_it_is" else ""), most)
        if text and text not in out.values():
            out[key] = text
    if not out.get("title"):
        return {}
    if str(said.get("kind") or "") in ("work", "leisure"):
        out["kind"] = str(said["kind"])
    try:
        minutes = round(float(said.get("minutes") or 0))
        if minutes > 0:
            out["minutes"] = minutes
    except (TypeError, ValueError):
        pass
    steps: List[str] = []
    told = 0
    for step in said.get("todo") or []:
        text = _short(step.get("text") if isinstance(step, dict) else step, 200)
        if not text:
            continue
        line = ("[done] " if isinstance(step, dict) and step.get("done") else "") + text
        if told + len(line) > TODO_TOLD:
            break
        steps.append(line)
        told += len(line) + 2
    if steps:
        out["to_do"] = steps
    return out


def _directories(said: Any) -> List[str]:
    """The folders a task was seen in (its `directories`) - for code to look for its files in, never told."""
    found = said.get("directories") if isinstance(said, dict) else None
    return [str(one)[:400] for one in found or [] if isinstance(one, str) and one.strip()][:5]


def task_descriptions(db: Any, task_ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    """EACH TASK'S DESCRIPTION, BY ITS ID (state_tasks), read only: {id: {"described": describe_task(...), "directories":
    [...]}} - the story's steps and the deliverables of a task given what their task is (PlayWorld._keepsakes)."""
    ids = [str(one) for one in dict.fromkeys(task_ids or []) if str(one or "").strip()][:200]
    if not ids:
        return {}
    try:
        rows = list(db.query(f"SELECT id, described FROM state_tasks WHERE id IN ({','.join('?' * len(ids))})",
                             tuple(ids)))
    except Exception:
        return {}
    out: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        try:
            said = json.loads(row["described"] or "{}")
        except ValueError:
            continue
        described = describe_task(said)
        if described:
            out[str(row["id"])] = {"described": described, "directories": _directories(said)}
    return out


def moments_between(db: Any, since: str, until: str, most: int = 60) -> List[Dict[str, Any]]:
    """THE MOMENTS OF THEIR RECORD BETWEEN TWO TIMES: EACH STATE HEARTBEAT TASK BEGUN THEN (a stage of their life), WITH
    ITS DESCRIPTION (the user, 2026-11-24: "用state heartbeat的task description作为design基础" - `describe_task`, as
    "described") and the folders it was seen in ("directories", for code to find its files in) - each with its source
    id, "task:<its id>" as before. No longer the heartbeat's raw states, their calendar, nor their chat messages. Read
    only."""
    try:
        rows = list(db.query("SELECT id, described, created_at FROM state_tasks WHERE created_at >= ? AND created_at < ? "
                             "ORDER BY created_at LIMIT 40", (since, until)))
    except Exception:
        return []
    out: List[Dict[str, Any]] = []
    for one in rows:
        try:
            said = json.loads(one["described"] or "{}")
        except ValueError:
            continue
        title = _short(said.get("title"), 100) if isinstance(said, dict) else ""
        if title:
            what = title + (f" - {_short(said.get('summary'), 180)}" if said.get("summary") else "")
            made = moment("task", str(one["id"]), str(one["created_at"] or ""), f"began {what}", title, str(one["id"]))
            if made:
                made["described"] = describe_task(said)
                made["directories"] = _directories(said)
                out.append(made)
    return out[:most]


def world_moments(world: Dict[str, Any], important: Iterable[Dict[str, Any]], since: str, until: str) -> List[Dict[str, Any]]:
    """THE MOMENTS THE WORLD HOLDS ALREADY, EACH THE WORK DONE FOR A TASK: each project's story step (how its work
    grew), each piece of work handed over for it (its work tree's deliverables) - each with its "task", to be told that
    task's description (PlayWorld._keepsakes). The feeling of a stretch (its mood period) no longer a moment (the user,
    2026-11-24: the task's description the basis)."""
    out: List[Dict[str, Any]] = []
    project_of = {str(t): str(p.get("name") or "") for p in world.get("projects") or [] for t in p.get("tasks") or []}
    for one in important:
        task = str(one.get("id") or "")
        for step in one.get("story") or []:
            what = "; ".join(_short(step.get(k), 200) for k in ("did", "said") if step.get(k)) or _short(step.get("step"), 100)
            made = moment("story", f"{task}:{step.get('step')}", str(step.get("from") or step.get("to") or ""),
                          what, project_of.get(task) or str(one.get("title") or ""), task)
            if made:
                out.append(made)
    for task, cards in (world.get("work_trees") or {}).items():
        for card in cards or []:
            if not card.get("first") or int(card.get("depth") or 0) == 0:
                continue
            when = str(card["first"])[:10]
            if not (since[:10] <= when <= until[:10]):
                continue
            made = moment("deliverable", str(card.get("id")), when,
                          f"{_short(card.get('title'), 120)} ({card.get('status') or 'open'})"
                          + (f" - {_short(card.get('result'), 160)}" if card.get("result") else ""),
                          project_of.get(str(task), ""), str(task))
            if made:
                out.append(made)
    return out


# -- the library ---------------------------------------------------------------------------------------------------
def load_library(folder: Path) -> Dict[str, Any]:
    try:
        said = json.loads((Path(folder) / KEEPSAKES_FILE).read_text(encoding="utf-8"))
        scores = [one for one in said.get("scores") or [] if isinstance(one, dict)]
        return {"keepsakes": dict(said.get("keepsakes") or {}), **({"scores": scores} if scores else {})}
    except (OSError, ValueError):
        return {"keepsakes": {}}


def keep_library(folder: Path, library: Dict[str, Any]) -> None:
    path = Path(folder) / KEEPSAKES_FILE
    temp = path.with_suffix(".json.new")
    temp.write_text(json.dumps(library, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def new_id(library: Dict[str, Any]) -> str:
    used = [int(k[1:]) for k in (library.get("keepsakes") or {}) if re.fullmatch(r"k\d+", k)]
    return f"k{1 + max(used or [0])}"


def of_world(library: Dict[str, Any], world: Dict[str, Any]) -> Dict[str, Any]:
    """THE LIBRARY AS ONE WORLD HAS IT (the user, 2026-11-25: "keepsake每个都是独一无二的，不要re-use了"): the keepsakes made
    for it (their "world", its "born") and those it holds - none of a world drawn before."""
    born = str(world.get("born") or "")
    there = {str(one.get("keepsake")) for one in world.get("items") or [] if one.get("keepsake")}
    return {**library, "keepsakes": {kid: one for kid, one in (library.get("keepsakes") or {}).items()
                                     if (born and one.get("world") == born) or kid in there}}


def day_counts(library: Dict[str, Any]) -> Dict[str, int]:
    """How many keepsakes each day of their life has (by the moment's own date)."""
    out: Dict[str, int] = {}
    for one in (library.get("keepsakes") or {}).values():
        day = str((one.get("moment") or {}).get("when") or "")[:10]
        if day:
            out[day] = out.get(day, 0) + 1
    return out


# -- the bar, from their own recent record ---------------------------------------------------------------------------
def scores_of(found: Any, moments: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """EVERY CANDIDATE THE CONCEIVING CALL LISTED, WITH ITS SIGNIFICANCE (1-10) - for a moment it was given (`moments`, by
    id), one moment once, whether a keepsake is made of it or not: {"moment", "when" (its day), "s", "milestone"}."""
    out: List[Dict[str, Any]] = []
    seen = set()
    for one in (found.get("keepsakes") if isinstance(found, dict) else None) or []:
        if not isinstance(one, dict):
            continue
        found_moment = moments.get(str(one.get("moment") or ""))
        if found_moment is None or found_moment["id"] in seen:
            continue
        try:
            significance = max(1.0, min(10.0, float(one.get("significance"))))
        except (TypeError, ValueError):
            continue
        seen.add(found_moment["id"])
        out.append({"moment": found_moment["id"], "when": str(found_moment.get("when") or "")[:10], "s": significance,
                    **({"milestone": True} if str(one.get("weight") or "").strip().lower() == "milestone" else {})})
    return out


def keep_scores(library: Dict[str, Any], scores: List[Dict[str, Any]], until: str) -> None:
    """These candidates' scores kept in the library (a moment scored again keeps its newest), BAR_KEPT_DAYS days of their
    life back from `until` at most."""
    from datetime import date, timedelta
    try:
        oldest = (date.fromisoformat(str(until)[:10]) - timedelta(days=BAR_KEPT_DAYS)).isoformat()
    except ValueError:
        oldest = ""
    new = {one["moment"] for one in scores}
    kept = [one for one in library.get("scores") or [] if one.get("moment") not in new] + list(scores)
    library["scores"] = [one for one in kept if str(one.get("when") or "") >= oldest]


def bar_of(library: Dict[str, Any], until: str) -> Tuple[float, str]:
    """THE BAR A CANDIDATE'S SIGNIFICANCE MUST REACH NOW, AND HOW IT WAS SET (the user, 2026-12-06: "根据用户实际activity
    动态算threashold"): the significance the top BAR_SHARE of the last BAR_DAYS days' candidates reach, never under
    BAR_LEAST - BAR_START while the scores do not yet reach back BAR_WARM_DAYS days."""
    from datetime import date
    try:
        today = date.fromisoformat(str(until)[:10])
    except ValueError:
        return BAR_START, "no day to count from"
    def age(one: Dict[str, Any]) -> int:
        try:
            return (today - date.fromisoformat(str(one.get("when") or "")[:10])).days
        except ValueError:
            return -1
    scores = [one for one in library.get("scores") or [] if age(one) >= 0]
    reach = max((age(one) for one in scores), default=0)
    if reach < BAR_WARM_DAYS:
        return BAR_START, f"fixed while the scores reach back {reach} of {BAR_WARM_DAYS} days"
    window = sorted((float(one.get("s") or 0) for one in scores if age(one) < BAR_DAYS), reverse=True)
    if not window:
        return BAR_START, f"no candidate in the last {BAR_DAYS} days"
    import math
    top = window[max(0, math.ceil(BAR_SHARE * len(window)) - 1)]
    return max(BAR_LEAST, top), f"the top {round(100 * BAR_SHARE)}% of {len(window)} candidates in {BAR_DAYS} days"


# -- half-made, finished later ----------------------------------------------------------------------------------------
def _half_made_path(folder: Path, moment_id: str) -> Path:
    import hashlib
    return Path(folder) / HALF_MADE_DIR / (hashlib.sha1(str(moment_id).encode("utf-8")).hexdigest()[:16] + ".json")


def keep_half_made(folder: Path, state: Dict[str, Any]) -> None:
    """A keepsake made up to its painting, kept to be finished at a later growth (by its moment's id)."""
    path = _half_made_path(folder, str((state.get("moment") or {}).get("id") or ""))
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".json.new")
    temp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)


def half_made(folder: Path) -> List[Dict[str, Any]]:
    """The keepsakes kept half-made, the oldest first."""
    out: List[Dict[str, Any]] = []
    for path in sorted((Path(folder) / HALF_MADE_DIR).glob("*.json")):
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(state, dict) and isinstance(state.get("moment"), dict) and state["moment"].get("id"):
            out.append(state)
    return sorted(out, key=lambda one: str(one.get("kept") or ""))


def half_made_of(folder: Path, moment_id: str) -> bool:
    """Whether this moment's keepsake is kept half-made."""
    return _half_made_path(folder, moment_id).is_file()


def drop_half_made(folder: Path, moment_id: str) -> None:
    try:
        _half_made_path(folder, moment_id).unlink()
    except OSError:
        pass


# -- why an object could not be read (a Debugger build's log only) ---------------------------------------------------
def object_failure(text: str, cut: bool, said: Any, w: int, h: int, large: bool) -> str:
    """WHY A KEEPSAKE'S OBJECT COULD NOT BE READ (the user, 2026-12-06: "失败时记下是否被截断、答案多长、有几个 JSON、卡在哪一项
    检查。不记内容"): whether it stopped at the output limit, how long the answer was, how many whole JSON objects it
    held, and the first check it did not pass - never a word of it."""
    from ..models.answers import _opens_and_does_not_close, json_objects
    text = text or ""
    objects = json_objects(text)
    if not text.strip():
        stopped = "no answer"
    elif "{" not in text:
        stopped = "no JSON"
    elif not isinstance(said, dict) or not said:
        stopped = ("JSON begun and not finished" if _opens_and_does_not_close(text[text.find("{"):])
                   else "the JSON could not be read (from the first { to the last })")
    elif large:
        stopped = "no picture to build (svg)" if not said.get("svg") else "its picture kept nothing that can be built"
    else:
        pixels = said.get("pixels")
        if not isinstance(pixels, dict):
            stopped = "no \"pixels\""
        else:
            palette = [c for c in (pixels.get("palette") or []) if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c)]
            rows = pixels.get("rows") if isinstance(pixels.get("rows"), list) else []
            coloured = sum(1 for r in rows[:h * pieces.UNIT] for ch in re.sub(r"[^0-9.]", ".", str(r))[:w * pieces.UNIT]
                           if ch != ".")
            if not palette:
                stopped = f"no colour as #rrggbb ({len(pixels.get('palette') or [])} said)"
            elif not rows:
                stopped = "no rows"
            else:
                stopped = f"{coloured} pixels coloured, 12 at least ({len(rows)} rows)"
    return (f"cut off at the output limit: {'yes' if cut else 'no'}; {len(text)} characters; "
            f"{len(objects)} whole JSON object(s); stopped at: {stopped}")


# -- 1. conceived ----------------------------------------------------------------------------------------------------
CONCEIVE_SYSTEM = """You keep a small world that pictures the user's life. EACH THING \
IN IT IS A KEEPSAKE (the user: "场景里的每个Item，都是有纪念意义的" - "每个都是很惊喜的") - one object, small or large, that \
STRICTLY stands for ONE MOMENT of their own record: a stage of their life, something they did, a deliverable they \
made, a meaningful scene. Choose, of the moments given ("moments", each its id, when, what happened, its project, \
its "task"), the ones with a clear meaning to keep - something delivered, a step of their work done, a decision, a \
first or a last, a memorable scene of their days. EVERY CANDIDATE, EACH SCORED (the user: fewer keepsakes in all, \
"但是不要强制限制每天"): list EVERY such moment of each day - no limit here - each with its significance (below); the \
code keeps those whose significance reaches a bar set from the user's own recent record, so a day of many \
achievements may keep many and a quiet day none. None only for a day with nothing of meaning. \
"TRULY WORTH IT" IS THE BAR FOR A LARGE ONE ONLY (the user: "truly worth it 只对大entity有效") - see its weight below; a \
small one only needs a clear meaning.
THE DESIGN BASIS IS THE TASK'S DESCRIPTION (the user: "用state heartbeat的task description作为design基础，然后允许他搜相关 \
文件"): every moment is one of their tasks (begun) or the work done for one (a step of its story, a deliverable handed \
over), and "tasks" describes each task as the agent watching their work wrote it - its "title", "what_it_is", its \
"summary", its "line", its "kind", the "minutes" it took, a part of its "to_do" - and "files": the names of files in \
its folders (their paths within the folder), which show what the work is made of.
FIRST, ASSOCIATE FROM THAT CONTENT (the user: "你设计的时候，是先基于内容做联想"): what the task is, what was done, what \
the work is ABOUT - its subject matter, read from its description and from its files' names, never a generic \
metaphor (a release of a warehouse system calls up shelves, crates, forklifts, a harbour's cranes - not a rain gauge \
for persistence). Give {least} to {most_a} concrete associations, EACH TIED TO A WORD OF THE MOMENT OR ITS TASK \
("word": copied exactly from the moment's "what" or "project", or from its task's description or one of its files' \
names; "association": what that word calls up, a few words a painting could show). Paintings are searched for by \
them, and the keepsake is designed from those paintings after.
WHERE: "places" (each its id, kind, name, project, whether indoors, how many keepsakes it holds). A SMALL keepsake \
("size": "small", "w" 1-2 by "h" 1-5 tiles, either way round) stands in a room or an open place; a LARGE one \
("size": "large", "w" {lw0}-{lw1} by "h" {lh0}-{lh1} tiles) is a great piece standing in an open place (not indoors). \
Put each where its moment belongs - its project's place first. "kept_before": the keepsakes made already - never the \
same moment again, never the same idea again.
ITS WEIGHT DECIDES ITS SIZE, NOTHING ELSE (the user: "画大件设计的时候，和场景大小/物品多少无关，只有在用户取得significant \
achievenment (milestone deliverable, memorable achievement)才会画"): say each moment's "weight" - "milestone" ONLY for a \
significant achievement of theirs (a milestone deliverable: a paper submitted, a release shipped, a project finished; \
or a memorable achievement), with its "evidence" from the record; else "ordinary". ONLY A MILESTONE MAY BE LARGE - \
never because a place is big, a land has room or there are few things in it; an ordinary moment's keepsake is small.
ITS SIGNIFICANCE, ON ONE FIXED SCALE: give every one its "significance", 1-10 - how much that moment mattered in \
their life and work, judged on its own against this scale, never against the other moments of its day: 9-10 a \
milestone (a paper submitted, a release shipped, a project finished); 7-8 a real step of their work completed or a \
deliverable handed over; 5-6 progress on their work; 1-4 an everyday scene. A day of many achievements may have many \
high ones, a quiet day none.
Answer with only JSON: {{"keepsakes": [{{"moment": "<a moment's id, exactly as given>", "associations": [{{"word": \
"<a word of the moment, exactly>", "association": "<what it calls up>"}}, ...], "size": "small" or "large", "w": \
<tiles>, "h": <tiles>, "weight": "milestone" or "ordinary", "evidence": "<what in the record shows it, one \
sentence>", "significance": <1-10>, "zone": "<a place's id>"}}]}} - an empty list when no moment is worth one yet."""

FIND_SYSTEM = """You find the paintings a keepsake of a small world that pictures someone's life will be designed \
from (the user: "基于这些联想搜索至少2张图，以这个为基础做设计" - "现在所有的物品设计，不管大件小件都只找画"). Its moment is \
given ("moment") and the associations made from it ("associations"). SEARCH THE WEB for at least {least} and at most \
{most} REAL PICTURES - not only famous paintings (the user, 2026-11-24: "我说的画不只是艺术名著，也包括网络素材"): \
paintings, illustrations, prints, watercolours, pixel art, game and concept art, posters, icons, design and \
illustration sites' work, a fitting photograph of a real scene or object - whatever shows the association best; never \
something made up - each matching one of the associations (its subject, its scene). For each say its real title (or \
a short name of it), its maker if known, its year if known, the address of its page (one your search saw), the \
address of its image if your search saw one, what it shows, and which association it was found for, as given.
Answer with only JSON: {{"paintings": [{{"title": "...", "artist": "...", "year": "...", "url": "<its page>", "image": \
"<its image, or empty>", "shows": "<what is in it, one sentence>", "association": "<the association, as given>"}}]}}"""

PAINT_SYSTEM = """You are the designer and painter of the keepsakes of a small world that pictures the user's life. \
THIS MOMENT ("moment": what happened, when, its project) is to be kept by one object. ITS DESIGN BASIS IS ITS TASK'S \
DESCRIPTION (the user: "用state heartbeat的task description作为design基础，然后允许他搜相关文件"): "task" is the piece of \
their work it belongs to, as the agent watching their work described it (its title, what it is, its summary, its \
line, its kind, its minutes, a part of its to-do); "files" are files found in that task's folders (each its path \
within the folder), and "first_lines" the opening lines of a few of them. USE THEM AS MATERIAL FOR THE DESIGN - what \
the work is about, what it is made of, its subject matter - NEVER COPY THEIR CONTENT INTO THE CARD: no file's name, \
no line, no person's name, number or address from them in "idea", "why" or anywhere you write; say what the work is \
about in your own words. Its associations were made from all that ("associations") and real paintings found for \
them ("paintings": each its title, artist, what it shows - and, where it could be read, its picture). DESIGN THE \
KEEPSAKE FROM THOSE PAINTINGS (the user: "以这个为基础做设计"): take its composition, its palette and its subject from \
them, and what it holds from its task's own subject - an object nobody would think of first, yet unmistakably that \
moment when they walk up to it. Then PAINT IT: a rich, finely drawn painting of it on viewBox "0 0 {side} {side}" - \
layers, light, texture - in the way of the paintings it came from. It is shown in its card, and the object in the \
world is made after it.
"idea" is ITS CARD'S ONE PARAGRAPH, in plain warm words to them (the user: "不要机械的说诗是什么，就说一个设计想法和创意，介绍图上 \
的内容是什么，为什么这么画，和它为什么会让你惊喜合并"): the design idea, what is in the picture, why it is drawn so - tied to \
the moment, its task and the paintings it came from (name them briefly) - and why it may surprise them; at most 4 \
sentences, no list, no "from its poem".
"moment_line" is THE MOMENT IT KEEPS, SAID FOR ITS CARD (the user, 2026-11-24, of a card that showed the task's raw \
record - "这段也要model重写，语言什么都不对，而且也是很散乱"): one short plain sentence of what they did or what happened \
then, as a person would say it - no file paths, no ids, no "began", no copied task wording. WRITTEN TO FIT, NEVER CUT \
(the user: "你重写的时候让他用200字以内之类描述，这样就不会truncate"): "moment_line" under 200 characters (Chinese: under \
80), "idea" under 600 characters (Chinese: under 250), "why" under 200 - each a whole sentence that ends.
Only shapes, paths, groups and gradients in the SVG: no text, no images, no scripts, no filters, nothing from outside.
Answer with only JSON: {{"name": "<a few words, for its sign>", "what": "<what the object is, one sentence>", "idea": \
"<its card's paragraph>", "moment_line": "<the moment it keeps, one short sentence>", "why": "<what of that moment it \
keeps, one sentence>", "svg": "<svg viewBox=\\"0 0 {side} \
{side}\\" ...>...</svg>", "title": "<the painting's title, a few words>"}}"""

PIXELS_SYSTEM = """You are the maker of the keepsakes of a small world that pictures the user's life - a 2D pixel \
world seen from the front and a little above, as in a classic adventure game. You painted this keepsake's moment \
("your_painting": its picture, and its SVG). NOW MAKE THE OBJECT FROM THE PAINTING, in pixel style, at the size \
given ("object_size": its tiles, {unit} pixels a tile - so its "pixels_across" and its "rows_down") - its palette \
and its shapes taken from your painting, a dark outline, light from the top left, standing on its foot (its lowest \
rows), "." where it is not. It must read at a glance as what was conceived ("keepsake") and reward a close look.
Answer with only JSON: {{"pixels": {{"palette": ["#rrggbb", ...up to 10], "rows": ["<as many characters as its \
pixels_across: a digit 0-9 for a palette colour, . for none>", ...as many rows as its rows_down]}}, "name": "<a few \
words>", "why": "<to them, at most 2 sentences>"}}"""

PIECE_NOTE = """
THIS GREAT PIECE IS A KEEPSAKE (the user, 2026-11-24: "每个object都有一个agent设计的图片，然后要求每个object都严格和user的某个阶段/\
行为/deliverable/纪念意义的场景对应"): it stands for ONE MOMENT of their life ("work": the moment). You painted that moment \
first ("your_painting": its picture, and its SVG) - BUILD THIS PIECE FROM THE PAINTING: its palette, its shapes, its \
feeling, in the world's pixel style."""

LOOK_SYSTEM = """You made this keepsake (your design is given, and here it is as it is drawn, beside the painting it \
was made from). Look at it once as its maker would: does it read at a glance as what was meant, does it keep the \
painting's palette and feeling, is it too plain or too busy, does it stand on its foot. Then give it again with that \
put right, in the same JSON as before, and "looked": "<what you changed, at most 2 sentences>"."""


def conceive_system() -> str:
    return CONCEIVE_SYSTEM.format(day_most=DAY_MOST, least=ASSOCIATIONS_LEAST, most_a=ASSOCIATIONS_MOST,
                                  lw0=LARGE_W[0], lw1=LARGE_W[1], lh0=LARGE_H[0], lh1=LARGE_H[1])


def find_system() -> str:
    return FIND_SYSTEM.format(least=PAINTINGS_LEAST, most=PAINTINGS_MOST)


def paint_system() -> str:
    return PAINT_SYSTEM.format(side=PAINTING_SIDE)


#: A KEEPSAKE'S OBJECT AND ITS LOOK, ONE SYSTEM PROMPT (the user, 2026-11-24: "1-5都做吧"): its size told with it
#: (`object_size`, pieces.canvas_of), not in the instructions; the look's own instructions in its message; both calls'
#: language said in these same words.
OBJECT_WORDS = '"name", "why" and "looked"'


def pixels_system(w: int = 0, h: int = 0) -> str:
    """The same for every small keepsake (`w`, `h` unused, kept for the callers): its size is told with it."""
    return PIXELS_SYSTEM.format(unit=pieces.UNIT)


def object_size(w: int, h: int) -> Dict[str, Any]:
    """A small keepsake's size, told with it ("object_size")."""
    return {"tiles": f"{int(w)} x {int(h)}", "pixels_across": int(w) * pieces.UNIT, "rows_down": int(h) * pieces.UNIT}


def piece_system(w: int = 0, h: int = 0) -> str:
    """The same for every large keepsake: its canvas told with it (pieces.canvas_of)."""
    return pieces.piece_svg_system() + PIECE_NOTE


def _size(said: Dict[str, Any], large: bool) -> Tuple[int, int]:
    def number(key: str, least: int, most: int, fallback: int) -> int:
        try:
            return max(least, min(most, int(said.get(key))))
        except (TypeError, ValueError):
            return fallback
    if large:
        return number("w", LARGE_W[0], LARGE_W[1], 4), number("h", LARGE_H[0], LARGE_H[1], 3)
    w, h = number("w", 1, SMALL_MOST[1], 1), number("h", 1, SMALL_MOST[1], 1)
    if not ((w <= SMALL_MOST[0] and h <= SMALL_MOST[1]) or (w <= SMALL_MOST[1] and h <= SMALL_MOST[0])):
        w = min(w, SMALL_MOST[0])                         # up to 2 x 5 either way round, its width given way first
    return w, h


def associations_of(said: Any, moment_: Dict[str, Any]) -> List[Dict[str, str]]:
    """ITS ASSOCIATIONS, EACH TIED TO A WORD OF ITS MOMENT (the user, 2026-11-24: "先基于内容做联想"): those whose "word"
    is in the moment's own words (what happened, its project) OR ITS TASK'S - its description ("described") and its
    files' names ("files"; the user, 2026-11-24: "用state heartbeat的task description作为design基础，然后允许他搜相关文件")
    - with what it calls up; one a word, ASSOCIATIONS_MOST at most."""
    described = moment_.get("described") if isinstance(moment_.get("described"), dict) else {}
    told = [str(v) for k, v in described.items() if k not in ("kind", "minutes", "to_do")]
    told += [str(one) for one in described.get("to_do") or []]
    told += [str(one.get("file") or "") for one in moment_.get("files") or [] if isinstance(one, dict)]
    text = " ".join([str(moment_.get("what") or ""), str(moment_.get("project") or ""), *told]).lower()
    out: List[Dict[str, str]] = []
    for one in said if isinstance(said, list) else []:
        if not isinstance(one, dict):
            continue
        word, called = _short(one.get("word"), 60), _short(one.get("association"), 160)
        if len(word) >= 2 and called and word.lower() in text and word.lower() not in {a["word"].lower() for a in out}:
            out.append({"word": word, "association": called})
    return out[:ASSOCIATIONS_MOST]


def read_conceived(found: Any, moments: Dict[str, Dict[str, Any]], zones: Dict[str, Dict[str, Any]],
                   indoors: Any) -> List[Dict[str, Any]]:
    """THE KEEPSAKES CONCEIVED, CHECKED: each for a moment of the record (`moments`, by id - one with no moment found
    there is refused), in a place offered (`zones`, by id; a large one never indoors), with ASSOCIATIONS_LEAST
    associations at least, each tied to a word of its moment (associations_of) - else refused. LARGE ONLY FOR A
    MILESTONE (the user, 2026-11-24): a large one asked for a moment not said to be a "milestone" with its evidence is
    made small instead - in a room as in an open place. In the order said; one moment once."""
    out: List[Dict[str, Any]] = []
    seen = set()
    for one in (found.get("keepsakes") if isinstance(found, dict) else None) or []:
        if not isinstance(one, dict):
            continue
        found_moment = moments.get(str(one.get("moment") or ""))
        if found_moment is None or found_moment["id"] in seen:
            continue                                     # NO KEEPSAKE WITHOUT A MOMENT FOUND IN THE RECORD
        zone = zones.get(str(one.get("zone") or ""))
        weight = str(one.get("weight") or "").strip().lower()
        evidence = _short(one.get("evidence"), 300)
        milestone = weight == "milestone" and bool(evidence)
        large = str(one.get("size") or "small") == "large" and milestone     # an ordinary moment's is small
        if zone is None or (large and indoors(zone)):
            continue
        associations = associations_of(one.get("associations"), found_moment)
        if len(associations) < ASSOCIATIONS_LEAST:
            continue                                     # associated from its own content, or none
        w, h = _size({} if str(one.get("size") or "") == "large" and not large else one, large)
        seen.add(found_moment["id"])
        try:
            significance = max(1.0, min(10.0, float(one.get("significance"))))
        except (TypeError, ValueError):
            significance = 8.0 if milestone else 5.0
        out.append({"moment": dict(found_moment), "zone": zone["id"], "size": "large" if large else "small",
                    "w": w, "h": h, "associations": associations, "significance": significance,
                    "weight": "milestone" if milestone else "ordinary", **({"evidence": evidence} if milestone else {})})
    return out


def read_found(found: Any, associations: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """ITS PAINTINGS, CHECKED (the user, 2026-11-24: "基于这些联想搜索至少2张图" - "只找画"): each with its title, its artist
    and the address of its page, found for one of ITS associations (its words or what it calls up, as given) - at most
    PAINTINGS_MOST, one page once. Fewer than PAINTINGS_LEAST: [] - no keepsake designed without them."""
    asked = {a["association"].lower() for a in associations} | {a["word"].lower() for a in associations}
    url = lambda text: _short(text, 400) if re.match(r"https?://[^\s\"'<>]+$", _short(text, 400)) else ""   # noqa: E731
    out: List[Dict[str, str]] = []
    for one in (found.get("paintings") if isinstance(found, dict) else None) or []:
        if not isinstance(one, dict):
            continue
        title, artist, page = _short(one.get("title"), 120), _short(one.get("artist"), 80), url(one.get("url"))
        tied = _short(one.get("association"), 160)
        # its maker only where known - web material has none (2026-11-24: "也包括网络素材")
        if not (title and page) or tied.lower() not in asked or page in {p["url"] for p in out}:
            continue
        out.append({"title": title, "artist": artist, "url": page, "association": tied,
                    **({"year": _short(one.get("year"), 12)} if _short(one.get("year"), 12) else {}),
                    **({"image": url(one.get("image"))} if url(one.get("image")) else {}),
                    **({"shows": _short(one.get("shows"), 240)} if _short(one.get("shows"), 240) else {})})
    return out[:PAINTINGS_MOST] if len(out) >= PAINTINGS_LEAST else []


def read_design(found: Any) -> Optional[Dict[str, str]]:
    """Its design as said with its painting: a name, what it is, its card's one paragraph ("idea") - None without."""
    if not isinstance(found, dict):
        return None
    said = {k: _short_words(found.get(k), most) for k, most in (("name", 60), ("what", 300), ("idea", 700), ("why", 400),
                                                                 ("moment_line", 240))}
    if not said["moment_line"]:
        said.pop("moment_line")
    return said if said["name"] and said["idea"] else None


def within_caps(asked: List[Dict[str, Any]], world: Dict[str, Any], library: Dict[str, Any],
                growth_most: int = GROWTH_MOST, bar: float = 0.0) -> List[Dict[str, Any]]:
    """THE BAR, THEN THE ONE CAP, HELD: of `asked`, in order, those whose significance reaches `bar` (bar_of; the user,
    2026-12-06: fewer in all, never a fixed number a day) or that are a milestone, then those that keep every day of
    their life (the moment's own date) to DAY_MOST - a guard, counting what the library holds already - and this growth
    to `growth_most` asked. No cap a room or a land (`world` kept for the callers)."""
    asked = [one for one in asked
             if one.get("weight") == "milestone" or float(one.get("significance") or 0) >= bar] if bar else asked
    days = day_counts(library)
    # THE MOST SIGNIFICANT FIRST, NOT FIRST COME (the user, 2026-11-24: "能选出每天最significant的3个吗，还是先到先得"):
    # a day's three are its most significant (the conceive call's 1-10, a milestone before an ordinary one), ties in the
    # order said.
    ranked = sorted(enumerate(asked), key=lambda pair: (-float(pair[1].get("significance") or 0),
                                                         pair[1].get("weight") != "milestone", pair[0]))
    chosen: List[int] = []
    for n, one in ranked:
        if len(chosen) >= growth_most:
            break
        day = one["moment"]["when"][:10]
        if days.get(day, 0) >= DAY_MOST:
            continue
        days[day] = days.get(day, 0) + 1
        chosen.append(n)
    return [asked[n] for n in sorted(chosen)]            # made in the order said


# -- 2. painted; 3. made from the painting ----------------------------------------------------------------------------
def read_painting(found: Any) -> Optional[str]:
    """The painting kept to what is safe (playpieces.clean_svg), on its 128 x 128 canvas - None when none was drawn."""
    if not isinstance(found, dict) or not found.get("svg"):
        return None
    return pieces.clean_svg(found.get("svg"), PAINTING_SIDE, PAINTING_SIDE)


def render_painting(svg: str) -> Optional[Dict[str, str]]:
    """The painting as it is drawn ({"media_type", "data"}, PNG) - playpieces.render_svg on its own canvas."""
    side = PAINTING_SIDE / pieces.UNIT
    return pieces.render_svg(svg, side, side - pieces.UP_TILES)


def read_pixels(found: Any, w: int, h: int) -> Optional[Dict[str, Any]]:
    """A small keepsake's pixels, checked: up to ten colours, rows of digits (a colour each) or "." (none), no larger
    than its tiles (16 a tile). None when it is not a picture."""
    said = found.get("pixels") if isinstance(found, dict) else None
    if not isinstance(said, dict):
        return None
    palette = [c for c in (said.get("palette") or []) if isinstance(c, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", c)][:10]
    rows = [re.sub(r"[^0-9.]", ".", str(r))[:w * pieces.UNIT] for r in (said.get("rows") or [])][:h * pieces.UNIT]
    if not palette or sum(1 for r in rows for ch in r if ch != ".") < 12:
        return None
    return {"palette": palette, "rows": rows}


def pixels_picture(pixels: Dict[str, Any], w: int, h: int, scale: int = 8) -> Optional[Dict[str, str]]:
    """A small keepsake's pixels drawn large on a light ground, for its maker to look at ({"media_type", "data"})."""
    try:
        from PIL import Image
    except Exception:
        return None
    image = Image.new("RGB", (w * pieces.UNIT * scale, h * pieces.UNIT * scale), (236, 232, 220))
    palette = pixels.get("palette") or []
    for y, row in enumerate(pixels.get("rows") or []):
        for x, ch in enumerate(row):
            if ch.isdigit() and int(ch) < len(palette):
                colour = tuple(int(palette[int(ch)][k:k + 2], 16) for k in (1, 3, 5))
                image.paste(colour, (x * scale, y * scale, (x + 1) * scale, (y + 1) * scale))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return {"media_type": "image/png", "data": base64.b64encode(buffer.getvalue()).decode("ascii")}


def keep_picture(folder: Path, ident: str, picture: Optional[Dict[str, str]]) -> str:
    """The painting kept as a picture beside the world (pictures/<ident>.jpg, as a thing's picture is - served by
    PlayWorld.picture): its id, or "" when it could not be."""
    if not picture or not picture.get("data"):
        return ""
    try:
        from PIL import Image
        image = Image.open(io.BytesIO(base64.b64decode(picture["data"]))).convert("RGB")
        where = Path(folder) / "pictures"
        where.mkdir(parents=True, exist_ok=True)
        image.save(where / f"{ident}.jpg", "JPEG", quality=90)
        return ident
    except Exception:
        return ""


def card_words(one: Dict[str, Any]) -> Dict[str, str]:
    """WHAT ITS CARD SAYS, AS WORDS OF THE WORLD (translated as names are: PlayWorld._words_of): the moment it keeps,
    its project, and its ONE PARAGRAPH - the design idea, what is in the picture, why it is drawn so, why it may surprise
    (the user, 2026-11-24: "不要机械的说诗是什么 ... 和它为什么会让你惊喜合并")."""
    moment_ = one.get("moment") or {}
    # The moment as its designer said it for the card (2026-11-24: "这段也要model重写") - the raw record only for one made
    # before.
    return {k: v for k, v in {"moment_what": _short_words(one.get("moment_line") or moment_.get("what"), 300),
                              "moment_project": _short_words(moment_.get("project"), 120),
                              "keepsake_idea": _short_words(one.get("idea"), 700)}.items() if v}


#: The words of a keepsake's card that are translated, and how long each may be (playworld.WORD_MOST) - those of the
#: first keepsakes (their surprise and their design's lines, before 2026-11-24's one paragraph) kept readable too.
CARD_WORDS = {"moment_what": 300, "moment_project": 120, "keepsake_idea": 700, "surprise": 300, "design_poem": 300,
              "design_music": 300, "design_painting": 300, "design_how": 300}


__all__ = ["TASK_KEEPSAKE_CONCEIVE", "TASK_KEEPSAKE_PAINT", "TASK_KEEPSAKE_PIXELS", "TASK_KEEPSAKE_LOOK", "TASKS",
           "KEEPSAKES_FILE", "ROOM_MOST", "LAND_MOST", "GROWTH_MOST", "DAY_MOST", "STRUCTURE_MOST", "DECOR_MOST",
           "structure_of", "hold_plain", "moment", "moments_between", "world_moments", "load_library", "keep_library",
           "new_id", "day_counts", "conceive_system", "paint_system", "pixels_system", "piece_system", "LOOK_SYSTEM", "OBJECT_WORDS", "object_size",
           "read_conceived", "within_caps", "TASK_KEEPSAKE_FIND", "find_system", "read_found",
           "scores_of", "keep_scores", "bar_of", "BAR_SHARE", "BAR_DAYS", "BAR_WARM_DAYS", "BAR_KEPT_DAYS", "BAR_START",
           "BAR_LEAST", "HALF_MADE_DIR", "HALF_MADE_TRIES", "keep_half_made", "half_made", "half_made_of", "drop_half_made",
           "object_failure",
           "read_design", "associations_of", "PAINTINGS_LEAST", "read_painting", "render_painting", "read_pixels", "pixels_picture",
           "keep_picture", "card_words", "CARD_WORDS", "MOMENT_SOURCES", "MOMENT_KEPT", "kept_moment", "describe_task",
           "task_descriptions"]
