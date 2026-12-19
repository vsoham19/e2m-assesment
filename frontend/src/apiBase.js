export function normalizeApiBaseUrl(value) {
  return String(value ?? '')
    .trim()
    .replace(/\/+$/, '')
}

export function withApiBase(url, baseUrl = '') {
  if (!url || typeof url !== 'string') return url
  if (/^[a-z][a-z0-9+.-]*:/i.test(url)) return url
  const base = normalizeApiBaseUrl(baseUrl)
  if (!base) return url
  return `${base}${url.startsWith('/') ? url : `/${url}`}`
}
