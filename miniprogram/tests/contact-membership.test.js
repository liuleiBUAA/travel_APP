const test = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const root = path.resolve(__dirname, '..')
const source = file => fs.readFileSync(path.join(root, file), 'utf8')

function harness(file, responses = [], loggedIn = true, component = false) {
  const calls = [], navigation = [], clipboard = [], toasts = [], logs = []
  const app = { globalData: { userInfo: loggedIn ? { nickname: '旅人' } : null, selectedCities: [] } }
  const wx = {
    getStorageSync: () => loggedIn ? 'token' : '',
    request(opts) { calls.push(opts); const r = responses.shift(); if (r instanceof Error) opts.fail(r); else opts.success({ statusCode: r && r.detail ? 403 : 200, data: r }) },
    navigateTo: opts => navigation.push(opts.url),
    showToast: opts => toasts.push(opts.title),
    showModal: opts => { if (opts.success) opts.success({ confirm: true }) },
    setClipboardData: opts => clipboard.push(opts.data),
    showLoading() {}, hideLoading() {}, navigateBack() {}
  }
  const apiModule = { exports: {} }
  vm.runInNewContext(source('utils/api.js'), { module: apiModule, wx, console: { log: (...args) => logs.push(args.join(' ')), error: (...args) => logs.push(args.join(' ')) } })
  let definition
  vm.runInNewContext(source(file), { require: () => apiModule.exports, Page: d => { definition = d }, Component: d => { definition = d }, getApp: () => app, wx, console, setTimeout: () => {} })
  const page = { ...definition, ...(component ? definition.methods : {}), data: JSON.parse(JSON.stringify(definition.data)), setData(update) { Object.assign(this.data, update) } }
  page.data.companionId = '42'
  page.data.isLoggedIn = loggedIn
  return { page, calls, navigation, clipboard, toasts, logs, api: apiModule.exports }
}
const locked = { success: true, available: true, unlocked: false, contact_remaining: 3, contact_limit: 3, contact_used: 0 }
const unlocked = { success: true, available: true, unlocked: true, wechat_id: 'travel_42', contact_remaining: 2, contact_limit: 3, contact_used: 1 }

