"""THE SAFARI EXTENSION, MADE ON A MAC (platform_layer/safari_extension.py; the user, 2026-12-21: "你做吧").

    python3 scripts/build_safari_extension.py [OUT_DIR] [--sign "Developer ID Application: ..."]

Makes OUT_DIR/WaterMelon for Safari.app (default dist/safari_extension): the extension's files and the handler in
its app extension, signed ad hoc unless a Developer ID is named. Needs the command line tools (xcrun swiftc).
Opened once (or put in /Applications), Safari lists it in Settings > Extensions.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main() -> int:
    from personalized_agent.platform_layer import safari_extension
    from personalized_agent.version import __version__
    args = sys.argv[1:]
    identity = "-"
    if "--sign" in args:
        at = args.index("--sign")
        identity = args[at + 1]
        del args[at:at + 2]
    out = Path(args[0]) if args else ROOT / "dist" / "safari_extension"
    out.mkdir(parents=True, exist_ok=True)
    app = safari_extension.build(out, __version__, safari_extension.default_icon(), identity)
    print(app)
    return 0


if __name__ == "__main__":
    sys.exit(main())
