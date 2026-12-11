const api = require('../../utils/api')

// 分享海报：画路线 + 天数 + 出发日期 + 「还缺 N 人」+ 小程序码，可保存到相册发小红书/朋友圈
const W = 300
const H = 500

function wrap(ctx, text, maxW, maxLines) {
  const lines = []
  let line = ''
  for (const ch of String(text || '')) {
    if (ctx.measureText(line + ch).width > maxW) {
      lines.push(line)
      line = ch
      if (lines.length === maxLines) break
    } else {
      line += ch
    }
  }
  if (lines.length < maxLines && line) lines.push(line)
  else if (lines.length === maxLines && line) lines[maxLines - 1] = lines[maxLines - 1].slice(0, -1) + '…'
  return lines
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath()
  ctx.moveTo(x + r, y)
  ctx.arcTo(x + w, y, x + w, y + h, r)
  ctx.arcTo(x + w, y + h, x, y + h, r)
  ctx.arcTo(x, y + h, x, y, r)
  ctx.arcTo(x, y, x + w, y, r)
  ctx.closePath()
}

Component({
  options: { styleIsolation: 'apply-shared' },
  properties: {
    show: { type: Boolean, value: false },
    detail: { type: Object, value: {} },
    route: { type: Object, value: {} }
  },
  data: { drawing: false, saving: false },
  observers: {
    show(v) { if (v) wx.nextTick(() => this.draw()) }
  },
  methods: {
    close() { this.triggerEvent('close') },
    noop() {},

    loadImage(canvas, url) {
      return new Promise(resolve => {
        wx.downloadFile({
          url,
          success: (r) => {
            if (r.statusCode !== 200) return resolve(null)
            const img = canvas.createImage()
            img.onload = () => resolve(img)
            img.onerror = () => resolve(null)
            img.src = r.tempFilePath
          },
          fail: () => resolve(null)
        })
      })
    },

    loadQr(canvas) {
      return new Promise(resolve => {
        wx.downloadFile({
          url: api.qrcodeUrl(this.data.detail.companion_id),
          success: (r) => {
            if (r.statusCode !== 200) return resolve(null)
            const img = canvas.createImage()
            img.onload = () => resolve(img)
            img.onerror = () => resolve(null)
            img.src = r.tempFilePath
          },
          fail: () => resolve(null)
        })
      })
    },

    draw() {
      this.setData({ drawing: true })
      this.createSelectorQuery().select('#poster').fields({ node: true, size: true }).exec(async (res) => {
        const canvas = res && res[0] && res[0].node
        if (!canvas) return this.setData({ drawing: false })
        const dpr = 3
        canvas.width = W * dpr
        canvas.height = H * dpr
        const ctx = canvas.getContext('2d')
        ctx.scale(dpr, dpr)
        const d = this.data.detail || {}
        const route = this.data.route || {}
        const cities = Array.isArray(route.cities) ? route.cities : []

        // 背景：上半是这条行程的封面照片（城市明信片 / 发帖人上传的），没有照片才用青蓝渐变
        const g = ctx.createLinearGradient(0, 0, W, 260)
        g.addColorStop(0, '#13c2c2')
        g.addColorStop(1, '#1677ff')
        ctx.fillStyle = g
        ctx.fillRect(0, 0, W, H)
        const cover = d.cover ? await this.loadImage(canvas, api.imageUrl(d.cover)) : null
        if (cover) {
          const ch = 300, s = Math.max(W / cover.width, ch / cover.height)
          const sw = W / s, sh = ch / s
          ctx.drawImage(cover, (cover.width - sw) / 2, (cover.height - sh) / 2, sw, sh, 0, 0, W, ch)
          const shade = ctx.createLinearGradient(0, 0, 0, ch)
          shade.addColorStop(0, 'rgba(0,0,0,0.45)')
          shade.addColorStop(0.6, 'rgba(0,0,0,0.15)')
          shade.addColorStop(1, 'rgba(0,0,0,0.35)')
          ctx.fillStyle = shade
          ctx.fillRect(0, 0, W, ch)
        }
        ctx.fillStyle = 'rgba(255,255,255,0.85)'
        ctx.font = '12px sans-serif'
        ctx.fillText('找搭子 · 结伴出境游', 24, 34)

        ctx.fillStyle = '#ffffff'
        ctx.font = 'bold 22px sans-serif'
        const title = route.custom_title || cities.join(' → ')
        let y = 76
        wrap(ctx, title, W - 48, 3).forEach(l => { ctx.fillText(l, 24, y); y += 30 })
        if (route.custom_title && cities.length) {
          ctx.font = '13px sans-serif'
          wrap(ctx, '📍 ' + cities.join(' · '), W - 48, 2).forEach(l => { ctx.fillText(l, 24, y); y += 20 })
        }

        // 白卡片：日期/天数/人数
        const cardY = Math.max(y + 12, 190)
        ctx.fillStyle = '#ffffff'
        roundRect(ctx, 16, cardY, W - 32, H - cardY - 16, 14)
        ctx.fill()

        ctx.fillStyle = '#1f2a30'
        ctx.font = 'bold 15px sans-serif'
        ctx.fillText(`${d.travel_date || ''} 出发`, 32, cardY + 34)
        ctx.fillStyle = '#5b6b73'
        ctx.font = '13px sans-serif'
        const days = route.route_type === 'custom' ? '' : `${d.duration_days || ''}天 · `
        ctx.fillText(`${days}已有 ${d.current_count || 1}/${d.team_size || 2} 人`, 32, cardY + 58)

        // 状态标签
        const recruiting = d.team_status === 'recruiting'
        const tag = recruiting ? `还缺 ${d.missing_count} 人` : (d.team_status_text || '')
        ctx.font = 'bold 14px sans-serif'
        const tw = ctx.measureText(tag).width + 24
        ctx.fillStyle = recruiting ? '#fff3ea' : '#e6f6fa'
        roundRect(ctx, 32, cardY + 74, tw, 28, 14)
        ctx.fill()
        ctx.fillStyle = recruiting ? '#ff8a3d' : '#0ea5c6'
        ctx.fillText(tag, 44, cardY + 93)

        ctx.fillStyle = '#94a3ab'
        ctx.font = '12px sans-serif'
        ctx.fillText(`by ${d.user_name || '旅行者'}`, 32, cardY + 126)

        // 小程序码
        const qr = await this.loadQr(canvas)
        const qs = 92
        const qx = W - 32 - qs
        const qy = H - 32 - qs - 18
        if (qr) {
          ctx.drawImage(qr, qx, qy, qs, qs)
          ctx.fillStyle = '#94a3ab'
          ctx.font = '11px sans-serif'
          ctx.fillText('长按识别 查看行程', qx - 4, qy + qs + 16)
        }
        ctx.fillStyle = '#1f2a30'
        ctx.font = 'bold 14px sans-serif'
        ctx.fillText(recruiting ? '一起去吗？' : '路线可参考', 32, qy + 40)
        ctx.fillStyle = '#5b6b73'
        ctx.font = '12px sans-serif'
        ctx.fillText(qr ? '扫码看完整路线' : '微信搜小程序查看', 32, qy + 62)

        this._canvas = canvas
        this.setData({ drawing: false })
      })
    },

    save() {
      if (!this._canvas) return
      this.setData({ saving: true })
      wx.canvasToTempFilePath({
        canvas: this._canvas,
        success: (r) => {
          wx.saveImageToPhotosAlbum({
            filePath: r.tempFilePath,
            success: () => wx.showToast({ title: '已保存到相册', icon: 'success' }),
            fail: (err) => {
              if (/auth|deny/i.test(err.errMsg || '')) {
                wx.showModal({
                  title: '需要相册权限', content: '请在设置里允许保存到相册', confirmText: '去设置',
                  success: (m) => { if (m.confirm) wx.openSetting() }
                })
              }
            },
            complete: () => this.setData({ saving: false })
          })
        },
        fail: () => {
          this.setData({ saving: false })
          wx.showToast({ title: '生成图片失败', icon: 'none' })
        }
      }, this)
    }
  }
})
