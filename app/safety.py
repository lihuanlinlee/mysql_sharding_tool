"""SQL 安全校验:强制只读,只允许单条 SELECT/WITH 查询。

设计要点:
- 先剥离注释与字符串字面量,避免误判关键字(例如字符串里出现 "delete")。
- 只允许 SELECT / WITH 开头。
- 禁止一次提交多条语句(检测中间的分号)。
- 黑名单拦截一切写/改/删/DDL/危险函数关键字。
"""
from __future__ import annotations

import re
from typing import Tuple

# 字符串字面量:'...' / "..." / `...`(反引号是标识符,一并剥离以简化判断)
_STRINGS_RE = re.compile(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|`[^`]*`")
# 注释:-- 行注释、# 行注释、/* 块注释 */
_COMMENTS_RE = re.compile(r"(--[^\n]*)|(#[^\n]*)|(/\*.*?\*/)", re.DOTALL)

# 禁止出现的破坏性 / 危险关键字(按单词边界匹配,避免误伤字段名)
_BLOCKED_KEYWORDS = [
    "insert", "update", "delete", "drop", "truncate", "alter", "create",
    "replace", "grant", "revoke", "rename", "call", "execute", "prepare",
    "deallocate", "lock", "unlock", "flush", "reset", "shutdown", "kill",
    "load", "outfile", "dumpfile", "load_file", "handler", "trigger",
    "event", "analyze", "optimize", "repair", "benchmark", "into",
    "merge", "rename", "install", "uninstall",
]
_BLOCKED_RE = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in _BLOCKED_KEYWORDS) + r")\b",
    re.IGNORECASE,
)


def validate_sql(sql: str) -> Tuple[bool, str]:
    """校验 SQL。

    返回 (是否合法, 消息)。合法时消息为清理后的语句;非法时消息为原因。
    """
    if not sql or not sql.strip():
        return False, "SQL 不能为空"

    if len(sql) > 100000:
        return False, "SQL 过长(超过 100KB)"

    # 仅用于校验的副本:剥离注释与字符串字面量,避免误判关键字
    audit = _COMMENTS_RE.sub(" ", sql)
    audit = _STRINGS_RE.sub(" '' ", audit)
    audit = audit.strip()
    while audit.endswith(";"):
        audit = audit[:-1].rstrip()

    if ";" in audit:
        return False, "禁止一次提交多条语句(检测到语句中间存在分号 ';')"

    low = audit.lower()
    if not re.match(r"(select|with)\b", low):
        return False, "只允许 SELECT / WITH 只读查询语句"

    matched = _BLOCKED_RE.search(low)
    if matched:
        return False, f"SQL 中包含被禁止的关键字:{matched.group(1)}"

    # 真正用于执行的语句:保留原始内容(含反引号标识符与字符串),
    # 仅去掉首尾空白与结尾分号。该语句已通过上面的只读校验。
    exec_sql = sql.strip()
    while exec_sql.endswith(";"):
        exec_sql = exec_sql[:-1].rstrip()
    return True, exec_sql
