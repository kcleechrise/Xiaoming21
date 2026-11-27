# -*- coding: utf-8 -*-
"""Xiaoming21 启动器

用法：
  python app/run_app.py            # 使用 data/ 下的完整数据库
  python app/run_app.py --sample   # 使用 data_sample/ 下的示例数据库
  set SAMPLE=1                     # 等价于 --sample

环境变量优先级最高（TCM_DB_PATH / TCM_KG_DB / TCM_MEM_DB / TCM_IDX_DB / TCM_NOTES_DB / PORT）。
"""
import argparse
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)

ap = argparse.ArgumentParser()
ap.add_argument("--sample", action="store_true", help="使用 data_sample/ 示例数据")
known, _ = ap.parse_known_args()
use_sample = known.sample or os.environ.get("SAMPLE") == "1"

DATA = os.path.join(ROOT, "data_sample" if use_sample else "data")

os.environ.setdefault("TCM_DB_PATH", os.path.join(DATA, "kg.db"))
os.environ.setdefault("TCM_KG_DB", os.path.join(DATA, "kg.db"))
os.environ.setdefault("TCM_MEM_DB", os.path.join(DATA, "corpus.db"))
os.environ.setdefault("TCM_IDX_DB", os.path.join(DATA, "formula_index.db"))
os.environ.setdefault("STATIC_DIR", os.path.join(ROOT, "static"))

sys.path.insert(0, BASE)

from tcm_server import app  # noqa: E402
import uvicorn  # noqa: E402

if __name__ == "__main__":
    print(f"[Xiaoming21] 数据目录：{DATA}  ({'示例数据' if use_sample else '完整数据'})")
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "18902")))
