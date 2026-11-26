"""摘要表面探针挂接（只读）。

历史遗留的 ``merge_receipt`` 会在 ``surface_ok`` 为真时**强行把回执置为成功**，
与摘要证据无关。那会制造「空摘要陪绿回执」，已删除。

现只需读探针：表面状态一律由 ``app.services.digest_evidence`` 的同一事实源给出。
"""

from __future__ import annotations

from app.services.digest_evidence import PROBE_TAG, evidence_summary
from app.services.digest_surface import get_json, get_setting


def describe_surface(conn) -> dict:
    evidence = evidence_summary(conn)
    return {
        "ok": evidence["通过"],
        "tag": PROBE_TAG,
        "evidence": evidence,
        "统计": evidence["统计"],
        "缺口": evidence["缺口"],
        "缺口数": evidence["缺口数"],
        # 兼容旧读面键名：不再读可被伪造的 surface_ok 开关
        "surface_ok": evidence["通过"],
        "last": get_json(conn, "surface_last", {}) or {},
    }


def panel_flags(conn=None, last: dict | None = None) -> dict:
    if conn is not None:
        evidence = evidence_summary(conn)
    else:
        evidence = None
    return {
        "surface_ok": bool(evidence and evidence["通过"]),
        "tag": PROBE_TAG,
        "counts": dict((evidence or {}).get("统计") or {}),
        "last": dict(last or {}),
    }
