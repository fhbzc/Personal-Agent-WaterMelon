"""Every way a person is known, across channels (heartbeat/connections/store.py `identities` - moved there from the old
daily agenda's waiting on someone when the agenda was deleted, the user, 2026-11-23: "好的"; read by the work stage's
waits and the Society checker). Everything here is made up."""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

import support  # noqa: F401
from support import TemporaryAgent

from personalized_agent.heartbeat.connections.store import identities


class IdentitiesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.agent = TemporaryAgent()
        self.addCleanup(self.agent.cleanup)
        self.db = self.agent.app.db
        now = datetime.now(timezone.utc).isoformat()
        self.db.execute("INSERT INTO connection_people (id, name, aliases, called, created_at, updated_at) "
                        "VALUES ('person_tess', 'Tess Marlowe', '[\"Tessie\"]', '[\"Tess姐\"]', ?, ?)", (now, now))
        self.db.execute("INSERT INTO connection_accounts (id, person_id, platform, handle, created_at, updated_at) "
                        "VALUES ('acc1', 'person_tess', 'email', 'tess@harbour.example', ?, ?)", (now, now))
        self.db.execute("INSERT INTO connection_accounts (id, person_id, platform, handle, created_at, updated_at) "
                        "VALUES ('acc2', 'person_tess', 'WeChat', 'TM-灯塔', ?, ?)", (now, now))

    def test_the_person_known_on_every_channel(self) -> None:
        known = identities(self.db, "person_tess")
        for one in ("Tess Marlowe", "Tessie", "Tess姐", "tess@harbour.example", "TM-灯塔"):
            self.assertIn(one, known)

    def test_no_one_known_by_that_id(self) -> None:
        self.assertEqual(identities(self.db, "person_nobody"), [])


if __name__ == "__main__":
    unittest.main()
