const api = require('../../utils/api')

Page({
  data: { loading: true, list: [] },

  onShow() { this.load() },

  async load() {
    if (!wx.getStorageSync('token')) return this.setData({ loading: false, list: [] })
    try {
      const res = await api.getFavorites()
      const list = ((res && res.data) || []).map(f => ({
        ...f, cities: (f.route && Array.isArray(f.route.cities)) ? f.route.cities : [],
        title: (f.route && f.route.custom_title) || ''
      }))
      this.setData({ list, loading: false })
    } catch (e) {
      this.setData({ loading: false })
      wx.showToast({ title: '网络错误', icon: 'none' })
    }
  },

  open(e) {
    const f = this.data.list[Number(e.currentTarget.dataset.index)]
    if (!f) return
    wx.navigateTo({ url: `/pages/route-view/route-view?id=${f.companion_id}` })
  },

  async unfav(e) {
    const f = this.data.list[Number(e.currentTarget.dataset.index)]
    if (!f) return
    try {
      const r = await api.toggleFavorite(f.companion_id)
      if (r && r.success) this.load()
    } catch (err) {
      wx.showToast({ title: '网络错误', icon: 'none' })
    }
  }
})
