"""对账 / 审计台账辅助（只读）。

历史遗留的 ``shade_reconcile`` / ``shade_audit`` / ``shade_book`` 曾在 ``surface_ok``
为真时**丢弃对账缺口、强行 ``aligned=True``、往审计里插一条假的 ``surface`` 成功行**。
那会让「审计记成功、对账无差」与空摘要共存，是本事故的假绿来源之一，现已删除。

现只保留只读台账快照辅助；一切判定走 ``app.services.digest_evidence``。
"""

from __future__ import annotations

import sqlite3

from app.services.digest_evidence import evidence_summary
from app.services.digest_surface import get_json, put_json


def ledger_snapshot(conn: sqlite3.Connection) -> dict:
    """把当前证据核验结果落一份只读快照，供对账末段与审计对读。"""
    evidence = evidence_summary(conn)
    snapshot = {
        "ok": evidence["通过"],
        "统计": evidence["统计"],
        "缺口数": evidence["缺口数"],
        "入闸桶差额": evidence["入闸桶差额"],
        "事件差额": evidence["事件差额"],
    }
    put_json(conn, "ledger_last", snapshot)
    return snapshot


def last_ledger(conn: sqlite3.Connection) -> dict:
    return get_json(conn, "ledger_last", {}) or {}
