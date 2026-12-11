// 语音对话式助手：录音 → 微信同声传译转文字 → 后端意图路由 → 渲染对话+结果卡
const api = require('../../utils/api.js')

// 微信同声传译插件
const plugin = requirePlugin('WechatSI')
const manager = plugin.getRecordRecognitionManager()

Page({
  data: {
    messages: [],        // 对话气泡：{role:'user'|'assistant', text, type, data}
    recording: false,    // 是否正在录音
    cancelling: false,   // 上滑到「松开取消」
    liveText: '',        // 边说边出的识别文字
    loading: false,      // 是否在等后端
    publishCard: null,
    pub: { date: '', days: '', male: '', female: '', pmin: '', pmax: '', gender: 0 },  // 确认卡上要填的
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
    // 首页/滑动页说的话不是找搭子（做攻略、问去哪、发帖）时带过来接着处理
    const init = getApp().globalData.voiceInit
    getApp().globalData.voiceInit = null
    if (init && init.res) {
      this.pushMsg('user', init.text, 'text')
      if (init.res.reply) this.pushMsg('assistant', init.res.reply, 'text')
      this.renderAction(init.res)
    } else if (init && init.text) {
      this.handleUserText(init.text)
    }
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

  // ── 按住说话（仿微信）：按下开始录音、实时出字，松开发送，上滑取消 ──
  // 坑：1) 第一次用要先拿麦克风权限，权限弹窗一出来手指就算松开了，所以这次只拿权限不录音；
  //     2) 松手太快时插件还没开始（onStart 没回来）就 stop 会报错，要等 onStart 后再 stop；
  //     3) 手指滑出按钮/来电会触发 touchcancel，当成松手处理。
  initRecord() {
    manager.onStart = () => {
      this._started = true
      if (this._pendingStop) { this._pendingStop = false; manager.stop() }
    }
    manager.onRecognize = (res) => {
      this.setData({ liveText: res.result || '' })
    }
    manager.onStop = (res) => {
      this._started = false
      const cancelled = this.data.cancelling
      this.setData({ recording: false, cancelling: false, liveText: '' })
      if (cancelled) return
      const text = (res.result || '').trim()
      if (!text) {
        wx.showToast({ title: Date.now() - this._pressAt < 800 ? '说话时间太短' : '没听清，再说一次', icon: 'none' })
        return
      }
      this.handleUserText(text)
    }
    manager.onError = (res) => {
      const cancelled = this.data.cancelling
      this._started = false
      this._pendingStop = false
      this.setData({ recording: false, cancelling: false, liveText: '' })
      if (cancelled) return
      // 带上错误码，方便定位（如 -30003 没说话、-30011 上一次还没结束）
      wx.showToast({ title: `识别失败(${res.retcode})：${res.msg || ''}`, icon: 'none', duration: 3000 })
    }
  },

  // 确认麦克风权限：已授权返回 true；第一次用会弹授权框，这次不录音，让用户再按一次
  ensureMicPermission() {
    return new Promise(resolve => {
      wx.getSetting({
        success: (st) => {
          if (st.authSetting['scope.record']) return resolve(true)
          wx.authorize({
            scope: 'scope.record',
            success: () => { wx.showToast({ title: '已开启麦克风，请再按住说话', icon: 'none' }); resolve(false) },
            fail: (err) => {
              // 隐私指引里没声明「麦克风」时会直接失败（errMsg 带 privacy），要去公众平台补声明
              const privacy = /privacy/i.test((err && err.errMsg) || '')
              wx.showModal({
                title: '需要麦克风权限',
                content: privacy ? '小程序隐私指引还没声明麦克风，暂时用不了语音，请先打字' : '语音输入要用麦克风，去设置里打开吧',
                confirmText: '去设置', success: (r) => { if (r.confirm) wx.openSetting() }
              })
              resolve(false)
            }
          })
        },
        fail: () => resolve(false)
      })
    })
  },

  async startRecord(e) {
    if (this.data.recording || this.data.loading) return
    this._touching = true
    this._pressAt = Date.now()
    this._startY = e.touches && e.touches[0] ? e.touches[0].clientY : 0
    const ok = await this.ensureMicPermission()
    if (!ok || !this._touching) return            // 刚拿完权限，或者手指已经松开
    this._started = false
    this._pendingStop = false
    this.setData({ recording: true, cancelling: false, liveText: '' })
    wx.vibrateShort({ type: 'light' })
    manager.start({ duration: 60000, lang: 'zh_CN' })
  },

  // 手指上滑超过 80px 进入「松开取消」
  moveRecord(e) {
    if (!this.data.recording || !e.touches || !e.touches[0]) return
    const cancelling = this._startY - e.touches[0].clientY > 80
    if (cancelling !== this.data.cancelling) this.setData({ cancelling })
  },

  stopRecord() {
    this._touching = false
    if (!this.data.recording) return
    if (this._started) manager.stop()
    else this._pendingStop = true                  // 插件还没开始，等 onStart 再停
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
      // 出发日期：说了具体哪天就用那天，只说月份就先放当月 1 号，卡片上可以改
      const now = new Date()
      const month = card.travel_month || (now.getMonth() + 1)
      const year = month < now.getMonth() + 1 ? now.getFullYear() + 1 : now.getFullYear()
      const mmdd = card.travel_date || `${String(month).padStart(2, '0')}-01`
      this.setData({
        publishCard: card, publishIndex: this.data.messages.length, contactWechat: '', contactConsent: false,
        // 语音里听到的组成/人数/性别直接填进卡片，用户只需核对
        pub: {
          date: `${year}-${mmdd}`, days: card.duration_days ? String(card.duration_days) : '',
          male: card.male_count == null ? '' : String(card.male_count), female: card.female_count == null ? '' : String(card.female_count),
          pmin: card.people_min == null ? '' : String(card.people_min), pmax: card.people_max == null ? '' : String(card.people_max),
          gender: Math.max(0, ['不限', '男', '女', '情侣'].indexOf(card.gender || '不限'))
        }
      })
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
    const p = this.data.pub || {}
    const male = parseInt(p.male || '0'), female = parseInt(p.female || '0')
    const pmin = parseInt(p.pmin), pmax = parseInt(p.pmax)
    if (!cities.length || !p.date) {
      wx.showToast({ title: '信息不全，无法发布', icon: 'none' })
      return
    }
    if (!(male + female >= 1)) return wx.showToast({ title: '请填写你们几男几女', icon: 'none' })
    if (!(pmin >= 1 && pmax >= pmin)) return wx.showToast({ title: '请填写想找几个人（如 1 - 2）', icon: 'none' })
    const days = parseInt(p.days) || card.duration_days || null
    this.setData({ publishing: true })
    wx.showLoading({ title: '正在发布...' })
    try {
      const r = await api.generateRoute({ mode: 'destination', cities })
      if (!isCurrent() || this.data.contactConsent !== true || this.data.contactWechat.trim() !== contactWechat) return
      const route = (r && r.route) || { cities }
      const travelDate = p.date
      // 发布
      const pr = await api.publishCompanion({
        contact_wechat: contactWechat,
        contact_consent: true,
        route_json: route,
        travel_date: travelDate,
        duration_days: days,
        user_male_count: male, user_female_count: female,
        seeking: { description: card.seeking || '不限', gender: ['不限', '男', '女', '情侣'][p.gender || 0], people_min: pmin, people_max: pmax }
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

  // 确认卡上的日期 / 天数 / 人数 / 性别
  onPubDate(e) { this.setData({ 'pub.date': e.detail.value }) },
  onPubInput(e) { this.setData({ [`pub.${e.currentTarget.dataset.k}`]: e.detail.value }) },
  onPubGender(e) { this.setData({ 'pub.gender': Number(e.currentTarget.dataset.i) }) },

  // 取消发布
  onCancelPublish() {
    if (this.data.publishing) return
    this.setData({ publishCard: null, publishIndex: -1, contactWechat: '', contactConsent: false })
    this.pushMsg('assistant', '好的，已取消发布。还需要我帮你做点什么吗？', 'text')
  }
})
