const api = require('../../utils/api')
const { fmt } = require('../../utils/money')

Page({
  data: {
    loggedIn: true,
    loading: true,
    ledgers: [],
    showCreate: false,
    name: '',
    currencies: [],
    currencyLabels: [],
    baseIndex: 0,
    creating: false
  },

  onShow() {
    const loggedIn = !!wx.getStorageSync('token')
    this.setData({ loggedIn })
    if (!loggedIn) return
    this.load()
    if (!this.data.currencies.length) this.loadCurrencies()
  },

  async load() {
    this.setData({ loading: true })
    try {
      const res = await api.getMyLedgers()
      const ledgers = ((res && res.data) || []).map(x => ({
        ...x, totalText: fmt(x.total, x.base_currency), balanceText: fmt(Math.abs(x.my_balance), x.base_currency)
      }))
      this.setData({ ledgers, loading: false })
    } catch (e) {
      this.setData({ loading: false })
      wx.showToast({ title: '网络错误', icon: 'none' })
    }
  },

  async loadCurrencies() {
    try {
      const res = await api.getCurrencies()
      const list = (res && res.data) || []
      this.setData({ currencies: list, currencyLabels: list.map(c => `${c.name} ${c.code}`) })
    } catch (e) {}
  },

  goLogin() { wx.navigateTo({ url: '/pages/login/login' }) },
  toggleCreate() { this.setData({ showCreate: !this.data.showCreate }) },
  onName(e) { this.setData({ name: e.detail.value }) },
  onBase(e) { this.setData({ baseIndex: Number(e.detail.value) }) },

  async create() {
    const name = this.data.name.trim()
    if (!name) return wx.showToast({ title: '起个名字，比如「冰岛自驾」', icon: 'none' })
    const cur = this.data.currencies[this.data.baseIndex]
    this.setData({ creating: true })
    try {
      const res = await api.createLedger(name, cur ? cur.code : 'CNY')
      if (res && res.success) {
        this.setData({ showCreate: false, name: '' })
        wx.navigateTo({ url: `/pages/ledger-detail/ledger-detail?id=${res.ledger_id}` })
      } else {
        wx.showToast({ title: api.errorMessage(res, '创建失败'), icon: 'none' })
      }
    } catch (e) {
      wx.showToast({ title: '网络错误', icon: 'none' })
    } finally {
      this.setData({ creating: false })
    }
  },

  open(e) {
    wx.navigateTo({ url: `/pages/ledger-detail/ledger-detail?id=${e.currentTarget.dataset.id}` })
  }
})
