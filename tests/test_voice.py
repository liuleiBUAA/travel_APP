"""语音助手「说一句话出攻略」「问去哪」：大模型只出意图和地点/月份/天数（这里打桩），路线和回话都来自数据。"""
from test_contact_quotas import env, main  # noqa: F401
from services.voice_route_service import best_month_set


def _say(client, monkeypatch, intent, cities=(), month=None, days=None, exclude=(), only=False):
    monkeypatch.setattr(main, 'parse_intent', lambda msgs: {
        'intent': intent, 'need_more': False, 'reply': '好的',
        'slots': {'cities': list(cities), 'only': only, 'exclude': list(exclude), 'travel_month': month, 'duration_days': days, 'seeking': None}})
    r = client.post('/api/voice/assistant', json={'messages': [{'role': 'user', 'content': 'x'}]})
    assert r.status_code == 200, r.text
    return r.json()


def test_best_month_parse():
    assert best_month_set('4–6月、9–10月') == {4, 5, 6, 9, 10}
    assert best_month_set('11月–次年4月') == {11, 12, 1, 2, 3, 4}
    assert best_month_set('6月下旬–7月中旬') == {6, 7}


def test_make_guide_uses_classic_route_and_warns_off_season(env, monkeypatch):
    client = env[0]
    r = _say(client, monkeypatch, 'make_guide', ['黄石'], month=7)
    assert r['action'] == 'show_route' and r['data']['classic_id'] == 'us-yellowstone'   # 地名在路线名里、城市少的优先
    assert r['data']['month_ok'] is True and '最佳月份' in r['reply']
    assert len(r['data']['days']) == r['data']['play_days']
    r = _say(client, monkeypatch, 'make_guide', ['冰岛'], month=1)
    assert r['data']['month_ok'] is False and '6–8月' in r['reply']
    r = _say(client, monkeypatch, 'make_guide', ['瑞士'], month=7, days=10)
    assert '10天' in r['reply'] and '玩8天' in r['reply']                               # 天数对不上就照实说


def test_make_guide_generates_when_no_classic(env, monkeypatch):
    client = env[0]
    r = _say(client, monkeypatch, 'make_guide', ['伦敦', '巴黎'], month=6)
    assert r['action'] == 'show_route' and r['data']['source'] == 'generated' and r['data']['days']
    r = _say(client, monkeypatch, 'make_guide', ['火星'])
    assert r['action'] == 'ask' and r['data'] is None


def test_recommend_by_month_days_area(env, monkeypatch):
    client = env[0]
    r = _say(client, monkeypatch, 'recommend', month=1)
    assert r['action'] == 'show_classic' and len(r['data']['list']) == 3
    assert all(1 in best_month_set(x['best_months']) for x in r['data']['list'])
    r = _say(client, monkeypatch, 'recommend', ['东南亚'], month=12)
    assert r['data']['list'] and all(12 in best_month_set(x['best_months']) for x in r['data']['list'])


def test_make_guide_only_or_without_some_cities(env, monkeypatch):
    """「只要因特拉肯和卢塞恩」「瑞士但不要采尔马特」：按经典路线顺序用剩下的城市现排。"""
    client = env[0]
    for kw in ({'cities': ['因特拉肯', '卢塞恩']}, {'cities': ['瑞士'], 'exclude': ['采尔马特']}):
        r = _say(client, monkeypatch, 'make_guide', month=7, **kw)
        assert r['data']['source'] == 'generated' and r['data']['cities'] == ['因特拉肯', '卢塞恩']
        assert '采尔马特' not in {d['stay'] for d in r['data']['days']}
    r = _say(client, monkeypatch, 'make_guide', ['采尔马特', '因特拉肯', '卢塞恩'])
    assert r['data']['classic_id'] == 'swiss'                                  # 点的正好是整条经典线


def test_single_city_gives_whole_classic_unless_only(env, monkeypatch):
    client = env[0]
    r = _say(client, monkeypatch, 'make_guide', ['采尔马特'], month=7)
    assert r['data']['classic_id'] == 'swiss' and '只去采尔马特' in r['reply']   # 「去采尔马特」→ 整条瑞士线
    r = _say(client, monkeypatch, 'make_guide', ['采尔马特'], month=7, only=True)
    assert r['data']['source'] == 'generated' and r['data']['cities'] == ['采尔马特']


