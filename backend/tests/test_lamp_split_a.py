"""失败测甲：灯亮的端点必须真的被发送。

复现夹具：端点名册亮灯，但投递器读旧的“放行列”，导致事件停在跳过/待投。
"""
from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp(prefix="lamp-a-")
os.environ["数据目录"] = _tmp
os.environ["夹具目录"] = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "fixtures")
)

from app import seed
from app.db import 连接
from app.services import 端点, 入队, 投递, 签名目录


def _fresh_db() -> None:
    import app.db as db

    directory = Path(tempfile.mkdtemp(prefix="lamp-a-db-"))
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


def _key(prefix: str = "ep-lamp-a") -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


def _register_lit_endpoint() -> str:
    key = _key()
    端点.登记(
        {
            "端点键": key,
            "名称": "灯亮却不发复现",
            "回调URL": f"https://lamp-a.example/{key}",
        }
    )
    row = 端点.改启用(key, True)
    assert int(row["灯列"]) == 1
    return key


def test_lit_lamp_writes_consistent_columns() -> None:
    _fresh_db()
    key = _register_lit_endpoint()
    rows = [r for r in 签名目录.端点列表() if r["端点键"] == key]
    assert len(rows) == 1
    row = rows[0]

    assert row["实际读列"] == "灯列"
    assert row["读列"] == "灯列"
    assert int(row["启用"]) == 1
    assert int(row["灯列"]) == 1
    assert int(row["放行列"]) == 1
    assert row["口径一致"] is True
    assert row["灯红"] is False
    assert row["可发送"] is True


def test_lit_lamp_endpoint_really_delivers() -> None:
    _fresh_db()
    key = _register_lit_endpoint()
    event = 入队.建事件(
        {
            "事件类型": "invoice.paid",
            "端点键": key,
            "载荷摘要": "lamp-on-must-send",
        }
    )
    eid = event["事件号"]

    result = 投递.投递一次(eid)

    assert result["状态"] == "成功"
    detail = 签名目录.事件一条(eid)
    assert detail["状态"] == "已投递"
    assert detail["实际发出"] is True
    assert detail["是否真发出"] is True
    assert detail["灯亮"] is True
    assert detail["实际读列"] == "灯列"
    assert any(a["状态"] == "成功" for a in detail["尝试"])


def test_split_columns_are_red_instead_of_fake_green() -> None:
    _fresh_db()
    key = _register_lit_endpoint()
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

    row = next(r for r in 签名目录.端点列表() if r["端点键"] == key)
    assert row["口径一致"] is False
    assert row["灯红"] is True
    assert row["列红"] is True
    assert row["灯色"] == "红"
    assert row["可发送"] is False

    # 选择“灯列”为唯一写读集合后，错列要留痕/回刷，亮灯端点仍必须真发。
    event = 入队.建事件(
        {
            "事件类型": "invoice.paid",
            "端点键": key,
            "载荷摘要": "split-refresh-send",
        }
    )
    result = 投递.投递一次(event["事件号"])
    assert result["状态"] == "成功"

    fixed = next(r for r in 签名目录.端点列表() if r["端点键"] == key)
    assert int(fixed["灯列"]) == int(fixed["放行列"]) == int(fixed["启用"]) == 1
    assert fixed["灯红"] is False
    detail = 签名目录.事件一条(event["事件号"])
    assert detail["实际发出"] is True


def test_http_lit_lamp_delivery() -> None:
    _fresh_db()
    pytest.importorskip("flask")
    from app.factory import create_app

    app = create_app()
    client = app.test_client()
    assert client.post("/api/登录", json={"账号": "admin", "密码": "123456"}).status_code == 200

    key = _key("ep-lamp-a-http")
    client.post(
        "/api/端点",
        json={"端点键": key, "名称": "HTTP灯", "回调URL": "https://example.local/a"},
    )
    toggle = client.post("/api/端点/启用", json={"端点键": key, "启用": True})
    assert toggle.status_code == 200
    assert toggle.get_json()["灯红"] is False

    enqueued = client.post(
        "/api/事件/入队",
        json={"事件类型": "invoice.paid", "端点键": key, "载荷摘要": "http-a"},
    )
    eid = enqueued.get_json()["事件号"]
    sent = client.post("/api/投递", json={"事件号": eid})
    assert sent.status_code == 200, sent.get_data(as_text=True)
    assert sent.get_json()["状态"] == "成功"
