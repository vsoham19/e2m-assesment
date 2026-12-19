export const REGION_TYPES = [
  { value: 'wall', label: 'Wall', color: '#1d4ed8' },
  { value: 'window', label: 'Window', color: '#0e7490' },
  { value: 'door', label: 'Door', color: '#6d28d9' },
  { value: 'balcony', label: 'Balcony', color: '#be185d' },
  { value: 'pillar', label: 'Pillar', color: '#b45309' },
  { value: 'parapet', label: 'Parapet', color: '#4d7c0f' },
  { value: 'gate', label: 'Gate', color: '#475569' },
  { value: 'roof_edge', label: 'Roof edge', color: '#b91c1c' },
  { value: 'other', label: 'Other', color: '#52525b' },
]

export const PROPOSAL_COLOUR = '#ff3ea5'

const FALLBACK = { value: 'other', label: 'Other', color: '#52525b' }

export function regionTypeMeta(value) {
  return REGION_TYPES.find((type) => type.value === value) ?? FALLBACK
}

export function regionDisplayLabels(regions) {
  const counters = {}
  const labels = {}
  for (const region of regions ?? []) {
    const type = region.type ?? 'other'
    counters[type] = (counters[type] || 0) + 1
    labels[region.id] = `${regionTypeMeta(type).label} ${counters[type]}`
  }
  return labels
}
