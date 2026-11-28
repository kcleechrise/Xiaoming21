把你的 Agent 接上这套中医数据

前提

克隆项目、装依赖、把服务跑起来，三步：

    git clone https://github.com/kcleechrise/Xiaoming21.git
    cd Xiaoming21
    pip install -r requirements.txt
    python app/run_app.py --sample

看到 http://127.0.0.1:18902 能打开，就说明数据通了。要全量数据，把 Releases 里三个 db 放进 data/，用 python app/run_app.py。

装进 DSH

DSH 的技能目录是 ~/.dsh/skills。把仓库里那份查询说明拷过去就行：

    copy skills\05-中医数据查询.md %USERPROFILE%\.dsh\skills\tcm-query.md

Windows 上如果 %USERPROFILE% 没展开，直接写完整路径，例如 C:\Users\Administrator\.dsh\skills\tcm-query.md。

拷完在 DSH 里新开一个会话，技能列表里会多出 tcm-query。也可以在自己的 AGENTS.md 里加一行，让它默认走这份：

    中医数据查询统一走 ~/.dsh/skills/tcm-query.md，命令是 python scripts/query_api.py。

最小可跑的例子

你对 Agent 说这一句：

    查询中医资料，喉咙痛，发冷。

Agent 会做三件事。

第一，把口语换成术语：【喉咙痛】换成咽痛、咽中痛；【发冷】换成恶寒、畏寒。

第二，跑命令：

    python scripts/query_classics.py 咽痛 --classics --dedup --limit 5
    python scripts/query_classics.py 恶寒 --classics --dedup --limit 5
    python scripts/query_classics.py "少阴咽痛,咽中痛" --classics --dedup --limit 3
    python scripts/query_api.py formula 甘草汤
    python scripts/query_api.py formula 桔梗汤
    python scripts/query_api.py formula 半夏散及汤
    python scripts/query_api.py formula 麻黄汤

第三，把结果按「原文证据、各书对照、分歧」三块交给你，每条带 cid。

真实输出长这样（2026-11-28 实测，节选）：

    GLOB 命中 936 条 / 变体并集 936 条，本次显示 5 条  [TRUNCATED]
    原文命中 cid=45852：少阴病下利咽痛胸满心烦，猪肤汤主之
    原文命中 cid=12791：少阴病咽中伤，生疮，不能语言，声不出者，苦酒汤
    原文命中 cid=12813：伤寒的表证都有，恶寒怕冷，全身骨节酸痛

    《甘草汤》 图谱卡：伤寒论
      主治  少阴客热咽痛证。咽喉轻度红肿疼痛，不伴化脓及高热
      组成  甘草
    《桔梗汤》 图谱卡：伤寒论
      主治  少阴咽痛证及肺痈。咽痛有痰，咽部红肿不著
      组成  桔梗、甘草
    《半夏散及汤》 图谱卡：伤寒论
      主治  少阴客寒咽痛证。咽中痛而不红肿，痰涎清稀量多，遇寒加重，或伴恶寒
      组成  半夏、桂枝、甘草
    《麻黄汤》 图谱卡：伤寒论
      主治  外感风寒表实证。恶寒发热，头痛，身疼腰痛，无汗而喘

Agent 交付的时候要写清三件事：咽痛分寒热两路，寒的一路有半夏散及汤、麻黄汤，热的一路有甘草汤、桔梗汤；两路的分歧点在于咽喉红不红、有没有痰、有没有汗；具体是哪一路，要医师看舌脉。

常见问题

打不开页面。先看 data 目录里三个 db 在不在；再看 app.log。浏览器按 Ctrl+F5 强刷。

脚本报连不上。服务没起来，回去跑 python app/run_app.py --sample。

查不到。两个字的关键词走模糊匹配没问题，但要用对词。喉咙痛试咽痛、喉痛、咽中痛；发冷试恶寒、畏寒、寒战。

查到很多医案。加 --classics 排除诊疗日志和病案，只看教材、讲稿与古籍。

引用规矩

回答里引原文必须带 cid。没有 cid 的话不能当证据。

条目层是机器切的，可能错挂，引用前用 doc 看一眼原文。

图谱节点有来源字段，古籍、讲稿、碑方补录要分开说，别混成一句「书上说」。

不辨证、不开方、不推荐剂量。用户问「我该吃什么」，给他原文和分歧，让他去找医生。
