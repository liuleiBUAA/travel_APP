const api = require('../../utils/api')
const { windowText } = require('../../utils/datewin')
const notify = require('../../utils/notify')
const talk = require('../../utils/press-to-talk')
const app = getApp()

Component({
  options: {
    // 让全局 app.wxss 的 .card/.form-input 等样式作用到组件内部
    styleIsolation: 'apply-shared'
  },

  data: {
    sentence: '', parsing: false, filled: [], askText: '',   // 一句话发布
    inputMode: 'custom',  // 固定 custom；'smart'（帮我生成路线）2026-12 起入口已藏，代码留着
    regions: ['国内', '欧洲', '亚洲', '北美', '大洋洲'],
    regionIcons: { '国内': '🇨🇳', '欧洲': '🇪🇺', '亚洲': '🌏', '北美': '🇺🇸', '大洋洲': '🦘' },
    currentRegion: '欧洲',
    // 国内数据只有地点名、无攻略/无城际交通 → 不走路线引擎，勾选顺序即路线顺序
    isCN: false,
    countries: [],
    currentCountry: '',
    cities: [],
    selectedCities: [],
    cityInput: '',
    searchResults: [],
    // 自定义模式
    customTitle: '',          // 标题（必填）
    customText: '',           // 一句话
    customImages: [],         // 已上传图片 URL 数组（相对路径，用于发布）
    customImagesDisplay: [],  // 完整 URL 数组（用于页面展示）
    customUploading: false,   // 上传中标志
    // 攻略预览：选完城市先生成看看，满意再发布（发布时直接用这份，不再重新生成）
    previewRoute: null,
    previewKey: '',
    previewLoading: false,
    keepOrder: false,         // 保持城市输入顺序（不让系统自动排顺序）
    // 路线选项：与「做攻略」页一致
    showRouteOptions: false,
    forceGateway: false,      // 不强制从大城市进出：从第一个城市进、最后一个城市走
    maxHoursOptions: [
      { value: 3, label: '3小时' }, { value: 4, label: '4小时（推荐）' },
      { value: 5, label: '5小时' }, { value: 6, label: '6小时' }
    ],
    maxHoursIndex: 1,
    routeTransportOptions: [
      { value: 'auto', label: '自动' }, { value: 'train', label: '优先火车' }, { value: 'flight', label: '优先飞机' }
    ],
    routeTransportIndex: 0,
    displayModeOptions: [{ value: 'compact', label: '精简' }, { value: 'detailed', label: '详细' }],
    displayModeIndex: 0,
    // 表单
    userName: '',
    contactWechat: '',
    contactConsent: false,
    travelDate: '',
    flexBefore: 3,            // 最多提前几天出发（滑块）
    flexAfter: 3,             // 最多推后几天出发（滑块）
    winText: '',
    todayStr: '',
    durationDays: '',    // 大概玩几天：选填（自己写路线用）
    completeness: 0,     // 信息完整度（%）
    missingTips: '',
    peopleMin: '',       // 找搭子人数：必填
    peopleMax: '',
    genderOptions: ['不限', '男', '女', '情侣'],
    genderIndex: 0,      // 找什么性别：选填，默认男女不限
    transportOptions: ['不限', '公共交通为主', '自驾为主', '混合'],
    transportIndex: 0,
    accommodationOptions: ['不限', '可拼房', '各住各的'],
    accommodationIndex: 0,
    paceOptions: ['不限', '特种兵', '适中', '慢悠悠'],
    paceIndex: 0,
    budgetOptions: ['穷游', '经济', '舒适', '轻奢'],
    budgetSelected: ['经济'],
    photoOptions: ['不限', '一般', '擅长', '大师'],
    photoIndex: 0,
    userMaleCount: '',   // 我们的组成：必填
    userFemaleCount: '',
    publishMsg: '',
    publishOk: false,
    showMorePrefs: false,  // 更多偏好折叠（默认收起，可选项）
    // 用户
    userInfo: null,
    editingNickname: false,
    newNickname: ''
  },

  observers: {
    // 信息完整度：填得越全，匹配越准（发布页底部提示还差哪几项）
    'inputMode, travelDate, selectedCities, currentCountry, userMaleCount, userFemaleCount, peopleMin, peopleMax, genderIndex, durationDays, customText, customImages, transportIndex, accommodationIndex, paceIndex, photoIndex': function () {
      const d = this.data
      const items = [
        ['出发日期', !!d.travelDate],
        ['去哪', d.selectedCities.length > 0 || (d.inputMode === 'custom' && !!d.currentCountry)],
        ['具体城市', d.selectedCities.length > 0],
        ['你们的组成', d.userMaleCount !== '' || d.userFemaleCount !== ''],
        ['想找几个人', d.peopleMin !== '' && d.peopleMax !== ''],
        ['玩几天', d.inputMode !== 'custom' || !!d.durationDays],
        ['一句话介绍', d.inputMode !== 'custom' || !!(d.customText || '').trim()],
        ['照片', d.inputMode !== 'custom' || d.customImages.length > 0],
        ['旅游节奏', d.paceIndex > 0],
        ['住宿安排', d.accommodationIndex > 0],
        ['交通方式', d.transportIndex > 0],
        ['拍照技能', d.photoIndex > 0]
      ]
      const done = items.filter(x => x[1]).length
      this.setData({
        completeness: Math.round(done * 100 / items.length),
        missingTips: items.filter(x => !x[1]).map(x => x[0]).slice(0, 4).join('、')
      })
    },
    // 城市或顺序一变，旧的攻略预览就作废
    'selectedCities, keepOrder, forceGateway, maxHoursIndex, routeTransportIndex, displayModeIndex': function () {
      if (this.data.previewRoute && this.data.previewKey !== this.routeKey()) {
        this.setData({ previewRoute: null })
      }
    }
  },

  lifetimes: {
    attached() {
      // 默认出发日期 = 30天后，日期选择下限 = 今天
      const fmt = (dt) => `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`
      const now = new Date()
      const defaultDate = new Date(now.getTime() + 30 * 24 * 3600 * 1000)
      this.setData({ todayStr: fmt(now), travelDate: fmt(defaultDate) })
      this.updateWinText()

      const g = app.globalData
      if (g.selectedCities.length > 0) {
        const region = g.currentRegion || this.data.currentRegion
        this.setData({ selectedCities: g.selectedCities, currentRegion: region, isCN: region === '国内' })
      }
      this.loadCountries(this.data.currentRegion)
      this._publishDetached = false
      talk.bind(this, text => { this.setData({ sentence: text }); this.parseSentence() })
      this.refreshOnShow()
    },
    detached() {
      this._publishDetached = true
    }
  },

  pageLifetimes: {
    show() {
      talk.attach(this)
      this.refreshOnShow()
    },

    hide() {
      // 同步到全局
      app.globalData.selectedCities = this.data.selectedCities
    }
  },

  methods: {
    // ---- 一句话发布 ----
    onSentence(e) { this.setData({ sentence: e.detail.value }) },
    micStart(e) { this.talkStart(e) },
    micMove(e) { this.talkMove(e) },
    micEnd(e) { this.talkEnd(e) },

    async parseSentence() {
      const text = (this.data.sentence || '').trim()
      if (!text) return wx.showToast({ title: '先说一句或打一句', icon: 'none' })
      if (this.data.parsing) return
      this.setData({ parsing: true, askText: '' })
      try {
        const res = await api.voiceAssistant([{ role: 'user', content: '帮我发布行程：' + text }])
        if (!res || res.success !== true || !res.slots) throw new Error()
        await this.fillFromSlots(res.slots)
      } catch (_) {
        this.setData({ askText: '没认出来，换个说法试试，或者直接在下面选' })
      } finally {
        this.setData({ parsing: false })
      }
    },

    // 认出来的填进表单；没说的不动，提示还差哪几项
    async fillFromSlots(s) {
      const patch = {}, filled = [], ask = []
      const has = v => v !== null && v !== undefined && v !== ''
      const names = s.cities || []
      if (names.length) {
        const picker = this.selectComponent('.picker')
        const miss = picker ? await picker.setPlaces(names) : names
        names.filter(n => miss.indexOf(n) === -1).forEach(n => filled.push('📍 ' + n))
        if (miss.length) ask.push(`城市库里没找到「${miss.join('、')}」`)
      } else if (!this.data.currentCountry) ask.push('还差：去哪')
      const now = new Date(), pad = n => String(n).padStart(2, '0')
      if (s.travel_date || s.travel_month) {
        const md = s.travel_date || `${pad(s.travel_month)}-15`
        const y = now.getFullYear() + (md < `${pad(now.getMonth() + 1)}-${pad(now.getDate())}` ? 1 : 0)
        patch.travelDate = `${y}-${md}`
        if (!s.travel_date) Object.assign(patch, { flexBefore: 14, flexAfter: 15 })   // 只说了月份：整月都能出发
        filled.push(s.travel_date ? `📅 ${patch.travelDate}` : `📅 ${y}年${s.travel_month}月都行`)
      } else ask.push('还差：什么时候去')
      if (has(s.duration_days)) { patch.durationDays = String(s.duration_days); filled.push(`${s.duration_days}天`) }
      if (has(s.male_count) || has(s.female_count)) {
        patch.userMaleCount = String(s.male_count || 0); patch.userFemaleCount = String(s.female_count || 0)
        filled.push(`我们 ${patch.userMaleCount}男${patch.userFemaleCount}女`)
      } else if (this.data.userMaleCount === '' && this.data.userFemaleCount === '') ask.push('还差：你们几男几女')
      if (has(s.people_min) || has(s.people_max)) {
        patch.peopleMin = String(s.people_min || 1); patch.peopleMax = String(s.people_max || s.people_min)
        filled.push(`想找 ${patch.peopleMin}-${patch.peopleMax} 人`)
      } else if (this.data.peopleMin === '') ask.push('还差：想找几个人')
      const g = this.data.genderOptions.indexOf(s.gender)
      if (g > 0) { patch.genderIndex = g; filled.push(s.gender === '情侣' ? '找情侣' : `只找${s.gender}生`) }
      this.setData({ ...patch, filled, askText: ask.join('；') })
      this.updateWinText()
    },

    // show 时的刷新逻辑（attached 与 pageLifetimes.show 共用）
    refreshOnShow() {
      this.syncPublishIdentity()
      // 同步用户信息，自动填充昵称
      if (app.globalData.userInfo) {
        this.setData({
          userInfo: app.globalData.userInfo,
          userName: app.globalData.userInfo.nickname || app.globalData.userInfo.nickName || ''
        })
      } else {
        this.setData({ userInfo: null, userName: '' })
      }
      this.prefillFromCard()

      // 从「做攻略」带路线过来：填充已选城市并切到智能选城模式
      if (app.globalData.routeFromGuide) {
        app.globalData.routeFromGuide = false
        const cities = Array.isArray(app.globalData.selectedCities) ? app.globalData.selectedCities : []
        if (cities.length > 0) {
          this.setData({ selectedCities: cities })
          this.fillPlaces(cities)
          wx.showToast({ title: '已带入攻略路线，请补全发布信息', icon: 'none', duration: 2200 })
        }
      }

      // 从「收藏的路线」点「照这条路线去」：带城市；自写帖再带标题和正文（不带别人的配图）
      const fromFav = app.globalData.routeFromFavorite
      if (fromFav) {
        app.globalData.routeFromFavorite = null
        const cities = Array.isArray(app.globalData.selectedCities) ? app.globalData.selectedCities : []
        const patch = { selectedCities: cities }
        if (fromFav.mode === 'custom') Object.assign(patch, { customTitle: (fromFav.title || '').slice(0, 30), customText: (fromFav.text || '').slice(0, 300) })
        if (fromFav.days) patch.durationDays = String(fromFav.days)
        this.setData(patch)
        this.fillPlaces(cities)
        wx.showToast({ title: fromFav.toast || '已带入收藏的路线，改好日期就能发布', icon: 'none', duration: 2200 })
      }

      app.globalData.selectedCities = this.data.selectedCities
    },

    // 带进来的城市交给地点选择器（等它渲染好），国家由它自动带上
    fillPlaces(cities) {
      wx.nextTick(() => {
        const picker = this.selectComponent('.picker')
        if (picker && cities.length) picker.setPlaces(cities)
      })
    },

    onFlexSlide(e) {
      this.setData({ [e.currentTarget.dataset.field]: e.detail.value })
      this.updateWinText()
    },
    updateWinText() {
      this.setData({ winText: windowText(this.data.travelDate, this.data.flexBefore, this.data.flexAfter) })
    },

    openPlaybook(e) {
      wx.navigateTo({ url: `/pages/attraction/attraction?name=${encodeURIComponent(e.currentTarget.dataset.name)}` })
    },

    // ---- 攻略预览 ----
    routeParams() {
      const d = this.data
      return {
        mode: 'destination',
        cities: d.selectedCities,
        force_order: d.keepOrder,
        force_gateway_departure: d.forceGateway,
        same_day_max_hours: d.maxHoursOptions[d.maxHoursIndex].value,
        transport_preference: d.routeTransportOptions[d.routeTransportIndex].value,
        options_display_mode: d.displayModeOptions[d.displayModeIndex].value
      }
    },

    // 城市 + 路线选项的指纹：变了预览就作废，发布时也据此判断能不能直接用预览
    routeKey() {
      return JSON.stringify(this.routeParams())
    },

    toggleRouteOptions() { this.setData({ showRouteOptions: !this.data.showRouteOptions }) },
    onRouteSwitch(e) { this.setData({ [e.currentTarget.dataset.field]: e.detail.value }) },
    onRoutePicker(e) { this.setData({ [e.currentTarget.dataset.field]: Number(e.detail.value) }) },

    async generatePreview() {
      if (this.data.selectedCities.length < 1) return wx.showToast({ title: '先选城市', icon: 'none' })
      this.setData({ previewLoading: true })
      try {
        const res = await api.generateRoute(this.routeParams())
        if (res && res.success && res.route) {
          this.setData({ previewRoute: res.route, previewKey: this.routeKey() })
        } else {
          wx.showToast({ title: api.errorMessage(res, '生成失败'), icon: 'none' })
        }
      } catch (e) {
        wx.showToast({ title: '网络错误', icon: 'none' })
      } finally {
        this.setData({ previewLoading: false })
      }
    },

    // 已选城市往前挪一位（自己调顺序），并切到「按我排的顺序」
    moveCityUp(e) {
      const i = Number(e.currentTarget.dataset.index)
      if (i <= 0) return
      const list = this.data.selectedCities.slice()
      ;[list[i - 1], list[i]] = [list[i], list[i - 1]]
      this.setData({ selectedCities: list, keepOrder: true })
      app.globalData.selectedCities = list
    },


    // ---- 输入模式切换 ----
    switchInputMode(e) {
      const mode = e.currentTarget.dataset.mode
      this.setData({ inputMode: mode, isCN: this.data.currentRegion === '国内' })
      if (mode === 'custom' && this.data.countries.length === 0) {
        // 自写路线复用「生成路线」的地区/国家/城市选择器
        this.loadCountries(this.data.currentRegion)
      }
    },

    // 自己写路线：地点选择器回传 城市 + 国家 + 区域
    onPlaceChange(e) {
      const { cities, country, region } = e.detail
      this.setData({ selectedCities: cities, currentCountry: country, currentRegion: region || this.data.currentRegion, isCN: region === '国内' })
      app.globalData.selectedCities = cities
    },

    pickGender(e) {
      this.setData({ genderIndex: Number(e.currentTarget.dataset.i) })
    },

    // ---- 自定义模式 ----
    onCustomTitleInput(e) {
      this.setData({ customTitle: e.detail.value })
    },

    onCustomTextInput(e) {
      this.setData({ customText: e.detail.value })
    },

    chooseCustomImages() {
      const remaining = 9 - this.data.customImages.length
      if (remaining <= 0) {
        wx.showToast({ title: '最多上传9张', icon: 'none' })
        return
      }
      wx.chooseMedia({
        count: remaining,
        mediaType: ['image'],
        sourceType: ['album', 'camera'],
        success: (res) => {
          const files = res.tempFiles || []
          this.uploadCustomImages(files.map(f => f.tempFilePath))
        }
      })
    },

    async uploadCustomImages(paths) {
      if (!paths || paths.length === 0) return
      if (!app.globalData.userInfo) {
        wx.showToast({ title: '请先登录再上传', icon: 'none' })
        return
      }
      this.setData({ customUploading: true })
      wx.showLoading({ title: '上传中...' })
      const uploaded = []
      try {
        for (const p of paths) {
          const res = await api.uploadImage(p)
          if (res && res.url) uploaded.push(res.url)
        }
        this.setData({
          customImages: this.data.customImages.concat(uploaded),
          customImagesDisplay: this.data.customImagesDisplay.concat(uploaded.map(u => api.imageUrl(u)))
        })
      } catch (err) {
        wx.showToast({ title: '图片上传失败', icon: 'none' })
        console.error('上传失败', err)
      } finally {
        wx.hideLoading()
        this.setData({ customUploading: false })
      }
    },

    removeCustomImage(e) {
      const idx = e.currentTarget.dataset.index
      const list = this.data.customImages.slice()
      const disp = this.data.customImagesDisplay.slice()
      list.splice(idx, 1)
      disp.splice(idx, 1)
      this.setData({ customImages: list, customImagesDisplay: disp })
    },

    previewCustomImage(e) {
      const idx = e.currentTarget.dataset.index
      const urls = this.data.customImagesDisplay
      wx.previewImage({ current: urls[idx], urls: urls })
    },

    // ---- 用户资料 ----
    showEditNickname() {
      const ui = this.data.userInfo || {}
      this.setData({ editingNickname: true, newNickname: ui.nickname || '' })
    },

    cancelEditNickname() {
      this.setData({ editingNickname: false })
    },

    syncPublishIdentity() {
      const token = wx.getStorageSync('token') || ''
      if (!this._publishIdentity || this._publishIdentity.token !== token) {
        this._publishIdentity = { token, prefilled: false, edited: false }
        this.setData({ contactWechat: '', contactConsent: false, publishMsg: '', publishOk: false })
      }
      return this._publishIdentity
    },

    // 用当前账号的旅行名片预填；不覆盖用户手工编辑，不预勾选授权。
    async prefillFromCard() {
      const identity = this.syncPublishIdentity()
      if (!identity.token || identity.prefilled || this._publishDetached) return
      identity.prefilled = true
      try {
        const me = await api.getMe()
        if (this._publishDetached || identity !== this.syncPublishIdentity()) return
        if (!me || !(me.success || me.user_id)) return
        const d = this.data
        const patch = {}
        if (!identity.edited && typeof me.wechat_id === 'string') {
          patch.contactWechat = me.wechat_id.trim()
          patch.contactConsent = false
        }
        if (me.budget_level && d.budgetOptions.includes(me.budget_level)) {
          patch.budgetSelected = [me.budget_level]
        }
        if (me.good_at_photo) {
          const i = d.photoOptions.indexOf(me.good_at_photo)
          if (i >= 0) patch.photoIndex = i
        }
        if (me.accommodation_pref) {
          const i = d.accommodationOptions.indexOf(me.accommodation_pref)
          if (i >= 0) patch.accommodationIndex = i
        }
        if (me.travel_pace) {
          const i = d.paceOptions.indexOf(me.travel_pace)
          if (i >= 0) patch.paceIndex = i
        }
        if (Object.keys(patch).length > 0) this.setData(patch)
      } catch (_) {
        identity.prefilled = false
      }
    },

    onNicknameInput(e) {
      this.setData({ newNickname: e.detail.value })
    },

    async saveNickname() {
      const nickname = this.data.newNickname.trim()
      if (!nickname) { wx.showToast({ title: '昵称不能为空', icon: 'none' }); return }
      const token = wx.getStorageSync('token')
      if (!token) { wx.showToast({ title: '请先登录', icon: 'none' }); return }
      try {
        const res = await api.updateProfile({ nickname })
        if (res.success) {
          app.globalData.userInfo.nickname = res.nickname
          this.setData({ userInfo: app.globalData.userInfo, userName: res.nickname, editingNickname: false })
          wx.showToast({ title: '已更新' })
        }
      } catch (e) {
        wx.showToast({ title: '更新失败', icon: 'none' })
      }
    },

    // ---- 国内：本地拼「只有地点、没行程」的路线对象 ----
    buildCitiesOnlyRoute(cities) {
      const list = (cities || []).filter(c => c)
      return {
        route_type: 'cities_only',
        cities: list,
        city_count: list.length,
        total_days: 0,
        itinerary: []
      }
    },

    // ---- 区域/国家/城市 ----
    async selectRegion(e) {
      const region = e.currentTarget.dataset.region
      this.setData({ currentRegion: region, currentCountry: '', cities: [], countries: [], isCN: region === '国内' })
      app.globalData.currentRegion = region
      await this.loadCountries(region)
    },

    async loadCountries(region) {
      console.log('[loadCountries] 开始加载区域:', region)
      try {
        const res = await api.getCountries(region)
        console.log('[loadCountries] 响应:', JSON.stringify(res))
        if (res && res.success && Array.isArray(res.countries)) {
          this.setData({ countries: res.countries })
          console.log('[loadCountries] 设置国家数:', res.countries.length)
        } else {
          console.error('[loadCountries] 响应格式异常:', res)
          this.setData({ countries: [] })
        }
      } catch (err) {
        console.error('[loadCountries] 失败:', err)
        this.setData({ countries: [] })
      }
    },

    selectCountry(e) {
      const country = e.currentTarget.dataset.country
      this.setData({ currentCountry: country })
      this.loadCities(this.data.currentRegion, country)
    },

    async loadCities(region, country) {
      try {
        // 国内一个地区就是一批地点，全部列出让用户自己勾（境外仍取前16）
        const limit = region === '国内' ? 100 : 16
        const res = await api.getCities(region, country, limit)
        if (res.success && Array.isArray(res.cities)) {
          this.setData({ cities: res.cities })
        } else {
          this.setData({ cities: [] })
        }
      } catch (err) {
        console.error('加载城市失败', err)
        this.setData({ cities: [] })
      }
    },

    toggleCity(e) {
      const name = e.currentTarget.dataset.name
      let list = this.data.selectedCities.slice()
      const idx = list.indexOf(name)
      if (idx > -1) {
        list.splice(idx, 1)
      } else {
        list.push(name)
      }
      this.setData({ selectedCities: list })
      app.globalData.selectedCities = list
    },

    clearAllCities() {
      this.setData({ selectedCities: [] })
      app.globalData.selectedCities = []
      app.globalData.generatedRoute = null
    },

    removeCity(e) {
      const name = e.currentTarget.dataset.name
      let list = this.data.selectedCities.filter(c => c !== name)
      this.setData({ selectedCities: list })
      app.globalData.selectedCities = list
    },

    // ---- 手动输入 ----
    onCityInput(e) {
      const val = e.detail.value.trim()
      this.setData({ cityInput: val })
      if (!val) {
        this.setData({ searchResults: [] })
        return
      }
      // 延迟搜索
      clearTimeout(this._searchTimer)
      this._searchTimer = setTimeout(async () => {
        try {
          const res = await api.searchDestinations(val)
          this.setData({ searchResults: Array.isArray(res.suggestions) ? res.suggestions : [] })
        } catch (err) {
          console.error('搜索失败', err)
        }
      }, 300)
    },

    selectSearchSuggestion(e) {
      const item = this.data.searchResults[e.currentTarget.dataset.index]
      if (!item) return
      if (item.type === 'country') {
        // 选国家：切到对应区域并展开该国城市卡片
        this.setData({
          cityInput: '',
          searchResults: [],
          currentRegion: item.region || this.data.currentRegion,
          currentCountry: item.name
        })
        app.globalData.currentRegion = this.data.currentRegion
        if (item.region) this.loadCountries(item.region)
        this.loadCities(item.region || this.data.currentRegion, item.name)
      } else if (this.data.selectedCities.indexOf(item.name) === -1) {
        const list = this.data.selectedCities.concat(item.name)
        this.setData({ selectedCities: list, cityInput: '', searchResults: [] })
        app.globalData.selectedCities = list
      } else {
        this.setData({ cityInput: '', searchResults: [] })
      }
    },

    addManualCity() {
      const name = this.data.cityInput.trim()
      if (name && this.data.selectedCities.indexOf(name) === -1) {
        const list = this.data.selectedCities.concat(name)
        this.setData({ selectedCities: list, cityInput: '', searchResults: [] })
        app.globalData.selectedCities = list
      }
    },

    // ---- 更多偏好折叠 ----
    toggleMorePrefs() {
      this.setData({ showMorePrefs: !this.data.showMorePrefs })
    },

    // ---- 表单 ----
    onInput(e) {
      const field = e.currentTarget.dataset.field
      this.setData({ [field]: e.detail.value })
    },

    onDateChange(e) {
      this.setData({ travelDate: e.detail.value })
      this.updateWinText()
    },

    onPickerChange(e) {
      const field = e.currentTarget.dataset.field
      this.setData({ [field]: parseInt(e.detail.value) })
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

    onContactWechatInput(e) {
      const identity = this.syncPublishIdentity()
      if (!identity.token) return
      identity.edited = true
      this.setData({ contactWechat: e.detail.value, contactConsent: false })
    },

    onContactConsentChange(e) {
      if (!this.syncPublishIdentity().token) return
      this.setData({ contactConsent: e.detail.value.indexOf('consent') !== -1 })
    },

    // ---- 发布 ----
    async publish() {
      const identity = this.syncPublishIdentity()
      const isCurrent = () => !this._publishDetached && identity === this.syncPublishIdentity()
      if (this._publishing) return
      const d = this.data

      // 必须先登录
      if (!identity.token) {
        wx.showModal({
          title: '请先登录',
          content: '登录后才能发布行程，是否去登录？',
          confirmText: '去登录',
          success: (res) => {
            if (res.confirm) {
              wx.navigateTo({ url: '/pages/login/login' })
            }
          }
        })
        return
      }

      // 组成 / 找几个人 必填（性别选填，默认不限）：匹配时双向都要对上
      const male = parseInt(d.userMaleCount || '0'), female = parseInt(d.userFemaleCount || '0')
      const pMin = parseInt(d.peopleMin), pMax = parseInt(d.peopleMax)
      if (d.userMaleCount === '' && d.userFemaleCount === '' || !(male + female >= 1)) {
        wx.showToast({ title: '请填写你们几男几女', icon: 'none' }); return
      }
      if (!(pMin >= 1) || !(pMax >= pMin) || pMax > 20) {
        wx.showToast({ title: '请填写想找几个人（如 1 - 2）', icon: 'none' }); return
      }

      const contactWechat = (d.contactWechat || '').trim()
      if (!contactWechat) {
        wx.showToast({ title: '请填写微信号', icon: 'none' })
        return
      }
      if (d.contactConsent !== true) {
        wx.showToast({ title: '请单独勾选同意微信展示授权', icon: 'none' })
        return
      }

      let route = null
      this._publishing = true
      wx.showLoading({ title: '发布中...' })

      try {
        if (d.inputMode === 'custom') {
          // 自定义模式：不生成路线，直接组装 custom route_json
          if (!d.currentCountry) {
            wx.hideLoading()
            wx.showToast({ title: d.isCN ? '请先选择省份' : '请先选择国家', icon: 'none' })
            return
          }
          // 城市选填：只选了国家也能发（别人搜这个国家或该国任何城市都能匹配到）
          const postCities = d.selectedCities.length ? d.selectedCities : [d.currentCountry]
          // 标题没填就自动起一个，如「2月 大阪·京都 找搭子」
          const customTitle = (d.customTitle || '').trim() ||
            `${Number(d.travelDate.slice(5, 7))}月 ${postCities.slice(0, 3).join('·')} 找搭子`.slice(0, 30)
          const customText = (d.customText || '').trim()
          if (d.customUploading) {
            wx.hideLoading()
            wx.showToast({ title: '图片上传中，请稍候', icon: 'none' })
            return
          }
          route = {
            route_type: 'custom',
            custom_title: customTitle,
            cities: postCities,
            city_count: postCities.length,
            custom_text: customText,
            custom_images: d.customImages,
            region: d.currentRegion,
            country: d.currentCountry,
            description: customTitle
          }

        } else {
          // 智能选城模式：要按城市排行程，至少选一个城市
          if (d.selectedCities.length < 1) {
            wx.hideLoading()
            wx.showToast({ title: d.isCN ? '请至少选择一个地点' : '请至少选择一个城市', icon: 'none' })
            return
          }

          // 国内：同上，直接按勾选顺序打包，不走路线引擎
          if (d.isCN || d.currentRegion === '国内') {
            route = this.buildCitiesOnlyRoute(d.selectedCities)
          } else {
            // 预览过且城市没变：直接用预览的那份，保证发出去的就是你看到的
            if (d.previewRoute && d.previewKey === this.routeKey()) {
              route = d.previewRoute
            } else {
              const routeRes = await api.generateRoute(this.routeParams())
              route = routeRes.route
            }
          }
        }

        if (!isCurrent() || this.data.contactWechat.trim() !== contactWechat || this.data.contactConsent !== true) {
          wx.hideLoading()
          return
        }
        app.globalData.generatedRoute = route

        // 发布 - ✅ 修复: 不传 user_id 和 user_name，后端从 token 自动获取
        const pubRes = await api.publishCompanion({
          contact_wechat: contactWechat,
          contact_consent: true,
          route_json: route,
          travel_date: d.travelDate,
          duration_days: parseInt(d.durationDays) || ((d.inputMode === 'custom' || route.route_type === 'cities_only') ? (route.total_days || null) : (route.total_days || 10)),
          flexibility_days: Math.max(d.flexBefore, d.flexAfter),
          flex_before_days: d.flexBefore,
          flex_after_days: d.flexAfter,
          seeking: {
            people_min: parseInt(d.peopleMin),
            people_max: parseInt(d.peopleMax),
            gender: d.genderOptions[d.genderIndex]
          },
          transport_mode: d.transportOptions[d.transportIndex],
          accommodation: d.accommodationOptions[d.accommodationIndex],
          budget_level: d.budgetSelected.join(','),
          travel_pace: d.paceOptions[d.paceIndex],
          good_at_photo: d.photoOptions[d.photoIndex],
          user_male_count: parseInt(d.userMaleCount || '0'),
          user_female_count: parseInt(d.userFemaleCount || '0')
        })

        if (!pubRes || !pubRes.success) throw new Error(api.errorMessage(pubRes, '发布失败'))
        wx.hideLoading()
        if (!isCurrent()) return
        this.setData({ publishMsg: '发布成功！ID: ' + pubRes.companion_id, publishOk: true, contactConsent: false })

        // 自动搜索匹配的搭子
        try {
          const matchParams = {
            route_json: route,
            travel_date: d.travelDate,
            time_before_days: d.flexBefore,
            time_after_days: d.flexAfter,
            people_min: parseInt(d.peopleMin),
            people_max: parseInt(d.peopleMax),
            gender: d.genderOptions[d.genderIndex],
            transport_mode: d.transportOptions[d.transportIndex],
            accommodation: d.accommodationOptions[d.accommodationIndex],
            budget_level: d.budgetSelected.join(','),
            travel_pace: d.paceOptions[d.paceIndex],
            good_at_photo: d.photoOptions[d.photoIndex],
            user_male_count: parseInt(d.userMaleCount || '0'),
            user_female_count: parseInt(d.userFemaleCount || '0')
          }

          const matchRes = await api.matchCompanions(matchParams)
          if (!isCurrent()) return

          if (matchRes.count > 0) {
            wx.showModal({
              title: '发布成功',
              content: `找到 ${matchRes.count} 个匹配的搭子，是否查看？`,
              confirmText: '查看',
              cancelText: '稍后',
              success: (res) => {
                if (res.confirm) {
                  // 和语音找搭子同一个界面：全屏卡片上下滑
                  const month = d.travelDate ? parseInt(d.travelDate.slice(5, 7)) : null
                  app.globalData.swipe = {
                    text: '', history: [],
                    res: { action: 'show_companions', reply: '', data: { list: matchRes.matches, query: { cities: route.cities || [], travel_month: month } } }
                  }
                  wx.navigateTo({ url: '/pages/buddy-swipe/buddy-swipe' })
                } else {
                  notify.askAfterPublish()
                }
              }
            })
          } else {
            wx.showToast({ title: '发布成功，暂无匹配的搭子', icon: 'none', duration: 2000 })
            setTimeout(() => notify.askAfterPublish(), 1500)
          }
        } catch (matchErr) {
          if (!isCurrent()) return
          console.error('自动匹配失败:', matchErr)
          // 即使匹配失败，也保持发布成功的状态
          wx.showToast({ title: '发布成功', icon: 'success' })
          setTimeout(() => notify.askAfterPublish(), 1500)
        }

      } catch (err) {
        wx.hideLoading()
        if (isCurrent()) this.setData({ publishMsg: '发布失败: ' + api.errorMessage(err, '网络错误'), publishOk: false })
      } finally {
        this._publishing = false
      }
    }
  }
})
