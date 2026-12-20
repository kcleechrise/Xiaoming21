'''
TCM WebUI — FastAPI Backend — v1.2
Multi-symptom diagnosis + synonym expansion + token matching + consultation
'''
import sys, os, json, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastapi import FastAPI, Query, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from tcm_engine import get_engine
import uvicorn

# ===== 编辑 API（v2.0：可编辑图谱内容） =====
from editor_api import register_editor_api

# ===== 数据查询 API（v2.1：只读旁挂，不改图谱数据） =====
from classics_api import register_classics_api

# ===== 笔记 API（与图谱分离的独立库；LOCAL_WRITE=0 时只读） =====
from notes_api import (register_notes_api, get_node_note, save_node_note, delete_node_note, ensure_notes_db)

app = FastAPI(title="TCM Knowledge Graph", version="2.1")
register_editor_api(app)
register_classics_api(app)
register_notes_api(app)

@app.on_event("startup")
def startup():
    from tcm_engine import TCMEngine
    TCMEngine.ensure_user_notes_column()
    ensure_notes_db()   # 幂等：确保 user_notes_updated_at 列存在
    e = get_engine()
    s = e.stats()
    print(f"TCM Engine: {s['total_nodes']} nodes, {s['total_edges']} edges")

# ===== 基础 API =====
@app.get("/api/health")
def health():
    return {"status": "ok", "service": "tcm-webui"}

@app.get("/api/stats")
def stats():
    return get_engine().stats()

@app.get("/api/search")
def search(q: str = Query(..., min_length=1), limit: int = Query(50, ge=1, le=200)):
    return get_engine().search(q, limit)

@app.get("/api/nodes")
def list_nodes(type: str = Query(...), search: str = Query(""), limit: int = Query(100, ge=1, le=500)):
    return get_engine().list_nodes(type, search, limit)

@app.get("/api/nodes/{node_id}")
def get_node(node_id: int):
    n = get_engine().get_node(node_id)
    if not n: raise HTTPException(404, f"Node {node_id} not found")
    # provenance 是对象，前端直接 String() 会显示 [object Object]
    # → 这里转成可读文本，同时保留原始对象在 provenance_raw
    try:
        p = n.get("properties")
        if isinstance(p, dict) and isinstance(p.get("provenance"), (dict, list)):
            import json as _json
            p = dict(p)
            p["provenance_raw"] = p["provenance"]
            p["provenance"] = _json.dumps(p["provenance"], ensure_ascii=False)
            n = dict(n); n["properties"] = p
    except Exception:
        pass
    return n

@app.get("/api/formulas/{fid}/herbs")
def formula_herbs(fid: int):
    return get_engine().get_formula_herbs(fid)

@app.get("/api/formulas/{fid}/treats")
def formula_treats(fid: int):
    return get_engine().get_formula_treats(fid)

@app.get("/api/formulas/{fid}/user_notes")
def get_user_notes(fid: int):
    note = get_node_note(fid)
    return {"fid": fid, "user_notes": (note or {}).get("user_notes", ""),
            "updated_at": (note or {}).get("updated_at", "")}

@app.post("/api/formulas/{fid}/user_notes")
async def save_user_notes(fid: int, body: dict):
    node = get_engine().get_node(fid)
    if not node:
        raise HTTPException(404, f"Formula {fid} not found")
    notes = body.get("user_notes", "")
    props = node.get("properties") or {}
    save_node_note(fid, notes, node_name=str(props.get("name", "")), node_type=node.get("type", "FORMULA"))
    return {"ok": True, "fid": fid}

# ===== 通用用户笔记（所有节点类型；统一存 notes.db） =====
@app.get("/api/nodes/{node_id}/user_notes")
def get_any_user_notes(node_id: int):
    node = get_engine().get_node(node_id)
    if not node:
        raise HTTPException(404, f"Node {node_id} not found")
    note = get_node_note(node_id)
    return {"node_id": node_id, "user_notes": (note or {}).get("user_notes", ""),
            "updated_at": (note or {}).get("updated_at", "")}

@app.post("/api/nodes/{node_id}/user_notes")
async def save_any_user_notes(node_id: int, body: dict):
    node = get_engine().get_node(node_id)
    if not node:
        raise HTTPException(404, f"Node {node_id} not found")
    notes = body.get("user_notes", "")
    props = node.get("properties") or {}
    r = save_node_note(node_id, notes, node_name=str(props.get("name", "")), node_type=node.get("type", ""))
    return {"ok": True, "node_id": node_id, "updated_at": r.get("updated_at", ""), "note_id": r.get("id")}

