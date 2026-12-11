from datetime import datetime, timedelta

import main
from test_contact_quotas import env  # noqa: F401
from models import Event


def test_admin_stats(env, monkeypatch):
    client, Session, auth, _ = env
    client.get('/api/companions/search?keyword=火星', headers=auth(2))   # 搜不到
    client.post('/api/events/open', headers=auth(2))
    db = Session()
    # 上周来过的 3 号、2 号；这周只有 2 号回来了 → 回访率 50%
    last_week = datetime.utcnow() - timedelta(days=10)
    db.add_all([Event(kind='open', user_id=2, created_at=last_week), Event(kind='open', user_id=3, created_at=last_week)])
    db.commit()
    db.close()

    assert client.get('/api/admin/stats', headers=auth(2)).status_code == 403
    assert client.get('/api/admin/me', headers=auth(2)).json() == {'is_admin': False}
    monkeypatch.setenv('ADMIN_USER_IDS', '9')
    assert client.get('/api/admin/me', headers=auth(9)).json() == {'is_admin': True}
    s = client.get('/api/admin/stats?days=7', headers=auth(9)).json()
    assert s['search']['by_kind']['search'] == {'total': 1, 'hit': 0}
    assert s['search']['hit_rate'] == 0
    assert s['search']['top_missed'] == [{'keyword': '火星', 'count': 1}]
    assert s['users']['prev_active'] == 2 and s['users']['returned'] == 1 and s['users']['return_rate'] == 0.5
