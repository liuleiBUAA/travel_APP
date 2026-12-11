// 按住说话（首页 / 搭子滑动页共用）：按下录音并实时出字，松开得到文字，上滑取消。
// 用法：在 Page 里 const talk = require('../../utils/press-to-talk')；onLoad 里 talk.bind(this, text => {...})；
//      wxml 按钮绑 bindtouchstart="talkStart" bindtouchmove="talkMove" bindtouchend="talkEnd" bindtouchcancel="talkEnd"；
//      页面 data 会多出 talking / talkCancel / talkText 三个字段，用来画浮层。
const plugin = requirePlugin('WechatSI')

function ensureMic() {
  return new Promise(resolve => {
    wx.getSetting({
      success: st => {
        if (st.authSetting['scope.record']) return resolve(true)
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
  page.setData({ talking: false, talkCancel: false, talkText: '' })
  m.onStart = () => { started = true; if (pendingStop) { pendingStop = false; m.stop() } }
  m.onRecognize = res => page.setData({ talkText: res.result || '' })
  m.onStop = res => {
    started = false
    const cancelled = page.data.talkCancel
    page.setData({ talking: false, talkCancel: false, talkText: '' })
    if (cancelled) return
    const text = (res.result || '').trim()
    if (!text) return wx.showToast({ title: Date.now() - pressAt < 800 ? '说话时间太短' : '没听清，再说一次', icon: 'none' })
    onText(text)
  }
  m.onError = res => {
    const cancelled = page.data.talkCancel
    started = false; pendingStop = false
    page.setData({ talking: false, talkCancel: false, talkText: '' })
    if (!cancelled) wx.showToast({ title: `识别失败(${res.retcode})：${res.msg || ''}`, icon: 'none', duration: 3000 })
  }
  page.talkStart = async e => {
    if (page.data.talking) return
    touching = true; pressAt = Date.now()
    startY = e.touches && e.touches[0] ? e.touches[0].clientY : 0
    if (!(await ensureMic()) || !touching) return
    started = false; pendingStop = false
    page.setData({ talking: true, talkCancel: false, talkText: '' })
    wx.vibrateShort({ type: 'light' })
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

module.exports = { bind }
