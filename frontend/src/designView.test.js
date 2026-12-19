import test from 'node:test'
import assert from 'node:assert/strict'
import {
  CUSTOM_PAINT_ID,
  DEFAULT_CUSTOM_COLOR,
  applyMaterialToAssignments,
  designRenderUrl,
  materialsForRegionType,
  mergeAssistantAssignments,
  reportAvailability,
} from './designView.js'
import { regionDisplayLabels } from './regionTypes.js'

const designA = {
  id: 'design-a',
  name: 'Design 1',
  render: { updated_at: '2026-12-19T10:00:00+00:00', duration_ms: 900, stale: false },
}
const designB = {
  id: 'design-b',
  name: 'Charcoal option',
  render: { updated_at: '2026-12-19T10:05:00+00:00', duration_ms: 800, stale: false },
}

test('each design resolves to its own render URL', () => {
  assert.equal(
    designRenderUrl('photo-1', designA),
    '/api/photos/photo-1/designs/design-a/render?v=2026-12-19T10%3A00%3A00%2B00%3A00',
  )
  assert.equal(
    designRenderUrl('photo-1', designB),
    '/api/photos/photo-1/designs/design-b/render?v=2026-12-19T10%3A05%3A00%2B00%3A00',
  )
  assert.notEqual(designRenderUrl('photo-1', designA), designRenderUrl('photo-1', designB))
  assert.equal(designRenderUrl('photo-1', { id: 'x', render: null }), null)
  assert.equal(designRenderUrl('photo-1', null), null)
})

test('report availability follows the selected design state', () => {
  const base = {
    ready: true,
    design: designA,
    hasScale: true,
    estimateLoading: false,
    estimateError: null,
  }

  assert.deepEqual(reportAvailability(base), { available: true, reason: null })
  assert.equal(reportAvailability({ ...base, ready: false }).reason, 'Loading saved regions')
  assert.equal(reportAvailability({ ...base, design: null }).reason, 'Loading designs')
  assert.equal(reportAvailability({ ...base, hasScale: false }).reason, 'Set the scale first')
  assert.equal(
    reportAvailability({ ...base, design: { ...designA, render: null } }).reason,
    'Render the design first',
  )
  assert.equal(
    reportAvailability({
      ...base,
      design: { ...designA, render: { ...designA.render, stale: true } },
    }).reason,
    'Render again',
  )
  assert.equal(
    reportAvailability({ ...base, estimateError: 'boom' }).reason,
    'Fix the estimate first',
  )
  assert.equal(
    reportAvailability({ ...base, estimateLoading: true }).reason,
    'Calculating estimate',
  )

  const staleA = { ...designA, render: { ...designA.render, stale: true } }
  assert.equal(reportAvailability({ ...base, design: staleA }).available, false)
  assert.equal(reportAvailability({ ...base, design: designB }).available, true)
})

test('material edits apply only to the targeted region without mutating the input', () => {
  const original = [{ region_id: 'r1', material_id: 'paint_sage' }]

  const added = applyMaterialToAssignments(original, 'r2', 'texture_tile')
  assert.deepEqual(added, [
    { region_id: 'r1', material_id: 'paint_sage' },
    { region_id: 'r2', material_id: 'texture_tile' },
  ])
  assert.deepEqual(original, [{ region_id: 'r1', material_id: 'paint_sage' }])

  const replaced = applyMaterialToAssignments(added, 'r1', 'paint_sand')
  assert.deepEqual(replaced, [
    { region_id: 'r1', material_id: 'paint_sand' },
    { region_id: 'r2', material_id: 'texture_tile' },
  ])

  const removed = applyMaterialToAssignments(replaced, 'r1', '')
  assert.deepEqual(removed, [{ region_id: 'r2', material_id: 'texture_tile' }])
})

