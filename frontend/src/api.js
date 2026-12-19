import { normalizeApiBaseUrl, withApiBase } from './apiBase.js'
import { USER_ID_HEADER, getOrCreateUserId } from './userId.js'

const currentUserId = getOrCreateUserId()
const API_BASE_URL = normalizeApiBaseUrl(import.meta.env.VITE_API_BASE_URL)

function withUserIdHeaders(extraHeaders) {
  const headers = new Headers(extraHeaders || {})
  headers.set(USER_ID_HEADER, currentUserId)
  return headers
}

async function errorDetail(response, fallback) {
  try {
    const body = await response.json()
    if (body && typeof body.detail === 'string') return body.detail
  } catch {
    // Fall through to the generic message when the body is not JSON.
  }
  return fallback
}

async function request(url, options = {}) {
  const { headers: extraHeaders, ...rest } = options
  const response = await fetch(withApiBase(url, API_BASE_URL), {
    ...rest,
    headers: withUserIdHeaders(extraHeaders),
  })
  let body = null
  try {
    body = await response.json()
  } catch {
    body = null
  }
  if (!response.ok) {
    const detail =
      body && typeof body.detail === 'string'
        ? body.detail
        : 'Something went wrong. Please try again.'
    throw new Error(detail)
  }
  return body
}

export async function fetchAuthenticatedBlob(url) {
  const response = await fetch(withApiBase(url, API_BASE_URL), {
    headers: withUserIdHeaders(),
  })
  if (!response.ok) {
    throw new Error(await errorDetail(response, 'Could not load the file. Please try again.'))
  }
  return response.blob()
}

export function listPhotos() {
  return request('/api/photos')
}

export function uploadPhoto(file) {
  const form = new FormData()
  form.append('file', file)
  return request('/api/photos', { method: 'POST', body: form })
}

export function saveScale(photoId, scale) {
  return request(`/api/photos/${photoId}/scale`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(scale),
  })
}

export function listRegions(photoId) {
  return request(`/api/photos/${photoId}/regions`)
}

export function createRegion(photoId, region) {
  return request(`/api/photos/${photoId}/regions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(region),
  })
}

export function deleteRegion(photoId, regionId) {
  return request(`/api/photos/${photoId}/regions/${regionId}`, { method: 'DELETE' })
}

export function updateRegion(photoId, regionId, points) {
  return request(`/api/photos/${photoId}/regions/${regionId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ points }),
  })
}

export function detectRegions(photoId) {
  return request(`/api/photos/${photoId}/detect-regions`, { method: 'POST' })
}

export function askAssistant(photoId, text) {
  return request(`/api/photos/${photoId}/assistant`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text }),
  })
}

export function listMaterials() {
  return request('/api/materials')
}

export function materialTextureUrl(materialId) {
  return `/api/materials/${materialId}/texture`
}

export function listDesigns(photoId) {
  return request(`/api/photos/${photoId}/designs`)
}

export function createDesign(photoId, options = {}) {
  return request(`/api/photos/${photoId}/designs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(options),
  })
}

export function updateDesign(photoId, designId, changes) {
  return request(`/api/photos/${photoId}/designs/${designId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(changes),
  })
}

export function deleteDesign(photoId, designId) {
  return request(`/api/photos/${photoId}/designs/${designId}`, { method: 'DELETE' })
}

export function renderDesign(photoId, designId) {
  return request(`/api/photos/${photoId}/designs/${designId}/render`, { method: 'POST' })
}

export function getDesignEstimate(photoId, designId) {
  return request(`/api/photos/${photoId}/designs/${designId}/estimate`)
}

export function getRates() {
  return request('/api/rates')
}

export function saveRates(rates) {
  return request('/api/rates', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(rates),
  })
}

export async function downloadDesignReport(photoId, designId) {
  const reportUrl = withApiBase(
    `/api/photos/${photoId}/designs/${designId}/report`,
    API_BASE_URL,
  )
  const response = await fetch(reportUrl, {
    headers: withUserIdHeaders(),
  })
  if (!response.ok) {
    throw new Error(await errorDetail(response, 'Could not create the report.'))
  }
  const blob = await response.blob()
  return {
    blob,
    filename: `renovation-report-${photoId.slice(0, 8)}-${designId.slice(0, 8)}.pdf`,
  }
}
