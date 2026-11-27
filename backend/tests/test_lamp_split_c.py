"""争用失败测：软硬两单拨同一盏灯时，不允许灯列/放行列互相覆盖。"""
from __future__ import annotations

import os
import tempfile
import threading
import uuid
from pathlib import Path

import pytest

_tmp = tempfile.mkdtemp(prefix="lamp-c-")
os.environ["数据目录"] = _tmp
os.environ["夹具目录"] = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "fixtures")
)

from app import seed  # noqa: E402
from app.db import 连接  # noqa: E402
from app.services import 端点  # noqa: E402


def _fresh_db() -> None:
    import app.db as db

    directory = Path(tempfile.mkdtemp(prefix="lamp-c-db-"))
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
    return f"ep-lamp-c-{uuid.uuid4().hex[:8]}"


def test_concurrent_soft_hard_toggles_keep_columns_together() -> None:
    _fresh_db()
    key = _key()
    端点.登记(
        {"端点键": key, "名称": "争用灯", "回调URL": f"https://c.example/{key}"}
    )

    errors: list[Exception] = []
    barrier = threading.Barrier(2)

    def worker(value: bool, source: str, rounds: int) -> None:
        try:
            barrier.wait(timeout=5)
            for _ in range(rounds):
                row = 端点.改启用(key, value, 来源=source)
                assert int(row["灯列"]) == (1 if value else 0)
                assert int(row["放行列"]) == int(row["灯列"])
        except Exception as exc:  # noqa: BLE001 - report thread failure
            errors.append(exc)

    t1 = threading.Thread(target=worker, args=(True, "软单", 12))
    t2 = threading.Thread(target=worker, args=(False, "硬单", 12))
    t1.start()
    t2.start()
    t1.join(timeout=20)
    t2.join(timeout=20)

    assert not t1.is_alive()
    assert not t2.is_alive()
    assert errors == []

    conn = 连接()
    try:
        row = dict(
            conn.execute(
                "SELECT * FROM 投递端点 WHERE 端点键=?", (key,)
            ).fetchone()
        )
    finally:
        conn.close()

    assert int(row["灯列"]) == int(row["放行列"]) == int(row["启用"])
    view = 端点.灯态视图(row)
    assert view["口径一致"] is True
    assert view["灯红"] is False
    assert view["拨红"] is False


def test_two_http_sessions_toggle_same_lamp() -> None:
    _fresh_db()
    pytest.importorskip("flask")
    from app.factory import create_app

    key = _key()
    app = create_app()
    admin = app.test_client()
    assert admin.post(
        "/api/登录", json={"账号": "admin", "密码": "123456"}
    ).status_code == 200
    assert admin.post(
        "/api/端点",
        json={"端点键": key, "名称": "双会话", "回调URL": "https://c-http.example/x"},
    ).status_code == 200

    first = app.test_client()
    second = app.test_client()
    for client in (first, second):
        assert client.post(
            "/api/登录", json={"账号": "admin", "密码": "123456"}
        ).status_code == 200

    errors: list[str] = []
    barrier = threading.Barrier(2)

    def toggle(client, enabled: bool, source: str) -> None:
        barrier.wait(timeout=5)
        for _ in range(5):
            resp = client.post(
                "/api/端点/启用",
                json={"端点键": key, "启用": enabled, "来源": source},
            )
            if resp.status_code != 200:
                errors.append(resp.get_data(as_text=True))
                return
            data = resp.get_json()
            if int(data["灯列"]) != int(data["放行列"]) or data.get("灯红"):
                errors.append(f"{source}: {data}")

    t1 = threading.Thread(target=toggle, args=(first, True, "软单"))
    t2 = threading.Thread(target=toggle, args=(second, False, "硬单"))
    t1.start()
    t2.start()
    t1.join(timeout=20)
    t2.join(timeout=20)

    assert errors == []
    rows = admin.get("/api/端点").get_json()
    row = next(r for r in rows if r["端点键"] == key)
    assert int(row["灯列"]) == int(row["放行列"]) == int(row["启用"])
    assert row["口径一致"] is True
    assert row["实际读列"] == "灯列"
