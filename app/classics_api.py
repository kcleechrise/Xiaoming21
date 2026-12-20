# -*- coding: utf-8 -*-
"""数据查询 API（只读旁挂层）

为 18901 前端「数据查询」栏目提供检索：
  · 古籍原文（memory.db tcm_classics，source='医藏'）
  · 其他史料（memory.db 非医藏、非 chroma 镜像）
  · 倪师语料（tcm-kg.db classics_chunks）
  · 图谱方剂卡（tcm-kg.db graph_nodes FORMULA + CONTAINS 边，含 dose_raw）

设计约束（与 plan 对齐）：
  1. 全程只读：sqlite3 URI mode=ro，不 INSERT/UPDATE/DELETE，不新建表。
  2. 不改现有图谱数据，不动 SPA bundle。
  3. 检索分流：GLOB 简繁字符类（小集合/2 字）→ FTS trigram（≥3 字大集合）→ LIKE（倪师 chunk）。
  4. 无出处（filename 为空）默认排除：108,297 行此类数据不可引用。
"""
import os
import re
import json
import sqlite3
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
KG_DB = os.environ.get("TCM_KG_DB", os.path.join(ROOT, "data", "kg.db"))
MEM_DB = os.environ.get("TCM_MEM_DB", os.path.join(ROOT, "data", "corpus.db"))
BOOK_META_PATH = os.path.join(HERE, "data", "book_meta.json")
_GLOB_FORMS = os.path.join(ROOT, "scripts", "data", "tcm_glob_forms.json")
HANS_PATH = os.environ.get("TCM_HANS") or (
    _GLOB_FORMS if os.path.exists(_GLOB_FORMS)
    else os.path.join(ROOT, "scripts", "data", "tcm_hans.json"))

PUNCT_SPLIT = re.compile(r"[，,、；;。\s]+")
GLOB_META = set("*?[]")
MAX_TERMS = 5
SNIPPET_WIDTH = 90

_hans = None
_rev = None
_s2t = {}
_t2s = {}
_multi = {}
_book_meta = None
_cache = {}
CACHE_TTL = 60


