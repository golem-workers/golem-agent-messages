"""Single-host durable inbox. Never retry a potentially dispatched turn."""
import contextlib
import fcntl
import json
import sqlite3
import threading
import time
import uuid


class Conflict(ValueError):
    pass


class Store:
    def __init__(self, path):
        self.path = str(path)
        self.wake = threading.Event()
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY, source TEXT NOT NULL, text TEXT NOT NULL,
                    policy TEXT NOT NULL, version INTEGER NOT NULL, idem TEXT,
                    created REAL NOT NULL, updated REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'queued', result TEXT,
                    UNIQUE(source,idem));
                CREATE INDEX IF NOT EXISTS msg_fifo ON messages(status,created);
            """)

    @contextlib.contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def enqueue(self, source, text, policy='', version=0, idem=None):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            if idem is not None:
                old = db.execute("SELECT id,text FROM messages WHERE source=? AND idem=?",
                                 (source, idem)).fetchone()
                if old:
                    if old['text'] != text:
                        raise Conflict("idempotency conflict")
                    return old['id']
            mid, now = uuid.uuid4().hex, time.time()
            db.execute("""INSERT INTO messages
                (id,source,text,policy,version,idem,created,updated)
                VALUES (?,?,?,?,?,?,?,?)""", (mid, source, text, policy, version, idem, now, now))
        self.wake.set()
        return mid

    def get(self, mid):
        with self.db() as db:
            return db.execute("SELECT * FROM messages WHERE id=?", (mid,)).fetchone()

    def claim(self):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            return db.execute("""UPDATE messages SET status='running',updated=? WHERE id=(
                SELECT id FROM messages WHERE status='queued' ORDER BY created,rowid LIMIT 1
            ) RETURNING *""", (time.time(),)).fetchone()

    def finish(self, mid, status, result):
        assert status in ('delivered','answered','review','rejected','error','unknown')
        with self.db() as db:
            db.execute("UPDATE messages SET status=?,result=?,updated=? WHERE id=? AND status='running'",
                       (status, json.dumps(result, ensure_ascii=False), time.time(), mid))

    def run(self, handler, stop, ready=None):
        with open(self.path+'.lock', 'a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.db() as db:
                db.execute("""UPDATE messages SET status='unknown',updated=?,
                    result='"Interrupted; verify session before resubmitting."' WHERE status='running'""",
                           (time.time(),))
            if ready:
                ready.set()
            while not stop.is_set():
                self.wake.clear()
                row = self.claim()
                if row is None:
                    self.wake.wait(1)
                    continue
                try:
                    status, result = handler(dict(row))
                except Exception:
                    status, result = 'unknown', 'Handler interrupted; verify before resubmitting.'
                self.finish(row['id'], status, result)
