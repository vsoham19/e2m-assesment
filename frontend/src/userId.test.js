import test from 'node:test'
import assert from 'node:assert/strict'
import {
  USER_ID_STORAGE_KEY,
  createUserId,
  getOrCreateUserId,
} from './userId.js'

function memoryStorage(initial = {}) {
  const values = new Map(Object.entries(initial))
  return {
    getItem(key) {
      return values.has(key) ? values.get(key) : null
    },
    setItem(key, value) {
      values.set(key, String(value))
    },
  }
}

test('a missing user id is created once and kept in browser storage', () => {
  const storage = memoryStorage()
  let calls = 0
  const options = {
    randomUUID: () => {
      calls += 1
      return 'id-from-random-uuid'
    },
  }

  const first = getOrCreateUserId(storage, options)
  assert.equal(first, 'id-from-random-uuid')
  assert.equal(storage.getItem(USER_ID_STORAGE_KEY), first)

  // Reload: a new call reads the stored id and does not generate another one.
  const afterReload = getOrCreateUserId(storage, options)
  assert.equal(afterReload, first)
  assert.equal(calls, 1)
})

test('an existing stored user id is reused and empty values are replaced', () => {
  const existing = memoryStorage({ [USER_ID_STORAGE_KEY]: 'stored-user-id' })
  assert.equal(getOrCreateUserId(existing, { randomUUID: () => 'new-id' }), 'stored-user-id')

  const blank = memoryStorage({ [USER_ID_STORAGE_KEY]: '   ' })
  assert.equal(getOrCreateUserId(blank, { randomUUID: () => 'replacement-id' }), 'replacement-id')
  assert.equal(blank.getItem(USER_ID_STORAGE_KEY), 'replacement-id')
})

test('fallback generator works without crypto.randomUUID', () => {
  const id = createUserId({ randomUUID: null, now: () => 1700000000000, random: () => 0.5 })
  assert.match(id, /^user-[a-z0-9]+-[a-z0-9]+$/)
  const other = createUserId({
    randomUUID: null,
    now: () => 1700000000000,
    random: () => 0.75,
  })
  assert.notEqual(id, other)

  const fallback = createUserId({ randomUUID: () => '' })
  assert.match(fallback, /^user-/)
})

test('storage failures do not break user id creation', () => {
  const broken = {
    getItem() {
      throw new Error('blocked')
    },
    setItem() {
      throw new Error('blocked')
    },
  }
  const id = getOrCreateUserId(broken, { randomUUID: () => 'ephemeral-id' })
  assert.equal(id, 'ephemeral-id')
  assert.equal(getOrCreateUserId(null, { randomUUID: () => 'no-storage-id' }), 'no-storage-id')
})
