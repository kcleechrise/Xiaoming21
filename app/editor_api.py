# -*- coding: utf-8 -*-
"""
TCM Knowledge Graph — 编辑 API 模块 (editor_api.py)

为中医知识图谱提供「编辑已有内容」能力：
  - 更新节点属性（properties 合并/替换）、节点类型 label、用户笔记 user_notes
  - 更新边属性（properties 合并/替换）、关系类型 relation、置信度 confidence、端点
  - 编辑审计日志（edit_log 表）：每次写操作记录 old/new，可回滚
  - POST /api/editor/reload：写库后重载引擎内存索引（编辑即时生效）

设计约束（用户确认）：
  - 仅修改已有内容（不开放新建/删除节点与边）
  - 每次编辑自动审计 + 旧值备份，支持逐条回滚

注册方式：在 tcm_server.py 中调用 register_editor_api(app)
"""
import json
import os
import sqlite3

from fastapi import FastAPI, HTTPException, Query
from tcm_engine import get_engine, TCM_DB
from notes_api import get_node_note, save_node_note, _write_enabled

# === 审计表 ===
_EDIT_LOG_DDL = """
CREATE TABLE IF NOT EXISTS edit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    target_type TEXT NOT NULL,      -- NODE | EDGE
    target_id TEXT NOT NULL,        -- 节点 entity_id 或 边 id
    action TEXT NOT NULL,           -- update_props / update_label / update_notes / update_relation / update_confidence / update_endpoint / undo
    field TEXT DEFAULT '',          -- 变更字段（人类可读）
    old_value TEXT,                 -- 变更前 JSON（整条 old 状态）
    new_value TEXT,                 -- 变更后 JSON
    undone INTEGER DEFAULT 0,       -- 是否已被回滚
    undo_of INTEGER DEFAULT NULL    -- 若本条是 undo 操作，指向被回滚的日志 id
)
"""


def _conn():
    conn = sqlite3.connect(TCM_DB)
    conn.row_factory = sqlite3.Row
    conn.execute(_EDIT_LOG_DDL)
    return conn


def _norm_node_id(node_id):
    """接受 26029 或 node-26029 两种形态，返回 DB 中的 id 与 entity_id"""
    s = str(node_id)
    if s.startswith('node-'):
        return s, s.replace('node-', '')
    return 'node-' + s, s


def _log(target_type, target_id, action, field, old_value, new_value, undo_of=None):
    conn = _conn()
    conn.execute(
        "INSERT INTO edit_log (target_type, target_id, action, field, old_value, new_value, undo_of) "
        "VALUES (?,?,?,?,?,?,?)",
        (target_type, target_id, action, field,
         json.dumps(old_value, ensure_ascii=False) if old_value is not None else None,
         json.dumps(new_value, ensure_ascii=False) if new_value is not None else None,
         undo_of))
    conn.commit()
    row = conn.execute("SELECT last_insert_rowid() AS rid").fetchone()
    conn.close()
    return row['rid']


def _mark_undone(log_id, undo_log_id):
    conn = _conn()
    conn.execute("UPDATE edit_log SET undone=1, undo_of=? WHERE id=?", (undo_log_id, log_id))
    conn.commit()
    conn.close()


# ============ 节点 ============

