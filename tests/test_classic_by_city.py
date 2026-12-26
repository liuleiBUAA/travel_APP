"""经典路线按城市归拢（不展示逐日行程）+ 一串地名对标准名。"""
from test_contact_quotas import env, main  # noqa: F401
from services.classic_service import _by_city


def test_by_city_groups_and_strips_travel():
    days = [{"activity": "【到达日】飞抵巴黎", "stay": "巴黎"},
            {"activity": "凡尔赛宫", "stay": "巴黎", "playbooks": [{"name": "凡尔赛宫"}]},
            {"activity": "巴黎迪士尼 + 适时前往 阿维尼翁", "stay": "阿维尼翁"},          # 白天还在巴黎玩
            {"activity": "旧金山→蒙特雷、17英里", "stay": "蒙特雷"},
            {"activity": "佩吉→大峡谷（南缘），返回", "stay": "Page"},
            {"activity": "【离开日】从巴黎飞离", "stay": "-"}]
    got = {g["city"]: g["plays"] for g in _by_city(days)}
    assert got == {"巴黎": ["凡尔赛宫", "巴黎迪士尼"], "蒙特雷": ["17英里"], "佩吉": ["大峡谷（南缘）"]}


def test_every_classic_city_resolves(env):
    client = env[0]
    for r in client.get('/api/classic-routes').json()['data']:
        d = client.get(f"/api/classic-routes/{r['id']}").json()['data']
        names = [g['city'] for g in d['by_city']]
        res = client.get('/api/places/resolve', params={'names': ','.join(names)}).json()['data']
        assert names and all(g['plays'] for g in d['by_city'])
        assert all(x['kind'] == 'place' and x['country'] for x in res), (r['id'], [x for x in res if x['kind'] != 'place'])
        if r['id'] in ('uk', 'nz-north-south', 'us-first', 'seattle-alaska'):          # 单国路线不能认到别国去
            assert len({x['country'] for x in res} - {'加拿大'}) == 1, (r['id'], res)


def test_resolve_unknown_and_city_state(env):
    res = env[0].get('/api/places/resolve', params={'names': '新加坡,日本,啊不存在的地方'}).json()['data']
    assert [x['kind'] for x in res] == ['place', 'country', '']