def test_find_companion_by_place_distance(env, monkeypatch):
    """找搭子按地名库对地点：同城 > 离得近（福冈-别府）> 同国家（东京），不认识的国家不混进来。"""
    from datetime import date, timedelta
    client, _, auth, _ = env
    d = (date.today() + timedelta(days=40)).isoformat()
    def pub(uid, cities):
        body = {'route_json': {'cities': cities, 'itinerary': []}, 'travel_date': d, 'duration_days': 5,
                'contact_wechat': 'wx', 'contact_consent': True}
        r = client.post('/api/companions/publish', json=body, headers=auth(uid))
        assert r.status_code == 200, r.text
        return r.json()['companion_id']
    same, near, country, far = pub(2, ['福冈']), pub(3, ['别府']), pub(4, ['东京']), pub(5, ['巴黎'])
    r = _say(client, monkeypatch, 'find_companion', ['福冈'])
    got = [(x['companion_id'], x['match_reason']) for x in r['data']['list']]
    assert [g[0] for g in got] == [same, near, country]
    assert '别府' in got[1][1] and '日本' in got[2][1]
    assert client.get('/api/places/suggest?q=福').json()['data'][2]['zh'] == '福冈'


def test_search_page_uses_place_tiers(env):
    """「搜搭子」页按关键词搜：福冈 → 福冈 > 别府（附近）> 东京（同国），巴黎不出现。"""
    from datetime import date, timedelta
    client, _, auth, _ = env
    d = (date.today() + timedelta(days=40)).isoformat()
    ids = []
    for uid, cities in ((2, ['东京']), (3, ['别府']), (4, ['福冈']), (5, ['巴黎'])):
        body = {'route_json': {'cities': cities, 'itinerary': []}, 'travel_date': d, 'duration_days': 5,
                'contact_wechat': 'wx', 'contact_consent': True}
        ids.append(client.post('/api/companions/publish', json=body, headers=auth(uid)).json()['companion_id'])
    data = client.get('/api/companions/search?keyword=福冈').json()['data']
    assert [x['companion_id'] for x in data] == [ids[2], ids[1], ids[0]]
    assert data[1]['match_reason'].startswith('Ta 去别府')


def test_card_cover_follows_searched_city(env, monkeypatch):
    """帖子去「京都、大阪」，用户搜大阪 → 卡片背景用大阪的图，不用京都的金阁寺。"""
    from datetime import date, timedelta
    client, _, auth, _ = env
    d = (date.today() + timedelta(days=40)).isoformat()
    body = {'route_json': {'cities': ['京都', '大阪'], 'itinerary': []}, 'travel_date': d, 'duration_days': 5,
            'contact_wechat': 'wx', 'contact_consent': True}
    client.post('/api/companions/publish', json=body, headers=auth(2))
    card = _say(client, monkeypatch, 'find_companion', ['大阪'])['data']['list'][0]
    assert '/大阪/' in card['cover'] and card['cover_label'].endswith('大阪')
    card = _say(client, monkeypatch, 'find_companion', ['京都'])['data']['list'][0]
    assert '/京都/' in card['cover']


def test_card_cover_is_postcard_spot(env, monkeypatch):
    """城市封面用明信片机位：斯塔万格=布道石，盖朗厄尔=七姐妹瀑布。"""
    from datetime import date, timedelta
    client, _, auth, _ = env
    d = (date.today() + timedelta(days=40)).isoformat()
    body = {'route_json': {'cities': ['斯塔万格', '盖朗厄尔'], 'itinerary': []}, 'travel_date': d, 'duration_days': 5,
            'contact_wechat': 'wx', 'contact_consent': True}
    client.post('/api/companions/publish', json=body, headers=auth(2))
    card = _say(client, monkeypatch, 'find_companion', ['盖朗厄尔'])['data']['list'][0]
    assert card['cover_label'] == '七姐妹瀑布 · 盖朗厄尔'
    card = _say(client, monkeypatch, 'find_companion', ['斯塔万格'])['data']['list'][0]
    assert card['cover_label'] == '布道石 · 斯塔万格'


def test_publish_auto_match_uses_place_tiers(env):
    """发布后自动找搭子（/api/companions/match）：我发福冈，去别府的（附近）和东京的（同国）也能匹配到，并给理由。"""
    from datetime import date, timedelta
    client, _, auth, _ = env
    d = (date.today() + timedelta(days=40)).isoformat()
    for uid, cities in ((2, ['别府']), (3, ['东京']), (4, ['巴黎'])):
        body = {'route_json': {'cities': cities, 'itinerary': []}, 'travel_date': d, 'duration_days': 5,
                'contact_wechat': 'wx', 'contact_consent': True}
        client.post('/api/companions/publish', json=body, headers=auth(uid))
    r = client.post('/api/companions/match', headers=auth(5), json={
        'route_json': {'cities': ['福冈']}, 'travel_date': d, 'match_mode': 'fuzzy'}).json()
    got = {tuple(m['cities']): m['match_reason'] for m in r['matches']}
    assert set(got) == {('别府',), ('东京',)} and '别府' in got[('别府',)]
    assert r['matches'][0]['cities'] == ['别府']                    # 附近的排在同国家前面


