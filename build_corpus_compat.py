# -*- coding: utf-8 -*-
"""重建 corpus.db 为 tcm_server / classics_api 兼容结构

表：tcm_classics(id, source, filename, content) + tcm_classics_fts(trigram, external content)
"""
import os
import sqlite3
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.environ.get("TCM_SRC", os.path.join(ROOT, "data", "memory.db"))
DST = os.environ.get("TCM_DST", os.path.join(ROOT, "data", "corpus.db"))


def main():
    if os.path.exists(DST):
        os.remove(DST)
    src = sqlite3.connect(f"file:{SRC}?mode=ro", uri=True)
    dst = sqlite3.connect(DST)
    dst.executescript("""
      PRAGMA journal_mode=WAL;
      CREATE TABLE tcm_classics(id INTEGER PRIMARY KEY, source TEXT, filename TEXT, content TEXT);
      CREATE VIRTUAL TABLE tcm_classics_fts USING fts5(
          content, tokenize='trigram', content='tcm_classics', content_rowid='id');
      CREATE INDEX idx_tc_source ON tcm_classics(source);
      CREATE INDEX idx_tc_file ON tcm_classics(filename);
    """)
    t0 = time.time()
    n = 0
    batch = []
    for rid, source, filename, content in src.execute(
            "SELECT id, source, filename, content FROM tcm_classics ORDER BY id"):
        batch.append((rid, source, filename, content))
        if len(batch) >= 5000:
            dst.executemany("INSERT INTO tcm_classics VALUES(?,?,?,?)", batch)
            dst.executemany("INSERT INTO tcm_classics_fts(rowid, content) VALUES(?,?)",
                            [(b[0], b[3]) for b in batch])
            n += len(batch)
            batch = []
            if n % 50000 == 0:
                print(f"  {n:,} 行 / {time.time()-t0:.0f}s", flush=True)
    if batch:
        dst.executemany("INSERT INTO tcm_classics VALUES(?,?,?,?)", batch)
        dst.executemany("INSERT INTO tcm_classics_fts(rowid, content) VALUES(?,?)",
                        [(b[0], b[3]) for b in batch])
        n += len(batch)
    dst.commit()
    dst.execute("ANALYZE")
    dst.commit()
    dst.close()
    src.close()
    print(f"完成：{n:,} 行 / {os.path.getsize(DST)/1024**3:.2f} GB / {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
