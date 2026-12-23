"""EACH THING'S ONE RUN (the user, 2026-11-29: "我觉得你现在把项目经理那个逻辑整个删掉吧"; "每个都用一本不行吗"; "每个work
现在都是一个事，怎么会有新活" - what was the project's work session, a manager that closed after ~30 minutes idle, began
again from the context and merged things, is gone).

Every thing the scheduler gives work to has ONE RUN - one record book: its folder, its files, how far it got, the
references it judged - kept here by the thing's id (`sessions.json`, in the work stage's own folder):

    working   its run is going (the engine - agent/work/runner.py, through engine.py)
    idle      its run stopped; the next work on the thing CARRIES THAT SAME RUN ON (continue_run with the new words: a
              fresh conversation given its folder, its last report and what is new - nothing of its old conversation
              sent again). No time runs out on it.

A NEW RUN only when there is none yet, or the one it had cannot be carried on (its folder gone, ended as not needed):
begun from the thing's context and where it stood. Set aside for a more urgent thing (allocator.py `close`): its run
stopped where it stands, carried on later - never begun again.

WHAT IS NEW OF THE THING WHILE ITS RUN GOES (the user's word, a message, the wait come, an answer): kept (`queued`),
and the run carried on with it once it stops - never what the run itself just did (a to-do it just set waiting).

Inside a run the model's turns go in ONE LIVE CLAUDE CODE PROCESS where Claude Code answers first (the main chat's,
models/providers/claude_live.py; agent/work/live_turns.py). Each run is a process of its own (agent/work/child.py).

EVERY CHANGE INTO THE THING'S CONTEXT (`append`, source "work"): begun, carried on, its report, set aside and why.
"""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

log = logging.getLogger(__name__)

#: PAST ~250k TOKENS, FOLDED AND BEGUN AGAIN (the user, 2026-11-22) - inside a run, where a conversation grows: the
#: runner's own cap (agent/work/runner.py CALL_MOST_CONTEXT_TOKENS: a handover note, a fresh call - in the live process,
#: the process begun again from the brief and the note; agent/work/live_turns.py). A session carried on begins each
#: run from the run's record, never from a conversation grown past it; begun again, from the project's context, folded
#: first when its log has outgrown its window.
MOST_TOKENS = 250_000
STATE_FILE = "sessions.json"
WORKING, IDLE, CLOSED = "working", "idle", "closed"
#: CUT OFF BY A RESTART, CARRIED ON FROM WHERE IT WAS (the user, 2026-11-25: "重启后接着做 ... 是的" - six of a day's eleven
#: runs were cut off by the application restarting, two of them begun again from nothing, more than half the day's
#: work paid for nothing): a run of a working session found interrupted is carried on at once - back to its last save
#: point (runner.GOES_BACK) - never reported as ended nor begun again; at most so many times a run. No room for it
#: now: it waits, asked again at the next look.
INTERRUPTED_STATUS = "interrupted"
RESUME_MOST = 3
RESUME_WORDS = ("The application restarted while you were working and your run was cut off. Carry on from where you "
                "were: look at what is in your folder already, and go on with the same to-dos - never begin again "
                "from nothing.")
#: Of what a run reported, kept with the session and written into the context.
REPORT_CHARS, STATE_CHARS = 4000, 1500


def _now() -> datetime:
    return datetime.now(timezone.utc)


def from_chat(session: Dict[str, Any]) -> bool:
    """Whether a thing's session is in a stretch the chat began (`WorkSessions.stretch_from_chat`). One kept before
    2026-12-04: by its to-dos - one of them from the chat; none kept, the chat's, as all were before."""
    if "by_chat" in session:
        return bool(session["by_chat"])
    items = session.get("items") or []
    return not items or any(str(one.get("woken_by") or "") == "chat" for one in items)


def _at(value: Any) -> Optional[datetime]:
    try:
        found = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return found if found.tzinfo else found.replace(tzinfo=timezone.utc)


