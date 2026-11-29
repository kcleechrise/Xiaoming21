# -*- coding: utf-8 -*-
"""生成示例数据集（仓库可直接 clone 运行）

产物（data/ 下三个小库）：
  data/kg.db             图谱节点+边（不含 classics_chunks 大文本）
  data/corpus.db         原文层（仅公版古籍 3 部）
  data/formula_index.db  条目层（仅这 3 部书的条目）

用法：
  python build_sample_data.py            # 生成到 data/
  python build_sample_data.py --out data_sample
"""
import argparse
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC_KG = os.path.join(ROOT, "data", "kg.db")
SRC_CORPUS = os.path.join(ROOT, "data", "corpus.db")
SRC_IDX = os.path.join(ROOT, "data", "formula_index.db")

KG_SCHEMA = """
CREATE TABLE graph_nodes(id TEXT PRIMARY KEY, entity_id TEXT, label TEXT, properties TEXT,
  source_layer TEXT, created_at TEXT, updated_at TEXT, user_notes TEXT);
CREATE TABLE graph_edges(id TEXT PRIMARY KEY, from_node TEXT, to_node TEXT, relation TEXT,
  properties TEXT, confidence REAL, created_at TEXT);
CREATE TABLE classics_chunks(id INTEGER PRIMARY KEY, source TEXT, filename TEXT, layer TEXT,
  content TEXT, evidence_count INTEGER, created_at TEXT);
CREATE INDEX idx_nodes_label ON graph_nodes(label);
CREATE INDEX idx_edges_from ON graph_edges(from_node);
CREATE INDEX idx_edges_to ON graph_edges(to_node);
"""

CORPUS_SCHEMA = """
CREATE TABLE tcm_classics(id INTEGER PRIMARY KEY, source TEXT, filename TEXT, content TEXT);
CREATE VIRTUAL TABLE tcm_classics_fts USING fts5(
  content, tokenize='trigram', content='tcm_classics', content_rowid='id');
CREATE INDEX idx_tc_source ON tcm_classics(source);
CREATE INDEX idx_tc_file ON tcm_classics(filename);
"""

IDX_SCHEMA = """
CREATE TABLE books(book TEXT PRIMARY KEY, dynasty TEXT, author TEXT, chars INTEGER,
  entries INTEGER, mentions INTEGER, mode TEXT, src TEXT);
CREATE TABLE entries(book TEXT, formula TEXT, formula_norm TEXT, entry_type TEXT,
  indications TEXT, composition TEXT, composition_json TEXT, usage TEXT, raw TEXT,
  char_start INTEGER, confidence REAL);
CREATE TABLE mentions(book TEXT, formula_norm TEXT, sentence TEXT, char_start INTEGER);
CREATE INDEX idx_entries_norm ON entries(formula_norm);
CREATE INDEX idx_entries_book ON entries(book);
CREATE INDEX idx_mentions_norm ON mentions(formula_norm);
"""


def build_corpus(dst):
    if os.path.exists(dst):
        os.remove(dst)
    src = sqlite3.connect(f"file:{SRC_CORPUS}?mode=ro", uri=True)
    out = sqlite3.connect(dst)
    out.executescript(CORPUS_SCHEMA)
    rows = src.execute("SELECT id, source, filename, content FROM tcm_classics WHERE source='医藏'").fetchall()
    out.executemany("INSERT INTO tcm_classics VALUES(?,?,?,?)", rows)
    out.executemany("INSERT INTO tcm_classics_fts(rowid, content) VALUES(?,?)", [(r[0], r[3]) for r in rows])
    out.commit()
    src.close()
    out.close()
    print(f"corpus: {len(rows)} 块 / {os.path.getsize(dst)/1024:.0f} KB")


def build_kg(dst):
    if os.path.exists(dst):
        os.remove(dst)
    src = sqlite3.connect(f"file:{SRC_KG}?mode=ro", uri=True)
    out = sqlite3.connect(dst)
    out.executescript(KG_SCHEMA)
    nodes = src.execute("SELECT id, entity_id, label, properties, source_layer, created_at, updated_at,"
                        " IFNULL(user_notes,'') FROM graph_nodes").fetchall()
    out.executemany("INSERT INTO graph_nodes VALUES(?,?,?,?,?,?,?,?)", nodes)
    chunks = src.execute("SELECT id, source, filename, IFNULL(layer,''), content, "
                         "IFNULL(evidence_count,0), created_at FROM classics_chunks "
                         "WHERE source='医藏'").fetchall()
    out.executemany("INSERT INTO classics_chunks VALUES(?,?,?,?,?,?,?)", chunks)
    edges = src.execute("SELECT id, from_node, to_node, relation, properties, confidence, created_at "
                        "FROM graph_edges").fetchall()
    out.executemany("INSERT INTO graph_edges VALUES(?,?,?,?,?,?,?)", edges)
    out.commit()
    src.close()
    out.close()
    print(f"kg: {len(nodes)} 节点 / {len(edges)} 边 / chunks {len(chunks)} / "
          f"{os.path.getsize(dst)/1024/1024:.1f} MB")


def build_idx(dst):
    if os.path.exists(dst):
        os.remove(dst)
    src = sqlite3.connect(f"file:{SRC_IDX}?mode=ro", uri=True)
    out = sqlite3.connect(dst)
    out.executescript(IDX_SCHEMA)
    books = [r[0] for r in src.execute("SELECT DISTINCT book FROM entries") if r[0]]
    corpus = sqlite3.connect(f"file:{os.path.join(os.path.dirname(dst), 'corpus.db')}?mode=ro", uri=True)
    have = {r[0][:-4] for r in corpus.execute("SELECT DISTINCT filename FROM tcm_classics WHERE filename IS NOT NULL")}
    keep = [b for b in books if b in have] or books
    cols = "book, dynasty, author, chars, entries, mentions, mode, src"
    for b in keep:
        r = src.execute(f"SELECT {cols} FROM books WHERE book=?", (b,)).fetchone()
        if r:
            out.execute(f"INSERT OR REPLACE INTO books({cols}) VALUES(?,?,?,?,?,?,?,?)", r)
    q = ",".join("?" * len(keep))
    e = src.execute(f"SELECT book, formula, formula_norm, entry_type, indications, composition, "
                    f"composition_json, usage, raw, char_start, confidence FROM entries "
                    f"WHERE book IN ({q})", keep).fetchall()
    out.executemany("INSERT INTO entries VALUES(?,?,?,?,?,?,?,?,?,?,?)", e)
    try:
        m = src.execute(f"SELECT book, formula_norm, sentence, char_start FROM mentions "
                        f"WHERE book IN ({q})", keep).fetchall()
    except sqlite3.OperationalError:
        m = []
    out.executemany("INSERT INTO mentions VALUES(?,?,?,?)", m)
    out.commit()
    src.close(); corpus.close(); out.close()
    print(f"formula_index: {len(keep)} 部书 / {len(e)} 条目 / {len(m)} 论述 / {os.path.getsize(dst)/1024/1024:.2f} MB")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    build_corpus(os.path.join(a.out, "corpus.db"))
    build_idx(os.path.join(a.out, "formula_index.db"))
    build_kg(os.path.join(a.out, "kg.db"))


if __name__ == "__main__":
    sys.exit(main())
