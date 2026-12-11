// 发帖选地点：先选国家（热门国家一排 + 搜其它国家），再选城市（该国热门城市一排 + 输入下拉）。
// 城市只能从全球地名库里选，存下来都是标准名，匹配搭子时才对得上。
// 也可以不选国家直接输城市（如「福冈」），选中后国家自动带上。
// 对外：triggerEvent('change', { cities: ['福冈', ...], country: '日本', region: '东南亚' })
const api = require('../../utils/api')

Component({
  properties: { initCities: { type: Array, value: [] } },
  data: {
    hotCountries: [], country: null, countryQuery: '', countrySugs: [],
    hotCities: [], cityQuery: '', citySugs: [], selected: []
  },

  lifetimes: {
    async attached() {
      if (this.properties.initCities && this.properties.initCities.length) this.setData({ selected: this.properties.initCities.slice() })
      try {
        const r = await api.placeCountries('')
        this.setData({ hotCountries: (r && r.data) || [] })
      } catch (_) {}
    }
  },

  methods: {
    emit() {
      const c = this.data.country || {}
      this.triggerEvent('change', { cities: this.data.selected.filter(x => x), country: c.zh || '', region: c.region || '' })
    },

    async pickCountry(e) {
      const c = e.currentTarget.dataset.c
      this.setData({ country: c, countryQuery: '', countrySugs: [], cityQuery: '', citySugs: [] })
      this.emit()
      try {
        const r = await api.placeHot(c.zh)
        this.setData({ hotCities: (r && r.data) || [] })
      } catch (_) { this.setData({ hotCities: [] }) }
    },
    // 注意：bindinput 的处理函数不能是 async —— 返回值会被当成输入框的新内容（返回 Promise 时框里就变成 undefined、还删不掉）
    onCountryInput(e) {
      const q = e.detail.value.trim()
      this.setData({ countryQuery: q })
      if (!q) { this.setData({ countrySugs: [] }); return }
      this.searchCountry(q)
    },
    async searchCountry(q) {
      const r = await api.placeCountries(q)
      if (this.data.countryQuery === q) this.setData({ countrySugs: (r && r.data) || [] })
    },

    toggleCity(e) {
      const name = e.currentTarget.dataset.name
      const s = this.data.selected.slice()
      const i = s.indexOf(name)
      if (i > -1) s.splice(i, 1); else s.push(name)
      this.setData({ selected: s })
      this.emit()
    },
    removeCity(e) { this.toggleCity(e) },
    goFeedback() {
      wx.navigateTo({ url: `/pages/feedback/feedback?place=${encodeURIComponent(this.data.cityQuery)}` })
    },

    // 输入城市：选了国家就只在该国里找，没选就全球找
    onCityInput(e) {
      const q = e.detail.value.trim()
      this.setData({ cityQuery: q })
      if (!q) { this.setData({ citySugs: [] }); return }
      this.searchCity(q)
    },
    async searchCity(q) {
      const c = this.data.country
      let r = await api.placeSuggest(q, c ? c.zh : '')
      let list = ((r && r.data) || []).filter(x => x.sub !== '国家')
      if (!list.length && c) {          // 本国没有就全球找（跨国路线，如 日本 + 首尔）
        r = await api.placeSuggest(q, '')
        list = ((r && r.data) || []).filter(x => x.sub !== '国家')
      }
      if (this.data.cityQuery === q) this.setData({ citySugs: list })
    },
    async pickSug(e) {
      const it = e.currentTarget.dataset.it
      if (!it || !it.zh) return
      const s = this.data.selected.slice()
      if (s.indexOf(it.zh) === -1) s.push(it.zh)
      this.setData({ selected: s, cityQuery: '', citySugs: [] })
      // 没选国家时，按城市所在国家自动带上（并刷出该国热门城市）
      if (!this.data.country && it.sub) {
        const r = await api.placeCountries(it.sub)
        const c = ((r && r.data) || []).find(x => x.zh === it.sub)
        if (c) return this.pickCountry({ currentTarget: { dataset: { c } } })
      }
      this.emit()
    }
  }
})
