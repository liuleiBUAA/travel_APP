"""Contact quota integration tests. All connections use disposable SQLite files."""
import os
import sys
import tempfile
import types
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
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
models.Base.metadata.create_all(database.engine)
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
    def publish(uid=2, wechat='wx-secret'):
        payload = {**PUBLISH_ROUTE, 'contact_wechat': wechat, 'contact_consent': True}
        response = client.post('/api/companions/publish', json=payload, headers=auth(uid))
        assert response.status_code == 200, response.text
        return response.json()['companion_id']
    yield client, factory, auth, publish
    client.close()
    engine.dispose()


PUBLISH_ROUTE = {'route_json': {'cities': ['北京·朝阳区'], 'itinerary': []},
                 'travel_date': '2026-12-01', 'duration_days': 3}


def seed_legacy_post(factory, wechat=None, consent=False):
    # Old rows intentionally bypass today's required-contact publish policy.
    with factory() as db:
        post = models.Companion(user_id='2', user_name='用户2', route_json='{"cities":["北京"]}',
                                travel_date=date(2026, 12, 1), duration_days=3, seeking='{}',
                                contact_wechat=wechat, contact_consent=consent)
        db.add(post)
        db.commit()
        return post.id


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


@pytest.mark.parametrize('enabled', [False, True])
def test_legacy_membership_status_preserves_read_only_guide_contract(env, monkeypatch, enabled):
    from services import permission_service
    client, factory, auth, _ = env
    monkeypatch.setattr(permission_service, 'ENABLE_MEMBERSHIP', enabled)
    expires = datetime(2099, 1, 1)
    with factory() as db:
        db.add(models.UserMembership(user_id='1', tier='basic', guide_used=4,
                                     publish_used=2, expired_at=expires))
        db.commit()
    # permission_service imports database.get_db itself, not FastAPI dependencies.
    # The env fixture redirects both engine and SessionLocal before any call.
    calls = []
    original = permission_service.get_tier_status
    def tracked_status(uid):
        calls.append(uid)
        return original(uid)
    monkeypatch.setattr(permission_service, 'get_tier_status', tracked_status)
    assert client.get('/api/membership/status').status_code == 401
    response = client.get('/api/membership/status?user_id=2', headers=auth())
    assert response.status_code == 200, response.text
    data = response.json()
    assert calls == ['1']
    assert data['success'] is True
    assert data['tier'] == ('basic' if enabled else 'free')
    assert data['tier_name'] == permission_service.TIERS[data['tier']]['name']
    assert data['expired_at'] == (expires.isoformat() if enabled else None)
    assert set(data['features']) == set(permission_service.FEATURES)
    guide = data['features']['ai_guide']
    assert guide['allowed'] is True
    assert guide['remaining'] == (6 if enabled else -1)
    assert 'note' in guide
    assert data['features']['guide_library']['allowed'] is True
    assert 'tiers' not in data
    assert 'price' not in response.text and 'guide_addon' not in response.text
    paths = main.app.openapi()['paths']
    assert set(paths['/api/membership/status']) == {'get'}
    assert '/api/tiers' not in paths and '/api/membership/buy' not in paths
    # The new contact quota endpoint remains separate and unchanged.
    quota = client.get('/api/membership', headers=auth()).json()
    assert quota['tier'] == 'basic' and quota['contact_limit'] == 20
    with factory() as db:
        membership = db.query(models.UserMembership).filter_by(user_id='1').one()
        assert (membership.guide_used, membership.publish_used, membership.expired_at) == (4, 2, expires)
        assert db.query(models.ContactUnlock).count() == 0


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


@pytest.mark.parametrize('consent,wechat,reason', [(False, 'legacy-private', '授权'), (False, None, '授权'), (True, '', '微信')])
def test_unavailable_never_charges_or_falls_back_to_profile(env, consent, wechat, reason):
    client, factory, auth, _ = env
    cid = seed_legacy_post(factory, wechat, consent)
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
    # Browsing behavior and domestic place normalization remain live; views are visible to the publisher only.
    assert client.post(f'/api/companions/{cid}/view', headers=auth()).json()['view_count'] is None
    assert client.post(f'/api/companions/{cid}/view', headers=auth()).json()['view_count'] is None
    mine = client.get('/api/companions/my', headers=auth(2)).json()['data']
    assert next(r for r in mine if r['companion_id'] == cid)['view_count'] == 1


