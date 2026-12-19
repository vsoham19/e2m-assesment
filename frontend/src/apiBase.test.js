import test from 'node:test'
import assert from 'node:assert/strict'
import { normalizeApiBaseUrl, withApiBase } from './apiBase.js'

test('API base URL normalizes whitespace and trailing slashes', () => {
  assert.equal(normalizeApiBaseUrl('  https://api.example.com///  '), 'https://api.example.com')
  assert.equal(normalizeApiBaseUrl('http://127.0.0.1:8000/'), 'http://127.0.0.1:8000')
  assert.equal(normalizeApiBaseUrl(''), '')
  assert.equal(normalizeApiBaseUrl(undefined), '')
})

test('API calls default to relative paths for the local proxy', () => {
  assert.equal(withApiBase('/api/photos'), '/api/photos')
  assert.equal(withApiBase('/api/photos', ''), '/api/photos')
  assert.equal(withApiBase('/api/photos', '   '), '/api/photos')
  assert.equal(withApiBase('api/photos', ''), 'api/photos')
})

test('API calls use the configured backend only', () => {
  assert.equal(
    withApiBase('/api/photos', 'https://backend.onrender.com/'),
    'https://backend.onrender.com/api/photos',
  )
  assert.equal(
    withApiBase('/api/photos/p1/designs/d1/render?v=2026', 'http://127.0.0.1:8043'),
    'http://127.0.0.1:8043/api/photos/p1/designs/d1/render?v=2026',
  )
  assert.equal(
    withApiBase('api/photos', 'https://backend.onrender.com'),
    'https://backend.onrender.com/api/photos',
  )
})

test('blob, data and absolute URLs are left unchanged', () => {
  assert.equal(withApiBase('blob:http://localhost/abc', 'https://backend.example'), 'blob:http://localhost/abc')
  assert.equal(withApiBase('data:image/png;base64,abc', 'https://backend.example'), 'data:image/png;base64,abc')
  assert.equal(
    withApiBase('https://other.example/api/photos', 'https://backend.example'),
    'https://other.example/api/photos',
  )
})
