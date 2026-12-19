"""本地 SQLite 存储。一个连接 + 一把锁，足够单店演示使用。"""
import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS partners(id TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS schedules(week TEXT PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  partner TEXT NOT NULL,
  start TEXT NOT NULL,
  end TEXT,
  breaks TEXT NOT NULL DEFAULT '[]',
  status TEXT NOT NULL DEFAULT 'open',
  note TEXT NOT NULL DEFAULT '',
  demo INTEGER NOT NULL DEFAULT 0,
  seeded INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS sessions_partner ON sessions(partner, start);
CREATE TABLE IF NOT EXISTS training(
  partner TEXT NOT NULL,
  course TEXT NOT NULL,
  started TEXT,
  completed TEXT,
  paid INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY(partner, course)
);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL,
  partner TEXT,
  kind TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT ''
);
"""


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)

    def close(self):
        with self.lock:
            self.db.close()

    @contextmanager
    def tx(self):
        with self.lock:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                yield self.db
            except BaseException:
                self.db.execute("ROLLBACK")
                raise
            else:
                self.db.execute("COMMIT")

    def q(self, sql, args=()):
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    # ---- kv ----
    def kv_get(self, key, default=None):
        rows = self.q("SELECT v FROM kv WHERE k=?", (key,))
        return json.loads(rows[0]["v"]) if rows else default

    def kv_set(self, key, value):
        with self.lock:
            self.db.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
                            (key, json.dumps(value, ensure_ascii=False)))

    # ---- 伙伴 ----
    def partners(self):
        return [json.loads(r["data"]) for r in self.q("SELECT data FROM partners ORDER BY id")]

    def partner(self, pid):
        rows = self.q("SELECT data FROM partners WHERE id=?", (pid,))
        return json.loads(rows[0]["data"]) if rows else None

    def save_partner(self, p):
        with self.lock:
            self.db.execute("INSERT INTO partners(id,data) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
                            (p["id"], json.dumps(p, ensure_ascii=False)))

    # ---- 培训 ----
    def training(self, pid=None):
        if pid:
            return self.q("SELECT * FROM training WHERE partner=? ORDER BY course", (pid,))
        return self.q("SELECT * FROM training ORDER BY partner, course")

    def start_course(self, pid, cid, at):
        with self.lock:
            self.db.execute("INSERT INTO training(partner,course,started) VALUES(?,?,?) "
                            "ON CONFLICT(partner,course) DO UPDATE SET started=COALESCE(training.started, excluded.started)",
                            (pid, cid, at))

    def complete_course(self, pid, cid, at, paid=True):
        with self.lock:
            self.db.execute("INSERT INTO training(partner,course,started,completed,paid) VALUES(?,?,?,?,?) "
                            "ON CONFLICT(partner,course) DO UPDATE SET completed=excluded.completed, paid=excluded.paid, "
                            "started=COALESCE(training.started, excluded.started)",
                            (pid, cid, at, at, 1 if paid else 0))

    # ---- 计时 ----
    @staticmethod
    def _sess(row):
        row["breaks"] = json.loads(row["breaks"] or "[]")
        return row

    def sessions(self, pid=None):
        if pid:
            rows = self.q("SELECT * FROM sessions WHERE partner=? ORDER BY start", (pid,))
        else:
            rows = self.q("SELECT * FROM sessions ORDER BY start")
        return [self._sess(r) for r in rows]

    def session(self, sid):
        rows = self.q("SELECT * FROM sessions WHERE id=?", (sid,))
        return self._sess(rows[0]) if rows else None

    def open_sessions(self, pid):
        return [self._sess(r) for r in self.q("SELECT * FROM sessions WHERE partner=? AND end IS NULL ORDER BY start", (pid,))]

    def add_session(self, pid, start, end=None, breaks=(), status="open", note="", demo=False, seeded=False):
        with self.lock:
            cur = self.db.execute(
                "INSERT INTO sessions(partner,start,end,breaks,status,note,demo,seeded) VALUES(?,?,?,?,?,?,?,?)",
                (pid, start, end, json.dumps(list(breaks)), status, note, int(demo), int(seeded)))
            return cur.lastrowid

    def update_session(self, sid, **fields):
        if "breaks" in fields:
            fields["breaks"] = json.dumps(fields["breaks"])
        cols = ", ".join(f"{k}=?" for k in fields)
        with self.lock:
            self.db.execute(f"UPDATE sessions SET {cols} WHERE id=?", (*fields.values(), sid))

    # ---- 排班 ----
    def schedule(self, week):
        rows = self.q("SELECT data FROM schedules WHERE week=?", (week,))
        return json.loads(rows[0]["data"]) if rows else None

    def save_schedule(self, week, data):
        with self.lock:
            self.db.execute("INSERT INTO schedules(week,data) VALUES(?,?) ON CONFLICT(week) DO UPDATE SET data=excluded.data",
                            (week, json.dumps(data, ensure_ascii=False)))

    # ---- 操作记录 ----
    def log(self, at, kind, partner=None, detail=""):
        with self.lock:
            self.db.execute("INSERT INTO events(at,partner,kind,detail) VALUES(?,?,?,?)", (at, partner, kind, detail))

    def events(self, limit=50):
        return self.q("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))

    def wipe(self):
        with self.tx() as db:
            for table in ("kv", "partners", "schedules", "sessions", "training", "events"):
                db.execute(f"DELETE FROM {table}")
