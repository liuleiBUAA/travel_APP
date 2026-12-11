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
    gr = client.get('/api/classic-routes/greece').json()['data']['route']['itinerary']
    assert any('⛴' in x['transport'] and '渡轮' in x['transport'] for x in gr)   # 跳岛走渡轮，不绕雅典飞
    assert all(r['best_months'] for r in data)
    us = client.get('/api/classic-routes/us-first').json()['data']['route']['itinerary']
    linked = {p['name'] for d in us for p in d.get('playbooks', [])}
    assert {'羚羊谷', '黄石国家公园', '大提顿国家公园'} <= linked          # 美西国家公园都能点开
    pb = client.get('/api/attractions/playbook?name=羚羊谷').json()['playbook']
    assert pb.get('hero')                                                 # 图库名不同也能靠 image_alias 取到图
    img = client.get(pb['hero'])
    assert img.status_code == 200 and 'max-age=2592000' in img.headers.get('cache-control', '')   # 图片让手机缓存 30 天
    assert 'max-age' not in client.get('/api/classic-routes').headers.get('cache-control', '')     # 接口数据不加
    assert client.get('/api/classic-routes/nope').status_code == 404


def test_country_name_expands_to_classic_route(env):
    """只写国家名「斐济」时按斐济经典路线排（楠迪+玛玛努卡+亚萨瓦），不再只给一天「游览斐济核心景点」。"""
    r = main.route_service.generate_from_cities(['斐济'], force_gateway_departure=False)
    play = [d for d in r['itinerary'] if not d['activity'].startswith(('【到达日】', '【离开日】'))]
    assert len(play) >= 7 and not any('核心景点' in d['activity'] for d in play)
