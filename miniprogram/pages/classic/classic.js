const api = require('../../utils/api')

// 经典路线：现成的常规路线，照着走或在发布页删减城市
Page({
  data: { loading: true, groups: [], active: 0 },

  async onLoad() {
    try {
      const res = await api.getClassicRoutes()
      const order = ['欧洲', '北美', '大洋洲', '东南亚', '中东·非洲']
      const by = {}
      ;((res && res.data) || []).forEach(r => {
        (by[r.area] = by[r.area] || []).push({ ...r, coverUrl: r.cover ? api.imageUrl(r.cover) : '', cityText: r.cities.map(c => c.replace('🔄 ', '')).join(' → ') })
      })
      const groups = order.filter(a => by[a]).map(a => ({ area: a, list: by[a] }))
      this.setData({ groups, loading: false })
    } catch (e) {
      this.setData({ loading: false })
      wx.showToast({ title: '网络错误', icon: 'none' })
    }
  },

  // 顶部按地区切换，一次只看一个地区，不用往下滑很久
  switchArea(e) {
    this.setData({ active: Number(e.currentTarget.dataset.i) })
    wx.pageScrollTo({ scrollTop: 0, duration: 0 })
  },

  open(e) {
    wx.navigateTo({ url: `/pages/classic-detail/classic-detail?id=${e.currentTarget.dataset.id}` })
  },

  onShareAppMessage() {
    return { title: '出境游经典路线：每天怎么玩都写好了', path: '/pages/classic/classic' }
  },

  onShareTimeline() {
    return { title: '出境游经典路线：每天怎么玩都写好了' }
  }
})
