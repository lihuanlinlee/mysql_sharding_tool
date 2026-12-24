# MySQL 分库跨库检索工具

面向分库多租户系统（`intellect_box_1`、`intellect_box_2` … 500+ 个分库）的跨库检索小工具：**自动发现所有分库 → 一条 SQL 并发分发执行 → 汇总返回「数据库 / 客户 / 匹配数据」**，无需再一个个库登录查询。

> 基于 FastAPI + 原生 Web 前端（无构建、零前端依赖），全程只读。

## 系统截图

**首页 · 连接配置 + 跨库查询**

![首页：连接配置与跨库查询](docs/images/example1.png)

**查询范围、并发设置与执行**

![查询范围与执行](docs/images/example2.png)

**查询结果 · 汇总统计 + 分页表格 + 异常分库**

![查询结果：汇总统计与分页表格](docs/images/example3.png)

## 功能特性

- **自动发现分库**：读取 `information_schema.SCHEMATA`，按正则（默认 `^intellect_box_[0-9]+$`）自动识别全部 500+ 分库，无需手工维护库名
- **跨库 SQL 查询**：输入一条 SQL（表名无需带库名前缀），自动分发到所有 / 指定分库执行
- **并发执行**：线程池并发查询，默认 15，可调 1~64，每个线程复用一条连接
- **结果汇总**：合并展示「数据库 / 客户 / 字段…」，结果分页（每页 20 条），支持一键导出 CSV（带 BOM，Excel 可直接打开）
- **实时进度**：进度条 + 已完成分库数 + 耗时，可随时取消
- **灵活范围**：全部分库 / 编号范围（如 1~100）/ 手动勾选
- **异常隔离**：单个分库失败（库 / 表不存在、超时、权限不足）单独记录，不影响其他分库
- **只读保护**：仅允许单条 `SELECT` / `WITH` 语句，拒绝任何写 / 改 / 删操作

## 目录结构

```text
mysql_sharding_tool/
├── app/
│   ├── main.py        # FastAPI 接口（配置 / 发现 / 查询 / 进度 / 取消 / 导出）
│   ├── config.py      # 配置读写（config.json）
│   ├── db.py          # 连接与分库自动发现（information_schema）
│   ├── engine.py      # 多线程并发查询引擎 + 任务管理
│   ├── safety.py      # SQL 只读安全校验
│   └── static/        # Web 前端（index.html / style.css / app.js）
├── docs/
│   └── images/        # README 系统截图（example1~3.png）
├── run.py             # 启动入口
├── start.bat          # Windows 一键启动
├── requirements.txt
└── config.json        # 运行时生成（含数据库连接信息，已加入 .gitignore）
```

## 快速开始

### 环境要求

- Python 3.10+（推荐 3.12）
- MySQL 5.6+（已在 MySQL 5.7 上验证）
- 依赖：FastAPI / Uvicorn / PyMySQL

### 安装与启动

Windows 一键启动：**双击 `start.bat`**（自动打开浏览器，默认端口 **8001**）。

或手动执行：

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python.exe run.py --open      # 默认 http://127.0.0.1:8001
```

浏览器访问：<http://127.0.0.1:8001>

可选参数：`python run.py --host 0.0.0.0 --port 8001 --open`

## 使用步骤

1. **配置连接**：在「① 数据库连接配置」填写 MySQL 主机、端口、账号（**生产环境建议使用只读账号**），点击「保存配置」，可点「测试连接」验证。
2. **自动发现分库**：系统自动从 `information_schema` 发现所有符合正则的分库，并显示已发现数量。
3. **输入 SQL 并选择范围**：例如 `SELECT id, username FROM user WHERE type = 3;`（表名无需带库名前缀）；范围支持「全部分库 / 编号范围 / 手动勾选」；可设置并发数与最大返回行数。
   - 可选：「客户名称查询 SQL」会逐库执行并取首列首行（如 `SELECT name FROM company LIMIT 1`），结果中会多出「客户」列。
4. **查看进度**：进度条实时显示 `已完成 / 总数`，支持随时「取消查询」。
5. **查看结果 / 导出**：结果表分页展示（每页 20 条），可勾选「只显示有匹配的库」；异常分库折叠列出；点击「导出 CSV」下载完整结果。

## 安全约束

- 仅允许单条 `SELECT` / `WITH` 只读语句；拦截 `INSERT / UPDATE / DELETE / DROP / TRUNCATE / ALTER / CREATE / GRANT …`、多语句（中间分号）、`INTO OUTFILE` 等危险写法
- 每个查询额外包一层 `START TRANSACTION READ ONLY` 事务（版本不支持时自动降级）
- 连接超时、读取超时、最大返回行数（每个分库最多返回 `max_rows` 行）均可配置
- 单个分库失败不影响其他分库，失败原因在结果页单独列出
- 应用本身无登录鉴权，建议仅在本机或内网运行，不要直接暴露到公网

## 性能建议

- 并发数不是越高越好：建议从 **10~15** 起步，根据 MySQL CPU、磁盘 IO、连接数及业务高峰情况逐步调整
- 查询字段尽量建索引；`WHERE` 条件无索引时每个分库都会做全表扫描，500 库累计开销明显
- 最大返回行数用于「确认是否有匹配、在哪个库」，默认 500 足够；定位到库后再精确查询
- 建议使用只读账号，并避开业务高峰执行大批量查询

## 技术栈

- 后端：FastAPI + Uvicorn + PyMySQL
- 前端：原生 HTML / CSS / JavaScript（无需构建）
- 依赖见 `requirements.txt`
