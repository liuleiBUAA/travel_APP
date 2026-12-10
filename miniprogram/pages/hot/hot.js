const api = require('../../utils/api')

// 热门路线：未出发的帖子按点赞、浏览排序
Page({
  data: { loading: true, list: [] },

  onShow() { this.load() },

  async load() {
    try {
      const res = await api.listHotCompanions(30)
      const list = ((res && res.data) || []).map((c, i) => {
        const cities = (c.route && Array.isArray(c.route.cities)) ? c.route.cities : []
        return {
          ...c, rank: i + 1,
          title: c.route && c.route.custom_title ? c.route.custom_title : cities.slice(0, 4).join(' → ') + (cities.length > 4 ? '…' : ''),
          dateShort: (c.travel_date || '').slice(5)
        }
      })
      this.setData({ list, loading: false })
    } catch (e) {
      this.setData({ loading: false })
      wx.showToast({ title: '网络错误', icon: 'none' })
    }
  },

  open(e) {
    wx.navigateTo({ url: `/pages/trip-detail/trip-detail?id=${e.currentTarget.dataset.id}` })
  },

  onShareAppMessage() {
    return { title: '热门出境游搭子帖', path: '/pages/hot/hot' }
  }
})
