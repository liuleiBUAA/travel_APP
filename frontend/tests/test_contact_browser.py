"""Real frontend browser regressions; API responses are route mocks, NOT backend E2E.
Run: /home/ubuntu/.hermes/hermes-agent/venv/bin/python3 -m unittest discover -s frontend/tests -v
No production requests or real database access are permitted by this harness.
"""
import json
import os
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
POST = dict(id=7, companion_id=7, user_name='本地回归旅伴', travel_date='2027-05-15',
            duration_days=4, route={'cities': ['巴黎', '里昂'], 'total_days': 4},
            seeking={'people_min': 1, 'people_max': 2, 'people_count': 2, 'gender': '不限'},
            transport_mode='公共交通', accommodation='各住各的', budget_level='经济',
            good_at_photo='一般', current_people='1人', similarity_score=.9,
            time_score=1, preference_score=.8, total_score=.9,
            contact_wechat='SHOULD_NEVER_RENDER', wechat_id='SHOULD_NEVER_RENDER')

class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

class ContactBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(ROOT)))
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.origin = f'http://127.0.0.1:{cls.server.server_port}'
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.page = self.browser.new_page(viewport={'width': 1200, 'height': 900})
        self.calls, self.errors, self.dialogs = [], [], []
        self.page.on('pageerror', lambda e: self.errors.append(str(e)))
        self.page.on('dialog', lambda d: (self.dialogs.append(d.message), d.dismiss()))
        self.remaining, self.used, self.unlocked, self.available = 3, 0, False, True
        self.failure = None
        self.page.route('**/*', self.route)
        self.page.add_init_script("localStorage.setItem('token','local-test-token')")
        self.page.goto(self.origin)
        self.page.wait_for_function("document.getElementById('userBarNickname').textContent.length > 0")

    def tearDown(self):
        self.assertEqual(self.errors, [], 'Unexpected browser JavaScript errors')
        forbidden = ('comments', 'exchange', '/team', '/chat', '/buy', '/upgrade', '/pay')
        self.assertFalse([c for c in self.calls if any(s in c[1] for s in forbidden)])
        self.page.close()

    def contact(self):
        return dict(success=True, available=self.available, unlocked=self.unlocked,
                    **({'wechat_id': 'local_wechat_7'} if self.unlocked else {}),
                    contact_remaining=self.remaining, contact_limit=3, contact_used=self.used)

    def route(self, route):
        req, url = route.request, urlsplit(route.request.url)
        if url.path.startswith('/api/'):
            self.calls.append((req.method, url.path, req.post_data_json if req.post_data else None, req.headers))
            data, status = {'success': True}, 200
            if url.path == '/api/auth/me':
                data.update(nickname='回归用户', user_id='viewer')
            elif url.path == '/api/membership':
                data.update(tier='free', contact_remaining=self.remaining, contact_used=self.used, contact_limit=3,
                            tiers={'free': {'name': '免费', 'contact_limit': 3},
                                   'basic': {'name': '基础', 'contact_limit': 20},
                                   'vip': {'name': 'VIP', 'contact_limit': 60}}, pricing_pending=True)
            elif url.path.endswith('/contact'):
                if self.failure:
                    status, data = self.failure
                else:
                    if req.method == 'POST' and self.available and not self.unlocked and self.remaining > 0:
                        self.remaining -= 1
                        self.used += 1
                        self.unlocked = True
                    data = self.contact()
            elif url.path in ('/api/companions/list', '/api/companions/search'):
                data.update(count=1, data=[POST], keyword='巴黎')
            elif url.path == '/api/companions/match':
                data.update(count=1, matches=[POST])
            elif url.path == '/api/companions/publish':
                data.update(companion_id=8)
            elif url.path == '/api/routes/generate':
                data.update(route=POST['route'])
            elif url.path == '/api/destinations/countries':
                data.update(countries=[])
            elif url.path == '/api/destinations/cities':
                data.update(cities=[])
            else:
                data.update(data=[])
            route.fulfill(status=status, json=data, headers={'Access-Control-Allow-Origin': '*'})
        elif req.url.startswith(self.origin):
            route.continue_()
        else:
            route.abort()  # Block production/external network, even if runtime configuration changes.

    def open_contact(self):
        self.page.locator('.tab-item').filter(has_text='找搭子').click()
        button = self.page.locator('#matchList [data-contact-id="7"]')
        expect(button).to_have_count(1)
        button.click()
        expect(self.page.locator('#contactModal')).to_have_class('modal active')

    def prepare_publish(self):
        self.page.evaluate("selectedCities = ['巴黎','里昂']; generatedRoute = {cities: selectedCities, total_days: 4}")
        self.page.locator('#userName').fill('回归用户')
        self.page.locator('#travelDate').fill('2027-05-15')

    def submit_publish(self):
        self.page.locator('#publishForm').evaluate('(form) => form.requestSubmit()')

    def test_controlled_unlock_and_repeat_does_not_charge(self):
        self.open_contact()
        expect(self.page.locator('#contactStatus')).not_to_contain_text('local_wechat_7')
        expect(self.page.locator('#contactStatus')).to_contain_text('剩余 3')
        self.assertEqual([c[0] for c in self.calls if c[1].endswith('/contact')], ['GET'])
        self.page.locator('#unlockContact').click()
        expect(self.page.locator('#contactWechat')).to_have_text('local_wechat_7')
        expect(self.page.locator('#contactStatus')).to_contain_text('剩余 2')
        self.page.locator('#contactModal .close-btn').click()
        self.open_contact()
        expect(self.page.locator('#contactWechat')).to_have_text('local_wechat_7')
        self.assertEqual(self.used, 1)
        self.assertEqual([c[0] for c in self.calls if c[1].endswith('/contact')], ['GET', 'POST', 'GET'])
        self.assertNotIn('SHOULD_NEVER_RENDER', self.page.content())
        for call in self.calls:
            if call[1].endswith('/contact'):
                self.assertEqual(call[3].get('authorization'), 'local-test-token')
        if os.environ.get('CONTACT_SCREENSHOT'):
            self.page.screenshot(path=os.environ['CONTACT_SCREENSHOT'])

    def test_contact_failure_and_retry_never_fake_decrement(self):
        self.open_contact()
        self.failure = (503, {'detail': '本地模拟服务繁忙'})
        self.page.locator('#unlockContact').click()
        expect(self.page.locator('#contactStatus')).to_contain_text('本地模拟服务繁忙')
        self.assertEqual(self.remaining, 3)
        self.failure = None
        self.page.locator('#unlockContact').click()
        expect(self.page.locator('#contactWechat')).to_have_text('local_wechat_7')

    def test_contact_unavailable_and_exhausted_disable_unlock(self):
        self.available = False
        self.open_contact()
        expect(self.page.locator('#unlockContact')).to_be_disabled()
        expect(self.page.locator('#contactStatus')).to_contain_text('未提供')
        self.page.locator('#contactModal .close-btn').click()
        self.available, self.remaining = True, 0
        self.open_contact()
        expect(self.page.locator('#unlockContact')).to_be_disabled()
        expect(self.page.locator('#contactStatus')).to_contain_text('额度已用完')

    def test_membership_is_read_only_and_uses_server_quotas(self):
        self.page.get_by_role('button', name='会员额度', exact=True).click()
        expect(self.page.locator('#membershipStatus')).to_contain_text('剩余 3')
        expect(self.page.locator('#membershipTiers')).to_contain_text('20')
        expect(self.page.locator('#membershipTiers')).to_contain_text('60')
        expect(self.page.locator('#membershipModal')).to_contain_text('价格待定')
        self.assertEqual(self.page.locator('#membershipModal button').count(), 1)
        self.assertTrue(any(c[1] == '/api/membership' and c[0] == 'GET' for c in self.calls))

    def test_publish_wechat_requires_explicit_unchecked_consent(self):
        self.prepare_publish()
        expect(self.page.locator('#contactConsent')).not_to_be_checked()
        self.page.locator('#contactWechatInput').fill('publish_wechat')
        self.submit_publish()
        expect(self.page.locator('#publishResult')).to_contain_text('授权')
        self.assertFalse(any(c[1] == '/api/companions/publish' for c in self.calls))
        self.page.locator('#contactConsent').check()
        self.submit_publish()
        expect(self.page.locator('#publishResult')).to_contain_text('发布成功')
        calls = [c for c in self.calls if c[1] == '/api/companions/publish']
        self.assertEqual(calls[0][2]['contact_wechat'], 'publish_wechat')
        self.assertIs(calls[0][2]['contact_consent'], True)
        self.assertEqual(calls[0][3].get('authorization'), 'local-test-token')
        expect(self.page.locator('#contactConsent')).not_to_be_checked()

    def test_publish_without_wechat_keeps_route_and_auto_match(self):
        self.prepare_publish()
        self.submit_publish()
        expect(self.page.locator('#publishResult')).to_contain_text('发布成功')
        call = next(c for c in self.calls if c[1] == '/api/companions/publish')
        self.assertNotIn('contact_wechat', call[2])
        self.assertIs(call[2]['contact_consent'], False)
        self.assertEqual(call[2]['route_json']['cities'], ['巴黎', '里昂'])
        self.assertTrue(any(c[1] == '/api/companions/match' for c in self.calls))

    def test_search_and_match_render_controlled_contact_without_raw_wechat(self):
        self.page.locator('.tab-item').filter(has_text='找搭子').click()
        self.page.locator('#searchKeyword').fill('巴黎')
        self.page.evaluate('searchCompanions()')
        expect(self.page.locator('#searchList [data-contact-id="7"]')).to_have_count(1)
        self.page.evaluate('displayMatches(' + json.dumps([POST]) + ')')
        expect(self.page.locator('#matchList [data-contact-id="7"]')).to_have_count(1)
        self.assertNotIn('SHOULD_NEVER_RENDER', self.page.content())

    def test_locked_payload_never_displays_injected_wechat(self):
        original = self.contact
        self.contact = lambda: dict(original(), wechat_id='MUST_STAY_PRIVATE')
        self.open_contact()
        expect(self.page.locator('#unlockContact')).to_be_enabled()
        expect(self.page.locator('#contactWechat')).to_be_empty()
        self.assertNotIn('MUST_STAY_PRIVATE', self.page.content())

    def test_quota_error_leaves_wechat_hidden(self):
        self.open_contact()
        self.failure = (429, {'detail': '联系额度不足'})
        self.page.locator('#unlockContact').click()
        expect(self.page.locator('#contactStatus')).to_contain_text('联系额度不足')
        expect(self.page.locator('#contactWechat')).to_be_empty()
        self.assertEqual(self.used, 0)

    def test_returned_quota_is_not_locally_decremented(self):
        self.open_contact()
        # Simulate backend returning authoritative accounting different from remaining-1.
        self.contact = lambda: dict(success=True, unlocked=True, wechat_id='server_value',
                                   contact_limit=60, contact_remaining=41, contact_used=19)
        self.page.locator('#unlockContact').click()
        expect(self.page.locator('#contactStatus')).to_contain_text('剩余 41 / 60 次 · 已用 19 次')
        expect(self.page.locator('#contactWechat')).to_have_text('server_value')

    def test_late_contact_response_after_logout_is_ignored(self):
        self.page.evaluate('''() => {
            const original = window.fetch;
            window.fetch = (url, options) => String(url).endsWith('/contact')
                ? new Promise(resolve => { window.resolveLateContact = () => resolve(new Response(JSON.stringify({
                    success: true, unlocked: true, wechat_id: 'LATE_PRIVATE_VALUE',
                    contact_remaining: 2, contact_limit: 3, contact_used: 1
                }), {status: 200})); }) : original(url, options);
        }''')
        self.open_contact()
        self.page.wait_for_function('typeof window.resolveLateContact === "function"')
        self.page.evaluate('logout(); window.resolveLateContact()')
        expect(self.page.locator('#contactModal')).not_to_have_class('modal active')
        expect(self.page.locator('#contactWechat')).to_be_empty()
        self.assertNotIn('LATE_PRIVATE_VALUE', self.page.content())

    def test_logout_clears_contact_and_guest_cannot_request_unlock(self):
        self.unlocked = True
        self.open_contact()
        expect(self.page.locator('#contactWechat')).to_have_text('local_wechat_7')
        self.page.evaluate('logout()')
        self.assertNotIn('local_wechat_7', self.page.content())
        self.calls.clear()
        self.page.locator('#matchList [data-contact-id="7"]').click()
        expect(self.page.locator('#authModal')).to_have_class('modal active')
        self.assertFalse(any(c[1].endswith('/contact') for c in self.calls))

if __name__ == '__main__':
    unittest.main()
