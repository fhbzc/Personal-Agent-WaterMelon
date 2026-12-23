"""WHAT CHANGES IN THE USER'S DATA WHEN THE APPLICATION IS UPDATED, DONE ONCE, IN ORDER (the user, 2026-11-28: "这个
migration应该是其它用户也可以做的，需要作为一个migration package, 对之前版本的用户做migration").

Each migration is a module here, named by its number (`m0001_...`), saying what it changes (`SUMMARY`), when it runs
(`PHASE`: "data" - on the database alone, as the application opens it, before anything reads it; "app" - with the
application built, for one that needs its stores) and how (`run(ctx)` -> what it changed, counted). The runner:

  * runs every one not done yet, in their order - a user coming from any earlier version has each in turn;
  * BACKS THE DATA UP FIRST - the database whole (SQLite's own backup), and the folders a migration names
    (`BACKS_UP`) - once a start, before the first one that is to run, into <data>/backups/before-migration-<time>/;
    ONLY THE COPY OF THE VERSION UPDATED FROM KEPT (the user, 2026-11-28: "只保存用户之前安装版本的copy。比如我现在是
    1.0->2.0->3.0, 3.0更新完成后，1.0的copy就不要了"): once every migration of a start is done, the copies before it
    are let go - one that failed keeps them all;
  * keeps what came of each in the database (`migrations`: its id, when, the version, done or failed, what it changed);
  * stops at one that fails - its changes rolled back where it made them in one write (`ctx.db.write()`), the error
    kept - and runs it again, and those after it, at the next start: the application starts either way;
  * is never run by a work's own process (it opens the same data) - the application's alone.

Every migration can be run again: it changes only what is not changed yet. A new install runs them all, on nothing.

TRY ONE ON A COPY: `python -m personalized_agent.migrations <a copy of agent.db>` runs them on that copy and says what
they changed - never on the data in use.
"""

from __future__ import annotations

import importlib
import json
import logging
import os
import shutil
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)

PHASES = ("data", "app")
#: The backups taken before migrations, kept once an update is done: the one of the version updated from.
MOST_BACKUPS = 1
BACKUP_PREFIX = "before-migration-"
#: The work's own processes open the same data: they never migrate it (data_manage/storage/database.py CHILD_ENV).
CHILD_ENV = "PA_WORK_CHILD"

SCHEMA = """
CREATE TABLE IF NOT EXISTS migrations (
    id          TEXT PRIMARY KEY,
    status      TEXT NOT NULL,              -- done | failed
    at          TEXT NOT NULL,
    version     TEXT NOT NULL DEFAULT '',
    report      TEXT NOT NULL DEFAULT '{}'
);
"""