def _update_node(node_id, body: dict):
    """更新节点。body 支持：
      properties: {...}  — 合并更新（dict）
      properties_replace: {...} — 整体替换
      label: "HERB"      — 改类型
      user_notes: "..."  — 改用户笔记
    """
    if not _write_enabled():
        raise HTTPException(403, "本服务为只读模式（LOCAL_WRITE=0）")
    if not isinstance(body, dict):
        raise HTTPException(400, "请求体必须是 JSON 对象")
    if 'label' in body and (not isinstance(body['label'], str) or not body['label'].strip()):
        raise HTTPException(400, "label 必须是非空字符串")
    for k in ('properties', 'properties_replace'):
        if k in body and not isinstance(body[k], dict):
            raise HTTPException(400, f"{k} 必须是对象")
    if 'user_notes' in body and not isinstance(body['user_notes'], str):
        raise HTTPException(400, "user_notes 必须是字符串")
    row_id, entity_id = _norm_node_id(node_id)
    conn = _conn()
    row = conn.execute(
        "SELECT id, entity_id, label, properties, user_notes FROM graph_nodes WHERE id=? OR entity_id=?",
        (row_id, entity_id)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, f"节点不存在: {node_id}")

    old_props = json.loads(row['properties']) if row['properties'] else {}
    new_props = dict(old_props)

    if 'properties' in body and isinstance(body['properties'], dict):
        new_props.update(body['properties'])
    if 'properties_replace' in body and isinstance(body['properties_replace'], dict):
        new_props = dict(body['properties_replace'])

    new_label = body.get('label', row['label'])
    old_notes = (get_node_note(entity_id) or {}).get('user_notes', '')
    new_notes = body.get('user_notes', old_notes)

    if new_props != old_props or new_label != row['label']:
        conn.execute(
            "UPDATE graph_nodes SET properties=?, label=?, updated_at=datetime('now') "
            "WHERE id=?",
            (json.dumps(new_props, ensure_ascii=False), new_label, row['id']))
        conn.commit()
    conn.close()

    if new_notes != old_notes:
        props = new_props or {}
        save_node_note(entity_id, new_notes, node_name=str(props.get('name', '')), node_type=new_label)

    changed_fields = []
    if new_props != old_props:
        changed_fields.append('properties')
    if new_label != row['label']:
        changed_fields.append('label')
    if new_notes != old_notes:
        changed_fields.append('user_notes')

    log_id = _log('NODE', entity_id, 'update',
                  ','.join(changed_fields),
                  {'label': row['label'], 'properties': old_props, 'user_notes': old_notes},
                  {'label': new_label, 'properties': new_props, 'user_notes': new_notes})

    get_engine().reload()
    return {'ok': True, 'log_id': log_id, 'node_id': entity_id,
            'changed': changed_fields, 'updated_at': 'now'}


# ============ 边 ============

def _get_edge(conn, edge_id):
    return conn.execute("SELECT * FROM graph_edges WHERE id=?", (edge_id,)).fetchone()


