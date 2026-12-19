import { useEffect, useRef, useState } from 'react'
import {
  createDesign,
  createRegion,
  deleteDesign,
  deleteRegion,
  detectRegions,
  listDesigns,
  listRegions,
  materialTextureUrl,
  renderDesign,
  saveScale,
  updateDesign,
  updateRegion,
} from './api.js'
import ApiImage from './ApiImage.jsx'
import AssistantPanel from './AssistantPanel.jsx'
import BeforeAfter from './BeforeAfter.jsx'
import DesignsPanel from './DesignsPanel.jsx'
import EstimatePanel from './EstimatePanel.jsx'
import StatusNotice from './StatusNotice.jsx'
import { useApiBlob } from './useApiBlob.js'
import { clientToImage } from './coords.js'
import {
  CUSTOM_PAINT_ID,
  DEFAULT_CUSTOM_COLOR,
  applyMaterialToAssignments,
  designRenderUrl,
  materialsForRegionType,
  mergeAssistantAssignments,
} from './designView.js'
import { PROPOSAL_COLOUR, REGION_TYPES, regionTypeMeta } from './regionTypes.js'

const DEFAULT_DOOR_HEIGHT_M = 2.1
const DEFAULT_CLEANUP_PERCENT = 60

function formatRate(value) {
  return Number(value.toPrecision(4)).toString()
}

function pointsAttr(points) {
  return points.map((point) => `${point.x},${point.y}`).join(' ')
}

function labelPosition(points) {
  const sum = points.reduce(
    (acc, point) => ({ x: acc.x + point.x, y: acc.y + point.y }),
    { x: 0, y: 0 },
  )
  return { x: sum.x / points.length, y: sum.y / points.length }
}

function QualityResult({ quality }) {
  if (!quality) {
    return (
      <div className="quality-result">
        <StatusNotice tone="loading" title="Photo quality" busy>
          Checking photo quality…
        </StatusNotice>
      </div>
    )
  }
  if (quality.status === 'error' || quality.error) {
    return (
      <div className="quality-result">
        <StatusNotice tone="error" title="Photo quality check failed">
          {quality.error || 'Could not check the quality of this photo.'}
        </StatusNotice>
      </div>
    )
  }
  if (quality.status === 'warn') {
    const messages = Array.isArray(quality.messages) ? quality.messages : []
    return (
      <div className="quality-result">
        <StatusNotice tone="warning" title="Photo quality warnings">
          {messages.length > 0 ? (
            <ul>
              {messages.map((message, index) => (
                <li key={index}>{message}</li>
              ))}
            </ul>
          ) : (
            <p>This photo may be harder to analyse. You can continue anyway.</p>
          )}
        </StatusNotice>
      </div>
    )
  }
  if (quality.status === 'ok') {
    return (
      <div className="quality-result">
        <StatusNotice tone="success" title="Photo quality">
          Looks good — ready for renovation previews.
        </StatusNotice>
      </div>
    )
  }
  return (
    <div className="quality-result">
      <StatusNotice tone="empty" title="Photo quality">
        No quality result available.
      </StatusNotice>
    </div>
  )
}

