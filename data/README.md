# data/ 说明

本目录**不存放数据库文件**（已 .gitignore）。

需要三个库：

| 文件 | 用途 | 来源 |
|:---|:---|:---|
| `kg.db` | 图谱（graph_nodes / graph_edges / classics_chunks） | 由你自己的语料构建 |
| `corpus.db` | 原文层（tcm_classics + FTS） | `python build_corpus_compat.py` 从语料库抽取 |
| `formula_index.db` | 方剂条目（entries / mentions / books） | 由条目抽取脚本生成（见 docs/DATA_PIPELINE.md） |

放置后启动 `python app/run_app.py` 即可。

需要样例数据？见 docs/DATA_PIPELINE.md「最小可运行数据集」。

## 完整数据从哪来

- **Releases 页**（v0.2.0-data）：下载 `kg.db` / `corpus.db` / `formula_index.db` 放进本目录；
- 或按 `docs/DATA_PIPELINE.md` 自建；
- 仓库 `data_sample/` 是示例数据（3 部书），可用 `--sample` 直接跑。
