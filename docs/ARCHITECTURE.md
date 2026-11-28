# 架构说明

## 一、数据模型

### 图谱库 `kg.db`

```sql
graph_nodes(id TEXT PK,          -- node-<entity_id>
            entity_id INTEGER,
            label TEXT,          -- FORMULA / HERB / SYMPTOM / ACUPOINT / SYNDROME / DISEASE / CASE / MERIDIAN
            properties TEXT,     -- JSON：name/text/source/indications/composition/usage/provenance...
            source_layer TEXT,
            created_at, updated_at, user_notes)

graph_edges(id, from_node, to_node, relation TEXT, properties TEXT, confidence REAL, created_at)
-- relation 例：CONTAINS（方→药）/ USED_HERB / TREATS（方→证）/ POINTS_TO（症→穴）

classics_chunks(id, source, filename, content)   -- 原文块（与 corpus 同步的一份）
```

> 约定：图谱库只增不改（有 SQLite 触发器拦截 UPDATE/DELETE），批级回滚靠删除批次而非改行。

### 原文库 `corpus.db`

```sql
tcm_classics(id INTEGER PK, source TEXT, filename TEXT, content TEXT)
tcm_classics_fts(content) USING fts5(tokenize='trigram', content='tcm_classics', content_rowid='id')
```

`cid` = `tcm_classics.id`，每条引用都带它，能逐字回查。

### 条目库 `formula_index.db`

```sql
books(book PK, dynasty, author, chars, entries, mentions, mode, src)
entries(book, formula, formula_norm, entry_type, indications, composition,
        composition_json, usage, raw, char_start, confidence)
mentions(book, formula_norm, sentence, ...)
```

`entry_type`：`entry`（方书条目）/ `note`（加减附注）/ `xref`（互见）。

### 笔记库 `notes.db`

```sql
notes(id, node_id, node_name, node_type, title, body_md, tags, visibility, author, created_at, updated_at)
note_versions(id, note_id, title, body_md, tags, visibility, changed_at, change_note)
notes_fts(title, body_md, tags) USING fts5(tokenize='trigram', content='notes')
```

## 二、请求路径

```
浏览器 → /（SPA）
        → /query.html（数据查询页）
             → /api/query/formula-books?name=  → formula_index.db（各书条目）+ kg.db（图谱卡）
             → /api/query/search?q=            → corpus.db（原文命中）
             → /api/query/doc?cid=             → corpus.db（原文块）
             → /api/notes?node_id=             → notes.db
```

## 三、性能要点

- 检索用 `GLOB` 做简繁变体匹配（`桂` → `[桂桂]`），避免 FTS 分词的繁简问题；
- 条目查询命中 `(book, formula_norm)` 索引；
- 原文块 ≤ 600 字左右，避免一次返回巨块（历史遗留的大块书见 DATA_PIPELINE 的已知问题）。

## 四、只读设计

- 所有 SQLite 连接 `mode=ro`（写接口除外）；
- 图谱库有触发器拦截 UPDATE/DELETE；
- 笔记写接口受 `LOCAL_WRITE` 控制，公开发布时设 `LOCAL_WRITE=0`。
