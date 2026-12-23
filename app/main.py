"""FastAPI 应用入口:提供配置、分库发现、跨库查询、进度、导出等接口。"""
from __future__ import annotations

import csv
import io
import os
import re
import threading
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .config import DEFAULT_CONFIG, load_config, save_config
from .db import discover_databases, test_connection
from .engine import create_job, get_job, register_job, run_job
from .safety import validate_sql

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

app = FastAPI(title="MySQL 分库跨库检索工具", version=__version__)


# ---------------------------------------------------------------------------
# 数据模型
# ---------------------------------------------------------------------------
class ConfigModel(BaseModel):
    host: str = "127.0.0.1"
    port: int = 3306
    user: str = ""
    password: str = ""
    charset: str = "utf8mb4"
    db_regex: str = DEFAULT_CONFIG["db_regex"]
    connect_timeout: int = 5
    read_timeout: int = 30
    concurrency: int = 15
    max_rows: int = 500


class QueryRequest(BaseModel):
    sql: str
    databases: List[str] = Field(default_factory=list)
    concurrency: Optional[int] = None
    max_rows: Optional[int] = None
    customer_sql: Optional[str] = None


# ---------------------------------------------------------------------------
# 页面与静态资源
# ---------------------------------------------------------------------------
@app.get("/", include_in_schema=False)
def index():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    path = os.path.join(STATIC_DIR, "favicon.ico")
    if os.path.exists(path):
        return FileResponse(path)
    return JSONResponse(status_code=204, content=None)


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# ---------------------------------------------------------------------------
# 配置相关
# ---------------------------------------------------------------------------
@app.get("/api/config")
def api_get_config():
    return load_config()


@app.post("/api/config")
def api_save_config(cfg: ConfigModel):
    return save_config(cfg.model_dump())


@app.post("/api/config/test")
def api_test_config(cfg: ConfigModel):
    ok, message = test_connection(cfg.model_dump())
    return {"ok": ok, "message": message}


# ---------------------------------------------------------------------------
# 分库发现
# ---------------------------------------------------------------------------
@app.get("/api/databases")
def api_databases(regex: Optional[str] = None):
    cfg = load_config()
    try:
        dbs = discover_databases(cfg, regex)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"发现分库失败:{type(exc).__name__}: {exc}")
    return {"count": len(dbs), "databases": dbs}


# ---------------------------------------------------------------------------
# 查询任务
# ---------------------------------------------------------------------------
@app.post("/api/query")
def api_query(req: QueryRequest):
    cfg = load_config()

    ok, message = validate_sql(req.sql)
    if not ok:
        raise HTTPException(status_code=400, detail=message)
    clean_sql = message

    if not req.databases:
        raise HTTPException(status_code=400, detail="请至少选择一个分库(可先点击“发现分库”)")

    # 校验分库名:必须是字符串且符合正则,避免注入
    pattern = re.compile(cfg.get("db_regex") or DEFAULT_CONFIG["db_regex"])
    bad = [d for d in req.databases if not isinstance(d, str) or not pattern.match(d)]
    if bad:
        raise HTTPException(status_code=400, detail=f"包含不合法的分库名:{bad[:5]}")

    customer_sql = None
    if req.customer_sql and req.customer_sql.strip():
        ok2, msg2 = validate_sql(req.customer_sql)
        if not ok2:
            raise HTTPException(status_code=400, detail=f"客户名称查询语句非法:{msg2}")
        customer_sql = msg2

    concurrency = max(1, min(64, int(req.concurrency or cfg["concurrency"])))
    max_rows = max(1, min(10000, int(req.max_rows or cfg["max_rows"])))

    job = create_job(
        sql=clean_sql,
        databases=list(req.databases),
        concurrency=concurrency,
        max_rows=max_rows,
        customer_sql=customer_sql,
    )
    register_job(job)

    thread = threading.Thread(target=run_job, args=(job, cfg), daemon=True)
    thread.start()

    return {"job_id": job.id, "total": job.total}


@app.get("/api/query/{job_id}")
def api_query_status(job_id: str):
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在或已过期")
    return job.snapshot()


@app.post("/api/query/{job_id}/cancel")
def api_query_cancel(job_id: str):
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在或已过期")
    job._cancel.set()
    job.message = "已请求取消"
    return {"ok": True}


@app.get("/api/query/{job_id}/export", response_class=PlainTextResponse)
def api_query_export(job_id: str):
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="任务不存在或已过期")

    snap = job.snapshot()
    ok_results = [r for r in snap["results"] if r.get("ok")]

    # 合并列(以首个成功结果为基准,并合并其他结果多出的列)
    columns: List[str] = []
    for r in ok_results:
        for c in r.get("columns", []):
            if c not in columns:
                columns.append(c)

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["数据库", "客户"] + columns)

    for r in ok_results:
        cust = r.get("customer") or ""
        for row in r.get("rows", []):
            mapped = dict(zip(r.get("columns", []), row))
            writer.writerow([r.get("database")] + [cust] + [mapped.get(c, "") for c in columns])

    csv_text = buffer.getvalue()
    # 加 BOM 便于 Excel 正确识别 UTF-8
    content = "\ufeff" + csv_text
    return PlainTextResponse(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="xquery_{job_id[:8]}.csv"'},
    )


@app.get("/api/health")
def api_health():
    return {"ok": True, "version": __version__}
