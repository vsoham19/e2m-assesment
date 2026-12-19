const AMOUNT_FORMAT = new Intl.NumberFormat('en-IN', {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

export function formatMoney(value, currency = 'INR') {
  const symbol = currency === 'INR' ? '₹' : `${currency} `
  return `${symbol}${AMOUNT_FORMAT.format(Number(value))}`
}

export function formatNumber(value, digits = 2) {
  return Number(value).toLocaleString('en-IN', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  })
}
