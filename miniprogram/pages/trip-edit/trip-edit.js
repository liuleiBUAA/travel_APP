// 编辑自己发布的行程：日期、天数、城市（自己写路线才能改）、标题和一句话、组成、想找几人、性别、更多偏好
const api = require('../../utils/api')

const GENDERS = ['不限', '男', '女', '情侣']
const OPTS = {
  transport: ['不限', '公共交通为主', '自驾为主', '混合'],
  accommodation: ['不限', '可拼房', '各住各的'],
  pace: ['不限', '特种兵', '适中', '慢悠悠'],
  photo: ['不限', '一般', '擅长', '大师']
}

Page({
  data: { loading: true, saving: false, GENDERS, OPTS, today: '', isCustom: false, f: {} },

  async onLoad(options) {
    this.id = options.id
    const t = new Date()
    this.setData({ today: `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}` })
    try {
      const res = await api.getCompanionDetail(this.id)
      const d = res.data || {}
      if (!d.is_mine) {
        wx.showToast({ title: '只能编辑自己的行程', icon: 'none' })
        return setTimeout(() => wx.navigateBack(), 800)
      }
      const r = d.route || {}, s = d.seeking || {}
      this.setData({
        loading: false,
        isCustom: r.route_type === 'custom',
        f: {
          travel_date: d.travel_date, duration_days: String(d.duration_days || ''),
          flex_before_days: d.flex_before_days == null ? 3 : d.flex_before_days, flex_after_days: d.flex_after_days == null ? 3 : d.flex_after_days,
          cities: r.cities || [], country: r.country || '',
          custom_title: r.custom_title || '', custom_text: r.custom_text || '',
          user_male_count: String(d.user_male_count || 0), user_female_count: String(d.user_female_count || 0),
          people_min: String(s.people_min || 1), people_max: String(s.people_max || 2),
          genderIndex: Math.max(0, GENDERS.indexOf(s.gender || '不限')),
          transportIndex: Math.max(0, OPTS.transport.indexOf(d.transport_mode)),
          accommodationIndex: Math.max(0, OPTS.accommodation.indexOf(d.accommodation)),
          paceIndex: Math.max(0, OPTS.pace.indexOf(d.travel_pace)),
          photoIndex: Math.max(0, OPTS.photo.indexOf(d.good_at_photo))
        }
      })
    } catch (_) {
      this.setData({ loading: false })
      wx.showToast({ title: '加载失败', icon: 'none' })
    }
  },

  set(key, val) { this.setData({ [`f.${key}`]: val }) },
  onInput(e) { this.set(e.currentTarget.dataset.k, e.detail.value) },
  onDate(e) { this.set('travel_date', e.detail.value) },
  onSlider(e) { this.set(e.currentTarget.dataset.k, e.detail.value) },
  onPick(e) { this.set(e.currentTarget.dataset.k, Number(e.detail.value)) },
  pickGender(e) { this.set('genderIndex', Number(e.currentTarget.dataset.i)) },
  onPlaceChange(e) {
    const { cities, country } = e.detail
    this.setData({ 'f.cities': cities.length ? cities : (country ? [country] : []), 'f.country': country || this.data.f.country })
  },

  async save() {
    const f = this.data.f
    const male = parseInt(f.user_male_count || '0'), female = parseInt(f.user_female_count || '0')
    const pmin = parseInt(f.people_min), pmax = parseInt(f.people_max)
    if (!(male + female >= 1)) return wx.showToast({ title: '请填写你们几男几女', icon: 'none' })
    if (!(pmin >= 1 && pmax >= pmin)) return wx.showToast({ title: '想找几个人：最少不能大于最多', icon: 'none' })
    if (this.data.isCustom && !f.custom_title.trim()) return wx.showToast({ title: '标题不能为空', icon: 'none' })
    const body = {
      travel_date: f.travel_date, flex_before_days: Number(f.flex_before_days), flex_after_days: Number(f.flex_after_days),
      user_male_count: male, user_female_count: female, people_min: pmin, people_max: pmax,
      gender: GENDERS[f.genderIndex],
      transport_mode: OPTS.transport[f.transportIndex], accommodation: OPTS.accommodation[f.accommodationIndex],
      travel_pace: OPTS.pace[f.paceIndex], good_at_photo: OPTS.photo[f.photoIndex]
    }
    if (f.duration_days) body.duration_days = parseInt(f.duration_days)
    if (this.data.isCustom) Object.assign(body, { cities: f.cities, country: f.country, custom_title: f.custom_title, custom_text: f.custom_text })
    this.setData({ saving: true })
    try {
      const res = await api.editCompanion(this.id, body)
      if (res && res.success) {
        getApp().globalData.tripEdited = this.id      // 详情页回来时刷新
        wx.showToast({ title: '已保存', icon: 'success' })
        setTimeout(() => wx.navigateBack(), 600)
      } else {
        wx.showToast({ title: api.errorMessage(res, '保存失败'), icon: 'none' })
      }
    } catch (_) {
      wx.showToast({ title: '网络不太好，再试一次', icon: 'none' })
    } finally {
      this.setData({ saving: false })
    }
  }
})