@app.delete("/api/nodes/{node_id}/user_notes")
async def delete_any_user_notes(node_id: int):
    node = get_engine().get_node(node_id)
    if not node:
        raise HTTPException(404, f"Node {node_id} not found")
    ok, ts = delete_node_note(node_id)
    return {"ok": ok, "node_id": node_id, "cleared_at": ts}

@app.get("/api/formulas/{fid}/nihai_notes")
def get_nihai_notes(fid: int):
    return {"fid": fid, "nihai_notes": get_engine().get_formula_nihai_notes(fid)}

@app.get("/api/herbs/{hid}/formulas")
def herb_formulas(hid: int):
    return get_engine().get_herb_formulas(hid)

@app.get("/api/herbs/{hid}/treats")
def herb_treats(hid: int):
    return get_engine().get_herb_treats(hid)

@app.get("/api/sources/{fid}")
def sources(fid: int):
    return get_engine().get_formula_sources(fid)

@app.get("/api/asktrees")
def list_asktrees():
    return get_engine().get_asktree_index()

@app.get("/api/asktrees/{symptom}")
def get_asktree(symptom: str):
    md = get_engine().get_asktree(symptom)
    if not md: raise HTTPException(404, f"Asktree '{symptom}' not found")
    return {"symptom": symptom, "markdown": md}

# ===== 智能问答 =====
@app.get("/api/ask")
def ask(q: str = Query(..., min_length=2), mode: str = Query("auto")):
    e = get_engine()
    result = {"query": q, "mode": mode}
    matches = e.search(q, limit=10)
    if not matches: return {"ok": False, "error": "No matches"}
    top = matches[0]
    ntype = top["type"]
    if mode == "auto":
        if ntype in ("SYMPTOM","DISEASE"): mode = "symptom_to_formula"
        elif ntype == "FORMULA": mode = "formula_to_symptoms"
        elif ntype == "HERB": mode = "herb_query"
        else: mode = "full_search"
    result["matched_type"] = ntype
    result["matched_name"] = top["name"]
    if mode == "symptom_to_formula":
        node = e.get_node(top["id"])
        if node:
            formulas = []
            for rel, items in node.get("neighbors",{}).items():
                if "TREATS" in rel or "INDICATES" in rel:
                    for item in items:
                        src = item.get("source", {})
                        if src and src["type"] == "FORMULA":
                            fn = e.get_node(src["id"])
                            fp = fn["properties"] if fn else {}
                            formulas.append({"id": src["id"], "name": src["name"],
                                "indications": str(fp.get("indications",""))[:250],
                                "effects": str(fp.get("effects",""))[:200],
                                "source": str(fp.get("source",""))})
            result["formulas"] = formulas[:15]
    elif mode == "formula_to_symptoms":
        node = e.get_node(top["id"])
        if node:
            p = node["properties"]
            result["formula"] = {"name": p.get("name",""),
                "indications": str(p.get("indications",""))[:500],
                "effects": str(p.get("effects",""))[:300],
                "source": str(p.get("source",""))}
            result["herbs"] = [h["name"] for h in e.get_formula_herbs(top["id"])]
            result["treats"] = [t["name"] for t in e.get_formula_treats(top["id"])]
    result["ok"] = True
    return result

# ===== 同义扩展 / 辨证诊断 =====
SYNONYM_EXPAND = {
    "恶寒": ["恶寒", "恶风"], "怕冷": ["恶寒", "恶风"],
    "身疼痛": ["身疼痛", "身疼"], "头疼": ["头痛"],
    "口渴": ["口渴", "渴"], "口干": ["渴"],
    "便秘": ["便秘", "不大便"], "失眠": ["失眠", "不得眠", "不寐"],
    "呕吐": ["呕吐", "呕"], "心烦": ["烦"], "烦躁": ["烦躁", "烦"],
}
SYMPTOM_ALIASES = {
    "喉咙有痰": "梅核气", "睡不着": "失眠", "拉肚子": "腹泻",
    "发烧": "发热", "怕冷": "恶寒",
}

def _expand_symptoms(raw):
    result = []
    for s in raw:
        if s in SYNONYM_EXPAND: result.extend(SYNONYM_EXPAND[s])
        else: result.append(s)
    return list(dict.fromkeys(result))

def _resolve_symptom(q):
    if q in SYMPTOM_ALIASES: return SYMPTOM_ALIASES[q]
    for alias, target in SYMPTOM_ALIASES.items():
        if alias in q: return target
    return q

def _token_match(symptom, text):
    if symptom in text: return True
    if len(symptom) <= 2: return False
    return any(symptom[i:i+2] in text for i in range(len(symptom)-1))

@app.get("/api/vector_search")
def vector_search(q: str = Query(..., min_length=2), top_k: int = Query(10, ge=1, le=20)):
    try:
        from tcm_vector import search as vs
        return {"ok": True, "query": q, "results": vs(q, top_k=top_k)}
    except Exception as e:
        return {"ok": False, "error": str(e)}

