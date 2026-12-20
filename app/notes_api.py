# -*- coding: utf-8 -*-
"""笔记 API（与图谱库分离）

库：TCM_NOTES_DB，默认 data/notes.db
写接口受 LOCAL_WRITE 控制（默认开放；公开发布时设 LOCAL_WRITE=0 只读）。

GET    /api/notes?node_id=&visibility=&limit=
GET    /api/notes/search?q=&limit=
GET    /api/notes/{id}
GET    /api/notes/{id}/versions
POST   /api/notes            {node_id,node_name,node_type,title,body_md,tags,visibility,author}
PUT    /api/notes/{id}       {title?,body_md?,tags?,visibility?}
DELETE /api/notes/{id}       删除（先落版本快照）
"""
import os
import sqlite3
from datetime import datetime

from fastapi import HTTPException, Query
from pydantic import BaseModel

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOTES_DB = os.environ.get("TCM_NOTES_DB", os.path.join(ROOT, "data", "notes.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS notes(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  node_id TEXT, node_name TEXT, node_type TEXT,
  title TEXT NOT NULL, body_md TEXT NOT NULL,
  tags TEXT, visibility INTEGER NOT NULL DEFAULT 0,
  author TEXT DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_notes_node ON notes(node_id);
CREATE INDEX IF NOT EXISTS idx_notes_vis  ON notes(visibility);
CREATE INDEX IF NOT EXISTS idx_notes_time ON notes(updated_at);
CREATE TABLE IF NOT EXISTS note_versions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  note_id INTEGER NOT NULL, title TEXT, body_md TEXT, tags TEXT,
  visibility INTEGER, changed_at TEXT NOT NULL, change_note TEXT);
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


def _write_enabled():
    return os.environ.get("LOCAL_WRITE", "1") not in ("0", "false", "False")


def _db(ro=True):
    if not os.path.exists(NOTES_DB):
        raise HTTPException(503, f"笔记库不存在：{NOTES_DB}")
    if ro:
        return sqlite3.connect("file:" + NOTES_DB.replace("\\", "/") + "?mode=ro", uri=True, timeout=15)
    return sqlite3.connect(NOTES_DB, timeout=15)


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _row(r):
    return dict(zip(("id", "node_id", "node_name", "node_type", "title", "body_md",
                     "tags", "visibility", "author", "created_at", "updated_at"), r))


class NoteIn(BaseModel):
    node_id: str | None = None
    node_name: str | None = None
    node_type: str | None = None
    title: str
    body_md: str
    tags: str | None = ""
    visibility: int = 0
    author: str | None = ""


class NotePatch(BaseModel):
    title: str | None = None
    body_md: str | None = None
    tags: str | None = None
    visibility: int | None = None



# ===== 节点笔记（统一入口：/user_notes 端点与编辑器都写这里） =====

def _node_key(nid):
    s = str(nid)
    return s if s.startswith("node-") else "node-" + s


def ensure_notes_db():
    """笔记库不存在时按 schema 建库（幂等）。"""
    if os.path.exists(NOTES_DB):
        return
    os.makedirs(os.path.dirname(NOTES_DB), exist_ok=True)
    c = sqlite3.connect(NOTES_DB)
    c.executescript(SCHEMA)
    c.commit()
    c.close()


def _latest_node_note(c, key):
    return c.execute(
        "SELECT id,title,body_md,tags,visibility,updated_at FROM notes WHERE node_id=? "
        "ORDER BY updated_at DESC, id DESC LIMIT 1", (key,)).fetchone()


def get_node_note(nid):
    """取某节点最新一条笔记：{'note_id','user_notes','updated_at'}；没有返回 None。"""
    ensure_notes_db()
    c = _db()
    try:
        r = _latest_node_note(c, _node_key(nid))
    finally:
        c.close()
    if not r:
        return None
    return {"note_id": r[0], "user_notes": r[2] or "", "updated_at": r[5] or ""}


def save_node_note(nid, text, node_name="", node_type=""):
    """写某节点的笔记（单条）；text 为空等于删除。返回 {'ok','id','updated_at'}。"""
    if not _write_enabled():
        raise HTTPException(403, "本服务为只读模式（LOCAL_WRITE=0）")
    ensure_notes_db()
    key = _node_key(nid)
    now = _now()
    c = _db(ro=False)
    try:
        row = _latest_node_note(c, key)
        if not (text or "").strip():
            if row:
                c.execute("INSERT INTO note_versions(note_id,title,body_md,tags,visibility,changed_at,change_note) "
                          "VALUES(?,?,?,?,?,?,?)", (row[0], row[1], row[2], row[3], row[4], now, "clear"))
                c.execute("DELETE FROM notes WHERE id=?", (row[0],))
                c.commit()
            return {"ok": True, "id": row[0] if row else None, "updated_at": now, "cleared": True}
        if row:
            c.execute("INSERT INTO note_versions(note_id,title,body_md,tags,visibility,changed_at,change_note) "
                      "VALUES(?,?,?,?,?,?,?)", (row[0], row[1], row[2], row[3], row[4], now, "node-note-update"))
            c.execute(
                "UPDATE notes SET body_md=?, node_name=COALESCE(NULLIF(?,''), node_name), "
                "node_type=COALESCE(NULLIF(?,''), node_type), updated_at=? WHERE id=?",
                (text, node_name or "", node_type or "", now, row[0]))
            nid_ = row[0]
        else:
            title = (node_name or "").strip() or "笔记"
            cur = c.execute(
                "INSERT INTO notes(node_id,node_name,node_type,title,body_md,tags,visibility,author,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (key, node_name or "", node_type or "", title, text, "", 0, "", now, now))
            nid_ = cur.lastrowid
        c.commit()
    finally:
        c.close()
    return {"ok": True, "id": nid_, "updated_at": now}


def delete_node_note(nid):
    """删除某节点的笔记（落版本快照）。返回 (ok, cleared_at)。"""
    if not _write_enabled():
        raise HTTPException(403, "本服务为只读模式（LOCAL_WRITE=0）")
    ensure_notes_db()
    key = _node_key(nid)
    now = _now()
    c = _db(ro=False)
    try:
        row = _latest_node_note(c, key)
        if row:
            c.execute("INSERT INTO note_versions(note_id,title,body_md,tags,visibility,changed_at,change_note) "
                      "VALUES(?,?,?,?,?,?,?)", (row[0], row[1], row[2], row[3], row[4], now, "delete"))
            c.execute("DELETE FROM notes WHERE id=?", (row[0],))
            c.commit()
    finally:
        c.close()
    return True, now


def register_notes_api(app):
    @app.get("/api/notes/meta")
    def notes_meta():
        c = _db()
        try:
            total = c.execute("SELECT count(*) FROM notes").fetchone()[0]
            pub = c.execute("SELECT count(*) FROM notes WHERE visibility=1").fetchone()[0]
        finally:
            c.close()
        return {"ok": True, "db": NOTES_DB, "total": total, "public": pub,
                "write_enabled": _write_enabled()}

    @app.get("/api/notes/search")
    def notes_search(q: str = Query(..., min_length=1, max_length=60),
                     limit: int = Query(50, ge=1, le=200)):
        c = _db()
        try:
            rows = c.execute(
                "SELECT n.id,n.node_id,n.node_name,n.node_type,n.title,n.body_md,n.tags,"
                "n.visibility,n.author,n.created_at,n.updated_at "
                "FROM notes_fts f JOIN notes n ON n.id=f.rowid "
                "WHERE notes_fts MATCH ? LIMIT ?", (q, limit)).fetchall()
            if not rows and len(q) < 3:
                rows = c.execute(
                    "SELECT id,node_id,node_name,node_type,title,body_md,tags,visibility,author,"
                    "created_at,updated_at FROM notes WHERE title LIKE ? OR body_md LIKE ? OR tags LIKE ? LIMIT ?",
                    (f"%{q}%", f"%{q}%", f"%{q}%", limit)).fetchall()
        except sqlite3.OperationalError:
            rows = c.execute(
                "SELECT id,node_id,node_name,node_type,title,body_md,tags,visibility,author,"
                "created_at,updated_at FROM notes WHERE title LIKE ? OR body_md LIKE ? LIMIT ?",
                (f"%{q}%", f"%{q}%", limit)).fetchall()
        finally:
            c.close()
        return {"ok": True, "q": q, "count": len(rows), "notes": [_row(r) for r in rows]}

    @app.get("/api/notes")
    def notes_list(node_id: str | None = None, visibility: int | None = None,
                   limit: int = Query(50, ge=1, le=200)):
        sql = ("SELECT id,node_id,node_name,node_type,title,body_md,tags,visibility,author,"
               "created_at,updated_at FROM notes WHERE 1=1")
        args = []
        if node_id:
            sql += " AND node_id=?"
            args.append(node_id)
        if visibility is not None:
            sql += " AND visibility=?"
            args.append(visibility)
        sql += " ORDER BY updated_at DESC LIMIT ?"
        args.append(limit)
        c = _db()
        try:
            rows = c.execute(sql, args).fetchall()
        finally:
            c.close()
        return {"ok": True, "count": len(rows), "notes": [_row(r) for r in rows]}

    @app.get("/api/notes/{note_id}")
    def notes_get(note_id: int):
        c = _db()
        try:
            r = c.execute("SELECT id,node_id,node_name,node_type,title,body_md,tags,visibility,"
                          "author,created_at,updated_at FROM notes WHERE id=?", (note_id,)).fetchone()
        finally:
            c.close()
        if not r:
            raise HTTPException(404, f"笔记不存在：{note_id}")
        return {"ok": True, "note": _row(r)}

    @app.get("/api/notes/{note_id}/versions")
    def notes_versions(note_id: int):
        c = _db()
        try:
            rows = c.execute("SELECT id,note_id,title,body_md,tags,visibility,changed_at,change_note "
                             "FROM note_versions WHERE note_id=? ORDER BY id DESC", (note_id,)).fetchall()
        finally:
            c.close()
        keys = ("id", "note_id", "title", "body_md", "tags", "visibility", "changed_at", "change_note")
        return {"ok": True, "count": len(rows), "versions": [dict(zip(keys, r)) for r in rows]}

    @app.post("/api/notes")
    def notes_create(n: NoteIn):
        if not _write_enabled():
            raise HTTPException(403, "本服务为只读模式（LOCAL_WRITE=0）")
        if not n.title.strip() or not n.body_md.strip():
            raise HTTPException(400, "title 与 body_md 不能为空")
        c = _db(ro=False)
        try:
            now = _now()
            cur = c.execute(
                "INSERT INTO notes(node_id,node_name,node_type,title,body_md,tags,visibility,"
                "author,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (n.node_id, n.node_name, n.node_type, n.title.strip(), n.body_md, n.tags,
                 int(n.visibility), n.author or "", now, now))
            nid = cur.lastrowid
            c.commit()
        finally:
            c.close()
        return {"ok": True, "id": nid}

    @app.put("/api/notes/{note_id}")
    def notes_update(note_id: int, p: NotePatch):
        if not _write_enabled():
            raise HTTPException(403, "本服务为只读模式（LOCAL_WRITE=0）")
        if p.title is not None and not p.title.strip():
            raise HTTPException(400, "title 不能为空")
        if p.body_md is not None and not p.body_md.strip():
            raise HTTPException(400, "body_md 不能为空")
        c = _db(ro=False)
        try:
            old = c.execute("SELECT title,body_md,tags,visibility FROM notes WHERE id=?",
                            (note_id,)).fetchone()
            if not old:
                raise HTTPException(404, f"笔记不存在：{note_id}")
            fields, args = [], []
            if p.title is not None:
                fields.append("title=?")
                args.append(p.title.strip())
            if p.body_md is not None:
                fields.append("body_md=?")
                args.append(p.body_md)
            if p.tags is not None:
                fields.append("tags=?")
                args.append(p.tags)
            if p.visibility is not None:
                fields.append("visibility=?")
                args.append(p.visibility)
            if not fields:
                return {"ok": True, "id": note_id}
            c.execute("INSERT INTO note_versions(note_id,title,body_md,tags,visibility,changed_at,"
                      "change_note) VALUES(?,?,?,?,?,?,?)", (note_id, old[0], old[1], old[2], old[3],
                                                             _now(), "update"))
            fields.append("updated_at=?")
            args.extend([_now(), note_id])
            c.execute(f"UPDATE notes SET {','.join(fields)} WHERE id=?", args)
            c.commit()
        finally:
            c.close()
        return {"ok": True, "id": note_id}

    @app.delete("/api/notes/{note_id}")
    def notes_delete(note_id: int):
        if not _write_enabled():
            raise HTTPException(403, "本服务为只读模式（LOCAL_WRITE=0）")
        c = _db(ro=False)
        try:
            old = c.execute("SELECT title,body_md,tags,visibility FROM notes WHERE id=?",
                            (note_id,)).fetchone()
            if not old:
                raise HTTPException(404, f"笔记不存在：{note_id}")
            c.execute("INSERT INTO note_versions(note_id,title,body_md,tags,visibility,changed_at,"
                      "change_note) VALUES(?,?,?,?,?,?,?)",
                      (note_id, old[0], old[1], old[2], old[3], _now(), "delete"))
            c.execute("DELETE FROM notes WHERE id=?", (note_id,))
            c.commit()
        finally:
            c.close()
        return {"ok": True, "deleted": note_id}
