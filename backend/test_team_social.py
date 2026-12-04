#!/usr/bin/env python3
"""保留的浏览去重与点赞回归；组队/机票接口已移除。"""

import os
import sys
import types
from pathlib import Path

os.environ["DEV_AUTH"] = "1"
sys.path.insert(0, str(Path(__file__).parent))

import tempfile
_test_directory = tempfile.TemporaryDirectory()
TEST_DB = Path(_test_directory.name) / 'test.db'

import database as _database_mod
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

_test_engine = create_engine(f"sqlite:///{TEST_DB}", connect_args={"check_same_thread": False})
_database_mod.engine = _test_engine
_database_mod.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=_test_engine)
_database_mod.DATABASE_PATH = str(TEST_DB)
# 显式在测试引擎上建表（保证与其他测试文件同进程运行时也有表）
import models as _models  # noqa: F401  注册所有模型到 Base.metadata
_database_mod.Base.metadata.create_all(bind=_test_engine)


def _install_harness_stub():
    harness_pkg = types.ModuleType("harness")

    class _H:
        def on(self, event):
            def deco(fn):
                return fn
            return deco

        def api_guard(self, fn):
            return fn

        def record_violation(self, *a, **k):
            pass

        def validate_route_json(self, *a, **k):
            return []

        def validate_companion_data(self, *a, **k):
            return []

    harness_pkg.harness = _H()
    constraints = types.ModuleType("harness.constraints")

    class PermissionBoundary:
        pass

    constraints.PermissionBoundary = PermissionBoundary
    harness_pkg.constraints = constraints
    sys.modules["harness"] = harness_pkg
    sys.modules["harness.constraints"] = constraints


_install_harness_stub()

from fastapi.testclient import TestClient
import main

client = TestClient(main.app)


# ==================== 辅助 ====================

def _login(code: str) -> dict:
    res = client.post("/api/auth/wx-login", json={"code": code, "nickname": f"用户{code}"})
    assert res.status_code == 200, res.text
    data = res.json()
    return {"token": data["token"], "user_id": data["user"]["user_id"] if "user" in data else data.get("user_id")}


def _auth(token: str) -> dict:
    return {"Authorization": token}


def _set_wechat(token: str, wx: str):
    res = client.post("/api/auth/update-profile", headers=_auth(token), json={"wechat_id": wx})
    assert res.status_code == 200, res.text


def _publish(token: str, people_max: int = 2) -> int:
    res = client.post("/api/companions/publish", headers=_auth(token), json={
        "user_name": "队长",
        "route_json": {"cities": ["巴黎"], "itinerary": []},
        "travel_date": "2026-12-01",
        "duration_days": 10,
        "flexibility_days": 3,
        "seeking": {"people_min": 1, "people_max": people_max, "gender": "不限"},
        "transport_mode": "自驾为主",
        "accommodation": "可拼房",
        "budget_level": "舒适",
        "good_at_photo": "擅长",
        "user_male_count": 1,
        "user_female_count": 0,
        "contact_wechat": "leader_wx",
        "contact_consent": True,
    })
    assert res.status_code == 200, res.text
    data = res.json()
    return data["data"]["companion_id"] if "data" in data else data["companion_id"]


# ==================== 组队主流程 ====================


# ==================== 浏览 / 点赞 ====================

def test_view_count_dedup():
    leader = _login("t_leader7")
    cid = _publish(leader["token"])
    u = _login("t_viewer7")

    # 匿名浏览不计数
    r = client.post(f"/api/companions/{cid}/view")
    assert r.status_code == 200
    assert r.json()["view_count"] == 0

    # 登录浏览 +1
    r = client.post(f"/api/companions/{cid}/view", headers=_auth(u["token"]))
    assert r.json()["view_count"] == 1
    # 同人再浏览不重复计数
    r = client.post(f"/api/companions/{cid}/view", headers=_auth(u["token"]))
    assert r.json()["view_count"] == 1

    # 另一人 +1
    u2 = _login("t_viewer7b")
    r = client.post(f"/api/companions/{cid}/view", headers=_auth(u2["token"]))
    assert r.json()["view_count"] == 2


def test_like_toggle():
    leader = _login("t_leader8")
    cid = _publish(leader["token"])
    u = _login("t_liker8")

    # 未登录不能点赞
    r = client.post(f"/api/companions/{cid}/like")
    assert r.status_code in (401, 403, 422)

    # 点赞
    r = client.post(f"/api/companions/{cid}/like", headers=_auth(u["token"]))
    assert r.status_code == 200, r.text
    assert r.json()["liked"] is True
    assert r.json()["like_count"] == 1

    # 再点 = 取消
    r = client.post(f"/api/companions/{cid}/like", headers=_auth(u["token"]))
    assert r.json()["liked"] is False
    assert r.json()["like_count"] == 0

    # 详情页 liked_by_me 反映状态
    client.post(f"/api/companions/{cid}/like", headers=_auth(u["token"]))
    detail = client.get(f"/api/companions/{cid}", headers=_auth(u["token"])).json()["data"]
    assert detail["like_count"] == 1
    assert detail["liked_by_me"] is True
    assert "team" not in detail
