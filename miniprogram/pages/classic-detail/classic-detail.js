const api = require('../../utils/api')
const app = getApp()

Page({
  data: { loading: true, r: null },

  async onLoad(options) {
    try {
      const res = await api.getClassicRoute(options.id)
      if (!res || !res.success) throw new Error()
      const r = res.data
      r.by_city = (r.by_city || []).map(g => ({ ...g, imgs: g.images.map(i => api.imageUrl(i.url)) }))
      delete r.route              // 逐日行程不展示，不往页面里塞
      r.cityNames = r.cities.map(c => c.replace('🔄 ', ''))
      this.setData({ r, loading: false })
      wx.setNavigationBarTitle({ title: r.name })
    } catch (e) {
      this.setData({ loading: false })
      wx.showToast({ title: '加载失败', icon: 'none' })
    }
  },

  openPlaybook(e) {
    wx.navigateTo({ url: `/pages/attraction/attraction?name=${encodeURIComponent(e.currentTarget.dataset.name)}` })
  },

  // 找同路搭子：带着这条路线玩得最久的城市去搜（附近城市、同国家的帖子也会出来）
  findBuddy() {
    app.globalData.searchCity = this.data.r.main_city
    wx.navigateTo({ url: '/pages/search/search' })
  },

  // 发帖约人：城市和天数带进发布页，填时间和人数就能发
  useRoute() {
    const r = this.data.r
    app.globalData.selectedCities = r.by_city.map(g => g.city)
    app.globalData.routeFromFavorite = { mode: 'custom', title: r.name, days: r.play_days, toast: '城市和天数已带入，填上时间和人数就能发' }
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
