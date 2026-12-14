const api = require('../../utils/api')
const talk = require('../../utils/press-to-talk')
const app = getApp()

Page({
  data: {
    nickname: '',
    recent: [],
    typed: '',
    examples: ['7月去福冈找搭子', '国庆去冰岛找两个女生', '帮我发布8月去瑞士10天的行程']
  },

  onLoad() {
    talk.bind(this, text => this.voiceSearch(text))
  },

  sayExample(e) { this.voiceSearch(e.currentTarget.dataset.text) },
  onTyped(e) { this.setData({ typed: e.detail.value }) },
  searchTyped() {
    const t = (this.data.typed || '').trim()
    if (t) { this.setData({ typed: '' }); this.voiceSearch(t) }
  },

  // 一句话 → 大模型听出地点/时间 → 代码按地名库找搭子 → 去滑动页看；不是找搭子的话（做攻略/问去哪）进语音助手接着聊
  async voiceSearch(text) {
    wx.showLoading({ title: '正在找…' })
    try {
      const res = await api.voiceAssistant([{ role: 'user', content: text }])
      wx.hideLoading()
      if (!res || res.success !== true) return wx.showToast({ title: '出了点小问题，再试一次', icon: 'none' })
      const history = [{ role: 'user', content: text }, { role: 'assistant', content: res.reply || '' }]
      if (res.action === 'show_companions') {
        app.globalData.swipe = { text, history, res }
        wx.navigateTo({ url: '/pages/buddy-swipe/buddy-swipe' })
      } else {
        app.globalData.voiceInit = { text, res }
        wx.navigateTo({ url: '/pages/voice-assistant/voice-assistant' })
      }
    } catch (_) {
      wx.hideLoading()
      wx.showToast({ title: '网络不太好，再试一次', icon: 'none' })
    }
  },

  onShow() {
    talk.attach(this)
    const u = app.globalData.userInfo
    this.setData({ nickname: (u && (u.nickname || u.nickName)) || '' })
    this.loadRecent()
  },

  // 最新找搭子动态（横滑卡片）
  async loadRecent() {
    try {
      const res = await api.listCompanions(6)
      if (res.success && Array.isArray(res.data)) {
        const recent = res.data.map(c => {
          const cities = (c.route && Array.isArray(c.route.cities)) ? c.route.cities : []
          // 出发日期取「月-日」短格式（travel_date 形如 2026-08-15）
          let dateShort = ''
          if (c.travel_date && c.travel_date.length >= 10) {
            dateShort = c.travel_date.slice(5)  // "08-15"
          }
          // 展示找搭子需求人数，不计算入队/剩余席位。
          let needText = ''
          const seeking = c.seeking || {}
          const wantMax = seeking.people_max
          if (typeof wantMax === 'number' && wantMax > 0) {
            needText = '寻找 ' + (seeking.people_min || 1) + '-' + wantMax + ' 人同行'
          }
          return {
            ...c,
            citiesText: cities.slice(0, 3).join(' → ') + (cities.length > 3 ? '…' : ''),
            dateShort,
            needText
          }
        })
        this.setData({ recent })
      }
    } catch (err) {
      console.error('加载最新发布失败', err)
    }
  },

  goDetail(e) {
    const id = e.currentTarget.dataset.id
    if (id) {
      wx.navigateTo({ url: `/pages/trip-detail/trip-detail?id=${id}` })
    }
  },

  // 做攻略（非 tab 页，navigateTo）
  goGuide() {
    wx.navigateTo({ url: '/pages/guide/guide' })
  },

  // 语音助手
  goVoice() {
    wx.navigateTo({ url: '/pages/voice-assistant/voice-assistant' })
  },

  // 找搭子（tab 页，switchTab 到找搭子选择页）
  // 发布路线 / 搜搭子：各自独立页面，navigateTo 自带从右往左滑入的动画
  goPublish() {
    wx.navigateTo({ url: '/pages/index/index' })
  },

  goFeedback() {
    wx.navigateTo({ url: '/pages/feedback/feedback' })
  },

  goSearch() {
    wx.navigateTo({ url: '/pages/search/search' })
  },

  // 浏览搭子（非 tab 页，navigateTo）
  goMatch() {
    wx.navigateTo({ url: '/pages/match/match' })
  },

  // 我的（tab 页，switchTab）
  goClassic() {
    wx.navigateTo({ url: '/pages/classic/classic' })
  },

  goHot() {
    wx.navigateTo({ url: '/pages/hot/hot' })
  },

  goLedger() {
    wx.navigateTo({ url: '/pages/ledger-list/ledger-list' })
  },

  goProfile() {
    wx.switchTab({ url: '/pages/profile/profile' })
  },

  // 右上角「…」可转发给好友、分享到朋友圈
  onShareAppMessage() {
    return { title: '出境游找搭子 · 经典路线和攻略都写好了', path: '/pages/home/home' }
  },

  onShareTimeline() {
    return { title: '出境游找搭子 · 经典路线和攻略都写好了' }
  }
})
