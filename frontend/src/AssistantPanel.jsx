import { useState } from 'react'
import { askAssistant } from './api.js'
import {
  CUSTOM_PAINT_ID,
  DEFAULT_CUSTOM_COLOR,
  materialsForRegionType,
} from './designView.js'
import { regionDisplayLabels, regionTypeMeta } from './regionTypes.js'
import StatusNotice from './StatusNotice.jsx'

const MAX_TEXT_CHARS = 300
const ASSISTANT_EXAMPLE = 'warm white walls, charcoal gate, stone tiles on the boundary wall'

export default function AssistantPanel({ photoId, regions, materials, design, onApply }) {
  const [text, setText] = useState('')
  const [asking, setAsking] = useState(false)
  const [error, setError] = useState(null)
  const [rows, setRows] = useState([])
  const [warnings, setWarnings] = useState([])
  const [unmatched, setUnmatched] = useState([])
  const [emptyResult, setEmptyResult] = useState(false)
  const [applying, setApplying] = useState(false)
  const [appliedMessage, setAppliedMessage] = useState(null)

  const labels = regionDisplayLabels(regions)
  const regionsById = new Map(regions.map((region) => [region.id, region]))
  const regionName = (regionId) => labels[regionId] ?? regionId

  function materialGroupsFor(region) {
    const allowed = region ? materialsForRegionType(materials, region.type) : materials
    return [
      { label: 'Paint', items: allowed.filter((material) => material.category === 'paint') },
      {
        label: 'Textures',
        items: allowed.filter((material) => material.category === 'texture'),
      },
    ].filter((group) => group.items.length > 0)
  }

  async function handleAsk(event) {
    event.preventDefault()
    const value = text.trim()
    if (!value) {
      setError('Describe the look you want first.')
      return
    }
    if (text.length > MAX_TEXT_CHARS) {
      setError(`Keep the description to ${MAX_TEXT_CHARS} characters or fewer.`)
      return
    }
    setAsking(true)
    setError(null)
    setAppliedMessage(null)
    try {
      const result = await askAssistant(photoId, value)
      const items = result.assignments ?? []
      setRows(items.map((item, index) => ({ ...item, key: `${Date.now()}-${index}` })))
      setEmptyResult(items.length === 0)
      setWarnings(result.warnings ?? [])
      setUnmatched(result.unmatched ?? [])
    } catch (err) {
      setError(err.message)
      setRows([])
      setWarnings([])
      setUnmatched([])
      setEmptyResult(false)
    } finally {
      setAsking(false)
    }
  }

  function updateRowMaterial(key, materialId) {
    setRows((current) =>
      current.map((row) => {
        if (row.key !== key) return row
        if (materialId === CUSTOM_PAINT_ID) {
          const color =
            row.material_id === CUSTOM_PAINT_ID && row.color
              ? row.color
              : DEFAULT_CUSTOM_COLOR
          return { ...row, material_id: materialId, color }
        }
        const { color: _removedColor, ...rest } = row
        return { ...rest, material_id: materialId }
      }),
    )
  }

  function updateRowColor(key, color) {
    setRows((current) =>
      current.map((row) => (row.key === key ? { ...row, color } : row)),
    )
  }

  function removeRow(key) {
    setRows((current) => current.filter((row) => row.key !== key))
  }

  async function handleApply() {
    if (!design || rows.length === 0) return
    const count = rows.length
    setApplying(true)
    setError(null)
    setAppliedMessage(null)
    try {
      await onApply(
        rows.map((row) => {
          const entry = { region_id: row.region_id, material_id: row.material_id }
          if (row.material_id === CUSTOM_PAINT_ID) {
            entry.color = row.color ?? DEFAULT_CUSTOM_COLOR
          }
          return entry
        }),
      )
      setAppliedMessage(
        `Applied ${count} assignment${count === 1 ? '' : 's'} to "${design.name}".`,
      )
      setRows([])
      setWarnings([])
      setUnmatched([])
      setEmptyResult(false)
    } catch (err) {
      setError(err.message)
    } finally {
      setApplying(false)
    }
  }

  const hasAssistantContent = Boolean(
    asking ||
      error ||
      warnings.length > 0 ||
      unmatched.length > 0 ||
      emptyResult ||
      rows.length > 0 ||
      appliedMessage,
  )

  return (
    <div className="assistant-block" aria-label="Design assistant">
      <label className="assistant-label" htmlFor={`assistant-prompt-${photoId}`}>
        Describe the look you want
      </label>
      <form className="assistant-form" onSubmit={handleAsk}>
        <input
          id={`assistant-prompt-${photoId}`}
          className="assistant-input"
          type="text"
          value={text}
          maxLength={MAX_TEXT_CHARS}
          placeholder={ASSISTANT_EXAMPLE}
          onChange={(event) => setText(event.target.value)}
          disabled={asking}
        />
        <button
          type="submit"
          className="button primary small"
          disabled={asking || !text.trim()}
        >
          {asking ? 'Asking…' : 'Suggest materials'}
        </button>
      </form>
      <p className="preview-note assistant-counter">
        {text.length}/{MAX_TEXT_CHARS} characters
      </p>

      {asking ? (
        <StatusNotice tone="loading" title="Asking the design assistant…" busy>
          Reading your description and matching it to your regions.
        </StatusNotice>
      ) : null}
      {error ? (
        <StatusNotice tone="error" title="Design assistant error">
          {error}
        </StatusNotice>
      ) : null}

      {warnings.length > 0 ? (
        <StatusNotice tone="warning" title="Some suggestions were not applied">
          <ul>
            {warnings.map((warning, index) => (
              <li key={index}>{warning}</li>
            ))}
          </ul>
        </StatusNotice>
      ) : null}

      {unmatched.length > 0 ? (
        <StatusNotice tone="info" title="Not matched">
          {unmatched.join(', ')}
        </StatusNotice>
      ) : null}

      {emptyResult && !asking ? (
        <StatusNotice tone="empty" title="Nothing matched">
          The assistant did not match anything to your regions. Try naming a region or a
          material, or set materials manually below.
        </StatusNotice>
      ) : null}

      {!hasAssistantContent ? (
        <StatusNotice tone="empty" title="No suggestion yet">
          Ask for a look like “{ASSISTANT_EXAMPLE}” and the assistant will suggest materials
          for the regions on your photo.
        </StatusNotice>
      ) : null}

      {rows.length > 0 ? (
        <div className="assistant-results">
          <p className="region-hint">
            Proposed assignments — change or remove rows, then apply them to "
            {design?.name ?? 'the active design'}".
          </p>
          <ul className="region-list">
            {rows.map((row) => {
              const region = regionsById.get(row.region_id)
              const groups = materialGroupsFor(region)
              const rowColor = row.color ?? DEFAULT_CUSTOM_COLOR
              return (
                <li key={row.key} className="region-item">
                  <span className="region-name">{regionName(row.region_id)}</span>
                  {region ? (
                    <span className="region-item-meta">{regionTypeMeta(region.type).label}</span>
                  ) : null}
                  <select
                    className="material-select"
                    value={row.material_id}
                    aria-label={`Material for ${regionName(row.region_id)}`}
                    disabled={applying}
                    onChange={(event) => updateRowMaterial(row.key, event.target.value)}
                  >
                    {groups.map((group) => (
                      <optgroup key={group.label} label={group.label}>
                        {group.items.map((material) => (
                          <option key={material.id} value={material.id}>
                            {material.name}
                          </option>
                        ))}
                      </optgroup>
                    ))}
                  </select>
                  {row.material_id === CUSTOM_PAINT_ID ? (
                    <input
                      type="color"
                      className="color-input"
                      value={rowColor}
                      aria-label={`Custom colour for ${regionName(row.region_id)}`}
                      disabled={applying}
                      onChange={(event) => updateRowColor(row.key, event.target.value)}
                    />
                  ) : null}
                  <button
                    type="button"
                    className="button danger small"
                    onClick={() => removeRow(row.key)}
                    disabled={applying}
                    aria-label={`Remove proposed assignment for ${regionName(row.region_id)}`}
                  >
                    Remove
                  </button>
                </li>
              )
            })}
          </ul>
          <div className="region-actions">
            <button
              type="button"
              className="button primary small"
              onClick={handleApply}
              disabled={applying || !design}
            >
              {applying ? 'Applying…' : 'Apply'}
            </button>
          </div>
        </div>
      ) : null}

      {appliedMessage ? <StatusNotice tone="success">{appliedMessage}</StatusNotice> : null}
    </div>
  )
}
