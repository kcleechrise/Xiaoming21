# -*- coding: utf-8 -*-
"""构建共享 notes 库（笔记与图谱分离）

库位置：默认 data/notes.db（可用 TCM_NOTES_DB 覆盖）
"""
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB = os.environ.get("TCM_NOTES_DB", os.path.join(ROOT, "data", "notes.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS notes(
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  node_id     TEXT,
  node_name   TEXT,
  node_type   TEXT,
  title       TEXT NOT NULL,
  body_md     TEXT NOT NULL,
  tags        TEXT,
  visibility  INTEGER NOT NULL DEFAULT 0,
  author      TEXT DEFAULT '',
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notes_node ON notes(node_id);
CREATE INDEX IF NOT EXISTS idx_notes_vis  ON notes(visibility);
CREATE INDEX IF NOT EXISTS idx_notes_time ON notes(updated_at);

CREATE TABLE IF NOT EXISTS note_versions(
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  note_id     INTEGER NOT NULL,
  title       TEXT,
  body_md     TEXT,
  tags        TEXT,
  visibility  INTEGER,
  changed_at  TEXT NOT NULL,
  change_note TEXT
);
CREATE INDEX IF NOT EXISTS idx_ver_note ON note_versions(note_id);

CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
  title, body_md, tags, content='notes', content_rowid='id', tokenize='trigram');

CREATE TRIGGER IF NOT EXISTS notes_ai AFTER INSERT ON notes BEGIN
  INSERT INTO notes_fts(rowid, title, body_md, tags) VALUES (new.id, new.title, new.body_md, new.tags);
END;
CREATE TRIGGER IF NOT EXISTS notes_ad AFTER DELETE ON notes BEGIN
  INSERT INTO notes_fts(notes_fts, rowid, title, body_md, tags) VALUES ('delete', old.id, old.title, old.body_md, old.tags);
END;
CREATE TRIGGER IF NOT EXISTS notes_au AFTER UPDATE ON notes BEGIN
  INSERT INTO notes_fts(notes_fts, rowid, title, body_md, tags) VALUES ('delete', old.id, old.title, old.body_md, old.tags);
  INSERT INTO notes_fts(rowid, title, body_md, tags) VALUES (new.id, new.title, new.body_md, new.tags);
END;
"""


def main():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    c = sqlite3.connect(DB)
    c.executescript(SCHEMA)
    c.commit()
    n = c.execute("SELECT count(*) FROM notes").fetchone()[0]
    print(f"notes 库就绪：{DB}")
    print(f"  表：notes / note_versions / notes_fts（trigram）")
    print(f"  现有笔记：{n} 条")
    c.close()


if __name__ == "__main__":
    sys.exit(main())
