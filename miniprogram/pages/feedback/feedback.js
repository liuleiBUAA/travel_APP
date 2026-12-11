// 意见箱 / 留言板：想加哪些地方、想要什么功能；大家可以 +1，+1 多的我们先做
const api = require('../../utils/api')

const TABS = [{ kind: 'place', text: '想加的地方' }, { kind: 'feature', text: '功能建议' }, { kind: 'other', text: '其他' }]

Page({
  data: { TABS, tab: 'place', list: [], loading: true, place: '', content: '', sending: false },

  onLoad(options) {
    // 选城市时搜不到，从那里点过来会带上地名
    if (options.place) this.setData({ place: decodeURIComponent(options.place), tab: 'place' })
    this.load()
  },

  async load() {
    this.setData({ loading: true })
    try {
      const r = await api.listFeedback(this.data.tab)
      this.setData({ list: (r && r.data) || [], loading: false })
    } catch (_) {
      this.setData({ loading: false })
    }
  },

  switchTab(e) {
    this.setData({ tab: e.currentTarget.dataset.k })
    this.load()
  },
  onPlace(e) { this.setData({ place: e.detail.value }) },
  onContent(e) { this.setData({ content: e.detail.value }) },

  needLogin() {
    if (wx.getStorageSync('token')) return false
    wx.navigateTo({ url: '/pages/login/login' })
    return true
  },

  async send() {
    if (this.needLogin() || this.data.sending) return
    const { tab, place, content } = this.data
    if (tab === 'place' && !place.trim()) return wx.showToast({ title: '写上想加的地方', icon: 'none' })
    if (tab !== 'place' && !content.trim()) return wx.showToast({ title: '写点内容吧', icon: 'none' })
    this.setData({ sending: true })
    try {
      const r = await api.createFeedback({ kind: tab, place: place.trim(), content: content.trim() })
      if (r && r.success) {
        wx.showToast({ title: r.message, icon: 'none', duration: 2500 })
        this.setData({ place: '', content: '' })
        this.load()
      } else {
        wx.showToast({ title: api.errorMessage(r, '提交失败'), icon: 'none' })
      }
    } catch (_) {
      wx.showToast({ title: '网络不太好，再试一次', icon: 'none' })
    } finally {
      this.setData({ sending: false })
    }
  },

  async vote(e) {
    if (this.needLogin()) return
    const id = e.currentTarget.dataset.id
    const r = await api.voteFeedback(id)
    if (r && r.success) {
      this.setData({ list: this.data.list.map(x => x.id === id ? { ...x, votes: r.votes, voted: r.voted } : x) })
    }
  }
})
