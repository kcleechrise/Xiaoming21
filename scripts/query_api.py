#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""查 Xiaoming21 中医图谱（一条命令一个结果）

先把服务跑起来：python app/run_app.py  或  --sample
然后：

    python scripts/query_api.py stats
    python scripts/query_api.py node 44242
    python scripts/query_api.py nodes --type FORMULA --limit 10
    python scripts/query_api.py formula 桂枝汤          # 各书如何描述
    python scripts/query_api.py search 桂枝汤 --limit 5  # 原文命中
    python scripts/query_api.py doc 77                   # 取原文块
    python scripts/query_api.py notes 44242              # 该节点的笔记

环境变量 XM21_API 可改服务地址，默认 http://127.0.0.1:18902
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

BASE = os.environ.get("XM21_API", "http://127.0.0.1:18902").rstrip("/")
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(path, **params):
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    try:
        with OPENER.open(url, timeout=30) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"__err__": e.code, "msg": e.read().decode("utf-8", "replace")[:200]}
    except urllib.error.URLError as e:
        print("连不上 %s：%s" % (BASE, e.reason), file=sys.stderr)
        print("先把服务起来：python app/run_app.py --sample", file=sys.stderr)
        sys.exit(2)


def show_node(d):
    p = d.get("properties") or d.get("node") or {}
    if isinstance(p, str):
        try:
            p = json.loads(p)
        except Exception:
            p = {}
    print("节点 %s  [%s]" % (d.get("id", "?"), d.get("type") or d.get("label", "?")))
    for k in ("name", "text", "category", "source", "indications", "effects", "usage",
              "dose", "meridian", "location"):
        if p.get(k):
            print("  %-10s %s" % (k, str(p[k])[:160]))
    neigh = d.get("neighbors") or d.get("edges") or []
    if neigh:
        items = []
        if isinstance(neigh, dict):
            for rel, arr in neigh.items():
                for n in (arr or []):
                    if not isinstance(n, dict): continue
                    other = n.get("target") or n.get("source") or {}
                    items.append((rel, other.get("type") or other.get("label") or "",
                                  other.get("name") or (other.get("node") or {}).get("name") or ""))
        else:
            for n in neigh:
                if isinstance(n, dict):
                    label = n.get("label") or (n.get("node") or {}).get("label") or ""
                    name = n.get("name") or (n.get("node") or {}).get("name") or ""
                    items.append((n.get("relation") or "", label, name))
        print("  关联 %d 条：" % len(items))
        for rel, label, name in items[:15]:
            print("    -[%s]-> %s %s" % (rel, label, name))


def main():
    ap = argparse.ArgumentParser(description="查 Xiaoming21 中医图谱")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("stats")
    p = sub.add_parser("node"); p.add_argument("id")
    p = sub.add_parser("nodes"); p.add_argument("--type", default="FORMULA"); p.add_argument("--limit", type=int, default=20)
    p = sub.add_parser("formula"); p.add_argument("name"); p.add_argument("--limit", type=int, default=5)
    p = sub.add_parser("search"); p.add_argument("q"); p.add_argument("--limit", type=int, default=5); p.add_argument("--classics", action="store_true")
    p = sub.add_parser("doc"); p.add_argument("cid")
    p = sub.add_parser("notes"); p.add_argument("node_id")

    a = ap.parse_args()

    if a.cmd == "stats":
        s = get("/api/stats")
        if "__err__" in s:
            print(s); return 1
        kinds = s.get("node_types") or s.get("labels") or {}
        print("节点 %s / 边 %s / 方剂 %s" % (s.get("total_nodes"), s.get("total_edges"), kinds.get("FORMULA")))
        if s.get("corpus_chunks") is not None:
            print("原文块 %s / 来源文件 %s" % (s.get("corpus_chunks"), s.get("corpus_books")))
        return 0

    if a.cmd == "node":
        nid = a.id[5:] if a.id.startswith("node-") else a.id
        d = get("/api/nodes/" + urllib.parse.quote(nid))
        if "__err__" in d:
            print(d); return 1
        show_node(d)
        return 0

    if a.cmd == "nodes":
        d = get("/api/nodes", type=a.type, limit=a.limit)
        if "__err__" in d:
            print(d); return 1
        items = d if isinstance(d, list) else (d.get("nodes") or d.get("items") or [])
        total = len(items) if isinstance(d, list) else d.get("total", len(items))
        print("%s 共 %s 个（显示 %d）" % (a.type, total, len(items)))
        for n in items:
            name = n.get("name") or (n.get("properties") or {}).get("name") if isinstance(n.get("properties"), dict) else n.get("name")
            print("  %s  %s" % (n.get("id"), name))
        return 0

    if a.cmd == "formula":
        d = get("/api/query/formula-books", name=a.name, limit=a.limit)
        if not d.get("ok", True):
            print(d); return 1
        g = d.get("graph")
        st = d.get("stats") or {}
        print("《%s》 图谱卡：%s" % (a.name, (g or {}).get("source_book") or (g or {}).get("source") or "无"))
        if g:
            if g.get("indications"): print("  主治  %s" % str(g["indications"])[:160])
            if g.get("usage"): print("  用法  %s" % str(g["usage"])[:120])
            if g.get("herbs"): print("  组成  %s" % "、".join(h["herb"] if isinstance(h, dict) else str(h) for h in g["herbs"]))
        print("条目命中：%s 本书 / %s 条 / %s 处论述" % (st.get("books"), st.get("entries"), st.get("mentions")))
        for b in (d.get("books") or [])[:a.limit]:
            print("\n  《%s》%s" % (b.get("book"), ("  " + b.get("author", "")) if b.get("author") else ""))
            for e in (b.get("entries") or [])[:2]:
                if e.get("indications"): print("    主治  %s" % str(e["indications"])[:140])
                comp = "、".join((h.get("herb") or "") + (("(" + h["dose"] + ")") if h.get("dose") else "")
                                for h in (e.get("composition_list") or []))
                if comp: print("    组成  %s" % comp[:140])
                if e.get("suspect"): print("    ⚠ 疑似错位（组成与图谱不符）")
        return 0

    if a.cmd == "search":
        d = get("/api/query/search", q=a.q, scope="classics" if a.classics else "all", limit=100)
        if not d.get("ok", True):
            print(d); return 1
        t = d.get("totals") or {}
        print("「%s」命中 %s 条（返回 %s）" % (a.q, t.get("classics", t.get("returned")), t.get("returned")))
        for g in (d.get("groups") or [])[:a.limit]:
            print("\n  《%s》  %s 条" % (g.get("book") or g.get("filename") or "无出处", g.get("count")))
            for h in (g.get("hits") or [])[:2]:
                print("    cid=%s  %s" % (h.get("cid"), (h.get("snippet") or "")[:120].replace("\n", " ")))
        return 0

    if a.cmd == "doc":
        d = get("/api/query/doc", cid=a.cid)
        if "__err__" in d:
            print(d); return 1
        print("cid=%s  《%s》" % (d.get("cid"), d.get("filename") or d.get("source") or "无出处"))
        print((d.get("content") or "")[:1200])
        return 0

    if a.cmd == "notes":
        nid = a.node_id if a.node_id.startswith("node-") else "node-" + a.node_id
        d = get("/api/notes", node_id=nid, limit=20)
        for n in d.get("notes", []):
            print("- [%s] %s  %s" % ("公开" if n.get("visibility") else "私有", n.get("title"), n.get("updated_at")))
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
