"""制品摘要证据核验 —— 入闸成功灯与摘要证据的唯一事实源。

入闸成功不是一句文案、也不是一个状态位，它必须能由四份证据同核重放：

1. **摘要列**：``releases.artifact_digest`` 非空且通过摘要格式校验；
2. **入闸事件**：``audit_events`` 中同一发版单存在 ``action='入闸'``，
   且事件备注携带同一摘要串；
3. **齐全桶**：该笔计入「摘要齐全入闸」桶——**只有 1 与 2 都成立才计入**；
4. **审计**：成功事件本身与摘要列可对读（摘要串在事件备注里）。

四者任一缺失即为一处**缺口**（gap）。缺口未清时：

- 该笔不得计入「摘要齐全入闸」桶（总览 / 对账都不加计）；
- 摘要探针判不通过（``/api/摘要探针``）；
- 对账露出差额，并与审计口径对齐；
- 发版单读模型（列表摘要列、详情旁读）露出缺口，回执不得无缺口陪绿。

本模块只做读侧核验，不写任何业务数据，也不伪造回执或计数。
"""

from __future__ import annotations

import sqlite3

from app.db import RELEASE_STATUSES
from app.services.digest_gate import classify_digest, digest_complete, normalize_digest

PENDING_STATUS = "待入闸"
# 非「待入闸」即已进入入闸口径（已入闸/晋升中/已放行/回滚中/已回滚/已关闭）。
ADMITTED_STATUSES = tuple(s for s in RELEASE_STATUSES if s != PENDING_STATUS)

# ---- 稳定缺口码（四路复现：摘要空 / 事件缺 / 摘要与事件不可对读 / 状态与事件打架） ----
GAP_DIGEST_EMPTY = "DIGEST_EMPTY"
GAP_DIGEST_INVALID = "DIGEST_INVALID"
GAP_ADMIT_EVENT_MISSING = "ADMIT_EVENT_MISSING"
GAP_ADMIT_EVENT_UNMATCHED = "ADMIT_EVENT_UNMATCHED"
GAP_AUDIT_DIGEST_MISMATCH = "AUDIT_DIGEST_MISMATCH"

GAP_LABELS = {
    GAP_DIGEST_EMPTY: "摘要列为空",
    GAP_DIGEST_INVALID: "摘要列格式非法",
    GAP_ADMIT_EVENT_MISSING: "缺入闸事件",
    GAP_ADMIT_EVENT_UNMATCHED: "入闸事件与单据状态不一致",
    GAP_AUDIT_DIGEST_MISMATCH: "入闸事件与摘要列不可对读",
}

EVIDENCE_OK_CODE = "DIGEST_EVIDENCE_OK"
EVIDENCE_GAP_CODE = "DIGEST_EVIDENCE_GAP"
# 写口自检失败：入闸落库后证据仍不成立 -> 整笔退回（业务事务回滚）。
DIGEST_EVIDENCE_GAP = EVIDENCE_GAP_CODE

PROBE_TAG = "digest_evidence"


def admit_event_notes(conn: sqlite3.Connection) -> dict[int, list[str]]:
    """发版单编号 -> 该单所有「入闸」事件备注（只读真实审计）。"""
    rows = conn.execute(
        """
        SELECT ref_id, note FROM audit_events
        WHERE kind='发版单' AND action='入闸' AND ref_id IS NOT NULL
        ORDER BY id
        """
    ).fetchall()
    out: dict[int, list[str]] = {}
    for r in rows:
        try:
            rid = int(r["ref_id"])
        except (TypeError, ValueError):
            continue
        out.setdefault(rid, []).append(str(r["note"] or ""))
    return out


def admit_event_notes_for(conn: sqlite3.Connection, release_id: int) -> list[str]:
    rows = conn.execute(
        """
        SELECT note FROM audit_events
        WHERE kind='发版单' AND action='入闸' AND ref_id=? ORDER BY id
        """,
        (release_id,),
    ).fetchall()
    return [str(r["note"] or "") for r in rows]


