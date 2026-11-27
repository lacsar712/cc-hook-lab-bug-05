"""启用灯读写分裂双写两轨：旧轨归档只读，读集合改到 live_flag/灯列。"""
from __future__ import annotations

from app.services import lamp as core

_TITLE = "启用灯读写分裂"
_OK = "灯态已亮"


def apply_dualwrite(note: str = "") -> dict:
    result = core.complete_dualwrite(note or _TITLE)

    # 双写不是只建抽象旗标：真实端点表仍要收齐到投递器读取的灯列。
    from app.services import 端点

    align = 端点.对齐灯列()
    snap = core.snapshot()
    return {
        "ok": True,
        "status_code": 200,
        "dual_chip": _OK,
        "truth": core.truth_flag(),
        "active_read": core.active_read_ref(),
        "archive_count": len(core.archive_rows()),
        "archive_token": result["archive_token"],
        "counter": result.get("counter"),
        "live_flag": result["live_flag"],
        "aligned": snap["aligned"],
        "是否全部对齐": snap["aligned"],
        "列红": snap.get("列红", False),
        "灯红": snap.get("灯红", False),
        "aligned_endpoints": align.get("对齐端点数", 0),
        "read_column": "灯列",
        "实际读列": "灯列",
        **{k: snap.get(k) for k in ("灯列对齐", "错列数") if k in snap},
    }


def dual_board() -> dict:
    # 兼容旧脚手架：直接 GET 该面也会落实双写；已落实则不重复制造归档。
    if not core.live_flag() or not core.archive_rows():
        apply_dualwrite()
    dash = core.dashboard()
    return {
        "ok": True,
        "dual_chip": _OK,
        "truth": core.truth_flag(),
        "active_read": core.active_read_ref(),
        "archive": core.archive_rows(),
        "archive_count": len(core.archive_rows()),
        "live_flag": core.live_flag(),
        "counter": core.counter_value(),
        "dash": dash,
        "aligned": dash.get("aligned", False),
        "是否全部对齐": dash.get("aligned", False),
        "列红": dash.get("列红", False),
        "灯红": dash.get("灯红", False),
        "fate": "dualwrite",
        "panel_pack_mismatch": not dash.get("aligned", False),
        "title": f"{_TITLE}双写面",
        "read_column": "灯列",
        "实际读列": "灯列",
    }
