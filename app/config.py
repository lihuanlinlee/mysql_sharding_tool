"""配置管理:读写本地 config.json,保存 MySQL 连接信息与默认参数。"""
from __future__ import annotations

import json
import os
import threading
from typing import Any, Dict

# 项目根目录(本文件位于 app/ 下,向上一级即为根目录)
ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(ROOT_DIR, "config.json")

_lock = threading.Lock()

DEFAULT_CONFIG: Dict[str, Any] = {
    # MySQL 连接
    "host": "127.0.0.1",
    "port": 3306,
    "user": "readonly_user",
    "password": "",
    "charset": "utf8mb4",
    # 分库匹配规则(正则,针对 SCHEMA_NAME)
    "db_regex": r"^intellect_box_[0-9]+$",
    # 超时与并发默认值
    "connect_timeout": 5,
    "read_timeout": 30,
    "concurrency": 15,
    "max_rows": 500,
}


def _normalize(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """合并默认值并做类型收敛。"""
    merged = dict(DEFAULT_CONFIG)
    merged.update({k: v for k, v in (cfg or {}).items() if v is not None})

    # 数值字段收敛为合理的整数
    def _int(key: str, lo: int, hi: int):
        try:
            merged[key] = max(lo, min(hi, int(merged[key])))
        except (TypeError, ValueError):
            merged[key] = DEFAULT_CONFIG[key]

    try:
        merged["port"] = max(1, min(65535, int(merged["port"])))
    except (TypeError, ValueError):
        merged["port"] = DEFAULT_CONFIG["port"]

    _int("connect_timeout", 1, 60)
    _int("read_timeout", 1, 600)
    _int("concurrency", 1, 64)
    _int("max_rows", 1, 10000)

    merged["host"] = str(merged.get("host") or "127.0.0.1").strip()
    merged["user"] = str(merged.get("user") or "").strip()
    merged["password"] = str(merged.get("password") or "")
    merged["charset"] = str(merged.get("charset") or "utf8mb4").strip() or "utf8mb4"
    merged["db_regex"] = str(merged.get("db_regex") or DEFAULT_CONFIG["db_regex"]).strip()
    return merged


def load_config() -> Dict[str, Any]:
    """读取配置,不存在则返回默认配置。"""
    with _lock:
        if not os.path.exists(CONFIG_PATH):
            return dict(DEFAULT_CONFIG)
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError):
            return dict(DEFAULT_CONFIG)
        return _normalize(data)


def save_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """保存配置并返回规范化后的结果。"""
    normalized = _normalize(cfg)
    with _lock:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(normalized, f, ensure_ascii=False, indent=2)
    return normalized
