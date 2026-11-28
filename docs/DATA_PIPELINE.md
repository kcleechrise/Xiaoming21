# 数据构建

仓库不带数据库。要从零构建，按下面顺序。

## 一、准备语料

需要两样东西：

1. **原文语料**：一个 SQLite，含表
   `tcm_classics(id INTEGER PK, source TEXT, filename TEXT, content TEXT)`；
2. **图谱与条目**：可由你自己的抽取脚本生成（见下）。

## 二、生成原文层 `corpus.db`

```bash
python build_corpus_compat.py
# 默认从 J:\mingcode-rs\data\memory.db 抽 tcm_classics → data/corpus.db
# 改路径：修改脚本顶部 SRC / DST，或加 --src/--dst 参数（当前为常量）
```

产物：`data/corpus.db`（`tcm_classics` + trigram FTS），约 1 GB / 20 万块。

## 三、生成图谱 `kg.db`

图谱节点/边的最小结构见 `docs/ARCHITECTURE.md`。抽取规则（本项目使用）：

- 方剂名必须词边界命中（前字为虚词或非汉字）；
- 组成必须在方名后局部窗口内（首味药 ≤30 字、≥60% 药味在 300 字内）；
- 组成截断在「用法标记」与「下一方名」处；
- 名实一致：含药名的方（如「麻黄汤」）必须在组成中出现该药；
- 书级体例判定：条目数少或组成率低的书按「医话」处理，不产节点。

## 四、生成条目 `formula_index.db`

按书切条目：`entries`（方名/主治/组成/用法）+ `mentions`（论述句）。抽取后建议抽样 100 条人工核对，
「组成串到下一方」「漏君药」是最常见的两类错误。

## 五、示例数据集（仓库自带）

```bash
python build_sample_data.py --out data_sample
# 产出：data_sample/kg.db（48.8 MB）+ corpus.db（8.7 MB）+ formula_index.db（3.2 MB）
# 启动：python app/run_app.py --sample
```

示例数据 = 全部图谱节点/边 + 3 部公版古籍原文 + 这 3 部书的条目。

## 六、最小可运行数据集（自建）

不想构建全量？可以做一个小库：

1. 从语料挑 3–5 部书（如伤寒论、金匮要略、神农本草经）；
2. 只对这几部书跑原文抽取与条目抽取；
3. 图谱只放这几部书里抽出的方 → 得到 <50 MB 的演示库。

## 六、已知问题

- 密集体例类书（一段连排多首方）切分仍可能串方，抽样需加密；
- 极长段落书（无空行）会生成超大块（最大 18 万字），影响检索定位——重建时建议按句切分、上限 600 字。
