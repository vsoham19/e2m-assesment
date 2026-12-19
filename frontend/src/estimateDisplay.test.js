import test from 'node:test'
import assert from 'node:assert/strict'
import { estimateDisplay, toCents } from './estimateDisplay.js'
import { formatMoney } from './format.js'

function workedEstimate() {
  return {
    regions: [
      {
        region_id: 'wall',
        category: 'paint',
        material_cost: 1336.5000000000002,
        labour_cost: 2615.6277,
        total: 3952.1277,
      },
      {
        region_id: 'terrace',
        category: 'tile',
        material_cost: 1105,
        labour_cost: 2583.336,
        total: 3688.336,
      },
    ],
    grand_total: { total: 7640.4637 },
  }
}

test('worked example uses the sum-of-rounded-lines rounding rule (grand total 7640.47)', () => {
  const display = estimateDisplay(workedEstimate())

  const [paint, tile] = display.regions
  assert.equal(paint.materialCents, 133650)
  assert.equal(paint.labourCents, 261563)
  assert.equal(paint.totalCents, 395213)
  assert.equal(tile.materialCents, 110500)
  assert.equal(tile.labourCents, 258334)
  assert.equal(tile.totalCents, 368834)

  assert.equal(display.categories.get('paint').totalCents, 395213)
  assert.equal(display.categories.get('tile').totalCents, 368834)
  assert.equal(display.grandTotalCents, 764047)
  assert.equal(formatMoney(display.grandTotalCents / 100), '₹7,640.47')
  assert.equal(formatMoney(paint.totalCents / 100), '₹3,952.13')
  assert.equal(formatMoney(tile.totalCents / 100), '₹3,688.34')
})

test('line totals and group totals add up exactly in cents', () => {
  const estimate = {
    regions: [
      { region_id: 'a', category: 'paint', material_cost: 10.004, labour_cost: 20.004, total: 30.008 },
      { region_id: 'b', category: 'paint', material_cost: 10.004, labour_cost: 20.004, total: 30.008 },
      { region_id: 'c', category: 'area', material_cost: 0.005, labour_cost: 0.005, total: 0.01 },
    ],
    grand_total: { total: 60.026 },
  }

  const display = estimateDisplay(estimate)

  assert.equal(display.regions[0].totalCents, 3000)
  assert.equal(display.regions[1].totalCents, 3000)
  assert.equal(display.regions[2].materialCents, 1)
  assert.equal(display.regions[2].labourCents, 1)
  assert.equal(display.regions[2].totalCents, 2)
  assert.equal(display.categories.get('paint').totalCents, 6000)
  assert.equal(display.categories.get('area').totalCents, 2)
  assert.equal(display.grandTotalCents, 6002)
  assert.equal(formatMoney(display.grandTotalCents / 100), '₹60.02')
  assert.equal(formatMoney(60.026), '₹60.03')
})

test('toCents rounds half up on common floating point cases', () => {
  assert.equal(toCents(1.005), 101)
  assert.equal(toCents(2.675), 268)
  assert.equal(toCents(0), 0)
  assert.equal(toCents(1336.5000000000002), 133650)
})

test('empty estimate has zero totals', () => {
  const display = estimateDisplay({ regions: [] })
  assert.deepEqual(display.regions, [])
  assert.equal(display.categories.size, 0)
  assert.equal(display.grandTotalCents, 0)
})
