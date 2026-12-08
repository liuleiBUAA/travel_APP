// 出发时间区间：出发日往前 before 天、往后 after 天，返回「1月27日~2月6日」
function windowText(dateStr, before, after) {
  if (!dateStr) return ''
  const d = new Date(dateStr.replace(/-/g, '/'))
  const f = (n) => { const x = new Date(d.getTime() + n * 86400000); return `${x.getMonth() + 1}月${x.getDate()}日` }
  return `${f(-before)}~${f(after)}`
}

module.exports = { windowText }