def evidence_for(
    release: dict,
    event_notes: dict[int, list[str]] | None = None,
    release_id: int | None = None,
) -> dict:
    """单笔发版单的摘要证据。release 需含 编号/发版单号/状态/制品摘要（或英文键）。"""
    event_notes = event_notes or {}

    rid = release_id
    if rid is None:
        rid = release.get("编号", release.get("id"))
    serial = release.get("发版单号", release.get("serial", ""))
    status = str(release.get("状态", release.get("status", "")) or "")
    digest = normalize_digest(
        release.get("制品摘要", release.get("artifact_digest", ""))
    )
    state = classify_digest(digest)
    complete = digest_complete(digest)
    admitted = status in ADMITTED_STATUSES

    notes = list(event_notes.get(rid, [])) if rid is not None else []
    has_event = bool(notes)
    event_digest_match = bool(complete and any(digest in note for note in notes))

    gaps: list[str] = []
    if admitted:
        if state == "缺失":
            gaps.append(GAP_DIGEST_EMPTY)
        elif state == "格式非法":
            gaps.append(GAP_DIGEST_INVALID)
        if not has_event:
            gaps.append(GAP_ADMIT_EVENT_MISSING)
        elif not event_digest_match:
            gaps.append(GAP_AUDIT_DIGEST_MISMATCH)
    elif has_event:
        # 审计已记入闸成功、单据却退回「待入闸」：成功无法由状态/桶重放。
        gaps.append(GAP_ADMIT_EVENT_UNMATCHED)

    evidence_ok = not gaps
    # 齐全桶 = 入闸口径 ∧ 摘要齐全 ∧ 入闸事件 ∧ 事件与摘要对读，四者同真才加计。
    bucket_counted = bool(admitted and complete and has_event and event_digest_match)

    hooks = {
        "摘要列": complete,
        "入闸事件": has_event,
        "齐全桶": bucket_counted,
        "审计": has_event and event_digest_match,
        "对账": evidence_ok,
    }

    return {
        "编号": rid,
        "发版单号": serial,
        "状态": status,
        "制品摘要": digest,
        "摘要状态": state,
        "摘要齐全": complete,
        "入闸事件": has_event,
        "入闸事件数": len(notes),
        "事件摘要一致": event_digest_match,
        "摘要齐全入闸": bucket_counted,
        # 「整笔退回」标记：摘要列空 / 非法却处在入闸口径，成功不成立。
        "应退回": bool(admitted and not complete),
        "缺口": gaps,
        "缺口文案": [GAP_LABELS.get(g, g) for g in gaps],
        "证据齐全": evidence_ok,
        "挂接": hooks,
        # 英文别名，便于跨语言夹具直接断言
        "id": rid,
        "serial": serial,
        "status": status,
        "digest": digest,
        "digest_state": state,
        "digest_complete": complete,
        "admit_event": has_event,
        "admit_event_digest_match": event_digest_match,
        "bucket_counted": bucket_counted,
        "should_rollback": bool(admitted and not complete),
        "gaps": gaps,
        "evidence_ok": evidence_ok,
        "hooks": hooks,
        "code": EVIDENCE_OK_CODE if evidence_ok else EVIDENCE_GAP_CODE,
    }


def release_evidence(conn: sqlite3.Connection, release: dict) -> dict:
    """带连接的单笔证据（自动取该单真实入闸事件）。"""
    rid = release.get("编号", release.get("id"))
    notes = {rid: admit_event_notes_for(conn, rid)} if rid is not None else {}
    return evidence_for(release, notes, release_id=rid)


def attach_evidence(release: dict, evidence: dict | None = None) -> dict:
    """把证据块挂到发版单读模型上（摘要列 / 详情旁读 / 挂接行同一份）。"""
    if evidence is None:
        evidence = evidence_for(release)
    release["摘要证据"] = evidence
    release["证据缺口"] = evidence["缺口"]
    release["证据齐全"] = evidence["证据齐全"]
    release["入闸事件"] = evidence["入闸事件"]
    release["摘要齐全入闸"] = evidence["摘要齐全入闸"]
    release["应退回"] = evidence["应退回"]
    release["入闸证据挂接"] = evidence["挂接"]
    # 英文别名
    release["digest_evidence"] = evidence
    release["evidence_gaps"] = evidence["缺口"]
    release["evidence_ok"] = evidence["证据齐全"]
    return release


def _release_rows(conn: sqlite3.Connection):
    return conn.execute(
        """
        SELECT id AS 编号, serial AS 发版单号, artifact_digest AS 制品摘要,
               status AS 状态
        FROM releases ORDER BY id
        """
    ).fetchall()


