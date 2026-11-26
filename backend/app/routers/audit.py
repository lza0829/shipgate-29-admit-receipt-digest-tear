from __future__ import annotations
from fastapi import APIRouter, Query

from app.db import db, rows_to_list
from app.services.digest_evidence import admit_event_notes, evidence_for, evidence_summary

router = APIRouter(tags=["审计"])


@router.get("/审计")
def list_audit(
    关键词: str | None = None,
    q: str | None = None,
    类别: str | None = None,
    kind: str | None = None,
    动作: str | None = None,
    action: str | None = None,
    关联编号: int | None = None,
    ref_id: int | None = None,
    limit: int = Query(200, ge=1, le=1000),
):
    keyword = (关键词 or q or "").strip()
    kind_v = 类别 or kind
    action_v = 动作 or action
    ref_v = 关联编号 if 关联编号 is not None else ref_id

    where, params = [], []
    if keyword:
        where.append("(action LIKE ? OR note LIKE ? OR kind LIKE ?)")
        like = f"%{keyword}%"
        params.extend([like, like, like])
    if kind_v:
        where.append("kind = ?")
        params.append(kind_v)
    if action_v:
        where.append("action LIKE ?")
        params.append(f"%{action_v}%")
    if ref_v is not None:
        where.append("ref_id = ?")
        params.append(ref_v)

    sql = """
        SELECT id AS 编号, kind AS 类别, ref_id AS 关联编号,
               action AS 动作, created_at AS 时间, note AS 备注
        FROM audit_events
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(limit)

    with db() as conn:
        rows = rows_to_list(conn.execute(sql, params).fetchall())
        # 审计面与摘要证据同读：入闸成功行不得脱离摘要列/事件/桶独立称成功。
        events = admit_event_notes(conn)
        release_cache: dict[int, dict] = {}
        for row in rows:
            row_id = row.get("关联编号")
            if row_id is None:
                continue
            try:
                rid = int(row_id)
            except (TypeError, ValueError):
                continue
            if rid not in release_cache:
                rel = conn.execute(
                    """
                    SELECT id AS 编号, serial AS 发版单号,
                           artifact_digest AS 制品摘要, status AS 状态
                    FROM releases WHERE id=?
                    """,
                    (rid,),
                ).fetchone()
                release_cache[rid] = (
                    evidence_for(dict(rel), events) if rel is not None else None
                )
            ev = release_cache[rid]
            if ev is None:
                continue
            row["摘要证据"] = ev
            row["证据缺口"] = ev["缺口"]
            row["证据齐全"] = ev["证据齐全"]
            # 审计「入闸」成功行若证据不全，显式标注，不陪绿。
            if str(row.get("动作") or "") == "入闸" and not ev["证据齐全"]:
                row["成功存疑"] = True
                row["存疑原因"] = "、".join(ev["缺口文案"]) or "摘要证据不全"
            row["digest_evidence"] = ev
            row["evidence_ok"] = ev["证据齐全"]
        return rows


@router.get("/审计/摘要证据")
def audit_evidence():
    """审计末段摘要证据汇总：与对账差额、入闸桶同一事实源。"""
    with db() as conn:
        return evidence_summary(conn)

