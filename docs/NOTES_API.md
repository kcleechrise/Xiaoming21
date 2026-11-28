笔记接口

笔记跟图谱分开，单独一个库。默认在 tcm 数据目录下的 notes.db，可以用环境变量 TCM_NOTES_DB 指到别处。

表有三张。notes 存正文，字段有 node_id、node_name、node_type、title、body_md、tags、visibility、author 和时间。note_versions 存旧版，每次改都留一份。notes_fts 做全文检索，trigram 分词。

visibility 是 0 私有、1 公开。

接口这些：

/api/notes/meta 看库的状态，总数、公开数、能不能写。

/api/notes?node_id=&visibility=&limit= 列笔记，按节点或者按公开性过滤。

/api/notes/search?q= 全文检索。两个字也能搜，会退回 LIKE。

/api/notes/{id} 看单篇。加 /versions 看历史版本。

POST /api/notes 新建，PUT /api/notes/{id} 修改，DELETE 删除。改和删都会先存一份旧版。

写接口在 LOCAL_WRITE=0 的时候返回 403，读接口不受影响。

建库一条命令：

    python notes/init_notes.py

页面上，数据查询页底部有「我的笔记」。查了一首方，笔记会自动按那首方过滤；右上角「写一条」展开表单。

发布的时候设 LOCAL_WRITE=0 就是只读站。