@dataclass
class Context:
    """What a migration is given: the database (`db.write()` for its changes, one write - rolled back whole if it
    fails), where the data is, the settings, and - in the "app" phase - the application."""
    db: Any
    data_dir: Optional[Path] = None
    config: Any = None
    app: Any = None
    notes: List[str] = field(default_factory=list)

    def has_table(self, name: str) -> bool:
        return bool(self.db.query("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)))

    def has_column(self, table: str, column: str) -> bool:
        return self.has_table(table) and any(row["name"] == column
                                             for row in self.db.query(f"PRAGMA table_info({table})"))


#: EVERY MIGRATION, IN ITS ORDER - named here, not found by looking in the folder: a frozen build (PyInstaller) takes
#: in what is imported by name and nothing else. A new one is added here (tests/test_migrations.py holds every module
#: of the folder is).
ALL = ("m0001_todos_cleared", "m0002_stage_terms_orphans", "m0003_things_from_projects",
       "m0004_work_activity_backfill", "m0005_moments_in_utc",
       "m0006_dues_in_utc", "m0007_coding_agent_waits_closed",
       "m0008_coding_agent_asks_closed", "m0009_coding_agent_asks_closed_by_type",
       "m0010_recommendation_rules", "m0011_thing_notification_rules",
       "m0012_old_reminders_to_things",
       "m0013_things_without_notifications",
       "m0014_defaults_out_of_users_md", "m0015_achievements", "m0016_growth_days", "m0017_side_reads",
       "m0018_event_times", "m0019_chat_notes", "m0020_chats_made_by_the_chat",
       "m0021_chats_begun_in_the_chat")


def migrations() -> List[Any]:
    """Every migration module, in its order."""
    from . import (m0001_todos_cleared, m0002_stage_terms_orphans, m0003_things_from_projects,  # noqa: F401
                   m0004_work_activity_backfill, m0005_moments_in_utc,
                   m0006_dues_in_utc, m0007_coding_agent_waits_closed,
                   m0008_coding_agent_asks_closed, m0009_coding_agent_asks_closed_by_type,
                   m0010_recommendation_rules, m0011_thing_notification_rules,
                   m0012_old_reminders_to_things,
                   m0013_things_without_notifications, m0014_defaults_out_of_users_md,
                   m0015_achievements, m0016_growth_days, m0017_side_reads, m0018_event_times,
                   m0019_chat_notes, m0020_chats_made_by_the_chat, m0021_chats_begun_in_the_chat)
    found = [importlib.import_module(f"{__name__}.{name}") for name in ALL]
    for module in found:
        module.ID = module.__name__.rsplit(".", 1)[-1]
        if getattr(module, "PHASE", "data") not in PHASES:
            raise ValueError(f"{module.ID}: an unknown phase {module.PHASE!r}")
    return found


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ensure(db: Any) -> None:
    with db.write() as conn:
        conn.executescript(SCHEMA)


def done(db: Any) -> Dict[str, Dict[str, Any]]:
    """What came of each one run: {id: {"status", "at", "version", "report"}}."""
    _ensure(db)
    out = {}
    for row in db.query("SELECT * FROM migrations"):
        try:
            report = json.loads(row["report"] or "{}")
        except ValueError:
            report = {}
        out[row["id"]] = {"status": row["status"], "at": row["at"], "version": row["version"], "report": report}
    return out


def pending(db: Any, phase: str = "") -> List[Any]:
    finished = {key for key, one in done(db).items() if one["status"] == "done"}
    return [module for module in migrations()
            if module.ID not in finished and (not phase or getattr(module, "PHASE", "data") == phase)]


#: The copy made at this start (its data phase's), for its app phase too: one copy an update, not two.
_made: Dict[str, Path] = {}


def back_up(db: Any, data_dir: Optional[Path], folders: List[str]) -> Optional[Path]:
    """The database whole and the folders named, under <data>/backups/before-migration-<time>/. None where there is
    nowhere to put it. (The copies before it let go only once the update is done: `let_go_older`.)"""
    if data_dir is None:
        return None
    root = Path(data_dir) / "backups"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = root / f"{BACKUP_PREFIX}{stamp}"
    target.mkdir(parents=True, exist_ok=True)
    source_path = Path(getattr(db, "path", "") or "")
    if source_path.is_file():
        copy = sqlite3.connect(str(target / source_path.name))
        try:
            db.connection.backup(copy)
        finally:
            copy.close()
    for name in dict.fromkeys(folders):
        here = Path(data_dir) / name
        if here.is_dir():
            shutil.copytree(here, target / name, dirs_exist_ok=True)
        elif here.is_file():
            shutil.copy2(here, target / name)
    return target


def let_go_older(data_dir: Optional[Path], keep: Optional[Path]) -> List[str]:
    """THE UPDATE DONE: every copy before `keep` (the one of the version updated from) let go - MOST_BACKUPS kept."""
    if data_dir is None or keep is None:
        return []
    root = Path(data_dir) / "backups"
    if not root.is_dir():
        return []
    copies = sorted(one for one in root.iterdir() if one.is_dir() and one.name.startswith(BACKUP_PREFIX)
                    and one.name <= Path(keep).name)
    gone = []
    for old in copies[:-MOST_BACKUPS]:
        shutil.rmtree(old, ignore_errors=True)
        gone.append(old.name)
    return gone


def run_pending(db: Any, phase: str = "data", data_dir: Optional[Path] = None, config: Any = None, app: Any = None,
                version: str = "", backup: bool = True) -> Dict[str, Any]:
    """EVERY MIGRATION OF THIS PHASE NOT DONE YET, IN ORDER - the data backed up first. What came of it: {"ran":
    [ids], "failed": id or "", "backup": where, "reports": {id: what it changed}}."""
    out: Dict[str, Any] = {"ran": [], "failed": "", "backup": "", "reports": {}}
    if os.environ.get(CHILD_ENV):
        return out
    waiting = pending(db, phase)
    if not waiting:
        return out
    # THE APP PHASE WAITS FOR THE DATA PHASE: one of it failed, nothing of the app phase runs on that data.
    earlier = pending(db, "data") if phase == "app" else []
    if earlier:
        out["failed"] = earlier[0].ID
        log.warning("migrations of the %s phase wait for %s, not done", phase, earlier[0].ID)
        return out
    made: Optional[Path] = None
    if backup:
        try:
            folders = [name for module in waiting for name in getattr(module, "BACKS_UP", ())]
            key = str(Path(getattr(db, "path", "") or "").resolve()) if getattr(db, "path", "") else ""
            made = _made.get(key) if phase == "app" and key and not folders else None
            if made is None or not made.is_dir():
                made = back_up(db, data_dir, folders)
                if key and made is not None:
                    _made[key] = made
            out["backup"] = str(made or "")
        except Exception:
            log.exception("the data could not be backed up: no migration is run")
            out["failed"] = waiting[0].ID
            return out
    for module in waiting:
        ctx = Context(db=db, data_dir=Path(data_dir) if data_dir else None, config=config, app=app)
        try:
            report = dict(module.run(ctx) or {})
            if ctx.notes:
                report["notes"] = ctx.notes[:50]
            status = "done"
        except Exception as exc:
            log.exception("the migration %s failed: nothing of it is kept, it is tried again at the next start",
                          module.ID)
            report, status = {"error": f"{type(exc).__name__}: {exc}"[:1000]}, "failed"
        with db.write() as conn:
            conn.execute("INSERT OR REPLACE INTO migrations (id, status, at, version, report) VALUES (?, ?, ?, ?, ?)",
                         (module.ID, status, _now(), version, json.dumps(report, ensure_ascii=False, default=str)))
        out["reports"][module.ID] = report
        if status != "done":
            out["failed"] = module.ID
            break
        out["ran"].append(module.ID)
        log.info("migration %s done: %s", module.ID, json.dumps(report, ensure_ascii=False, default=str)[:600])
    if not out["failed"] and made is not None:
        try:
            out["let_go"] = let_go_older(data_dir, made)
        except Exception:                                # pragma: no cover - a copy too many, nothing worse
            log.warning("the older backups could not be let go", exc_info=True)
    return out


__all__ = ["ALL", "Context", "migrations", "done", "pending", "run_pending", "back_up", "let_go_older", "PHASES", "MOST_BACKUPS"]
