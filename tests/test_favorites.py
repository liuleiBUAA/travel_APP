"""收藏路线 + 浏览量只对发帖人可见。"""
from test_contact_quotas import env, models, main  # noqa: F401
from test_team_count import _publish, _detail


def test_views_visible_only_to_owner(env):
    client, _, auth, _ = env
    cid = _publish(client, auth, uid=2)
    client.post(f'/api/companions/{cid}/view', headers=auth(3))
    assert client.get(f'/api/companions/{cid}', headers=auth(2)).json()['data']['view_count'] == 1
    assert client.get(f'/api/companions/{cid}', headers=auth(3)).json()['data']['view_count'] is None
    assert _detail(client, cid)['view_count'] is None
    assert client.post(f'/api/companions/{cid}/view', headers=auth(4)).json()['view_count'] is None
    for x in client.get('/api/companions/list').json()['data']:
        assert 'view_count' not in x and 'like_count' in x
    assert 'view_count' not in client.get('/api/companions/search?keyword=巴黎').json()['data'][0]
    assert client.get('/api/companions/my', headers=auth(2)).json()['data'][0]['view_count'] == 2


def test_favorite_toggle_list_and_survives_delete(env):
    client, _, auth, _ = env
    cid = _publish(client, auth, uid=2)
    assert client.post(f'/api/companions/{cid}/favorite').status_code in (401, 403)
    assert client.post(f'/api/companions/{cid}/favorite', headers=auth(3)).json()['favorited'] is True
    assert client.get(f'/api/companions/{cid}', headers=auth(3)).json()['data']['favorited_by_me'] is True
    favs = client.get('/api/favorites', headers=auth(3)).json()['data']
    assert [(f['companion_id'], f['exists'], f['route']['cities']) for f in favs] == [(cid, True, ['巴黎'])]
    assert client.delete(f'/api/companions/{cid}', headers=auth(2)).status_code == 200
    favs = client.get('/api/favorites', headers=auth(3)).json()['data']
    assert favs[0]['exists'] is False and favs[0]['route']['cities'] == ['巴黎'] and favs[0]['duration_days'] == 7
    key = favs[0]['companion_id']  # 删帖后收藏改挂到负数键
    assert client.post(f'/api/companions/{key}/favorite', headers=auth(3)).json()['favorited'] is False
    assert client.get('/api/favorites', headers=auth(3)).json()['data'] == []
    assert client.post('/api/companions/99999/favorite', headers=auth(3)).status_code == 404


def test_favorite_detail_keeps_custom_post_content_after_delete(env):
    client, _, auth, _ = env
    body = {'route_json': {'route_type': 'custom', 'cities': ['冰岛'], 'custom_title': '冰岛环岛 10 天',
                           'custom_text': 'D1 雷克雅未克 D2 黄金圈 D3 维克黑沙滩', 'custom_images': ['/api/static/uploads/a.jpg']},
            'travel_date': '2099-01-01', 'contact_wechat': 'wx', 'contact_consent': True}
    r = client.post('/api/companions/publish', json=body, headers=auth(2))
    assert r.status_code == 200, r.text
    cid = r.json()['companion_id']
    assert client.get(f'/api/favorites/{cid}', headers=auth(3)).status_code == 404  # 没收藏
    client.post(f'/api/companions/{cid}/favorite', headers=auth(3))
    client.delete(f'/api/companions/{cid}', headers=auth(2))
    key = client.get('/api/favorites', headers=auth(3)).json()['data'][0]['companion_id']
    d = client.get(f'/api/favorites/{key}', headers=auth(3)).json()['data']
    assert d['exists'] is False
    assert d['route']['custom_title'] == '冰岛环岛 10 天'
    assert d['route']['custom_text'].startswith('D1 雷克雅未克')
    assert d['route']['custom_images'] == ['/api/static/uploads/a.jpg']


def test_deleted_post_id_reuse_does_not_hijack_favorite(env):
    """SQLite 复用已删的最大 id：删帖后新发的帖子不能顶替别人的收藏。"""
    client, _, auth, _ = env
    old = _publish(client, auth, uid=2)
    client.post(f'/api/companions/{old}/favorite', headers=auth(3))
    client.delete(f'/api/companions/{old}', headers=auth(2))
    new = _publish(client, auth, uid=4)
    favs = client.get('/api/favorites', headers=auth(3)).json()['data']
    assert len(favs) == 1 and favs[0]['exists'] is False and favs[0]['companion_id'] < 0
    assert client.get(f'/api/companions/{new}', headers=auth(3)).json()['data']['favorited_by_me'] is False
    key = favs[0]['companion_id']
    assert client.get(f'/api/favorites/{key}', headers=auth(3)).json()['data']['route']['cities'] == ['巴黎']
    assert client.post(f'/api/companions/{key}/favorite', headers=auth(3)).json()['favorited'] is False
    assert client.get('/api/favorites', headers=auth(3)).json()['data'] == []
