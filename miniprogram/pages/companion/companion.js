Page({
  data: {
    // 'publish' = 发布路线，'search' = 搜搭子
    tab: 'publish'
  },

  // 首页两个入口（搜搭子/发布路线）通过 globalData 指定打开哪个页签（switchTab 不能带参数）
  onShow() {
    const app = getApp()
    const want = app.globalData.companionTab
    if (want) {
      app.globalData.companionTab = null
      if (want !== this.data.tab) this.setData({ tab: want })
    }
  },

  switchTab(e) {
    const tab = e.currentTarget.dataset.tab
    if (tab !== this.data.tab) {
      this.setData({ tab })
    }
  }
})
