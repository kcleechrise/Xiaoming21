# 笔记（user_notes）分离设计

> 背景：现在笔记是 `tcm-kg.db` 里 `graph_nodes.user_notes` 的一个字段（实测 0 行，尚未使用）。
> 目标：**笔记与图谱库分离**——图谱保持只读、可公开发布；笔记单独一库，可选择公开或私有。

---

## 一、为什么必须分离

| 问题 | 现状 | 分离后 |
|:---|:---|:---|
| 公开图谱时带出私人笔记 | 字段与节点同表，导出即泄露 | 笔记库单独，发布时可整库不带 |
| 笔记改动污染图谱 | 每次写笔记要改 `graph_nodes` | 图谱零写入 |
| 同一节点多篇笔记 | 单字段放不下、无版本 | 一节点多笔记、可带时间与标签 |
| 笔记要检索 | 只能 LIKE 节点字段 | 独立 FTS，支持全文 |
| 备份粒度 | 笔记与图谱一起备份（3GB） | 笔记库几十 MB，可频繁备份 |

---

## 二、库结构（`notes/notes.db`，独立 SQLite）

```sql
CREATE TABLE notes(
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  node_id     TEXT,              -- 如 node-44242；可空（独立随笔）
  node_name   TEXT,              -- 冗余存名字，节点被删也能读懂
  node_type   TEXT,              -- FORMULA / HERB / SYMPTOM …
  title       TEXT NOT NULL,
  body_md     TEXT NOT NULL,     -- Markdown 正文
  tags        TEXT,              -- 逗号分隔，如 "试药,桂枝汤,剂量"
  visibility  INTEGER DEFAULT 0, -- 0=私有 1=公开
  author      TEXT,              -- 笔记作者（多人协作时区分）
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL
);
CREATE INDEX idx_notes_node ON notes(node_id);
CREATE INDEX idx_notes_vis  ON notes(visibility);
CREATE VIRTUAL TABLE notes_fts USING fts5(title, body_md, content='notes', content_rowid='id');
-- 触发器同步 FTS（ai/ad/au 三个）
```

配套表：

```sql
CREATE TABLE note_versions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, note_id INTEGER, body_md TEXT,
  changed_at TEXT, change_note TEXT
);  -- 每次编辑留旧版，防止误删
```

---

## 三、与主库的关系

1. **主库不再写入笔记**：`graph_nodes.user_notes` 字段保留但停用（现在本来就全空），
   查询页读取时改从 `notes.db` 取；
2. **只读方**：图谱页按 `node_id` 查笔记，`visibility=1` 才显示；
3. **发布包**：默认只带 `visibility=1` 的笔记；私有笔记用 `--include-private` 才导出；
4. **不设外键**：笔记库独立，图谱节点被删不会级联丢笔记（用 `node_name` 兜底可读）。

---

## 四、接口（扩在 Xiaoming21 的 server.py）

| 接口 | 方法 | 说明 |
|:---|:---|:---|
| `/api/notes?node_id=node-44242` | GET | 该节点的公开笔记 |
| `/api/notes/search?q=试药` | GET | 全文检索（FTS） |
| `/api/notes/{id}` | GET | 单篇 |
| `/api/notes` | POST | **仅在本地版开放**（`LOCAL_WRITE=1` 时启用），公开部署禁写 |
| `/api/notes/{id}/versions` | GET | 历史版本 |

---

## 五、迁移步骤（现在可做，因为笔记是 0 行）

```bash
# 1) 建库
python notes/init_notes.py            # 建表 + FTS + 触发器
# 2) 导入已有笔记（若有 md 文件或 JSON）
python notes/import_notes.py --dir "我的笔记/" --visibility 1
# 3) 查询页接上
#    改 static/query.html：节点详情处增加「我的笔记」区块，调 /api/notes?node_id=
# 4) 发布时导出
python notes/export_notes.py --public-only --out publish/notes.jsonl
```

---

## 六、你的「试药笔记」建议字段

针对你写的亲身试药记录，建议在 `body_md` 里固定用这个模板（也便于以后结构化）：

```
## 对象
（自己/家人/他人，年龄性别体质）

## 症状与辨证
（主症、舌脉、六经/脏腑判断）

## 用方与剂量
（方名、每味药克数、煎法、服法）

## 反应时间线
（第 1 天 / 第 3 天 / 第 7 天：症状变化、不良反应）

## 结论与反思
（有效/无效/加減想法、下次会怎么改）

## 出处
（参考的条文：书名·篇名；关联节点：node-xxxx）
```

`tags` 建议：`试药`、方名、症状、剂量区间（如 `剂量-大`），以后可按标签聚合出「同类证的用药经验」。

---

## 七、安全与发布

- 笔记里若含**他人病案**，发布前须去标识化（姓名、日期、地点）；
- 试药记录涉及**剂量与不良反应**，公开时加提示：「个人经验，非普适剂量」；
- 私有笔记永不进发布包（脚本默认只导 `visibility=1`）。


---

## 八、落地状态（2026-11-27 已实现）

### 8.1 库位置与共享

- 库文件：`J:\worker\tcm\data\notes.db`（**18901 与 18902 共用同一个文件**，两边内容实时一致）
- 可用环境变量 `TCM_NOTES_DB` 覆盖；发布包建议另拷一份再用 `export_notes.py` 只导公开笔记。

### 8.2 已实现接口（两边都有）

| 接口 | 方法 | 说明 |
|:---|:---|:---|
| `/api/notes/meta` | GET | 库状态、总数、公开数、是否可写 |
| `/api/notes?node_id=&visibility=&limit=` | GET | 按节点/公开性列笔记 |
| `/api/notes/search?q=` | GET | 全文检索（FTS trigram；2 字词自动回退 LIKE） |
| `/api/notes/{id}` | GET | 单篇 |
| `/api/notes/{id}/versions` | GET | 历史版本 |
| `/api/notes` | POST | 新建（`LOCAL_WRITE=0` 时 403） |
| `/api/notes/{id}` | PUT | 修改（自动落版本快照） |
| `/api/notes/{id}` | DELETE | 删除（先落版本快照） |

### 8.3 页面入口

`数据查询`页（18901/18902 的 `/query.html`）底部新增「我的笔记」区块：

- 打开即列最近 20 条；查到某个方剂后自动按该方节点过滤；
- 右上「+ 写一条」展开表单（标题/正文/标签/公开勾选）；
- 点笔记弹出全文；保存后列表即时刷新。

### 8.4 只读发布模式

```bash
set LOCAL_WRITE=0
```
写接口全部 403，读接口照常——适合公开发布。

### 8.5 实测记录（2026-11-27）

18901 新建 → 18902 读取同一 id 成功；节点过滤 1 条；「试药」2 字词走 LIKE 命中；「桂枝汤」3 字词走 FTS 命中；PUT 后版本表 +1；DELETE 后库归零。
