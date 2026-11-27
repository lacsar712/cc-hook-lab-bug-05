from __future__ import annotations
from app.db import 连接
from app.services import 校验, 端点


def 签名规() -> dict:
    conn = 连接()
    try:
        rows = conn.execute("SELECT 键,值 FROM 签名规").fetchall()
        return {r["键"]: r["值"] for r in rows}
    finally:
        conn.close()


def 改签名规(body: dict) -> dict:
    conn = 连接()
    try:
        for k, v in body.items():
            键 = 校验.非空("键", k)
            值 = 校验.非空("值", v)
            conn.execute(
                "INSERT INTO 签名规(键,值) VALUES (?,?) ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
                (键, 值),
            )
        conn.commit()
        return 签名规()
    finally:
        conn.close()


def 概览() -> dict:
    from app.services import lamp as _lamp
    _p = _lamp.dashboard()
    conn = 连接()
    try:
        端点.确保灯列(conn)
        audit = 端点.灯列审计(conn)

        def c(sql):
            return conn.execute(sql).fetchone()[0]

        return {
            "lamp_齐套": _p.get("panel_chip"),
            "lamp_对齐": bool(_p.get("aligned")) and audit["灯列对齐"],
            "lamp_aligned": bool(_p.get("aligned")) and audit["灯列对齐"],
            "灯列对齐": audit["灯列对齐"],
            "列红": audit["列红"] or bool(_p.get("列红")),
            "灯红": audit["灯红"] or bool(_p.get("灯红")),

            "端点数": c("SELECT COUNT(*) FROM 投递端点"),
            "启用端点": c("SELECT COUNT(*) FROM 投递端点 WHERE 灯列=1"),
            "事件总数": c("SELECT COUNT(*) FROM 事件"),
            "待投": c("SELECT COUNT(*) FROM 事件 WHERE 状态='待投'"),
            "投递中": c("SELECT COUNT(*) FROM 事件 WHERE 状态='投递中'"),
            "已投递": c("SELECT COUNT(*) FROM 事件 WHERE 状态='已投递'"),
            "死信": c("SELECT COUNT(*) FROM 事件 WHERE 状态='死信'"),
            "尝试数": c("SELECT COUNT(*) FROM 投递尝试"),
            "死信匣": c("SELECT COUNT(*) FROM 死信 WHERE 状态='待处置'"),
            "签名规": 签名规(),
        }
    finally:
        conn.close()


def _endpoint_view_map(conn) -> dict[str, dict]:
    out: dict[str, dict] = {}
    rows = conn.execute("SELECT * FROM 投递端点").fetchall()
    for row in rows:
        data = dict(row)
        view = 端点.灯态视图(data)
        data.update(view)
        out[data["端点键"]] = data
    return out


def _attach_event_truth(conn, event: dict, endpoints: dict[str, dict] | None = None) -> dict:
    if endpoints is None:
        endpoints = _endpoint_view_map(conn)
    ep = endpoints.get(event.get("端点键", ""))
    if ep:
        for key in (
            "灯亮",
            "灯色",
            "灯红",
            "列红",
            "实际读列",
            "读列",
            "口径一致",
            "columns_aligned",
            "read_column",
            "column_red",
            "lamp_red",
        ):
            event[key] = ep.get(key)
    else:
        event.update(
            {
                "灯亮": False,
                "lamp_on": False,
                "灯色": "红",
                "灯红": True,
                "lamp_red": True,
                "列红": True,
                "column_red": True,
                "实际读列": 端点.READ_COLUMN,
                "读列": 端点.READ_COLUMN,
                "read_column": 端点.READ_COLUMN,
                "口径一致": False,
                "columns_aligned": False,
            }
        )

    eid = event["事件号"]
    success = conn.execute(
        "SELECT COUNT(*) AS c FROM 投递尝试 WHERE 事件号=? AND 状态='成功'", (eid,)
    ).fetchone()["c"]
    skip = conn.execute(
        "SELECT COUNT(*) AS c FROM 投递尝试 WHERE 事件号=? AND 状态='跳过'", (eid,)
    ).fetchone()["c"]
    last = conn.execute(
        "SELECT 状态,响应码,投递时 FROM 投递尝试 WHERE 事件号=? "
        "ORDER BY 投递时 DESC, rowid DESC LIMIT 1",
        (eid,),
    ).fetchone()
    event["成功尝试数"] = int(success or 0)
    event["实际发出"] = bool(success)
    event["是否真发出"] = bool(success)
    event["实际发送"] = bool(success)
    event["actually_sent"] = bool(success)
    event["sent"] = bool(success)
    event["lamp_on"] = bool(event.get("灯亮"))
    event["跳过尝试数"] = int(skip or 0)
    event["skip_count"] = int(skip or 0)
    event["是否跳过"] = bool(skip) and not success
    event["skipped"] = bool(skip) and not success
    event["最近投递状态"] = last["状态"] if last else None
    event["账实一致"] = not (event.get("状态") == "已投递" and not success)
    if event["状态"] == "已投递" and not success:
        event["列红"] = True
        event["灯红"] = True
        event["column_red"] = True
        event["lamp_red"] = True
    return event