def _update_edge(edge_id, body: dict):
    """更新边。body 支持：
      properties: {...}          — 合并更新
      properties_replace: {...}  — 整体替换
      relation: "TREATS"         — 改关系类型
      confidence: 0.9            — 改置信度
      from_node / to_node        — 改端点（需为 node-xxx 或数字）
    """
    if not _write_enabled():
        raise HTTPException(403, "本服务为只读模式（LOCAL_WRITE=0）")
    if not isinstance(body, dict):
        raise HTTPException(400, "请求体必须是 JSON 对象")
    for k in ('properties', 'properties_replace'):
        if k in body and not isinstance(body[k], dict):
            raise HTTPException(400, f"{k} 必须是对象")
    if 'relation' in body and (not isinstance(body['relation'], str) or not body['relation'].strip()):
        raise HTTPException(400, "relation 必须是非空字符串")
    conn = _conn()
    row = _get_edge(conn, edge_id)
    if not row:
        conn.close()
        raise HTTPException(404, f"边不存在: {edge_id}")

    old_props = json.loads(row['properties']) if row['properties'] else {}
    new_props = dict(old_props)
    if 'properties' in body:
        new_props.update(body['properties'])
    if 'properties_replace' in body:
        new_props = dict(body['properties_replace'])

    new_relation = body.get('relation', row['relation'])
    try:
        new_conf = float(body.get('confidence', row['confidence']))
    except (TypeError, ValueError):
        conn.close()
        raise HTTPException(400, "confidence 必须是数字")

    # 端点规范化：接受数字或 node-xxx
    def _norm_endpoint(v, label):
        s = str(v)
        eid = s[5:] if s.startswith('node-') else s
        row2 = conn.execute("SELECT id FROM graph_nodes WHERE entity_id=? OR id=?", (eid, 'node-' + eid)).fetchone()
        if not row2:
            conn.close()
            raise HTTPException(404, f"{label} 节点不存在: {v}")
        return row2['id']

    new_from = _norm_endpoint(body.get('from_node', row['from_node']), 'from_node')
    new_to = _norm_endpoint(body.get('to_node', row['to_node']), 'to_node')

    changed = []
    if new_props != old_props:
        changed.append('properties')
    if new_relation != row['relation']:
        changed.append('relation')
    try:
        old_conf = float(row['confidence'])
    except (TypeError, ValueError):
        old_conf = 0.0
    if new_conf != old_conf:
        changed.append('confidence')
    if new_from != row['from_node'] or new_to != row['to_node']:
        changed.append('endpoints')

    props_json = json.dumps(new_props, ensure_ascii=False)
    conn.execute(
        "UPDATE graph_edges SET properties=?, relation=?, confidence=?, from_node=?, to_node=? WHERE id=?",
        (props_json, new_relation, new_conf, new_from, new_to, edge_id))
    conn.commit()
    conn.close()

    log_id = _log('EDGE', str(edge_id), 'update', ','.join(changed),
                  {'from_node': row['from_node'], 'to_node': row['to_node'],
                   'relation': row['relation'], 'confidence': row['confidence'], 'properties': old_props},
                  {'from_node': new_from, 'to_node': new_to,
                   'relation': new_relation, 'confidence': new_conf, 'properties': new_props})

    get_engine().reload()
    return {'ok': True, 'log_id': log_id, 'edge_id': edge_id, 'changed': changed}


# ============ 回滚 ============

