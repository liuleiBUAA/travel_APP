const api = require('../../utils/api')
const safety = require('../../utils/safety')
const app = getApp()

Page({
  data: {
    loading: true,
    profile: null,
    notFound: false,
    isMe: false
  },

  onLoad(options) {
    const id = options.id || options.user_id
    if (!id) {
      wx.showToast({ title: '缺少用户ID', icon: 'none' })
      // 直接打开这个页面时没有上一页，navigateBack 会失败留白屏，改回首页
      setTimeout(() => (getCurrentPages().length > 1 ? wx.navigateBack() : wx.reLaunch({ url: '/pages/home/home' })), 1500)
      return
    }
    this.loadProfile(id)
  },

  async loadProfile(userId) {
    this.setData({ loading: true })
    try {
      const res = await api.getUserProfile(userId)
      if (res.success && res.data) {
        const me = app.globalData.userInfo
        this.setData({ loading: false, profile: res.data, isMe: !!(me && String(me.user_id) === String(res.data.user_id)) })
      } else {
        this.setData({ loading: false, notFound: true })
      }
    } catch (e) {
      console.error('加载用户主页失败', e)
      this.setData({ loading: false, notFound: true })
    }
  },

  onReport() { safety.report('user', this.data.profile.user_id) },

  async onBlock() {
    const p = this.data.profile
    if (await safety.block(p.user_id, p.nickname)) this.setData({ 'profile.blocked_by_me': true })
  },

  async onUnblock() {
    try {
      const res = await api.unblockUser(this.data.profile.user_id)
      if (res && res.success) {
        this.setData({ 'profile.blocked_by_me': false })
        wx.showToast({ title: '已解除拉黑', icon: 'none' })
      }
    } catch (e) {
      wx.showToast({ title: '网络错误', icon: 'none' })
    }
  }
})
