"""AA 记账本：平摊、多币种锁汇率、最少转账结算、权限。汇率接口一律打桩，不联网。"""
import pytest

from test_contact_quotas import env, models, main  # noqa: F401  复用同一套临时库夹具
from services import ledger_service as ls

USD_RATES = {'USD': 1.0, 'CNY': 7.0, 'EUR': 0.875, 'JPY': 140.0, 'ISK': 126.0}


@pytest.fixture
def lg(env, monkeypatch):
    client, factory, auth, _ = env
    calls = []
    def fake_fetch():
        calls.append(1)
        return USD_RATES
    monkeypatch.setattr(ls, '_fetch_usd_rates', fake_fetch)

    def create(uid=1, name='冰岛自驾', base='CNY'):
        r = client.post('/api/ledgers', json={'name': name, 'base_currency': base}, headers=auth(uid))
        assert r.status_code == 200, r.text
        return r.json()['ledger_id'], r.json()['invite_code']

    def join(code, uid):
        r = client.post('/api/ledgers/join', json={'invite_code': code}, headers=auth(uid))
        assert r.status_code == 200, r.text

    def spend(lid, uid, amount, payer, parts, currency='CNY', title='晚饭', rate=None):
        body = {'title': title, 'amount': str(amount), 'currency': currency,
                'payer_id': payer, 'participant_ids': parts}
        if rate is not None:
            body['rate'] = rate
        return client.post(f'/api/ledgers/{lid}/expenses', json=body, headers=auth(uid))

    def view(lid, uid=1):
        r = client.get(f'/api/ledgers/{lid}', headers=auth(uid))
        assert r.status_code == 200, r.text
        return r.json()['data']
    return client, auth, create, join, spend, view, calls


def test_user_example_abcd(lg):
    """A 付 300 由 ABC 平摊，B 付 200 由 BD 平摊 → C 给 A 100、D 给 A 100。"""
    client, auth, create, join, spend, view, _ = lg
    A, B, C, D = 1, 2, 3, 4
    lid, code = create(A)
    for u in (B, C, D):
        join(code, u)
    assert spend(lid, A, 300, A, [A, B, C]).status_code == 200
    assert spend(lid, B, 200, B, [B, D]).status_code == 200
    v = view(lid)
    pairs = sorted((t['from'], t['to'], t['amount']) for t in v['settlement'])
    assert pairs == [(C, A, 100.0), (D, A, 100.0)]
    assert {m['user_id']: m['balance'] for m in v['members']} == {A: 200.0, B: 0.0, C: -100.0, D: -100.0}
    assert v['total'] == 500.0


def test_uneven_cents_add_up(lg):
    _, _, create, join, spend, view, _ = lg
    lid, code = create(1)
    join(code, 2); join(code, 3)
    spend(lid, 1, 100, 1, [1, 2, 3])  # 100 元 3 人：33.34/33.33/33.33
    v = view(lid)
    assert sum(m['balance'] for m in v['members']) == pytest.approx(0)
    assert sum(t['amount'] for t in v['settlement']) == pytest.approx(66.66)


def test_foreign_currency_locked_rate(lg):
    _, _, create, join, spend, view, calls = lg
    lid, code = create(1)
    join(code, 2)
    assert spend(lid, 1, 100, 1, [1, 2], currency='EUR').status_code == 200   # 1 EUR = 8 CNY
    assert spend(lid, 2, 14000, 2, [1, 2], currency='JPY').status_code == 200  # 1 JPY = 0.05 CNY
    USD_RATES['EUR'] = 0.5  # 之后汇率变了，老账不能跟着变
    try:
        v = view(lid)
    finally:
        USD_RATES['EUR'] = 0.875
    eur, jpy = sorted(v['expenses'], key=lambda e: e['currency'])
    assert (eur['base_amount'], eur['rate']) == (800.0, pytest.approx(8.0))
    assert jpy['base_amount'] == 700.0 and jpy['amount'] == 14000
    assert [(t['from'], t['to'], t['amount']) for t in v['settlement']] == [(2, 1, 50.0)]
    assert len(calls) == 1  # 12 小时内只拉一次


def test_fx_failure_falls_back_then_manual_rate(lg, monkeypatch):
    client, _, create, join, spend, view, _ = lg
    def boom():
        raise OSError('network down')
    monkeypatch.setattr(ls, '_fetch_usd_rates', boom)
    lid, _ = create(1)
    r = spend(lid, 1, 10, 1, [1], currency='ISK')
    assert r.status_code == 503 and '手动' in r.json()['detail']
    assert spend(lid, 1, 1000, 1, [1], currency='ISK', rate=0.05).status_code == 200
    assert view(lid)['expenses'][0]['base_amount'] == 50.0
    assert client.get('/api/fx/rate?src=EUR&dst=CNY').status_code == 503


