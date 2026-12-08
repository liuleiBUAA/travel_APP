const api = require('../../utils/api')
const { fmt } = require('../../utils/money')

// 两种进入方式：?id=账本ID（自己的列表点进来）/ ?code=邀请码（别人分享的卡片点进来，自动加入）
Page({
  data: {
    id: null,
    code: '',
    needLogin: false,
    loading: true,
    ledger: null,
    tab: 'settle',
    currencies: [],
    currencyLabels: [],
    curIndex: 0
  },

  onLoad(options) {
    this.setData({ id: options.id ? Number(options.id) : null, code: options.code || '' })
  },

  onShow() {
    if (!wx.getStorageSync('token')) {
      this.setData({ needLogin: true, loading: false })
      return
    }
    this.setData({ needLogin: false })
    this.enter()
  },

  async enter() {
    if (!this.data.id && this.data.code) {
      try {
        const res = await api.joinLedger(this.data.code)
        if (!res || !res.success) {
          this.setData({ loading: false })
          return wx.showToast({ title: api.errorMessage(res, '加入失败'), icon: 'none' })
        }
        this.setData({ id: res.ledger_id })
        wx.showToast({ title: '已加入账本', icon: 'success' })
      } catch (e) {
        this.setData({ loading: false })
        return wx.showToast({ title: '网络错误', icon: 'none' })
      }
    }
    this.load()
  },

  async loadCurrencies() {
    if (this.data.currencies.length) return
    try {
      const res = await api.getCurrencies()
      const list = (res && res.data) || []
      this.setData({ currencies: list, currencyLabels: list.map(c => `${c.name} ${c.code}`) })
    } catch (e) {}
  },

  // 结算币种随时可换：选了什么就按当前汇率换算成什么，记在本机（每个账本各记各的）
  onCurrency(e) {
    const c = this.data.currencies[Number(e.detail.value)]
    if (!c) return
    wx.setStorageSync(`ledger_view_cur_${this.data.id}`, c.code)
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
        const curIndex = Math.max(0, this.data.currencies.findIndex(c => c.code === disp))
        this.setData({ ledger, loading: false, curIndex })
        wx.setNavigationBarTitle({ title: ledger.name })
      } else {
        this.setData({ loading: false })
        wx.showToast({ title: api.errorMessage(res, '加载失败'), icon: 'none' })
      }
    } catch (e) {
      this.setData({ loading: false })
      wx.showToast({ title: '网络错误', icon: 'none' })
    }
  },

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
