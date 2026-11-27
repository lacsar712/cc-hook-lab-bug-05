from __future__ import annotations

from app.db import 连接
from app.services.时间 import 此刻
from app.services import 端点


def _审计连接(conn, t: str | None = None) -> dict:
    t = t or 此刻()
    端点.确保灯列(conn)
    总 = conn.execute("SELECT COUNT(*) AS c FROM 事件").fetchone()["c"]
    已 = conn.execute("SELECT COUNT(*) AS c FROM 事件 WHERE 状态='已投递'").fetchone()["c"]
    死 = conn.execute("SELECT COUNT(*) AS c FROM 事件 WHERE 状态='死信'").fetchone()["c"]
    待 = conn.execute("SELECT COUNT(*) AS c FROM 事件 WHERE 状态 IN ('待投','投递中')").fetchone()["c"]
    匣 = conn.execute("SELECT COUNT(*) AS c FROM 死信 WHERE 状态='待处置'").fetchone()["c"]

    column_audit = 端点.灯列审计(conn)

    # 已投递必须有成功投递凭据；不能因为名册灯亮就把跳过影子算成已发。
    shadow_rows = conn.execute(
        """
        SELECT e.事件号, e.端点键, e.状态 AS 事件状态,
               COALESCE(a.尝试数, 0) AS 尝试数,
               COALESCE(a.成功数, 0) AS 成功数,
               COALESCE(a.跳过数, 0) AS 跳过数
        FROM 事件 e
        LEFT JOIN (
          SELECT 事件号,
                 COUNT(*) AS 尝试数,
                 SUM(CASE WHEN 状态='成功' THEN 1 ELSE 0 END) AS 成功数,
                 SUM(CASE WHEN 状态='跳过' THEN 1 ELSE 0 END) AS 跳过数
          FROM 投递尝试 GROUP BY 事件号
        ) a ON a.事件号 = e.事件号
        WHERE e.状态='已投递' AND COALESCE(a.成功数, 0) = 0
        ORDER BY e.更新时 DESC
        """
    ).fetchall()
    shadows = [dict(r) for r in shadow_rows]
    shadow_count = len(shadows)
    skip_count = conn.execute(
        "SELECT COUNT(*) AS c FROM 投递尝试 WHERE 状态='跳过'"
    ).fetchone()["c"]

    账实对齐 = 死 == 匣 and 已 + 死 + 待 <= 总
    aligned = bool(账实对齐 and column_audit["灯列对齐"] and shadow_count == 0)
    red = bool(column_audit["列红"] or shadow_count)

    reasons = []
    if 死 != 匣:
        reasons.append("死信匣与事件死信数不一致")
    if 已 + 死 + 待 > 总:
        reasons.append("水位异常")
    if not column_audit["灯列对齐"]:
        reasons.append("灯列与放行列分裂")
    if shadow_count:
        reasons.append("存在无成功凭据的已投递/跳过影子")
    说明 = "；".join(reasons) if reasons else "事件/投递/死信/灯列口径对齐"

    return {
        "时刻": t,
        "事件总数": 总,
        "已投递数": 已,
        "死信数": 死,
        "待投数": 待,
        "死信匣待处置": 匣,
        "是否对齐": aligned,
        "是否全部对齐": aligned,
        "aligned": aligned,
        "说明": 说明,
        "明细": {
            "总": 总,
            "已": 已,
            "死": 死,
            "待": 待,
            "匣": 匣,
            "跳过": skip_count,
            "跳过影子": shadow_count,
            "错列": column_audit["错列数"],
        },
        "灯列对齐": column_audit["灯列对齐"],
        "口径一致": column_audit["口径一致"],
        "columns_aligned": column_audit["口径一致"],
        "错列数": column_audit["错列数"],
        "错列明细": column_audit["错列明细"],
        "跳过数": int(skip_count or 0),
        "skip_count": int(skip_count or 0),
        "跳过影子数": shadow_count,
        "shadow_count": shadow_count,
        "跳过影子": shadows,
        "shadows": shadows,
        "假已发数": shadow_count,
        "fake_sent_count": shadow_count,
        "灯红": red,
        "列红": red,
        "拨红": red,
        "lamp_red": red,
        "column_red": red,
    }


def 审计快照() -> dict:
    """只读联查，不写互证批次；供灯面板/对账展示复用同一口径。"""
    conn = 连接()
    try:
        return _审计连接(conn)
    finally:
        conn.close()


def 跑一次() -> dict:
    t = 此刻()
    conn = 连接()
    try:
        report = _审计连接(conn, t)
        conn.execute(
            "INSERT INTO 互证批次(时刻,事件总数,已投递数,死信数,待投数,是否对齐,说明) "
            "VALUES (?,?,?,?,?,?,?)",
            (
                t,
                report["事件总数"],
                report["已投递数"],
                report["死信数"],
                report["待投数"],
                1 if report["是否对齐"] else 0,
                report["说明"],
            ),
        )
        conn.commit()
        return report
    finally:
        conn.close()
