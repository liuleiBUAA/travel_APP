"""Contact quota integration tests. All connections use disposable SQLite files."""
import os
import sys
import tempfile
import types
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import database

# main initializes on import: redirect BEFORE importing it, never open the real DB.
_bootstrap = tempfile.TemporaryDirectory()
database.engine = create_engine(f'sqlite:///{_bootstrap.name}/bootstrap.db')
database.DATABASE_PATH = f'{_bootstrap.name}/bootstrap.db'
database.SessionLocal = sessionmaker(bind=database.engine)
class Harness:
    def on(self, event):
        return lambda fn: fn
    def api_guard(self, fn):
        return fn
    def validate_companion_data(self, data):
        return []
    def validate_route_json(self, data):
        return []
h = types.ModuleType('harness')
h.harness = Harness()
hc = types.ModuleType('harness.constraints')
hc.PermissionBoundary = type('PermissionBoundary', (), {})
sys.modules['harness'] = h
sys.modules['harness.constraints'] = hc
import models
import main
from fastapi.testclient import TestClient
from services.auth_service import create_token

@pytest.fixture
def env(tmp_path, monkeypatch):
    engine = create_engine(f'sqlite:///{tmp_path}/test.db', connect_args={'check_same_thread': False, 'timeout': 30})
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(database, 'engine', engine)
    monkeypatch.setattr(database, 'SessionLocal', factory)
    monkeypatch.setattr(database, 'DATABASE_PATH', str(tmp_path / 'test.db'))
    models.Base.metadata.create_all(engine)
    with factory() as db:
        db.add_all([models.User(id=i, openid=f'test{i}', nickname=f'用户{i}', wechat_id=f'private{i}') for i in range(1, 16)])
        db.commit()
    client = TestClient(main.app)
    def auth(uid=1):
        return {'Authorization': create_token(uid, f'test{uid}')}
    def publish(uid=2, consent=True, wechat='wx-secret'):
        payload = {'route_json': {'cities': ['北京·朝阳区'], 'itinerary': []}, 'travel_date': '2026-12-01', 'duration_days': 3, 'contact_wechat': wechat}
        if consent is not None:
            payload['contact_consent'] = consent
        response = client.post('/api/companions/publish', json=payload, headers=auth(uid))
        assert response.status_code == 200, response.text
        return response.json()['companion_id']
    yield client, factory, auth, publish
    client.close()
    engine.dispose()


def test_membership_defaults_and_no_purchase_routes(env):
    client, _, auth, _ = env
    response = client.get('/api/membership', headers=auth())
    assert response.status_code == 200
    data = response.json()
    assert data['tier'] == 'free'
    assert (data['contact_limit'], data['contact_used'], data['contact_remaining']) == (3, 0, 3)
    assert data['pricing_pending'] is True
    assert {k: v['contact_limit'] for k, v in data['tiers'].items()} == {'free': 3, 'basic': 20, 'vip': 60}
    assert all(v['name'] for v in data['tiers'].values())
    paths = main.app.openapi()['paths']
    assert '/api/membership/buy' not in paths


def test_contact_status_unlock_and_cross_post_lifetime(env):
    client, factory, auth, publish = env
    cid = publish()
    path = f'/api/companions/{cid}/contact'
    assert client.get(path).status_code == 401
    locked = client.get(path, headers=auth()).json()
    assert locked['unlocked'] is False and 'wechat_id' not in locked
    assert locked['contact_used'] == 0
    first = client.post(path, headers=auth())
    assert first.status_code == 200, first.text
    assert first.json()['wechat_id'] == 'wx-secret'
    assert first.json()['contact_remaining'] == 2
    other = publish(wechat='wx-new')
    again = client.post(f'/api/companions/{other}/contact', headers=auth()).json()
    assert again['wechat_id'] == 'wx-new' and again['contact_used'] == 1
    assert client.get(path, headers=auth()).json()['wechat_id'] == 'wx-secret'
    own = client.post(path, headers=auth(2)).json()
    assert own['wechat_id'] == 'wx-secret' and own['contact_used'] == 0


@pytest.mark.parametrize('consent,wechat,reason', [(False, 'hidden', '授权'), (None, 'legacy', '授权'), (True, '', '微信')])
def test_unavailable_never_charges_or_falls_back_to_profile(env, consent, wechat, reason):
    client, _, auth, publish = env
    cid = publish(consent=consent, wechat=wechat)
    path = f'/api/companions/{cid}/contact'
    status = client.get(path, headers=auth())
    assert status.status_code == 200
    data = status.json()
    assert data['available'] is False and reason in data['reason']
    assert 'wechat_id' not in data and data['contact_used'] == 0
    denied = client.post(path, headers=auth())
    assert denied.status_code == 403 and reason in denied.json()['detail']
    assert client.get('/api/membership', headers=auth()).json()['contact_used'] == 0


def test_removed_social_routes_and_private_public_payloads(env):
    client, _, auth, publish = env
    cid = publish()
    paths = main.app.openapi()['paths']
    assert not any(any(token in p for token in ('comments', 'exchanges', '/team', 'flight-status')) for p in paths)
    for path in ['/api/companions/list', '/api/companions/search?keyword=北京', f'/api/companions/{cid}', '/api/users/2/profile', '/api/companions/my']:
        response = client.get(path, headers=auth(2))
        assert response.status_code == 200, response.text
        assert all(secret not in response.text for secret in ('wx-secret', 'private2', 'wechat_id', 'contact_wechat', '"team"', 'flight_status', 'exchange'))
    matched = client.post('/api/companions/match', headers=auth(), json={'route_json': {'cities': ['北京']}, 'travel_date': '2026-12-01', 'match_mode': 'fuzzy'})
    assert matched.status_code == 200, matched.text
    assert str(cid) in matched.text
    assert 'wx-secret' not in matched.text and '"team"' not in matched.text
    # Browsing behavior and domestic place normalization remain live.
    assert client.post(f'/api/companions/{cid}/view', headers=auth()).json()['view_count'] == 1
    assert client.post(f'/api/companions/{cid}/view', headers=auth()).json()['view_count'] == 1


def test_concurrent_duplicate_unlock_only_charges_once(env):
    client, _, auth, publish = env
    cids = [publish() for _ in range(8)]
    def unlock(cid):
        return client.post(f'/api/companions/{cid}/contact', headers=auth())
    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(unlock, cids))
    assert [r.status_code for r in responses] == [200] * 8
    assert client.get('/api/membership', headers=auth()).json()['contact_used'] == 1


def test_concurrent_distinct_publishers_cannot_exceed_limit(env):
    client, _, auth, publish = env
    cids = [publish(uid=i) for i in range(2, 12)]
    with ThreadPoolExecutor(max_workers=10) as pool:
        responses = list(pool.map(lambda cid: client.post(f'/api/companions/{cid}/contact', headers=auth()), cids))
    assert sorted(r.status_code for r in responses) == [200] * 3 + [403] * 7
    assert all('额度' in r.json()['detail'] for r in responses if r.status_code == 403)
    membership = client.get('/api/membership', headers=auth()).json()
    assert membership['contact_used'] == 3 and membership['contact_remaining'] == 0
