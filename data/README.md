data 目录

这里不放数据库，已经被 git 忽略。

需要三个库。

kg.db 是图谱，graph_nodes 和 graph_edges 两张表，另外有 classics_chunks 存原文块。

corpus.db 是原文层，tcm_classics 表加全文索引，用 python build_corpus_compat.py 生成。

formula_index.db 是条目，entries、mentions、books 三张表，切分脚本见 docs/DATA_PIPELINE.md。

三个文件放进来，python app/run_app.py 就能用。

完整数据也可以直接从 Releases 下，省得自己构建。仓库 data_sample 里是示例数据，三本公版古籍，拿 --sample 启动就行。
