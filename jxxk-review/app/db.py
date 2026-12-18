import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "jxxk.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS course (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  semester TEXT,
  teacher TEXT,
  section TEXT,
  resource_count INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS lecture (
  media_id TEXT PRIMARY KEY,
  course_id TEXT NOT NULL,
  title TEXT NOT NULL,
  start_time TEXT,
  duration INTEGER,
  stream_urls TEXT,
  transcript_state TEXT DEFAULT 'missing',
  transcript_chars INTEGER DEFAULT 0,
  has_video INTEGER DEFAULT 1,
  FOREIGN KEY (course_id) REFERENCES course(id)
);

CREATE TABLE IF NOT EXISTS segment (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  media_id TEXT NOT NULL,
  begin_sec INTEGER NOT NULL,
  end_sec INTEGER NOT NULL,
  speaker TEXT,
  text TEXT NOT NULL,
  FOREIGN KEY (media_id) REFERENCES lecture(media_id)
);

CREATE INDEX IF NOT EXISTS idx_segment_media ON segment(media_id, begin_sec);
CREATE INDEX IF NOT EXISTS idx_lecture_course ON lecture(course_id);

CREATE TABLE IF NOT EXISTS progress (
  media_id TEXT PRIMARY KEY,
  position_sec REAL DEFAULT 0,
  updated_at TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY,
  value TEXT
);
"""


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
