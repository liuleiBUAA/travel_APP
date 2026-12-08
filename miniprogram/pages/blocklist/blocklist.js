const api = require('../../utils/api')

Page({
  data: { loading: true, list: [] },

  onShow() { this.load() },

  async load() {
    try {
      const res = await api.getBlocks()
      this.setData({ list: (res && res.data) || [], loading: false })
    } catch (e) {
      this.setData({ loading: false })
    }
  },

  async unblock(e) {
    const uid = e.currentTarget.dataset.uid
    try {
      const res = await api.unblockUser(uid)
      if (res && res.success) this.load()
    } catch (err) {
      wx.showToast({ title: '网络错误', icon: 'none' })
    }
  }
})