test('assistant apply sets proposed regions, leaves other regions and appends new ones', () => {
  const existing = [
    { region_id: 'door-1', material_id: 'paint_charcoal' },
    { region_id: 'wall-1', material_id: 'paint_sage' },
  ]
  const proposed = [
    { region_id: 'wall-1', material_id: 'paint_warm_white' },
    { region_id: 'gate-1', material_id: 'paint_charcoal' },
  ]

  const merged = mergeAssistantAssignments(existing, proposed)

  assert.deepEqual(merged, [
    { region_id: 'door-1', material_id: 'paint_charcoal' },
    { region_id: 'wall-1', material_id: 'paint_warm_white' },
    { region_id: 'gate-1', material_id: 'paint_charcoal' },
  ])
  assert.deepEqual(existing, [
    { region_id: 'door-1', material_id: 'paint_charcoal' },
    { region_id: 'wall-1', material_id: 'paint_sage' },
  ])
  assert.equal(new Set(merged.map((item) => item.region_id)).size, merged.length)
})

test('assistant apply handles empty existing assignments and empty proposals', () => {
  assert.deepEqual(
    mergeAssistantAssignments([], [{ region_id: 'r1', material_id: 'paint_sage' }]),
    [{ region_id: 'r1', material_id: 'paint_sage' }],
  )
  assert.deepEqual(
    mergeAssistantAssignments([{ region_id: 'r1', material_id: 'paint_sage' }], []),
    [{ region_id: 'r1', material_id: 'paint_sage' }],
  )
})

test('assistant apply keeps one assignment per region when a proposal repeats a region', () => {
  const merged = mergeAssistantAssignments([], [
    { region_id: 'wall-1', material_id: 'paint_sage' },
    { region_id: 'wall-1', material_id: 'paint_sand' },
  ])

  assert.deepEqual(merged, [{ region_id: 'wall-1', material_id: 'paint_sand' }])
})

test('material dropdown options are filtered by the region type allowed list', () => {
  const noWindow = ['wall', 'door', 'balcony', 'pillar', 'parapet', 'gate', 'roof_edge', 'other']
  const catalog = [
    { id: 'paint_sage', name: 'Sage Green', category: 'paint', allowed_region_types: noWindow },
    { id: 'paint_custom', name: 'Custom colour', category: 'paint', custom: true, allowed_region_types: noWindow },
    { id: 'texture_stone', name: 'Stone Cladding', category: 'texture', allowed_region_types: ['wall', 'pillar', 'parapet', 'balcony', 'roof_edge'] },
    { id: 'texture_wood', name: 'Wood Panels', category: 'texture', allowed_region_types: ['balcony', 'door', 'gate'] },
    { id: 'texture_brick', name: 'Brick', category: 'texture', allowed_region_types: ['wall', 'pillar', 'parapet', 'roof_edge'] },
    { id: 'legacy_without_rules', name: 'Legacy', category: 'texture' },
  ]
  const idsFor = (regionType) => materialsForRegionType(catalog, regionType).map((item) => item.id)

  assert.deepEqual(idsFor('wall'), ['paint_sage', 'paint_custom', 'texture_stone', 'texture_brick'])
  assert.deepEqual(idsFor('window'), [])
  assert.deepEqual(idsFor('door'), ['paint_sage', 'paint_custom', 'texture_wood'])
  assert.deepEqual(idsFor('gate'), ['paint_sage', 'paint_custom', 'texture_wood'])
  assert.deepEqual(idsFor('balcony'), ['paint_sage', 'paint_custom', 'texture_stone', 'texture_wood'])
  assert.deepEqual(idsFor('pillar'), ['paint_sage', 'paint_custom', 'texture_stone', 'texture_brick'])
  assert.deepEqual(idsFor('other'), ['paint_sage', 'paint_custom'])
  assert.deepEqual(materialsForRegionType(catalog, 'unknown-type'), [])
  assert.deepEqual(materialsForRegionType(null, 'wall'), [])
  assert.equal(materialsForRegionType(catalog, 'wall')[0], catalog[0])
})

