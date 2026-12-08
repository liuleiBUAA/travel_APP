// 可搜索的币种选择弹层：输入「美元」「USD」「泰国」「克朗」都能匹配。AA 记账的结算币种和记一笔共用。
const COMMON = ['CNY', 'USD', 'EUR', 'JPY', 'THB', 'HKD', 'GBP', 'SGD']

Component({
  options: { styleIsolation: 'apply-shared' },
  properties: {
    show: { type: Boolean, value: false },
    currencies: { type: Array, value: [] },   // [{code, name, keywords}]
    current: { type: String, value: '' },
    title: { type: String, value: '选择币种' }
  },
  data: { q: '', list: [], common: [] },
  observers: {
    'show, currencies': function (show) {
      if (!show) return
      const cs = this.data.currencies || []
      this.setData({ q: '', list: cs, common: COMMON.map(c => cs.find(x => x.code === c)).filter(Boolean) })
    }
  },
  methods: {
    onInput(e) {
      const q = (e.detail.value || '').trim().toLowerCase()
      const cs = this.data.currencies || []
      const list = !q ? cs : cs.filter(c =>
        c.name.toLowerCase().includes(q) || c.code.toLowerCase().includes(q) || (c.keywords || '').toLowerCase().includes(q))
      this.setData({ q, list })
    },
    pick(e) {
      this.triggerEvent('select', { code: e.currentTarget.dataset.code })
    },
    close() { this.triggerEvent('close') },
    noop() {}
  }
})
