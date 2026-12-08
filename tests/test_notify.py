"""订阅消息：没配模板就关闭；有余量才发、发一条扣一条；查看微信只在第一次查看时通知。"""
from test_contact_quotas import env, models, main  # noqa: F401
from test_team_count import _publish
from services import notify_service


def test_disabled_without_template(env, monkeypatch):
    client, _, auth, _ = env
    monkeypatch.delenv('WX_SUBSCRIBE_TEMPLATE_ID', raising=False)
    assert client.get('/api/notify/config').json()['enabled'] is False
    assert client.post('/api/notify/subscribe', headers=auth(2)).status_code == 400


def test_credits_and_triggers(env, monkeypatch):
    client, factory, auth, _ = env
    monkeypatch.setenv('WX_SUBSCRIBE_TEMPLATE_ID', 'tmpl-x')
    sent = []
    real = notify_service.notify
    monkeypatch.setattr(notify_service, 'notify',
                        lambda db, uid, text, cid, sender=None: real(db, uid, text, cid, sender=lambda *a: sent.append(a)))
    cid = _publish(client, auth, uid=2)
    assert client.get('/api/notify/config').json() == {'success': True, 'enabled': True, 'template_id': 'tmpl-x'}
    # 没有余量：不发
    client.post(f'/api/companions/{cid}/favorite', headers=auth(3))
    assert sent == []
    for _ in range(2):
        client.post('/api/notify/subscribe', headers=auth(2))
    client.post(f'/api/companions/{cid}/contact', headers=auth(4))       # 第一次查看微信 → 发
    client.post(f'/api/companions/{cid}/contact', headers=auth(4))       # 重复查看 → 不发
    client.post(f'/api/companions/{cid}/favorite', headers=auth(5))      # 收藏 → 发
    client.post(f'/api/companions/{cid}/favorite', headers=auth(6))      # 余量用完 → 不发
    client.post(f'/api/companions/{cid}/favorite', headers=auth(2))      # 自己收藏自己 → 不发
    assert [(a[0], a[1], a[2]) for a in sent] == [('test2', 'tmpl-x', '用户4查看了你的微信'),
                                                  ('test2', 'tmpl-x', '用户5收藏了你的路线')]
    assert sent[0][3] == f'pages/trip-detail/trip-detail?id={cid}'
    with factory() as db:
        assert db.get(models.NotifyCredit, 2).credits == 0
