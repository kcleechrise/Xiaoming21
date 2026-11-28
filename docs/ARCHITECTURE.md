架构

数据放在四个库里，彼此不锁死。

kg.db 是图谱。graph_nodes 存节点，字段有 id、entity_id、label、properties、source_layer、时间戳、user_notes。properties 是 JSON，装名字、主治、组成、用法、出处这些。label 分方剂、药材、症状、穴位、证型、疾病、医案、经络。graph_edges 存边，from_node、to_node、relation、properties、confidence。常见的 relation 有 CONTAINS（方到药）、USED_HERB、TREATS（方到证）、POINTS_TO（症状到穴位）。classics_chunks 另存一份原文块。

图谱库只增不改。SQLite 里挂了触发器，UPDATE 和 DELETE 会被拦下来；要回滚就按批次删，不是改某一行。

corpus.db 是原文层。

    tcm_classics(id 主键, source, filename, content)
    tcm_classics_fts 是 fts5，trigram 分词，挂在 tcm_classics 上

cid 就是 tcm_classics.id。每条引用都带它，能逐字回查，这是整个项目的地基。

formula_index.db 是条目层。books 记书，entries 记切出来的方，字段有方名、归一后的方名、条目类型、主治、组成、用法、置信度；mentions 记论述句。entry_type 分三种：entry 是方书条目，note 是加减附注，xref 是互见。

notes.db 是笔记，单独放。notes 存正文，note_versions 存旧版，notes_fts 做全文检索。跟图谱分开是为了发布时能只带公开笔记，也为了写笔记不动图谱。

请求大概这么走。浏览器打开首页，拿到的是 SPA。数据查询页会同时问三个接口：formula-books 查条目层和图谱，search 查原文，doc 取某一块原文；笔记走 notes 那几个接口。

性能上有两个做法值得记。检索用 GLOB 做简繁变体匹配，比如「桂」写成 [桂桂]，比 FTS 分词稳；原文块按 600 字左右切，避免一次返回巨块。

只读是这个项目的前提。数据库连接都用 mode=ro，能写的只有笔记接口，而且 LOCAL_WRITE=0 一设就全关。
