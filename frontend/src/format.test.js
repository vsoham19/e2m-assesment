import test from 'node:test'
import assert from 'node:assert/strict'
import { formatMoney, formatNumber } from './format.js'

test('money is shown in INR with two decimals and en-IN grouping', () => {
  assert.equal(formatMoney(7640.4637), '₹7,640.46')
  assert.equal(formatMoney(1336.5), '₹1,336.50')
  assert.equal(formatMoney(0), '₹0.00')
})

test('numbers are displayed with two decimals by default', () => {
  assert.equal(formatNumber(145.31265), '145.31')
  assert.equal(formatNumber(2.9700000000000006), '2.97')
  assert.equal(formatNumber(4), '4.00')
})

test('integer quantities are displayed without decimals', () => {
  assert.equal(formatNumber(13, 0), '13')
})