def test_permissions_and_validation(lg):
    client, auth, create, join, spend, view, _ = lg
    lid, code = create(1)
    join(code, 2)
    join(code, 2)  # 重复加入不报错、不重复
    assert len(view(lid)['members']) == 2
    assert client.get(f'/api/ledgers/{lid}', headers=auth(9)).status_code == 403
    assert spend(lid, 9, 10, 9, [9]).status_code == 403          # 非成员不能记账
    assert spend(lid, 1, 10, 1, [1, 9]).status_code == 400       # 平摊的人不在账本
    assert spend(lid, 1, -5, 1, [1]).status_code == 400
    assert spend(lid, 1, 'abc', 1, [1]).status_code == 400
    assert spend(lid, 1, 10, 1, [1], currency='XXX').status_code == 400
    assert client.post('/api/ledgers/join', json={'invite_code': 'nope'}, headers=auth(3)).status_code == 404
    eid = spend(lid, 2, 10, 2, [1, 2]).json()['expense_id']
    other = spend(lid, 1, 10, 1, [1, 2]).json()['expense_id']
    assert client.delete(f'/api/ledgers/{lid}/expenses/{other}', headers=auth(2)).status_code == 403
    assert client.delete(f'/api/ledgers/{lid}/expenses/{eid}', headers=auth(1)).status_code == 200  # 创建人可删
    assert [e['id'] for e in view(lid)['expenses']] == [other]


def test_my_ledgers_list(lg):
    client, auth, create, join, spend, _, _ = lg
    lid, code = create(1, name='日本')
    join(code, 2)
    spend(lid, 1, 90, 1, [1, 2])
    data = client.get('/api/ledgers', headers=auth(2)).json()['data']
    assert data == [{'id': lid, 'name': '日本', 'base_currency': 'CNY', 'member_count': 2,
                     'total': 90.0, 'my_balance': -45.0}]
    assert client.get('/api/ledgers', headers=auth(5)).json()['data'] == []


def test_settle_is_at_most_n_minus_1():
    bal = {1: 500, 2: -100, 3: -150, 4: -250, 5: 0}
    out = ls.settle(bal)
    assert len(out) <= 3 and sum(t['amount_minor'] for t in out) == 500


def test_no_currency_at_creation_and_switch_display(lg, monkeypatch):
    """建账本不选币种；第一笔账的币种当基准；结算时随时换币种看。"""
    client, auth, create, join, spend, view, _ = lg
    r = client.post('/api/ledgers', json={'name': '欧洲'}, headers=auth(1))
    assert r.status_code == 200, r.text
    lid, code = r.json()['ledger_id'], r.json()['invite_code']
    join(code, 2)
    assert view(lid)['expenses'] == []
    assert spend(lid, 1, 100, 1, [1, 2], currency='EUR').status_code == 200   # 第一笔是欧元 → 基准 EUR
    assert spend(lid, 2, 40, 2, [1, 2], currency='EUR').status_code == 200
    v = view(lid)
    assert (v['base_currency'], v['display_currency']) == ('EUR', 'EUR')
    assert [(t['from'], t['to'], t['amount']) for t in v['settlement']] == [(2, 1, 30.0)]   # 欧元记欧元结，没有汇率误差
    v = client.get(f'/api/ledgers/{lid}?currency=CNY', headers=auth(1)).json()['data']
    assert v['display_currency'] == 'CNY' and v['display_rate'] == pytest.approx(8.0)
    assert [(t['from'], t['to'], t['amount']) for t in v['settlement']] == [(2, 1, 240.0)]
    assert v['total'] == 1120.0
    v = client.get(f'/api/ledgers/{lid}?currency=JPY', headers=auth(1)).json()['data']
    assert v['settlement'][0]['amount'] == 4800                                          # 日元不带小数
    # 汇率拿不到：退回基准币种，不报错
    def boom():
        raise OSError('down')
    monkeypatch.setattr(ls, '_fetch_usd_rates', boom)
    from datetime import datetime, timedelta
    with __import__('database').SessionLocal() as db:
        for row in db.query(models.FxRate):
            row.fetched_at = datetime.utcnow() - timedelta(days=2)
        db.query(models.FxRate).filter(models.FxRate.currency == 'GBP').delete()
        db.commit()
    v = client.get(f'/api/ledgers/{lid}?currency=GBP', headers=auth(1)).json()['data']
    assert v['display_currency'] == 'EUR' and v['fx_failed'] is True
    assert client.get(f'/api/ledgers/{lid}?currency=XXX', headers=auth(1)).status_code == 400


def test_currency_search_keywords(lg):
    client = lg[0]
    data = client.get('/api/fx/currencies').json()['data']
    hit = lambda q: sorted(c['code'] for c in data if q in c['name'] or q.lower() in c['code'].lower() or q in c['keywords'])
    assert hit('克朗') == ['CZK', 'DKK', 'ISK', 'NOK', 'SEK']
    assert hit('美元') == ['USD'] and hit('泰国') == ['THB'] and hit('usd') == ['USD'] and hit('巴厘岛') == ['IDR']
