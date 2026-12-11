"""组队人数：队长手动改人数 + 状态推算 + 列表排序 + 老帖回填。"""
from datetime import date, timedelta

from test_contact_quotas import env, models, main  # noqa: F401  复用同一套临时库夹具

FUTURE = (date.today() + timedelta(days=30)).isoformat()


def _publish(client, auth, uid=2, male=1, female=1, people_max=2, travel_date=FUTURE):
    payload = {'route_json': {'cities': ['巴黎'], 'itinerary': []}, 'travel_date': travel_date,
               'duration_days': 7, 'user_male_count': male, 'user_female_count': female,
               'seeking': {'people_min': 1, 'people_max': people_max, 'gender': '不限'},
               'contact_wechat': 'wx-x', 'contact_consent': True}
    r = client.post('/api/companions/publish', json=payload, headers=auth(uid))
    assert r.status_code == 200, r.text
    return r.json()['companion_id']


def _detail(client, cid):
    return client.get(f'/api/companions/{cid}').json()['data']


def test_publish_sets_target_and_shows_missing(env):
    client, _, auth, _ = env
    cid = _publish(client, auth, male=1, female=1, people_max=3)
    d = _detail(client, cid)
    assert (d['current_count'], d['team_size'], d['missing_count']) == (2, 5, 3)
    assert d['team_status'] == 'recruiting' and d['team_status_text'] == '组队中'


def test_owner_updates_counts_and_auto_formed(env):
    client, _, auth, _ = env
    cid = _publish(client, auth)
    r = client.put(f'/api/companions/{cid}/headcount', headers=auth(2),
                   json={'male_count': 2, 'female_count': 2, 'team_size': 4})
    assert r.status_code == 200, r.text
    assert r.json()['data']['team_status'] == 'formed'
    assert _detail(client, cid)['missing_count'] == 0


def test_manual_formed_and_reopen(env):
    client, _, auth, _ = env
    cid = _publish(client, auth)  # 2/4
    put = lambda formed: client.put(f'/api/companions/{cid}/headcount', headers=auth(2),
                                    json={'male_count': 1, 'female_count': 1, 'team_size': 4, 'formed': formed})
    assert put(True).json()['data']['team_status'] == 'formed'
    d = put(False).json()['data']
    assert (d['team_status'], d['missing_count']) == ('recruiting', 2)


def test_only_owner_and_validation(env):
    client, _, auth, _ = env
    cid = _publish(client, auth)
    body = {'male_count': 1, 'female_count': 1, 'team_size': 3}
    assert client.put(f'/api/companions/{cid}/headcount', headers=auth(3), json=body).status_code == 403
    assert client.put(f'/api/companions/{cid}/headcount', json=body).status_code in (401, 403)
    bad = [{'male_count': 2, 'female_count': 2, 'team_size': 3},   # 目标 < 已有
           {'male_count': 0, 'female_count': 0, 'team_size': 3},   # 已有 0 人
           {'male_count': 30, 'female_count': 0, 'team_size': 30}]  # 超上限
    for b in bad:
        assert client.put(f'/api/companions/{cid}/headcount', headers=auth(2), json=b).status_code == 400


def test_past_trip_is_ended_and_list_sorted(env):
    client, _, auth, _ = env
    past = _publish(client, auth, uid=2, travel_date=(date.today() - timedelta(days=1)).isoformat())
    formed = _publish(client, auth, uid=3)
    client.put(f'/api/companions/{formed}/headcount', headers=auth(3),
               json={'male_count': 2, 'female_count': 2, 'team_size': 4})
    recruiting = _publish(client, auth, uid=4)  # 最晚发但应排第一
    assert _detail(client, past)['team_status'] == 'ended'
    ids = [x['companion_id'] for x in client.get('/api/companions/list').json()['data']]
    assert ids == [recruiting, formed, past]
    ids = [x['companion_id'] for x in client.get('/api/companions/search?keyword=巴黎&recruiting_only=false').json()['data']]
    assert ids == [recruiting, formed, past]
    # 搜索默认只要还缺人的
    ids = [x['companion_id'] for x in client.get('/api/companions/search?keyword=巴黎').json()['data']]
    assert ids == [recruiting]


