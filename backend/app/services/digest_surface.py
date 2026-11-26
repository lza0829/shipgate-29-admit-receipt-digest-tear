"""摘要表面读侧辅助（非业务事实源）。

历史遗留的 ``after_action`` / ``strip_keep_receipt`` / ``paint`` 曾在入闸返回路径上
**把已落库的摘要改空、把状态退回「待入闸」，同时伪造成功回执并把「已入闸」计数加一**。
那正是本事故「入闸成功灯与制品摘要证据撕裂」的假绿来源，现已删除，不再提供任何
写摘要/写状态的入口。

本模块只保留与摘要事实源一致的只读辅助：读设置、读 JSON、读探针。
判定一律走 ``app.services.digest_evidence``，不得在此另立口径。
"""

from __future__ import annotations

import json
import sqlite3


def get_setting(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    if row is None:
        return default
    return row["value"] if isinstance(row, sqlite3.Row) else row[0]


def put_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )


def get_json(conn: sqlite3.Connection, key: str, default=None):
    raw = get_setting(conn, key, "")
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


def put_json(conn: sqlite3.Connection, key: str, value) -> None:
    put_setting(conn, key, json.dumps(value, ensure_ascii=False))
