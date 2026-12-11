"""WHAT A WALK OF THE USER'S FOLDERS LEAVES ALONE - the learning's (learning/reading.py
`_walk_files`) and Play's search of a project's folders by name (agent/playworld.py `names_in`).
Once the local index's rules; kept here when it was taken out (the user, 2026-11-22: "remove
it").

  * FOLDERS NEVER GONE INTO: what tools make and remake (version control,
    environments, caches, builds), the places keys and sign-ins are kept,
    and the application folders of the system.
  * FILES NEVER READ: anything named like a secret (.env, keys,
    credentials), and a file that is only in the cloud - a placeholder that
    opening would download (OneDrive and the like on Windows, iCloud on a
    Mac).
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Iterable

SKIPPED_FOLDERS = frozenset({
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv",
    ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".gradle", ".idea",
    "site-packages", "dist-packages", ".cache", "build", "dist",
    ".next", ".nuxt", "target", "obj", ".terraform", ".ipynb_checkpoints",
    ".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".password-store",
    "$recycle.bin", "system volume information",
})
#: The application folders of the system, right under the user's home: by
#: those names anywhere else, a folder of the user's own.
HOME_ONLY_SKIPPED = frozenset({"appdata", "library"})
#: Folder names found anywhere in a path that mean "leave it": a virtual
#: environment's own marker files are looked for too (`skipped_folder`).
_ENV_MARKERS = ("pyvenv.cfg", "conda-meta")

_SECRET_NAME = re.compile(
    r"(^\.env(\..*)?$|^\.netrc$|^\.npmrc$|^\.pypirc$|^id_(rsa|dsa|ecdsa|ed25519)"
    r"|\.(pem|key|p12|pfx|keystore|jks|kdbx|ovpn)$|secret|credential|password|passwd"
    r"|token|apikey|api_key|private[_-]?key)", re.IGNORECASE)

# Windows file attributes of a file that is only in the cloud.
_RECALL_ON_OPEN = 0x00040000
_RECALL_ON_DATA_ACCESS = 0x00400000
_OFFLINE = 0x00001000


def skipped_folder(path: Path, never: Iterable[Path] = ()) -> bool:
    """Whether a folder is left alone: by its name, as a virtual
    environment, or as one of the places it may never go (the agent's own
    data, and what the agents may not read)."""
    name = path.name.lower()
    if name in SKIPPED_FOLDERS or (name.startswith(".") and name not in (".github",)):
        return True
    if name in HOME_ONLY_SKIPPED and _norm(path.parent) == _norm(Path.home()):
        return True
    if any((path / marker).exists() for marker in _ENV_MARKERS):
        return True
    resolved = _norm(path)
    return any(resolved == _norm(one) or resolved.startswith(_norm(one) + os.sep)
               for one in never)


def secret_name(name: str) -> bool:
    return bool(_SECRET_NAME.search(name))


def cloud_only(info: os.stat_result, name: str) -> bool:
    """A placeholder that reading would download: by its attributes on
    Windows, by its name on a Mac (iCloud's ".name.icloud")."""
    attributes = getattr(info, "st_file_attributes", 0) or 0
    if attributes & (_RECALL_ON_OPEN | _RECALL_ON_DATA_ACCESS | _OFFLINE):
        return True
    return name.startswith(".") and name.endswith(".icloud")


def _norm(path: Path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


__all__ = ["skipped_folder", "secret_name", "cloud_only", "SKIPPED_FOLDERS"]
