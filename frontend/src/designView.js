export const CUSTOM_PAINT_ID = 'paint_custom'
export const DEFAULT_CUSTOM_COLOR = '#d0d5dd'

export function materialsForRegionType(materials, regionType) {
  return (materials ?? []).filter(
    (material) =>
      Array.isArray(material.allowed_region_types) &&
      material.allowed_region_types.includes(regionType),
  )
}

function normalizeAssignment(item) {
  if (!item || !item.region_id || !item.material_id) return null
  const entry = { region_id: item.region_id, material_id: item.material_id }
  if (item.material_id === CUSTOM_PAINT_ID) {
    entry.color = item.color || DEFAULT_CUSTOM_COLOR
  }
  return entry
}

export function designRenderUrl(photoId, design) {
  if (!design?.render?.updated_at) return null
  return `/api/photos/${photoId}/designs/${design.id}/render?v=${encodeURIComponent(
    design.render.updated_at,
  )}`
}

export function reportAvailability({
  ready,
  design,
  hasScale,
  estimateLoading,
  estimateError,
}) {
  if (!ready) return { available: false, reason: 'Loading saved regions' }
  if (!design) return { available: false, reason: 'Loading designs' }
  if (!hasScale) return { available: false, reason: 'Set the scale first' }
  if (!design.render) return { available: false, reason: 'Render the design first' }
  if (design.render.stale) return { available: false, reason: 'Render again' }
  if (estimateError) return { available: false, reason: 'Fix the estimate first' }
  if (estimateLoading) return { available: false, reason: 'Calculating estimate' }
  return { available: true, reason: null }
}

export function mergeAssistantAssignments(assignments, proposed) {
  const existing = Array.isArray(assignments) ? assignments : []
  const proposedByRegion = new Map()
  for (const item of proposed ?? []) {
    const entry = normalizeAssignment(item)
    if (!entry) continue
    proposedByRegion.set(entry.region_id, entry)
  }
  const merged = []
  const existingIds = new Set()
  for (const item of existing) {
    existingIds.add(item.region_id)
    if (proposedByRegion.has(item.region_id)) {
      merged.push(proposedByRegion.get(item.region_id))
    } else {
      const kept = normalizeAssignment(item)
      if (kept) merged.push(kept)
    }
  }
  for (const [regionId, entry] of proposedByRegion.entries()) {
    if (!existingIds.has(regionId)) {
      merged.push(entry)
    }
  }
  return merged
}

export function applyMaterialToAssignments(assignments, regionId, materialId, color = null) {
  const list = Array.isArray(assignments) ? assignments : []
  const exists = list.some((item) => item.region_id === regionId)
  if (!materialId) {
    return list.filter((item) => item.region_id !== regionId)
  }
  if (exists) {
    return list.map((item) => {
      if (item.region_id !== regionId) return item
      if (materialId === CUSTOM_PAINT_ID) {
        const nextColor =
          color || (item.material_id === CUSTOM_PAINT_ID && item.color) || DEFAULT_CUSTOM_COLOR
        return { ...item, material_id: materialId, color: nextColor }
      }
      const { color: _removedColor, ...rest } = item
      return { ...rest, material_id: materialId }
    })
  }
  const entry = { region_id: regionId, material_id: materialId }
  if (materialId === CUSTOM_PAINT_ID) {
    entry.color = color || DEFAULT_CUSTOM_COLOR
  }
  return [...list, entry]
}
