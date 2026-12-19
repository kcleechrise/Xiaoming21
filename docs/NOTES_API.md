# 笔记 API

笔记与图谱分离，独立库 `notes.db`（默认 `data/notes.db`，可用 `TCM_NOTES_DB` 覆盖）。所有入口——数据查询页「我的笔记」、`/formulas` 等页面的节点笔记、编辑器——都写这一张 `notes` 表。

## 数据表

```sql
notes(id, node_id, node_name, node_type, title, body_md, tags, visibility, author, created_at, updated_at)
note_versions(id, note_id, title, body_md, tags, visibility, changed_at, change_note)
notes_fts(title, body_md, tags)   -- trigram
```

`visibility`：`0` 私有 / `1` 公开。

## 接口

| 方法 | 路径 | 说明 |
|:---|:---|:---|
| GET | `/api/notes/meta` | 库状态、总数、公开数、是否可写 |
| GET | `/api/notes?node_id=&visibility=&limit=` | 列表 |
| GET | `/api/notes/search?q=` | 全文检索（2 字词自动回退 LIKE） |
| GET | `/api/notes/{id}` | 单篇 |
| GET | `/api/notes/{id}/versions` | 历史版本 |
| POST | `/api/notes` | 新建 |
| PUT | `/api/notes/{id}` | 修改（自动存旧版） |
| DELETE | `/api/notes/{id}` | 删除（先存快照） |

写接口在 `LOCAL_WRITE=0` 时返回 403。

## 建库

```bash
python notes/init_notes.py
```


## 节点笔记（/formulas 等页面）

`/formulas` 页面里编辑的笔记不再写图谱库 `graph_nodes.user_notes`，统一存进 `notes.db` 的 `notes` 表；图谱库保持只读（append-only）。

- `GET/POST /api/formulas/{fid}/user_notes`：读写该节点最新一条笔记（空字符串等于删除）
- `GET/POST/DELETE /api/nodes/{node_id}/user_notes`：同上，通用节点
- 编辑器的 `user_notes` 字段也走同一张表

节点在表里的 `node_id` 是 `node-<entity_id>`（如 `node-27857`），`node_name` 取节点名，`node_type` 是节点类型。

老数据迁移（把图谱库 `graph_nodes.user_notes` 搬进 `notes` 表，幂等）：

```bash
python scripts/migrate_user_notes.py            # 预览
python scripts/migrate_user_notes.py --apply    # 执行
```

## 页面

`/query.html` 底部「我的笔记」：查方后自动按该节点过滤；「+ 写一条」展开表单。

## 发布

```bash
set LOCAL_WRITE=0      # 只读
# 只导公开笔记（待实现 export_notes.py）
```
