"""搜搭子的精准条件：组成、想找的性别和人数双向对上；没填的条件不筛。"""
from test_contact_quotas import env, main  # noqa: F401
from test_team_count import FUTURE, _publish


def _ids(client, q=''):
    return [x['companion_id'] for x in client.get(f'/api/companions/search?keyword=巴黎&date_center={FUTURE}{q}').json()['data']]


def test_search_precise_filters(env):
    client, _, auth, _ = env
    couple = _publish(client, auth, uid=2, male=1, female=1, people_max=2)   # 1男1女，想找 1-2 人
    girls = _publish(client, auth, uid=3, male=0, female=2, people_max=4)    # 2女，想找 1-4 人
    assert set(_ids(client)) == {couple, girls}                              # 不填条件：都出
    assert _ids(client, '&gender=女') == [girls]                             # 只找女生：要全是女生
    assert _ids(client, '&male_count=0&female_count=3') == [girls]           # 我们 3 人：超出第一帖想找的 2 人
    assert set(_ids(client, '&people_min=2&people_max=2')) == {couple, girls}
    assert _ids(client, '&people_min=1&people_max=1') == []                  # 只想找 1 个人：两帖都是 2 人
