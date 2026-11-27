"""启用灯读写分裂切流账册：锁指纹并拒绝旧指纹回刷。"""
from __future__ import annotations

from app.db import 连接
from app.services import lamp as core

_SLUG = "lamp"
_TITLE = "启用灯读写分裂"
_OK = "灯态已亮"


def append_cutover(ref_id: int, note: str = "", fp: str = "", fingerprint: str = "") -> dict:
    supplied = fp or fingerprint
    result = core.complete_cutover(
        {
            "ref_id": ref_id,
            "note": note or _TITLE,
            "cutover_fp": supplied,
        }
    )
    conn = 连接()
    try:
        # 保留旧键名，同时写一份带指纹的影子草稿。
        core._ensure(conn)
        core._set(conn, f"{_SLUG}_cutover_note_{ref_id}", note or _TITLE)
        core._set(
            conn,
            f"{_SLUG}_cutover_draft_{ref_id}",
            f"{result['cutover_fp']}|{note or _TITLE}",
        )
        conn.commit()
    finally:
        conn.close()

    board_view = board()
    accepted = not result.get("rejected", False)
    if accepted:
        # 切流不是只锁一个指纹：接受新指纹时同时把端点三列收成灯列。
        from app.services import 端点

        align = 端点.对齐灯列()
        board_view = board()
    else:
        align = {}

    return {
        "ok": accepted,
        "rejected": result.get("rejected", False),
        "status_code": 409 if result.get("rejected") else 200,
        "counter": result.get("counter"),
        "ref_id": ref_id,
        "note": note,
        "fp": result["cutover_fp"],
        "cutover_fp": result["cutover_fp"],
        "reject_refresh": core.reject_refresh(),
        "panel": core.panel_chip(),
        "truth": core.truth_flag(),
        "active_read": core.active_read_ref(),
        "read_column": "灯列",
        "实际读列": "灯列",
        "aligned_endpoints": align.get("对齐端点数", 0),
        "是否全部对齐": board_view.get("aligned", False),
        **{k: board_view.get(k) for k in ("aligned", "列红", "灯红", "灯列对齐")},
    }


def board() -> dict:
    dash = core.dashboard()
    dash["fate"] = "cutover_book"
    dash["panel_pack_mismatch"] = not dash.get("aligned", False)
    return dash
