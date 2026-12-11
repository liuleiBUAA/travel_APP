// 运营数据看板（只有 ADMIN_USER_IDS 里的人能进）：搜得到率、发帖、交换微信、回访率 + 处理意见箱
const api = require('../../utils/api')

const pct = v => (v === null || v === undefined) ? '—' : Math.round(v * 100) + '%'

Page({
  data: { days: 7, s: null, view: {}, feedback: [], loading: true, error: '' },

  onLoad() { this.load() },
  onPullDownRefresh() { this.load().then(() => wx.stopPullDownRefresh()) },

  switchDays(e) {
    this.setData({ days: Number(e.currentTarget.dataset.d) })
    this.load()
  },

  async load() {
    this.setData({ loading: true, error: '' })
    try {
      const [s, fb] = await Promise.all([api.adminStats(this.data.days), api.listFeedback()])
      const k = s.search.by_kind
      this.setData({
        s, loading: false,
        feedback: ((fb && fb.data) || []).filter(x => x.status !== 'done'),
        view: {
          hitRate: pct(s.search.hit_rate),
          returnRate: pct(s.users.return_rate),
          kinds: [
            { name: '关键词搜', ...k.search }, { name: '按路线匹配', ...k.match }, { name: '语音找搭子', ...k.voice_find },
          ].map(x => ({ ...x, rate: x.total ? Math.round(x.hit / x.total * 100) + '%' : '—' })),
        },
      })
    } catch (e) {
      this.setData({ loading: false, error: api.errorMessage(e, '加载失败（不是管理员？）') })
    }
  },

  markDone(e) {
    const { id, name } = e.currentTarget.dataset
    wx.showModal({
      title: '标记已加上', editable: true, placeholderText: `回复（选填）：已加上${name || ''}`,
      success: async r => {
        if (!r.confirm) return
        await api.updateFeedback(id, { status: 'done', reply: r.content || '' })
        wx.showToast({ title: '已标记', icon: 'success' })
        this.load()
      },
    })
  },
})
