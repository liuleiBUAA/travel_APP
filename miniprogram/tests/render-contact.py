"""Render actual WXML/WXSS using explicit API fixtures, not a WeChat/device test.
Run: python miniprogram/tests/render-contact.py [output-directory]
Requires Python Playwright with Chromium. Does not call any live service.
"""
import json
import re
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else '/tmp/travel-miniprogram-contact')
OUT.mkdir(parents=True, exist_ok=True)
RENDER = r'''({markup, state}) => {
  const host = document.createElement('div'); host.innerHTML = markup;
  const value = (expr, scope) => { try { return Function('s', 'with(s){return (' + expr + ')}')(scope) } catch (_) { return '' } };
  const interpolate = (s, scope) => s.replace(/\{\{([\s\S]*?)\}\}/g, (_, expr) => { const v=value(expr, scope); return v == null ? '' : String(v) });
  const expr = (s, scope) => value(s.replace(/^\{\{|\}\}$/g, ''), scope);
  function children(parent, scope) {
    const result=document.createDocumentFragment(); let matched=false;
    for (const child of parent.childNodes) {
      if (child.nodeType === 3) { result.append(document.createTextNode(interpolate(child.textContent, scope))); continue }
      if (child.nodeType !== 1) continue;
      if (child.hasAttribute('wx:for')) {
        const list=expr(child.getAttribute('wx:for'), scope) || [];
        for (let i=0;i<list.length;i++) {
          const copy=child.cloneNode(true); copy.removeAttribute('wx:for');
          const wrap=document.createElement('div'); wrap.append(copy);
          result.append(children(wrap, {...scope, [child.getAttribute('wx:for-item') || 'item']:list[i], index:i}));
        }
        continue;
      }
      if (child.hasAttribute('wx:if')) { matched=!!expr(child.getAttribute('wx:if'), scope); if (!matched) continue }
      else if (child.hasAttribute('wx:elif')) { if (matched) continue; matched=!!expr(child.getAttribute('wx:elif'), scope); if (!matched) continue }
      else if (child.hasAttribute('wx:else')) { if (matched) continue; matched=true }
      else matched=false;
      const tag=child.tagName.toLowerCase();
      if (tag==='block') { result.append(children(child, scope)); continue }
      const el=document.createElement(({view:'div', text:'span', image:'img', 'checkbox-group':'div', checkbox:'input', picker:'div'})[tag] || tag);
      if (tag==='checkbox') el.type='checkbox';
      for (const attr of child.attributes) {
        if (attr.name.startsWith('wx:') || attr.name.startsWith('bind') || attr.name.startsWith('catch')) continue;
        if (attr.name==='checked' || attr.name==='disabled') { el[attr.name]=!!expr(attr.value, scope); continue }
        el.setAttribute(attr.name, interpolate(attr.value, scope));
      }
      el.append(children(child, scope)); result.append(el);
    }
    return result;
  }
  document.body.replaceChildren(children(host, state));
}'''


def css(paths):
    text = '\n'.join((ROOT / path).read_text() for path in paths)
    text = text.replace('page', 'body')
    return re.sub(r'(-?[\d.]+)rpx', lambda m: f'{float(m[1]) / 2}px', text)