def _undo(log_id):
    """回滚一条编辑日志：把该条记录的 old_value 状态写回。"""
    if not _write_enabled():
        raise HTTPException(403, "本服务为只读模式（LOCAL_WRITE=0）")
    conn = _conn()
    row = conn.execute("SELECT * FROM edit_log WHERE id=?", (log_id,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, f"日志不存在: {log_id}")
    if row['undone']:
        conn.close()
        raise HTTPException(400, f"该编辑已被回滚（undo_of={row['undo_of']}），不可重复回滚")
    if row['action'] == 'undo':
        conn.close()
        raise HTTPException(400, "不能回滚一条 undo 记录本身")

    old = json.loads(row['old_value']) if row['old_value'] else {}
    target_type = row['target_type']
    target_id = row['target_id']

    if target_type == 'NODE':
        row_id, entity_id = _norm_node_id(target_id)
        nrow = conn.execute("SELECT * FROM graph_nodes WHERE id=? OR entity_id=?", (row_id, entity_id)).fetchone()
        if not nrow:
            conn.close()
            raise HTTPException(404, f"回滚目标节点不存在: {target_id}")
        cur_notes = (get_node_note(entity_id) or {}).get('user_notes', '')
        old_state = {
            'label': nrow['label'],
            'properties': json.loads(nrow['properties'] or '{}'),
            'user_notes': cur_notes,
        }
        restored_notes = old.get('user_notes', cur_notes)
        if old.get('label', nrow['label']) != nrow['label'] or old.get('properties', {}) != old_state['properties']:
            conn.execute(
                "UPDATE graph_nodes SET label=?, properties=?, updated_at=datetime('now') WHERE id=?",
                (old.get('label', nrow['label']),
                 json.dumps(old.get('properties', {}), ensure_ascii=False),
                 nrow['id']))
            conn.commit()
        conn.close()
        if restored_notes != cur_notes:
            save_node_note(entity_id, restored_notes,
                           node_name=str((old.get('properties') or {}).get('name', '')),
                           node_type=old.get('label', nrow['label']))
        undo_log = _log('NODE', entity_id, 'undo', 'rollback', old_state, old, undo_of=log_id)
    elif target_type == 'EDGE':
        erow = _get_edge(conn, target_id)
        if not erow:
            conn.close()
            raise HTTPException(404, f"回滚目标边不存在: {target_id}")
        old_state = {
            'from_node': erow['from_node'],
            'to_node': erow['to_node'],
            'relation': erow['relation'],
            'confidence': erow['confidence'],
            'properties': json.loads(erow['properties'] or '{}'),
        }
        conn.execute(
            "UPDATE graph_edges SET from_node=?, to_node=?, relation=?, confidence=?, properties=? WHERE id=?",
            (old.get('from_node', erow['from_node']),
             old.get('to_node', erow['to_node']),
             old.get('relation', erow['relation']),
             old.get('confidence', erow['confidence']),
             json.dumps(old.get('properties', {}), ensure_ascii=False),
             erow['id']))
        conn.commit()
        conn.close()
        undo_log = _log('EDGE', target_id, 'undo', 'rollback', old_state, old, undo_of=log_id)
    else:
        conn.close()
        raise HTTPException(400, f"未知目标类型: {target_type}")

    _mark_undone(log_id, undo_log)
    conn.close()

    get_engine().reload()
    return {'ok': True, 'undone_log': log_id, 'undo_log': undo_log}


# ============ 注册 ============

def register_editor_api(app: FastAPI):
    """在 tcm_server.py 中调用，注册全部编辑端点。"""

    @app.get("/api/editor/nodes")
    def editor_list_nodes(
        type: str = Query("", description="节点类型，空=全部"),
        search: str = Query("", description="名称/文本模糊搜索"),
        limit: int = Query(100, ge=1, le=500),
        offset: int = Query(0, ge=0),
    ):
        """节点列表（编辑用，返回 id/type/name 摘要）"""
        conn = _conn()
        sql = "SELECT id, entity_id, label, properties FROM graph_nodes"
        conds, args = [], []
        if type:
            conds.append("label=?")
            args.append(type)
        if search:
            conds.append("(properties LIKE ? OR entity_id LIKE ?)")
            args.append(f'%{search}%')
            args.append(f'%{search}%')
        if conds:
            sql += " WHERE " + " AND ".join(conds)
        sql += " ORDER BY label, entity_id LIMIT ? OFFSET ?"
        args += [limit, offset]
        rows = conn.execute(sql, args).fetchall()
        total = conn.execute(
            "SELECT COUNT(*) c FROM graph_nodes" + (" WHERE " + " AND ".join(conds) if conds else ""),
            args[:-2] if conds else []).fetchone()['c']
        conn.close()
        nodes = []
        for r in rows:
            p = json.loads(r['properties']) if r['properties'] else {}
            nodes.append({
                'id': r['entity_id'] or r['id'].replace('node-', ''),
                'db_id': r['id'],
                'type': r['label'],
                'name': p.get('name', '') or p.get('text', ''),
                'summary': (p.get('indications') or p.get('effects') or p.get('text') or '')[:80],
            })
        return {'ok': True, 'total': total, 'nodes': nodes}

    @app.get("/api/editor/nodes/{node_id}")
    def editor_get_node(node_id: str):
        """节点完整数据（properties 全量 JSON，供编辑表单加载）"""
        row_id, entity_id = _norm_node_id(node_id)
        conn = _conn()
        row = conn.execute(
            "SELECT * FROM graph_nodes WHERE id=? OR entity_id=?", (row_id, entity_id)).fetchone()
        conn.close()
        if not row:
            raise HTTPException(404, f"节点不存在: {node_id}")
        return {
            'ok': True,
            'node': {
                'id': row['entity_id'] or row['id'].replace('node-', ''),
                'db_id': row['id'],
                'type': row['label'],
                'properties': json.loads(row['properties']) if row['properties'] else {},
                'user_notes': (get_node_note(row['entity_id'] or row['id']) or {}).get('user_notes', ''),
                'source_layer': row['source_layer'],
                'created_at': row['created_at'],
                'updated_at': row['updated_at'],
            }
        }

    @app.put("/api/editor/nodes/{node_id}")
    def editor_update_node(node_id: str, body: dict):
        return _update_node(node_id, body)

    @app.get("/api/editor/edges")
    def editor_list_edges(
        relation: str = Query("", description="关系类型，空=全部"),
        limit: int = Query(100, ge=1, le=500),
        offset: int = Query(0, ge=0),
    ):
        """边列表（编辑用）"""
        conn = _conn()
        sql = "SELECT id, from_node, to_node, relation, confidence, properties FROM graph_edges"
        conds, args = [], []
        if relation:
            conds.append("relation=?")
            args.append(relation)
        if conds:
            sql += " WHERE " + " AND ".join(conds)
        sql += " ORDER BY id LIMIT ? OFFSET ?"
        args += [limit, offset]
        rows = conn.execute(sql, args).fetchall()
        total = conn.execute(
            "SELECT COUNT(*) c FROM graph_edges" + (" WHERE " + " AND ".join(conds) if conds else ""),
            args[:-2] if conds else []).fetchone()['c']
        conn.close()
        edges = []
        for r in rows:
            edges.append({
                'id': r['id'],
                'from': r['from_node'],
                'to': r['to_node'],
                'relation': r['relation'],
                'confidence': r['confidence'],
                'properties': json.loads(r['properties']) if r['properties'] else {},
            })
        return {'ok': True, 'total': total, 'edges': edges}

    @app.get("/api/editor/edges/{edge_id}")
    def editor_get_edge(edge_id: int):
        conn = _conn()
        row = _get_edge(conn, edge_id)
        conn.close()
        if not row:
            raise HTTPException(404, f"边不存在: {edge_id}")
        return {
            'ok': True,
            'edge': {
                'id': row['id'],
                'from': row['from_node'],
                'to': row['to_node'],
                'relation': row['relation'],
                'confidence': row['confidence'],
                'properties': json.loads(row['properties']) if row['properties'] else {},
                'created_at': row['created_at'],
            }
        }

    @app.put("/api/editor/edges/{edge_id}")
    def editor_update_edge(edge_id: int, body: dict):
        return _update_edge(edge_id, body)

    @app.get("/api/editor/logs")
    def editor_logs(limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
        """编辑审计日志"""
        conn = _conn()
        rows = conn.execute(
            "SELECT * FROM edit_log ORDER BY id DESC LIMIT ? OFFSET ?", (limit, offset)).fetchall()
        conn.close()
        logs = []
        for r in rows:
            logs.append({
                'id': r['id'],
                'ts': r['ts'],
                'target_type': r['target_type'],
                'target_id': r['target_id'],
                'action': r['action'],
                'field': r['field'],
                'old_value': json.loads(r['old_value']) if r['old_value'] else None,
                'new_value': json.loads(r['new_value']) if r['new_value'] else None,
                'undone': r['undone'],
                'undo_of': r['undo_of'],
            })
        return {'ok': True, 'logs': logs}

    @app.post("/api/editor/undo/{log_id}")
    def editor_undo(log_id: int):
        return _undo(log_id)

    @app.post("/api/editor/reload")
    def editor_reload():
        """重载引擎内存索引（一般编辑后自动调用，此端点供手动使用）"""
        s = get_engine().reload()
        return {'ok': True, 'stats': s}

    @app.get("/api/editor/types")
    def editor_types():
        """节点类型与关系类型清单（编辑页下拉用）"""
        conn = _conn()
        ntypes = [r['label'] for r in conn.execute(
            "SELECT label, COUNT(*) c FROM graph_nodes GROUP BY label ORDER BY c DESC")]
        rtypes = [r['relation'] for r in conn.execute(
            "SELECT relation, COUNT(*) c FROM graph_edges GROUP BY relation ORDER BY c DESC")]
        conn.close()
        return {'ok': True, 'node_types': ntypes, 'relation_types': rtypes}
