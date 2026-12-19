import { useEffect, useState } from 'react'
import {
  downloadDesignReport,
  getDesignEstimate,
  getRates,
  saveRates,
} from './api.js'
import { reportAvailability } from './designView.js'
import { estimateDisplay } from './estimateDisplay.js'
import { formatMoney, formatNumber } from './format.js'
import { draftToRatesPayload, ratesToDraft, rateFieldKeys } from './rates.js'
import { regionTypeMeta } from './regionTypes.js'
import StatusNotice from './StatusNotice.jsx'

const FIELD_LABELS = {
  coverage_m2_per_litre: 'Coverage (sq m/L)',
  coats: 'Coats',
  wastage: 'Wastage (%)',
  price_per_litre: 'Price (₹/L)',
  price_per_piece: 'Price (₹/piece)',
  price_per_sq_ft: 'Price (₹/sq ft)',
  labour_per_sq_ft: 'Labour (₹/sq ft)',
  tile_width_mm: 'Tile width (mm)',
  tile_height_mm: 'Tile height (mm)',
}

const CATEGORY_LABELS = {
  paint: 'Paint',
  tile: 'Tile',
  area: 'Stone & wood (per sq ft)',
}

const CATEGORY_ORDER = ['paint', 'tile', 'area']
const EMPTY_ASSIGNMENTS = []

