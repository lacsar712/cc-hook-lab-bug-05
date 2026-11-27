from __future__ import annotations

import sqlite3
import threading
import uuid
from typing import Any

from app.db import 连接
from app.services import 校验
from app.services.时间 import 此刻

# 工程形态：灯与放行共用同一份灯列影子草稿，投递器只读“灯列”。
READ_COLUMN = "灯列"
RELEASE_COLUMN = "放行列"
LEGACY_COLUMN = "启用"
READ_COLUMN_REF = "live_flag"  # 对外读集合名；物理列仍是灯列。
_进程灯锁 = threading.RLock()


def 登记(body: dict) -> dict:
    端点键 = 校验.非空("端点键", body.get("端点键"))
    名称 = 校验.非空("名称", body.get("名称"))
    url = 校验.非空("回调URL", body.get("回调URL"))
    版本 = str(body.get("密钥版本") or "v1")
    说明 = str(body.get("说明") or "")
    conn = 连接()
    try:
        if conn.execute("SELECT 1 FROM 投递端点 WHERE 端点键=?", (端点键,)).fetchone():
            raise ValueError("端点键已存在")
        确保灯列(conn)
        conn.execute(
            "INSERT INTO 投递端点("
            "端点键,名称,回调URL,密钥版本,启用,说明,灯列,放行列,灯版本"
            ") VALUES (?,?,?,?,1,?,1,1,0)",
            (端点键, 名称, url, 版本, 说明),
        )
        conn.execute("INSERT INTO 操作留痕(时刻,操作,事件号,详情) VALUES (?,?,?,?)",
                     (此刻(), "登记端点", "", 端点键))
        conn.commit()
        row = dict(conn.execute("SELECT * FROM 投递端点 WHERE 端点键=?", (端点键,)).fetchone())
        row.update(灯态视图(row))
        return row
    finally:
        conn.close()


def _as_bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    text = str(value).strip().lower()
    if text in ("", "0", "false", "no", "off", "否", "关", "灭"):
        return False
    if text in ("1", "true", "yes", "on", "是", "开", "亮"):
        return True
    return bool(value)


def 改启用(端点键: str, 启用: bool, 来源: str = "") -> dict:
    # 同进程双会话/软硬两单串行化；跨进程仍由单条原子 UPDATE + busy_timeout 兜底。
    with _进程灯锁:
        return _改启用内(端点键, _as_bool(启用, False), 来源)


def _改启用内(端点键: str, 启用: bool, 来源: str = "") -> dict:
    conn = 连接()
    try:
        确保灯列(conn)
        value = 1 if 启用 else 0
        # 同一条 UPDATE 原子写三列，避免软/硬两张单各写一列后互相覆盖。
        cur = conn.execute(
            "UPDATE 投递端点 SET "
            "灯列=?, 放行列=?, 启用=?, 灯版本=COALESCE(灯版本,0)+1 "
            "WHERE 端点键=?",
            (value, value, value, 端点键),
        )
        if cur.rowcount == 0:
            raise ValueError("无此端点")
        source = str(来源 or "端点开关")
        conn.execute(
            "INSERT INTO 操作留痕(时刻,操作,事件号,详情) VALUES (?,?,?,?)",
            (此刻(), "拨灯", "", f"{source}:{端点键}:{value}"),
        )
        conn.commit()
        row = dict(conn.execute("SELECT * FROM 投递端点 WHERE 端点键=?", (端点键,)).fetchone())
        view = 灯态视图(row)
        row.update(view)
        row["拨红"] = bool(view["灯红"])
        return row
    finally:
        conn.close()


