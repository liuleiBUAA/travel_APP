#!/usr/bin/env python3
"""旅行名片与公开主页回归；留言接口已移除。"""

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


def _publish_companion(token: str) -> int:
    """发一条搭子帖供留言测试"""
    res = client.post("/api/companions/publish", headers=_auth(token), json={
        "user_name": "测试用户",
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
        "user_female_count": 0,
        "contact_wechat": "test_wx_001",
        "contact_consent": True,
    })
    assert res.status_code == 200, res.text
    data = res.json()
    assert data.get("success"), data
    return data["data"]["companion_id"] if "data" in data else data["companion_id"]


# ==================== 名片资料 ====================

def test_update_and_read_profile_card():
    u = _login("alice")
    res = client.post("/api/auth/update-profile", headers=_auth(u["token"]), json={
        "bio": "爱旅行爱摄影，求靠谱搭子",
        "budget_level": "舒适",
        "good_at_photo": "大师",
        "accommodation_pref": "可拼房",
        "driving": "愿意当司机",
        "mbti": "INTJ",
        "zodiac": "天蝎座",
        "tags": "早起党,美食控,持国际驾照"
    })
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["bio"] == "爱旅行爱摄影，求靠谱搭子"
    assert data["driving"] == "愿意当司机"
    assert data["mbti"] == "INTJ"
    assert data["zodiac"] == "天蝎座"
    assert data["tags"] == ["早起党", "美食控", "持国际驾照"]

    # /me 读回
    res = client.get("/api/auth/me", headers=_auth(u["token"]))
    assert res.status_code == 200
    me = res.json()
    assert me["budget_level"] == "舒适"
    assert me["mbti"] == "INTJ"
    assert me["zodiac"] == "天蝎座"
    assert me["tags"] == ["早起党", "美食控", "持国际驾照"]


def test_mbti_zodiac_invalid_rejected():
    u = _login("mbti_bad")
    res = client.post("/api/auth/update-profile", headers=_auth(u["token"]),
                      json={"mbti": "XXXX"})
    assert res.status_code == 400
    res = client.post("/api/auth/update-profile", headers=_auth(u["token"]),
                      json={"zodiac": "蛇夫座"})
    assert res.status_code == 400


def test_mbti_zodiac_clear_field():
    u = _login("mbti_clear")
    client.post("/api/auth/update-profile", headers=_auth(u["token"]),
                json={"mbti": "ENFP", "zodiac": "白羊座"})
    res = client.post("/api/auth/update-profile", headers=_auth(u["token"]),
                      json={"mbti": "", "zodiac": ""})
    assert res.status_code == 200
    assert res.json()["mbti"] is None
    assert res.json()["zodiac"] is None


def test_profile_invalid_option_rejected():
    u = _login("bob")
    res = client.post("/api/auth/update-profile", headers=_auth(u["token"]),
                      json={"budget_level": "土豪"})
    assert res.status_code == 400


def test_profile_clear_field():
    u = _login("carol")
    client.post("/api/auth/update-profile", headers=_auth(u["token"]), json={"driving": "不会开车"})
    res = client.post("/api/auth/update-profile", headers=_auth(u["token"]), json={"driving": ""})
    assert res.status_code == 200
    assert res.json()["driving"] is None


def test_bio_too_long_rejected():
    u = _login("dave")
    res = client.post("/api/auth/update-profile", headers=_auth(u["token"]),
                      json={"bio": "长" * 201})
    assert res.status_code == 400


def test_public_profile_no_login():
    u = _login("eve")
    client.post("/api/auth/update-profile", headers=_auth(u["token"]),
                json={"bio": "公开主页测试", "budget_level": "轻奢"})
    me = client.get("/api/auth/me", headers=_auth(u["token"])).json()

    res = client.get(f"/api/users/{me['user_id']}/profile")  # 不带token
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["bio"] == "公开主页测试"
    assert data["budget_level"] == "轻奢"
    assert "companion_count" in data
    # 公开主页不应泄露 openid
    assert "openid" not in data


def test_public_profile_404():
    res = client.get("/api/users/999999/profile")
    assert res.status_code == 404


# ==================== 详情页 author ====================

def test_detail_includes_author_card():
    u = _login("henry")
    client.post("/api/auth/update-profile", headers=_auth(u["token"]),
                json={"budget_level": "舒适", "driving": "愿意当司机"})
    cid = _publish_companion(u["token"])

    res = client.get(f"/api/companions/{cid}")
    assert res.status_code == 200
    author = res.json()["data"]["author"]
    assert author is not None
    assert author["budget_level"] == "舒适"
    assert author["driving"] == "愿意当司机"
    assert "openid" not in author
