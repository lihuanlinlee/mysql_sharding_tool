基于 **FastAPI + 原生 Web 前端**的跨库检索小工具：自动发现分库、跨库 SQL 查询、并发执行、结果汇总、查询进度、范围选择、异常记录、全程只读。

### 目录结构
```
mysql_sharding_tool/
├── app/
│   ├── main.py        # FastAPI 接口(配置/发现/查询/进度/取消/导出)
│   ├── config.py      # 配置读写(config.json)
│   ├── db.py          # 连接与分库自动发现(information_schema)
│   ├── engine.py      # 多线程并发查询引擎 + 任务管理
│   ├── safety.py      # SQL 只读安全校验
│   └── static/        # Web 前端(index.html / style.css / app.js)
├── run.py             # 启动入口
├── start.bat          # Windows 一键启动
├── requirements.txt
└── .venv/             # 虚拟环境(基于 D:\python_env 的 CPython 3.12.14)
```

### 启动
- Windows：双击 `start.bat`（自动打开浏览器）
- 或命令行：`.\.venv\Scripts\python.exe run.py --open`
- 默认访问地址：http://127.0.0.1:8000

### 使用步骤
1. “① 数据库连接配置”填写 MySQL 地址/端口/账号（**生产环境建议只读账号**），保存后可“测试连接”。
2. 自动从 `information_schema` 发现所有符合正则的分库（默认 `^intellect_box_[0-9]+$`）。
3. “② 跨库查询”输入 SQL（表名无需带库名前缀，如 `SELECT id, username FROM user WHERE type = 3;`），选择范围（全部 / 编号范围 / 手动勾选），设置并发数与最大返回行数，点“开始查询”。
4. 进度条实时显示已完成分库数；结果按“数据库 / 客户 / 字段…”汇总展示，异常分库单独列出，可一键“导出 CSV”。

### 安全约束
- 仅允许单条 `SELECT` / `WITH` 只读语句，拦截 `INSERT/UPDATE/DELETE/DROP/TRUNCATE/ALTER…`、多语句、`INTO OUTFILE` 等危险写法。
- 每个查询额外包一层 `READ ONLY` 事务；连接层设置连接超时与读取超时；结果按“最大返回行数”截断。
- 单个分库失败（库/表不存在、超时、权限不足）不影响其他分库查询。

### 依赖
FastAPI / Uvicorn / PyMySQL（见 `requirements.txt`）。
