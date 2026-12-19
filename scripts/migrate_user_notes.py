#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把图谱库 graph_nodes.user_notes 迁移到 notes.db 的 notes 表（幂等）。

用法：
    python scripts/migrate_user_notes.py            # 预览
    python scripts/migrate_user_notes.py --apply    # 执行
    python scripts/migrate_user_notes.py --kg <kg.db> --notes <notes.db> --apply
"""
import argparse
import json
import os
import sys
import sqlite3
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def now():
    return datetime.now().isoformat(timespec="seconds")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kg", default=os.environ.get("TCM_DB_PATH", os.path.join(ROOT, "data", "kg.db")))
    ap.add_argument("--notes", default=os.environ.get("TCM_NOTES_DB", os.path.join(ROOT, "data", "notes.db")))
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()

    if not os.path.exists(a.kg):
        print("找不到图谱库:", a.kg); return 2
    kg = sqlite3.connect("file:" + a.kg.replace("\\", "/") + "?mode=ro", uri=True)
    rows = kg.execute(
        "SELECT id, entity_id, label, properties, user_notes FROM graph_nodes "
        "WHERE IFNULL(user_notes,'')<>''").fetchall()
    kg.close()
    print(f"图谱库 user_notes 非空：{len(rows)} 个")

    sys.path.insert(0, os.path.join(ROOT, "app"))
    os.environ["TCM_NOTES_DB"] = a.notes
    import notes_api
    notes_api.ensure_notes_db()
    notes_api.NOTES_DB = a.notes
    c = sqlite3.connect(a.notes)
    done = skip = 0
    for nid, eid, label, props, text in rows:
        key = "node-" + str(eid if eid is not None else nid).replace("node-", "")
        p = json.loads(props) if props else {}
        name = str(p.get("name") or "")
        exist = c.execute("SELECT id FROM notes WHERE node_id=? LIMIT 1", (key,)).fetchone()
        if exist:
            skip += 1
            continue
        done += 1
        if a.apply:
            c.execute(
                "INSERT INTO notes(node_id,node_name,node_type,title,body_md,tags,visibility,author,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?)",
                (key, name, str(label or ""), name or "迁移笔记", text, "migrated", 0, "", now(), now()))
    if a.apply:
        c.commit()
    c.close()
    print(f"{'已迁移' if a.apply else '将迁移'}: {done} 条；已存在跳过: {skip} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