def render(browser, name, page, state, required, absent=()):
    view = browser.new_page(viewport={'width': 390, 'height': 844}, device_scale_factor=2)
    view.set_content('<html><head><meta charset="utf-8"></head><body></body></html>')
    view.add_style_tag(content=css(['app.wxss', page + '.wxss']) + '\nbody{margin:0}button{font-family:inherit;border:0;width:100%}input[type=checkbox]{width:20px;height:20px;flex-shrink:0}')
    markup = (ROOT / (page + '.wxml')).read_text()
    if page.startswith('components/publish-panel/'):
        markup = markup.split('<!-- 发布信息 -->', 1)[1]
    view.evaluate(RENDER, {'markup': markup, 'state': state})
    text = view.locator('body').inner_text()
    for phrase in required:
        assert phrase in text, (name, phrase, text)
    for phrase in absent:
        assert phrase not in text, (name, phrase)
    assert view.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), (name, 'horizontal overflow')
    for selector in ['.contact-unlock', '.contact-quota', '.quota-number']:
        if view.locator(selector).count():
            assert view.locator(selector).first.is_visible(), (name, selector, 'hidden')
    if name in ('owner-fill', 'publish-required'):
        checkbox = view.locator('input[type=checkbox]')
        assert checkbox.count() == 1 and checkbox.is_visible() and not checkbox.is_checked(), name
        field = view.locator('input[placeholder="请输入微信号"]')
        assert field.is_visible() and field.input_value() == ('profile_example' if name == 'publish-required' else ''), name
    view.screenshot(path=str(OUT / (name + '.png')), full_page=True)
    (OUT / (name + '.html')).write_text(view.content())
    view.close()
    return {'name': name, 'required': required, 'screenshot': str(OUT / (name + '.png'))}


if __name__ == '__main__':
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=['--no-sandbox'])
        detail = {'loading': False, 'isLoggedIn': True, 'detail': {'user_name': '测试旅人', 'travel_date': '2027-01-01', 'duration_days': 5, 'flexibility_days': 3, 'author': {}}, 'route': {'cities': ['北京', '西安'], 'city_count': 2}, 'seeking': {'people_min': 1, 'people_max': 2}, 'contactLoading': False, 'contactError': '', 'liked': False, 'likeCount': 0, 'viewCount': 1, 'isCustom': False}
        quota = {'unlocked': False, 'available': True, 'contact_remaining': 3, 'contact_limit': 3, 'contact_used': 0}
        results = []
        for name, contact, expected in [('locked', quota, ['查看微信', '剩余 3 / 3']), ('unlocked', {**quota, 'unlocked': True, 'wechat_id': 'travel_demo', 'contact_remaining': 2, 'contact_used': 1}, ['travel_demo', '复制微信']), ('exhausted', {**quota, 'contact_remaining': 0}, ['额度不足，查看会员权益']), ('unavailable', {**quota, 'available': False}, ['暂未提供'])]:
            results.append(render(browser, name, 'pages/trip-detail/trip-detail', {**detail, 'contact': contact}, expected, ['留言', '组队', '交换']))
        results.append(render(browser, 'owner-fill', 'pages/trip-detail/trip-detail', {
            **detail, 'detailIsMine': True, 'canSetContact': True, 'ownerWechat': '', 'ownerConsent': False,
            'contact': {**quota, 'available': False, 'wechat_id': 'private_legacy_fixture'},
        }, ['本行程暂未启用微信联系方式', '确认并保存微信'], ['private_legacy_fixture', '发布者暂未提供']))
        results.append(render(browser, 'publish-required', 'components/publish-panel/publish-panel', {
            'travelDate': '2027-01-01', 'selectedCities': ['北京'], 'contactWechat': 'profile_example', 'contactConsent': False,
        }, ['本条行程联系微信', '*必填', '手动勾选'], ['不填也可']))
        membership = {'loading': False, 'isLoggedIn': True, 'error': '', 'tierName': '基础会员', 'membership': {'tier': 'basic', 'contact_remaining': 17, 'contact_limit': 23, 'contact_used': 6}, 'tiers': [{'key': 'free', 'name': '免费用户', 'contact_limit': 4}, {'key': 'basic', 'name': '基础会员', 'contact_limit': 23}, {'key': 'vip', 'name': 'VIP会员', 'contact_limit': 65}]}
        results.append(render(browser, 'membership', 'pages/membership/membership', membership, ['17', '23 次查看额度', '65 次查看额度', '暂未开放付费开通'], ['充值', '¥', '￥']))
        browser.close()
    (OUT / 'report.json').write_text(json.dumps({'verification': 'Actual WXML/WXSS + explicit API fixtures; NOT WeChat or device validation', 'results': results}, ensure_ascii=False, indent=2))
    print(json.dumps({'passed': len(results), 'output': str(OUT)}, ensure_ascii=False))
