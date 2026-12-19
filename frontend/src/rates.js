export function rateFieldKeys(category) {
  if (category === 'paint') {
    return ['coverage_m2_per_litre', 'coats', 'wastage', 'price_per_litre', 'labour_per_sq_ft']
  }
  if (category === 'tile') {
    return ['tile_width_mm', 'tile_height_mm', 'wastage', 'price_per_piece', 'labour_per_sq_ft']
  }
  return ['wastage', 'price_per_sq_ft', 'labour_per_sq_ft']
}

export function ratesToDraft(rates) {
  const materials = {}
  for (const [materialId, rate] of Object.entries(rates.materials)) {
    const fields = {}
    for (const key of rateFieldKeys(rate.category)) {
      const value = rate[key]
      fields[key] = key === 'wastage' ? String(Number((value * 100).toFixed(4))) : String(value)
    }
    materials[materialId] = { category: rate.category, fields }
  }
  return { currency: rates.currency, label: rates.label ?? '', materials }
}

export function draftToRatesPayload(draft) {
  const materials = {}
  for (const [materialId, entry] of Object.entries(draft.materials)) {
    const rate = { category: entry.category }
    for (const key of rateFieldKeys(entry.category)) {
      const raw = entry.fields[key]
      if (raw === undefined || String(raw).trim() === '') {
        return { error: `Enter a value for every rate field (${materialId}).` }
      }
      const value = Number(raw)
      if (!Number.isFinite(value)) {
        return { error: `Rates must be numbers (${materialId}).` }
      }
      if (value < 0) {
        return { error: `Rates must not be negative (${materialId}).` }
      }
      rate[key] = key === 'wastage' ? value / 100 : value
    }
    materials[materialId] = rate
  }
  return { rates: { currency: draft.currency, label: draft.label, materials } }
}