@pytest.mark.parametrize('surface', ['list', 'search', 'match', 'my', 'detail'])
def test_public_trip_counts_follow_real_views_and_likes_without_team(env, surface):
    client, factory, auth, publish = env
    cid = publish()

    def assert_counts(views, likes):
        if surface == 'match':
            response = client.post('/api/companions/match', headers=auth(), json={
                'route_json': {'cities': ['北京']}, 'travel_date': '2026-12-01',
                'match_mode': 'fuzzy',
            })
        else:
            path = {'list': '/api/companions/list',
                    'search': '/api/companions/search?keyword=北京&recruiting_only=false',  # 测试帖日期已过，关掉「只看缺人」
                    'my': '/api/companions/my',
                    'detail': f'/api/companions/{cid}'}[surface]
            response = client.get(path, headers=auth(2) if surface == 'my' else {})
        assert response.status_code == 200, response.text
        assert '"team"' not in response.text
        assert 'wx-secret' not in response.text and 'contact_wechat' not in response.text
        payload = response.json()
        rows = payload['matches'] if surface == 'match' else payload['data']
        row = rows if surface == 'detail' else next(r for r in rows if r['companion_id'] == cid)
        # 浏览量只给发帖人（my）看；公开列表不带该字段，匿名看详情为 None
        if surface == 'my':
            assert row['view_count'] == views
        else:
            assert row.get('view_count') is None
        assert row['like_count'] == likes

    assert_counts(0, 0)
    # Drive the real write routes: anonymous views and duplicate users do not inflate counts.
    assert client.post(f'/api/companions/{cid}/view').json()['view_count'] is None
    for uid in [1, 1, 3]:
        response = client.post(f'/api/companions/{cid}/view', headers=auth(uid))
        assert response.status_code == 200 and response.json()['view_count'] is None
    for uid, expected in [(1, 1), (3, 2)]:
        response = client.post(f'/api/companions/{cid}/like', headers=auth(uid))
        assert response.status_code == 200
        assert response.json()['liked'] is True and response.json()['like_count'] == expected
    assert_counts(2, 2)
    response = client.post(f'/api/companions/{cid}/like', headers=auth())
    assert response.status_code == 200
    assert response.json()['liked'] is False and response.json()['like_count'] == 1
    assert_counts(2, 1)
    with factory() as db:
        companion = db.get(models.Companion, cid)
        assert (companion.view_count, companion.like_count) == (2, 1)
        assert db.query(models.CompanionView).filter_by(companion_id=cid).count() == 2
        assert db.query(models.CompanionLike).filter_by(companion_id=cid).count() == 1


def test_month_boundary_expiry_config_and_lifetime_after_reset(env, monkeypatch):
    from services import contact_service
    client, factory, auth, publish = env
    monkeypatch.setenv('CONTACT_LIMIT_BASIC', '5')
    monkeypatch.setenv('CONTACT_LIMIT_FREE', '1')
    with factory() as db:
        db.add(models.UserMembership(user_id='1', tier='basic', expired_at=datetime(2027, 1, 1, 0, 0)))
        db.commit()
    monkeypatch.setattr(contact_service, 'utc_now', lambda: datetime(2026, 12, 31, 15, 59, 59, tzinfo=timezone.utc))
    cid = publish()
    assert client.post(f'/api/companions/{cid}/contact', headers=auth()).json()['contact_used'] == 1
    data = client.get('/api/membership', headers=auth()).json()
    assert (data['tier'], data['contact_limit'], data['contact_month']) == ('basic', 5, '2026-12')
    monkeypatch.setattr(contact_service, 'utc_now', lambda: datetime(2026, 12, 31, 16, 0, tzinfo=timezone.utc))
    reset = client.get('/api/membership', headers=auth()).json()
    assert reset['contact_month'] == '2027-01' and reset['contact_used'] == 0
    assert client.post(f'/api/companions/{cid}/contact', headers=auth()).json()['contact_used'] == 0
    monkeypatch.setattr(contact_service, 'utc_now', lambda: datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc))
    expired = client.get('/api/membership', headers=auth()).json()
    assert (expired['tier'], expired['contact_limit']) == ('free', 1)


