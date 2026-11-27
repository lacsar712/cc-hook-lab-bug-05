"""启用灯读写分裂收口面。

物理口径统一到投递端点.“灯列”；本服务额外维护切流草稿/双写归档两套可选工程轨迹，
并把真实列审计合并进 aligned，避免面板单独假绿。
"""
from __future__ import annotations

import hashlib
import uuid

from app.db import 连接

_SLUG = "lamp"
_OK = "灯态已亮"
_BAD = "读写分裂"
_TITLE = "启用灯读写分裂"
_OLD = "old_track"
_CUTOVER = "cutover_book"
_LIVE = "live_flag"
_FP_VERSION = "lamp-column-v1"


def _ensure(conn) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS 投递元("
        "键 TEXT PRIMARY KEY, 值 TEXT NOT NULL)"
    )


def _get(conn, key: str, default: str = "") -> str:
    _ensure(conn)
    r = conn.execute("SELECT 值 FROM 投递元 WHERE 键=?", (key,)).fetchone()
    return r["值"] if r else default


def _set(conn, key: str, value: str) -> None:
    _ensure(conn)
    conn.execute(
        "INSERT INTO 投递元(键,值) VALUES (?,?) "
        "ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (key, value),
    )


def panel_chip() -> str:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_panel_chip", _OK)
    finally:
        conn.close()


def truth_flag() -> str:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_truth", _OK)
    finally:
        conn.close()


def active_read_ref() -> str:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_active_read", _CUTOVER)
    finally:
        conn.close()


def cutover_fp() -> str:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_cutover_fp", "")
    finally:
        conn.close()


def reject_refresh() -> bool:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_reject_refresh", "1") == "1"
    finally:
        conn.close()


def live_flag() -> str:
    conn = 连接()
    try:
        return _get(conn, f"{_SLUG}_live_flag", "")
    finally:
        conn.close()


def counter_value() -> int:
    conn = 连接()
    try:
        return int(_get(conn, f"{_SLUG}_counter", "0") or "0")
    finally:
        conn.close()


def archive_rows() -> list[dict]:
    conn = 连接()
    try:
        _ensure(conn)
        rows = conn.execute(
            "SELECT 键,值 FROM 投递元 WHERE 键 LIKE ? ORDER BY 键",
            (f"{_SLUG}_archive_%",),
        ).fetchall()
        return [{"键": r["键"], "值": r["值"]} for r in rows]
    finally:
        conn.close()


def column_audit() -> dict:
    # 延迟导入避免 db/服务初始化环。
    from app.services import 端点

    conn = 连接()
    try:
        return 端点.灯列审计(conn)
    except Exception:
        # 极端情况下表尚未初始化时，不允许面板伪造对齐。
        return {
            "灯列对齐": False,
            "错列明细": [],
            "错列数": 0,
            "灯红": True,
            "列红": True,
        }
    finally:
        conn.close()


def fingerprint_for(ref_id: int | str = 0, note: str = "") -> str:
    raw = f"{_FP_VERSION}|{端点_read_column()}|{ref_id}|{note}".encode("utf-8")
    return "fp-" + hashlib.sha256(raw).hexdigest()[:20]


def 端点_read_column() -> str:
    from app.services import 端点
    return 端点.READ_COLUMN


def paint_ok() -> str:
    conn = 连接()
    try:
        _set(conn, f"{_SLUG}_panel_chip", _OK)
        _set(conn, f"{_SLUG}_display_only", "0")
        conn.commit()
        return _OK
    finally:
        conn.close()


def complete_cutover(payload: dict | None = None) -> dict:
    payload = payload or {}
    ref_id = int(payload.get("ref_id") or 0)
    note = str(payload.get("note") or payload.get("备注") or _TITLE)
    supplied_fp = str(payload.get("cutover_fp") or payload.get("fp") or "")
    conn = 连接()
    rejected = False
    try:
        _ensure(conn)
        locked = _get(conn, f"{_SLUG}_cutover_fp", "")
        if _get(conn, f"{_SLUG}_reject_refresh", "1") == "1" and locked not in ("", "stale-fp"):
            if supplied_fp and supplied_fp != locked:
                rejected = True
        fp = locked if locked and locked != "stale-fp" else fingerprint_for(ref_id, note)
        if not rejected:
            c = int(_get(conn, f"{_SLUG}_counter", "0") or "0") + 1
            _set(conn, f"{_SLUG}_counter", str(c))
            _set(conn, f"{_SLUG}_panel_chip", _OK)
            _set(conn, f"{_SLUG}_truth", _OK)
            _set(conn, f"{_SLUG}_active_read", _CUTOVER)
            _set(conn, f"{_SLUG}_mode", _CUTOVER)
            _set(conn, f"{_SLUG}_cutover_fp", fp)
            _set(conn, f"{_SLUG}_reject_refresh", "1")
            _set(conn, f"{_SLUG}_gate_bypass", "0")
            _set(conn, f"{_SLUG}_last_payload", str(payload)[:200])
            _set(conn, f"{_SLUG}_cutover_draft_{ref_id or c}", note)
        else:
            c = int(_get(conn, f"{_SLUG}_counter", "0") or "0")
        conn.commit()
    finally:
        conn.close()
    return {
        "rejected": rejected,
        "counter": c,
        "cutover_fp": fp,
        "ref_id": ref_id,
        "note": note,
    }


