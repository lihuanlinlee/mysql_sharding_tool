"""MySQL 连接与分库发现。"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

import pymysql

from .config import load_config


def make_conn(cfg: Dict[str, Any], database: str | None = None):
    """按配置创建一个 pymysql 连接。

    使用 autocommit=True 降低事务复杂度;实际查询还会额外套一层
    READ ONLY 事务作为强约束。
    """
    return pymysql.connect(
        host=cfg["host"],
        port=int(cfg["port"]),
        user=cfg["user"],
        password=cfg["password"],
        charset=cfg.get("charset", "utf8mb4"),
        connect_timeout=int(cfg.get("connect_timeout", 5)),
        read_timeout=int(cfg.get("read_timeout", 30)),
        autocommit=True,
        database=database,
        cursorclass=pymysql.cursors.Cursor,
    )


def test_connection(cfg: Dict[str, Any]) -> Tuple[bool, str]:
    """测试连接,返回 (是否成功, 信息)。"""
    conn = None
    try:
        conn = make_conn(cfg)
        with conn.cursor() as cur:
            cur.execute("SELECT VERSION()")
            version = cur.fetchone()
        return True, f"连接成功,MySQL 版本:{version[0] if version else '未知'}"
    except Exception as exc:  # noqa: BLE001
        return False, f"连接失败:{type(exc).__name__}: {exc}"
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass


def _sort_key(name: str) -> Tuple[int, str]:
    """按名称结尾的数字排序,便于按编号顺序展示。"""
    m = re.search(r"[0-9]+$", name)
    return (int(m.group()) if m else 10 ** 12, name)


def discover_databases(cfg: Dict[str, Any] | None = None, regex: str | None = None) -> List[str]:
    """从 information_schema.SCHEMATA 自动发现符合规则的所有分库。"""
    cfg = cfg or load_config()
    pattern = re.compile(regex or cfg.get("db_regex") or r"^intellect_box_[0-9]+$")

    conn = None
    try:
        conn = make_conn(cfg)
        with conn.cursor() as cur:
            cur.execute("SELECT SCHEMA_NAME FROM information_schema.SCHEMATA")
            names = [row[0] for row in cur.fetchall()]
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:  # noqa: BLE001
                pass

    matched = [n for n in names if pattern.match(n)]
    matched.sort(key=_sort_key)
    return matched
