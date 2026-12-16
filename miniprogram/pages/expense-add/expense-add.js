const api = require('../../utils/api')

Page({
  data: {
    id: null,
    ledger: null,
    title: '',
    amount: '',
    currencies: [],
    curIndex: 0,
    curPickerShow: false,
    payerIndex: 0,
    picked: {},          // user_id -> true，默认全员平摊
    rate: null,          // 1 支付币种 = rate 结算币种（自动）
    rateTime: '',
    rateFailed: false,
    manualRate: '',
    preview: '',
    baseCur: '',
    saving: false,
    error: ''            // 加载失败时显示原因 + 重试，不留白屏
  },

  onLoad(options) {
    // 没带账本 ID（比如直接打开这个页面）：回账本列表
    if (!options.id) return wx.redirectTo({ url: '/pages/ledger-list/ledger-list' })
    this.setData({ id: Number(options.id) })
    this.init()
  },

  onShow() {
    // 从登录页回来：接着加载
    if (this.data.error === '登录后才能记账' && wx.getStorageSync('token')) this.init()
  },

  async init() {
    if (!wx.getStorageSync('token')) return this.setData({ error: '登录后才能记账' })
    this.setData({ error: '' })
    try {
      const [lg, cur] = await Promise.all([api.getLedger(this.data.id), api.getCurrencies()])
      if (!lg || !lg.success || !lg.data) return this.setData({ error: api.errorMessage(lg, '账本加载失败') })
      const ledger = lg.data
      const currencies = (cur && cur.data) || []
      const picked = {}
      ledger.members.forEach(m => { picked[m.user_id] = true })
      const last = wx.getStorageSync(`ledger_cur_${this.data.id}`) || (ledger.base_locked ? ledger.base_currency : 'CNY')
      const curIndex = Math.max(0, currencies.findIndex(c => c.code === last))
      const payerIndex = Math.max(0, ledger.members.findIndex(m => m.user_id === ledger.my_user_id))
      this.setData({
        ledger, currencies, picked, curIndex, payerIndex
      })
      this.loadRate()
    } catch (e) {
      this.setData({ error: '网络不太好，账本加载失败' })
    }
  },

  goLogin() { wx.navigateTo({ url: '/pages/login/login' }) },

  curCode() {
    const c = this.data.currencies[this.data.curIndex]
    return c ? c.code : (this.data.ledger && this.data.ledger.base_currency)
  },

  async loadRate() {
    const code = this.curCode()
    // 账本还没记过账：这笔的币种就是记账基准，不用换算
    const base = this.data.ledger.base_locked ? this.data.ledger.base_currency : code
    this.setData({ baseCur: base })
    if (code === base) {
      this.setData({ rate: 1, rateTime: '', rateFailed: false })
      return this.updatePreview()
    }
    this.setData({ rate: null, rateFailed: false })
    try {
      const res = await api.getFxRate(code, base)
      if (res && res.success) this.setData({ rate: Number(res.rate.toPrecision(5)), rateTime: res.updated_at || '' })
      else this.setData({ rateFailed: true })
    } catch (e) {
      this.setData({ rateFailed: true })
    }
    this.updatePreview()
  },

  effectiveRate() {
    if (this.data.rateFailed) return parseFloat(this.data.manualRate) || 0
    return this.data.rate || 0
  },

  updatePreview() {
    const amt = parseFloat(this.data.amount) || 0
    const n = Object.keys(this.data.picked).filter(k => this.data.picked[k]).length
    const base = this.data.baseCur
    const total = amt * this.effectiveRate()
    if (!amt || !n || !total) return this.setData({ preview: '' })
    const conv = this.curCode() === base ? '' : `≈ ${base} ${total.toFixed(2)}，`
    this.setData({ preview: `${conv}${n} 人平摊，每人约 ${base} ${(total / n).toFixed(2)}` })
  },

  onTitle(e) { this.setData({ title: e.detail.value }) },
  onAmount(e) { this.setData({ amount: e.detail.value }); this.updatePreview() },
  onManualRate(e) { this.setData({ manualRate: e.detail.value }); this.updatePreview() },
  openCurPicker() { this.setData({ curPickerShow: true }) },
  closeCurPicker() { this.setData({ curPickerShow: false }) },
  onCurrency(e) {
    const i = this.data.currencies.findIndex(c => c.code === e.detail.code)
    this.setData({ curIndex: Math.max(0, i), curPickerShow: false })
    this.loadRate()
  },
  onPayer(e) { this.setData({ payerIndex: Number(e.detail.value) }) },
  togglePick(e) {
    const uid = e.currentTarget.dataset.uid
    this.setData({ [`picked.${uid}`]: !this.data.picked[uid] })
    this.updatePreview()
  },
  pickAll() {
    const picked = {}
    this.data.ledger.members.forEach(m => { picked[m.user_id] = true })
    this.setData({ picked })
    this.updatePreview()
  },

  async save() {
    const { ledger, title, amount, payerIndex, picked, rateFailed, manualRate } = this.data
    const ids = ledger.members.map(m => m.user_id).filter(uid => picked[uid])
    if (!title.trim()) return wx.showToast({ title: '写一下用途，比如「晚饭」', icon: 'none' })
    if (!(parseFloat(amount) > 0)) return wx.showToast({ title: '请输入金额', icon: 'none' })
    if (!ids.length) return wx.showToast({ title: '至少选一个人平摊', icon: 'none' })
    if (rateFailed && !(parseFloat(manualRate) > 0)) return wx.showToast({ title: '请填写汇率', icon: 'none' })
    const body = {
      title: title.trim(), amount: String(amount), currency: this.curCode(),
      payer_id: ledger.members[payerIndex].user_id, participant_ids: ids
    }
    if (rateFailed) body.rate = parseFloat(manualRate)
    this.setData({ saving: true })
    try {
      const res = await api.addExpense(this.data.id, body)
      if (res && res.success) {
        wx.setStorageSync(`ledger_cur_${this.data.id}`, body.currency)
        wx.showToast({ title: '已记账', icon: 'success' })
        setTimeout(() => wx.navigateBack(), 600)
      } else {
        if (res && /手动/.test(api.errorMessage(res, ''))) this.setData({ rateFailed: true })
        wx.showToast({ title: api.errorMessage(res, '保存失败'), icon: 'none' })
      }
    } catch (e) {
      wx.showToast({ title: '网络错误', icon: 'none' })
    } finally {
      this.setData({ saving: false })
    }
  }
})
