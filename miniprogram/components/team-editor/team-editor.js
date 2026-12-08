const api = require('../../utils/api')

// 队长改人数的底部弹层。trip-detail 和 my-trips 共用。
Component({
  options: { styleIsolation: 'apply-shared' },
  properties: {
    show: { type: Boolean, value: false },
    companionId: { type: null, value: '' },
    trip: { type: Object, value: {} }
  },
  data: { male: 0, female: 1, size: 2, formed: false, saving: false },
  observers: {
    show(v) {
      if (!v) return
      const t = this.data.trip || {}
      this.setData({
        male: t.user_male_count || 0,
        female: t.user_female_count || 0,
        size: t.team_size || 2,
        formed: !!t.manual_formed
      })
    }
  },
  methods: {
    step(e) {
      const { key, delta } = e.currentTarget.dataset
      const next = Math.max(0, Math.min(20, this.data[key] + Number(delta)))
      const patch = { [key]: next }
      // 已有人数加上去时，目标人数至少跟上
      const cur = (key === 'male' ? next : this.data.male) + (key === 'female' ? next : this.data.female)
      if (key !== 'size' && cur > this.data.size) patch.size = cur
      if (key === 'size' && next < this.data.male + this.data.female) return
      this.setData(patch)
    },
    toggleFormed() { this.setData({ formed: !this.data.formed }) },
    close() { this.triggerEvent('close') },
    noop() {},
    async save() {
      const { male, female, size, formed } = this.data
      if (male + female < 1) return wx.showToast({ title: '已有人数至少 1 人', icon: 'none' })
      this.setData({ saving: true })
      try {
        const res = await api.updateHeadcount(this.data.companionId, {
          male_count: male, female_count: female, team_size: size, formed
        })
        if (res && res.success) {
          wx.showToast({ title: '已更新', icon: 'success' })
          this.triggerEvent('saved', { ...res.data, user_male_count: male, user_female_count: female, current_people: `${male}男${female}女` })
        } else {
          wx.showToast({ title: api.errorMessage(res, '保存失败'), icon: 'none' })
        }
      } catch (err) {
        wx.showToast({ title: '网络错误', icon: 'none' })
      } finally {
        this.setData({ saving: false })
      }
    }
  }
})
