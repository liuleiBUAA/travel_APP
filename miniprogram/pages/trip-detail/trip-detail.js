const api = require('../../utils/api')
const safety = require('../../utils/safety')

Page({
  data: {
    loading: true,
    companionId: null,
    detail: null,
    route: null,
    seeking: {},
    preferences: {},
    isLoggedIn: false,
    contact: null,
    contactLoading: false,
    contactError: '',
    detailIsMine: false,
    canSetContact: false,
    ownerWechat: '',
    ownerConsent: false,
    liked: false,
    favorited: false,
    likeCount: 0,
    viewCount: 0,
    teamEditorShow: false,
    posterShow: false
  },

  onLoad(options) {
    const id = options.id || options.companion_id || (options.scene ? decodeURIComponent(options.scene) : '')
    if (!id) {
      wx.showToast({ title: '缺少行程ID', icon: 'none' })
      // 直接打开这个页面时没有上一页，navigateBack 会失败留白屏，改回首页
      setTimeout(() => (getCurrentPages().length > 1 ? wx.navigateBack() : wx.reLaunch({ url: '/pages/home/home' })), 1500)
      return
    }
    this.setData({ companionId: id, isLoggedIn: !!wx.getStorageSync('token') })
    this.loadDetail()
    api.addView(id).catch(() => {})
  },

  goEdit() {
    wx.navigateTo({ url: `/pages/trip-edit/trip-edit?id=${this.data.companionId}` })
  },

  onShow() {
    const app = getApp()
    if (app.globalData.tripEdited && String(app.globalData.tripEdited) === String(this.data.companionId)) {
      app.globalData.tripEdited = null
      this.loadDetail()                       // 从编辑页回来：刷新
      return
    }
    const token = this.syncContactIdentity()
    if (this._detailRequest && this._detailRequest.context !== this._detailContext) { this.loadDetail(); return }
    if (this.data.detail && token) this.loadContact()
  },

  onUnload() {
    this._contactUnloaded = true
    this._contactGeneration = (this._contactGeneration || 0) + 1
  },

  syncContactIdentity() {
    const token = wx.getStorageSync('token') || ''
    const id = this.data.companionId
    if (this._contactToken !== token || this._contactId !== id) {
      this._contactToken = token
      this._contactId = id
      this._contactGeneration = (this._contactGeneration || 0) + 1
      this._detailContext = {}
      // 身份/行程变化时同时移除微信、额度和旧请求的 loading 锁。
      this.setData({ isLoggedIn: !!token, contact: null, contactError: '', contactLoading: false, detailIsMine: false, canSetContact: false, ownerWechat: '', ownerConsent: false })
    }
    return token
  },

  beginContactRequest() {
    const request = { token: this._contactToken, id: this._contactId, generation: (this._contactGeneration || 0) + 1 }
    this._contactGeneration = request.generation
    this.setData({ contactLoading: true, contactError: '' })
    return request
  },

  isCurrentContactRequest(request) {
    if (this._contactUnloaded) return false
    this.syncContactIdentity()
    return request.token === this._contactToken && request.id === this._contactId && request.generation === this._contactGeneration
  },

  openPoster() { this.setData({ posterShow: true }) },
  closePoster() { this.setData({ posterShow: false }) },
  openTeamEditor() { this.setData({ teamEditorShow: true }) },
  closeTeamEditor() { this.setData({ teamEditorShow: false }) },
  onTeamSaved(e) {
    this.setData({ detail: { ...this.data.detail, ...e.detail }, teamEditorShow: false })
  },

  onShareAppMessage() {
    const d = this.data.detail || {}
    const route = this.data.route || {}
    const cities = Array.isArray(route.cities) ? route.cities.join('·') : ''
    const share = {
      title: `${d.user_name || '旅行者'}的${cities}之旅，找搭子中`,
      path: `/pages/trip-detail/trip-detail?id=${this.data.companionId}`
    }
    // 分享卡片用这条行程的封面图（发帖人上传的 > 城市明信片），没有就让微信截当前页面
    if (this.data.shareImage) share.imageUrl = this.data.shareImage
    return share
  },

  onShareTimeline() {
    const route = this.data.route || {}
    const cities = Array.isArray(route.cities) ? route.cities.join('·') : '旅行'
    return { title: `${cities} 找搭子中，一起出发吗？`, query: `id=${this.data.companionId}` }
  },

  async loadDetail() {
    const token = this.syncContactIdentity()
    const request = this._detailRequest = { context: this._detailContext }
    const current = () => {
      if (this._contactUnloaded || request !== this._detailRequest) return false
      this.syncContactIdentity()
      return request.context === this._detailContext
    }
    this.setData({ loading: true })
    try {
      const res = await api.getCompanionDetail(this.data.companionId)
      if (!current()) return
      if (res.success && res.data) {
        const detail = res.data
        const route = detail.route || {}
        const seeking = detail.seeking || {}
        const preferences = detail.preferences || {}
        const isCustom = route.route_type === 'custom'
        const customImagesDisplay = isCustom && Array.isArray(route.custom_images)
          ? route.custom_images.map(u => api.imageUrl(u)) : []
        const shareImage = detail.cover ? api.imageUrl(detail.cover) : ''
        this.setData({
          // 头图：发帖人自己传了图就不再放（下面已经展示），否则放城市明信片
          coverUrl: customImagesDisplay.length ? '' : shareImage, shareImage,
          loading: false, detail, route, isCustom, customImagesDisplay, seeking, preferences,
          detailIsMine: !!token && detail.is_mine === true,
          liked: !!detail.liked_by_me, favorited: !!detail.favorited_by_me, likeCount: detail.like_count || 0, viewCount: detail.view_count || 0
        })
        await this.loadContact()
      } else {
        this.setData({ loading: false })
        wx.showToast({ title: api.errorMessage(res, '获取详情失败'), icon: 'none' })
      }
    } catch (err) {
      if (!current()) return
      wx.showToast({ title: api.errorMessage(err, '加载失败'), icon: 'none' })
      this.setData({ loading: false })
    }
  },

  goAuthorProfile() {
    const author = this.data.detail && this.data.detail.author
    if (!author || !author.user_id) return
    wx.navigateTo({ url: `/pages/user-profile/user-profile?id=${author.user_id}` })
  },

  previewCustomImage(e) {
    const idx = e.currentTarget.dataset.index
    const urls = this.data.customImagesDisplay || []
    if (urls.length === 0) return
    wx.previewImage({ current: urls[idx], urls: urls })
  },

  setContact(result, request) {
    if (!this.isCurrentContactRequest(request)) return
    // 不信任未解锁响应内的微信字段，也不从公开详情/本地缓存获取微信。
    const canSetContact = this.data.detailIsMine && result.available === false
    this.setData({
      contact: {
        available: result.available,
        unlocked: !!result.unlocked,
        wechat_id: result.unlocked ? (result.wechat_id || '') : '',
        contact_remaining: result.contact_remaining,
        contact_limit: result.contact_limit,
        contact_used: result.contact_used
      },
      canSetContact,
      ...(!canSetContact ? { ownerWechat: '', ownerConsent: false } : {}),
      contactError: ''
    })
  },

  async loadContact() {
    if (!this.syncContactIdentity() || this._contactUnloaded || this.data.contactLoading) return
    const request = this.beginContactRequest()
    try {
      const res = await api.getContact(request.id)
      if (!this.isCurrentContactRequest(request)) return
      if (!res || !res.success) throw res || new Error('获取联系方式状态失败')
      this.setContact(res, request)
    } catch (err) {
      if (this.isCurrentContactRequest(request)) this.setData({ contact: null, canSetContact: false, ownerWechat: '', ownerConsent: false, contactError: api.errorMessage(err, '获取联系方式状态失败，请重试') })
    } finally {
      if (this.isCurrentContactRequest(request)) this.setData({ contactLoading: false })
    }
  },

  async onUnlockContact() {
    if (!this.syncContactIdentity()) { this.goLogin(); return }
    if (this._contactUnloaded || this.data.contactLoading) return
    const contact = this.data.contact
    if (!contact) { await this.loadContact(); return }
    if (contact.unlocked) { this.copyWechat(); return }
    if (contact.available === false) return
    if (contact.contact_remaining === 0) { this.goMembership(); return }
    const request = this.beginContactRequest()
    try {
      const res = await api.unlockContact(request.id)
      if (!this.isCurrentContactRequest(request)) return
      if (!res || !res.success) {
        const message = api.errorMessage(res, '查看失败，请重试')
        this.setData({ contactError: message })
        const detail = res && res.detail
        if ((detail && detail.contact_remaining === 0) || /额度不足|次数不足|额度已用完|quota|limit.*(exceed|exhaust)/i.test(message + JSON.stringify(detail || ''))) this.goMembership()
        return
      }
      // 只采用服务端返回的额度；失败/重复点击从不在客户端扣次。
      this.setContact(res, request)
    } catch (err) {
      if (this.isCurrentContactRequest(request)) this.setData({ contactError: api.errorMessage(err, '网络错误，请稍后重试') })
    } finally {
      if (this.isCurrentContactRequest(request)) this.setData({ contactLoading: false })
    }
  },

  copyWechat() {
    if (!this.syncContactIdentity() || this._contactUnloaded) return
    const contact = this.data.contact
    if (!contact || !contact.unlocked || !contact.wechat_id) return
    wx.setClipboardData({ data: contact.wechat_id, success: () => wx.showToast({ title: '微信号已复制', icon: 'success' }) })
  },

  goMembership() {
    wx.navigateTo({ url: '/pages/membership/membership' })
  },

  canEditOwnerContact() {
    return this.syncContactIdentity() && !this._contactUnloaded && this.data.detailIsMine && this.data.canSetContact && !this.data.contactLoading
  },

  onOwnerWechatInput(e) {
    if (this.canEditOwnerContact()) this.setData({ ownerWechat: e.detail.value, ownerConsent: false })
  },

  onOwnerConsentChange(e) {
    if (this.canEditOwnerContact()) this.setData({ ownerConsent: e.detail.value.includes('consent') })
  },

  async onSaveOwnerContact() {
    if (!this.canEditOwnerContact()) return
    const wechat = this.data.ownerWechat.trim()
    if (!wechat || this.data.ownerConsent !== true) {
      this.setData({ contactError: !wechat ? '请填写微信号' : '请勾选同意后再保存' })
      return
    }
    const request = this.beginContactRequest()
    let saved = false
    try {
      const res = await api.updateCompanionContact(request.id, wechat)
      if (!this.isCurrentContactRequest(request)) return
      // 某些运行时可能将不支持的请求方法退回 GET；查询成功不代表保存成功。
      if (res && typeof res.available === 'boolean') throw new Error('未能保存微信，请重试')
      if (!res || res.success !== true) throw res || new Error('保存失败，请重试')
      saved = true
      this.setData({ contact: null, canSetContact: false, ownerWechat: '', ownerConsent: false })
      wx.showToast({ title: '微信已保存', icon: 'success' })
    } catch (err) {
      if (this.isCurrentContactRequest(request)) this.setData({ contactError: api.errorMessage(err, '保存失败，请重试') })
    } finally {
      if (this.isCurrentContactRequest(request)) this.setData({ contactLoading: false })
    }
    if (saved && this.isCurrentContactRequest(request)) await this.loadContact()
  },

  async onToggleLike() {
    if (!wx.getStorageSync('token')) { this.goLogin(); return }
    try {
      const r = await api.toggleLike(this.data.companionId)
      if (r && r.success) this.setData({ liked: r.liked, likeCount: r.like_count })
      else wx.showToast({ title: api.errorMessage(r, '操作失败'), icon: 'none' })
    } catch (err) {
      wx.showToast({ title: api.errorMessage(err, '网络错误'), icon: 'none' })
    }
  },

  openPlaybook(e) {
    wx.navigateTo({ url: `/pages/attraction/attraction?name=${encodeURIComponent(e.currentTarget.dataset.name)}` })
  },

  onReport() { safety.report('companion', this.data.companionId) },

  async onBlock() {
    const d = this.data.detail || {}
    if (await safety.block(d.user_id, d.user_name)) setTimeout(() => wx.navigateBack(), 800)
  },

  async onToggleFavorite() {
    if (!wx.getStorageSync('token')) { this.goLogin(); return }
    try {
      const r = await api.toggleFavorite(this.data.companionId)
      if (r && r.success) {
        this.setData({ favorited: r.favorited })
        wx.showToast({ title: r.favorited ? '已收藏，在「我的」里找' : '已取消收藏', icon: 'none' })
      } else wx.showToast({ title: api.errorMessage(r, '操作失败'), icon: 'none' })
    } catch (err) {
      wx.showToast({ title: api.errorMessage(err, '网络错误'), icon: 'none' })
    }
  },

  goLogin() {
    wx.showModal({
      title: '需要登录', content: '登录后可点赞、收藏路线、按会员额度查看微信', confirmText: '去登录',
      success: res => { if (res.confirm) wx.navigateTo({ url: '/pages/login/login' }) }
    })
  },

  onDelete() {
    wx.showModal({
      title: '删除行程', content: '删除后其他人将无法看到这条找搭子信息，确定删除吗？',
      confirmText: '删除', confirmColor: '#ef4444',
      success: async res => {
        if (!res.confirm) return
        try {
          const r = await api.deleteCompanion(this.data.companionId)
          if (r && r.success) {
            wx.showToast({ title: '已删除', icon: 'success' })
            setTimeout(() => wx.navigateBack(), 1200)
          } else wx.showToast({ title: api.errorMessage(r, '删除失败'), icon: 'none' })
        } catch (err) {
          wx.showToast({ title: api.errorMessage(err, '网络错误'), icon: 'none' })
        }
      }
    })
  }
})