def 确保灯列(conn: sqlite3.Connection, *, 回填: bool | str = "missing") -> None:
    """补齐迁移列。

    新补的列必须从旧“启用”列回填；已经存在的错列不静默抹平，交由对账/回刷处理。
    """
    cols = {r[1] for r in conn.execute("PRAGMA table_info(投递端点)")}
    added_lamp = False
    added_release = False
    if "灯列" not in cols:
        conn.execute("ALTER TABLE 投递端点 ADD COLUMN 灯列 INTEGER NOT NULL DEFAULT 1")
        added_lamp = True
    if "放行列" not in cols:
        conn.execute("ALTER TABLE 投递端点 ADD COLUMN 放行列 INTEGER NOT NULL DEFAULT 1")
        added_release = True
    if "灯版本" not in cols:
        conn.execute("ALTER TABLE 投递端点 ADD COLUMN 灯版本 INTEGER NOT NULL DEFAULT 0")

    if 回填 is True:
        _对齐全部连接(conn)
    elif 回填 == "missing" and (added_lamp or added_release):
        if added_lamp:
            conn.execute("UPDATE 投递端点 SET 灯列=COALESCE(启用,1)")
        # 灯列是写入口；新补的放行列必须追平灯列，不能保留 DEFAULT 0 造成假跳过。
        conn.execute("UPDATE 投递端点 SET 放行列=灯列")
        conn.execute("UPDATE 投递端点 SET 启用=灯列")


def _row_keys(ep: Any) -> set[str]:
    if ep is None:
        return set()
    if isinstance(ep, dict):
        return set(ep.keys())
    try:
        return set(ep.keys())
    except Exception:
        return set()


def _raw(ep: Any, key: str, default: Any = None) -> Any:
    if ep is None:
        return default
    if isinstance(ep, dict):
        return ep.get(key, default)
    try:
        return ep[key]
    except (KeyError, IndexError, TypeError):
        return default


def _as_int(value: Any, default: int = 0) -> int:
    try:
        if value is None or value == "":
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


def 灯态视图(ep: Any) -> dict:
    """统一端点灯、放行、旧启用列的口径，并给出红/绿/灰状态。"""
    keys = _row_keys(ep)
    legacy = _as_int(_raw(ep, LEGACY_COLUMN, 1), 1) if LEGACY_COLUMN in keys else 1
    if READ_COLUMN in keys:
        lamp = _as_int(_raw(ep, READ_COLUMN), legacy)
    else:
        lamp = legacy
    if RELEASE_COLUMN in keys:
        release = _as_int(_raw(ep, RELEASE_COLUMN), lamp)
    else:
        release = lamp

    legacy = 1 if legacy == 1 else 0
    lamp = 1 if lamp == 1 else 0
    release = 1 if release == 1 else 0
    consistent = lamp == release == legacy
    red = not consistent
    on = lamp == 1
    color = "红" if red else ("绿" if on else "灰")
    tone = "bad" if red else ("ok" if on else "muted")
    return {
        # 对外“启用”永远以灯写入的灯列为准。
        "启用": lamp,
        "enabled": bool(lamp),
        "灯亮": on,
        "lamp_on": on,
        "灯列": lamp,
        "lamp_column": lamp,
        "放行列": release,
        "release_column": release,
        "旧启用列": legacy,
        "原始启用列": legacy,
        "实际读列": READ_COLUMN,
        "读列": READ_COLUMN,
        "read_column": READ_COLUMN,
        "read_column_ref": READ_COLUMN_REF,
        "口径一致": consistent,
        "columns_aligned": consistent,
        "灯红": red,
        "列红": red,
        "拨红": red,
        "lamp_red": red,
        "column_red": red,
        "灯色": color,
        "颜色": color,
        "tone": tone,
        "可发送": on and consistent,
        "sendable": on and consistent,
        "放行值": release if consistent else lamp,
    }


def 放行值(ep: Any) -> int:
    # 兼容旧调用；有效放行口径与灯列一致。错列时先由投递/对账执行回刷。
    return int(灯态视图(ep)["放行值"])


def 灯列值(ep: Any) -> int:
    return int(灯态视图(ep)["灯列"])


