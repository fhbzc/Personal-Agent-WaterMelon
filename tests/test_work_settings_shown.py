"""TWO PLACES FOR SETTINGS (the user, 2026-10-27): a run's ACTIVE SPEC on a
card at the top of its live session - changed there, sent to it at once - and
Work's settings for the NEXT start or Continue, never sent to a run that
goes. And Work's line of the going run, as the run is now."""

import json
import shutil
import subprocess
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "personalized_agent" / "api" / "web"


def _function(source: str, name: str) -> str:
    start = source.index(f"function {name}(")
    return source[start:source.index("\n}\n", start) + 3]


class TheRunsOwnSpecTests(unittest.TestCase):

    def _record(self, run, progress=None):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is needed")
        source = (WEB / "app.js").read_text(encoding="utf-8")
        script = (_function(source, "xpRecordSpec") + "process.stdout.write(JSON.stringify("
                  "xpRecordSpec(" + json.dumps(run) + "," + json.dumps(progress) + ")));")
        done = subprocess.run([node, "-e", script], capture_output=True, text=True,
                              encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_from_its_record_when_its_process_says_none(self) -> None:
        run = {"id": "run_1", "plan": {"way": "quick", "limits": {"minutes": 30},
               "packages": {"mode": "ask"}, "unconfined": True,
               "sessions": [{"limits": {"minutes": 45}, "sound": True}]}}
        self.assertEqual(self._record(run), {"way": "quick", "limits": {"minutes": 45},
                                             "packages": "ask", "packages_chosen": False,
                                             "sandbox": False, "sound": True})

if __name__ == "__main__":
    unittest.main()
