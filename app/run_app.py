# -*- coding: utf-8 -*-
"""Xiaoming21 启动器：与 18901 同一套 SPA + API，只是数据目录不同"""
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
os.environ.setdefault("TCM_DB_PATH", os.path.join(ROOT, "data", "kg.db"))
os.environ.setdefault("TCM_KG_DB", os.path.join(ROOT, "data", "kg.db"))
os.environ.setdefault("TCM_MEM_DB", os.path.join(ROOT, "data", "corpus.db"))
sys.path.insert(0, BASE)

from tcm_server import app  # noqa: E402
import uvicorn  # noqa: E402

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "18902")))
