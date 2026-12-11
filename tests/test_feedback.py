"""意见箱 / 留言板：提建议、同一个地方合并成 +1、+1 可取消、只有管理员能标记已加上。"""
from test_contact_quotas import env, main  # noqa: F401


def test_feedback_flow(env, monkeypatch):
    client, _, auth, _ = env
    monkeypatch.setattr(main, 'msg_sec_check', lambda *a, **k: {'pass': True})
    r = client.post('/api/feedback', headers=auth(2), json={'kind': 'place', 'place': '葡萄牙', 'content': '想去里斯本'})
    assert r.status_code == 200 and r.json()['new'] is True
    fid = r.json()['id']
    r = client.post('/api/feedback', headers=auth(3), json={'kind': 'place', 'place': '葡萄牙'})      # 别人再提同一个地方 → +1
    assert r.json()['new'] is False and '+1' in r.json()['message']
    client.post('/api/feedback', headers=auth(3), json={'kind': 'feature', 'content': '希望能私信'})
    data = client.get('/api/feedback', headers=auth(3)).json()['data']
    assert data[0]['place'] == '葡萄牙' and data[0]['votes'] == 2 and data[0]['voted'] is True
    assert client.post(f'/api/feedback/{fid}/vote', headers=auth(3)).json() == {'success': True, 'votes': 1, 'voted': False}
    assert client.get('/api/feedback?kind=feature').json()['data'][0]['content'] == '希望能私信'   # 不登录也能看
    assert client.post('/api/feedback', json={'kind': 'place', 'place': 'x'}).status_code in (401, 403)
    assert client.post('/api/feedback', headers=auth(2), json={'kind': 'place'}).status_code == 400
    assert client.put(f'/api/feedback/{fid}', headers=auth(2), json={'status': 'done'}).status_code == 403
    monkeypatch.setenv('ADMIN_USER_IDS', '9')
    assert client.put(f'/api/feedback/{fid}', headers=auth(9), json={'status': 'done', 'reply': '已加上里斯本、波尔图'}).status_code == 200
    row = [x for x in client.get('/api/feedback').json()['data'] if x['id'] == fid][0]
    assert row['status_text'] == '已加上' and row['reply'].startswith('已加上')