def _clip(text: Any, most: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= most else text[:most - 1] + "…"


class WorkSessions:
    """Every project's session, kept; opened, looked after and closed."""

    def __init__(self, folder: Path, engine: Any, pictures: Any,
                 opening: Callable[[str, Dict[str, Any]], str], carry_words: Callable[[str, Dict[str, Any]], str],
                 clock: Optional[Callable[[], datetime]] = None) -> None:
        #: `engine` - begin / carry_on / state / stop / pause / resume (engine.py; a fake in the tests);
        #: `pictures` - the things' board (agent/things/board.py: context, append, folders);
        #: `opening(project, order)` - a new run's instruction; `carry_words(project, order)` - a run carried on.
        self.folder, self.engine, self.pictures = Path(folder), engine, pictures
        self.opening, self.carry_words = opening, carry_words
        self.clock = clock or _now
        self._lock = threading.RLock()

    # -- kept ------------------------------------------------------------------------------------------------
    def _path(self) -> Path:
        return self.folder / STATE_FILE

    def _read(self) -> Dict[str, Dict[str, Any]]:
        try:
            said = json.loads(self._path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {str(key): value for key, value in said.items() if isinstance(value, dict)} \
            if isinstance(said, dict) else {}

    def _write(self, sessions: Dict[str, Dict[str, Any]]) -> None:
        from ...heartbeat.pictures.store import write_atomically
        write_atomically(self._path(), json.dumps(sessions, ensure_ascii=False, indent=1, default=str))

    def all(self) -> List[Dict[str, Any]]:
        with self._lock:
            return sorted(self._read().values(), key=lambda one: str(one.get("last_used") or ""), reverse=True)

    def get(self, project: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            return self._read().get(project)

    def _save(self, session: Dict[str, Any]) -> None:
        with self._lock:
            sessions = self._read()
            sessions[session["project"]] = session
            self._write(sessions)

    def _log(self, project: str, what: str, ref: str = "", data: Optional[Dict[str, Any]] = None) -> None:
        """EVERY CHANGE INTO THE PROJECT'S CONTEXT (item 1's change log), as "work"."""
        try:
            self.pictures.append(project, "work", what, ref=ref, data=data)
        except Exception:
            log.warning("the work session's change could not be written into %s's context", project, exc_info=True)

    def going(self) -> List[Dict[str, Any]]:
        """The sessions whose run is going now - what the allocator counts."""
        return [one for one in self.all() if one.get("state") == WORKING]

    # -- opened ----------------------------------------------------------------------------------------------
    def fresh(self, session: Optional[Dict[str, Any]], now: Optional[datetime] = None) -> str:
        """Why the thing has no run to carry on ("" when it has): none yet. No time runs out on one - a thing kept
        "closed" by the manager there was before (2026-11-29) is carried on too, its run as it was."""
        if not session or not session.get("run"):
            return "no run yet"
        return ""

    def open(self, project: str, title: str, order: Dict[str, Any]) -> Dict[str, Any]:
        """THE PROJECT'S SESSION GIVEN TO-DOS (`order`: {"items": [the scheduler's items], "urgent", "rank"}):
        carried on when it is idle and fresh, begun again otherwise; a session working keeps them for when its run
        ends. {"began" | "carried_on" | "queued" | "error"}."""
        now = self.clock()
        with self._lock:
            session = self.get(project)
            ids = [str(one.get("todo")) for one in order.get("items") or []]
            if session and session.get("state") == WORKING:
                queued = [one for one in session.get("queued") or [] if one.get("todo") not in ids]
                session["queued"] = queued + [one for one in order.get("items") or []
                                              if one.get("todo") not in (session.get("todos") or [])]
                self._save(session)
                return {"queued": len(session["queued"])}
            why_not = self.fresh(session, now)
            if session and not why_not:
                # WHAT THE CHAT HANDED IT, ON ITS TO-DO LIST AS IT IS CARRIED ON (WorkRuns.told_on_todos; the user,
                # 2026-12-23: "停了再开始的时候要不要更新一下" - "好的") - only the chat's words, never a wait's or a restart's.
                noting = getattr(getattr(self.engine, "work", None), "told_on_todos", None)
                for item in order.get("items") or []:
                    if str(item.get("woken_by") or "") == "chat" and item.get("instruction") and callable(noting):
                        try:
                            noting(str(session.get("run") or ""), str(item["instruction"]))
                        except Exception:
                            log.debug("the chat's words could not be put on the run's to-do list", exc_info=True)
                said = self.engine.carry_on(dict(session, read_also=order.get("read_also") or []),
                                            self.carry_words(project, order), bool(order.get("urgent")))
                if not said.get("error") and said.get("run"):
                    session["by_chat"] = self.stretch_from_chat(session, order.get("items") or [])
                    # ITS RESTARTS COUNTED AGAIN FROM NONE (the user, 2026-12-12: "按照第一条改" - the go2 session, carried
                    # on after three restarts over the day, was not carried on after the fourth, its new stretch
                    # never cut off before): RESUME_MOST holds for one stretch cut off again and again, not for all.
                    session.update(state=WORKING, run=str(said["run"]), todos=ids, items=order.get("items") or [],
                                   urgent=bool(order.get("urgent")), rank=order.get("rank"), last_used=now.isoformat(),
                                   queued=[], resumed=0)
                    session.setdefault("runs", []).append(str(said["run"]))
                    self._save(session)
                    self._log(project, f"The work session carried on with {len(ids)} to-do(s): "
                                       + "; ".join(_clip(one.get("text"), 80) for one in order.get("items") or []),
                              ref=str(said["run"]), data={"todos": ids, "session": "carried on"})
                    return {"carried_on": said["run"]}
                if "no room" in str(said.get("error") or ""):
                    return {"error": str(said.get("error"))}           # its turn comes when there is room
                why_not = f"its run could not be carried on ({_clip(said.get('error'), 200)})"
            return self._begin(project, title, order, ids, now,
                               why=why_not if session else "no run yet")

    def _resume(self, session: Dict[str, Any], now: datetime) -> bool:
        """A RUN CUT OFF BY A RESTART, CARRIED ON (RESUME_WORDS): True when it was, or when it waits for room."""
        project = session["project"]
        # TOLD AGAIN WHAT THE STRETCH CUT OFF WAS GIVEN (the user, 2026-12-12: "为什么重启后的继续没带上我的要求").
        words = RESUME_WORDS
        try:
            from ..work.runner import restart_words
            work = getattr(self.engine, "work", None)
            run = getattr(work, "run", None)
            if callable(run):
                words = restart_words(RESUME_WORDS, run(str(session.get("run") or "")), getattr(work, "db", None))
        except Exception:
            log.debug("what a cut-off run was given could not be read", exc_info=True)
        said = self.engine.carry_on(dict(session), words, bool(session.get("urgent")))
        if said.get("run") and not said.get("error"):
            session.update(run=str(said["run"]), resumed=int(session.get("resumed") or 0) + 1,
                           last_used=now.isoformat())
            if str(said["run"]) not in (session.get("runs") or []):
                session.setdefault("runs", []).append(str(said["run"]))
            self._save(session)
            self._log(project, "The work session's run was cut off by the application restarting - carried on from "
                               "its last save point", ref=str(said["run"]), data={"session": "resumed"})
            return True
        if "no room" in str(said.get("error") or ""):
            session["last_used"] = now.isoformat()
            self._save(session)
            return True                                  # its turn comes at the next look
        log.info("a cut-off run of %s could not be carried on: %s", project, said.get("error"))
        session["resumed"] = RESUME_MOST                 # reported as it stands, not tried again
        self._save(session)
        return False

    @staticmethod
    def stretch_from_chat(before: Optional[Dict[str, Any]], items: List[Dict[str, Any]]) -> bool:
        """WHETHER THIS STRETCH OF ITS RUN IS THE CHAT'S (the user, 2026-12-04: "我当时的规则是，chat发起的work放在work session
        里，这个是后台工作吧" - "做1"): begun or carried on for a word said in the chat - its clicks and questions in its
        task's panel; else the background's (a wait come, the state step, the scheduler) - in Approvals. A decision the
        user made on what it asked carries the stretch on as it was."""
        kinds = [str(one.get("woken_by") or "") for one in items or []]
        if "chat" in kinds:
            return True
        if kinds and all(kind.startswith("decision:") for kind in kinds):
            return from_chat(before or {})
        return False

    def _begin(self, project: str, title: str, order: Dict[str, Any], ids: List[str], now: datetime,
               why: str) -> Dict[str, Any]:
        before = self.get(project) or {}
        self._fold(project)
        said = self.engine.begin(dict(before, project=project, title=title, read_also=order.get("read_also") or []),
                                 self.opening(project, order), bool(order.get("urgent")))
        if said.get("error") or not said.get("run"):
            if said.get("no_room"):
                # ONLY THE APP'S LOG (the user, 2026-12-13): the scheduler asks again about once a minute, and each
                # line had filled the project's context - half of the latest entries sessions were given.
                log.info("a work session for %s could not begin: %s", project, said.get("error"))
            else:
                self._log(project, "A work session could not begin: " + _clip(said.get("error") or "no run", 300),
                          data={"todos": ids})
            return {"error": str(said.get("error") or "no run began")}
        session = {"project": project, "title": title, "state": WORKING, "run": str(said["run"]),
                   "runs": [str(said["run"])], "unit": str(said.get("unit") or before.get("unit") or ""),
                   "folder": str(said.get("folder") or before.get("folder") or ""),
                   "opened_at": now.isoformat(), "last_used": now.isoformat(), "tokens": 0, "run_tokens": {},
                   "todos": ids, "items": order.get("items") or [], "urgent": bool(order.get("urgent")),
                   "rank": order.get("rank"), "queued": [], "reported": [], "begun_because": why,
                   "last_state": str(before.get("last_state") or ""), "closed_at": "", "closed_why": "",
                   "by_chat": self.stretch_from_chat(before, order.get("items") or [])}
        self._save(session)
        self._log(project, f"A work session began ({why}) with {len(ids)} to-do(s): "
                           + "; ".join(_clip(one.get("text"), 80) for one in order.get("items") or []),
                  ref=session["run"], data={"todos": ids, "session": "began", "because": why})
        return {"began": session["run"]}

    def _fold(self, project: str) -> None:
        """BEGUN AGAIN FROM THE CONTEXT: the project's change log folded first (its summary merged - item 1's fold)
        when it has outgrown its window."""
        try:
            context = self.pictures.folders.context(project)
            summarise = getattr(self.pictures, "_summarise", None)
            if callable(summarise) and context.fold_due():
                context.fold(summarise)
        except Exception:
            log.info("the context of %s could not be folded before its session began again", project, exc_info=True)

    # -- looked after ----------------------------------------------------------------------------------------
    def look(self) -> List[Dict[str, Any]]:
        """EACH SESSION LOOKED AT: a run going - its use counted; a run ended - its REPORT made (once), the session
        idle, and what came of the thing meanwhile carried on with that same run - never closed for idleness.
        The reports made now, for the stage to hand over."""
        now = self.clock()
        made: List[Dict[str, Any]] = []
        for session in self.all():
            project = session["project"]
            if session.get("state") == WORKING:
                state = self.engine.state(str(session.get("run") or ""))
                # What its runs read, each run's own count (a run carried on counts on from where it was).
                session.setdefault("run_tokens", {})[str(session.get("run") or "")] = int(state.get("tokens_in") or 0)
                session["tokens"] = sum(int(one or 0) for one in session["run_tokens"].values())
                if state.get("going"):
                    session["last_used"] = now.isoformat()
                    self._save(session)
                    continue
                if state.get("status") == INTERRUPTED_STATUS and int(session.get("resumed") or 0) < RESUME_MOST:
                    if self._resume(session, now):
                        continue                         # carried on, or waiting for room: nothing to report
                report = self._report(session, state)
                made.append(report)
                session.setdefault("reported", []).append(session.get("run"))
                session.update(state=IDLE, last_used=now.isoformat(),
                               last_state=_clip(state.get("report") or state.get("status"), STATE_CHARS),
                               last_status=str(state.get("status") or ""))
                self._save(session)
                if session.get("queued"):
                    # NOT ONE THE RUN JUST SET WAITING (the user, 2026-11-29: "为什么弹了两次" - a to-do queued while its
                    # run went on was carried on two seconds after that run set it waiting for the user, and reported
                    # the same again): its wait keeps it, woken by what it waits for - one woken by a wait stays.
                    waiting = {str(one.get("todo") or "") for one in report.get("waits") or [] if isinstance(one, dict)}
                    queued = [one for one in session["queued"]
                              if str(one.get("todo") or "") not in waiting or one.get("woken_by")]
                    session["queued"] = []
                    self._save(session)
                    if queued:
                        self.open(project, str(session.get("title") or project),
                                  {"items": queued, "urgent": any(one.get("urgent") for one in queued),
                                   "rank": min([int(one.get("rank") or 10 ** 6) for one in queued] or [10 ** 6])})
                continue
        return made

    def _report(self, session: Dict[str, Any], state: Dict[str, Any]) -> Dict[str, Any]:
        """A DELIVERABLE REPORT of a run of the session: status, deliverable, where, what is left, hints."""
        status = str(state.get("status") or "")
        handed = [one for one in state.get("handed") or [] if isinstance(one, dict)]
        left = [str(one) for one in state.get("left") or [] if str(one).strip()]
        urgent = bool(session.get("urgent"))
        deadlines = [one.get("deadline") for one in session.get("items") or []
                     if (one.get("deadline") or {}).get("kind") in ("firm", "estimate")]
        report = {"source": "session", "project": session["project"], "project_title": session.get("title") or "",
                  "run": session.get("run"), "todos": list(session.get("todos") or []),
                  "items": [{"todo": one.get("todo"), "text": one.get("text")} for one in session.get("items") or []],
                  "status": status or "ended", "done": status == "done",
                  "deliverable": [{"title": str(one.get("title") or one.get("kind") or ""),
                                   "kind": str(one.get("kind") or ""),
                                   "where": str(one.get("path") or one.get("where") or one.get("url") or "")}
                                  for one in handed][:12],
                  "where": str(state.get("folder") or session.get("folder") or ""),
                  "left": left[:10], "summary": _clip(state.get("report"), REPORT_CHARS),
                  "hints": {"urgent": urgent, "deadlines": deadlines[:5],
                            "say": "now" if urgent or status != "done" else "at report time",
                            "waits_for_user": bool(state.get("asks"))}}
        # ITEM 2b: the reviewer's word, the waits the run set, its design loop (the stage takes each of them).
        review = state.get("review") if isinstance(state.get("review"), dict) else {}
        report["review"] = {"stopped": review.get("stopped") or {}, "reviews": int(review.get("reviews") or 0),
                            "final": review.get("final") or {}}
        report["waits"] = [one for one in state.get("waits") or [] if isinstance(one, dict)]
        # and what it said came of them (waiting_done; 2026-12-01)
        report["waits_done"] = [one for one in state.get("waits_done") or [] if isinstance(one, dict)]
        report["design"] = state.get("design") if isinstance(state.get("design"), dict) else {}
        report["changed"] = [str(one) for one in state.get("changed") or []]
        # ITS TOOLS' FAILURES, with the hand-off - to be read later (agent/work/tool_failures.py; the user, 2026-11-24).
        report["tool_failures"] = [one for one in state.get("tool_failures") or [] if isinstance(one, dict)]
        # ITS REFERENCES - used, every verdict, or why none (agent/work_stage/references.py; the user, 2026-11-23).
        from .references import summary as _references
        report["references"] = _references(state.get("references") if isinstance(state.get("references"), dict)
                                           else {})
        if report["references"].get("missing"):
            # NEVER HIDDEN: finished without a judged reference - said with what is left.
            report["left"] = (report["left"] + ["No reference was judged for this work: look at its form yourself"])[:10]
        if report["review"]["stopped"] and open_points(
                report, state, hand=lambda item: self.engine.hand(str(session.get("run") or ""), item)):
            pass                                         # handed over as made, the reviewer's last points with it
        elif report["review"]["stopped"]:
            # STOPPED BY THE REVIEWER: not done, for the user (handoff.py "not_done").
            report.update(status="not done, for the user", done=False)
            report["hints"].update(say="now", waits_for_user=True)
        self._log(session["project"], f"The work session's run ended - {report['status']}: "
                                      + _clip(state.get("report") or "(no report)", 600),
                  ref=str(session.get("run") or ""),
                  data={"todos": report["todos"], "session": "report", "status": report["status"],
                        "deliverable": [one["title"] for one in report["deliverable"]], "left": report["left"]})
        return report

    def close(self, project: str, why: str) -> bool:
        """SET ASIDE (for a more urgent thing - allocator.py): its run stopped where it stands - carried on later, never
        begun again - and where it stood written into the thing's context."""
        with self._lock:
            session = self.get(project)
            if not session or session.get("state") != WORKING:
                return False
            if session.get("state") == WORKING and session.get("run"):
                try:
                    self.engine.stop(str(session["run"]))
                except Exception:
                    log.info("the run of %s's session could not be stopped", project, exc_info=True)
            state = (_clip(session.get("last_state"), STATE_CHARS) or "nothing reported yet")
            worked = "; ".join(_clip(one.get("text"), 80) for one in session.get("items") or [])
            session.update(state=IDLE, closed_at=self.clock().isoformat(), closed_why=why,
                           last_state=state)
            self._save(session)
        self._log(project, f"The work was set aside ({why}). It had worked on: {worked or '(nothing)'}. "
                           f"Where it stood: {state}", ref=str(session.get("run") or ""),
                  data={"session": "closed", "why": why, "todos": session.get("todos") or []})
        return True

    def pause(self, project: str) -> bool:
        session = self.get(project)
        if not session or session.get("state") != WORKING:
            return False
        done = bool(self.engine.pause(str(session.get("run") or "")))
        if done:
            session["paused_for_room"] = True
            self._save(session)
        return done

    def resume(self, project: str) -> bool:
        session = self.get(project)
        if not session or not session.get("paused_for_room"):
            return False
        done = bool(self.engine.resume(str(session.get("run") or "")))
        session["paused_for_room"] = False
        self._save(session)
        return done

    def paused(self) -> List[str]:
        return [one["project"] for one in self.all() if one.get("paused_for_room") and one.get("state") == WORKING]


#: The file of the reviewer's last points, put beside the deliverables - and its title as a deliverable of its own.
OPEN_POINTS_FILE = "Still unverified or disputed - the reviewer's last points.md"
OPEN_POINTS_TITLE = "Still unverified or disputed"


def open_points(report: Dict[str, Any], state: Dict[str, Any],
                hand: Optional[Callable[[Dict[str, Any]], Any]] = None) -> bool:
    """STOPPED AT ITS FINAL CHECK, HANDED OVER ALL THE SAME (the user, 2026-12-08: "卡在上限时，交付给你并附上没解决的问题
    ... 这个可以的" - a list of 16 jobs sent back three times, each time for a few links or pay figures, had ended "not
    done" and been put aside): the deliverables handed over as made, with a file beside them of the reviewer's last round
    as it wrote it - "Still unverified or disputed" - said in the report and in what is left, for the user to look at or
    not. Only at the final deliverable (an outside step stopped is never done), and only with something made. True when
    so handed over. `hand`: the file put on the run's own list of what it handed over too, A DELIVERABLE OF ITS OWN KIND
    (the user, 2026-12-08: "也做 作为一个特殊deliverable") - shown in the panel with the others, each point a thing to
    check before using what it made."""
    from .reviewer import FINAL
    stopped = (report.get("review") or {}).get("stopped") or {}
    made = [one for one in report.get("deliverable") or [] if one.get("where")]
    if stopped.get("checkpoint") != FINAL or not made:
        return False
    points = [one for one in stopped.get("last") or [] if isinstance(one, dict) and one.get("say")] \
        or [{"say": str(one), "severity": "", "file": ""} for one in stopped.get("reasons") or [] if str(one).strip()]
    lines = ["# Still unverified or disputed", "",
             f"The reviewer sent the deliverables back {int(stopped.get('fails') or 0)} times; they are handed over as "
             "they are. Its last round's points, as it wrote them - check the ones that matter to you:", ""]
    for n, one in enumerate(points, 1):
        severity = str(one.get("severity") or "").strip()
        lines.append(f"{n}. {'(' + severity + ') ' if severity else ''}{str(one.get('say') or '').strip()}"
                     + (f"  \n   In: {one['file']}" if one.get("file") else ""))
    where = ""
    for one in made:
        place = Path(str(one["where"]))
        folder = place.parent if place.suffix else place
        if folder.is_dir():
            where = str(folder / OPEN_POINTS_FILE)
            break
    if not where and state.get("folder") and Path(str(state["folder"])).is_dir():
        where = str(Path(str(state["folder"])) / OPEN_POINTS_FILE)
    if where:
        try:
            Path(where).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
            report["deliverable"] = (list(report["deliverable"]) + [
                {"title": OPEN_POINTS_TITLE, "kind": "open points", "where": where}])[:13]
            if callable(hand):
                try:
                    hand({"kind": "file", "special": "open points", "title": OPEN_POINTS_TITLE, "path": where,
                          "how": "The reviewer sent the deliverables back the most times it may; they were handed "
                                 "over as they are. These are its last points - look at the ones that matter to you "
                                 "before you use them.",
                          "check": [_clip(one.get("say"), 600) for one in points][:20], "ready": True})
                except Exception:
                    log.warning("the reviewer's last points could not be put with what it handed over", exc_info=True)
        except OSError:
            log.warning("the reviewer's last points could not be written beside the deliverables", exc_info=True)
            where = ""
    told = f"Still unverified or disputed ({len(points)}) - the reviewer's last points" + (f": {where}" if where else "")
    report["summary"] = (str(report.get("summary") or "").rstrip() + "\n\n" + "\n".join(
        [told] + [f"- {_clip(one.get('say'), 300)}" for one in points[:6]])).strip()
    report["left"] = ([told] + [one for one in report.get("left") or []])[:10]
    report["review"] = dict(report.get("review") or {}, stopped={}, open_points=points)
    report.update(status="done", done=True)
    return True


__all__ = ["WorkSessions", "from_chat", "MOST_TOKENS", "WORKING", "IDLE", "CLOSED", "open_points"]
