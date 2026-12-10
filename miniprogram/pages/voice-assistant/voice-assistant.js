// 语音对话式助手：录音 → 微信同声传译转文字 → 后端意图路由 → 渲染对话+结果卡
const api = require('../../utils/api.js')

// 微信同声传译插件
const plugin = requirePlugin('WechatSI')
const manager = plugin.getRecordRecognitionManager()

Page({
  data: {
    messages: [],        // 对话气泡：{role:'user'|'assistant', text, type, data}
    recording: false,    // 是否正在录音
    loading: false,      // 是否在等后端
    publishCard: null,
    publishIndex: -1,
    publishing: false,
    contactWechat: '',
    contactConsent: false,
    inputText: '',       // 文本输入兜底
    scrollToView: ''     // 滚动锚点
  },

  onLoad() {
    this.initRecord()
    // 开场白
    this.pushMsg('assistant', '你好呀！说一句话就行，比如「7月去瑞士玩10天」「12月去哪玩好」「找7月去日本的搭子」「圣托里尼有什么好玩的」～', 'text')
  },

  onShow() {
    this.prefillPublishWechat()
  },

  onUnload() {
    this._publishUnloaded = true
  },

  syncPublishIdentity() {
    const token = wx.getStorageSync('token') || ''
    if (!this._publishIdentity || this._publishIdentity.token !== token) {
      this._publishIdentity = { token }
      this.setData({ contactWechat: '', contactConsent: false })
    }
    return this._publishIdentity
  },

  async prefillPublishWechat() {
    if (this._publishUnloaded) return
    const identity = this.syncPublishIdentity()
    const card = this.data.publishCard
    if (!card || !identity.token || identity.card === card) return
    identity.card = card
    const index = this.data.publishIndex
    try {
      const me = await api.getMe()
      if (this._publishUnloaded || identity !== this.syncPublishIdentity() || this.data.publishIndex !== index || identity.editedIndex === index) return
      if (me && (me.user_id || me.success === true) && typeof me.wechat_id === 'string') {
        this.setData({ contactWechat: me.wechat_id.trim(), contactConsent: false })
      }
    } catch (_) {
      if (identity.card === card) identity.card = null
    }
  },

  onContactWechatInput(e) {
    this.syncPublishIdentity().editedIndex = this.data.publishIndex
    this.setData({ contactWechat: e.detail.value, contactConsent: false })
  },

  onContactConsentChange(e) {
    if (this.syncPublishIdentity().token) this.setData({ contactConsent: e.detail.value.includes('consent') })
  },

  // 初始化语音识别回调
  initRecord() {
    manager.onRecognize = (res) => {
      // 识别中间结果（可不展示）
    }
    manager.onStop = (res) => {
      this.setData({ recording: false })
      const text = (res.result || '').trim()
      if (!text) {
        wx.showToast({ title: '没听清，再说一次', icon: 'none' })
        return
      }
      this.handleUserText(text)
    }
    manager.onError = (res) => {
      this.setData({ recording: false })
      wx.showToast({ title: '识别失败：' + (res.msg || ''), icon: 'none' })
    }
  },

  // 按住说话
  startRecord() {
    this.setData({ recording: true })
    manager.start({ duration: 30000, lang: 'zh_CN' })
  },
  // 松手结束
  stopRecord() {
    if (this.data.recording) manager.stop()
  },

  // 文本输入兜底
  onInput(e) {
    this.setData({ inputText: e.detail.value })
  },
  sendText() {
    const text = (this.data.inputText || '').trim()
    if (!text) return
    this.setData({ inputText: '' })
    this.handleUserText(text)
  },

  // 往对话里加一条气泡
  pushMsg(role, text, type, data) {
    const messages = this.data.messages.concat([{ role, text, type: type || 'text', data: data || null }])
    this.setData({ messages, scrollToView: 'msg-' + (messages.length - 1) })
  },

  // 处理用户一句话：加气泡 → 调后端 → 按 action 渲染
  handleUserText(text) {
    this.pushMsg('user', text, 'text')
    // 组装传给后端的对话历史（只要 role+content，过滤掉结果卡气泡）
    const history = this.data.messages
      .filter(m => m.type === 'text')
      .map(m => ({ role: m.role, content: m.text }))

    this.setData({ loading: true })
    api.voiceAssistant(history).then(res => {
      this.setData({ loading: false })
      if (!res || res.success !== true) {
        this.pushMsg('assistant', '出了点小问题，再试一次吧～', 'text')
        return
      }
      // 助手回话
      if (res.reply) this.pushMsg('assistant', res.reply, 'text')
      // 按 action 渲染结果
      this.renderAction(res)
    }).catch(() => {
      this.setData({ loading: false })
      this.pushMsg('assistant', '网络好像不太好，再试一次吧～', 'text')
    })
  },

  renderAction(res) {
    const action = res.action
    if (action === 'show_companions') {
      const list = (res.data && res.data.list) || []
      if (list.length) this.pushMsg('assistant', '', 'companions', list)
    } else if (action === 'show_guides') {
      const results = (res.data && res.data.results) || []
      if (results.length) this.pushMsg('assistant', '', 'guides', results)
    } else if (action === 'show_route') {
      const card = res.data
      if (card) this.pushMsg('assistant', '', 'route', card)
    } else if (action === 'show_classic') {
      const list = ((res.data && res.data.list) || []).map(r => ({ ...r, coverUrl: r.cover ? api.imageUrl(r.cover) : '' }))
      if (list.length) this.pushMsg('assistant', '', 'classics', list)
    } else if (action === 'confirm_publish') {
      const card = res.data || {}
      this.setData({ publishCard: card, publishIndex: this.data.messages.length, contactWechat: '', contactConsent: false })
      this.pushMsg('assistant', '', 'confirm', card)
      this.prefillPublishWechat()
    }
    // ask / none / retry：仅回话气泡，无额外卡片
  },

  // ── 结果卡交互 ──
  // 点搭子卡 → 跳详情
  onTapCompanion(e) {
    const id = e.currentTarget.dataset.id
    if (id) wx.navigateTo({ url: `/pages/trip-detail/trip-detail?id=${id}` })
  },
  // 路线卡：经典路线看完整攻略
  onOpenClassic(e) {
    const id = e.currentTarget.dataset.id
    if (id) wx.navigateTo({ url: `/pages/classic-detail/classic-detail?id=${id}` })
  },
  // 路线卡：城市按顺序带进发布页（和经典路线页「照这条路线去」一样）
  onUseRoute(e) {
    const card = this.data.messages[e.currentTarget.dataset.i].data
    const app = getApp()
    app.globalData.selectedCities = card.raw_cities.slice()
    app.globalData.routeFromFavorite = { mode: 'smart', keepOrder: true, toast: '已带入路线，可以删减城市后生成攻略' }
    wx.navigateTo({ url: '/pages/index/index' })
  },
  // 路线卡：找同路搭子 → 当成用户说了一句「找X月去Y的搭子」
  onFindForRoute(e) {
    const card = this.data.messages[e.currentTarget.dataset.i].data
    const month = card.month ? `${card.month}月` : ''
    this.handleUserText(`找${month}去${card.cities[0]}的搭子`)
  },

  // 点攻略卡 → 跳景点页
  onTapGuide(e) {
    const name = e.currentTarget.dataset.name
    if (name) wx.navigateTo({ url: `/pages/attraction/attraction?name=${encodeURIComponent(name)}` })
  },

  // 【确认发布】：先生成路线，再 publish
  async onConfirmPublish() {
    const identity = this.syncPublishIdentity()
    const card = this.data.publishCard
    const index = this.data.publishIndex
    const isCurrent = () => !this._publishUnloaded && identity === this.syncPublishIdentity() && this.data.publishIndex === index
    if (!card || this.data.publishing) return
    if (!identity.token) {
      wx.navigateTo({ url: '/pages/login/login' })
      return
    }
    const contactWechat = this.data.contactWechat.trim()
    if (!contactWechat || this.data.contactConsent !== true) {
      wx.showToast({ title: !contactWechat ? '请填写微信号' : '请先勾选同意微信展示授权', icon: 'none' })
      return
    }
    const cities = card.cities || []
    const month = card.travel_month
    const days = card.duration_days || 7
    if (!cities.length || !month) {
      wx.showToast({ title: '信息不全，无法发布', icon: 'none' })
      return
    }
    this.setData({ publishing: true })
    wx.showLoading({ title: '正在发布...' })
    try {
      const r = await api.generateRoute({ mode: 'destination', cities })
      if (!isCurrent() || this.data.contactConsent !== true || this.data.contactWechat.trim() !== contactWechat) return
      const route = (r && r.route) || { cities }
      // 2) 拼出发日期：当年(或明年)该月1号
      const now = new Date()
      let year = now.getFullYear()
      if (month < now.getMonth() + 1) year += 1  // 月份已过则明年
      const travelDate = `${year}-${String(month).padStart(2, '0')}-01`
      // 3) 发布
      const pr = await api.publishCompanion({
        contact_wechat: contactWechat,
        contact_consent: true,
        route_json: route,
        travel_date: travelDate,
        duration_days: days,
        seeking: { description: card.seeking || '不限', gender: '不限', people_min: 1, people_max: 4 }
      })
      if (!isCurrent()) return
      if (pr && pr.success) {
        this.setData({ publishCard: null, publishIndex: -1, contactWechat: '', contactConsent: false })
        this.pushMsg('assistant', '发布成功啦！其他人就能搜到你的行程了～', 'text')
      } else {
        this.pushMsg('assistant', '发布失败：' + api.errorMessage(pr, '请稍后重试'), 'text')
      }
    } catch (_) {
      if (isCurrent()) this.pushMsg('assistant', '发布失败，请稍后重试～', 'text')
    } finally {
      wx.hideLoading()
      if (!this._publishUnloaded) this.setData({ publishing: false })
    }
  },

  // 取消发布
  onCancelPublish() {
    if (this.data.publishing) return
    this.setData({ publishCard: null, publishIndex: -1, contactWechat: '', contactConsent: false })
    this.pushMsg('assistant', '好的，已取消发布。还需要我帮你做点什么吗？', 'text')
  }
})
