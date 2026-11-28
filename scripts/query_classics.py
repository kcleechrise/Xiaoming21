#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""查古籍原文（可引用，带 cid）

用法：
    python scripts/query_classics.py 桂枝汤
    python scripts/query_classics.py 咽痛 --limit 10
    python scripts/query_classics.py "腋下汗,胁下汗出,黄汗" --classics --limit 5
    python scripts/query_classics.py 桂枝汤 --full
    python scripts/query_classics.py 桂枝汤 --json

规则：
    ≥3 字走 FTS（trigram），2 字走 LIKE——trigram 对两个字永远 0 命中。
    简繁自动变体（库内繁简混杂，单一写法会漏）。
    --classics 排除诊疗日志与医案，只查教材、讲稿与古籍。
    --dedup 按正文去重（同一段常有多个副本）。
    结果里的 cid 就是 tcm_classics.id，可以直接引用、回查。
"""
import argparse
import json
import os
import re
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_DB = os.environ.get("TCM_CORPUS", os.path.join(ROOT, "data", "corpus.db"))
HANS = os.environ.get("TCM_HANS", os.path.join(HERE, "data", "tcm_hans.json"))

CASE_MARKERS = ("倪醫師病案紀錄", "倪医师病案纪录", "來診原因", "来诊原因", "診療日誌", "诊疗日志")
CASE_FILES = ("诊疗日志", "診療日誌", "病案", "医案", "醫案")
PUNCT = re.compile(r"[，,、；;。！？\s]+")


def load_hans():
    try:
        data = json.load(open(HANS, encoding="utf-8"))
        return data.get("map", data) if isinstance(data, dict) else {}
    except Exception:
        return {}


def like_pattern(term, hans, variants=True):
    """把词变成 LIKE 模式，简单区间的简繁变体用字符集。"""
    out = []
    for ch in term:
        forms = {ch}
        if variants and ch in hans:
            forms.add(hans[ch])
        out.append(ch if len(forms) == 1 else "[" + "".join(sorted(forms)) + "]")
    return "*" + "".join(out) + "*"


def run(db, term, limit, classics, dedup, full, variants):
    conn = sqlite3.connect("file:" + db.replace("\\", "/") + "?mode=ro", uri=True, timeout=20)
    conn.row_factory = sqlite3.Row
    hans = load_hans() if variants else {}
    fetch = min(limit * (100 if classics else 5), 5000)
    try:
        if len(term) >= 3:
            sql = ("SELECT c.id, c.source, c.filename, c.content FROM tcm_classics_fts f "
                   "JOIN tcm_classics c ON c.id = f.rowid WHERE tcm_classics_fts MATCH ? "
                   "ORDER BY c.filename IS NULL, c.id LIMIT ?")
            rows = conn.execute(sql, ('"%s"' % term, fetch)).fetchall()
            mode = "fts"
            if not rows and variants:
                rows = conn.execute(
                    "SELECT id, source, filename, content FROM tcm_classics WHERE content GLOB ? "
                    "ORDER BY filename IS NULL, id LIMIT ?",
                    (like_pattern(term, hans), fetch)).fetchall()
                mode = "fts→glob"
        else:
            rows = conn.execute(
                "SELECT id, source, filename, content FROM tcm_classics WHERE content GLOB ? "
                    "ORDER BY filename IS NULL, id LIMIT ?",
                (like_pattern(term, hans), fetch)).fetchall()
            mode = "glob"
    finally:
        conn.close()

    if classics:
        rows = [r for r in rows
                if not any(m in (r["content"] or "") for m in CASE_MARKERS)
                and not any(m in (r["filename"] or "") for m in CASE_FILES)]
    if dedup:
        seen, uniq = set(), []
        for r in rows:
            key = re.sub(r"\s", "", r["content"] or "")
            if key in seen:
                continue
            seen.add(key)
            uniq.append(r)
        rows = uniq
    total = len(rows)
    rows = rows[:limit]
    return mode, total, rows


def main():
    ap = argparse.ArgumentParser(description="查古籍原文，返回可引用的 cid")
    ap.add_argument("terms", help="关键词，多个用逗号分隔")
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--classics", action="store_true", help="排除诊疗日志与医案")
    ap.add_argument("--dedup", action="store_true", help="按正文去重")
    ap.add_argument("--full", action="store_true", help="输出全文")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-variants", action="store_true", help="关闭简繁变体")
    args = ap.parse_args()

    if not os.path.exists(args.db):
        print("找不到库：%s\n先把 corpus.db 放进 data/，或用 --db 指定" % args.db, file=sys.stderr)
        return 2

    terms = [t.strip() for t in PUNCT.split(args.terms) if t.strip()]
    if not terms:
        print("关键词为空", file=sys.stderr)
        return 2

    result = {}
    for term in terms:
        mode, total, rows = run(args.db, term, args.limit, args.classics, args.dedup,
                                args.full, not args.no_variants)
        result[term] = {"mode": mode, "total": total, "rows": [dict(r) for r in rows]}
        if args.json:
            continue
        print("=" * 70)
        if total >= args.limit * 5:
            flag = "（至少 %d 条，已截断；调大 --limit 再看）" % total
        elif total > args.limit:
            flag = "（命中 %d 条，只显示 %d 条）" % (total, args.limit)
        else:
            flag = "（命中 %d 条）" % total
        print("关键词：%s    模式：%s %s" % (term, mode, flag))
        for r in rows:
            fn = r["filename"] or r["source"] or "无出处"
            print("-" * 70)
            print("cid=%s  《%s》" % (r["id"], fn))
            text = (r["content"] or "").replace("\n", " ")
            print(text if args.full else text[:200] + ("…" if len(text) > 200 else ""))

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
