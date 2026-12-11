"""WHAT A CARD SENDS, READ BY THE CODE ITSELF (the user, 2026-12-01: "你起码得列出来你传的zip的位置什么的，这样我可以自己查看吧";
the general way agreed - "我觉得可以": a card's contents come from the very thing approved, read by the code; the model's
overview only beside it).

- `sent_file(path)`: a file that goes out - its whole path (a link on the card: its folder opened, it chosen), its
  size and its sha256 (bound into what the click approves: a file built again is asked again).
- `describe_zip(path)`: a browser extension's package - its manifest (version, permissions, sites) and each file's
  sha256.
- `package_items(now, before)`: the card's lines for it - the version from what was sent last to the same place,
  permissions and sites kept or CHANGED, the files added, removed and changed; with nothing to compare, what is in it.
- `last_upload` / `record_upload`: what was sent last to one place (an account and its item), kept once it went.
  Only what this application sent: one put up by hand elsewhere is not known.
"""

from __future__ import annotations

import hashlib
import json
import logging
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)

#: The files named on a card at most, in one line's detail.
FILES_SAID_MOST = 60

SCHEMA = """
CREATE TABLE IF NOT EXISTS account_uploads (
    account_id TEXT NOT NULL,
    target     TEXT NOT NULL,
    at         TEXT NOT NULL,
    path       TEXT NOT NULL DEFAULT '',
    sha256     TEXT NOT NULL DEFAULT '',
    manifest   TEXT NOT NULL DEFAULT '{}',
    files      TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS account_uploads_target ON account_uploads(account_id, target, at);
"""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sent_file(path: Any) -> Dict[str, Any]:
    """A file that goes out: its whole path, its size, its sha256 - {} when it cannot be read."""
    try:
        found = Path(str(path))
        digest = hashlib.sha256()
        with found.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                digest.update(chunk)
        return {"path": str(found), "size": found.stat().st_size, "sha256": digest.hexdigest()}
    except OSError:
        return {}


def describe_zip(path: Any) -> Dict[str, Any]:
    """An extension's package: its manifest's version, permissions and sites, and each file's sha256 - {} when it is
    not a zip to read."""
    try:
        with zipfile.ZipFile(str(path)) as packed:
            files = {info.filename: _sha256(packed.read(info)) for info in packed.infolist() if not info.is_dir()}
            try:
                manifest = json.loads(packed.read("manifest.json").decode("utf-8-sig"))
            except (KeyError, ValueError):
                manifest = {}
    except (OSError, zipfile.BadZipFile, ValueError):
        return {}
    if not isinstance(manifest, dict):
        manifest = {}
    kept = {"version": str(manifest.get("version") or ""),
            "permissions": sorted(str(one) for one in manifest.get("permissions") or []),
            "host_permissions": sorted(str(one) for one in manifest.get("host_permissions") or []),
            "optional_permissions": sorted(str(one) for one in manifest.get("optional_permissions") or [])}
    return {"manifest": kept, "files": files}


def _listed(names: List[str]) -> str:
    shown = names[:FILES_SAID_MOST]
    return "\n".join(shown) + (f"\n... and {len(names) - len(shown)} more" if len(names) > len(shown) else "")


def package_items(now: Dict[str, Any], before: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """The card's lines for a package - each {"title", "detail", "changed"}: `changed` marks what the user should look
    at (a permission or a site added or taken away)."""
    if not now:
        return []
    manifest, files = now.get("manifest") or {}, now.get("files") or {}
    old_manifest = (before or {}).get("manifest") or {}
    old_files = (before or {}).get("files") or {}
    out: List[Dict[str, Any]] = []
    version = manifest.get("version") or "?"
    if before:
        out.append({"title": f"Version {old_manifest.get('version') or '?'} -> {version}",
                    "detail": "Compared with what this app last sent to the same place.", "changed": False})
    else:
        out.append({"title": f"Version {version}",
                    "detail": "Nothing sent to this place from this app before - nothing to compare with.",
                    "changed": False})
    for key, said in (("permissions", "Permissions"), ("host_permissions", "Sites it may reach"),
                      ("optional_permissions", "Optional permissions")):
        mine, old = list(manifest.get(key) or []), list(old_manifest.get(key) or [])
        if not before:
            if mine:
                out.append({"title": f"{said}: {', '.join(mine)}", "detail": "", "changed": False})
            continue
        added, gone = [one for one in mine if one not in old], [one for one in old if one not in mine]
        if added or gone:
            out.append({"title": f"{said} CHANGED", "detail": "\n".join(
                [*(f"added: {one}" for one in added), *(f"taken away: {one}" for one in gone)]), "changed": True})
        elif mine:
            out.append({"title": f"{said} unchanged: {', '.join(mine)}", "detail": "", "changed": False})
    if before:
        added = sorted(name for name in files if name not in old_files)
        gone = sorted(name for name in old_files if name not in files)
        changed = sorted(name for name in files if name in old_files and files[name] != old_files[name])
        if added or gone or changed:
            parts = [*(f"changed: {one}" for one in changed), *(f"added: {one}" for one in added),
                     *(f"taken away: {one}" for one in gone)]
            title = "Files: " + "; ".join(filter(None, [
                f"changed {', '.join(changed[:4])}" + ("..." if len(changed) > 4 else "") if changed else "",
                f"{len(added)} added" if added else "", f"{len(gone)} taken away" if gone else ""]))
            out.append({"title": title, "detail": _listed(parts), "changed": False})
        else:
            out.append({"title": "Files: the same as last time", "detail": "", "changed": False})
    else:
        out.append({"title": f"Files: {len(files)}", "detail": _listed(sorted(files)), "changed": False})
    return out


def _ready(db: Any) -> None:
    for statement in SCHEMA.split(";"):
        if statement.strip():
            db.execute(statement)


def last_upload(db: Any, account_id: str, target: str) -> Optional[Dict[str, Any]]:
    """What this app last sent to one place - its manifest and files - or None."""
    if db is None:
        return None
    try:
        _ready(db)
        row = db.query_one("SELECT * FROM account_uploads WHERE account_id = ? AND target = ? ORDER BY at DESC LIMIT 1",
                           (str(account_id), str(target)))
    except Exception:
        log.debug("what was sent last could not be read", exc_info=True)
        return None
    if row is None:
        return None
    return {"at": row["at"], "path": row["path"], "sha256": row["sha256"],
            "manifest": json.loads(row["manifest"] or "{}"), "files": json.loads(row["files"] or "{}")}


def record_upload(db: Any, account_id: str, target: str, path: Any, at: str) -> None:
    """Kept once it went: what was sent to this place, for the next card to compare with."""
    if db is None:
        return
    said, shown = describe_zip(path), sent_file(path)
    try:
        _ready(db)
        db.execute("INSERT INTO account_uploads (account_id, target, at, path, sha256, manifest, files) "
                   "VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (str(account_id), str(target), at, str(path), shown.get("sha256", ""),
                    json.dumps(said.get("manifest") or {}), json.dumps(said.get("files") or {})))
    except Exception:
        log.debug("what was sent could not be kept", exc_info=True)


__all__ = ["sent_file", "describe_zip", "package_items", "last_upload", "record_upload"]
