"""Real browser + real FastAPI + disposable SQLite integration (no business mocks).

Run from repository root:
  /home/ubuntu/.hermes/hermes-agent/venv/bin/python3 -m pytest -q -s tests/test_contact_web_e2e.py
Only the optional instrumentation harness is substituted. Browser API traffic is
forwarded byte-for-byte to TestClient, never to a listening backend/production.
Imports with database side effects happen in the fixture, not at collection time.
"""
import importlib
import json
import os
import sys
import threading
import types
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parents[1]
SCREENSHOT = Path(os.environ.get(
    'CONTACT_LIVE_SCREENSHOT',
    '/home/ubuntu/.hermes-bot2/media/companion_live_e2e.png',
))


@pytest.fixture
def live_backend(tmp_path, monkeypatch):
    # Fail BEFORE opening any DBAPI connection outside this disposable directory.
    # In particular database.py's default engine must never connect to the real DB.
    def guard_connection(dialect, connection_record, cargs, cparams):
        assert dialect.name == 'sqlite', 'Non-SQLite backend forbidden in E2E'
        assert cargs and Path(cargs[0]).resolve().is_relative_to(tmp_path.resolve()), (
            f'Non-temporary database connection forbidden: {cargs}'
        )

    event.listen(Engine, 'do_connect', guard_connection)
    engine = None
    try:
        monkeypatch.syspath_prepend(str(ROOT / 'backend'))
        database = importlib.import_module('database')
        db_path = tmp_path / 'live-web.db'
        engine = create_engine(
            f'sqlite:///{db_path}',
            connect_args={'check_same_thread': False, 'timeout': 30},
        )
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        monkeypatch.setattr(database, 'engine', engine)
        monkeypatch.setattr(database, 'SessionLocal', factory)
        monkeypatch.setattr(database, 'DATABASE_PATH', str(db_path))
        monkeypatch.setattr(database, 'SQLALCHEMY_DATABASE_URL', str(engine.url))
        # Keep the expected contract independent of the caller's quota config.
        for tier, limit in [('FREE', '3'), ('BASIC', '20'), ('VIP', '60')]:
            monkeypatch.setenv(f'CONTACT_LIMIT_{tier}', limit)

        if 'main' not in sys.modules:
            class Harness:
                def on(self, event):
                    return lambda fn: fn

                def api_guard(self, fn):
                    return fn

                def validate_companion_data(self, data):
                    return []

                def validate_route_json(self, data):
                    return []

            harness = types.ModuleType('harness')
            harness.harness = Harness()
            constraints = types.ModuleType('harness.constraints')
            constraints.PermissionBoundary = type('PermissionBoundary', (), {})
            monkeypatch.setitem(sys.modules, 'harness', harness)
            monkeypatch.setitem(sys.modules, 'harness.constraints', constraints)
        models = importlib.import_module('models')
        models.Base.metadata.create_all(engine)
        main = importlib.import_module('main')
        from fastapi.testclient import TestClient
        from services.auth_service import create_token

        with factory() as db:
            db.add_all([
                models.User(id=1, openid='live-viewer', nickname='真实联调查看者'),
                models.User(id=2, openid='live-publisher', nickname='北京真实旅伴',
                            wechat_id='PROFILE_MUST_STAY_PRIVATE'),
            ])
            db.commit()
        tokens = {uid: create_token(uid, name) for uid, name in
                  [(1, 'live-viewer'), (2, 'live-publisher')]}
        with TestClient(main.app) as client:
            def publish(wechat, consent=True):
                response = client.post('/api/companions/publish', headers={
                    'Authorization': tokens[2],
                }, json={
                    'route_json': {'cities': ['北京·朝阳区'], 'itinerary': []},
                    'travel_date': '2027-05-15', 'duration_days': 3,
                    'contact_wechat': wechat, 'contact_consent': consent,
                })
                assert response.status_code == 200, response.text
                return response.json()['companion_id']

            first = publish('live_beijing_wechat')
            second = publish('live_beijing_second')
            hidden = publish('NO_CONSENT_MUST_STAY_PRIVATE', False)
            # Include a legacy stored secret: absence of consent, not blank data,
            # must be what prevents disclosure even after publisher-wide unlock.
            with factory() as db:
                post = db.get(models.Companion, hidden)
                post.contact_wechat = 'NO_CONSENT_MUST_STAY_PRIVATE'
                post.contact_consent = False
                db.commit()
            assert Path(database.engine.url.database).resolve() == db_path.resolve()
            yield client, factory, models, tokens[1], (first, second, hidden)
    finally:
        if engine is not None:
            engine.dispose()
        event.remove(Engine, 'do_connect', guard_connection)


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def test_real_web_contact_quota_search_membership_and_consent(live_backend):
    from playwright.sync_api import expect, sync_playwright

    client, factory, models, token, (first, second, hidden) = live_backend
    calls, blocked, errors, bridge_errors = [], [], [], []
    server = ThreadingHTTPServer(
        ('127.0.0.1', 0), partial(QuietHandler, directory=str(ROOT / 'frontend')),
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f'http://127.0.0.1:{server.server_port}'

    def membership():
        response = client.get('/api/membership', headers={'Authorization': token})
        assert response.status_code == 200, response.text
        return response.json()

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            context = browser.new_context(
                viewport={'width': 1200, 'height': 900}, service_workers='block',
            )
            try:
                def bridge(route):
                    req = route.request
                    url = urlsplit(req.url)
                    if url.scheme == 'http' and url.netloc == 'localhost:8000' and url.path.startswith('/api/'):
                        try:
                            # No fabricated JSON, status or business headers: the
                            # application handles the actual request and response.
                            response = client.request(
                                req.method,
                                url.path + ('?' + url.query if url.query else ''),
                                content=req.post_data_buffer,
                                headers={k: v for k, v in req.headers.items()
                                         if k not in ('host', 'content-length')},
                            )
                            calls.append((req.method, url.path, response.status_code,
                                          response.json()))
                            route.fulfill(
                                status=response.status_code,
                                headers=dict(response.headers), body=response.content,
                            )
                        except Exception as exc:
                            bridge_errors.append(repr(exc))
                            route.abort()
                    elif req.url.startswith(origin + '/'):
                        route.continue_()
                    else:
                        blocked.append(req.url)
                        route.abort()  # Never allow remote/production traffic.

                context.route('**/*', bridge)
                context.add_init_script(
                    f"localStorage.setItem('token', {json.dumps(token)})"
                )
                page = context.new_page()
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(origin + '/index.html')
                expect(page.locator('#userBarNickname')).to_have_text('真实联调查看者')
                page.locator('.tab-item').filter(has_text='找搭子').click()
                expect(page.locator('#matchList [data-contact-id]')).to_have_count(3)
                for secret in ('live_beijing_wechat', 'live_beijing_second',
                               'PROFILE_MUST_STAY_PRIVATE', 'NO_CONSENT_MUST_STAY_PRIVATE'):
                    assert secret not in page.content()

                def open_contact(cid, container='matchList'):
                    page.locator(f'#{container} [data-contact-id="{cid}"]').click()
                    expect(page.locator('#contactModal')).to_have_class('modal active')

                def close_contact():
                    page.get_by_role('button', name='关闭联系方式', exact=True).click()
                    expect(page.locator('#contactWechat')).to_be_empty()

                def assert_balance(remaining, used, limit=3):
                    data = membership()
                    assert (data['contact_remaining'], data['contact_used'], data['contact_limit']) == (remaining, used, limit)

                assert_balance(3, 0)
                open_contact(first)
                expect(page.locator('#contactStatus')).to_contain_text('剩余 3 / 3 次 · 已用 0 次')
                expect(page.locator('#contactWechat')).to_be_empty()
                page.locator('#unlockContact').click()
                expect(page.locator('#contactWechat')).to_have_text('live_beijing_wechat')
                expect(page.locator('#contactStatus')).to_contain_text('剩余 2 / 3 次 · 已用 1 次')
                assert_balance(2, 1)
                close_contact()
                open_contact(first)
                expect(page.locator('#contactWechat')).to_have_text('live_beijing_wechat')
                expect(page.locator('#unlockContact')).to_be_disabled()
                assert_balance(2, 1)
                close_contact()
                open_contact(second)
                expect(page.locator('#contactWechat')).to_have_text('live_beijing_second')
                expect(page.locator('#contactStatus')).to_contain_text('剩余 2 / 3 次 · 已用 1 次')
                assert_balance(2, 1)
                close_contact()

                page.locator('#searchKeyword').fill('北京')
                page.get_by_role('button', name='搜索', exact=True).click()
                expect(page.locator('#searchResult')).to_contain_text('找到 3 条「北京」相关路线')
                expect(page.locator('#searchList [data-contact-id]')).to_have_count(3)
                open_contact(hidden, 'searchList')
                expect(page.locator('#contactStatus')).to_contain_text('发布者未提供可查看的微信')
                expect(page.locator('#contactWechat')).to_be_empty()
                expect(page.locator('#unlockContact')).to_be_disabled()
                assert 'NO_CONSENT_MUST_STAY_PRIVATE' not in page.content()
                assert 'PROFILE_MUST_STAY_PRIVATE' not in page.content()
                # A direct hostile POST must also be denied by real authorization.
                denied = client.post(f'/api/companions/{hidden}/contact',
                                     headers={'Authorization': token})
                assert denied.status_code == 403, denied.text
                assert 'MUST_STAY_PRIVATE' not in denied.text
                assert_balance(2, 1)
                close_contact()

                for tier, limit in [('free', 3), ('basic', 20), ('vip', 60)]:
                    if tier != 'free':
                        with factory() as db:
                            member = db.query(models.UserMembership).filter_by(user_id='1').first()
                            if member is None:
                                db.add(models.UserMembership(user_id='1', tier=tier))
                            else:
                                member.tier = tier
                            db.commit()
                    data = membership()
                    assert data['tier'] == tier
                    assert_balance(limit - 1, 1, limit)
                    page.get_by_role('button', name='会员额度', exact=True).click()
                    expect(page.locator('#membershipStatus')).to_have_text(
                        f"当前：{data['tiers'][tier]['name']} · 剩余 {limit - 1} / {limit} 次 · 已用 1 次"
                    )
                    for info in data['tiers'].values():
                        expect(page.locator('#membershipTiers')).to_contain_text(
                            f"{info['name']}：{info['contact_limit']} 次联系额度"
                        )
                    expect(page.locator('#membershipModal')).to_contain_text('价格待定')
                    page.get_by_role('button', name='关闭会员额度', exact=True).click()

                # Screenshot preserves the primary free-tier 3 -> 2 acceptance.
                with factory() as db:
                    db.query(models.UserMembership).filter_by(user_id='1').delete()
                    db.commit()
                    ledger = db.query(models.ContactUnlock).all()
                    assert len(ledger) == 1
                    assert (ledger[0].viewer_id, ledger[0].publisher_id) == ('1', '2')
                open_contact(first, 'searchList')
                expect(page.locator('#contactWechat')).to_have_text('live_beijing_wechat')
                expect(page.locator('#contactStatus')).to_contain_text('剩余 2 / 3 次 · 已用 1 次')
                SCREENSHOT.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(SCREENSHOT), full_page=True)
                assert SCREENSHOT.is_file() and SCREENSHOT.stat().st_size > 0
                assert_balance(2, 1)
                assert not bridge_errors, bridge_errors
                assert not errors, errors
                assert not blocked, blocked
                assert any(path == '/api/companions/search' for _, path, _, _ in calls)
                contact_calls = [(method, path, status, data) for method, path, status, data in calls
                                 if path.endswith('/contact')]
                assert [method for method, _, _, _ in contact_calls] == ['GET', 'POST', 'GET', 'GET', 'GET', 'GET']
                for _, path, status, data in contact_calls:
                    assert status == 200
                    if path == f'/api/companions/{hidden}/contact':
                        assert data['available'] is False and 'wechat_id' not in data
                for _, path, _, data in calls:
                    if not path.endswith('/contact'):
                        assert 'live_beijing_wechat' not in json.dumps(data)
                        assert 'MUST_STAY_PRIVATE' not in json.dumps(data)
                print(f'LIVE E2E: {len(calls)} real FastAPI browser requests; free 3->2; '
                      'repeat/cross-post=2; Beijing hits=3; tiers=3/20/60; '
                      'no-consent GET hidden + POST 403; ledger=1; '
                      f'JS errors=0; external requests=0; screenshot={SCREENSHOT}')
            finally:
                context.close()
                browser.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
