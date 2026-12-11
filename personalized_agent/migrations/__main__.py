"""TRY THE MIGRATIONS ON A COPY: `python -m personalized_agent.migrations <a copy of agent.db>` - the data-phase
migrations not yet done on that copy, run on it, and what they changed. Never the data in use: give a copy."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 1:
        print(__doc__)
        return 2
    path = Path(args[0])
    if not path.is_file():
        print(f"no such file: {path}")
        return 2
    from ..data_manage.storage.database import Database
    from . import run_pending
    db = Database(path)
    said = run_pending(db, "data", data_dir=None, backup=False)
    print(json.dumps(said, ensure_ascii=False, indent=1, default=str))
    db.close()
    return 1 if said.get("failed") else 0


if __name__ == "__main__":
    raise SystemExit(main())