def test_authorization_is_rechecked_after_unlock_and_deleted_post_never_refunds(env):
    client, factory, auth, publish = env
    cid = publish()
    assert client.post(f'/api/companions/{cid}/contact', headers=auth()).status_code == 200
    with factory() as db:
        db.query(models.Companion).filter_by(id=cid).update({'contact_consent': False})
        db.commit()
    data = client.get(f'/api/companions/{cid}/contact', headers=auth()).json()
    assert data['available'] is False and 'wechat_id' not in data
    assert client.post(f'/api/companions/{cid}/contact', headers=auth()).status_code == 403
    assert client.delete(f'/api/companions/{cid}', headers=auth(2)).status_code == 200
    other = publish()
    assert client.post(f'/api/companions/{other}/contact', headers=auth()).json()['contact_used'] == 1


def test_missing_post_and_unique_constraint(env):
    from sqlalchemy.exc import IntegrityError
    client, factory, auth, _ = env
    assert client.get('/api/companions/999/contact', headers=auth()).status_code == 404
    assert client.post('/api/companions/999/contact', headers=auth()).status_code == 404
    with factory() as db:
        db.add(models.ContactUnlock(viewer_id='1', publisher_id='2', charged_month='2026-01'))
        db.commit()
        db.add(models.ContactUnlock(viewer_id='1', publisher_id='2', charged_month='2026-02'))
        with pytest.raises(IntegrityError):
            db.commit()


def test_migration_idempotent_preserves_legacy_data_and_never_grants_consent(tmp_path):
    from migrate_contact_quotas import migrate
    engine = create_engine(f'sqlite:///{tmp_path}/legacy.db')
    with engine.begin() as conn:
        conn.execute(text('CREATE TABLE companions (id INTEGER PRIMARY KEY, contact_wechat VARCHAR(100))'))
        conn.execute(text("INSERT INTO companions VALUES (1, 'old-private')"))
        for table in ('comments', 'team_members', 'contact_exchanges'):
            conn.execute(text(f'CREATE TABLE {table} (id INTEGER PRIMARY KEY, content TEXT)'))
            conn.execute(text(f"INSERT INTO {table} VALUES (1, 'preserve')"))
    migrate(engine)
    migrate(engine)
    with engine.connect() as conn:
        assert conn.execute(text('SELECT contact_consent, contact_wechat FROM companions')).one() == (0, 'old-private')
        for table in ('comments', 'team_members', 'contact_exchanges'):
            assert conn.execute(text(f'SELECT content FROM {table}')).scalar() == 'preserve'
        assert conn.execute(text('SELECT COUNT(*) FROM contact_unlocks')).scalar() == 0
    engine.dispose()


def test_init_db_migrates_existing_schema_without_granting_consent(tmp_path, monkeypatch):
    engine = create_engine(f'sqlite:///{tmp_path}/startup.db')
    with engine.begin() as conn:
        conn.execute(text('CREATE TABLE companions (id INTEGER PRIMARY KEY, contact_wechat TEXT)'))
        conn.execute(text("INSERT INTO companions VALUES (1, 'old-secret')"))
    monkeypatch.setattr(database, 'engine', engine)
    database.init_db()
    database.init_db()
    with engine.connect() as conn:
        assert conn.execute(text('SELECT contact_consent FROM companions')).scalar() == 0
    engine.dispose()


def test_existing_unlock_remains_available_at_zero_balance_and_no_reciprocal_wechat_required(env):
    client, factory, auth, publish = env
    with factory() as db:
        db.query(models.User).filter_by(id=1).update({'wechat_id': None})
        # Legacy accepted exchanges are not new quota entitlements.
        db.add(models.ContactExchange(companion_id=1, from_user_id=1, to_user_id=2, status='accepted'))
        db.commit()
    cids = [publish(uid=i) for i in range(2, 6)]
    locked = client.get(f'/api/companions/{cids[0]}/contact', headers=auth()).json()
    assert locked['unlocked'] is False and 'wechat_id' not in locked
    for cid in cids[:3]:
        assert client.post(f'/api/companions/{cid}/contact', headers=auth()).status_code == 200
    assert client.post(f'/api/companions/{cids[3]}/contact', headers=auth()).status_code == 403
    unlocked = client.post(f'/api/companions/{cids[0]}/contact', headers=auth()).json()
    assert unlocked['unlocked'] is True and unlocked['contact_used'] == 3
    assert unlocked['contact_remaining'] == 0
    reverse = client.get(f'/api/companions/{publish(uid=1)}/contact', headers=auth(2)).json()
    assert reverse['unlocked'] is False


