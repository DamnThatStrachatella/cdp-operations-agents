"""Two deterministic agents, one isolated SQLite delivery queue per app."""
import json
import sqlite3


def database(path=":memory:"):
    db = sqlite3.connect(path, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS jobs(
          app TEXT, id INTEGER, revision INTEGER, matched INTEGER,
          consent INTEGER, fault TEXT, heartbeat INTEGER, state TEXT,
          PRIMARY KEY(app,id));
        CREATE TABLE IF NOT EXISTS receipts(
          app TEXT, id INTEGER, revision INTEGER, result TEXT,
          PRIMARY KEY(app,id,revision));
        CREATE TABLE IF NOT EXISTS deliveries(
          app TEXT, id INTEGER, PRIMARY KEY(app,id));
    """)
    return db


def seed(db):
    db.executemany("INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?)", [
        ("shop", 1, 1, 1, 0, None, 100, "pending"),
        ("shop", 2, 1, 1, 1, "stalled", 100, "pending"),
        ("shop", 3, 1, 1, 1, "unknown", 100, "pending"),
        ("other", 2, 1, 1, 1, "stalled", 100, "pending"),
    ])


def diagnose(row, now):
    if not row or row["heartbeat"] is None or not 0 <= now - row["heartbeat"] <= 60:
        return "missing_or_stale"
    if row["matched"] != 1:
        return "trigger_not_matched"
    if row["consent"] != 1:
        return "consent_missing"
    if row["state"] != "pending":
        return "already_processed"
    return {None: "ready", "stalled": "queue_stalled"}.get(row["fault"], "unknown_fault")


class Consultant:
    """The host binds the authorized app. Input is a job ID, never SQL or chat text."""
    def __init__(self, db, app):
        self.db = db
        self.app = app

    def inspect(self, job, now):
        row = self.db.execute("SELECT * FROM jobs WHERE app=? AND id=?",
                              (self.app, job)).fetchone()
        return dict(job=job, reason=diagnose(row, now),
                    revision=row["revision"] if row else None)


def drain(db, app, job):
    """Simulated worker. A delivery is a local record only."""
    db.execute("""INSERT INTO deliveries SELECT app,id FROM jobs
                  WHERE app=? AND id=? AND fault IS NULL AND consent=1
                  AND matched=1 AND state='pending'""", (app, job))
    db.execute("UPDATE jobs SET state='done' WHERE app=? AND id=?", (app, job))


class Technician(Consultant):
    def resolve(self, job, revision, now, worker=drain):
        db = self.db
        key = (self.app, job, revision)
        db.execute("BEGIN IMMEDIATE")
        try:
            previous = db.execute(
                "SELECT result FROM receipts WHERE app=? AND id=? AND revision=?", key
            ).fetchone()
            if previous:
                db.rollback()
                return dict(json.loads(previous[0]), replay=True)
            check = self.inspect(job, now)
            if revision is None or check["revision"] != revision:
                db.rollback()
                return dict(status="blocked", reason="version_mismatch")
            reason = check["reason"]
            if reason != "queue_stalled":
                db.rollback()
                if reason in ("unknown_fault", "missing_or_stale"):
                    return dict(status="escalated", ticket=check)
                return dict(status="no_action", reason=reason)
            db.execute("""UPDATE jobs SET fault=NULL,revision=revision+1
                          WHERE app=? AND id=? AND revision=?""", key)
            worker(db, self.app, job)
            verified = db.execute("""SELECT 1 FROM jobs JOIN deliveries USING(app,id)
                WHERE app=? AND id=? AND revision=?+1 AND state='done'
                AND fault IS NULL AND consent=1 AND matched=1""", key).fetchone()
            if not verified:
                db.rollback()
                return dict(status="escalated", ticket=dict(check, reason="verification_failed"))
            result = dict(status="verified", fix=7, job=job, revision=revision)
            db.execute("INSERT INTO receipts VALUES(?,?,?,?)", (*key, json.dumps(result)))
            db.commit()
            return result
        except Exception:
            db.rollback()
            raise


if __name__ == "__main__":
    store = database()
    seed(store)
    reader = Consultant(store, "shop")
    tech = Technician(store, "shop")
    for item in (1, 2, 3):
        evidence = reader.inspect(item, 110)
        print("Consultant", evidence)
        print("Technician", tech.resolve(item, evidence["revision"], 110))
    print("Retry", tech.resolve(2, 1, 111))
