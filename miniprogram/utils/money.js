// 金额展示：无小数位币种（与后端 ledger_service.ZERO_DECIMAL 一致）显示整数，其余两位小数
const ZERO_DECIMAL = ['JPY', 'KRW', 'ISK', 'VND', 'CLP']

function fmt(value, currency) {
  const n = Number(value) || 0
  return ZERO_DECIMAL.indexOf(currency) >= 0 ? String(Math.round(n)) : n.toFixed(2)
}

module.exports = { fmt }
