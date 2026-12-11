const api = require('../../utils/api')
const { windowText } = require('../../utils/datewin')
const app = getApp()

Component({
  options: {
    // 让全局 app.wxss 的 .card/.form-input 等样式作用到组件内部
    styleIsolation: 'apply-shared'
  },

  data: {
    searchKeyword: '',
    searchLoading: false,
    searchDone: false,
    searchResults: [],
    searchDate: '',
    // 搜搭子的出发区间（滑块）
    searchBefore: 7,
    searchAfter: 7,
    searchWinText: '',
    matchMode: 'fuzzy',  // 'fuzzy'模糊(只看时间+地点,免费) / 'precise'精确(叠加偏好)
    selectedCities: [],
    matchDate: '',
    todayStr: '',
    // 匹配搭子的出发区间（滑块，可前后不对称）
    matchBefore: 7,
    matchAfter: 7,
    matchWinText: '',
    peopleMin: '',
    peopleMax: '',
    genderOptions: ['不限', '男', '女', '情侣'],
    genderIndex: 0,
    transportOptions: ['不限', '公共交通为主', '自驾为主', '混合'],
    transportIndex: 0,
    accommodationOptions: ['不限', '可拼房', '各住各的'],
    accommodationIndex: 0,
    paceOptions: ['不限', '特种兵', '适中', '慢悠悠'],
    paceIndex: 0,
    budgetOptions: ['穷游', '经济', '舒适', '轻奢'],
    budgetSelected: [],
    photoOptions: ['不限', '一般', '擅长', '大师'],
    photoIndex: 0,
    userMaleCount: '',
    userFemaleCount: '',
    loading: false,
    matchCount: -1,
    matches: [],
    companions: []
  },

  lifetimes: {
    attached() {
      // 默认匹配日期 = 30天后，日期选择下限 = 今天
      const fmt = (dt) => `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`
      const now = new Date()
      const defaultDate = new Date(now.getTime() + 30 * 24 * 3600 * 1000)
      this.setData({ todayStr: fmt(now), matchDate: fmt(defaultDate) })
      this.refreshWinText()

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
      const sc = app.globalData && Array.isArray(app.globalData.selectedCities)
        ? app.globalData.selectedCities
        : []
      this.setData({ selectedCities: sc })
      this.loadCompanions()
    },

    onSearchInput(e) {
      this.setData({ searchKeyword: e.detail.value })
    },

    // 切换 模糊/精确 匹配模式
    switchMatchMode(e) {
      const mode = e.currentTarget.dataset.mode
      if (mode === this.data.matchMode) return
      this.setData({ matchMode: mode })
    },

    onSearchDate(e) {
      this.setData({ searchDate: e.detail.value })
      this.refreshWinText()
      this.doSearch()
    },

    clearSearchDate() {
      this.setData({ searchDate: '' })
      if (this.data.searchKeyword.trim()) this.doSearch()
    },

    async doSearch() {
      const keyword = this.data.searchKeyword.trim()
      const { searchDate, searchBefore, searchAfter } = this.data
      if (!keyword && !searchDate) {
        wx.showToast({ title: '请输入目的地或选择出发日期', icon: 'none' })
        return
      }
      this.setData({ searchLoading: true, searchDone: false, searchResults: [] })
      try {
        const res = await api.searchCompanions(keyword, 20, searchDate ? { dateCenter: searchDate, before: searchBefore, after: searchAfter } : null)
        const searchResults = (Array.isArray(res.data) ? res.data : []).map(item => ({
          ...item,
          route: (item.route && Array.isArray(item.route.cities)) ? item.route : { cities: [] }
        }))
        this.setData({
          searchLoading: false,
          searchDone: true,
          searchResults
        })
      } catch (err) {
        this.setData({ searchLoading: false, searchDone: true })
        wx.showToast({ title: '搜索失败', icon: 'none' })
      }
    },

    onDateChange(e) {
      this.setData({ matchDate: e.detail.value })
      this.refreshWinText()
    },

    onWinSlide(e) {
      this.setData({ [e.currentTarget.dataset.field]: e.detail.value })
      this.refreshWinText()
    },

    onWinSlideSearch(e) {
      this.onWinSlide(e)
      if (e.type === 'change' && this.data.searchDate) this.doSearch()
    },

    refreshWinText() {
      const d = this.data
      this.setData({
        matchWinText: windowText(d.matchDate, d.matchBefore, d.matchAfter),
        searchWinText: windowText(d.searchDate, d.searchBefore, d.searchAfter)
      })
    },

    onPickerChange(e) {
      const field = e.currentTarget.dataset.field
      this.setData({ [field]: parseInt(e.detail.value) })
    },

    onMatchInput(e) {
      const field = e.currentTarget.dataset.field
      this.setData({ [field]: e.detail.value })
    },

    toggleBudget(e) {
      const val = e.currentTarget.dataset.value
      const checked = e.detail.value.length > 0
      let list = this.data.budgetSelected.slice()
      const idx = list.indexOf(val)
      if (checked && idx === -1) {
        list.push(val)
      } else if (!checked && idx > -1) {
        list.splice(idx, 1)
      }
      this.setData({ budgetSelected: list })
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

    async startMatch() {
      if (this.data.selectedCities.length < 2) {
        wx.showToast({ title: '请至少选择2个城市', icon: 'none' })
        return
      }

      this.setData({ loading: true, matchCount: -1, matches: [] })

      try {
        // 确保有路线
        let route = app.globalData.generatedRoute
        if (!route) {
          const routeRes = await api.generateRoute({
            mode: 'destination',
            cities: this.data.selectedCities
          })
          route = routeRes.route || null
          app.globalData.generatedRoute = route
        }

        const matchParams = {
          route_json: route,
          travel_date: this.data.matchDate,
          time_before_days: this.data.matchBefore,
          time_after_days: this.data.matchAfter,
          match_mode: this.data.matchMode
        }

        // 仅「精确匹配」才附加偏好筛选条件；「模糊匹配」只按时间+地点
        if (this.data.matchMode === 'precise') {
          // 可选字段：只有填写了才传
          if (this.data.peopleMin) matchParams.people_min = parseInt(this.data.peopleMin)
          if (this.data.peopleMax) matchParams.people_max = parseInt(this.data.peopleMax)

          const gender = this.data.genderOptions[this.data.genderIndex]
          if (gender && gender !== '不限') matchParams.gender = gender

          const transport = this.data.transportOptions[this.data.transportIndex]
          if (transport && transport !== '不限') matchParams.transport_mode = transport

          const accommodation = this.data.accommodationOptions[this.data.accommodationIndex]
          if (accommodation && accommodation !== '不限') matchParams.accommodation = accommodation

          const pace = this.data.paceOptions[this.data.paceIndex]
          if (pace && pace !== '不限') matchParams.travel_pace = pace

          const photo = this.data.photoOptions[this.data.photoIndex]
          if (photo && photo !== '不限') matchParams.good_at_photo = photo

          if (this.data.budgetSelected.length > 0) {
            matchParams.budget_level = this.data.budgetSelected.join(',')
          }

          if (this.data.userMaleCount) matchParams.user_male_count = parseInt(this.data.userMaleCount)
          if (this.data.userFemaleCount) matchParams.user_female_count = parseInt(this.data.userFemaleCount)
        }

        const res = await api.matchCompanions(matchParams)

        // 格式化分数为百分比
        const matches = (Array.isArray(res.matches) ? res.matches : []).map(m => ({
          ...m,
          route: (m.route && Array.isArray(m.route.cities)) ? m.route : { cities: [] },
          seeking: m.seeking || {},
          match_score_pct: Math.round((m.match_score || 0) * 100),
          similarity_score_pct: Math.round((m.similarity_score || 0) * 100),
          time_score_pct: Math.round((m.time_score || 0) * 100),
          preference_score_pct: Math.round((m.preference_score || 0) * 100)
        }))

        this.setData({
          loading: false,
          matchCount: res.count || 0,
          matches: matches
        })
      } catch (err) {
        this.setData({ loading: false })
        wx.showToast({ title: '匹配失败', icon: 'none' })
        console.error('匹配失败', err)
      }
    },

    goPublish() {
      wx.navigateTo({ url: '/pages/index/index' })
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
