import test from 'node:test'
import assert from 'node:assert/strict'
import { FLOW_STEPS, flowGuide } from './flow.js'

test('guided flow lists the five steps in order', () => {
  assert.deepEqual(
    FLOW_STEPS.map((step) => step.label),
    ['Upload', 'Scale', 'Regions', 'Design', 'Estimate'],
  )
})

test('current step follows the furthest incomplete step', () => {
  const upload = flowGuide()
  assert.equal(upload.step.id, 'upload')
  assert.equal(upload.index, 0)
  assert.match(upload.hint, /upload a photo/i)

  const scale = flowGuide({ hasPhoto: true })
  assert.equal(scale.step.id, 'scale')
  assert.equal(scale.index, 1)
  assert.match(scale.hint, /door/i)
  assert.match(scale.hint, /save/i)

  const loadingRegions = flowGuide({ hasPhoto: true, scaleSaved: true })
  assert.equal(loadingRegions.step.id, 'regions')
  assert.match(loadingRegions.hint, /loading/i)

  const emptyRegions = flowGuide({
    hasPhoto: true,
    scaleSaved: true,
    regionsLoaded: true,
    regionCount: 0,
  })
  assert.equal(emptyRegions.step.id, 'regions')
  assert.match(emptyRegions.hint, /detect regions/i)

  const design = flowGuide({
    hasPhoto: true,
    scaleSaved: true,
    regionsLoaded: true,
    regionCount: 2,
    assignmentCount: 0,
  })
  assert.equal(design.step.id, 'design')
  assert.equal(design.index, 3)
  assert.match(design.hint, /materials/i)
  assert.match(design.hint, /assistant/i)

  const estimate = flowGuide({
    hasPhoto: true,
    scaleSaved: true,
    regionsLoaded: true,
    regionCount: 2,
    assignmentCount: 1,
  })
  assert.equal(estimate.step.id, 'estimate')
  assert.equal(estimate.index, 4)
  assert.match(estimate.hint, /estimate/i)
  assert.match(estimate.hint, /render/i)
  assert.match(estimate.hint, /download/i)
})
