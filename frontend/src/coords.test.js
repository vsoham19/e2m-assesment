import test from 'node:test'
import assert from 'node:assert/strict'
import { clientToImage } from './coords.js'

test('converts a click on a scaled-down image to original pixel coordinates', () => {
  const rect = { left: 100, top: 50, width: 800, height: 600 }

  assert.deepEqual(clientToImage(300, 200, rect, 1600, 1200), { x: 400, y: 300 })
})

test('returns the same original pixels after the window is resized', () => {
  const desktop = { left: 100, top: 50, width: 800, height: 600 }
  const mobile = { left: 12, top: 30, width: 300, height: 225 }

  const fromDesktop = clientToImage(
    desktop.left + 0.25 * desktop.width,
    desktop.top + 0.5 * desktop.height,
    desktop,
    1600,
    1200,
  )
  const fromMobile = clientToImage(
    mobile.left + 0.25 * mobile.width,
    mobile.top + 0.5 * mobile.height,
    mobile,
    1600,
    1200,
  )

  assert.deepEqual(fromDesktop, { x: 400, y: 600 })
  assert.deepEqual(fromMobile, { x: 400, y: 600 })
})

test('scales correctly for a portrait photo', () => {
  const rect = { left: 0, top: 0, width: 300, height: 600 }

  assert.deepEqual(clientToImage(150, 450, rect, 1200, 2400), { x: 600, y: 1800 })
})

test('clamps clicks outside the image bounds', () => {
  const rect = { left: 100, top: 50, width: 800, height: 600 }

  assert.deepEqual(clientToImage(50, 20, rect, 1600, 1200), { x: 0, y: 0 })
  assert.deepEqual(clientToImage(1000, 700, rect, 1600, 1200), { x: 1600, y: 1200 })
})

test('returns the origin when the element has no size', () => {
  const rect = { left: 0, top: 0, width: 0, height: 0 }

  assert.deepEqual(clientToImage(10, 10, rect, 1600, 1200), { x: 0, y: 0 })
})
