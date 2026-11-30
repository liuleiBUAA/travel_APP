#!/usr/bin/env python3
"""私密微信资料回归（交换申请已移除；联系额度测试位于 tests/test_contact_quotas.py）。"""

import os
import sys
import types
from pathlib import Path

os.environ["DEV_AUTH"] = "1"  # 测试用 dev 模式登录
sys.path.insert(0, str(Path(__file__).parent))

# 测试用独立数据库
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
import models
_database_mod.Base.metadata.create_all(bind=_test_engine)


def _install_harness_stub():
    """本地无 harness 模块（只在生产服务器有），注入桩"""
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


def _login(code: str) -> dict:
    """dev 模式登录（未配 WX_MINI_APPID 时任意 code 模拟 openid）"""
    res = client.post("/api/auth/wx-login", json={"code": code, "nickname": f"用户{code}"})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["success"]
    return {"token": data["token"], "user_id": data["user"]["user_id"] if "user" in data else data.get("user_id")}


def _auth(token: str) -> dict:
    return {"Authorization": token}


def _set_wechat(token: str, wechat: str):
    res = client.post("/api/auth/update-profile", headers=_auth(token), json={"wechat_id": wechat})
    assert res.status_code == 200, res.text


def _publish(token: str) -> int:
    res = client.post("/api/companions/publish", headers=_auth(token), json={
        "user_name": "帖主",
        "route_json": {"cities": ["巴黎"], "itinerary": []},
        "travel_date": "2026-12-01",
        "duration_days": 10,
        "flexibility_days": 3,
        "seeking": {"people_min": 1, "people_max": 2, "gender": "不限"},
        "transport_mode": "自驾为主",
        "accommodation": "可拼房",
        "budget_level": "舒适",
        "good_at_photo": "擅长",
        "user_male_count": 1,
        "user_female_count": 0
    })
    assert res.status_code == 200, res.text
    data = res.json()
    return data["data"]["companion_id"] if "data" in data else data["companion_id"]


# ==================== 微信号私密性 ====================

def test_wechat_id_saved_and_visible_to_self_only():
    u = _login("wx_self")
    _set_wechat(u["token"], "my_secret_wx")
    me = client.get("/api/auth/me", headers=_auth(u["token"])).json()
    assert me["wechat_id"] == "my_secret_wx"
    # 公开主页不泄露
    res = client.get(f"/api/users/{u['user_id']}/profile")
    assert res.status_code == 200
    assert "wechat_id" not in res.text
