"""跨库并发查询引擎与任务管理。

- 每个分库一个查询任务,使用线程池并发执行。
- 单个分库失败(库不存在/表不存在/超时等)不会影响其他分库。
- 支持取消、进度统计、结果汇总。
- 每个线程复用一条连接(thread-local),通过 select_db 切换目标库。
"""
from __future__ import annotations

import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, List, Optional

from .config import load_config
from .db import make_conn


# ---------------------------------------------------------------------------
# 任务对象
# ---------------------------------------------------------------------------
class Job:
    def __init__(
        self,
        sql: str,
        databases: List[str],
        concurrency: int,
        max_rows: int,
        customer_sql: Optional[str] = None,
    ):
        self.id = uuid.uuid4().hex
        self.sql = sql
        self.customer_sql = customer_sql or None
        self.databases = databases
        self.concurrency = concurrency
        self.max_rows = max_rows

        self.status = "pending"  # pending / running / done / cancelled / error
        self.total = len(databases)
        self.completed = 0
        self.results: List[Dict[str, Any]] = []
        self.message = ""

        self.created_at = time.time()
        self.started_at: Optional[float] = None
        self.finished_at: Optional[float] = None

        self._cancel = threading.Event()
        self._lock = threading.Lock()

    def add_result(self, result: Dict[str, Any]) -> None:
        with self._lock:
            self.results.append(result)
            self.completed += 1

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            results = list(self.results)
            completed = self.completed

        results.sort(key=lambda r: _db_sort_key(r.get("database", "")))

        ok = [r for r in results if r.get("ok")]
        fail = [r for r in results if not r.get("ok")]
        total_rows = sum(int(r.get("count", 0)) for r in ok)

        now = self.finished_at or time.time()
        elapsed = round((now - (self.started_at or self.created_at)) * 1000)

        return {
            "id": self.id,
            "status": self.status,
            "sql": self.sql,
            "customer_sql": self.customer_sql,
            "total": self.total,
            "completed": completed,
            "elapsed_ms": elapsed,
            "databases": self.databases,
            "results": results,
            "message": self.message,
            "summary": {
                "success": len(ok),
                "failed": len(fail),
                "matched_databases": len([r for r in ok if r.get("count", 0) > 0]),
                "total_rows": total_rows,
            },
        }


def _db_sort_key(name: str):
    import re

    m = re.search(r"[0-9]+$", name or "")
    return (int(m.group()) if m else 10 ** 12, name or "")


# ---------------------------------------------------------------------------
# 任务注册表
# ---------------------------------------------------------------------------
_jobs: Dict[str, Job] = {}
_registry_lock = threading.Lock()
_MAX_KEEP_JOBS = 50


def register_job(job: Job) -> None:
    with _registry_lock:
        _jobs[job.id] = job
        # 简单清理:保留最近 N 个
        if len(_jobs) > _MAX_KEEP_JOBS:
            ordered = sorted(_jobs.values(), key=lambda j: j.created_at)
            for stale in ordered[: len(_jobs) - _MAX_KEEP_JOBS]:
                _jobs.pop(stale.id, None)


def get_job(job_id: str) -> Optional[Job]:
    with _registry_lock:
        return _jobs.get(job_id)


# ---------------------------------------------------------------------------
# 执行逻辑
# ---------------------------------------------------------------------------
def _run_one(
    local: threading.local,
    cfg: Dict[str, Any],
    job: Job,
    database: str,
) -> Optional[Dict[str, Any]]:
    """在指定分库执行查询。取消时返回 None。"""
    if job._cancel.is_set():
        return None

    t0 = time.time()
    conn = None
    try:
        conn = getattr(local, "conn", None)
        if conn is None:
            conn = make_conn(cfg)
            local.conn = conn

        conn.select_db(database)

        cur = conn.cursor()
        try:
            # 强约束:只读事务(MySQL 5.6 起支持)
            try:
                cur.execute("START TRANSACTION READ ONLY")
            except Exception:  # noqa: BLE001  个别环境不支持时降级
                pass

            try:
                cur.execute(job.sql)
                columns = [d[0] for d in cur.description] if cur.description else []
                rows = cur.fetchmany(job.max_rows) if columns else []
                truncated = bool(columns) and len(rows) >= job.max_rows
            finally:
                try:
                    conn.rollback()
                except Exception:  # noqa: BLE001
                    pass
        finally:
            try:
                cur.close()
            except Exception:  # noqa: BLE001
                pass

        # 可选的客户名称查询
        customer = None
        if job.customer_sql:
            try:
                cur2 = conn.cursor()
                try:
                    try:
                        cur2.execute("START TRANSACTION READ ONLY")
                    except Exception:  # noqa: BLE001
                        pass
                    cur2.execute(job.customer_sql)
                    row = cur2.fetchone()
                    if row:
                        customer = row[0]
                finally:
                    try:
                        conn.rollback()
                    except Exception:  # noqa: BLE001
                        pass
                    try:
                        cur2.close()
                    except Exception:  # noqa: BLE001
                        pass
            except Exception:  # noqa: BLE001
                customer = None

        return {
            "database": database,
            "ok": True,
            "columns": columns,
            "rows": [list(r) for r in rows],
            "count": len(rows),
            "truncated": truncated,
            "customer": customer,
            "elapsed_ms": int((time.time() - t0) * 1000),
        }
    except Exception as exc:  # noqa: BLE001
        # 连接可能已处于脏状态,主动丢弃以便下次重建
        try:
            if conn is not None:
                conn.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            local.conn = None
        except Exception:  # noqa: BLE001
            pass
        return {
            "database": database,
            "ok": False,
            "columns": [],
            "rows": [],
            "count": 0,
            "truncated": False,
            "customer": None,
            "error": f"{type(exc).__name__}: {exc}",
            "elapsed_ms": int((time.time() - t0) * 1000),
        }


def run_job(job: Job, cfg: Dict[str, Any] | None = None) -> None:
    """驱动整个任务的执行(应在独立线程中调用)。"""
    cfg = cfg or load_config()
    job.status = "running"
    job.started_at = time.time()

    local = threading.local()

    def _worker(db: str) -> Optional[Dict[str, Any]]:
        try:
            return _run_one(local, cfg, job, db)
        finally:
            pass

    try:
        with ThreadPoolExecutor(max_workers=job.concurrency, thread_name_prefix="xquery") as executor:
            futures = [executor.submit(_worker, db) for db in job.databases]
            for future in as_completed(futures):
                result = future.result()
                if result is not None:
                    job.add_result(result)
    except Exception as exc:  # noqa: BLE001
        job.status = "error"
        job.message = f"{type(exc).__name__}: {exc}"
    finally:
        # 回收各线程连接
        try:
            conn = getattr(local, "conn", None)
            if conn is not None:
                conn.close()
        except Exception:  # noqa: BLE001
            pass
        if job.status != "error":
            job.status = "cancelled" if job._cancel.is_set() else "done"
        job.finished_at = time.time()


def create_job(
    sql: str,
    databases: List[str],
    concurrency: int,
    max_rows: int,
    customer_sql: Optional[str] = None,
) -> Job:
    """校验 SQL 后创建任务对象(需再调用 register_job 并在线程中 run_job)。"""
    return Job(
        sql=sql,
        databases=databases,
        concurrency=concurrency,
        max_rows=max_rows,
        customer_sql=customer_sql,
    )