export default function EstimatePanel({ photo, regions, design, materials, ready }) {
  const [estimate, setEstimate] = useState(null)
  const [estimateError, setEstimateError] = useState(null)
  const [estimateLoading, setEstimateLoading] = useState(false)
  const [refreshToken, setRefreshToken] = useState(0)

  const [rates, setRates] = useState(null)
  const [draft, setDraft] = useState(null)
  const [ratesError, setRatesError] = useState(null)
  const [ratesMessage, setRatesMessage] = useState(null)
  const [savingRates, setSavingRates] = useState(false)

  const [downloadingReport, setDownloadingReport] = useState(false)
  const [reportError, setReportError] = useState(null)
  const [reportMessage, setReportMessage] = useState(null)

  const designId = design?.id ?? null
  const assignments = design?.assignments ?? EMPTY_ASSIGNMENTS
  const scaleVersion = photo.scale?.updated_at ?? null
  const scaleRate = photo.scale?.metres_per_pixel ?? null

  useEffect(() => {
    let cancelled = false
    getRates()
      .then((items) => {
        if (cancelled) return
        setRates(items)
        setDraft(ratesToDraft(items))
      })
      .catch(() => {
        if (!cancelled) setRatesError('Could not load rates.')
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    setReportError(null)
    setReportMessage(null)
  }, [designId])

  useEffect(() => {
    if (!ready || !designId) return undefined
    if (!scaleRate) {
      setEstimate(null)
      setEstimateError('Set the scale first to see an estimate.')
      setEstimateLoading(false)
      return undefined
    }
    let cancelled = false
    setEstimate(null)
    setEstimateError(null)
    setEstimateLoading(true)
    getDesignEstimate(photo.id, designId)
      .then((data) => {
        if (cancelled) return
        setEstimate(data)
        setEstimateLoading(false)
      })
      .catch((error) => {
        if (cancelled) return
        setEstimate(null)
        setEstimateError(error.message)
        setEstimateLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [ready, photo.id, designId, assignments, scaleRate, scaleVersion, regions, refreshToken])

  function materialName(materialId) {
    return materials.find((material) => material.id === materialId)?.name ?? materialId
  }

  function updateField(materialId, field, value) {
    setRatesMessage(null)
    setDraft((current) => ({
      ...current,
      materials: {
        ...current.materials,
        [materialId]: {
          ...current.materials[materialId],
          fields: { ...current.materials[materialId].fields, [field]: value },
        },
      },
    }))
  }

  async function handleSaveRates() {
    if (!draft) return
    const { rates: payload, error } = draftToRatesPayload(draft)
    if (error) {
      setRatesError(error)
      setRatesMessage(null)
      return
    }
    setSavingRates(true)
    setRatesError(null)
    setRatesMessage(null)
    try {
      const saved = await saveRates(payload)
      setRates(saved)
      setDraft(ratesToDraft(saved))
      setRatesMessage(`Rates saved (version ${saved.version}). Totals updated.`)
      setRefreshToken((value) => value + 1)
    } catch (err) {
      setRatesError(err.message)
    } finally {
      setSavingRates(false)
    }
  }

  async function handleDownloadReport() {
    if (!designId) return
    setDownloadingReport(true)
    setReportError(null)
    setReportMessage(null)
    try {
      const { blob, filename } = await downloadDesignReport(photo.id, designId)
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = filename
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(url)
      setReportMessage('Report downloaded.')
    } catch (err) {
      setReportError(err.message)
    } finally {
      setDownloadingReport(false)
    }
  }

  const availability = reportAvailability({
    ready,
    design,
    hasScale: Boolean(photo.scale),
    estimateLoading,
    estimateError,
  })

  const display = estimate ? estimateDisplay(estimate) : null

  const assignedIds = new Set(assignments.map((item) => item.region_id))
  const unassignedCount = regions.filter((region) => !assignedIds.has(region.id)).length

  return (
    <section className="tool-panel" aria-label="Estimate">
      <div className="panel-head">
        <h2>Estimate</h2>
        <div className="report-action">
          {estimate ? (
            <span className="estimate-version">
              Rates v{estimate.rates_version} · {estimate.currency}
            </span>
          ) : null}
          <button
            type="button"
            className="button secondary small"
            onClick={handleDownloadReport}
            disabled={downloadingReport || !availability.available}
          >
            {downloadingReport ? 'Preparing…' : 'Download report'}
          </button>
        </div>
      </div>

      {downloadingReport ? (
        <StatusNotice tone="loading" title="Preparing report…" busy>
          Building your PDF report.
        </StatusNotice>
      ) : reportError ? (
        <StatusNotice tone="error" title="Report download failed">
          {reportError}
        </StatusNotice>
      ) : !availability.available ? (
        <StatusNotice tone="empty" title="Report not ready yet">
          {availability.reason}.
        </StatusNotice>
      ) : reportMessage ? (
        <StatusNotice tone="success">{reportMessage}</StatusNotice>
      ) : null}

      {!ready ? (
        <StatusNotice tone="loading" title="Loading your design…" busy>
          Loading the regions and designs saved for this photo.
        </StatusNotice>
      ) : !designId ? (
        <StatusNotice tone="empty" title="No design available yet">
          Reload the page to load the saved designs, then check the estimate again.
        </StatusNotice>
      ) : !scaleRate ? (
        <StatusNotice tone="empty" title="Scale needed for an estimate">
          Set the scale first to see an estimate.
        </StatusNotice>
      ) : estimateError ? (
        <StatusNotice tone="error" title="Could not calculate the estimate">
          {estimateError}
        </StatusNotice>
      ) : estimateLoading || !estimate ? (
        <StatusNotice tone="loading" title="Calculating estimate…" busy>
          Pricing the assigned materials and labour at the current rates.
        </StatusNotice>
      ) : display ? (
        <>
          {display.regions.length > 0 ? (
            <div className="estimate-table-wrap">
              <table className="estimate-table">
                <thead>
                  <tr>
                    <th>Region</th>
                    <th>Material</th>
                    <th>Area</th>
                    <th>Quantity</th>
                    <th>Material cost</th>
                    <th>Labour</th>
                    <th>Total</th>
                  </tr>
                </thead>
                <tbody>
                  {display.regions.map((line) => (
                    <tr key={line.region_id}>
                      <td data-label="Region">
                        <span className="cell-value">{regionTypeMeta(line.type).label}</span>
                      </td>
                      <td data-label="Material">
                        <span className="cell-value">{line.material_name}</span>
                      </td>
                      <td data-label="Area">
                        <span className="cell-value">
                          {formatNumber(line.area_m2)} sq m
                          <span className="cell-sub">
                            {formatNumber(line.area_sq_ft)} sq ft
                          </span>
                        </span>
                      </td>
                      <td data-label="Quantity">
                        <span className="cell-value">
                          {formatNumber(line.quantity, line.unit === 'tiles' ? 0 : 2)}
                          <span className="cell-sub">{line.unit}</span>
                        </span>
                      </td>
                      <td data-label="Material cost">
                        <span className="cell-value">
                          {formatMoney(line.materialCents / 100, estimate.currency)}
                        </span>
                      </td>
                      <td data-label="Labour">
                        <span className="cell-value">
                          {formatMoney(line.labourCents / 100, estimate.currency)}
                        </span>
                      </td>
                      <td data-label="Total">
                        <span className="cell-value">
                          {formatMoney(line.totalCents / 100, estimate.currency)}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <StatusNotice tone="empty" title="No estimate yet">
              Assign materials to your regions to see an estimate.
            </StatusNotice>
          )}

          {unassignedCount > 0 ? (
            <p className="preview-note">
              {unassignedCount} region{unassignedCount === 1 ? '' : 's'} without a material{' '}
              {unassignedCount === 1 ? 'is' : 'are'} not included.
            </p>
          ) : null}

          {display.regions.length > 0 ? (
            <div className="estimate-totals">
              {CATEGORY_ORDER.filter(
                (category) => (display.categories.get(category)?.totalCents ?? 0) > 0,
              ).map((category) => (
                <p key={category} className="estimate-category-row">
                  <span>{CATEGORY_LABELS[category]}</span>
                  <span>
                    {formatMoney(
                      display.categories.get(category).totalCents / 100,
                      estimate.currency,
                    )}
                  </span>
                </p>
              ))}
              <p className="estimate-grand-total">
                <span>Grand total</span>
                <span>{formatMoney(display.grandTotalCents / 100, estimate.currency)}</span>
              </p>
            </div>
          ) : null}

          <p className="preview-note">
            {design ? `Estimate for "${design.name}". ` : ''}
            Placeholder rates (v{estimate.rates_version}) · indicative estimate only.
          </p>
        </>
      ) : null}

      {draft ? (
        <details className="rates-editor">
          <summary>
            Edit rates{rates ? ` (v${rates.version}, placeholder ${draft.currency})` : ''}
          </summary>
          <p className="preview-note">
            {draft.label || 'Placeholder rates - not real market prices.'} Wastage is entered
            as a percentage.
          </p>
          {CATEGORY_ORDER.map((category) => {
            const entries = Object.entries(draft.materials).filter(
              ([, entry]) => entry.category === category,
            )
            if (entries.length === 0) return null
            return (
              <div key={category} className="rate-group">
                <h3>{CATEGORY_LABELS[category]}</h3>
                {entries.map(([materialId, entry]) => (
                  <fieldset key={materialId} className="rate-item">
                    <legend>{materialName(materialId)}</legend>
                    <div className="rate-fields">
                      {rateFieldKeys(category).map((field) => (
                        <label key={field} className="rate-field">
                          <span>{FIELD_LABELS[field]}</span>
                          <input
                            type="number"
                            inputMode="decimal"
                            min="0"
                            step="any"
                            value={entry.fields[field] ?? ''}
                            onChange={(event) =>
                              updateField(materialId, field, event.target.value)
                            }
                            disabled={savingRates}
                          />
                        </label>
                      ))}
                    </div>
                  </fieldset>
                ))}
              </div>
            )
          })}

          {ratesError ? (
            <StatusNotice tone="error" title="Could not save rates">
              {ratesError}
            </StatusNotice>
          ) : null}
          {ratesMessage ? <StatusNotice tone="success">{ratesMessage}</StatusNotice> : null}
          <button
            type="button"
            className="button primary"
            onClick={handleSaveRates}
            disabled={savingRates}
          >
            {savingRates ? 'Saving…' : 'Save rates'}
          </button>
        </details>
      ) : ratesError ? (
        <StatusNotice tone="error" title="Could not load rates">
          {ratesError}
        </StatusNotice>
      ) : (
        <StatusNotice tone="loading" title="Loading rates…" busy>
          Fetching the placeholder rates used for estimates.
        </StatusNotice>
      )}
    </section>
  )
}
