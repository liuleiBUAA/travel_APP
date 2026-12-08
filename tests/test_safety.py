"""举报 + 拉黑（双向生效）。"""
from test_contact_quotas import env, models, main  # noqa: F401
from test_team_count import _publish


def test_report_validation_and_limit(env):
    client, factory, auth, _ = env
    cid = _publish(client, auth, uid=2)
    ok = {'target_type': 'companion', 'target_id': cid, 'reason': '广告营销', 'detail': '帖子里在卖代购'}
    assert client.post('/api/reports', json=ok).status_code in (401, 403)
    assert client.post('/api/reports', json=ok, headers=auth(3)).status_code == 200
    assert client.post('/api/reports', json={**ok, 'reason': '看不顺眼'}, headers=auth(3)).status_code == 400
    assert client.post('/api/reports', json={**ok, 'target_type': 'x'}, headers=auth(3)).status_code == 400
    for _ in range(20):  # 每天上限 20 条
        client.post('/api/reports', json=ok, headers=auth(4))
    assert client.post('/api/reports', json=ok, headers=auth(4)).status_code == 429
    with factory() as db:
        r = db.query(models.Report).filter_by(reporter_id=3).one()
        assert (r.target_id, r.reason, r.status) == (cid, '广告营销', 'pending')


def test_block_hides_both_ways_and_unblock(env):
    client, _, auth, _ = env
    cid = _publish(client, auth, uid=2)
    ids = lambda uid, path: [x['companion_id'] for x in client.get(path, headers=auth(uid)).json()['data']]
    assert cid in ids(3, '/api/companions/list')
    assert client.post('/api/blocks/3', headers=auth(2)).status_code == 200   # 帖主 2 拉黑 3
    for uid in (3,):
        assert cid not in ids(uid, '/api/companions/list')
        assert cid not in ids(uid, '/api/companions/search?keyword=巴黎')
        assert client.get(f'/api/companions/{cid}', headers=auth(uid)).status_code == 403
        assert client.get(f'/api/companions/{cid}/contact', headers=auth(uid)).status_code == 403
        assert client.post(f'/api/companions/{cid}/contact', headers=auth(uid)).status_code == 403
    assert cid in ids(4, '/api/companions/list')   # 其他人不受影响
    assert client.get('/api/users/3/profile', headers=auth(2)).json()['data']['blocked_by_me'] is True
    assert [b['user_id'] for b in client.get('/api/blocks', headers=auth(2)).json()['data']] == [3]
    assert client.post('/api/blocks/2', headers=auth(2)).status_code == 400
    assert client.post('/api/blocks/999', headers=auth(2)).status_code == 404
    client.delete('/api/blocks/3', headers=auth(2))
    assert cid in ids(3, '/api/companions/list')
    assert client.get(f'/api/companions/{cid}', headers=auth(3)).status_code == 200


def test_qrcode_cached_and_errors(env, monkeypatch, tmp_path):
    client, _, auth, _ = env
    cid = _publish(client, auth, uid=2)
    calls = []
    def fake(scene, page):
        calls.append((scene, page))
        return b'\x89PNG fake'
    monkeypatch.setattr(main, 'get_wxacode_unlimited', fake)
    monkeypatch.setattr(main, '_qrcode_dir', tmp_path / 'qr')
    for _ in range(2):
        r = client.get(f'/api/companions/{cid}/qrcode')
        assert r.status_code == 200 and r.content == b'\x89PNG fake' and r.headers['content-type'] == 'image/png'
    assert calls == [(str(cid), 'pages/trip-detail/trip-detail')]   # 第二次走缓存
    assert client.get('/api/companions/99999/qrcode').status_code == 404
    def boom(scene, page):
        raise RuntimeError('no appid')
    monkeypatch.setattr(main, 'get_wxacode_unlimited', boom)
    other = _publish(client, auth, uid=3)
    assert client.get(f'/api/companions/{other}/qrcode').status_code == 503