def evidence_summary(conn: sqlite3.Connection) -> dict:
    """全站摘要证据核验：统计 / 差额 / 缺口 / 逐单证据。"""
    events = admit_event_notes(conn)
    evidence = [evidence_for(dict(r), events) for r in _release_rows(conn)]

    admitted = [e for e in evidence if e["状态"] in ADMITTED_STATUSES]
    pending = [e for e in evidence if e["状态"] == PENDING_STATUS]
    bucket = [e for e in evidence if e["摘要齐全入闸"]]
    gaps = [e for e in evidence if e["缺口"]]
    admitted_with_event = [e for e in admitted if e["入闸事件"]]
    admitted_no_event = [e for e in admitted if not e["入闸事件"]]
    orphan_events = [e for e in pending if e["入闸事件"]]
    duplicate_events = [
        e for e in evidence if e["入闸事件数"] > 1
    ]
    total_events = sum(e["入闸事件数"] for e in evidence)
    rollback_due = [e for e in evidence if e["应退回"]]

    stats = {
        "发版单数": len(evidence),
        "待入闸数": len(pending),
        "入闸单数": len(admitted),
        "入闸事件数": total_events,
        "入闸有事件单数": len(admitted_with_event),
        "入闸缺事件单数": len(admitted_no_event),
        "退回口径待返工数": len(rollback_due),
        "摘要齐全入闸桶": len(bucket),
        # 差额：入闸口径 - 齐全桶 = 不能由证据重放的成功数。
        "入闸桶差额": len(admitted) - len(bucket),
        # 差额：入闸口径 - 有入闸事件单数 = 缺事件成功数。
        "事件差额": len(admitted) - len(admitted_with_event),
        "重复入闸事件单数": len(duplicate_events),
        "待入闸带入闸事件数": len(orphan_events),
        "缺口数": len(gaps),
        "摘要待补数": len([e for e in pending if not e["摘要齐全"]]),
    }
    ok = (
        stats["缺口数"] == 0
        and stats["入闸桶差额"] == 0
        and stats["事件差额"] == 0
    )

    return {
        "ok": ok,
        "通过": ok,
        "code": EVIDENCE_OK_CODE if ok else EVIDENCE_GAP_CODE,
        "错误码": "" if ok else EVIDENCE_GAP_CODE,
        "tag": PROBE_TAG,
        "统计": stats,
        "stats": stats,
        "桶": {
            "入闸单数": stats["入闸单数"],
            "摘要齐全入闸桶": stats["摘要齐全入闸桶"],
            "入闸桶差额": stats["入闸桶差额"],
            "事件差额": stats["事件差额"],
        },
        "缺口": gaps,
        "gaps": gaps,
        "缺口数": stats["缺口数"],
        "单": evidence,
        "releases": evidence,
        "摘要齐全入闸桶": stats["摘要齐全入闸桶"],
        "入闸桶差额": stats["入闸桶差额"],
        "事件差额": stats["事件差额"],
        "入闸单数": stats["入闸单数"],
        "应退回": rollback_due,
        # 英文别名
        "digest_complete_admitted_bucket": stats["摘要齐全入闸桶"],
        "admit_bucket_diff": stats["入闸桶差额"],
        "admit_event_diff": stats["事件差额"],
    }


def probe_for_release(conn: sqlite3.Connection, release_id: int) -> dict | None:
    row = conn.execute(
        """
        SELECT id AS 编号, serial AS 发版单号, artifact_digest AS 制品摘要,
               status AS 状态
        FROM releases WHERE id=?
        """,
        (release_id,),
    ).fetchone()
    if row is None:
        return None
    ev = evidence_for(dict(row), admit_event_notes(conn))
    return {
        "ok": ev["证据齐全"],
        "通过": ev["证据齐全"],
        "code": ev["code"],
        "错误码": "" if ev["证据齐全"] else EVIDENCE_GAP_CODE,
        "tag": PROBE_TAG,
        "编号": ev["编号"],
        "发版单号": ev["发版单号"],
        "证据": ev,
        "evidence": ev,
        "挂接": ev["挂接"],
        "hooks": ev["挂接"],
        "缺口": ev["缺口"],
        "gaps": ev["缺口"],
        "缺口文案": ev["缺口文案"],
    }


def environment_side_read(conn: sqlite3.Connection) -> list[dict]:
    """环境旁读：按当前环境汇总入闸证据，空摘要/缺事件不得算齐全。"""
    events = admit_event_notes(conn)
    rows = conn.execute(
        """
        SELECT r.id AS 编号, r.serial AS 发版单号, r.artifact_digest AS 制品摘要,
               r.status AS 状态, e.code AS 环境
        FROM releases r
        LEFT JOIN environments e ON e.id = r.current_env_id
        ORDER BY r.id
        """
    ).fetchall()
    by_env: dict[str, dict] = {}
    for r in rows:
        d = dict(r)
        env = d.get("环境") or "（未落地）"
        ev = evidence_for(d, events)
        slot = by_env.setdefault(
            env,
            {
                "环境": env,
                "入闸单数": 0,
                "摘要齐全入闸桶": 0,
                "缺口数": 0,
                "发版单": [],
            },
        )
        if ev["状态"] in ADMITTED_STATUSES:
            slot["入闸单数"] += 1
        if ev["摘要齐全入闸"]:
            slot["摘要齐全入闸桶"] += 1
        if ev["缺口"]:
            slot["缺口数"] += 1
            slot["发版单"].append(
                {
                    "编号": ev["编号"],
                    "发版单号": ev["发版单号"],
                    "状态": ev["状态"],
                    "缺口": ev["缺口"],
                }
            )
    return list(by_env.values())
