export function toCents(value) {
  return Math.round(Number((Number(value) * 100).toFixed(4)))
}

export function estimateDisplay(estimate) {
  const categories = new Map()
  const regions = (estimate.regions ?? []).map((line) => {
    const materialCents = toCents(line.material_cost)
    const labourCents = toCents(line.labour_cost)
    const totalCents = materialCents + labourCents
    const bucket = categories.get(line.category) ?? {
      key: line.category,
      materialCents: 0,
      labourCents: 0,
      totalCents: 0,
    }
    bucket.materialCents += materialCents
    bucket.labourCents += labourCents
    bucket.totalCents += totalCents
    categories.set(line.category, bucket)
    return { ...line, materialCents, labourCents, totalCents }
  })
  let grandTotalCents = 0
  for (const bucket of categories.values()) grandTotalCents += bucket.totalCents
  return { regions, categories, grandTotalCents }
}