export default function PhotoStage({ photo, materials, onPhotoUpdated, onProgress }) {
  const [picks, setPicks] = useState(() =>
    photo.scale ? [photo.scale.top, photo.scale.bottom] : [],
  )
  const [heightInput, setHeightInput] = useState(
    String(photo.scale?.height_m ?? DEFAULT_DOOR_HEIGHT_M),
  )
  const [savingScale, setSavingScale] = useState(false)
  const [scaleError, setScaleError] = useState(null)

  const [regions, setRegions] = useState([])
  const [designs, setDesigns] = useState([])
  const [selectedDesignId, setSelectedDesignId] = useState(null)
  const [regionsLoaded, setRegionsLoaded] = useState(false)
  const [loadError, setLoadError] = useState(null)
  const [savingDesignId, setSavingDesignId] = useState(null)
  const [drawType, setDrawType] = useState(null)
  const [draft, setDraft] = useState([])
  const [savingRegion, setSavingRegion] = useState(false)
  const [deletingId, setDeletingId] = useState(null)
  const [regionError, setRegionError] = useState(null)

  const [rendering, setRendering] = useState(false)
  const [previewError, setPreviewError] = useState(null)
  const [cleanupInput, setCleanupInput] = useState(DEFAULT_CLEANUP_PERCENT)
  const cleanupDesiredRef = useRef(DEFAULT_CLEANUP_PERCENT)

  const [proposals, setProposals] = useState([])
  const [detecting, setDetecting] = useState(false)
  const [hasDetected, setHasDetected] = useState(false)
  const [detectError, setDetectError] = useState(null)
  const [detectWarnings, setDetectWarnings] = useState([])
  const [accepting, setAccepting] = useState(null)

  const [editingRegionId, setEditingRegionId] = useState(null)
  const [editingPoints, setEditingPoints] = useState(null)
  const [savingEdit, setSavingEdit] = useState(false)
  const [editError, setEditError] = useState(null)
  const stageRef = useRef(null)
  const dragRef = useRef(null)

  const selectedDesign = designs.find((design) => design.id === selectedDesignId) ?? null
  const assignments = selectedDesign?.assignments ?? []
  const savedScale = photo.scale ?? null
  const dotRadius = Math.max(photo.width, photo.height) * 0.012
  const drawing = drawType !== null
  const activeMeta = drawing ? regionTypeMeta(drawType) : null
  const draftColor = activeMeta ? activeMeta.color : '#94a3b8'

  const materialsById = new Map(materials.map((material) => [material.id, material]))

  const selectedRender = selectedDesign?.render ?? null
  const renderSourceUrl = selectedDesign ? designRenderUrl(photo.id, selectedDesign) : null
  const hasRender = Boolean(renderSourceUrl)
  const staleRender = selectedRender?.stale === true
  const { url: photoUrl, error: photoError } = useApiBlob(photo.image_url)
  const {
    url: renderedImageUrl,
    loading: renderedImageLoading,
    error: renderedImageError,
  } = useApiBlob(renderSourceUrl)

  useEffect(() => {
    let cancelled = false
    Promise.all([listRegions(photo.id), listDesigns(photo.id)])
      .then(([regionItems, designItems]) => {
        if (cancelled) return
        setRegions(regionItems)
        setDesigns(designItems)
        setSelectedDesignId(designItems[0]?.id ?? null)
        setRegionsLoaded(true)
      })
      .catch(() => {
        if (cancelled) return
        setLoadError('Could not load the saved regions and designs.')
        setRegionsLoaded(true)
      })
    return () => {
      cancelled = true
    }
  }, [photo.id])

  useEffect(() => {
    onProgress?.({
      regionsLoaded,
      regionCount: regions.length,
      assignmentCount: assignments.length,
      rendered: Boolean(selectedDesign?.render),
    })
  }, [onProgress, regionsLoaded, regions.length, assignments.length, selectedDesign?.render])

  function replaceDesign(updated) {
    setDesigns((current) =>
      current.map((design) => (design.id === updated.id ? updated : design)),
    )
  }

  useEffect(() => {
    const value = selectedDesign?.paint_cleanup ?? DEFAULT_CLEANUP_PERCENT
    cleanupDesiredRef.current = value
    setCleanupInput(value)
  }, [selectedDesign?.id, selectedDesign?.paint_cleanup])

  useEffect(() => {
    if (!selectedDesign) return undefined
    const target = Number(cleanupInput)
    if (!Number.isFinite(target) || target === selectedDesign.paint_cleanup) {
      return undefined
    }
    const timer = setTimeout(async () => {
      try {
        const saved = await updateDesign(photo.id, selectedDesign.id, {
          paint_cleanup: target,
        })
        if (cleanupDesiredRef.current === target) replaceDesign(saved)
      } catch (err) {
        setPreviewError(err.message)
      }
    }, 300)
    return () => clearTimeout(timer)
  }, [cleanupInput, selectedDesign?.id, selectedDesign?.paint_cleanup, photo.id])

  function handleCleanupChange(value) {
    cleanupDesiredRef.current = value
    setCleanupInput(value)
  }

  async function refreshDesigns() {
    try {
      const items = await listDesigns(photo.id)
      setDesigns(items)
      setSelectedDesignId((current) =>
        items.some((design) => design.id === current) ? current : items[0]?.id ?? null,
      )
    } catch {
      // Keep current state; stale flags refresh on the next successful request.
    }
  }

  function handleStageClick(event) {
    if (editingRegionId || !photoUrl) return
    if (drawing) {
      if (!regionsLoaded) return
      const rect = event.currentTarget.getBoundingClientRect()
      const point = clientToImage(event.clientX, event.clientY, rect, photo.width, photo.height)
      setRegionError(null)
      setDraft((current) => [...current, point])
      return
    }
    const rect = event.currentTarget.getBoundingClientRect()
    const point = clientToImage(event.clientX, event.clientY, rect, photo.width, photo.height)
    setScaleError(null)
    setPicks((current) => (current.length >= 2 ? [point] : [...current, point]))
  }

  function cancelEditing() {
    setEditingRegionId(null)
    setEditingPoints(null)
    setEditError(null)
  }

  function startEditingRegion(region) {
    setDrawType(null)
    setDraft([])
    setRegionError(null)
    setEditError(null)
    setDetectError(null)
    setEditingRegionId(region.id)
    setEditingPoints(region.points.map((point) => ({ x: point.x, y: point.y })))
  }

  async function handleSaveEdit() {
    if (!editingRegionId || !editingPoints) return
    setSavingEdit(true)
    setEditError(null)
    try {
      const updated = await updateRegion(photo.id, editingRegionId, editingPoints)
      setRegions((current) =>
        current.map((region) => (region.id === updated.id ? updated : region)),
      )
      setEditingRegionId(null)
      setEditingPoints(null)
      await refreshDesigns()
    } catch (err) {
      setEditError(err.message)
    } finally {
      setSavingEdit(false)
    }
  }

  function startHandleDrag(event, index) {
    event.stopPropagation()
    event.preventDefault()
    event.currentTarget.setPointerCapture(event.pointerId)
    dragRef.current = { index, pointerId: event.pointerId }
  }

  function moveHandleDrag(event) {
    if (!dragRef.current || dragRef.current.pointerId !== event.pointerId) return
    event.stopPropagation()
    const stage = stageRef.current
    if (!stage) return
    const rect = stage.getBoundingClientRect()
    const point = clientToImage(event.clientX, event.clientY, rect, photo.width, photo.height)
    const index = dragRef.current.index
    setEditingPoints((current) =>
      current ? current.map((item, itemIndex) => (itemIndex === index ? point : item)) : current,
    )
  }

  function endHandleDrag(event) {
    if (dragRef.current && dragRef.current.pointerId === event.pointerId) {
      dragRef.current = null
      event.stopPropagation()
    }
  }

  async function handleDetectRegions() {
    if (detecting) return
    cancelEditing()
    setDetecting(true)
    setDetectError(null)
    setDetectWarnings([])
    try {
      const result = await detectRegions(photo.id)
      const items = (result.proposals ?? []).map((proposal, index) => ({
        ...proposal,
        key: `${Date.now()}-${index}-${proposal.id ?? 'proposal'}`,
      }))
      setProposals(items)
      setDetectWarnings(result.warnings ?? [])
      setHasDetected(true)
    } catch (err) {
      setDetectError(err.message)
      setProposals([])
      setDetectWarnings([])
      setHasDetected(false)
    } finally {
      setDetecting(false)
    }
  }

  async function handleAcceptProposal(proposal) {
    setAccepting(proposal.key)
    setDetectError(null)
    try {
      const created = await createRegion(photo.id, {
        type: proposal.type,
        points: proposal.points,
      })
      setRegions((current) => [...current, created])
      setProposals((current) => current.filter((item) => item.key !== proposal.key))
      await refreshDesigns()
    } catch (err) {
      setDetectError(err.message)
    } finally {
      setAccepting(null)
    }
  }

  async function handleAcceptAllProposals() {
    if (proposals.length === 0) return
    setAccepting('all')
    setDetectError(null)
    const remaining = []
    try {
      for (const proposal of proposals) {
        try {
          const created = await createRegion(photo.id, {
            type: proposal.type,
            points: proposal.points,
          })
          setRegions((current) => [...current, created])
        } catch (err) {
          remaining.push(proposal)
          setDetectError(err.message)
        }
      }
      setProposals(remaining)
      await refreshDesigns()
    } finally {
      setAccepting(null)
    }
  }

  function handleDismissProposal(key) {
    setProposals((current) => current.filter((item) => item.key !== key))
  }

  async function handleSaveScale() {
    const heightM = Number(heightInput)
    if (!Number.isFinite(heightM) || heightM <= 0) {
      setScaleError('Enter a door height greater than 0 metres.')
      return
    }
    if (picks.length !== 2) {
      setScaleError('Tap the top and the bottom of the door first.')
      return
    }
    setSavingScale(true)
    setScaleError(null)
    try {
      const updated = await saveScale(photo.id, {
        top: picks[0],
        bottom: picks[1],
        height_m: heightM,
      })
      onPhotoUpdated(updated)
    } catch (err) {
      setScaleError(err.message)
    } finally {
      setSavingScale(false)
    }
  }

  function resetPicks() {
    setPicks([])
    setScaleError(null)
  }

  function handleSelectType(type) {
    if (editingRegionId) cancelEditing()
    setDrawType(type)
    setRegionError(null)
    setScaleError(null)
  }

  function stopDrawing() {
    setDrawType(null)
    setRegionError(null)
    setScaleError(null)
  }

  function handleUndoPoint() {
    setDraft((current) => current.slice(0, -1))
    setRegionError(null)
  }

  async function handleFinish() {
    if (!drawing) return
    if (draft.length < 3) {
      setRegionError('Add at least 3 points before finishing.')
      return
    }
    setSavingRegion(true)
    setRegionError(null)
    try {
      const created = await createRegion(photo.id, { type: drawType, points: draft })
      setRegions((current) => [...current, created])
      setDraft([])
      await refreshDesigns()
    } catch (err) {
      setRegionError(err.message)
    } finally {
      setSavingRegion(false)
    }
  }

  async function handleDeleteRegion(regionId) {
    setDeletingId(regionId)
    setRegionError(null)
    try {
      await deleteRegion(photo.id, regionId)
      setRegions((current) => current.filter((region) => region.id !== regionId))
      await refreshDesigns()
    } catch (err) {
      setRegionError(err.message)
    } finally {
      setDeletingId(null)
    }
  }

  async function handleMaterialChange(regionId, materialId, color = null) {
    if (!selectedDesign) return
    const previous = selectedDesign
    const nextAssignments = applyMaterialToAssignments(
      selectedDesign.assignments,
      regionId,
      materialId,
      color,
    )
    replaceDesign({ ...selectedDesign, assignments: nextAssignments })
    setSavingDesignId(regionId)
    setRegionError(null)
    try {
      const saved = await updateDesign(photo.id, selectedDesign.id, {
        assignments: nextAssignments,
      })
      replaceDesign(saved)
    } catch (err) {
      replaceDesign(previous)
      setRegionError(err.message)
    } finally {
      setSavingDesignId(null)
    }
  }

  function handleSelectDesign(designId) {
    setSelectedDesignId(designId)
    setRegionError(null)
    setPreviewError(null)
  }

  async function handleCreateDesign() {
    const created = await createDesign(photo.id)
    setDesigns((current) => [...current, created])
    setSelectedDesignId(created.id)
  }

  async function handleCopyDesign() {
    if (!selectedDesign) return
    const created = await createDesign(photo.id, {
      copy_from_design_id: selectedDesign.id,
    })
    setDesigns((current) => [...current, created])
    setSelectedDesignId(created.id)
  }

  async function handleRenameDesign(name) {
    if (!selectedDesign) return
    const saved = await updateDesign(photo.id, selectedDesign.id, { name })
    replaceDesign(saved)
  }

  async function handleApplyAssistantAssignments(proposed) {
    if (!selectedDesign) {
      throw new Error('Select a design first.')
    }
    const merged = mergeAssistantAssignments(selectedDesign.assignments, proposed)
    const saved = await updateDesign(photo.id, selectedDesign.id, { assignments: merged })
    replaceDesign(saved)
    return saved
  }

  async function handleDeleteDesign() {
    if (!selectedDesign) return
    const target = selectedDesign
    const index = designs.findIndex((design) => design.id === target.id)
    await deleteDesign(photo.id, target.id)
    const remaining = designs.filter((design) => design.id !== target.id)
    setDesigns(remaining)
    if (selectedDesignId === target.id) {
      const next = remaining[Math.min(index, remaining.length - 1)] ?? remaining[0] ?? null
      setSelectedDesignId(next ? next.id : null)
    }
  }

  async function handleRender() {
    if (!selectedDesign) return
    setRendering(true)
    setPreviewError(null)
    try {
      const updated = await renderDesign(photo.id, selectedDesign.id)
      replaceDesign(updated)
    } catch (err) {
      setPreviewError(err.message)
    } finally {
      setRendering(false)
    }
  }

  const scaleHint =
    picks.length === 0
      ? 'Tap the top of a door on the photo.'
      : picks.length === 1
        ? 'Now tap the bottom of the door.'
        : savedScale
          ? 'Tap the photo to pick a new door, or update the height and save.'
          : 'Door points set. Check the height and save the scale.'

  let regionHint
  if (editingRegionId) {
    regionHint = 'Drag the white handles to reshape the region, then press Save points.'
  } else if (!drawing) {
    regionHint = 'Choose a region type, then tap points on the photo.'
  } else if (draft.length === 0) {
    regionHint = `Tap points on the photo to draw the ${activeMeta.label.toLowerCase()}.`
  } else if (draft.length < 3) {
    regionHint = `Add ${3 - draft.length} more point${draft.length === 2 ? '' : 's'} to close the polygon.`
  } else {
    regionHint = 'Tap to add more points, or press Finish.'
  }

  const previewHint =
    'Assign materials to your regions, then press Render to see the before and after view.'

  return (
    <>
      <DesignsPanel
        designs={designs}
        selectedId={selectedDesignId}
        loading={!regionsLoaded}
        loadError={loadError}
        onSelect={handleSelectDesign}
        onCreate={handleCreateDesign}
        onCopy={handleCopyDesign}
        onRename={handleRenameDesign}
        onDelete={handleDeleteDesign}
      >
        <AssistantPanel
          photoId={photo.id}
          regions={regions}
          materials={materials}
          design={selectedDesign}
          onApply={handleApplyAssistantAssignments}
        />
      </DesignsPanel>

      <div
        className={`stage${photoUrl ? '' : ' loading'}`}
        ref={stageRef}
        role="group"
        aria-label="Photo. Pick scale points or draw renovation regions on the photo."
        onClick={handleStageClick}
        style={photoUrl ? undefined : { aspectRatio: `${photo.width} / ${photo.height}` }}
      >
        {photoUrl ? (
          <img
            className="stage-image"
            src={photoUrl}
            alt={`Uploaded photo: ${photo.filename}`}
            draggable={false}
          />
        ) : (
          <div className="stage-placeholder" role="status">
            {photoError ? `Could not load photo: ${photoError}` : 'Loading photo…'}
          </div>
        )}
        <svg
          className="stage-overlay"
          viewBox={`0 0 ${photo.width} ${photo.height}`}
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          {regions.map((region) => {
            const meta = regionTypeMeta(region.type)
            const shapePoints =
              region.id === editingRegionId && editingPoints
                ? editingPoints
                : region.points
            return (
              <polygon
                key={region.id}
                className="region-shape"
                points={pointsAttr(shapePoints)}
                fill={meta.color}
                fillOpacity="0.28"
                stroke={meta.color}
              />
            )
          })}

          {proposals.map((proposal) => (
            <polygon
              key={`proposal-${proposal.key}`}
              className="proposal-shape"
              points={pointsAttr(proposal.points)}
              fill={PROPOSAL_COLOUR}
              fillOpacity="0.08"
              stroke={PROPOSAL_COLOUR}
              strokeDasharray="8 6"
            />
          ))}

          {draft.length >= 2 ? (
            <polygon
              className="draft-shape"
              points={pointsAttr(draft)}
              fill={draftColor}
              fillOpacity="0.16"
              stroke={draftColor}
            />
          ) : null}
          {draft.map((point, index) => (
            <circle
              key={index}
              className="draft-point"
              cx={point.x}
              cy={point.y}
              r={dotRadius}
              fill="#ffffff"
              stroke={draftColor}
            />
          ))}

          {picks.length === 2 ? (
            <line
              className="scale-line"
              x1={picks[0].x}
              y1={picks[0].y}
              x2={picks[1].x}
              y2={picks[1].y}
            />
          ) : null}
          {picks.map((point, index) => (
            <circle
              key={index}
              className={`scale-dot ${index === 0 ? 'top' : 'bottom'}`}
              cx={point.x}
              cy={point.y}
              r={dotRadius}
            />
          ))}
        </svg>

        {regions.map((region) => {
          const meta = regionTypeMeta(region.type)
          const labelPoints =
            region.id === editingRegionId && editingPoints
              ? editingPoints
              : region.points
          const position = labelPosition(labelPoints)
          return (
            <span
              key={`label-${region.id}`}
              className="region-label"
              style={{
                left: `${(position.x / photo.width) * 100}%`,
                top: `${(position.y / photo.height) * 100}%`,
                backgroundColor: meta.color,
              }}
            >
              {meta.label}
            </span>
          )
        })}

        {proposals.map((proposal) => {
          const meta = regionTypeMeta(proposal.type)
          const position = labelPosition(proposal.points)
          return (
            <span
              key={`proposal-label-${proposal.key}`}
              className="proposal-label"
              style={{
                left: `${(position.x / photo.width) * 100}%`,
                top: `${(position.y / photo.height) * 100}%`,
              }}
            >
              {meta.label} (proposal)
            </span>
          )
        })}

        {editingRegionId && editingPoints
          ? editingPoints.map((point, index) => (
              <button
                key={`edit-handle-${index}`}
                type="button"
                className="edit-handle"
                aria-label={`Move point ${index + 1}`}
                style={{
                  left: `${(point.x / photo.width) * 100}%`,
                  top: `${(point.y / photo.height) * 100}%`,
                }}
                onPointerDown={(event) => startHandleDrag(event, index)}
                onPointerMove={moveHandleDrag}
                onPointerUp={endHandleDrag}
                onPointerCancel={endHandleDrag}
                onClick={(event) => event.stopPropagation()}
              />
            ))
          : null}

        <button
          type="button"
          className="stage-detect-button"
          onClick={(event) => {
            event.stopPropagation()
            handleDetectRegions()
          }}
          onPointerDown={(event) => event.stopPropagation()}
          disabled={detecting}
          aria-busy={detecting}
        >
          {detecting ? 'Detecting…' : 'Detect regions'}
        </button>
      </div>

      <QualityResult quality={photo.quality} />

      <section className="tool-panel" aria-label="Scale">
        <div className="panel-head">
          <h2>Scale</h2>
          {drawing ? (
            <button type="button" className="button secondary small" onClick={stopDrawing}>
              {savedScale ? 'Adjust scale' : 'Set scale'}
            </button>
          ) : null}
        </div>

        {savedScale ? (
          <p className="scale-saved">
            Scale: <strong>1 px = {formatRate(savedScale.metres_per_pixel)} m</strong>
            <span className="scale-saved-detail">
              {' '}
              · door {savedScale.height_m} m over{' '}
              {Math.round(
                Math.hypot(
                  savedScale.bottom.x - savedScale.top.x,
                  savedScale.bottom.y - savedScale.top.y,
                ),
              )}{' '}
              px
            </span>
          </p>
        ) : (
          <StatusNotice tone="info" title="Scale not saved yet">
            {drawing
              ? 'Finish or stop drawing a region, then press Set scale and tap the top and bottom of a door.'
              : scaleHint}
          </StatusNotice>
        )}

        {!drawing ? (
          <>
            {savedScale ? <p className="scale-hint">{scaleHint}</p> : null}
            {picks.length === 2 ? (
              <div className="scale-form">
                <label className="scale-field">
                  Door height (m)
                  <input
                    type="number"
                    inputMode="decimal"
                    min="0.1"
                    step="0.01"
                    value={heightInput}
                    onChange={(event) => setHeightInput(event.target.value)}
                    disabled={savingScale}
                  />
                </label>
                <button
                  type="button"
                  className="button primary"
                  onClick={handleSaveScale}
                  disabled={savingScale}
                >
                  {savingScale ? 'Saving…' : savedScale ? 'Update scale' : 'Save scale'}
                </button>
                <button
                  type="button"
                  className="button secondary"
                  onClick={resetPicks}
                  disabled={savingScale}
                >
                  Start over
                </button>
              </div>
            ) : picks.length === 1 ? (
              <button type="button" className="button secondary" onClick={resetPicks}>
                Start over
              </button>
            ) : null}
          </>
        ) : null}

        {scaleError ? <StatusNotice tone="error">{scaleError}</StatusNotice> : null}
      </section>

      <section className="tool-panel" aria-label="Regions">
        <div className="panel-head">
          <h2>Regions</h2>
        </div>

        {proposals.length > 0 ? (
          <div className="proposal-list-wrap">
            <div className="proposal-head">
              <p className="region-hint">
                {proposals.length} proposed region{proposals.length === 1 ? '' : 's'} — review
                before saving.
              </p>
              <div className="region-actions">
                <button
                  type="button"
                  className="button primary small"
                  onClick={handleAcceptAllProposals}
                  disabled={accepting !== null || editingRegionId !== null}
                >
                  {accepting === 'all' ? 'Saving…' : 'Accept all'}
                </button>
                <button
                  type="button"
                  className="button secondary small"
                  onClick={() => setProposals([])}
                  disabled={accepting !== null}
                >
                  Dismiss all
                </button>
              </div>
            </div>
            <ul className="region-list">
              {proposals.map((proposal) => {
                const meta = regionTypeMeta(proposal.type)
                return (
                  <li key={proposal.key} className="region-item">
                    <span
                      className="proposal-swatch"
                      style={{ borderColor: PROPOSAL_COLOUR }}
                    />
                    <span className="region-name">{meta.label}</span>
                    <span className="region-item-meta">proposed</span>
                    <button
                      type="button"
                      className="button primary small"
                      onClick={() => handleAcceptProposal(proposal)}
                      disabled={accepting !== null || editingRegionId !== null}
                    >
                      {accepting === proposal.key ? 'Saving…' : 'Accept'}
                    </button>
                    <button
                      type="button"
                      className="button danger small"
                      onClick={() => handleDismissProposal(proposal.key)}
                      disabled={accepting !== null || editingRegionId !== null}
                      aria-label={`Delete proposed ${meta.label} region`}
                    >
                      Delete
                    </button>
                  </li>
                )
              })}
            </ul>
          </div>
        ) : null}

        {detecting ? (
          <StatusNotice tone="loading" title="Detecting regions…" busy>
            Looking for walls, doors, windows, gates and boundary walls.
          </StatusNotice>
        ) : null}

        {detectError ? (
          <StatusNotice tone="error" title="Region detection failed">
            {detectError}
          </StatusNotice>
        ) : null}

        {detectWarnings.length > 0 ? (
          <StatusNotice tone="warning" title="Detection notes">
            <ul>
              {detectWarnings.map((warning, index) => (
                <li key={index}>{warning}</li>
              ))}
            </ul>
          </StatusNotice>
        ) : null}

        {hasDetected && !detecting && !detectError && proposals.length === 0 ? (
          <StatusNotice tone="empty" title="No regions detected">
            You can draw them manually using the region type buttons below, or try another
            photo.
          </StatusNotice>
        ) : null}

        <div className="type-chips" role="group" aria-label="Region type">
          {REGION_TYPES.map((type) => {
            const active = drawType === type.value
            return (
              <button
                key={type.value}
                type="button"
                className={`chip${active ? ' active' : ''}`}
                aria-pressed={active}
                onClick={() => handleSelectType(type.value)}
              >
                <span className="chip-dot" style={{ backgroundColor: type.color }} />
                {type.label}
              </button>
            )
          })}
        </div>

        {!regionsLoaded ? (
          <StatusNotice tone="loading" title="Loading regions…" busy>
            Fetching the regions and designs saved for this photo.
          </StatusNotice>
        ) : loadError ? (
          <StatusNotice tone="error" title="Could not load your regions">
            {loadError}
          </StatusNotice>
        ) : (
          <p className="region-hint">{regionHint}</p>
        )}

        {drawing ? (
          <div className="region-actions">
            <button
              type="button"
              className="button secondary"
              onClick={handleUndoPoint}
              disabled={draft.length === 0 || savingRegion}
            >
              Undo point
            </button>
            <button
              type="button"
              className="button primary"
              onClick={handleFinish}
              disabled={savingRegion || draft.length < 3 || !regionsLoaded}
            >
              {savingRegion ? 'Saving…' : 'Finish'}
            </button>
          </div>
        ) : null}

        {regionError ? <StatusNotice tone="error">{regionError}</StatusNotice> : null}

        {editError ? <StatusNotice tone="error">{editError}</StatusNotice> : null}

        {regions.length > 0 ? (
          <ul className="region-list">
            {regions.map((region) => {
              const meta = regionTypeMeta(region.type)
              const assignedItem = assignments.find((item) => item.region_id === region.id)
              const assignedId = assignedItem?.material_id ?? ''
              const assignedMaterial = materialsById.get(assignedId)
              const allowedMaterials = materialsForRegionType(materials, region.type)
              const paintOptions = allowedMaterials.filter(
                (material) => material.category === 'paint',
              )
              const textureOptions = allowedMaterials.filter(
                (material) => material.category === 'texture',
              )
              const customColor = assignedItem?.color ?? DEFAULT_CUSTOM_COLOR
              const swatchColor =
                assignedId === CUSTOM_PAINT_ID ? customColor : assignedMaterial?.hex
              return (
                <li key={region.id} className="region-item">
                  <span
                    className="region-swatch"
                    style={{ backgroundColor: meta.color }}
                  />
                  <span className="region-name">{meta.label}</span>
                  <span className="region-item-meta">{region.points.length} pts</span>
                  <div className="material-picker">
                    {assignedMaterial ? (
                      assignedMaterial.category === 'texture' ? (
                        <ApiImage
                          className="material-chip"
                          url={materialTextureUrl(assignedMaterial.id)}
                          alt=""
                        />
                      ) : (
                        <span
                          className="material-chip"
                          style={{ backgroundColor: swatchColor }}
                        />
                      )
                    ) : null}
                    <select
                      className="material-select"
                      value={assignedId}
                      aria-label={`Material for ${meta.label} region`}
                      disabled={
                        savingDesignId !== null || allowedMaterials.length === 0 || !selectedDesign
                      }
                      onChange={(event) =>
                        handleMaterialChange(region.id, event.target.value)
                      }
                    >
                      <option value="">No material</option>
                      {paintOptions.length > 0 ? (
                        <optgroup label="Paint">
                          {paintOptions.map((material) => (
                            <option key={material.id} value={material.id}>
                              {material.name}
                            </option>
                          ))}
                        </optgroup>
                      ) : null}
                      {textureOptions.length > 0 ? (
                        <optgroup label="Textures">
                          {textureOptions.map((material) => (
                            <option key={material.id} value={material.id}>
                              {material.name}
                            </option>
                          ))}
                        </optgroup>
                      ) : null}
                    </select>
                    {assignedId === CUSTOM_PAINT_ID ? (
                      <input
                        type="color"
                        className="color-input"
                        value={customColor}
                        aria-label={`Custom colour for ${meta.label} region`}
                        disabled={savingDesignId !== null || !selectedDesign}
                        onChange={(event) =>
                          handleMaterialChange(region.id, CUSTOM_PAINT_ID, event.target.value)
                        }
                      />
                    ) : null}
                  </div>
                  {editingRegionId === region.id ? (
                    <>
                      <button
                        type="button"
                        className="button primary small"
                        onClick={handleSaveEdit}
                        disabled={savingEdit}
                      >
                        {savingEdit ? 'Saving…' : 'Save points'}
                      </button>
                      <button
                        type="button"
                        className="button secondary small"
                        onClick={cancelEditing}
                        disabled={savingEdit}
                      >
                        Cancel
                      </button>
                    </>
                  ) : (
                    <>
                      <button
                        type="button"
                        className="button secondary small"
                        onClick={() => startEditingRegion(region)}
                        disabled={
                          editingRegionId !== null ||
                          deletingId === region.id ||
                          accepting !== null
                        }
                        aria-label={`Edit ${meta.label} region points`}
                      >
                        Edit points
                      </button>
                      <button
                        type="button"
                        className="button danger small"
                        onClick={() => handleDeleteRegion(region.id)}
                        disabled={deletingId === region.id || editingRegionId !== null}
                        aria-label={`Delete ${meta.label} region`}
                      >
                        {deletingId === region.id ? 'Deleting…' : 'Delete'}
                      </button>
                    </>
                  )}
                </li>
              )
            })}
          </ul>
        ) : null}
      </section>

      <section className="tool-panel" aria-label="Preview">
        <div className="panel-head">
          <h2>Preview</h2>
          <div className="preview-controls">
            <label className="cleanup-control">
              <span>Clean old stains: {cleanupInput}%</span>
              <input
                type="range"
                min="0"
                max="100"
                step="1"
                value={cleanupInput}
                onChange={(event) => handleCleanupChange(Number(event.target.value))}
                disabled={!selectedDesign}
                aria-label="Clean old stains strength (percent)"
              />
            </label>
            <button
              type="button"
              className="button primary"
              onClick={handleRender}
              disabled={rendering || !selectedDesign}
            >
              {rendering ? 'Rendering…' : selectedRender ? 'Render again' : 'Render'}
            </button>
          </div>
        </div>

        {previewError ? (
          <StatusNotice tone="error" title="Preview update failed">
            {previewError}
          </StatusNotice>
        ) : null}

        {rendering ? (
          <StatusNotice tone="loading" title="Rendering preview…" busy>
            Applying materials and cleaning old stains.
          </StatusNotice>
        ) : null}

        {!rendering && hasRender && !staleRender && renderedImageError ? (
          <StatusNotice tone="error" title="Could not load preview">
            {renderedImageError}
          </StatusNotice>
        ) : null}

        {!rendering && hasRender && !staleRender && !renderedImageError && photoError ? (
          <StatusNotice tone="error" title="Could not load the original photo">
            {photoError}
          </StatusNotice>
        ) : null}

        {!rendering &&
        hasRender &&
        !staleRender &&
        !renderedImageError &&
        !photoError &&
        (renderedImageLoading ||
          !renderedImageUrl ||
          !photoUrl) ? (
          <StatusNotice tone="loading" title="Loading preview…" busy>
            Fetching the rendered image.
          </StatusNotice>
        ) : null}

        {!rendering && hasRender && staleRender ? (
          <StatusNotice tone="info" title="Preview is out of date">
            This design changed since its last render. Press Render again to update the
            preview.
          </StatusNotice>
        ) : null}

        {!rendering && !hasRender ? (
          <StatusNotice tone="empty" title="No preview yet">
            {previewHint}
          </StatusNotice>
        ) : null}

        {hasRender &&
        !staleRender &&
        !rendering &&
        !renderedImageError &&
        !photoError &&
        renderedImageUrl &&
        photoUrl ? (
          <>
            <BeforeAfter
              key={selectedDesign?.id ?? 'none'}
              beforeUrl={photoUrl}
              afterUrl={renderedImageUrl}
            />
            <p className="preview-note">
              Rendered in {(selectedRender.duration_ms / 1000).toFixed(2)} s · drag the
              slider to compare before and after.
            </p>
          </>
        ) : null}
      </section>

      <EstimatePanel
        photo={photo}
        regions={regions}
        design={selectedDesign}
        materials={materials}
        ready={regionsLoaded}
      />
    </>
  )
}