def _对齐单行连接(conn: sqlite3.Connection, 端点键: str) -> dict:
    row = conn.execute("SELECT * FROM 投递端点 WHERE 端点键=?", (端点键,)).fetchone()
    if not row:
        raise ValueError("无此端点")
    data = dict(row)
    lamp = _as_int(data.get(READ_COLUMN), _as_int(data.get(LEGACY_COLUMN), 1))
    lamp = 1 if lamp == 1 else 0
    conn.execute(
        "UPDATE 投递端点 SET 灯列=?, 放行列=?, 启用=?, "
        "灯版本=COALESCE(灯版本,0)+1 WHERE 端点键=?",
        (lamp, lamp, lamp, 端点键),
    )
    row = conn.execute("SELECT * FROM 投递端点 WHERE 端点键=?", (端点键,)).fetchone()
    out = dict(row)
    out.update(灯态视图(out))
    return out


def _对齐全部连接(conn: sqlite3.Connection) -> int:
    确保灯列(conn, 回填=False)
    rows = conn.execute("SELECT 端点键 FROM 投递端点").fetchall()
    for row in rows:
        _对齐单行连接(conn, row["端点键"])
    return len(rows)


def 对齐灯列(端点键: str | None = None) -> dict:
    conn = 连接()
    try:
        table_exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='投递端点'"
        ).fetchone()
        if not table_exists:
            return {
                "ok": True,
                "对齐端点数": 0,
                "端点": [],
                "列红": False,
                "灯红": False,
                "aligned": True,
                "表存在": False,
            }
        确保灯列(conn)
        if 端点键 is not None:
            row = _对齐单行连接(conn, 端点键)
            conn.commit()
            return row
        count = _对齐全部连接(conn)
        conn.commit()
        rows = [dict(r) for r in conn.execute("SELECT * FROM 投递端点 ORDER BY 端点键").fetchall()]
        for row in rows:
            row.update(灯态视图(row))
        return {"ok": True, "对齐端点数": count, "端点": rows, "列红": False, "灯红": False, "aligned": True}
    finally:
        conn.close()


def 灯列审计(conn: sqlite3.Connection) -> dict:
    table_exists = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='投递端点'"
    ).fetchone()
    if not table_exists:
        # 纯灯元数据单测可能只建了投递元表；此时没有端点可审计，不能把“无表”误判成错列。
        return {
            "aligned": True,
            "灯列对齐": True,
            "口径一致": True,
            "columns_aligned": True,
            "错列明细": [],
            "错列数": 0,
            "灯红": False,
            "列红": False,
            "拨红": False,
            "lamp_red": False,
            "column_red": False,
            "表存在": False,
        }
    确保灯列(conn)
    items: list[dict] = []
    for row in conn.execute("SELECT * FROM 投递端点 ORDER BY 端点键").fetchall():
        item = dict(row)
        view = 灯态视图(item)
        if view["灯红"]:
            items.append(
                {
                    "端点键": item.get("端点键"),
                    "名称": item.get("名称"),
                    "启用": view["旧启用列"],
                    "灯列": view["灯列"],
                    "放行列": view["放行列"],
                    "实际读列": READ_COLUMN,
                    "灯色": view["灯色"],
                }
            )
    red = bool(items)
    return {
        "aligned": not red,
        "灯列对齐": not red,
        "口径一致": not red,
        "columns_aligned": not red,
        "错列明细": items,
        "错列数": len(items),
        "灯红": red,
        "列红": red,
        "拨红": red,
        "lamp_red": red,
        "column_red": red,
    }


def 记录错列回刷(conn: sqlite3.Connection, 端点键: str, 事件号: str = "", 详情: str = "") -> None:
    """留痕并把错列状态归档到投递元，避免静默成功。"""
    stamp = 此刻()
    token = uuid.uuid4().hex[:12]
    conn.execute(
        "INSERT INTO 操作留痕(时刻,操作,事件号,详情) VALUES (?,?,?,?)",
        (stamp, "灯列错列回刷", 事件号, f"{端点键}:{详情 or '灯列/放行列/启用不一致'}"),
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS 投递元 (键 TEXT PRIMARY KEY, 值 TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO 投递元(键,值) VALUES (?,?) "
        "ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (
            f"lamp_archive_delivery_{token}",
            f"{stamp}|{端点键}|{事件号}|{详情}",
        ),
    )
