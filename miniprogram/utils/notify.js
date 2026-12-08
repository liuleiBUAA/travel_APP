// 微信一次性订阅消息：每「允许」一次，后端记一条额度；有人查看你微信 / 收藏你路线时推送
const api = require('./api')

let cached = null

async function config() {
  if (cached) return cached
  try {
    const res = await api.getNotifyConfig()
    cached = (res && res.enabled) ? res : { enabled: false }
  } catch (e) {
    return { enabled: false }
  }
  return cached
}

// 必须在用户点击（或 showModal 的确认回调）里调用，微信才允许弹授权框
function requestAndRecord(tmplId) {
  wx.requestSubscribeMessage({
    tmplIds: [tmplId],
    success: async (r) => {
      if (r[tmplId] !== 'accept') return
      try {
        await api.notifySubscribe()
        wx.showToast({ title: '好的，有人感兴趣时通知你', icon: 'none' })
      } catch (e) {}
    }
  })
}

// 发帖后问一次
async function askAfterPublish() {
  const c = await config()
  if (!c.enabled) return
  wx.showModal({
    title: '开启通知？',
    content: '有人查看你的微信或收藏你的路线时，用微信通知你',
    confirmText: '开启', cancelText: '不用了',
    success: (r) => { if (r.confirm) requestAndRecord(c.template_id) }
  })
}

// 按钮直接点（我发布的行程页）
async function subscribeByTap() {
  const c = await config()
  if (!c.enabled) return wx.showToast({ title: '通知功能暂未开启', icon: 'none' })
  requestAndRecord(c.template_id)
}

module.exports = { config, askAfterPublish, subscribeByTap }