test('custom paint colour is added, updated, preserved and removed on material edits', () => {
  const original = [{ region_id: 'r1', material_id: 'paint_sage' }]

  const custom = applyMaterialToAssignments(original, 'r1', CUSTOM_PAINT_ID)
  assert.deepEqual(custom, [
    { region_id: 'r1', material_id: 'paint_custom', color: DEFAULT_CUSTOM_COLOR },
  ])
  assert.deepEqual(original, [{ region_id: 'r1', material_id: 'paint_sage' }])

  const coloured = applyMaterialToAssignments(custom, 'r1', CUSTOM_PAINT_ID, '#a1b2c3')
  assert.deepEqual(coloured, [
    { region_id: 'r1', material_id: 'paint_custom', color: '#a1b2c3' },
  ])
  assert.deepEqual(applyMaterialToAssignments(coloured, 'r1', CUSTOM_PAINT_ID), coloured)

  const fixed = applyMaterialToAssignments(coloured, 'r1', 'paint_sand')
  assert.deepEqual(fixed, [{ region_id: 'r1', material_id: 'paint_sand' }])
  assert.equal('color' in fixed[0], false)

  const added = applyMaterialToAssignments(fixed, 'r2', CUSTOM_PAINT_ID, '#00ff00')
  assert.deepEqual(added, [
    { region_id: 'r1', material_id: 'paint_sand' },
    { region_id: 'r2', material_id: 'paint_custom', color: '#00ff00' },
  ])
  assert.deepEqual(applyMaterialToAssignments(added, 'r2', ''), [
    { region_id: 'r1', material_id: 'paint_sand' },
  ])

  const stray = applyMaterialToAssignments([], 'r1', 'paint_sage', '#123456')
  assert.deepEqual(stray, [{ region_id: 'r1', material_id: 'paint_sage' }])
  assert.equal('color' in stray[0], false)
})

test('assistant apply carries custom colours only for the custom paint material', () => {
  const existing = [
    { region_id: 'door-1', material_id: 'paint_custom', color: '#112233' },
    { region_id: 'wall-1', material_id: 'paint_sage' },
    { region_id: 'gate-1', material_id: 'paint_custom', color: '#445566' },
  ]
  const proposed = [
    { region_id: 'wall-1', material_id: 'paint_custom', color: '#A1B2C3' },
    { region_id: 'gate-1', material_id: 'paint_charcoal' },
    { region_id: 'balcony-1', material_id: 'texture_wood' },
  ]

  const merged = mergeAssistantAssignments(existing, proposed)

  assert.deepEqual(merged, [
    { region_id: 'door-1', material_id: 'paint_custom', color: '#112233' },
    { region_id: 'wall-1', material_id: 'paint_custom', color: '#A1B2C3' },
    { region_id: 'gate-1', material_id: 'paint_charcoal' },
    { region_id: 'balcony-1', material_id: 'texture_wood' },
  ])
  assert.equal('color' in merged[2], false)
  assert.equal('color' in merged[3], false)
  assert.deepEqual(existing[0], {
    region_id: 'door-1',
    material_id: 'paint_custom',
    color: '#112233',
  })
})

test('assistant apply defaults missing custom colours and ignores colours on fixed materials', () => {
  const merged = mergeAssistantAssignments(
    [{ region_id: 'r1', material_id: 'paint_custom' }],
    [
      { region_id: 'r2', material_id: 'paint_custom' },
      { region_id: 'r3', material_id: 'paint_sage', color: '#abcdef' },
    ],
  )

  assert.deepEqual(merged, [
    { region_id: 'r1', material_id: 'paint_custom', color: DEFAULT_CUSTOM_COLOR },
    { region_id: 'r2', material_id: 'paint_custom', color: DEFAULT_CUSTOM_COLOR },
    { region_id: 'r3', material_id: 'paint_sage' },
  ])

  const repeated = mergeAssistantAssignments([], [
    { region_id: 'wall-1', material_id: 'paint_sage' },
    { region_id: 'wall-1', material_id: 'paint_custom', color: '#010203' },
  ])
  assert.deepEqual(repeated, [
    { region_id: 'wall-1', material_id: 'paint_custom', color: '#010203' },
  ])
})

test('region display labels number each type in creation order', () => {
  const labels = regionDisplayLabels([
    { id: 'w1', type: 'wall' },
    { id: 'g1', type: 'gate' },
    { id: 'w2', type: 'wall' },
    { id: 'win1', type: 'window' },
  ])

  assert.deepEqual(labels, {
    w1: 'Wall 1',
    g1: 'Gate 1',
    w2: 'Wall 2',
    win1: 'Window 1',
  })
})
