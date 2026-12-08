"""经典路线：清单里每条都能用现有城市攻略生成，且不强制大城市进出。"""
from test_contact_quotas import env, main  # noqa: F401


def test_classic_routes_all_generate(env):
    client = env[0]
    data = client.get('/api/classic-routes').json()['data']
    assert len(data) >= 14
    for r in data:
        assert r['total_days'] and r['total_days'] >= 5, r
    d = client.get('/api/classic-routes/italy-south').json()['data']
    it = d['route']['itinerary']
    assert it[-1]['activity'] == '【离开日】从巴勒莫飞离'
    sw = client.get('/api/classic-routes/swiss').json()['data']['route']['itinerary']
    legs = [x['transport'] for x in sw if '跨城' in x['transport']]
    assert legs and all('火车' in x for x in legs)          # 瑞士城市间全坐火车
    assert client.get('/api/classic-routes/nope').status_code == 404