def test_backfill_old_posts_idempotent(env):
    _, factory, _, _ = env
    import database
    from migrate_team_count import migrate
    with factory() as db:
        db.add(models.Companion(user_id='2', user_name='u', route_json='{}', travel_date=date.today(),
                                duration_days=3, seeking='{"people_max": 3}', user_male_count=0,
                                user_female_count=1, team_size=None))
        db.add(models.Companion(user_id='2', user_name='u', route_json='{}', travel_date=date.today(),
                                duration_days=3, seeking='not json', user_male_count=1,
                                user_female_count=1, team_size=None))
        db.commit()
    migrate(database.engine)
    migrate(database.engine)
    with factory() as db:
        assert sorted(c.team_size for c in db.query(models.Companion)) == [4, 4]


def test_hot_flag_by_likes_or_views(env):
    client, factory, auth, _ = env
    cid = _publish(client, auth)
    assert _detail(client, cid)['is_hot'] is False
    for uid in range(3, 8):  # 5 个不同用户点赞
        assert client.post(f'/api/companions/{cid}/like', headers=auth(uid)).status_code == 200
    assert _detail(client, cid)['is_hot'] is True
    with factory() as db:
        c = db.get(models.Companion, cid)
        c.like_count, c.view_count = 0, 50
        db.commit()
    assert _detail(client, cid)['is_hot'] is True


def test_search_by_date_range(env):
    client, _, auth, _ = env
    base = date.today() + timedelta(days=60)
    near = _publish(client, auth, uid=2, travel_date=(base + timedelta(days=3)).isoformat())
    far = _publish(client, auth, uid=3, travel_date=(base + timedelta(days=20)).isoformat())
    q = lambda extra: [x['companion_id'] for x in client.get('/api/companions/search?' + extra).json()['data']]
    assert q(f'keyword=巴黎&date_center={base}&date_range=7') == [near]
    assert sorted(q(f'keyword=巴黎&date_center={base}&date_range=30')) == sorted([near, far])
    assert q(f'date_center={base}&date_range=3') == [near]          # 不填目的地也能按日期搜
    assert client.get('/api/companions/search').status_code == 400
    assert client.get('/api/companions/search?date_center=2027-13-01').status_code == 400


def test_hot_sort(env):
    client, factory, auth, _ = env
    a = _publish(client, auth, uid=2)
    b = _publish(client, auth, uid=3)
    past = _publish(client, auth, uid=4, travel_date=(date.today() - timedelta(days=2)).isoformat())
    for uid in (5, 6):
        client.post(f'/api/companions/{a}/like', headers=auth(uid))
    client.post(f'/api/companions/{past}/like', headers=auth(5))
    ids = [x['companion_id'] for x in client.get('/api/companions/list?sort=hot').json()['data']]
    assert ids == [a, b]   # 点赞多的在前；已出发的不算热门


