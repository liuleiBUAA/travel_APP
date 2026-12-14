// 按住说话（首页 / 搭子滑动页共用）：按下录音并实时出字，松开得到文字，上滑取消。
// 用法：在 Page 里 const talk = require('../../utils/press-to-talk')；onLoad 里 talk.bind(this, text => {...})；
//      onShow 里调 talk.attach(this)；wxml 按钮绑 bindtouchstart="talkStart" bindtouchmove="talkMove" bindtouchend="talkEnd" bindtouchcancel="talkEnd"；
//      页面 data 会多出 talking / talkReady / talkCancel / talkText 四个字段，用来画浮层。
// 注意：插件的录音识别管理器全局只有一个，几个页面共用。每个页面 onShow 时要把回调重新挂到自己身上，
//      否则从语音助手页返回首页后，首页松手的结果会被送到已经关掉的页面，表现为按了没反应、一直卡着。
const plugin = requirePlugin('WechatSI')

// 麦克风权限只查一次：每次按下都 getSetting 会让录音晚开始，用户开口的头几个字录不进去
function ensureMic() {
  const app = getApp()
  if (app.globalData.micOK) return Promise.resolve(true)
  return new Promise(resolve => {
    wx.getSetting({
      success: st => {
        if (st.authSetting['scope.record']) { app.globalData.micOK = true; return resolve(true) }
        wx.authorize({
          scope: 'scope.record',
          success: () => { wx.showToast({ title: '已开启麦克风，请再按住说话', icon: 'none' }); resolve(false) },
          fail: err => {
            const privacy = /privacy/i.test((err && err.errMsg) || '')
            wx.showModal({
              title: '需要麦克风权限',
              content: privacy ? '小程序隐私指引还没声明麦克风，暂时用不了语音，请先打字' : '语音输入要用麦克风，去设置里打开吧',
              confirmText: '去设置', success: r => { if (r.confirm && !privacy) wx.openSetting() }
            })
            resolve(false)
          }
        })
      },
      fail: () => resolve(false)
    })
  })
}

function bind(page, onText) {
  const m = plugin.getRecordRecognitionManager()
  let started = false, pendingStop = false, touching = false, pressAt = 0, startY = 0
  page.setData({ talking: false, talkReady: false, talkCancel: false, talkText: '' })
  // 页面 onShow 里要调 talk.attach(this)：全局只有一个管理器，回到这个页面时把回调挂回来
  page._talkAttach = () => {
    started = false; pendingStop = false
    if (page.data.talking) page.setData({ talking: false, talkReady: false, talkCancel: false, talkText: '' })
    // 插件真正开始录音才提示「正在听」并震一下，提醒用户这时再开口
    m.onStart = () => {
      started = true
      if (pendingStop) { pendingStop = false; return m.stop() }
      page.setData({ talkReady: true })
      wx.vibrateShort({ type: 'light' })
    }
    m.onRecognize = res => page.setData({ talkText: res.result || '' })
    m.onStop = res => {
      started = false
      const cancelled = page.data.talkCancel
      page.setData({ talking: false, talkReady: false, talkCancel: false, talkText: '' })
      if (cancelled) return
      const text = (res.result || '').trim()
      if (!text) return wx.showToast({ title: Date.now() - pressAt < 800 ? '说话时间太短' : '没听清，再说一次', icon: 'none' })
      onText(text)
    }
    m.onError = res => {
      const cancelled = page.data.talkCancel
      started = false; pendingStop = false
      page.setData({ talking: false, talkReady: false, talkCancel: false, talkText: '' })
      if (!cancelled) wx.showToast({ title: talkError(res), icon: 'none', duration: 2500 })
    }
  }
  page._talkAttach()
  page.talkStart = async e => {
    if (page.data.talking) return
    touching = true; pressAt = Date.now()
    startY = e.touches && e.touches[0] ? e.touches[0].clientY : 0
    if (!(await ensureMic()) || !touching) return
    started = false; pendingStop = false
    page.setData({ talking: true, talkReady: false, talkCancel: false, talkText: '' })
    m.start({ duration: 60000, lang: 'zh_CN' })
  }
  page.talkMove = e => {
    if (!page.data.talking || !e.touches || !e.touches[0]) return
    const c = startY - e.touches[0].clientY > 80
    if (c !== page.data.talkCancel) page.setData({ talkCancel: c })
  }
  page.talkEnd = () => {
    touching = false
    if (!page.data.talking) return
    if (started) m.stop(); else pendingStop = true
  }
}

// 插件错误码翻成人话（-30003 没录到声音、-30011 上一句还在识别、-30004/-30005 网络问题）
function talkError(res) {
  const c = res && res.retcode
  if (c === -30003) return '没听到声音，按住后等震一下再说'
  if (c === -30011) return '上一句还在识别，稍等再说'
  if (c === -30004 || c === -30005 || c === -30006) return '网络不好，识别失败，也可以打字'
  return `识别失败(${c})，再试一次或打字`
}

function attach(page) {
  if (page._talkAttach) page._talkAttach()
}

module.exports = { bind, attach, ensureMic, talkError }
