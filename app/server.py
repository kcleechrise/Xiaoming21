# -*- coding: utf-8 -*-
"""Xiaoming21 · 中医知识图谱（只读演示服务）

数据：
  data/kg.db            图谱（graph_nodes / graph_edges / classics_chunks）
  data/corpus.db        原文层（classics：id/source/filename/content）
  data/formula_index.db 方剂条目（entries / mentions / books）

接口：
  GET /api/health
  GET /api/stats
  GET /api/query/search?q=&scope=classics|all&limit=100
  GET /api/query/formula-books?name=&limit=40
  GET /api/query/doc?cid=
  GET /api/query/books

只读：所有 SQLite 连接均 mode=ro；本服务没有任何写接口。
"""
import bisect
import json
import os
import re
import sqlite3

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
KG = os.path.join(ROOT, "data", "kg.db")
CORPUS = os.path.join(ROOT, "data", "corpus.db")
IDX = os.path.join(ROOT, "data", "formula_index.db")
STATIC = os.path.join(ROOT, "static")
HANS = os.environ.get("HANS_PATH", os.path.join(ROOT, "scripts", "data", "tcm_hans.json"))

app = FastAPI(title="Xiaoming21 · TCM KG (read-only)")

_meta_cache = {}
_hans = None


def ro(path):
    return sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True, timeout=20)


def hans():
    global _hans
    if _hans is None:
        try:
            d = json.load(open(HANS, encoding="utf-8"))
            _hans = d.get("map", d) if isinstance(d, dict) else {}
        except Exception:
            _hans = {}
    return _hans


def glob_pattern(term):
    table = hans()
    rev = {}
    for t, s in table.items():
        if t != s:
            rev.setdefault(s, set()).add(t)
    out = []
    for ch in term:
        forms = {ch}
        if ch in table:
            forms.add(table[ch])
        forms.update(rev.get(ch, ()))
        out.append(ch if len(forms) == 1 else "[" + "".join(sorted(forms)) + "]")
    return "*" + "".join(out) + "*"


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "xiaoming21", "version": "0.1.0"}


@app.get("/api/stats")
def stats():
    c = ro(KG)
    try:
        labels = dict(c.execute("SELECT label, count(*) FROM graph_nodes GROUP BY label"))
        edges = dict(c.execute("SELECT relation, count(*) FROM graph_edges GROUP BY relation"))
        nodes = c.execute("SELECT count(*) FROM graph_nodes").fetchone()[0]
        total_edges = c.execute("SELECT count(*) FROM graph_edges").fetchone()[0]
    finally:
        c.close()
    d = ro(CORPUS)
    try:
        corpus = d.execute("SELECT count(*) FROM classics").fetchone()[0]
        books = d.execute("SELECT count(DISTINCT filename) FROM classics").fetchone()[0]
    finally:
        d.close()
    return {"nodes": nodes, "edges": total_edges, "labels": labels, "relations": edges,
            "corpus_chunks": corpus, "corpus_books": books}


@app.get("/api/query/search")
def search(q: str = Query(..., min_length=1, max_length=40),
           limit: int = Query(100, ge=1, le=300)):
    term = q.strip()
    pat = glob_pattern(term) if not any(ch in term for ch in "*?[]") else None
    d = ro(CORPUS)
    try:
        if pat:
            rows = d.execute("SELECT id, source, filename, content FROM classics "
                             "WHERE content GLOB ? LIMIT ?", (pat, limit)).fetchall()
            mode = "glob"
        else:
            rows = d.execute("SELECT id, source, filename, content FROM classics "
                             "WHERE content LIKE ? LIMIT ?", (f"%{term}%", limit)).fetchall()
            mode = "like"
    finally:
        d.close()
    groups = {}
    for rid, source, filename, content in rows:
        key = filename or source or "（无出处）"
        g = groups.setdefault(key, {"filename": filename, "source": source, "count": 0, "hits": []})
        g["book"] = "（未标注出处）" if not filename else re.sub(r"\.(txt|pdf|docx?)$", "", filename, flags=re.I)
        g["store"] = "classics"
        g.setdefault("dynasty", "")
        g.setdefault("author", "")
        g["count"] += 1
        if len(g["hits"]) < 20:
            i = (content or "").find(term)
            a = max(0, i - 90) if i >= 0 else 0
            g["hits"].append({"cid": rid, "snippet": (content or "")[a:a + 260], "hit": term})
    groups = sorted(groups.values(), key=lambda x: (0 if x.get("filename") else 1, -x["count"]))
    return {"ok": True, "q": term, "terms": [term], "mode": mode,
            "totals": {"classics": len(rows), "nihaixia": 0, "other": 0,
                       "returned": len(rows), "truncated": len(rows) >= limit},
            "groups": groups, "formulas": [], "variants": [], "suggestions": []}


