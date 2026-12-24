import tempfile
import unittest
from pathlib import Path

from agents import Consultant, Technician, database, seed


class Operations(unittest.TestCase):
    def setUp(self):
        self.db = database()
        self.addCleanup(self.db.close)
        seed(self.db)
        self.tech = Technician(self.db, "shop")

    def test_no_consent(self):
        self.assertEqual(self.tech.resolve(1, 1, 110)["reason"], "consent_missing")
        self.assertFalse(self.db.execute("SELECT * FROM deliveries").fetchall())

    def test_trigger(self):
        self.db.execute("UPDATE jobs SET matched=0")
        self.assertEqual(self.tech.resolve(2, 1, 110)["reason"], "trigger_not_matched")

    def test_read_only(self):
        before = self.db.total_changes
        Consultant(self.db, "shop").inspect(2, 110)
        self.assertEqual(before, self.db.total_changes)

    def test_scope_and_retry(self):
        self.assertEqual(self.tech.resolve(2, 1, 110)["status"], "verified")
        self.assertTrue(self.tech.resolve(2, 1, 110)["replay"])
        self.assertEqual(len(self.db.execute("SELECT * FROM deliveries").fetchall()), 1)
        self.assertEqual(Consultant(self.db, "other").inspect(2, 110)["reason"], "queue_stalled")

    def test_stale(self):
        for now in (99, 161):
            self.assertEqual(self.tech.resolve(2, 1, now)["status"], "escalated")

    def test_missing(self):
        self.assertEqual(self.tech.resolve(99, None, 110)["status"], "blocked")

    def test_ticket(self):
        self.db.execute("UPDATE jobs SET fault='private raw data' WHERE id=3")
        self.assertEqual(self.tech.resolve(3, 1, 110)["ticket"],
                         dict(reason="unknown_fault", revision=1, job=3))

    def test_revision(self):
        self.db.execute("UPDATE jobs SET revision=2")
        self.assertEqual(self.tech.resolve(2, 1, 110)["status"], "blocked")

    def test_verify_failure_rolls_back(self):
        self.assertEqual(self.tech.resolve(2, 1, 110, lambda *args: None)["status"], "escalated")
        self.assertEqual(self.tech.inspect(2, 110)["reason"], "queue_stalled")

    def test_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "store.db"
            db = database(path)
            seed(db)
            Technician(db, "shop").resolve(2, 1, 110)
            db.close()
            db = database(path)
            try:
                self.assertTrue(Technician(db, "shop").resolve(2, 1, 112)["replay"])
            finally:
                db.close()
