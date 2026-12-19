export const USER_ID_STORAGE_KEY = 'house-renovation.user-id'
export const USER_ID_HEADER = 'X-User-Id'

export function createUserId({ randomUUID, now = Date.now, random = Math.random } = {}) {
  const generator =
    randomUUID === undefined
      ? globalThis.crypto?.randomUUID?.bind(globalThis.crypto)
      : randomUUID
  if (typeof generator === 'function') {
    const value = generator()
    if (typeof value === 'string' && value.trim()) return value
  }
  const timePart = Math.max(0, Math.floor(now())).toString(36)
  const randomPart = Math.floor(random() * 1e12)
    .toString(36)
    .padStart(8, '0')
  return `user-${timePart}-${randomPart}`
}

export function getOrCreateUserId(
  storage = typeof window !== 'undefined' ? window.localStorage : null,
  options = {},
) {
  try {
    const existing = storage?.getItem(USER_ID_STORAGE_KEY)
    if (typeof existing === 'string' && existing.trim()) return existing
  } catch {
    // Storage can be unavailable; fall through and use an in-memory id.
  }
  const created = createUserId(options)
  try {
    storage?.setItem(USER_ID_STORAGE_KEY, created)
  } catch {
    // Keep the in-memory id for this page when storage is unavailable.
  }
  return created
}
