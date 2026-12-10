const api = require('../../utils/api')
const app = getApp()

Page({
  data: {
    nickname: '',
    recent: []
  },

  onShow() {
    const u = app.globalData.userInfo
    this.setData({ nickname: (u && (u.nickname || u.nickName)) || '' })
    this.loadRecent()
  },

  // 最新找搭子动态（横滑卡片）
  async loadRecent() {
    try {
      const res = await api.listCompanions(6)
      if (res.success && Array.isArray(res.data)) {
        const recent = res.data.map(c => {
          const cities = (c.route && Array.isArray(c.route.cities)) ? c.route.cities : []
          // 出发日期取「月-日」短格式（travel_date 形如 2026-08-15）
          let dateShort = ''
          if (c.travel_date && c.travel_date.length >= 10) {
            dateShort = c.travel_date.slice(5)  // "08-15"
          }
          // 展示找搭子需求人数，不计算入队/剩余席位。
          let needText = ''
          const seeking = c.seeking || {}
          const wantMax = seeking.people_max
          if (typeof wantMax === 'number' && wantMax > 0) {
            needText = '寻找 ' + (seeking.people_min || 1) + '-' + wantMax + ' 人同行'
          }
          return {
            ...c,
            citiesText: cities.slice(0, 3).join(' → ') + (cities.length > 3 ? '…' : ''),
            dateShort,
            needText
          }
        })
        this.setData({ recent })
      }
    } catch (err) {
      console.error('加载最新发布失败', err)
    }
  },

  goDetail(e) {
    const id = e.currentTarget.dataset.id
    if (id) {
      wx.navigateTo({ url: `/pages/trip-detail/trip-detail?id=${id}` })
    }
  },

  // 做攻略（非 tab 页，navigateTo）
  goGuide() {
    wx.navigateTo({ url: '/pages/guide/guide' })
  },

  // 语音助手
  goVoice() {
    wx.navigateTo({ url: '/pages/voice-assistant/voice-assistant' })
  },

  // 找搭子（tab 页，switchTab 到找搭子选择页）
  goPublish() {
    wx.switchTab({ url: '/pages/companion/companion' })
  },

  // 浏览搭子（非 tab 页，navigateTo）
  goMatch() {
    wx.navigateTo({ url: '/pages/match/match' })
  },

  // 我的（tab 页，switchTab）
  goClassic() {
    wx.navigateTo({ url: '/pages/classic/classic' })
  },

  goHot() {
    wx.navigateTo({ url: '/pages/hot/hot' })
  },

  goLedger() {
    wx.navigateTo({ url: '/pages/ledger-list/ledger-list' })
  },

  goProfile() {
    wx.switchTab({ url: '/pages/profile/profile' })
  },

  // 右上角「…」可转发给好友、分享到朋友圈
  onShareAppMessage() {
    return { title: '出境游找搭子 · 经典路线和攻略都写好了', path: '/pages/home/home' }
  },

  onShareTimeline() {
    return { title: '出境游找搭子 · 经典路线和攻略都写好了' }
  }
})
