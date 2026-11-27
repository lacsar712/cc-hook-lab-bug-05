"""失败测乙：放行对账不得把跳过影子误标成“灯亮即已发”。"""
from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp(prefix="lamp-b-")
os.environ["数据目录"] = _tmp
os.environ["夹具目录"] = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "fixtures")
)

from app import seed  # noqa: E402
from app.db import 连接  # noqa: E402
from app.services import 端点, 互证, lamp  # noqa: E402


def _fresh_db() -> None:
    import app.db as db

    directory = Path(tempfile.mkdtemp(prefix="lamp-b-db-"))
    db.数据目录 = directory
    db.库路径 = directory / "投递台.db"
    seed.初始化库()


@pytest.fixture(autouse=True)
def _restore_db_globals():
    import app.db as db

    old_path = db.库路径
    old_dir = db.数据目录
    yield
    db.库路径 = old_path
    db.数据目录 = old_dir


def _key() -> str:
    return f"ep-lamp-b-{uuid.uuid4().hex[:8]}"


def _lit_split_endpoint() -> str:
    key = _key()
    端点.登记(
        {"端点键": key, "名称": "对账错列", "回调URL": f"https://b.example/{key}"}
    )
    端点.改启用(key, True)
    conn = 连接()
    try:
        端点.确保灯列(conn)
        conn.execute(
            "UPDATE 投递端点 SET 灯列=1, 放行列=0, 启用=1 WHERE 端点键=?",
            (key,),
        )
        conn.commit()
    finally:
        conn.close()
    return key


def test_reconcile_flags_column_split_red() -> None:
    _fresh_db()
    key = _lit_split_endpoint()

    report = 互证.跑一次()

    assert report.get("灯列对齐") is False
    assert report.get("列红") is True
    assert report.get("灯红") is True
    assert report.get("是否全部对齐") is False
    assert any(item.get("端点键") == key for item in report.get("错列明细", []))

    board = lamp.reconcile_display()
    assert board.get("列红") is True
    assert board.get("aligned") is False


def test_reconcile_does_not_count_shadow_as_delivered() -> None:
    _fresh_db()
    key = _key()
    端点.登记(
        {"端点键": key, "名称": "跳过影子", "回调URL": f"https://shadow.example/{key}"}
    )
    端点.改启用(key, True)

    eid = f"EVT-shadow-{uuid.uuid4().hex[:8]}"
    conn = 连接()
    try:
        conn.execute(
            "INSERT INTO 事件(事件号,事件类型,端点键,载荷摘要,优先级,状态,入队时,更新时) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (eid, "shadow.paid", key, "skip-shadow", "普通", "已投递", "t", "t"),
        )
        conn.commit()
    finally:
        conn.close()

    report = 互证.跑一次()
    assert report.get("跳过影子数", 0) >= 1
    assert report.get("假已发数", 0) >= 1
    assert report.get("列红") is True
    assert report.get("是否全部对齐") is False

    # 补上真实成功凭据后，账实才可转绿。
    conn = 连接()
    try:
        conn.execute(
            "INSERT INTO 投递尝试(尝试号,事件号,端点键,签名摘要,状态,响应码,说明,投递时) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (f"TRY-{uuid.uuid4().hex[:8]}", eid, key, "sig", "成功", 200, "ok", "t"),
        )
        conn.commit()
    finally:
        conn.close()

    fixed = 互证.跑一次()
    shadow_items = [x for x in fixed.get("跳过影子", []) if x.get("事件号") == eid]
    assert shadow_items == []
    assert fixed.get("是否全部对齐") is True


def test_reconcile_http_shows_red_column() -> None:
    _fresh_db()
    pytest.importorskip("flask")
    from app.factory import create_app

    key = _lit_split_endpoint()
    app = create_app()
    client = app.test_client()
    client.post("/api/登录", json={"账号": "admin", "密码": "123456"})
    response = client.post("/api/互证/跑")
    assert response.status_code == 200
    data = response.get_json()
    assert data["列红"] is True
    assert data["是否全部对齐"] is False
    assert key in response.get_data(as_text=True)