@app.get("/api/diagnose")
def diagnose(q: str = Query(..., min_length=2)):
    e = get_engine()
    result = {"query": q}
    raw = re.split(r'[，,、\s。；;]+', q.strip())
    raw = [s for s in raw if len(s) >= 2] or [q]
    result["symptoms_raw"] = raw
    groups = [SYNONYM_EXPAND.get(s, [s]) for s in raw]
    result["symptoms_expanded"] = list(set(t for g in groups for t in g))
    graph_fids = None
    text_fids = set()
    for sym in raw:
        resolved = _resolve_symptom(sym)
        matches = e.search(resolved, limit=5) or e.search(sym, limit=5)
        s_fids = set()
        for m in matches:
            node = e.get_node(m["id"])
            if not node: continue
            for rel, items in node.get("neighbors",{}).items():
                if "TREATS" not in rel and "INDICATES" not in rel: continue
                for item in items:
                    src = item.get("source", {})
                    if src and src["type"] == "FORMULA": s_fids.add(src["id"])
        # 多症状取交集；用 None 区分「还没开始」和「交集已经是空集」
        if graph_fids is None: graph_fids = set(s_fids)
        else: graph_fids &= s_fids
    if graph_fids is None: graph_fids = set()
    for fid, node in e.nodes.items():
        if node.get("type") != "FORMULA": continue
        ind = str(node["properties"].get("indications",""))
        if not ind: continue
        hit = True
        for grp in groups:
            if not any(_token_match(t, ind) for t in grp): hit = False; break
        if hit: text_fids.add(fid)
    all_fids = graph_fids | text_fids
    result["graph_count"] = len(graph_fids)
    result["text_count"] = len(text_fids)
    result["matched_formula_count"] = len(all_fids)
    priority_sources = {"伤寒论": 0, "金匮要略": 1, "医宗金鉴": 2}
    def sort_key(fid):
        src = str(e.nodes.get(fid, {}).get("properties", {}).get("source", ""))
        in_both = 0 if fid in graph_fids and fid in text_fids else 1
        return (in_both, priority_sources.get(src, 99))
    formulas = []
    for fid in sorted(all_fids, key=sort_key)[:15]:
        node = e.get_node(fid)
        if not node: continue
        p = node["properties"]
        formulas.append({
            "id": fid, "name": p.get("name",""),
            "indications": str(p.get("indications",""))[:500],
            "effects": str(p.get("effects",""))[:300],
            "source": str(p.get("source","")),
            "category": str(p.get("category","")),
            "herbs": [h["name"] for h in e.get_formula_herbs(fid)],
            "original_texts": e.get_formula_sources(fid),
        })
    result["formulas"] = formulas
    return {"ok": True, **result}

# ===== 辨证报告 (Hermes 风格) v1.2 =====

_consult_engine = None

def _get_consult():
    global _consult_engine
    if _consult_engine is None:
        from consultation_engine import ConsultationEngine
        _consult_engine = ConsultationEngine()
    return _consult_engine

@app.get("/api/consult")
def consult(q: str = Query(..., min_length=2, description="症状描述"),
            fmt: str = Query("markdown", description="markdown 或 json")):
    from consultation_engine import render_report
    e = _get_consult()
    result = e.consult(q)
    if fmt == "json":
        return result
    return {"ok": result.get("ok", False), "query": q, "report": render_report(result)}

# ===== Static =====
STATIC = os.environ.get("STATIC_DIR") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
if os.path.isdir(STATIC):
    app.mount("/assets", StaticFiles(directory=os.path.join(STATIC, "assets")), name="assets")

    @app.get("/editor", include_in_schema=False)
    async def editor_redirect():
        """/editor 快捷入口 → 编辑管理页"""
        from fastapi.responses import RedirectResponse
        return RedirectResponse("/editor.html")

    @app.get("/{fp:path}")
    async def serve(fp=""):
        # 未注册的 /api/* 必须是 404，不能回落成 SPA 的 index.html
        if fp == "api" or fp.startswith("api/"):
            raise HTTPException(404, "Not Found")
        root = os.path.realpath(STATIC)
        p = os.path.realpath(os.path.join(root, fp)) if fp else os.path.join(root, "index.html")
        try:
            inside = os.path.commonpath([root, p]) == root
        except ValueError:
            inside = False
        if inside and os.path.isfile(p):
            # no-cache：避免浏览器启发式缓存旧页面（编辑功能迭代频繁）
            return FileResponse(p, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
        return FileResponse(os.path.join(root, "index.html"),
                            headers={"Cache-Control": "no-cache, no-store, must-revalidate"})

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=18901)