def test_date_windows_overlap_in_search_and_match(env):
    """帖子出发区间 [d-提前, d+推后]，搜索区间同理，有重叠就算对得上；可以前后不对称。"""
    client, _, auth, _ = env
    base = date.today() + timedelta(days=60)
    body = lambda d, b, a: {'route_json': {'cities': ['巴黎'], 'itinerary': []}, 'travel_date': d.isoformat(),
                            'duration_days': 7, 'flex_before_days': b, 'flex_after_days': a,
                            'contact_wechat': 'wx', 'contact_consent': True}
    # A: base 出发，可提前 5 天、推后 0 天 → [base-5, base]
    a = client.post('/api/companions/publish', json=body(base, 5, 0), headers=auth(2)).json()['companion_id']
    d = client.get(f'/api/companions/{a}').json()['data']
    assert (d['flex_before_days'], d['flex_after_days']) == (5, 0)
    s = lambda q: [x['companion_id'] for x in client.get('/api/companions/search?keyword=巴黎&' + q).json()['data']]
    # 我 base+3 出发，最多提前 2 天 → [base+1, base+5]：和 A 不重叠
    assert s(f'date_center={base + timedelta(days=3)}&date_before=2&date_after=10') == []
    # 最多提前 3 天 → [base, ...]：刚好在 base 这天重叠
    assert s(f'date_center={base + timedelta(days=3)}&date_before=3&date_after=0') == [a]
    # 我 base-10 出发，最多推后 4 天 → [base-10, base-6]：差一天不重叠；推后 5 天就重叠
    assert s(f'date_center={base - timedelta(days=10)}&date_before=0&date_after=4') == []
    assert s(f'date_center={base - timedelta(days=10)}&date_before=0&date_after=5') == [a]
    m = lambda when, b, af: [x['companion_id'] for x in client.post('/api/companions/match', headers=auth(3), json={
        'route_json': {'cities': ['巴黎']}, 'travel_date': when.isoformat(), 'match_mode': 'fuzzy',
        'time_before_days': b, 'time_after_days': af}).json()['matches']]
    assert m(base + timedelta(days=3), 3, 0) == [a]
    assert m(base + timedelta(days=3), 2, 0) == []
    # 老帖（只有 flexibility_days=3）按 ±3 算
    old = client.post('/api/companions/publish', json={**body(base, None, None), 'flexibility_days': 3}, headers=auth(4)).json()['companion_id']
    assert client.get(f'/api/companions/{old}').json()['data']['flex_before_days'] == 3


def test_owner_edits_all_fields(env):
    """发帖人能改日期、天数、城市、标题、组成、找几人、性别、偏好；别人改不了；生成的路线不能改城市。"""
    client, _, auth, _ = env
    body = {'route_json': {'route_type': 'custom', 'cities': ['福冈'], 'custom_title': '福冈', 'custom_text': '泡汤',
                           'itinerary': []}, 'travel_date': FUTURE, 'duration_days': 5,
            'user_male_count': 0, 'user_female_count': 2, 'seeking': {'people_min': 1, 'people_max': 2, 'gender': '女'},
            'contact_wechat': 'wx', 'contact_consent': True}
    cid = client.post('/api/companions/publish', json=body, headers=auth(2)).json()['companion_id']
    new_date = (date.today() + timedelta(days=50)).isoformat()
    r = client.put(f'/api/companions/{cid}', headers=auth(2), json={
        'travel_date': new_date, 'duration_days': 7, 'cities': ['福冈', '由布院'], 'custom_title': '福冈+由布院',
        'user_male_count': 1, 'user_female_count': 1, 'people_min': 2, 'people_max': 3, 'gender': '不限',
        'flex_before_days': 1, 'flex_after_days': 5, 'travel_pace': '慢悠悠'})
    assert r.status_code == 200, r.text
    d = _detail(client, cid)
    assert d['travel_date'] == new_date and d['duration_days'] == 7
    assert d['route']['cities'] == ['福冈', '由布院'] and d['route']['custom_title'] == '福冈+由布院'
    assert d['seeking']['people_max'] == 3 and d['seeking']['gender'] == '不限'
    assert (d['current_count'], d['team_size']) == (2, 5) and (d['flex_before_days'], d['flex_after_days']) == (1, 5)
    assert client.put(f'/api/companions/{cid}', headers=auth(3), json={'duration_days': 3}).status_code == 403
    assert client.put(f'/api/companions/{cid}', headers=auth(2), json={'people_min': 3, 'people_max': 2}).status_code == 400
    gen = _publish(client, auth, uid=4)
    assert client.put(f'/api/companions/{gen}', headers=auth(4), json={'cities': ['东京']}).status_code == 400