@pytest.mark.parametrize('tier,limit', [('basic', 20), ('vip', 60), ('invalid', 3)])
def test_membership_tier_limits(env, tier, limit):
    client, factory, auth, _ = env
    with factory() as db:
        db.add(models.UserMembership(user_id='1', tier=tier))
        db.commit()
    assert client.get('/api/membership', headers=auth()).json()['contact_limit'] == limit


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


def test_publish_validation_gets_user_id_and_never_sees_private_wechat(env, monkeypatch):
    client, _, auth, publish = env
    seen = []
    monkeypatch.setattr(main.harness, 'validate_companion_data', lambda data: seen.append(data) or [])
    publish(uid=2, wechat='wx-secret')
    assert seen and seen[0]['user_id'] == '2'
    assert 'contact_wechat' not in seen[0]
    assert 'wx-secret' not in repr(seen)


INVALID_CONTACT = [
    pytest.param({'contact_consent': True}, 422, id='missing-wechat'),
    pytest.param({'contact_wechat': '', 'contact_consent': True}, 400, id='empty-wechat'),
    pytest.param({'contact_wechat': ' \t\n ', 'contact_consent': True}, 400, id='blank-wechat'),
    pytest.param({'contact_wechat': None, 'contact_consent': True}, 422, id='null-wechat'),
    pytest.param({'contact_wechat': 123, 'contact_consent': True}, 422, id='numeric-wechat'),
    pytest.param({'contact_wechat': 'w' * 101, 'contact_consent': True}, 400, id='long-wechat'),
    pytest.param({'contact_wechat': 'wx-private'}, 422, id='missing-consent'),
    pytest.param({'contact_wechat': 'wx-private', 'contact_consent': False}, 400, id='false-consent'),
    pytest.param({'contact_wechat': 'wx-private', 'contact_consent': 'true'}, 422, id='string-consent'),
    pytest.param({'contact_wechat': 'wx-private', 'contact_consent': 1}, 422, id='numeric-consent'),
]


@pytest.mark.parametrize('contact,code', INVALID_CONTACT)
@pytest.mark.parametrize('custom', [False, True], ids=['route', 'custom'])
def test_publish_requires_wechat_and_explicit_boolean_consent(env, contact, code, custom):
    client, factory, auth, _ = env
    route = PUBLISH_ROUTE
    if custom:
        route = {**route, 'route_json': {'cities': ['北京'], 'route_type': 'custom', 'custom_text': '找搭子'}}
    response = client.post('/api/companions/publish', headers=auth(2), json={**route, **contact})
    assert response.status_code == code, response.text
    assert 'wx-private' not in response.text and 'private2' not in response.text
    with factory() as db:
        assert db.query(models.Companion).count() == 0


def test_publish_trims_and_saves_contact_without_exposing_it(env):
    client, factory, auth, _ = env
    response = client.post('/api/companions/publish', headers=auth(2), json={
        **PUBLISH_ROUTE, 'contact_wechat': '  wx-new-route  ', 'contact_consent': True,
    })
    assert response.status_code == 200, response.text
    cid = response.json()['companion_id']
    assert response.json() == {'success': True, 'companion_id': cid, 'message': '发布成功'}
    with factory() as db:
        post = db.get(models.Companion, cid)
        assert (post.contact_wechat, post.contact_consent) == ('wx-new-route', True)
        assert db.get(models.User, 2).wechat_id == 'private2'


@pytest.mark.parametrize('initial', [None, ''], ids=['unset', 'empty'])
def test_first_publish_remembers_wechat_for_same_account_only(env, initial):
    client, factory, auth, publish = env
    with factory() as db:
        db.get(models.User, 2).wechat_id = initial
        db.commit()

    cid = publish(uid=2, wechat='  remember-for-next-trip  ')
    assert client.get('/api/auth/me', headers=auth(2)).json()['wechat_id'] == 'remember-for-next-trip'
    assert client.get('/api/auth/me', headers=auth(1)).json()['wechat_id'] == 'private1'
    assert 'remember-for-next-trip' not in client.get('/api/users/2/profile').text
    assert 'remember-for-next-trip' not in client.get(f'/api/companions/{cid}').text

    response = client.post('/api/companions/publish', headers=auth(2), json={
        **PUBLISH_ROUTE, 'contact_wechat': 'remember-for-next-trip', 'contact_consent': False,
    })
    assert response.status_code == 400
    publish(uid=2, wechat='different-post-only')
    assert client.get('/api/auth/me', headers=auth(2)).json()['wechat_id'] == 'remember-for-next-trip'


