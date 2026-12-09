const api = require('../../utils/api')
const app = getApp()

// 收藏路线详情：原帖删了也能看（后端返回快照）。两种帖子：工具生成的每日行程 / 自己写的标题+正文+配图
Page({
  data: { loading: true, fav: null, route: null, isCustom: false, images: [] },

  async onLoad(options) {
    try {
      const res = await api.getFavoriteDetail(options.id)
      if (!res || !res.success) {
        this.setData({ loading: false })
        return wx.showToast({ title: api.errorMessage(res, '加载失败'), icon: 'none' })
      }
      const fav = res.data
      const route = fav.route || {}
      const isCustom = route.route_type === 'custom'
      this.setData({
        loading: false, fav, route, isCustom,
        cities: Array.isArray(route.cities) ? route.cities : [],
        images: isCustom && Array.isArray(route.custom_images) ? route.custom_images.map(u => api.imageUrl(u)) : []
      })
      if (route.custom_title) wx.setNavigationBarTitle({ title: route.custom_title })
    } catch (e) {
      this.setData({ loading: false })
      wx.showToast({ title: '网络错误', icon: 'none' })
    }
  },

  previewImage(e) {
    wx.previewImage({ urls: this.data.images, current: this.data.images[Number(e.currentTarget.dataset.index)] })
  },

  openPlaybook(e) {
    wx.navigateTo({ url: `/pages/attraction/attraction?name=${encodeURIComponent(e.currentTarget.dataset.name)}` })
  },

  goOriginal() {
    wx.navigateTo({ url: `/pages/trip-detail/trip-detail?id=${this.data.fav.companion_id}` })
  },

  // 照这条路线去：把城市（自写帖再带上标题和正文）带进发布页，改日期就能发自己的帖。不带别人的配图。
  useRoute() {
    const { route, isCustom, cities } = this.data
    app.globalData.selectedCities = cities.slice()
    app.globalData.routeFromFavorite = isCustom
      ? { mode: 'custom', title: route.custom_title || '', text: route.custom_text || '' }
      : { mode: 'smart' }
    wx.navigateTo({ url: '/pages/index/index' })
  }
})
