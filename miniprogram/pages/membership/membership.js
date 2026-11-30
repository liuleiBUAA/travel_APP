const api = require('../../utils/api')

Page({
  data: { loading: false, membership: null, tiers: [], tierName: '', error: '', isLoggedIn: false },
  onShow() {
    const isLoggedIn = !!wx.getStorageSync('token')
    this.setData({ isLoggedIn, membership: null, tiers: [], error: '' })
    if (isLoggedIn) this.loadMembership()
  },
  async loadMembership() {
    if (!wx.getStorageSync('token') || this.data.loading) return
    this.setData({ loading: true, error: '' })
    try {
      const res = await api.getMembership()
      if (!res || !res.success) throw res || new Error('获取会员信息失败')
      if (!wx.getStorageSync('token')) return
      const tiers = ['free', 'basic', 'vip'].filter(key => res.tiers && res.tiers[key]).map(key => ({ key, ...res.tiers[key] }))
      const current = res.tiers && res.tiers[res.tier]
      this.setData({ membership: res, tiers, tierName: (current && current.name) || res.tier })
    } catch (err) {
      this.setData({ error: api.errorMessage(err, '获取会员信息失败，请稍后重试') })
    } finally {
      this.setData({ loading: false })
    }
  },
  goLogin() { wx.navigateTo({ url: '/pages/login/login' }) }
})