test('detail initial state uses GET contact without exposing locked wechat', async () => {
  const h = harness('pages/trip-detail/trip-detail.js', [{ ...locked, wechat_id: 'must_hide' }])
  await h.page.loadContact()
  assert.equal(h.calls[0].method, 'GET')
  assert.match(h.calls[0].url, /\/companions\/42\/contact$/)
  assert.equal(h.page.data.contact.wechat_id, '')
  assert.equal(h.page.data.contact.contact_remaining, 3)
})
test('unlock uses POST and only server response updates quota, repeat copies without another POST', async () => {
  const h = harness('pages/trip-detail/trip-detail.js', [unlocked])
  h.page.data.contact = { ...locked }
  const pending = h.page.onUnlockContact()
  assert.equal(h.page.data.contact.contact_remaining, 3)
  await pending
  assert.equal(h.calls[0].method, 'POST')
  assert.match(h.calls[0].url, /\/companions\/42\/contact$/)
  assert.equal(h.page.data.contact.contact_remaining, 2)
  assert.equal(h.page.data.contact.wechat_id, 'travel_42')
  await h.page.onUnlockContact()
  h.page.copyWechat()
  assert.equal(h.calls.length, 1)
  assert.ok(h.clipboard.includes('travel_42'))
})
test('GET restores previously unlocked contact at zero remaining and permits copy', async () => {
  const h = harness('pages/trip-detail/trip-detail.js', [{ ...unlocked, contact_remaining: 0 }])
  await h.page.loadContact()
  await h.page.onUnlockContact()
  assert.equal(h.calls.length, 1)
  assert.deepEqual(h.clipboard, ['travel_42'])
})
test('insufficient quota handles structured detail, navigates to membership, never locally decrements', async () => {
  const h = harness('pages/trip-detail/trip-detail.js', [{ detail: { code: 'CONTACT_QUOTA_EXHAUSTED', message: '查看额度不足', contact_remaining: 0 } }])
  h.page.data.contact = { ...locked }
  await h.page.onUnlockContact()
  assert.match(h.page.data.contactError, /查看额度不足/)
  assert.ok(h.navigation.includes('/pages/membership/membership'))
  assert.equal(h.page.data.contact.contact_used, 0)
  assert.equal(h.page.data.contactLoading, false)
})
test('string errors and network failures remain readable, no unlock/charge on failure', async () => {
  for (const response of [{ detail: '微信暂不可用' }, new Error('offline')]) {
    const h = harness('pages/trip-detail/trip-detail.js', [response])
    h.page.data.contact = { ...locked }
    await h.page.onUnlockContact()
    assert.equal(typeof h.page.data.contactError, 'string')
    assert.ok(h.page.data.contactError.length > 0)
    assert.equal(h.page.data.contact.unlocked, false)
    assert.equal(h.page.data.contact.contact_remaining, 3)
  }
})
test('guest must login, unavailable contact cannot unlock, duplicate taps cannot send two POSTs', async () => {
  const guest = harness('pages/trip-detail/trip-detail.js', [], false)
  await guest.page.onUnlockContact()
  assert.equal(guest.calls.length, 0)
  assert.ok(guest.navigation.includes('/pages/login/login'))
  const h = harness('pages/trip-detail/trip-detail.js', [unlocked])
  h.page.data.contact = { ...locked, available: false }
  await h.page.onUnlockContact()
  assert.equal(h.calls.length, 0)
  h.page.data.contact.available = true
  await Promise.all([h.page.onUnlockContact(), h.page.onUnlockContact()])
  assert.equal(h.calls.length, 1)
})
test('membership loads API tier limits without local hardcoded quota or payment', async () => {
  const response = { success: true, tier: 'basic', contact_remaining: 17, contact_limit: 23, contact_used: 6, tiers: { free: { name: '免费', contact_limit: 4 }, basic: { name: '基础', contact_limit: 23 }, vip: { name: 'VIP', contact_limit: 65 } }, pricing_pending: true }
  const h = harness('pages/membership/membership.js', [response])
  await h.page.loadMembership()
  assert.match(h.calls[0].url, /\/membership$/)
  assert.equal(h.calls[0].method, 'GET')
  assert.equal(h.page.data.membership.contact_limit, 23)
  assert.equal(h.page.data.tiers.length, 3)
  assert.doesNotMatch(source('pages/membership/membership.wxml'), /充值|¥|￥|购买/)
})
function publishHarness(response = { success: true, companion_id: 5 }) {
  const h = harness('components/publish-panel/publish-panel.js', [response, { count: 0 }], true, true)
  Object.assign(h.page.data, { inputMode: 'smart', isCN: true, currentRegion: '国内', selectedCities: ['北京'], travelDate: '2027-01-01' })
  return h
}
test('publish requires separate opt-in only when wechat has value; sends explicit consent', async () => {
  const h = publishHarness()
  assert.equal(h.page.data.contactConsent, false)
  h.page.data.contactWechat = 'wx_test'
  await h.page.publish()
  assert.equal(h.calls.length, 0)
  assert.ok(h.toasts.some(t => /授权|同意/.test(t)))
  h.page.onContactConsentChange({ detail: { value: ['consent'] } })
  await h.page.publish()
  assert.equal(h.calls[0].data.contact_wechat, 'wx_test')
  assert.equal(h.calls[0].data.contact_consent, true)
  assert.deepEqual(Array.from(h.calls[0].data.route_json.cities), ['北京'])
})
test('blank wechat does not block route publishing or implicitly consent', async () => {
  const h = publishHarness()
  h.page.data.contactWechat = '   '
  await h.page.publish()
  assert.equal(h.calls[0].data.contact_consent, false)
  assert.ok(!h.calls[0].data.contact_wechat)
  assert.equal(h.page.data.publishOk, true)
})
test('failed publication detail is not shown as publish success', async () => {
  const h = publishHarness({ detail: { message: '发布未通过' } })
  await h.page.publish()
  assert.equal(h.page.data.publishOk, false)
  assert.match(h.page.data.publishMsg, /发布未通过/)
  assert.equal(h.calls.length, 1)
})
test('registered and reachable UI has no legacy social workflows; search logic untouched', () => {
  const config = JSON.parse(source('app.json'))
  assert.ok(config.pages.includes('pages/membership/membership'))
  assert.ok(!config.pages.includes('pages/my-buddies/my-buddies'))
  for (const file of ['pages/trip-detail/trip-detail.wxml', 'components/search-panel/search-panel.wxml', 'pages/profile/profile.wxml', 'pages/home/home.wxml', 'pages/login/login.wxml', 'pages/card-edit/card-edit.wxml', 'pages/agreement/agreement.wxml']) {
    assert.doesNotMatch(source(file), /留言|组队|交换微信|交换联系方式|申请加入|item\.team|exchangeStatus/)
  }
  assert.doesNotMatch(source('utils/api.js'), /\/comments|\/exchanges|\/team|\/flight-status/)
  assert.match(source('pages/trip-detail/trip-detail.wxml'), /seeking.people_max/)
  assert.match(source('pages/trip-detail/trip-detail.wxml'), /onToggleLike/)
  assert.match(source('pages/trip-detail/trip-detail.wxml'), /open-type="share"/)
})

test('API logs do not leak returned wechat, submitted wechat or auth token', async () => {
  const h = harness('pages/trip-detail/trip-detail.js', [unlocked, { success: true }])
  await h.api.getContact(42)
  await h.api.publishCompanion({ contact_wechat: 'secret_contact' })
  assert.doesNotMatch(h.logs.join('\n'), /travel_42|secret_contact|token\.\.\./)
})
test('zero quota routes to membership without POST, GET failure clears stale unlock and allows retry', async () => {
  const h = harness('pages/trip-detail/trip-detail.js', [{ detail: '登录已过期' }, locked])
  h.page.data.contact = { ...locked, contact_remaining: 0 }
  await h.page.onUnlockContact()
  assert.equal(h.calls.length, 0)
  assert.ok(h.navigation.includes('/pages/membership/membership'))
  h.page.data.contact = { ...unlocked }
  await h.page.loadContact()
  assert.equal(h.page.data.contact, null)
  assert.match(h.page.data.contactError, /登录已过期/)
  await h.page.loadContact()
  assert.equal(h.page.data.contact.contact_remaining, 3)
})
test('changing wechat resets explicit consent; membership error stays readable', async () => {
  const h = publishHarness()
  h.page.data.contactConsent = true
  h.page.onContactWechatInput({ detail: { value: 'different_wechat' } })
  assert.equal(h.page.data.contactConsent, false)
  const m = harness('pages/membership/membership.js', [{ detail: { message: '会员信息暂不可用' } }])
  await m.page.loadMembership()
  assert.match(m.page.data.error, /会员信息暂不可用/)
  assert.equal(m.page.data.loading, false)
})
