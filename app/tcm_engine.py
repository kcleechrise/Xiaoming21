'''
TCM Knowledge Graph Engine - memory index + query
Data source: tcm-kg.db (SQLite) with JSON fallback
'''
import json, os, re, sqlite3
from typing import Optional
from collections import defaultdict

# === 数据源配置 ===
# 优先: 环境变量 TCM_DB_PATH -> ./tcm-kg.db
# 降级: TCM_DATA_DIR -> ./data/kg/nodes/ + relations/ (旧 JSON)
TCM_DB = os.environ.get('TCM_DB_PATH', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tcm-kg.db'))
TCM_DATA = os.environ.get('TCM_DATA_DIR', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data'))


class TCMEngine:
    def __init__(self):
        self.nodes = {}           # id -> {id, type, labels, properties}
        self.nodes_by_type = defaultdict(list)
        self.nodes_by_name = defaultdict(list)
        self.edges = []           # [{id, type, start_id, end_id, properties}]
        self.edges_by_type = defaultdict(list)
        self.outgoing = defaultdict(list)
        self.incoming = defaultdict(list)
        self._loaded = False

    def load(self):
        """尝试从 tcm-kg.db 加载，失败则回退到 JSON 文件"""
        if os.path.exists(TCM_DB):
            try:
                return self._load_from_db()
            except Exception as e:
                print(f"[WARN] tcm-kg.db 加载失败: {e}，回退到 JSON")
        return self._load_from_json()

    def reload(self):
        """从 DB 完全重新加载（编辑 API 写库后调用，保证内存索引与库一致）。
        先在临时引擎里加载成功，再整体替换；加载失败时保留旧索引。"""
        fresh = TCMEngine()
        fresh.load()
        self.nodes = fresh.nodes
        self.nodes_by_type = fresh.nodes_by_type
        self.nodes_by_name = fresh.nodes_by_name
        self.edges = fresh.edges
        self.edges_by_type = fresh.edges_by_type
        self.outgoing = fresh.outgoing
        self.incoming = fresh.incoming
        self.formula_sources = getattr(fresh, 'formula_sources', {})
        self._loaded = fresh._loaded
        return self.stats()

    def _load_from_db(self):
        """从 tcm-kg.db SQLite 加载 (FUSION schema)"""
        conn = sqlite3.connect(TCM_DB)
        conn.row_factory = sqlite3.Row

        # === 节点 ===
        cur = conn.execute("SELECT id, entity_id, label, properties FROM graph_nodes")
        for row in cur:
            nid = int(row['entity_id']) if row['entity_id'] and row['entity_id'].isdigit() else row['entity_id']
            if not nid:
                continue
            props = json.loads(row['properties']) if row['properties'] else {}
            # _labels 存储全部标签（跨类型节点用），label 列为主标签
            all_labels = props.pop('_labels', [row['label']])

            node = {
                'id': nid,
                'type': row['label'],
                'labels': all_labels,
                'properties': props
            }
            self.nodes[nid] = node
            # 仅按主标签注册到类型索引（避免跨类型污染列表查询）
            self.nodes_by_type[row['label']].append(nid)
            name = props.get('name', '')
            if name:
                self.nodes_by_name[name].append(nid)

        # === 边 ===
        cur = conn.execute("SELECT from_node, to_node, relation, properties FROM graph_edges")
        for row in cur:
            start_id = int(row['from_node'].replace('node-', ''))
            end_id = int(row['to_node'].replace('node-', ''))
            props = json.loads(row['properties']) if row['properties'] else {}

            edge = {
                'id': len(self.edges),
                'type': row['relation'],
                'start_id': start_id,
                'end_id': end_id,
                'properties': props
            }
            idx = len(self.edges)
            self.edges.append(edge)
            self.edges_by_type[row['relation']].append(idx)
            self.outgoing[start_id].append(idx)
            self.incoming[end_id].append(idx)

        conn.close()
        self._loaded = True
        self._load_formula_sources()
        return self.stats()

    def _load_from_json(self):
        """原始 JSON 文件加载（回退方案）"""
        nodes_dir = os.path.join(TCM_DATA, 'kg', 'nodes')
        rels_dir = os.path.join(TCM_DATA, 'kg', 'relations')

        if not os.path.isdir(nodes_dir):
            raise RuntimeError(f"节点目录不存在: {nodes_dir}")

        for fname in sorted(os.listdir(nodes_dir)):
            if not fname.endswith('.json'):
                continue
            node_type = fname.replace('.json', '')
            data = json.load(open(os.path.join(nodes_dir, fname), encoding='utf-8'))
            for item in data:
                nid = item['id']
                node = {
                    'id': nid,
                    'type': node_type,
                    'labels': item.get('labels', [node_type]),
                    'properties': item.get('properties', {})
                }
                self.nodes[nid] = node
                self.nodes_by_type[node_type].append(nid)
                name = node['properties'].get('name', '')
                if name:
                    self.nodes_by_name[name].append(nid)

        for fname in sorted(os.listdir(rels_dir)):
            if not fname.endswith('.json'):
                continue
            rel_type = fname.replace('.json', '')
            data = json.load(open(os.path.join(rels_dir, fname), encoding='utf-8'))
            for item in data:
                edge = {
                    'id': len(self.edges),
                    'type': rel_type,
                    'start_id': item['start_id'],
                    'end_id': item['end_id'],
                    'properties': item.get('properties', {})
                }
                idx = len(self.edges)
                self.edges.append(edge)
                self.edges_by_type[rel_type].append(idx)
                self.outgoing[item['start_id']].append(idx)
                self.incoming[item['end_id']].append(idx)

        self._loaded = True
        self._load_formula_sources()
        return self.stats()

    def _load_formula_sources(self):
        from pathlib import Path
        src_path = Path(TCM_DATA) / 'formula_sources.json'
        self.formula_sources = {}
        if src_path.exists():
            try:
                self.formula_sources = json.load(open(src_path, encoding='utf-8'))
            except:
                pass

    def stats(self):
        nt = {t: len(ids) for t, ids in self.nodes_by_type.items() if len(ids) > 0}
        return {
            'total_nodes': len(self.nodes),
            'total_edges': len(self.edges),
            'node_types': nt,
            'edge_types': {t: len(idxs) for t, idxs in self.edges_by_type.items()}
        }

    def get_node(self, node_id):
        n = self.nodes.get(node_id)
        if not n:
            return None
        return {
            'id': n['id'],
            'type': n['type'],
            'labels': n['labels'],
            'properties': n['properties'],
            'neighbors': self._get_neighbors(node_id)
        }

    def _get_neighbors(self, node_id):
        result = defaultdict(list)
        for eidx in self.outgoing[node_id]:
            e = self.edges[eidx]
            target = self.nodes.get(e['end_id'])
            if target:
                result[e['type']].append({
                    'direction': 'out',
                    'edge_id': e['id'],
                    'edge_props': e['properties'],
                    'target': self._node_summary(target)
                })
        for eidx in self.incoming[node_id]:
            e = self.edges[eidx]
            source = self.nodes.get(e['start_id'])
            if source:
                key = e['type'] + '_reverse'
                result[key].append({
                    'direction': 'in',
                    'edge_id': e['id'],
                    'edge_props': e['properties'],
                    'source': self._node_summary(source)
                })
        return {k: v for k, v in result.items()}

    def _node_summary(self, node):
        p = node['properties']
        display_name = p.get('name', '') or p.get('text', '') or p.get('type', '') or p.get('level', '') or ('#' + str(node['id']))
        return {
            'id': node['id'],
            'type': node['type'],
            'name': display_name,
            'name_en': display_name,
            'text': p.get('text', p.get('name', ''))
        }

    def list_nodes(self, node_type, search='', limit=100):
        ids = self.nodes_by_type.get(node_type.upper(), [])
        results = []
        for nid in ids:
            n = self.nodes[nid]
            if search:
                name = n['properties'].get('name', '')
                text = n['properties'].get('text', '')
                if search.lower() not in name.lower() and search.lower() not in text.lower():
                    continue
            results.append(self._node_summary(n))
            if len(results) >= limit:
                break
        return results

    def search(self, query, limit=50):
        q = (query or '').strip().lower()
        if not q:
            return []
        results = []
        for nid, node in self.nodes.items():
            props = node['properties']
            name = props.get('name', '') or ''
            text = props.get('text', '') or ''
            if not isinstance(name, str): name = str(name)
            if not isinstance(text, str): text = str(text)
            if q in name.lower() or q in text.lower():
                results.append({
                    'id': node['id'],
                    'type': node['type'],
                    'name': name,
                    'text': text,
                    'match_field': 'name' if q in name.lower() else 'text'
                })
        results.sort(key=lambda r: (0 if r['name'].lower() == q else 1,
                                     0 if r['match_field'] == 'name' else 1, r['name']))
        return results[:limit]

    def get_formula_herbs(self, formula_id):
        herbs = []
        for eidx in self.outgoing.get(formula_id, []):
            e = self.edges[eidx]
            if e['type'] == 'CONTAINS':
                target = self.nodes.get(e['end_id'])
                if target and target.get('type') == 'HERB':
                    herbs.append({**self._node_summary(target), 'edge_props': e['properties']})
        return herbs

    def get_herb_formulas(self, herb_id):
        formulas = []
        for eidx in self.incoming.get(herb_id, []):
            e = self.edges[eidx]
            if e['type'] == 'CONTAINS':
                source = self.nodes.get(e['start_id'])
                if source and any('FORMULA' in lbl for lbl in source.get('labels', [])):
                    formulas.append({**self._node_summary(source), 'edge_props': e['properties']})
        return formulas

    def get_herb_treats(self, herb_id):
        treats = []
        for eidx in self.outgoing.get(herb_id, []):
            e = self.edges[eidx]
            if e['type'] in ('TREATS', 'POTENTIALLY_TREATS'):
                target = self.nodes.get(e['end_id'])
                if target:
                    treats.append({
                        **self._node_summary(target),
                        'rel_type': e['type'],
                        'confidence': e['properties'].get('confidence', 0.5)
                    })
        return treats

    def get_formula_treats(self, formula_id):
        treats = []
        for eidx in self.outgoing.get(formula_id, []):
            e = self.edges[eidx]
            if e['type'] in ('TREATS', 'INDICATES'):
                target = self.nodes.get(e['end_id'])
                if target:
                    treats.append({**self._node_summary(target), 'rel_type': e['type']})
        return treats

    def get_formula_sources(self, formula_id):
        entries = self.formula_sources.get(str(formula_id), [])
        return [{
            'source': e['source'],
            'original_text': str(e.get('original_text', ''))[:3000],
        } for e in entries]

    def _get_db_write_conn(self):
        """Re-open DB for writes (load() closes its read connection)."""
        return sqlite3.connect(TCM_DB)

    def get_formula_user_notes(self, formula_id):
        """Read user_notes column from graph_nodes."""
        conn = self._get_db_write_conn()
        cur = conn.execute(
            "SELECT user_notes FROM graph_nodes WHERE entity_id = ?",
            (str(formula_id),)
        )
        row = cur.fetchone()
        conn.close()
        return row[0] if row else ''

    def set_formula_user_notes(self, formula_id, notes):
        """Save user_notes to graph_nodes."""
        conn = self._get_db_write_conn()
        conn.execute(
            "UPDATE graph_nodes SET user_notes = ?, updated_at = datetime('now') WHERE entity_id = ?",
            (notes, str(formula_id))
        )
        conn.commit()
        affected = conn.total_changes
        conn.close()
        return affected > 0

    # ===== 通用用户笔记（发布制：带发布时间，可二次编辑/删除） =====
    def get_node_user_notes_full(self, node_id):
        """读取用户笔记 + 发布时间（user_notes_updated_at 列）"""
        conn = self._get_db_write_conn()
        try:
            cur = conn.execute(
                "SELECT user_notes, user_notes_updated_at FROM graph_nodes WHERE entity_id = ?",
                (str(node_id),)
            )
            row = cur.fetchone()
        finally:
            conn.close()
        if not row:
            return None
        return {'user_notes': row[0] or '', 'updated_at': row[1] or ''}

    def set_node_user_notes_full(self, node_id, notes):
        """保存/更新用户笔记，并刷新发布时间（datetime('now','localtime')）。
        返回 (ok, updated_at)；节点不存在时 ok=False。"""
        conn = self._get_db_write_conn()
        conn.execute(
            "UPDATE graph_nodes SET user_notes = ?, user_notes_updated_at = datetime('now','localtime'), "
            "updated_at = datetime('now') WHERE entity_id = ?",
            (notes, str(node_id))
        )
        conn.commit()
        affected = conn.total_changes
        conn.close()
        if not affected:
            return False, ''
        info = self.get_node_user_notes_full(node_id)
        return True, (info['updated_at'] if info else '')

    def delete_node_user_notes_full(self, node_id):
        """删除（清空）用户笔记，并刷新发布时间。返回 (ok, cleared_at)。"""
        return self.set_node_user_notes_full(node_id, '')

    @staticmethod
    def ensure_user_notes_column():
        """确保 graph_nodes 有 user_notes_updated_at 列（幂等，轻量 ALTER TABLE）"""
        conn = sqlite3.connect(TCM_DB)
        try:
            cols = [r[1] for r in conn.execute("PRAGMA table_info(graph_nodes)")]
            if 'user_notes_updated_at' not in cols:
                conn.execute(
                    "ALTER TABLE graph_nodes ADD COLUMN user_notes_updated_at TEXT")
                conn.commit()
        finally:
            conn.close()

    def get_formula_nihai_notes(self, formula_id):
        """Extract nihai_notes from properties JSON (set by data import)."""
        node = self.nodes.get(int(formula_id))
        if node:
            return node['properties'].get('nihai_notes', '')
        return ''

    def list_asktrees(self):
        idx_path = os.path.join(TCM_DATA, 'ask_tree', 'index.md')
        trees = []
        if os.path.exists(idx_path):
            with open(idx_path, encoding='utf-8') as f:
                content = f.read()
            for line in content.split('\n'):
                m = re.match(r'\|\s*\d+\s*\|\s*(.+?)\s*\|', line)
                if m:
                    name = m.group(1).strip()
                    if name and 'symptom' not in name.lower() and '---' not in name and '症状' not in name:
                        trees.append(name)
        return trees

    def get_asktree(self, symptom):
        path = os.path.join(TCM_DATA, 'ask_tree', symptom + '.md')
        if os.path.exists(path):
            with open(path, encoding='utf-8') as f:
                return f.read()
        return None

    def get_asktree_index(self):
        idx_path = os.path.join(TCM_DATA, 'ask_tree', 'index.md')
        result = []
        if os.path.exists(idx_path):
            with open(idx_path, encoding='utf-8') as f:
                content = f.read()
            for line in content.split('\n'):
                m = re.match(r'\|\s*(\d+)\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|', line)
                if m:
                    result.append({
                        'index': int(m.group(1)),
                        'name': m.group(2).strip(),
                        'direction': m.group(3).strip()
                    })
        return result


_engine = None

def get_engine():
    global _engine
    if _engine is None:
        _engine = TCMEngine()
        _engine.load()
    return _engine
