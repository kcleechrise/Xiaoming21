# -*- coding: utf-8 -*-
"""从 memory.db 抽出原文层，生成独立的 corpus.db（带 trigram FTS）

产出：data/corpus.db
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
      CREATE TABLE classics(id INTEGER PRIMARY KEY, source TEXT, filename TEXT, content TEXT);
      CREATE INDEX idx_classics_source ON classics(source);
      CREATE INDEX idx_classics_file ON classics(filename);
    """)
    t0 = time.time()
    n = 0
    batch = []
    for rid, source, filename, content in src.execute("SELECT id, source, filename, content FROM tcm_classics"):
        batch.append((rid, source, filename, content))
        if len(batch) >= 5000:
            dst.executemany("INSERT INTO classics VALUES(?,?,?,?)", batch)
            pass
            n += len(batch)
            batch = []
            if n % 50000 == 0:
                print(f"  {n:,} 行 / {time.time()-t0:.0f}s", flush=True)
    if batch:
        dst.executemany("INSERT INTO classics VALUES(?,?,?,?)", batch)
        pass
        n += len(batch)
    dst.commit()
    dst.execute("ANALYZE")
    dst.commit()
    dst.close()
    src.close()
    print(f"完成：{n:,} 行，{os.path.getsize(DST)/1024**3:.2f} GB，用时 {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