def test_match_requires_composition_people_gender(env):
    """组成/人数/性别双向都要对上：对方找女生、我们是男生 → 不匹配；对方找 1-2 人、我们 3 人 → 不匹配。"""
    from datetime import date, timedelta
    client, _, auth, _ = env
    d = (date.today() + timedelta(days=40)).isoformat()
    def pub(uid, male, female, gender, pmin, pmax):
        body = {'route_json': {'cities': ['京都'], 'itinerary': []}, 'travel_date': d, 'duration_days': 5,
                'user_male_count': male, 'user_female_count': female,
                'seeking': {'people_min': pmin, 'people_max': pmax, 'gender': gender},
                'contact_wechat': 'wx', 'contact_consent': True}
        return client.post('/api/companions/publish', json=body, headers=auth(uid)).json()['companion_id']
    want_girls = pub(2, 0, 2, '女', 1, 2)      # 两个女生找女生
    any_small = pub(3, 1, 1, '不限', 1, 2)     # 情侣找 1-2 人
    any_big = pub(4, 2, 2, '不限', 1, 4)       # 四个人找 1-4 人
    def match(male, female, gender='不限', pmin=None, pmax=None):
        r = client.post('/api/companions/match', headers=auth(9), json={
            'route_json': {'cities': ['京都']}, 'travel_date': d, 'match_mode': 'fuzzy',
            'user_male_count': male, 'user_female_count': female, 'gender': gender, 'people_min': pmin, 'people_max': pmax}).json()
        return {m['companion_id'] for m in r['matches']}
    assert match(2, 0) == {any_small, any_big}                    # 两个男生：找女生的那条不出现
    assert match(0, 3) == {any_big}                               # 三个女生：找 1-2 人的都装不下
    assert match(1, 0) == {any_small, any_big}                    # 一个男生：找女生的那条不出现
    assert match(0, 1, gender='女') == {want_girls}               # 我只找女生：队里有男生的不出现
    assert match(0, 1, pmin=1, pmax=2) == {want_girls, any_small}  # 我找 1-2 人：四人队不出现


def test_match_follows_edited_headcount(env):
    """队长改人数后匹配跟着变：目标 4 人、已有 3 人 → 只差 1 人，两个人的队伍就匹配不上；成团后不再出现。"""
    from datetime import date, timedelta
    client, _, auth, _ = env
    d = (date.today() + timedelta(days=40)).isoformat()
    body = {'route_json': {'cities': ['京都'], 'itinerary': []}, 'travel_date': d, 'duration_days': 5,
            'user_male_count': 1, 'user_female_count': 1, 'seeking': {'people_min': 1, 'people_max': 2, 'gender': '不限'},
            'contact_wechat': 'wx', 'contact_consent': True}
    cid = client.post('/api/companions/publish', json=body, headers=auth(2)).json()['companion_id']
    match = lambda m, f: [x['companion_id'] for x in client.post('/api/companions/match', headers=auth(9), json={
        'route_json': {'cities': ['京都']}, 'travel_date': d, 'match_mode': 'fuzzy',
        'user_male_count': m, 'user_female_count': f}).json()['matches']]
    assert match(0, 2) == [cid]
    client.put(f'/api/companions/{cid}/headcount', headers=auth(2), json={'male_count': 1, 'female_count': 2, 'team_size': 4})
    assert match(0, 2) == [] and match(0, 1) == [cid]
    client.put(f'/api/companions/{cid}/headcount', headers=auth(2), json={'male_count': 2, 'female_count': 2, 'team_size': 4})
    assert match(0, 1) == []


def test_detail_has_cover_for_share(env):
    """行程详情带封面图（分享卡片和海报用）：去斯塔万格的帖子 → 布道石。"""
    from datetime import date, timedelta
    client, _, auth, _ = env
    d = (date.today() + timedelta(days=40)).isoformat()
    body = {'route_json': {'cities': ['斯塔万格'], 'itinerary': []}, 'travel_date': d, 'duration_days': 5,
            'contact_wechat': 'wx', 'contact_consent': True}
    cid = client.post('/api/companions/publish', json=body, headers=auth(2)).json()['companion_id']
    data = client.get(f'/api/companions/{cid}').json()['data']
    assert data['cover'] and data['cover_label'] == '布道石 · 斯塔万格'


