#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""查古籍与讲稿原文（可引用，带 cid、层标注、真实命中数）

用法：
    python scripts/query_classics.py 桂枝汤
    python scripts/query_classics.py 咽痛 --limit 10
    python scripts/query_classics.py "咽痛,咽中痛,喉痛" --classics --dedup
    python scripts/query_classics.py 桂枝汤 --full
    python scripts/query_classics.py 桂枝汤 --json

规则（照内部协议移植）：
    ≥3 字走 FTS（trigram），2 字走 GLOB 模糊——trigram 对两个字永远 0 命中。
    自动补繁体与常见异体（咽痛→咽痛/咽痛、无汗而喘→無汗而喘）。
    每条标来源层：[六源] 教材讲稿 / [医案] 诊疗日志 / [古籍] 公版医藏 / [待甄别] 无书名语料。
    命中数分「真实命中」与「本次显示」，截断会明确写出来——返回数不等于总数。
    有文件名的块排前面，无书名的排后面。
    结果里的 cid 就是 tcm_classics.id，引用时带上。
"""
import argparse
import json
import os
import re
import sqlite3
import sys

import tcm_glob  # 与内部工具共用同一套 GLOB 口径

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_DB = os.environ.get("TCM_CORPUS", os.path.join(ROOT, "data", "corpus.db"))
HANS = os.environ.get("TCM_HANS", os.path.join(HERE, "data", "tcm_hans.json"))

CASE_MARKERS = ("倪醫師病案紀錄", "倪医师病案纪录", "來診原因", "来诊原因", "診療日誌", "诊疗日志")
CASE_FILES = ("诊疗日志", "診療日誌", "病案", "医案", "醫案", "跟诊", "跟診", "学生记录")
CORE_FILES = ("人纪-伤寒论", "人纪-金匮", "人纪-神农本草经", "人纪-黄帝内经", "人纪-针灸",
              "伤寒论", "金匮要略", "神农本草经", "黄帝内经", "伤寒杂病论", "桂林古本")
# 常见异体字：简→繁/异
EXTRA_VARIANTS = {
    "无": "無", "发": "發", "余": "餘", "气": "氣", "体": "體", "热": "熱", "证": "證",
    "风": "風", "湿": "濕", "阴": "陰", "阳": "陽", "脉": "脈", "药": "藥", "汤": "湯",
    "头": "頭", "痛": "痛", "寒": "寒", "咽": "咽", "喉": "喉", "咳": "咳", "乾": "乾",
    "于": "於", "为": "為", "与": "與", "后": "後", "里": "裡", "脏": "臟", "腑": "腑",
}
PUNCT = re.compile(r"[，,、；;。！？\s]+")


def load_hans():
    try:
        data = json.load(open(HANS, encoding="utf-8"))
        return data.get("map", data) if isinstance(data, dict) else {}
    except Exception:
        return {}


def layer_of(filename, source):
    fn = filename or ""
    src = source or ""
    if any(k in fn for k in CASE_FILES) or any(k in src for k in CASE_FILES):
        return "医案"
    if src == "医藏":
        return "古籍"
    if any(k in fn for k in CORE_FILES):
        return "六源"
    if fn:
        return "其他"
    return "待甄别"


def build_variants(term, hans, enabled=True):
    """枚举式变体（FTS 用）；与内部工具一致，来自 tcm_glob。"""
    if not enabled:
        return {term}
    return tcm_glob.variants(term)


def glob_pattern(term, hans=None):
    """子串匹配模式；与内部工具一致，来自 tcm_glob。"""
    return tcm_glob.glob_pattern(term)


def fetch(conn, variants, hans, limit, use_fts):
    rows, seen = [], set()
    for v in sorted(variants):
        if use_fts:
            sql = ("SELECT c.id, c.source, c.filename, c.content FROM tcm_classics_fts f "
                   "JOIN tcm_classics c ON c.id = f.rowid WHERE tcm_classics_fts MATCH ? "
                   "ORDER BY c.filename IS NULL, c.id LIMIT ?")
            rs = conn.execute(sql, ('"%s"' % v, limit)).fetchall()
        else:
            sql = ("SELECT id, source, filename, content FROM tcm_classics WHERE content GLOB ? "
                   "ORDER BY filename IS NULL, id LIMIT ?")
            rs = conn.execute(sql, (glob_pattern(v, hans), limit)).fetchall()
        for r in rs:
            if r["id"] not in seen:
                seen.add(r["id"])
                rows.append(r)
    return rows


def count_glob(conn, term):
    """主口径：一条 GLOB 字符类模式的命中数（与内部工具同一表达式）。"""
    pat = tcm_glob.glob_pattern(term)
    if not pat:
        return None
    return conn.execute("SELECT count(*) FROM tcm_classics WHERE content GLOB ?", (pat,)).fetchone()[0]


def count_hits(conn, variants, hans, use_fts):
    n = 0
    for v in variants:
        if use_fts:
            n += conn.execute("SELECT count(*) FROM tcm_classics_fts WHERE tcm_classics_fts MATCH ?",
                              ('"%s"' % v,)).fetchone()[0]
        else:
            n += conn.execute("SELECT count(*) FROM tcm_classics WHERE content GLOB ?",
                              (glob_pattern(v, hans),)).fetchone()[0]
    return n


def run(db, term, limit, classics, dedup, variants_on):
    conn = sqlite3.connect("file:" + db.replace("\\", "/") + "?mode=ro", uri=True, timeout=20)
    conn.row_factory = sqlite3.Row
    hans = load_hans() if variants_on else {}
    vs = build_variants(term, hans, variants_on)
    use_fts = len(term) >= 3
    total_glob = count_glob(conn, term)
    total = total_glob if total_glob is not None else count_hits(conn, vs, hans, use_fts)
    total_variants = count_hits(conn, vs, hans, use_fts)
    fetch_n = min(limit * (100 if classics else 5), 5000)
    rows = fetch(conn, vs, hans, fetch_n, use_fts)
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
    return ("glob" if total_glob is not None else ("fts" if use_fts else "glob")), vs, total, \
        total_variants, rows[:limit], len(rows)


def main():
    ap = argparse.ArgumentParser(description="查古籍原文，返回可引用的 cid 与来源层")
    ap.add_argument("terms", help="关键词，多个用逗号分隔")
    ap.add_argument("--db", default=DEFAULT_DB)
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--classics", action="store_true", help="排除诊疗日志与医案")
    ap.add_argument("--dedup", action="store_true", help="按正文去重")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-variants", action="store_true")
    args = ap.parse_args()

    if not os.path.exists(args.db):
        print("找不到库：%s\n先把 corpus.db 放进 data/，或用 --db 指定" % args.db, file=sys.stderr)
        return 2
    terms = [t.strip() for t in PUNCT.split(args.terms) if t.strip()]
    if not terms:
        print("关键词为空", file=sys.stderr)
        return 2

    out = {}
    for term in terms:
        mode, vs, total, total_variants, rows, fetched = run(args.db, term, args.limit, args.classics,
                                                             args.dedup, not args.no_variants)
        extra = [v for v in vs if v != term]
        out[term] = {"mode": mode, "variants": sorted(vs), "total_glob": total,
                     "total_variants": total_variants, "shown": len(rows),
                     "rows": [dict(r) for r in rows]}
        if args.json:
            continue
        print("=" * 72)
        print("关键词：%s   模式：%s" % (term, mode))
        if extra:
            print("变体：%s" % " / ".join([term] + sorted(extra)))
        print("GLOB 命中 %d 条 / 变体并集 %d 条，本次显示 %d 条%s" % (
            total, total_variants, len(rows),
            "  [TRUNCATED：不得把显示数当命中总数]" if max(total, total_variants) > len(rows) else ""))
        for r in rows:
            fn = r["filename"] or "（无出处）"
            print("-" * 72)
            print("cid=%s  [%s]  《%s》" % (r["id"], layer_of(r["filename"], r["source"]), fn))
            text = (r["content"] or "").replace("\n", " ")
            print(text if args.full else text[:200] + ("…" if len(text) > 200 else ""))
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