@app.get("/api/query/formula-books")
def formula_books(name: str = Query(..., min_length=1, max_length=40),
                  limit: int = Query(40, ge=1, le=200)):
    term = name.strip()
    norm = "".join(hans().get(ch, ch) for ch in term)
    d = ro(IDX)
    d.row_factory = sqlite3.Row
    try:
        ents = d.execute("SELECT book, formula, entry_type, indications, composition, "
                         "composition_json, usage, confidence FROM entries WHERE formula_norm=? "
                         "ORDER BY book, confidence DESC", (norm,)).fetchall()
        ments = d.execute("SELECT book, sentence FROM mentions WHERE formula_norm=? LIMIT 400",
                          (norm,)).fetchall()
        books_meta = {r["book"]: dict(r) for r in d.execute("SELECT * FROM books")}
    finally:
        d.close()

    k = ro(KG)
    k.row_factory = sqlite3.Row
    try:
        row = k.execute("SELECT id, entity_id, properties FROM graph_nodes WHERE label='FORMULA' "
                        "AND json_extract(properties,'$.name')=? LIMIT 1", (term,)).fetchone()
        graph = None
        graph_herbs = []
        if row:
            p = json.loads(row["properties"] or "{}")
            graph_herbs = [r[0] for r in k.execute(
                "SELECT json_extract(n.properties,'$.name') FROM graph_edges e JOIN graph_nodes n "
                "ON n.id=e.to_node WHERE e.from_node=? AND e.relation IN ('CONTAINS','USED_HERB')",
                (row["id"],))]
            graph = {"eid": str(row["entity_id"]).replace("node-", ""),
                     "name": p.get("name", ""), "source": p.get("source", ""),
                     "source_book": p.get("source", ""), "origin": "古籍",
                     "indications": (p.get("indications") or "")[:600],
                     "usage": (p.get("usage") or "")[:400],
                     "effects": p.get("effects", ""),
                     "cautions": (p.get("cautions") or "")[:300],
                     "nihai_excerpt": "",
                     "deep_link": "#",
                     "herbs": [{"herb": h, "dose": ""} for h in graph_herbs]}
    finally:
        k.close()

    by_book = {}
    n_suspect = 0
    for r in ents:
        b = by_book.setdefault(r["book"], {"entries": [], "mentions": []})
        try:
            comp = json.loads(r["composition_json"] or "[]")
        except Exception:
            comp = []
        suspect = bool(comp) and bool(graph_herbs) and not any(
            any(c["herb"] == g or (len(g) >= 2 and g in c["herb"]) for g in graph_herbs) for c in comp)
        if suspect:
            n_suspect += 1
        b["entries"].append({"type": r["entry_type"], "indications": r["indications"],
                             "composition": r["composition"], "composition_list": comp,
                             "usage": r["usage"], "confidence": r["confidence"], "suspect": suspect})
    for r in ments:
        by_book.setdefault(r["book"], {"entries": [], "mentions": []})["mentions"].append(r["sentence"])

    out = []
    for book, v in by_book.items():
        meta = books_meta.get(book, {})
        v["entries"].sort(key=lambda e: (e["suspect"], {"entry": 0, "note": 1, "xref": 2}.get(e["type"], 3)))
        out.append({"book": book, "dynasty": meta.get("dynasty", ""),
                    "author": meta.get("author", ""), "src": meta.get("src", ""),
                    "entries": v["entries"][:6], "mentions": v["mentions"][:8],
                    "mention_total": len(v["mentions"])})
    out.sort(key=lambda x: (-len(x["entries"]), -x["mention_total"]))
    return {"ok": True, "name": term, "graph": graph, "books": out[:limit],
            "book_total": len(out),
            "stats": {"books": len(out), "entries": len(ents), "mentions": len(ments),
                      "suspect": n_suspect}}


@app.get("/api/query/doc")
def doc(cid: int = Query(..., ge=1)):
    d = ro(CORPUS)
    try:
        r = d.execute("SELECT id, source, filename, content FROM classics WHERE id=?", (cid,)).fetchone()
    finally:
        d.close()
    if not r:
        return JSONResponse({"ok": False, "error": f"未找到 cid={cid}"}, status_code=404)
    return {"ok": True, "cid": r[0], "source": r[1], "filename": r[2], "content": r[3]}


@app.get("/api/query/books")
def books(limit: int = Query(300, ge=1, le=1000)):
    d = ro(CORPUS)
    try:
        rows = d.execute("SELECT filename fn, IFNULL(source,'') src, count(*) n FROM classics "
                         "WHERE IFNULL(filename,'')<>'' GROUP BY fn ORDER BY n DESC LIMIT ?", (limit,)).fetchall()
    finally:
        d.close()
    return {"ok": True, "books": [{"filename": r[0], "source": r[1], "chunks": r[2]} for r in rows]}


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(os.path.join(STATIC, "query.html"))


@app.get("/query.html")
def query_page():
    return FileResponse(os.path.join(STATIC, "query.html"))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "18902")))
