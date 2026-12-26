// API配置
// 开发环境: http://localhost:8000/api
// 生产环境: https://awesometravelpartner.cn/api
const BASE_URL = 'https://awesometravelpartner.cn/api'

function getToken() {
  return wx.getStorageSync('token') || ''
}

// 登录态过期（换过服务器密钥、太久没打开）时静默重新登录：wx.login 不用用户点，拿到新 token 后把原请求再发一次。
// 同一时间只登一次，其他等着的请求共用结果。
let reloginPromise = null
function silentRelogin() {
  if (reloginPromise) return reloginPromise
  reloginPromise = new Promise(resolve => {
    wx.login({
      success: r => {
        if (!r.code) return resolve(false)
        wx.request({
          url: BASE_URL + '/auth/wx-login', method: 'POST', data: { code: r.code },
          header: { 'Content-Type': 'application/json' },
          success: res => {
            const d = res.data || {}
            if (res.statusCode === 200 && d.token) {
              wx.setStorageSync('token', d.token)
              try { getApp().globalData.userInfo = d } catch (e) {}
              return resolve(true)
            }
            resolve(false)
          },
          fail: () => resolve(false)
        })
      },
      fail: () => resolve(false)
    })
  }).then(ok => { reloginPromise = null; return ok })
  return reloginPromise
}

// 自动登录也没成功：弹一次框请用户登录（几秒内多个请求失败只弹一次）
let lastPrompt = 0
function promptLogin(content) {
  if (Date.now() - lastPrompt < 5000) return
  lastPrompt = Date.now()
  wx.showModal({
    title: '请先登录', content: content || '登录已过期，登录一下就能继续',
    confirmText: '去登录', cancelText: '稍后',
    success: r => { if (r.confirm) wx.navigateTo({ url: '/pages/login/login' }) }
  })
}

function request(url, method, data, retried) {
  return new Promise((resolve, reject) => {
    const token = getToken()
    // 不记录请求/响应正文或登录凭证，避免微信等私密信息进入控制台日志。
    console.log('[API请求]', method || 'GET', url)
    wx.request({
      url: BASE_URL + url,
      method: method || 'GET',
      data: data,
      header: {
        'Content-Type': 'application/json',
        ...(token ? { 'Authorization': token } : {})
      },
      success(res) {
        console.log('[API响应]', url, '状态:', res.statusCode)
        if (res.statusCode === 401 && token && !retried) {
          wx.removeStorageSync('token')
          return silentRelogin().then(ok => {
            if (ok) return resolve(request(url, method, data, true))
            promptLogin()
            resolve(res.data)
          })
        }
        resolve(res.data)
      },
      fail(err) {
        console.error('[API失败]', url, err.errMsg || JSON.stringify(err))
        reject(err)
      }
    })
  })
}

// 很少变的数据（经典路线）存在手机本地，有效期内再打开直接用，不走网络
const CACHE_TTL = 24 * 3600 * 1000
function cachedRequest(url) {
  const key = 'cache:' + url
  const hit = wx.getStorageSync(key)
  if (hit && Date.now() - hit.t < CACHE_TTL) return Promise.resolve(hit.data)
  return request(url).then(data => {
    if (data && data.success) {
      try { wx.setStorageSync(key, { t: Date.now(), data }) } catch (e) { /* 本地存储满了就不缓存 */ }
    }
    return data
  })
}

// 后端返回的图片路径是 /api/static/... 的相对路径，拼上域名
const ORIGIN = BASE_URL.replace(/\/api$/, '')
function imageUrl(path) {
  if (!path) return ''
  return path.indexOf('http') === 0 ? path : ORIGIN + path
}

// 上传图片：wx.uploadFile 走 multipart，返回 { success, url, filename }
function uploadImage(filePath) {
  return new Promise((resolve, reject) => {
    const token = getToken()
    wx.uploadFile({
      url: BASE_URL + '/upload/image',
      filePath: filePath,
      name: 'file',
      header: {
        ...(token ? { 'Authorization': token } : {})
      },
      success(res) {
        try {
          const data = typeof res.data === 'string' ? JSON.parse(res.data) : res.data
          if (res.statusCode === 200 && data && data.success) {
            resolve(data)
          } else {
            reject(new Error((data && data.detail) || '上传失败'))
          }
        } catch (e) {
          reject(new Error('上传返回解析失败'))
        }
      },
      fail(err) {
        console.error('[上传失败]', err.errMsg || JSON.stringify(err))
        reject(err)
      }
    })
  })
}