def test_voice_find_filters_by_composition_and_publish_card_prefilled(env, monkeypatch):
    """语音里说了「我们两个女生、找女生」：找搭子按组成筛；发帖确认卡带上听到的组成和人数。"""
    from datetime import date, timedelta
    client, _, auth, _ = env
    d = date.today() + timedelta(days=40)
    def pub(uid, male, female, gender):
        body = {'route_json': {'cities': ['福冈'], 'itinerary': []}, 'travel_date': d.isoformat(), 'duration_days': 5,
                'user_male_count': male, 'user_female_count': female,
                'seeking': {'people_min': 1, 'people_max': 2, 'gender': gender}, 'contact_wechat': 'wx', 'contact_consent': True}
        return client.post('/api/companions/publish', json=body, headers=auth(uid)).json()['companion_id']
    girls = pub(2, 0, 2, '女')
    boys = pub(3, 2, 0, '男')
    def say(intent, **slots):
        base = {'cities': ['福冈'], 'travel_month': d.month, 'exclude': [], 'only': False}
        monkeypatch.setattr(main, 'parse_intent', lambda msgs: {'intent': intent, 'need_more': False, 'reply': '好的', 'slots': {**base, **slots}})
        return client.post('/api/voice/assistant', json={'messages': [{'role': 'user', 'content': 'x'}]}).json()
    r = say('find_companion', male_count=0, female_count=2, gender='女')
    assert [x['companion_id'] for x in r['data']['list']] == [girls]
    r = say('find_companion')                                     # 没说组成：都出来，并建议补充
    assert {x['companion_id'] for x in r['data']['list']} == {girls, boys} and '几男几女' in r['reply']
    r = say('publish_route', male_count=1, female_count=1, people_min=1, people_max=2, gender='不限', travel_date='08-08')
    assert r['action'] == 'confirm_publish'
    assert (r['data']['male_count'], r['data']['female_count'], r['data']['people_max'], r['data']['travel_date']) == (1, 1, 2, '08-08')


def test_backfill_old_post_city_names(env):
    """老帖子城市写成「福岡」「🔄 黄石大提顿环线」：启动迁移后补上标准名，搜「福冈」「黄石」都能搜到。"""
    from datetime import date, timedelta
    import database, models
    from migrate_place_names import migrate
    _, factory, _, _ = env
    with factory() as db:
        db.add(models.Companion(user_id='2', user_name='u', route_json='{"cities":["福岡"]}', cities='福岡',
                                travel_date=date.today() + timedelta(days=30), duration_days=3, seeking='{}'))
        db.commit()
    assert migrate(database.engine) == 1 and migrate(database.engine) == 0      # 幂等
    with factory() as db:
        assert db.query(models.Companion).first().cities == '福岡,福冈'


def test_new_post_alerts_matching_owners(env, monkeypatch):
    """有人发了同期去别府（离福冈近）的帖 → 给发福冈帖、点过允许的人推提醒；去巴黎的、时间对不上的不推。"""
    from datetime import date, timedelta
    from services import notify_service
    client, _, auth, _ = env
    sent = []
    monkeypatch.setenv('WX_SUBSCRIBE_TEMPLATE_ID', 'tmpl')
    monkeypatch.setattr(notify_service, '_send', lambda openid, tmpl, text, page: sent.append((openid, text, page)))
    monkeypatch.setattr(notify_service.threading, 'Thread',
                        lambda target, args, daemon: type('T', (), {'start': lambda self: target(*args)})())
    d = date.today() + timedelta(days=40)
    def pub(uid, cities, when):
        body = {'route_json': {'cities': cities, 'itinerary': []}, 'travel_date': when.isoformat(), 'duration_days': 5,
                'contact_wechat': 'wx', 'contact_consent': True}
        return client.post('/api/companions/publish', json=body, headers=auth(uid)).json()['companion_id']
    pub(2, ['福冈'], d); pub(3, ['巴黎'], d); pub(4, ['福冈'], d + timedelta(days=60))
    import database, models
    with database.SessionLocal() as db:
        for uid in (2, 3, 4):
            notify_service.add_credit(db, uid)
            u = db.get(models.User, uid)
            u.openid = u.openid or f'openid{uid}'
        db.commit()
    new_id = pub(5, ['别府'], d)
    assert len(sent) == 1 and sent[0][0] == 'test2' and '别府' in sent[0][1] and str(new_id) in sent[0][2]