def 事件列表() -> list:
    conn = 连接()
    try:
        端点.确保灯列(conn)
        endpoints = _endpoint_view_map(conn)
        rows = [dict(r) for r in conn.execute("SELECT * FROM 事件 ORDER BY 入队时 DESC").fetchall()]
        return [_attach_event_truth(conn, row, endpoints) for row in rows]
    finally:
        conn.close()


def 事件一条(事件号: str) -> dict | None:
    conn = 连接()
    try:
        端点.确保灯列(conn)
        row = conn.execute("SELECT * FROM 事件 WHERE 事件号=?", (事件号,)).fetchone()
        if not row:
            return None
        d = dict(row)
        endpoints = _endpoint_view_map(conn)
        d["尝试"] = [dict(x) for x in conn.execute(
            "SELECT * FROM 投递尝试 WHERE 事件号=? ORDER BY 投递时 DESC, rowid DESC", (事件号,)
        ).fetchall()]
        dl = conn.execute("SELECT * FROM 死信 WHERE 事件号=?", (事件号,)).fetchone()
        d["死信"] = dict(dl) if dl else None
        d = _attach_event_truth(conn, d, endpoints)
        for attempt in d["尝试"]:
            _attach_attempt_truth(attempt, endpoints=endpoints)
        return d
    finally:
        conn.close()


def _attach_attempt_truth(attempt: dict, endpoint_key: str | None = None, endpoints=None) -> dict:
    status = str(attempt.get("状态") or "")
    code = int(attempt.get("响应码") or 0)
    attempt["实际发出"] = status == "成功" and (code == 0 or 200 <= code < 300)
    attempt["是否真发出"] = attempt["实际发出"]
    attempt["actually_sent"] = attempt["实际发出"]
    attempt["是否跳过"] = status == "跳过" or "跳过" in status
    attempt["skipped"] = attempt["是否跳过"]
    key = endpoint_key or attempt.get("端点键")
    ep = (endpoints or {}).get(key or "")
    if ep:
        attempt["灯亮"] = ep.get("灯亮")
        attempt["灯色"] = ep.get("灯色")
        attempt["灯红"] = ep.get("灯红")
        attempt["实际读列"] = ep.get("实际读列") or 端点.READ_COLUMN
        attempt["口径一致"] = ep.get("口径一致")
    else:
        attempt.setdefault("实际读列", 端点.READ_COLUMN)
    return attempt


def 投递列表() -> list:
    conn = 连接()
    try:
        端点.确保灯列(conn)
        endpoints = _endpoint_view_map(conn)
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM 投递尝试 ORDER BY 投递时 DESC, rowid DESC LIMIT 200"
        ).fetchall()]
        return [_attach_attempt_truth(r, endpoints=endpoints) for r in rows]
    finally:
        conn.close()


def 死信列表() -> list:
    conn = 连接()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM 死信 ORDER BY 入匣时 DESC").fetchall()]
    finally:
        conn.close()


def 端点列表() -> list:
    conn = 连接()
    try:
        端点.确保灯列(conn)
        out = []
        for r in conn.execute("SELECT * FROM 投递端点 ORDER BY 端点键").fetchall():
            d = dict(r)
            d.update(端点.灯态视图(d))
            stats = conn.execute(
                "SELECT COUNT(*) AS 尝试数, "
                "SUM(CASE WHEN 状态='成功' THEN 1 ELSE 0 END) AS 成功数, "
                "SUM(CASE WHEN 状态='跳过' THEN 1 ELSE 0 END) AS 跳过数 "
                "FROM 投递尝试 WHERE 端点键=?",
                (d["端点键"],),
            ).fetchone()
            last = conn.execute(
                "SELECT 状态,响应码,投递时 FROM 投递尝试 WHERE 端点键=? "
                "ORDER BY 投递时 DESC, rowid DESC LIMIT 1",
                (d["端点键"],),
            ).fetchone()
            success_count = int(stats["成功数"] or 0)
            d["尝试数"] = int(stats["尝试数"] or 0)
            d["成功投递数"] = success_count
            d["累计真发出"] = success_count > 0
            d["跳过数"] = int(stats["跳过数"] or 0)
            d["最近投递状态"] = last["状态"] if last else None
            d["最近真发出"] = bool(last and last["状态"] == "成功")
            d["实际发出"] = success_count > 0
            d["是否真发出"] = success_count > 0
            d["actually_sent"] = success_count > 0
            d["sent"] = success_count > 0
            out.append(d)
        return out
    finally:
        conn.close()


def 互证列表() -> list:
    conn = 连接()
    try:
        return [dict(r) for r in conn.execute("SELECT * FROM 互证批次 ORDER BY 批次号 DESC LIMIT 50").fetchall()]
    finally:
        conn.close()


def lamp_齐套灯() -> dict:
    """展示齐套：同时核芯片与真实灯列/投递账，不再只读面板颜色。"""
    from app.services import lamp as _m
    snap = _m.dashboard()
    return {
        "标题": snap.get("title"),
        "芯片": snap.get("panel_chip"),
        "真相": snap.get("truth"),
        "齐套": snap.get("panel_chip") == snap.get("ok_chip") and snap.get("aligned") is True,
        "对齐实值": snap.get("aligned"),
        "panel_pack_mismatch": snap.get("panel_pack_mismatch", True),
        "列红": snap.get("列红", False),
        "灯红": snap.get("灯红", False),
    }