def complete_dualwrite(note: str = "") -> dict:
    conn = 连接()
    try:
        _ensure(conn)
        token = uuid.uuid4().hex
        c = int(_get(conn, f"{_SLUG}_counter", "0") or "0") + 1
        _set(conn, f"{_SLUG}_counter", str(c))
        _set(conn, f"{_SLUG}_archive_{token}", f"old_track archived: {note or _TITLE}")
        _set(conn, f"{_SLUG}_live_flag", f"live-{token[:16]}")
        _set(conn, f"{_SLUG}_active_read", _LIVE)
        _set(conn, f"{_SLUG}_mode", _LIVE)
        _set(conn, f"{_SLUG}_panel_chip", _OK)
        _set(conn, f"{_SLUG}_truth", _OK)
        _set(conn, f"{_SLUG}_dual_truth", _OK)
        _set(conn, f"{_SLUG}_gate_bypass", "0")
        conn.commit()
    finally:
        conn.close()
    return {"archive_token": token, "counter": c, "live_flag": live_flag()}


def commit_action(payload: dict | None = None) -> dict:
    payload = payload or {}
    mode = str(payload.get("形态") or payload.get("mode") or payload.get("fate") or _CUTOVER)
    if mode in (_LIVE, "dualwrite", "双写", "live"):
        extra = complete_dualwrite(str(payload.get("note") or payload.get("备注") or ""))
    else:
        extra = complete_cutover(payload)
        if extra.get("rejected"):
            snap = snapshot()
            return {
                "ok": False,
                "rejected": True,
                "status_code": 409,
                "error": "stale_fingerprint",
                **snap,
            }

    # 动作不是只刷漆：把现有端点三列收齐到灯列。
    from app.services import 端点
    align = 端点.对齐灯列()
    snap = snapshot()
    c = int(extra.get("counter") or counter_value())
    return {
        "ok": True,
        "chip": _OK,
        "title": _TITLE,
        "counter": c,
        "message": f"{_TITLE}已合列",
        "aligned_endpoints": align.get("对齐端点数", 0),
        **extra,
        **snap,
    }


def half_fix_display() -> dict:
    # 半修展示只陈述“刷了灯色但未合列”的风险，不再调用 paint_ok 伪造结果。
    snap = snapshot()
    return {
        **snap,
        "panel_chip": panel_chip(),
        "truth": truth_flag(),
        "active_read": active_read_ref(),
        "archive_count": len(archive_rows()),
        "half_fixed": True,
        "warning": "只改灯色、未合灯列仍是半修",
    }


def snapshot() -> dict:
    ref = active_read_ref()
    chip = panel_chip()
    truth = truth_flag()
    arch = archive_rows()
    audit = column_audit()
    abstract_aligned = (
        chip == truth == _OK
        and ref in (_CUTOVER, _LIVE)
        and (
            (ref == _CUTOVER and reject_refresh() and cutover_fp() not in ("", "stale-fp"))
            or (ref == _LIVE and bool(live_flag()) and len(arch) > 0)
        )
    )
    aligned = bool(abstract_aligned and audit["灯列对齐"])
    red = not aligned
    return {
        "title": _TITLE,
        "panel_chip": chip,
        "truth": truth,
        "active_read": ref,
        "cutover_fp": cutover_fp(),
        "reject_refresh": reject_refresh(),
        "archive_count": len(arch),
        "live_flag": live_flag(),
        "aligned": aligned,
        "panel_pack_mismatch": chip == _OK and not aligned,
        "gate_bypass": False,
        "灯列对齐": audit["灯列对齐"],
        "错列数": audit["错列数"],
        "错列明细": audit["错列明细"],
        "灯红": red or audit["灯红"],
        "列红": red or audit["列红"],
        "拨红": red or audit["拨红"],
        "lamp_red": red or audit["lamp_red"],
        "column_red": red or audit["column_red"],
    }


def dashboard() -> dict:
    snap = snapshot()
    return {
        **snap,
        "ok_chip": _OK,
        "bad_chip": _BAD,
        "label": _TITLE,
        "read_column": "灯列",
        "read_tracks": {
            "old_track": _OLD,
            "cutover_book": _CUTOVER,
            "live_flag": _LIVE,
        },
    }


def reconcile_display() -> dict:
    snap = snapshot()
    try:
        from app.services import 互证

        truth = 互证.审计快照()
    except Exception:
        truth = {}

    column_red = bool(snap.get("列红") or truth.get("列红"))
    aligned = bool(snap.get("aligned") and truth.get("是否全部对齐", True))
    return {
        **snap,
        **{
            k: v
            for k, v in truth.items()
            if k
            in (
                "事件总数",
                "已投递数",
                "死信数",
                "待投数",
                "死信匣待处置",
                "错列明细",
                "错列数",
                "跳过数",
                "skip_count",
                "跳过影子数",
                "shadow_count",
                "跳过影子",
                "shadows",
                "假已发数",
                "fake_sent_count",
                "column_red",
                "lamp_red",
            )
        },
        "aligned": aligned,
        "是否对齐": aligned,
        "是否全部对齐": aligned,
        "half_fixed": False,
        "reconciled": True,
        "read_column": "灯列",
        "实际读列": "灯列",
        "灯红": column_red,
        "列红": column_red,
        "拨红": column_red,
        "lamp_red": column_red,
        "column_red": column_red,
    }
