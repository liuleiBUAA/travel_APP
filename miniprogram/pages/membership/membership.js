const api = require('../../utils/api')

Page({
  data: { loading: false, membership: null, tiers: [], tierName: '', error: '', isLoggedIn: false },
  onShow() {
    const token = this.syncMembershipIdentity()
    this.setData({ membership: null, tiers: [], tierName: '', error: '' })
    if (token) this.loadMembership()
  },
  onUnload() {
    this._membershipUnloaded = true
    this._membershipGeneration = (this._membershipGeneration || 0) + 1
  },
  syncMembershipIdentity() {
    const token = wx.getStorageSync('token') || ''
    if (this._membershipToken !== token) {
      this._membershipToken = token
      this._membershipGeneration = (this._membershipGeneration || 0) + 1
      this.setData({ isLoggedIn: !!token, membership: null, tiers: [], tierName: '', error: '', loading: false })
    }
    return token
  },
  isCurrentMembershipRequest(request) {
    if (this._membershipUnloaded) return false
    this.syncMembershipIdentity()
    return request.token === this._membershipToken && request.generation === this._membershipGeneration
  },
  async loadMembership() {
    if (!this.syncMembershipIdentity() || this._membershipUnloaded || this.data.loading) return
    const request = { token: this._membershipToken, generation: (this._membershipGeneration || 0) + 1 }
    this._membershipGeneration = request.generation
    this.setData({ loading: true, error: '' })
    try {
      const res = await api.getMembership()
      if (!this.isCurrentMembershipRequest(request)) return
      if (!res || !res.success) throw res || new Error('获取会员信息失败')
      const tiers = ['free', 'basic', 'vip'].filter(key => res.tiers && res.tiers[key]).map(key => ({ key, ...res.tiers[key] }))
      const current = res.tiers && res.tiers[res.tier]
      this.setData({ membership: res, tiers, tierName: (current && current.name) || res.tier })
    } catch (err) {
      if (this.isCurrentMembershipRequest(request)) this.setData({ error: api.errorMessage(err, '获取会员信息失败，请稍后重试') })
    } finally {
      if (this.isCurrentMembershipRequest(request)) this.setData({ loading: false })
    }
  },
  goLogin() { wx.navigateTo({ url: '/pages/login/login' }) }
})
