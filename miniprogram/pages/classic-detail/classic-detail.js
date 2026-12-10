const api = require('../../utils/api')
const app = getApp()

Page({
  data: { loading: true, r: null, days: [] },

  async onLoad(options) {
    try {
      const res = await api.getClassicRoute(options.id)
      if (!res || !res.success) throw new Error()
      const r = res.data
      const days = (r.route.itinerary || []).map(d => ({
        ...d, imgs: (d.images || []).slice(0, 3).map(i => api.imageUrl(i.url))
      }))
      r.cityNames = r.cities.map(c => c.replace('🔄 ', ''))
      this.setData({ r, days, loading: false })
      wx.setNavigationBarTitle({ title: r.name })
    } catch (e) {
      this.setData({ loading: false })
      wx.showToast({ title: '加载失败', icon: 'none' })
    }
  },

  openPlaybook(e) {
    wx.navigateTo({ url: `/pages/attraction/attraction?name=${encodeURIComponent(e.currentTarget.dataset.name)}` })
  },

  // 照这条路线去：城市按原顺序带进发布页，在那里删减城市 → 生成攻略看看 → 发布
  useRoute() {
    app.globalData.selectedCities = this.data.r.cities.slice()
    app.globalData.routeFromFavorite = { mode: 'smart', keepOrder: true, toast: '已带入经典路线，可以删减城市后生成攻略' }
    wx.navigateTo({ url: '/pages/index/index' })
  },

  onShareAppMessage() {
    const r = this.data.r || {}
    return { title: `经典路线：${r.name || ''} 玩${r.play_days || ''}天`, path: `/pages/classic-detail/classic-detail?id=${r.id}` }
  },

  onShareTimeline() {
    const r = this.data.r || {}
    return { title: `经典路线：${r.name || ''} 玩${r.play_days || ''}天`, query: `id=${r.id}` }
  }
})
