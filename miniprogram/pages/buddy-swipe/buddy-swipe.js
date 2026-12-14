// 语音找搭子的结果：一张张全屏卡片上下滑；底部按住说话接着改条件（「换成8月」）
const api = require('../../utils/api')
const talk = require('../../utils/press-to-talk')
const app = getApp()

function firstImage(route) {
  for (const d of (route && route.itinerary) || []) {
    const img = (d.images || [])[0]
    if (img && img.url) return api.imageUrl(img.url)
  }
  return ''
}

function toCards(list) {
  return (list || []).map(c => {
    const seeking = c.seeking || {}
    const cities = (c.cities && c.cities.length ? c.cities : (c.route && c.route.cities) || []).map(x => x.replace('🔄 ', ''))
    return {
      ...c,
      citiesText: cities.slice(0, 4).join(' · ') + (cities.length > 4 ? '…' : ''),
      cover: c.cover ? api.imageUrl(c.cover) : firstImage(c.route),
      need: seeking.people_max ? `想找 ${seeking.people_min || 1}-${seeking.people_max} 人` : '',
      want: seeking.description && seeking.description !== '不限' ? seeking.description : '',
      gender: seeking.gender && seeking.gender !== '不限' ? `限${seeking.gender}` : ''
    }
  })
}

Page({
  data: { cards: [], queryText: '', reply: '', current: 0, loading: false },

  onLoad() {
    talk.bind(this, text => this.refine(text))
    const s = app.globalData.swipe || {}
    this.history = s.history || []
    this.show(s.text || '', s.res)
  },

  onShow() {
    talk.attach(this)
  },

  show(text, res) {
    const data = (res && res.data) || {}
    const q = data.query || {}
    const label = [(q.cities || []).join('、'), q.travel_month ? `${q.travel_month}月` : ''].filter(x => x).join(' · ')
    this.setData({ cards: toCards(data.list), queryText: label || text, reply: (res && res.reply) || '', current: 0 })
  },

  // 接着说一句改条件：带上之前的对话，让大模型在原条件上改
  async refine(text) {
    this.history.push({ role: 'user', content: text })
    this.setData({ loading: true })
    try {
      const res = await api.voiceAssistant(this.history)
      this.setData({ loading: false })
      if (!res || res.success !== true) return wx.showToast({ title: '出了点小问题，再试一次', icon: 'none' })
      this.history.push({ role: 'assistant', content: res.reply || '' })
      if (res.action === 'show_companions') this.show(text, res)
      else {
        app.globalData.voiceInit = { text, res }
        wx.navigateTo({ url: '/pages/voice-assistant/voice-assistant' })
      }
    } catch (_) {
      this.setData({ loading: false })
      wx.showToast({ title: '网络不太好，再试一次', icon: 'none' })
    }
  },

  onSwipe(e) { this.setData({ current: e.detail.current }) },

  open(e) {
    wx.navigateTo({ url: `/pages/trip-detail/trip-detail?id=${e.currentTarget.dataset.id}` })
  },

  // 没有合适的：直接用这句话去发帖（语音助手会出确认卡）
  publishThis() {
    const text = `发布${this.data.queryText.replace(' · ', '')}的行程找搭子`
    app.globalData.voiceInit = { text }
    wx.navigateTo({ url: '/pages/voice-assistant/voice-assistant' })
  },

  reSay() { wx.navigateBack() }
})
