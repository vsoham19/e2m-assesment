import test from 'node:test'
import assert from 'node:assert/strict'
import { draftToRatesPayload, ratesToDraft } from './rates.js'

function sampleRates() {
  return {
    version: 1,
    currency: 'INR',
    label: 'PLACEHOLDER rates',
    materials: {
      paint_blue_grey: {
        category: 'paint',
        coverage_m2_per_litre: 10,
        coats: 2,
        wastage: 0.1,
        price_per_litre: 450,
        labour_per_sq_ft: 18,
      },
      texture_tile: {
        category: 'tile',
        tile_width_mm: 600,
        tile_height_mm: 600,
        wastage: 0.1,
        price_per_piece: 85,
        labour_per_sq_ft: 60,
      },
      texture_wood: {
        category: 'area',
        wastage: 0.08,
        price_per_sq_ft: 220,
        labour_per_sq_ft: 70,
      },
    },
  }
}

test('rates round-trip through the draft with wastage shown as a percentage', () => {
  const rates = sampleRates()
  const draft = ratesToDraft(rates)

  assert.equal(draft.materials.paint_blue_grey.fields.wastage, '10')
  assert.equal(draft.materials.texture_wood.fields.wastage, '8')
  assert.equal(draft.materials.paint_blue_grey.fields.price_per_litre, '450')

  const { rates: payload, error } = draftToRatesPayload(draft)

  assert.equal(error, undefined)
  assert.deepEqual(payload.materials, rates.materials)
  assert.equal(payload.currency, 'INR')
  assert.equal(payload.label, 'PLACEHOLDER rates')
})

test('the draft payload converts edited values back to numbers', () => {
  const draft = ratesToDraft(sampleRates())
  draft.materials.paint_blue_grey.fields.price_per_litre = '500'
  draft.materials.paint_blue_grey.fields.wastage = '12.5'

  const { rates: payload } = draftToRatesPayload(draft)

  assert.equal(payload.materials.paint_blue_grey.price_per_litre, 500)
  assert.equal(payload.materials.paint_blue_grey.wastage, 0.125)
})

test('empty, negative and non-numeric fields are rejected before saving', () => {
  const emptyDraft = ratesToDraft(sampleRates())
  emptyDraft.materials.texture_tile.fields.price_per_piece = ''
  assert.match(draftToRatesPayload(emptyDraft).error, /value/)

  const negativeDraft = ratesToDraft(sampleRates())
  negativeDraft.materials.texture_wood.fields.labour_per_sq_ft = '-5'
  assert.match(draftToRatesPayload(negativeDraft).error, /negative/)

  const textDraft = ratesToDraft(sampleRates())
  textDraft.materials.paint_blue_grey.fields.coats = 'two'
  assert.match(draftToRatesPayload(textDraft).error, /numbers/)
})