def test_publish_storage_failure_does_not_echo_private_wechat(env, monkeypatch):
    client, factory, auth, _ = env
    with factory() as db:
        db.get(models.User, 2).wechat_id = None
        db.commit()

    def fail_commit(db):
        raise RuntimeError('insert parameters include wx-private')
    monkeypatch.setattr(factory.class_, 'commit', fail_commit)
    response = client.post('/api/companions/publish', headers=auth(2), json={
        **PUBLISH_ROUTE, 'contact_wechat': 'wx-private', 'contact_consent': True,
    })
    assert response.status_code == 500, response.text
    assert 'wx-private' not in response.text
    with factory() as db:
        assert db.get(models.User, 2).wechat_id is None
        assert db.query(models.Companion).count() == 0


@pytest.mark.parametrize('contact,code', INVALID_CONTACT)
def test_patch_contact_rejects_invalid_payload_without_changing_old_post(env, contact, code):
    client, factory, auth, _ = env
    cid = seed_legacy_post(factory, 'legacy-private')
    response = client.patch(f'/api/companions/{cid}/contact', headers=auth(2), json=contact)
    assert response.status_code == code, response.text
    assert 'legacy-private' not in response.text and 'wx-private' not in response.text
    with factory() as db:
        post = db.get(models.Companion, cid)
        assert (post.contact_wechat, post.contact_consent) == ('legacy-private', False)


@pytest.mark.parametrize('method', ['PATCH', 'PUT'])
def test_patch_contact_requires_owner_and_existing_post(env, method):
    client, factory, auth, _ = env
    cid = seed_legacy_post(factory, 'legacy-private')
    path = f'/api/companions/{cid}/contact'
    payload = {'contact_wechat': 'wx-replacement', 'contact_consent': True, 'user_id': '2'}
    assert client.request(method, path, json=payload).status_code == 401
    assert client.request(method, path, json=payload, headers=auth()).status_code == 403
    assert client.request(method, '/api/companions/999/contact', json=payload, headers=auth(2)).status_code == 404
    with factory() as db:
        post = db.get(models.Companion, cid)
        assert (post.contact_wechat, post.contact_consent) == ('legacy-private', False)


@pytest.mark.parametrize('old_wechat', ['legacy-private', None], ids=['unconsented', 'empty'])
@pytest.mark.parametrize('method', ['PATCH', 'PUT'])
def test_owner_patch_contact_authorizes_only_target_and_preserves_unlock_rules(env, old_wechat, method):
    client, factory, auth, _ = env
    cid = seed_legacy_post(factory, old_wechat)
    other = seed_legacy_post(factory, 'other-legacy-private')
    path = f'/api/companions/{cid}/contact'
    assert client.get(path, headers=auth(2)).json()['available'] is False
    payload = {'contact_wechat': '  wx-replacement  ', 'contact_consent': True}
    for _ in range(2):
        response = client.request(method, path, json=payload, headers=auth(2))
        assert response.status_code == 200, response.text
        assert response.json() == {'success': True}
    owner = client.get(path, headers=auth(2)).json()
    assert owner['wechat_id'] == 'wx-replacement' and owner['contact_used'] == 0
    locked = client.get(path, headers=auth()).json()
    assert locked['available'] is True and locked['unlocked'] is False
    assert 'wechat_id' not in locked and locked['contact_used'] == 0
    for public_path in ['/api/companions/list', '/api/companions/search?keyword=北京', f'/api/companions/{cid}']:
        public = client.get(public_path)
        assert public.status_code == 200, public.text
        assert all(secret not in public.text for secret in ('wx-replacement', 'legacy-private', 'contact_wechat', 'wechat_id'))
    unlocked = client.post(path, headers=auth()).json()
    assert unlocked['wechat_id'] == 'wx-replacement' and unlocked['contact_used'] == 1
    assert client.get(f'/api/companions/{other}/contact', headers=auth()).json()['available'] is False
    with factory() as db:
        post = db.get(models.Companion, cid)
        assert (post.contact_wechat, post.contact_consent, post.cities) == ('wx-replacement', True, None)
        assert db.get(models.User, 2).wechat_id == 'private2'
        assert db.query(models.ContactUnlock).count() == 1