module.exports = {
  imageUrl,
  promptLogin,
  qrcodeUrl(companionId) {
    return `${BASE_URL}/companions/${companionId}/qrcode`
  },
  uploadImage,
  // 认证
  wxLogin(code, nickname, avatarUrl) {
    return request('/auth/wx-login', 'POST', { code, nickname, avatar_url: avatarUrl })
  },
  getMe() {
    // ✅ 修复: 使用header传token,不用query参数
    return request('/auth/me')
  },
  updateProfile(data) {
    // ✅ 修复: token从storage自动获取,不用参数传递
    // data 可含: nickname/gender/avatar_url + 名片字段 bio/budget_level/good_at_photo/accommodation_pref/driving/tags
    return request('/auth/update-profile', 'POST', data)
  },
  getUserProfile(userId) {
    return request(`/users/${userId}/profile`)
  },
  // 目的地
  getCountries(region) {
    return request(`/destinations/countries?region=${encodeURIComponent(region)}`)
  },
  getCities(region, country, limit) {
    return request(`/destinations/cities?region=${encodeURIComponent(region)}&country=${encodeURIComponent(country)}&limit=${limit || 16}`)
  },
  searchDestinations(q) {
    return request(`/destinations/search?q=${encodeURIComponent(q)}`)
  },
  getAttractionPlaybook(name) {
    return request(`/attractions/playbook?name=${encodeURIComponent(name)}`)
  },
  searchAttractions(q) {
    return request(`/attractions/search?q=${encodeURIComponent(q)}`)
  },
  // 路线
  generateRoute(data) {
    return request('/routes/generate', 'POST', data)
  },
  // 搭子
  publishCompanion(data) {
    return request('/companions/publish', 'POST', data)
  },
  matchCompanions(data) {
    return request('/companions/match', 'POST', data)
  },
  listCompanions(limit) {
    return request(`/companions/list?limit=${limit || 20}`)
  },
  // 全球地名库：选国家 / 某国热门城市 / 输入补全（country 限定在该国）
  placeCountries(q) {
    return request(`/places/countries?q=${encodeURIComponent(q || '')}`)
  },
  placeHot(country) {
    return request(`/places/hot?country=${encodeURIComponent(country)}`)
  },
  placeResolve(names) {
    return request(`/places/resolve?names=${encodeURIComponent(names.join(','))}`)
  },
  placeSuggest(q, country) {
    return request(`/places/suggest?q=${encodeURIComponent(q)}&country=${encodeURIComponent(country || '')}`)
  },
  // 意见箱 / 留言板
  listFeedback(kind) {
    return request(`/feedback${kind ? '?kind=' + kind : ''}`)
  },
  createFeedback(data) {
    return request('/feedback', 'POST', data)
  },
  voteFeedback(id) {
    return request(`/feedback/${id}/vote`, 'POST')
  },
  updateFeedback(id, data) {
    return request(`/feedback/${id}`, 'PUT', data)
  },
  getClassicRoutes() {
    return cachedRequest('/classic-routes')
  },
  getClassicRoute(id) {
    return cachedRequest(`/classic-routes/${encodeURIComponent(id)}`)
  },
  listHotCompanions(limit) {
    return request(`/companions/list?sort=hot&limit=${limit || 30}`)
  },
  getMyCompanions(limit) {
    // ✅ 修复: 不传user_id,后端从token中解析
    return request(`/companions/my?limit=${limit || 20}`)
  },
  // opts: { dateCenter: 'YYYY-MM-DD', before: 最多提前天数, after: 最多推后天数 }；后端默认只返回还缺人的
  searchCompanions(keyword, limit, opts) {
    const o = opts || {}
    const dateQ = o.dateCenter ? `&date_center=${o.dateCenter}&date_before=${o.before}&date_after=${o.after}` : ''
    // 精准条件：没填的不传
    const f = o.filters || {}
    const fq = Object.keys(f).filter(k => f[k] !== '' && f[k] !== null && f[k] !== undefined)
      .map(k => `&${k}=${encodeURIComponent(f[k])}`).join('')
    return request(`/companions/search?keyword=${encodeURIComponent(keyword || '')}&limit=${limit || 20}${dateQ}${fq}`)
  },
  getCompanionDetail(id) {
    return request(`/companions/${id}`)
  },
  // 发帖人改自己的行程（只传要改的字段）
  editCompanion(id, data) {
    return request(`/companions/${id}`, 'PUT', data)
  },
  deleteCompanion(id) {
    return request(`/companions/${id}`, 'DELETE')
  },
  // 联系方式由服务端验证授权和额度，客户端不预扣次数
  getContact(companionId) {
    return request(`/companions/${companionId}/contact`)
  },
  unlockContact(companionId) {
    return request(`/companions/${companionId}/contact`, 'POST', {})
  },
  updateCompanionContact(companionId, contactWechat) {
    return request(`/companions/${companionId}/contact`, 'PUT', { contact_wechat: contactWechat, contact_consent: true })
  },
  // 组队人数：队长手动改（男/女已有人数、目标总人数、是否手动成团）
  updateHeadcount(companionId, data) {
    return request(`/companions/${companionId}/headcount`, 'PUT', data)
  },
  // AA 记账本
  getCurrencies() {
    return request('/fx/currencies')
  },
  getFxRate(src, dst) {
    return request(`/fx/rate?src=${src}&dst=${dst}`)
  },
  // 建账本不用选币种：第一笔账的币种自动作为记账基准，结算时可随时换币种看
  createLedger(name) {
    return request('/ledgers', 'POST', { name })
  },
  getMyLedgers() {
    return request('/ledgers')
  },
  joinLedger(inviteCode) {
    return request('/ledgers/join', 'POST', { invite_code: inviteCode })
  },
  getLedger(id, currency) {
    return request(`/ledgers/${id}${currency ? '?currency=' + currency : ''}`)
  },
  addExpense(ledgerId, data) {
    return request(`/ledgers/${ledgerId}/expenses`, 'POST', data)
  },
  deleteExpense(ledgerId, expenseId) {
    return request(`/ledgers/${ledgerId}/expenses/${expenseId}`, 'DELETE')
  },
  // 举报 / 拉黑
  createReport(data) {
    return request('/reports', 'POST', data)
  },
  blockUser(userId) {
    return request(`/blocks/${userId}`, 'POST', {})
  },
  unblockUser(userId) {
    return request(`/blocks/${userId}`, 'DELETE')
  },
  getBlocks() {
    return request('/blocks')
  },
  // 订阅消息
  getNotifyConfig() {
    return request('/notify/config')
  },
  notifySubscribe() {
    return request('/notify/subscribe', 'POST', {})
  },
  getMembership() {
    return request('/membership')
  },
  errorMessage(error, fallback) {
    const value = error && (error.detail !== undefined ? error.detail : error)
    if (typeof value === 'string') return value || fallback || '操作失败'
    if (Array.isArray(value)) return value.map(item => module.exports.errorMessage(item, fallback)).join('；')
    if (value && typeof value === 'object') {
      const message = value.message || value.msg || value.errMsg || value.error
      if (message) return module.exports.errorMessage(message, fallback)
      if (value.detail) return module.exports.errorMessage(value.detail, fallback)
      if (Object.keys(value).length) return JSON.stringify(value)
    }
    return fallback || '网络错误，请稍后重试'
  },
  addView(companionId) {
    return request(`/companions/${companionId}/view`, 'POST', {})
  },
  toggleFavorite(companionId) {
    return request(`/companions/${companionId}/favorite`, 'POST', {})
  },
  getFavoriteDetail(companionId) {
    return request(`/favorites/${companionId}`)
  },
  getFavorites() {
    return request('/favorites')
  },
  toggleLike(companionId) {
    return request(`/companions/${companionId}/like`, 'POST', {})
  },
  // 语音助手：传整段对话历史，后端判意图+分发
  voiceAssistant(messages) {
    return request('/voice/assistant', 'POST', { messages })
  }
}
