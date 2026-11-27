# Xiaoming21 · 中医知识图谱

> 一个**非盈利、免费**的中医知识图谱与原文检索项目。
> 声明三件套（非盈利 / 版权归属 / 免责）见 [NOTICE.md](NOTICE.md)。
> 目的只有一个：让更多人能查到可靠的方证、原文与出处，减少误治。
>
> ⚠️ 本项目仅供学习研究，**不构成诊疗建议**，不能替代执业医师。详见 [DISCLAIMER.md](DISCLAIMER.md)。

---

## 这是什么

三层数据，一个查询页：

| 层 | 内容 | 说明 |
|:---|:---|:---|
| 图谱层 | 方剂 / 药材 / 症状 / 穴位 / 证型 / 医案 | 节点 + 有向关系，存 SQLite（`graph_nodes` / `graph_edges`） |
| 原文层 | 古籍与讲稿原文块 | 每块可逐字回查，带出处文件名与 cid |
| 条目层 | 按书切出的方剂条目 | 方名 / 主治 / 组成 / 用法，按书对照 |

配上「数据查询」页：查一个方（如「桂枝汤」），能同时看到

- 这个方在**每部书里怎么描述**（组成、剂量、主治、用法），而不是一堆关键词命中；
- 原文关键词命中（可点开原文，带 cid 回查）；
- 可选的方剂卡（图谱里的结构化信息）。

## 快速开始

### 方式 A：用仓库自带的示例数据（clone 即可跑）

```bash
git clone https://github.com/kcleechrise/Xiaoming21.git
cd Xiaoming21
pip install -r requirements.txt
python -m app.run_app --sample     # 或：set SAMPLE=1 && python app/run_app.py
# 打开 http://127.0.0.1:18902/
```

示例数据在 `data_sample/`（约 61 MB）：图谱 4,398 节点 / 51,607 边，原文 3 部公版古籍，
条目 2 部书 2,401 条。查询、各书对照、笔记都能用，只是书目少。

### 方式 B：下载完整数据包（推荐）

完整库不随 git 仓库分发（体积约 1.4 GB），放在 **Releases**：

```bash
# 在仓库 Releases 页下载 kg.db / corpus.db / formula_index.db
# 放进 data/ 目录后：
python app/run_app.py
```

| 文件 | 大小 | 内容 |
|:---|--:|:---|
| `kg.db` | ~99 MB | 图谱 4,398 节点 / 51,607 边 |
| `corpus.db` | ~983 MB | 原文 201,039 块（含全文索引） |
| `formula_index.db` | ~285 MB | 条目 179,580 条 |

### 方式 C：自己构建完整数据

```bash
pip install -r requirements.txt

# 1) 构建数据（见 docs/DATA_PIPELINE.md）
#    或从 Releases 下载后放进 data/

# 2) 建笔记库（可选）
python notes/init_notes.py

# 3) 启动
python app/run_app.py          # 默认 http://127.0.0.1:18902
# 或 Windows 双击 start.bat
```

## 目录结构

```
Xiaoming21/
├─ app/
│  ├─ run_app.py         启动器（读环境变量，指向 data/）
│  ├─ tcm_server.py      SPA 路由 + 图谱 API
│  ├─ tcm_engine.py      图谱引擎（SQLite 读取、邻域查询）
│  ├─ editor_api.py      编辑 API（本地使用）
│  ├─ classics_api.py    数据查询 API（原文 / 条目 / 各书对照）
│  ├─ notes_api.py       笔记 API（独立库）
│  └─ server.py          轻量只读版（只有 query.html + 4 个接口）
├─ static/               前端（SPA 打包产物 + 查询页 + 编辑器）
├─ notes/init_notes.py   笔记库初始化
├─ build_corpus_compat.py 从原始语料库抽取原文层
├─ data/                 数据库（不入库，见 data/README.md）
└─ docs/                 架构 / 数据管线 / 笔记 API 文档
```

## 主要接口（全部只读，除笔记写接口）

| 接口 | 说明 |
|:---|:---|
| `GET /api/stats` | 节点 / 边 / 原文块统计 |
| `GET /api/nodes?type=FORMULA&limit=50` | 按类型列节点 |
| `GET /api/nodes/{id}` | 节点详情（含邻域） |
| `GET /api/query/search?q=桂枝汤` | 原文检索（简繁不敏感） |
| `GET /api/query/formula-books?name=桂枝汤` | **各书如何描述**（条目级对照） |
| `GET /api/query/doc?cid=123` | 取某块原文 |
| `GET /api/notes?node_id=node-44242` | 某节点下的笔记 |
| `POST /api/notes` | 新建笔记（`LOCAL_WRITE=0` 时禁用） |

详见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

## 笔记与图谱分离

个人笔记**不写进图谱库**，单独存 `notes.db`：

- 一个节点可挂多篇笔记，带标签、时间、公开/私有；
- 修改自动存旧版本（`note_versions`），删错可查；
- 发布时只带 `visibility=1` 的笔记；设 `LOCAL_WRITE=0` 可让整站只读。

详见 [docs/NOTES_API.md](docs/NOTES_API.md)。

## 数据来源与版权

- 古籍原文：公版古籍的公开数字化文本；
- 倪海厦相关内容（讲稿、医案、方剂笔记）：**版权归其权利人**，本项目仅作学习引用并标注出处，权利人有异议即下线（见 [COPYRIGHT.md](COPYRIGHT.md)）；
- 已脱敏：库内手机号/邮箱统一替换为「〔联系方式已隐去〕」。

**注意：本仓库不包含任何数据库文件**（体积与版权原因），只提供代码、文档与构建脚本。

## 参与

- 发现方剂错挂、原文错字：请开 issue，附「书名 / 篇名 / 原文片段」；
- 提交代码：见 [CONTRIBUTING.md](CONTRIBUTING.md)；
- 版权异议：见 [COPYRIGHT.md](COPYRIGHT.md)，7 日内处理。

## 许可

- 代码：MIT（见 [LICENSE](LICENSE)）
- 数据与文档：见 [DATA_LICENSE.md](DATA_LICENSE.md)

---

**如果你或家人正在生病：请去医院。本项目帮不了急症。**
