// 举报 / 拉黑的交互流程（行程详情页、个人主页共用）
const api = require('./api')

function needLogin() {
  if (wx.getStorageSync('token')) return false
  wx.showModal({
    title: '需要登录', content: '登录后才能举报或拉黑', confirmText: '去登录',
    success: r => { if (r.confirm) wx.navigateTo({ url: '/pages/login/login' }) }
  })
  return true
}

// targetType: 'companion' | 'user'
function report(targetType, targetId) {
  if (needLogin()) return
  const reasons = ['骚扰', '虚假信息', '广告营销', '违法违规内容', '其他']
  wx.showActionSheet({
    itemList: reasons,
    success: async (r) => {
      try {
        const res = await api.createReport({ target_type: targetType, target_id: Number(targetId), reason: reasons[r.tapIndex] })
        wx.showToast({ title: res && res.success ? '已收到举报，我们会尽快处理' : api.errorMessage(res, '举报失败'), icon: 'none' })
      } catch (e) {
        wx.showToast({ title: '网络错误', icon: 'none' })
      }
    }
  })
}

// 返回 Promise<boolean>：是否已拉黑
function block(userId, nickname) {
  return new Promise(resolve => {
    if (needLogin()) return resolve(false)
    wx.showModal({
      title: `拉黑 ${nickname || 'TA'}？`,
      content: '拉黑后你们互相看不到对方的行程，对方也无法查看你的微信。可在「我的 → 黑名单」解除。',
      confirmText: '拉黑', confirmColor: '#ef4444',
      success: async (r) => {
        if (!r.confirm) return resolve(false)
        try {
          const res = await api.blockUser(userId)
          wx.showToast({ title: res && res.success ? '已拉黑' : api.errorMessage(res, '操作失败'), icon: 'none' })
          resolve(!!(res && res.success))
        } catch (e) {
          wx.showToast({ title: '网络错误', icon: 'none' })
          resolve(false)
        }
      }
    })
  })
}

module.exports = { report, block }