# ── 简繁字符类（复用 tcm_classics_query v1.11 的 T→S 表思路）──────────
def _hans_table():
    global _hans, _rev, _s2t, _t2s, _multi
    if _hans is not None:
        return _hans
    _hans, _rev = {}, {}
    _s2t, _t2s, _multi = {}, {}, {}
    try:
        with open(HANS_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception:
        data = {}
    if isinstance(data, dict) and ("s2t" in data or "hans" in data or "multi" in data):
        # scripts/data/tcm_glob_forms.json：s2t 简→繁、hans 繁→简、multi 多义字
        _s2t = dict(data.get("s2t") or {})
        _multi = {k: tuple(v) for k, v in (data.get("multi") or {}).items()}
        for s, t in _s2t.items():
            _t2s.setdefault(t, s)
        table = dict(_t2s)
        table.update(data.get("hans") or {})
        _hans = {t: s for t, s in table.items() if isinstance(s, str)}
    else:
        # 兼容旧格式：{"map": {繁:简}} 或直接的 {繁:简}
        table = data.get("map", data) if isinstance(data, dict) else {}
        _hans = {t: s for t, s in table.items() if isinstance(s, str)}
    for t, s in _hans.items():
        if t != s:
            _rev.setdefault(s, set()).add(t)
    return _hans


def _char_forms(ch):
    _hans_table()
    forms = {ch}
    if ch in _s2t:
        forms.add(_s2t[ch])
    if ch in _t2s:
        forms.add(_t2s[ch])
    forms.update(_multi.get(ch, ()))
    h = _hans.get(ch, ch)
    forms.add(h)
    forms.update(_rev.get(ch, ()))
    forms.update(_rev.get(h, ()))
    return tuple(sorted(forms))


def glob_pattern(term):
    """`桂枝汤` → `*桂枝[汤湯]*`；含 GLOB 元字符时返回 None（调用方回退）。"""
    if not term or any(c in GLOB_META for c in term):
        return None
    out = []
    for ch in term:
        forms = _char_forms(ch)
        out.append(ch if len(forms) == 1 else "[" + "".join(forms) + "]")
    return "*" + "".join(out) + "*"


def variants(term):
    _hans_table()
    out = [term]
    for table in (_s2t, _hans):
        if table:
            s = "".join(table.get(ch, ch) for ch in term)
            if s not in out:
                out.append(s)
    for ch, forms in _multi.items():
        if ch in term:
            for f in forms:
                v = term.replace(ch, f)
                if v not in out:
                    out.append(v)
    return out


def split_terms(q):
    parts = [p.strip() for p in PUNCT_SPLIT.split(q or "") if p.strip()]
    return parts[:MAX_TERMS] if parts else []


# ── 连接与元数据 ──────────────────────────────────────────────
def _ro(path):
    if not os.path.exists(path):
        raise RuntimeError(f"DB 不存在：{path}")
    conn = sqlite3.connect("file:" + path.replace("\\", "/") + "?mode=ro", uri=True, timeout=20)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=3000")
    return conn


def book_meta():
    global _book_meta
    if _book_meta is None:
        try:
            with open(BOOK_META_PATH, encoding="utf-8") as fh:
                _book_meta = json.load(fh)
        except Exception:
            _book_meta = {}
    return _book_meta


def _book_of(filename):
    if not filename:
        return ""
    return re.sub(r"\.(txt|pdf|doc|docx)$", "", os.path.basename(filename), flags=re.I)


def _meta_for(filename):
    key = _book_of(filename)
    m = book_meta().get(key) or book_meta().get(key.replace(" ", "")) or {}
    return {"author": m.get("author", ""), "dynasty": m.get("dynasty", ""), "year": m.get("year", "")}


# ── 片段与命中 ────────────────────────────────────────────────
def _find(content, terms):
    """返回 (首次命中偏移, 命中的词)；做简繁兜底。"""
    for t in terms:
        i = content.find(t)
        if i >= 0:
            return i, t
    for t in terms:
        if not t:
            continue
        parts = []
        for ch in t:
            forms = _char_forms(ch)
            parts.append("[" + re.escape("".join(forms)) + "]" if len(forms) > 1 else re.escape(ch))
        m = re.search("".join(parts), content)
        if m:
            return m.start(), m.group(0)
    return -1, terms[0] if terms else ""


def _snippet(content, terms, width=SNIPPET_WIDTH):
    i, hit = _find(content, terms)
    if i < 0:
        return content[: width * 2], "", -1
    a = max(0, i - width)
    b = min(len(content), i + len(hit) + width)
    return content[a:b], hit, i - a


def _rows_to_groups(rows, store, terms, per_book=20, with_meta=True):
    """把行按书聚合成 groups；每书最多 per_book 段。"""
    groups = {}
    for r in rows:
        fn = r["filename"] or ""
        key = fn or "（无出处）"
        g = groups.get(key)
        if g is None:
            g = groups[key] = {
                "store": store,
                "book": _book_of(fn) or "（无出处）",
                "filename": fn,
                "source": r["source"] or "",
                "layer": r["layer"] if "layer" in r.keys() else "",
                "count": 0,
                "hits": [],
            }
            if with_meta:
                g.update(_meta_for(fn))
        g["count"] += 1
        if len(g["hits"]) >= per_book:
            continue
        snip, hit, off = _snippet(r["content"] or "", terms)
        g["hits"].append({"cid": r["id"], "snippet": snip, "hit": hit, "offset": off})
    order = sorted(groups.values(), key=lambda x: (-x["count"], x["book"]))
    return order


# ── 检索：memory.db ──────────────────────────────────────────
def _like(term):
    return "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _mem_filter(scope, include_unattributed):
    if scope == "classics":
        cond = ["c.source='医藏'"]
    else:
        cond = ["IFNULL(c.source,'') NOT IN ('医藏','chroma_tcm_db')"]
    if not include_unattributed:
        cond.append("IFNULL(c.filename,'')<>''")
    return " AND ".join(cond)


def _search_memory(terms, scope, limit, include_unattributed):
    conn = _ro(MEM_DB)
    try:
        where = _mem_filter(scope, include_unattributed)
        # 1) GLOB 简繁字符类（小集合 / 2 字 / 跨标点准确）
        pats = [glob_pattern(t) for t in terms]
        if all(pats):
            sql = ("SELECT c.id, c.source, c.filename, c.content FROM tcm_classics c "
                   "WHERE " + where + " AND " + " AND ".join(["c.content GLOB ?"] * len(pats))
                   + " LIMIT ?")
            rows = conn.execute(sql, pats + [limit]).fetchall()
            if rows:
                return rows, "glob"
        # 2) FTS trigram（≥3 字）
        if len(terms) == 1 and len(terms[0]) >= 3:
            phrase = '"' + terms[0].replace('"', '""') + '"'
            try:
                ids = [r[0] for r in conn.execute(
                    "SELECT rowid FROM tcm_classics_fts WHERE tcm_classics_fts MATCH ? LIMIT ?",
                    (phrase, limit))]
            except sqlite3.OperationalError:
                ids = []
            if ids:
                q = ("SELECT c.id, c.source, c.filename, c.content FROM tcm_classics c WHERE c.id IN (%s) "
                     "AND " % ",".join("?" * len(ids)) + where)
                return conn.execute(q, ids).fetchall(), "fts"
        # 3) LIKE 兜底
        likes = ["c.content LIKE ? ESCAPE '\\'"] * len(terms)
        sql = ("SELECT c.id, c.source, c.filename, c.content FROM tcm_classics c "
               "WHERE " + where + " AND " + " AND ".join(likes) + " LIMIT ?")
        return conn.execute(sql, [_like(t) for t in terms] + [limit]).fetchall(), "like"
    finally:
        conn.close()


# ── 检索：倪师 chunk（tcm-kg.db）───────────────────────────────
def _search_chunks(terms, limit):
    conn = _ro(KG_DB)
    try:
        likes = ["content LIKE ? ESCAPE '\\'"] * len(terms)
        sql = ("SELECT id, source, filename, layer, content FROM classics_chunks "
               "WHERE IFNULL(filename,'')<>'' AND " + " AND ".join(likes) + " LIMIT ?")
        rows = conn.execute(sql, [_like(t) for t in terms] + [limit]).fetchall()
        return rows, "like"
    finally:
        conn.close()


# ── 图谱方剂卡 ───────────────────────────────────────────────
def _formula_rows(q, limit=20):
    q_norm = "".join(_hans_table().get(ch, ch) for ch in q)
    conn = _ro(KG_DB)
    try:
        sql = ("SELECT id, entity_id, properties FROM graph_nodes WHERE label='FORMULA' "
               "AND (json_extract(properties,'$.name') LIKE ? ESCAPE '\\' "
               "OR json_extract(properties,'$.name') LIKE ? ESCAPE '\\') "
               "ORDER BY CASE WHEN json_extract(properties,'$.name') IN (?, ?) THEN 0 ELSE 1 END "
               "LIMIT ?")
        return conn.execute(sql, (_like(q), _like(q_norm), q, q_norm, limit)).fetchall()
    finally:
        conn.close()


def _formula_card(conn, row):
    p = json.loads(row["properties"] or "{}")
    eid = str(p.get("entity_id") or row["entity_id"] or row["id"]).replace("node-", "")
    herbs = []
    for e in conn.execute(
            "SELECT e.to_node AS nid, json_extract(e.properties,'$.dose_raw') AS dose, "
            "       json_extract(n.properties,'$.name') AS name "
            "FROM graph_edges e JOIN graph_nodes n ON n.id=e.to_node "
            "WHERE e.from_node=? AND e.relation='CONTAINS'", (row["id"],)):
        herbs.append({"name": e["name"] or "", "dose_raw": e["dose"] or "", "herb_eid": str(e["nid"]).replace("node-", "")})
    prov = p.get("provenance") or {}
    refs = prov.get("evidence_refs") or []
    cid = refs[0].get("cid") if refs else None
    book = prov.get("book") or p.get("source") or ""
    return {
        "node_id": row["id"],
        "eid": eid,
        "name": p.get("name", ""),
        "origin": p.get("origin", ""),
        "source_book": book,
        "source": p.get("source", ""),
        "indications": (p.get("indications") or "")[:600],
        "usage": (p.get("usage") or "")[:400],
        "herbs": herbs,
        "evidence": {"cid": cid, "store": "memory"} if cid else None,
        "deep_link": f"/formulas/{eid}",
        **_meta_for(book),
    }


def _evidence_snippet(cid):
    if not cid:
        return ""
    conn = _ro(MEM_DB)
    try:
        r = conn.execute("SELECT content FROM tcm_classics WHERE id=?", (cid,)).fetchone()
        return (r["content"][:300] if r else "")
    finally:
        conn.close()


# ── 对外接口 ─────────────────────────────────────────────────
def search(q, scope="all", limit=100, include_unattributed=False):
    q = (q or "").strip()[:30]
    if not q:
        return {"ok": False, "error": "查询词为空"}
    key = (q, scope, limit, bool(include_unattributed))
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_TTL:
        return hit[1]

    terms = split_terms(q) or [q]
    groups, modes = [], []
    totals = {"classics": 0, "nihaixia": 0, "other": 0}

    # 古籍优先；scope=all 只合并「古籍 + 倪师」两桶，避免与 kg chunk 重复
    if scope in ("all", "classics"):
        rows, mode = _search_memory(terms, "classics", limit, include_unattributed)
        modes.append(mode)
        groups += _rows_to_groups(rows, "memory", terms)
        totals["classics"] = len(rows)

    if scope == "other":
        rows2, mode2 = _search_memory(terms, "other", limit, include_unattributed)
        modes.append(mode2)
        groups += _rows_to_groups(rows2, "memory", terms)
        totals["other"] = len(rows2)

    if scope in ("all", "nihaixia"):
        rows3, mode3 = _search_chunks(terms, limit)
        modes.append(mode3)
        groups += _rows_to_groups(rows3, "kg", terms)
        totals["nihaixia"] = len(rows3)

    groups = sorted(groups, key=lambda x: (0 if x["store"] == "memory" else 1, -x["count"], x["book"]))
    returned = sum(len(g["hits"]) for g in groups)

    conn = _ro(KG_DB)
    try:
        frows = _formula_rows(q)
        cards = [_formula_card(conn, r) for r in frows]
    finally:
        conn.close()
    for c in cards[:3]:
        if c.get("evidence"):
            c["evidence"]["snippet"] = _evidence_snippet(c["evidence"]["cid"])

    suggestions = []
    if not groups:
        suggestions = [f"试试「{q}」", "换繁体或用更短的古字", f"查方名变体，如「柴胡{q}」"]

    result = {
        "ok": True,
        "q": q,
        "terms": terms,
        "mode": "+".join(sorted(set(modes))) if modes else "none",
        "totals": {**totals, "returned": returned, "truncated": any(v >= limit for v in totals.values())},
        "groups": groups,
        "formulas": cards,
        "variants": [{"name": c["name"], "eid": c["eid"]} for c in cards[1:6]],
        "suggestions": suggestions,
    }
    _cache[key] = (time.time(), result)
    return result


def doc(store, cid):
    if store == "kg":
        conn = _ro(KG_DB)
        try:
            r = conn.execute("SELECT id, source, filename, layer, content FROM classics_chunks WHERE id=?", (cid,)).fetchone()
        finally:
            conn.close()
    else:
        conn = _ro(MEM_DB)
        try:
            r = conn.execute("SELECT id, source, filename, '' AS layer, content FROM tcm_classics WHERE id=?", (cid,)).fetchone()
        finally:
            conn.close()
    if not r:
        return {"ok": False, "error": f"{store} 库无此 id：{cid}"}
    return {"ok": True, "store": store, "cid": r["id"], "source": r["source"],
            "filename": r["filename"], "layer": r["layer"],
            "book": _book_of(r["filename"]), "content": r["content"],
            **_meta_for(r["filename"])}


def formula(name, exact=False):
    name = (name or "").strip()[:30]
    if not name:
        return {"ok": False, "error": "方名为空"}
    conn = _ro(KG_DB)
    try:
        rows = _formula_rows(name)
        cards = [_formula_card(conn, r) for r in rows]
    finally:
        conn.close()
    if exact:
        cards = [c for c in cards if c["name"] == name] or cards
    for c in cards[:3]:
        if c.get("evidence"):
            c["evidence"]["snippet"] = _evidence_snippet(c["evidence"]["cid"])
    return {"ok": True, "name": name, "cards": cards,
            "variants": [{"name": c["name"], "eid": c["eid"]} for c in cards if c["name"] != name][:10]}


IDX_DB = os.environ.get("TCM_IDX_DB", os.path.join(HERE, "data", "formula_index.db"))
DYNASTY_ORDER = ["汉", "东汉", "西汉", "魏晋", "南北朝", "隋", "唐", "五代", "宋", "北宋",
                 "南宋", "金", "元", "明", "清", "民国", "日本", ""]


def _dyn_rank(d):
    for i, k in enumerate(DYNASTY_ORDER):
        if d and k and d.startswith(k):
            return i
    return len(DYNASTY_ORDER)


def formula_books(name, limit=40):
    # 已入库（tcm_classics 医藏）的书优先级最高——那是用户当前的书库
    """「各书如何描述」：按书聚合方剂条目 + 论述句（独立索引库 formula_index.db）。"""
    name = (name or "").strip()[:30]
    if not name:
        return {"ok": False, "error": "方名为空"}
    if not os.path.exists(IDX_DB):
        return {"ok": False, "error": f"索引库不存在：{IDX_DB}（先跑 build_formula_index.py）"}
    table = _hans_table()
    norm = "".join(table.get(ch, ch) for ch in name)
    conn = sqlite3.connect("file:" + IDX_DB.replace("\\", "/") + "?mode=ro", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        ents = conn.execute(
            "SELECT book, formula, entry_type, indications, composition, composition_json, usage, confidence "
            "FROM entries WHERE formula_norm=? ORDER BY book, confidence DESC", (norm,)).fetchall()
        ments = conn.execute(
            "SELECT book, sentence FROM mentions WHERE formula_norm=? LIMIT 400", (norm,)).fetchall()
        books_meta = {r["book"]: dict(r) for r in conn.execute("SELECT * FROM books")}
        variants = [r[0] for r in conn.execute(
            "SELECT DISTINCT formula_norm FROM entries WHERE formula_norm LIKE ? AND formula_norm<>? LIMIT 12",
            (f"%{norm}%", norm))]
    finally:
        conn.close()

    by_book = {}
    # 图谱里的标准组成（用于一致性核验：组成与图谱完全不交 → 疑似错位条目）
    graph_herbs = []
    graph_card = None
    try:
        kc = _ro(KG_DB)
        row = kc.execute(
            "SELECT id, entity_id, properties FROM graph_nodes WHERE label='FORMULA' "
            "AND json_extract(properties,'$.name') IN (?, ?) "
            "ORDER BY CASE WHEN json_extract(properties,'$.name')=? THEN 0 ELSE 1 END LIMIT 1",
            (name, norm, name)).fetchone()
        if row:
            graph_herbs = [r[0] for r in kc.execute(
                "SELECT json_extract(n.properties,'$.name') FROM graph_edges e JOIN graph_nodes n ON n.id=e.to_node "
                "WHERE e.from_node=? AND e.relation IN ('CONTAINS','USED_HERB')", (row[0],))]
            gp = json.loads(row["properties"] or "{}")
            notes = (gp.get("nihai_notes") or "")
            notes = re.sub(r"^>\s*⚠️.*?(\n\n|$)", "", notes, flags=re.S).strip()
            herbs = [{"herb": r[0], "dose": ""} for r in kc.execute(
                "SELECT json_extract(n.properties,'$.name') FROM graph_edges e JOIN graph_nodes n ON n.id=e.to_node "
                "WHERE e.from_node=? AND e.relation IN ('CONTAINS','USED_HERB')", (row[0],))]
            graph_card = {
                "eid": str(row["entity_id"]).replace("node-", ""),
                "indications": gp.get("indications", ""),
                "effects": gp.get("effects", ""),
                "category": gp.get("category", ""),
                "source": gp.get("source", ""),
                "cautions": (gp.get("cautions") or "")[:400],
                "clinical_application": (gp.get("clinical_application") or "")[:600],
                "nihai_excerpt": notes[:900],
                "herbs": herbs,
                "deep_link": f"/formulas/{str(row['entity_id']).replace('node-', '')}",
            }
        kc.close()
    except Exception:  # noqa: BLE001
        graph_herbs = []

    n_suspect = 0
    for r in ents:
        b = by_book.setdefault(r["book"], {"entries": [], "mentions": []})
        try:
            comp = json.loads(r["composition_json"] or "[]")
        except Exception:  # noqa: BLE001
            comp = []
        shared = []
        if comp and graph_herbs:
            shared = [c["herb"] for c in comp
                      if any(c["herb"] == g or (len(g) >= 2 and g in c["herb"]) for g in graph_herbs)]
        suspect = bool(comp) and bool(graph_herbs) and not shared
        if suspect:
            n_suspect += 1
        b["entries"].append({
            "type": r["entry_type"], "indications": r["indications"], "composition": r["composition"],
            "composition_list": comp, "usage": r["usage"], "confidence": r["confidence"],
            "suspect": suspect,
        })
    for r in ments:
        by_book.setdefault(r["book"], {"entries": [], "mentions": []})["mentions"].append(r["sentence"])

    out = []
    for book, v in by_book.items():
        meta = _meta_for(book + ".txt")
        stat = books_meta.get(book, {})
        # 排序：可信条目在前，疑似错位/互见/附注在后
        v["entries"].sort(key=lambda e: (e["suspect"], {"entry": 0, "note": 1, "xref": 2}.get(e["type"], 3)))
        out.append({
            "book": book,
            "dynasty": meta["dynasty"] or stat.get("dynasty", ""),
            "author": meta["author"] or stat.get("author", ""),
            "mode": stat.get("mode", ""),
            "entries": v["entries"][:6],
            "mentions": v["mentions"][:8],
            "mention_total": len(v["mentions"]),
        })
    # 分层：①已入库 ②有条目 ③仅论述；层内按朝代、再按条目数
    try:
        mc = _ro(MEM_DB)
        ingested = {r[0] for r in mc.execute("SELECT DISTINCT filename FROM tcm_classics WHERE source='医藏'")}
        mc.close()
        ingested = {_book_of(f) for f in ingested if f}
    except Exception:  # noqa: BLE001
        ingested = set()
    for b in out:
        b["ingested"] = b["book"] in ingested
    out.sort(key=lambda x: (0 if x["ingested"] else (1 if x["entries"] else 2),
                            _dyn_rank(x["dynasty"]), -len(x["entries"]), -x["mention_total"]))
    book_total = len(out)
    out = out[:limit]
    return {"ok": True, "name": name, "norm": norm,
            "graph": graph_card,
            "book_total": book_total,
            "books": out,
            "stats": {"books": book_total, "shown": len(out), "entries": len(ents), "mentions": len(ments),
                      "suspect": n_suspect, "graph_herbs": graph_herbs[:8]},
            "variants": variants}


def books(scope="classics"):
    conn = _ro(MEM_DB)
    try:
        if scope == "classics":
            rows = conn.execute(
                "SELECT filename, source, count(*) AS n FROM tcm_classics "
                "WHERE source='医藏' GROUP BY filename ORDER BY n DESC").fetchall()
        else:
            rows = conn.execute(
                "SELECT filename, source, count(*) AS n FROM tcm_classics "
                "WHERE IFNULL(filename,'')<>'' AND IFNULL(source,'') NOT IN ('医藏','chroma_tcm_db') "
                "GROUP BY filename ORDER BY n DESC LIMIT 200").fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        out.append({"filename": r["filename"], "book": _book_of(r["filename"]),
                    "source": r["source"], "chunks": r["n"], **_meta_for(r["filename"])})
    return {"ok": True, "scope": scope, "books": out, "count": len(out)}


# ── FastAPI 注册 ─────────────────────────────────────────────
def register_classics_api(app):
    from fastapi import Query

    @app.get("/api/query/search")
    def api_search(q: str = Query(..., min_length=1, max_length=40),
                   scope: str = Query("all", pattern="^(all|classics|other|nihaixia)$"),
                   limit: int = Query(100, ge=1, le=300),
                   include_unattributed: int = Query(0, ge=0, le=1)):
        try:
            return search(q, scope, limit, bool(include_unattributed))
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    @app.get("/api/query/doc")
    def api_doc(store: str = Query("memory", pattern="^(memory|kg)$"), cid: int = Query(..., ge=1)):
        try:
            return doc(store, cid)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    @app.get("/api/query/formula")
    def api_formula(name: str = Query(..., min_length=1, max_length=40), exact: int = Query(0, ge=0, le=1)):
        try:
            return formula(name, bool(exact))
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    @app.get("/api/query/formula-books")
    def api_formula_books(name: str = Query(..., min_length=1, max_length=40),
                          limit: int = Query(40, ge=1, le=200)):
        try:
            return formula_books(name, limit)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    @app.get("/api/query/books")
    def api_books(scope: str = Query("classics", pattern="^(classics|other)$")):
        try:
            return books(scope)
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    return app
