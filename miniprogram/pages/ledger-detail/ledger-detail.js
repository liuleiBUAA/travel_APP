const api = require('../../utils/api')
const { fmt } = require('../../utils/money')

// 两种进入方式：?id=账本ID（自己的列表点进来）/ ?code=邀请码（别人分享的卡片点进来，自动加入）
Page({
  data: {
    id: null,
    code: '',
    needLogin: false,
    loading: true,
    error: '',           // 加载失败时显示原因 + 重试，不留白屏
    ledger: null,
    tab: 'settle',
    currencies: [],
    curPickerShow: false
  },

  onLoad(options) {
    this.setData({ id: options.id ? Number(options.id) : null, code: options.code || '' })
  },

  onShow() {
    // 没带账本 ID 也没带邀请码（比如直接打开这个页面）：回账本列表，别一直转圈
    if (!this.data.id && !this.data.code) {
      return wx.redirectTo({ url: '/pages/ledger-list/ledger-list' })
    }
    if (!wx.getStorageSync('token')) {
      this.setData({ needLogin: true, loading: false })
      // 别人分享的账本点进来还没登录：直接弹框提醒，登录完回到这页会自动加入
      if (this.data.code && !this._asked) {
        this._asked = true
        api.promptLogin('登录后就能加入这个 AA 账本，一起记账')
      }
      return
    }
    this.setData({ needLogin: false })
    this.enter()
  },

  async enter() {
    if (!this.data.id && this.data.code) {
      try {
        const res = await api.joinLedger(this.data.code)
        if (this.isAuthError(res)) return this.askLogin()
        if (!res || !res.success) {
          return this.setData({ loading: false, error: api.errorMessage(res, '加入账本失败') })
        }
        this.setData({ id: res.ledger_id })
        wx.showToast({ title: '已加入账本', icon: 'success' })
      } catch (e) {
        return this.setData({ loading: false, error: '网络不太好，加入账本失败' })
      }
    }
    this.load()
  },

  async loadCurrencies() {
    if (this.data.currencies.length) return
    try {
      const res = await api.getCurrencies()
      const list = (res && res.data) || []
      this.setData({ currencies: list })
    } catch (e) {}
  },

  // 结算币种随时可换：选了什么就按当前汇率换算成什么，记在本机（每个账本各记各的）
  openCurPicker() { this.setData({ curPickerShow: true }) },
  closeCurPicker() { this.setData({ curPickerShow: false }) },
  onCurrency(e) {
    wx.setStorageSync(`ledger_view_cur_${this.data.id}`, e.detail.code)
    this.setData({ curPickerShow: false })
    this.load()
  },

  async load() {
    if (!this.data.id) return
    this.loadCurrencies()
    try {
      const res = await api.getLedger(this.data.id, wx.getStorageSync(`ledger_view_cur_${this.data.id}`) || '')
      if (res && res.success) {
        const ledger = res.data
        const disp = ledger.display_currency
        ledger.totalText = fmt(ledger.total, disp)
        ledger.expenses = ledger.expenses.map(x => ({
          ...x, participantsText: x.participant_names.join('、'),
          amountText: fmt(x.amount, x.currency), dispText: fmt(x.display_amount, disp)
        }))
        ledger.settlement = ledger.settlement.map(t => ({ ...t, amountText: fmt(t.amount, disp) }))
        ledger.members = ledger.members.map(m => ({ ...m, balanceText: fmt(Math.abs(m.balance), disp) }))
        if (ledger.display_rate) ledger.display_rate = Number(ledger.display_rate.toPrecision(5))
        if (ledger.fx_failed) wx.showToast({ title: '汇率暂时获取不到，先按记账币种显示', icon: 'none' })
        this.setData({ ledger, loading: false, error: '' })
        wx.setNavigationBarTitle({ title: ledger.name })
      } else if (this.isAuthError(res)) {
        this.askLogin()
      } else {
        this.setData({ loading: false, error: api.errorMessage(res, '账本加载失败') })
      }
    } catch (e) {
      this.setData({ loading: false, error: '网络不太好，账本加载失败' })
    }
  },

  // 登录失效（自动重新登录也没成功）：按没登录处理，显示「去登录」，登录回来 onShow 会接着加入/加载
  isAuthError(res) {
    return !!(res && res.detail && /Token|未登录|用户不存在/.test(String(res.detail)))
  },

  askLogin() {
    wx.removeStorageSync('token')
    getApp().globalData.userInfo = null
    this.setData({ needLogin: true, loading: false, error: '' })
  },

  retry() {
    this.setData({ loading: true, error: '' })
    this.enter()
  },

  goList() { wx.redirectTo({ url: '/pages/ledger-list/ledger-list' }) },

  goLogin() { wx.navigateTo({ url: '/pages/login/login' }) },
  switchTab(e) { this.setData({ tab: e.currentTarget.dataset.tab }) },

  addExpense() {
    wx.navigateTo({ url: `/pages/expense-add/expense-add?id=${this.data.id}` })
  },

  delExpense(e) {
    const eid = e.currentTarget.dataset.id
    wx.showModal({
      title: '删除这笔账？', content: '删除后结算会重新计算', confirmText: '删除', confirmColor: '#ef4444',
      success: async (r) => {
        if (!r.confirm) return
        try {
          const res = await api.deleteExpense(this.data.id, eid)
          if (res && res.success) this.load()
          else wx.showToast({ title: api.errorMessage(res, '删除失败'), icon: 'none' })
        } catch (err) {
          wx.showToast({ title: '网络错误', icon: 'none' })
        }
      }
    })
  },

  onShareAppMessage() {
    const lg = this.data.ledger || {}
    return {
      title: `邀请你加入 AA 账本「${lg.name || ''}」`,
      path: `/pages/ledger-detail/ledger-detail?code=${lg.invite_code || ''}`
    }
  }
})
