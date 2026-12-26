const api = require('../../utils/api')
const { windowText } = require('../../utils/datewin')

Component({
  options: {
    // 让全局 app.wxss 的 .card/.form-input 等样式作用到组件内部
    styleIsolation: 'apply-shared'
  },

  data: {
    // 搜搭子：城市必须从城市库下拉里选一个
    cityQuery: '',
    citySugs: [],
    sugDone: false,
    searchCity: '',
    searchCitySub: '',
    searchLoading: false,
    searchDone: false,
    searchResults: [],
    // 什么时候去：按月份（默认）或按具体日期
    timeMode: 'month',
    searchMonth: '',
    searchMonthText: '',
    thisMonth: '',
    searchDate: '',
    // 搜搭子的出发区间（滑块）
    searchBefore: 7,
    searchAfter: 7,
    searchWinText: '',
    todayStr: '',
    // 精准条件（选填，规则和发帖匹配一致：组成/性别/人数双向对上）
    showMore: false,
    myMale: '', myFemale: '', wantMin: '', wantMax: '',
    genderOpts: ['不限', '男', '女', '情侣'], wantGender: '不限',
    paceOpts: ['不限', '特种兵', '适中', '慢悠悠'], pace: '不限',
    transportOpts: ['不限', '公共交通为主', '自驾为主', '混合'], transport: '不限',
    accomOpts: ['不限', '可拼房', '各住各的'], accom: '不限',
    budgetOpts: ['不限', '穷游', '经济', '舒适', '轻奢'], budget: '不限',
    companions: []
  },

  lifetimes: {
    attached() {
      // 日期选择下限 = 今天
      const fmt = (dt) => `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`
      const now = new Date()
      this.setData({ todayStr: fmt(now), thisMonth: fmt(now).slice(0, 7) })

      // 同页 tab 切换时只触发 attached、不触发 pageLifetimes.show，
      // 故在此也加载一次。置标志位，避免独立页里 attached+show 重复请求
      this._justAttached = true
      this.refreshOnShow()
    }
  },

  pageLifetimes: {
    show() {
      // attached 刚跑过则跳过本次，防止重复请求
      if (this._justAttached) {
        this._justAttached = false
        return
      }
      this.refreshOnShow()
    }
  },

  methods: {
    // show 时的刷新逻辑（attached 与 pageLifetimes.show 共用）
    refreshOnShow() {
      const g = getApp().globalData
      if (g.searchCity) {                      // 从经典路线「找同路搭子」过来：城市已填好，选个月份就能搜
        this.presetCity(g.searchCity)
        g.searchCity = ''
      }
      this.loadCompanions()
    },

    // bindinput 必须同步返回（async 会把 Promise 当返回值塞回输入框），补全另起
    onCityInput(e) {
      const q = e.detail.value.trim()
      this.setData({ cityQuery: q, sugDone: false })
      if (!q) return this.setData({ citySugs: [] })
      this.fetchSugs(q)
    },

    async fetchSugs(q) {
      try {
        const r = await api.placeSuggest(q, '')
        const list = ((r && r.data) || []).filter(x => x.sub !== '国家')
        if (this.data.cityQuery === q) this.setData({ citySugs: list, sugDone: true })
      } catch (e) {
        this.setData({ sugDone: true })
      }
    },

    async presetCity(name) {
      try {
        const r = await api.placeResolve([name])
        const it = ((r && r.data) || [])[0]
        if (it && it.zh) this.setData({ searchCity: it.zh, searchCitySub: it.country })
      } catch (_) {}
    },

    pickCity(e) {
      const it = e.currentTarget.dataset.it
      if (!it || !it.zh) return
      this.setData({ searchCity: it.zh, searchCitySub: it.sub || '', cityQuery: '', citySugs: [] })
      if (this.hasTime()) this.doSearch()
    },

    clearCity() {
      this.setData({ searchCity: '', searchCitySub: '', searchResults: [], searchDone: false })
    },

    switchTimeMode(e) {
      this.setData({ timeMode: e.currentTarget.dataset.m })
      if (this.data.searchCity && this.hasTime()) this.doSearch()
    },

    hasTime() {
      const d = this.data
      return d.timeMode === 'month' ? !!d.searchMonth : !!d.searchDate
    },

    onSearchMonth(e) {
      const [y, m] = e.detail.value.split('-')
      this.setData({ searchMonth: e.detail.value, searchMonthText: `${y}年${Number(m)}月` })
      if (this.data.searchCity) this.doSearch()
    },

    onSearchDate(e) {
      this.setData({ searchDate: e.detail.value })
      this.refreshWinText()
      if (this.data.searchCity) this.doSearch()
    },

    // 按月份 = 该月 15 号前后覆盖整月；按日期 = 出发日 ± 滑块
    timeWindow() {
      const d = this.data
      if (d.timeMode === 'date') return { dateCenter: d.searchDate, before: d.searchBefore, after: d.searchAfter }
      const [y, m] = d.searchMonth.split('-').map(Number)
      const last = new Date(y, m, 0).getDate()
      return { dateCenter: `${d.searchMonth}-15`, before: 14, after: last - 15 }
    },

    toggleMore() {
      this.setData({ showMore: !this.data.showMore })
    },

    onFilterInput(e) {
      this.setData({ [e.currentTarget.dataset.field]: e.detail.value })
    },

    pickOpt(e) {
      const { field, v } = e.currentTarget.dataset
      this.setData({ [field]: v })
    },

    filters() {
      const d = this.data
      const num = v => (v === '' ? '' : Number(v))
      const opt = v => (v === '不限' ? '' : v)
      const hasMe = d.myMale !== '' || d.myFemale !== ''
      return {
        male_count: hasMe ? num(d.myMale || 0) : '', female_count: hasMe ? num(d.myFemale || 0) : '',
        people_min: num(d.wantMin), people_max: num(d.wantMax), gender: opt(d.wantGender),
        travel_pace: opt(d.pace), transport_mode: opt(d.transport), accommodation: opt(d.accom), budget_level: opt(d.budget)
      }
    },

    async doSearch() {
      const { searchCity, timeMode } = this.data
      if (!searchCity) return wx.showToast({ title: '先从下拉里选一个城市', icon: 'none' })
      if (!this.hasTime()) return wx.showToast({ title: timeMode === 'month' ? '请选择月份' : '请选择出发日期', icon: 'none' })
      this.setData({ searchLoading: true, searchDone: false, searchResults: [] })
      try {
        const res = await api.searchCompanions(searchCity, 20, { ...this.timeWindow(), filters: this.filters() })
        const searchResults = (Array.isArray(res.data) ? res.data : []).map(item => ({
          ...item,
          route: (item.route && Array.isArray(item.route.cities)) ? item.route : { cities: [] }
        }))
        this.setData({ searchLoading: false, searchDone: true, searchResults })
      } catch (err) {
        this.setData({ searchLoading: false, searchDone: true })
        wx.showToast({ title: '搜索失败', icon: 'none' })
      }
    },

    onWinSlide(e) {
      this.setData({ [e.currentTarget.dataset.field]: e.detail.value })
      this.refreshWinText()
    },

    onWinSlideSearch(e) {
      this.onWinSlide(e)
      if (e.type === 'change' && this.data.searchDate && this.data.searchCity) this.doSearch()
    },

    refreshWinText() {
      const d = this.data
      this.setData({ searchWinText: windowText(d.searchDate, d.searchBefore, d.searchAfter) })
    },

    async loadCompanions() {
      try {
        const res = await api.listCompanions(20)
        if (res.success && Array.isArray(res.data)) {
          const companions = res.data.map(c => ({
            ...c,
            route: (c.route && Array.isArray(c.route.cities)) ? c.route : { cities: [] }
          }))
          this.setData({ companions })
        } else {
          this.setData({ companions: [] })
        }
      } catch (err) {
        console.error('加载列表失败', err)
      }
    },

    goToDetail(e) {
      const id = e.currentTarget.dataset.id
      if (id) {
        wx.navigateTo({
          url: `/pages/trip-detail/trip-detail?id=${id}`
        })
      }
    }
  }
})
