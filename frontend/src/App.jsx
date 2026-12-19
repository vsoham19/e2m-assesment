import { useEffect, useRef, useState } from 'react'
import { listMaterials, listPhotos, uploadPhoto } from './api.js'
import ApiImage from './ApiImage.jsx'
import { FLOW_STEPS, flowGuide } from './flow.js'
import PhotoStage from './PhotoStage.jsx'
import StatusNotice from './StatusNotice.jsx'

const ACCEPTED_TYPES = ['image/jpeg', 'image/png', 'image/webp']
const MAX_BYTES = 15 * 1024 * 1024

export default function App() {
  const [photos, setPhotos] = useState([])
  const [materials, setMaterials] = useState([])
  const [selectedId, setSelectedId] = useState(null)
  const [initialLoading, setInitialLoading] = useState(true)
  const [loadError, setLoadError] = useState(null)
  const [busy, setBusy] = useState(false)
  const [dragging, setDragging] = useState(false)
  const [uploadError, setUploadError] = useState(null)
  const [flowProgress, setFlowProgress] = useState(null)
  const inputRef = useRef(null)

  useEffect(() => {
    let cancelled = false
    Promise.all([listPhotos(), listMaterials()])
      .then(([photoItems, materialItems]) => {
        if (cancelled) return
        setPhotos(photoItems)
        setMaterials(materialItems)
        if (photoItems.length > 0) setSelectedId(photoItems[0].id)
        setInitialLoading(false)
      })
      .catch(() => {
        if (!cancelled) {
          setLoadError('Could not reach the server. Is the backend running?')
          setInitialLoading(false)
        }
      })
    return () => {
      cancelled = true
    }
  }, [])

  const selected = photos.find((photo) => photo.id === selectedId) ?? null
  const guide = flowGuide({
    hasPhoto: Boolean(selected),
    scaleSaved: Boolean(selected?.scale),
    regionsLoaded: flowProgress?.regionsLoaded ?? false,
    regionCount: flowProgress?.regionCount ?? 0,
    assignmentCount: flowProgress?.assignmentCount ?? 0,
  })

  async function handleFiles(fileList) {
    const file = fileList && fileList[0]
    if (!file) return
    if (!ACCEPTED_TYPES.includes(file.type)) {
      setUploadError('Unsupported file type. Use JPEG, PNG or WebP.')
      return
    }
    if (file.size > MAX_BYTES) {
      setUploadError('File is too large. Maximum size is 15 MB.')
      return
    }

    setBusy(true)
    setUploadError(null)
    try {
      const photo = await uploadPhoto(file)
      setFlowProgress(null)
      setPhotos((current) => [photo, ...current])
      setSelectedId(photo.id)
    } catch (err) {
      setUploadError(err.message)
    } finally {
      setBusy(false)
      if (inputRef.current) inputRef.current.value = ''
    }
  }

  function handlePhotoUpdated(updated) {
    setPhotos((current) =>
      current.map((photo) => (photo.id === updated.id ? updated : photo)),
    )
  }

  function selectPhoto(photoId) {
    setFlowProgress(null)
    setSelectedId(photoId)
  }

  function openPicker() {
    if (!busy && !initialLoading) inputRef.current?.click()
  }

  function handleDragOver(event) {
    event.preventDefault()
    if (!busy && !initialLoading) setDragging(true)
  }

  function handleDragLeave(event) {
    if (!event.currentTarget.contains(event.relatedTarget)) setDragging(false)
  }

  function handleDrop(event) {
    event.preventDefault()
    setDragging(false)
    if (!busy && !initialLoading) handleFiles(event.dataTransfer.files)
  }

  return (
    <main className="app">
      <header className="header">
        <p className="eyebrow">House renovation planner</p>
        <h1>{selected ? 'Plan your house renovation' : 'Upload a photo of your house'}</h1>
        <p className="subtitle">
          Set the scale, outline regions, compare several material designs with
          before/after previews and indicative costs, and download a report for the
          selected design.
        </p>
      </header>

      <nav className="flow-guide" aria-label="Renovation steps">
        <ol className="flow-steps">
          {FLOW_STEPS.map((step, index) => {
            const state =
              index < guide.index ? 'done' : index === guide.index ? 'current' : 'upcoming'
            return (
              <li
                key={step.id}
                className={`flow-step ${state}`}
                aria-current={state === 'current' ? 'step' : undefined}
              >
                <span className="flow-step-number" aria-hidden="true">
                  {index + 1}
                </span>
                <span className="flow-step-label">{step.label}</span>
              </li>
            )
          })}
        </ol>
        <p className="flow-hint" role="status">
          {guide.hint}
        </p>
      </nav>

      <input
        ref={inputRef}
        type="file"
        accept={ACCEPTED_TYPES.join(',')}
        className="visually-hidden"
        onChange={(event) => handleFiles(event.target.files)}
      />

      {selected ? (
        <section className="preview-card">
          <PhotoStage
            key={selected.id}
            photo={selected}
            materials={materials}
            onPhotoUpdated={handlePhotoUpdated}
            onProgress={setFlowProgress}
          />
          <div className="preview-meta">
            <div>
              <p className="preview-name">{selected.filename}</p>
              <p className="preview-dims">
                {selected.width} × {selected.height} px
              </p>
            </div>
            <button type="button" className="button secondary" onClick={openPicker} disabled={busy}>
              {busy ? 'Uploading…' : 'Upload another photo'}
            </button>
          </div>
        </section>
      ) : null}

      <section className="upload-panel" aria-label="Upload">
        <div className="panel-head">
          <h2>Upload</h2>
        </div>
        {loadError ? (
          <StatusNotice tone="error" title="Could not load your photos">
            {loadError}
          </StatusNotice>
        ) : null}
        <div
          className={`dropzone${dragging ? ' dragging' : ''}${busy ? ' busy' : ''}${
            uploadError ? ' has-error' : ''
          }`}
          role="button"
          tabIndex={0}
          aria-label="Upload a photo"
          aria-busy={busy || initialLoading}
          aria-disabled={initialLoading || busy}
          onClick={openPicker}
          onKeyDown={(event) => {
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault()
              openPicker()
            }
          }}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
        >
          {initialLoading ? (
            <StatusNotice tone="loading" title="Loading your photos…" busy>
              Fetching your saved photos and materials.
            </StatusNotice>
          ) : busy ? (
            <StatusNotice tone="loading" title="Uploading photo…" busy>
              Sending your photo and checking its quality.
            </StatusNotice>
          ) : (
            <>
              <p className="dropzone-title">Drag a photo here, or tap to choose a file</p>
              <p className="dropzone-hint">JPEG, PNG or WebP · up to 15 MB</p>
              {photos.length === 0 && !uploadError && !loadError ? (
                <StatusNotice tone="empty" title="No photos yet">
                  Add your first house photo to start the guided flow.
                </StatusNotice>
              ) : null}
            </>
          )}
          {uploadError && !busy && !initialLoading ? (
            <StatusNotice tone="error" title="Upload failed">
              {uploadError}
            </StatusNotice>
          ) : null}
        </div>
      </section>

      {photos.length > 0 ? (
        <section className="recent">
          <h2>Your photos</h2>
          <div className="thumbs">
            {photos.map((photo) => (
              <button
                key={photo.id}
                type="button"
                className={`thumb${photo.id === selectedId ? ' active' : ''}`}
                aria-label={`Show ${photo.filename}`}
                aria-pressed={photo.id === selectedId}
                onClick={() => selectPhoto(photo.id)}
              >
                <ApiImage url={photo.image_url} alt="" />
              </button>
            ))}
          </div>
        </section>
      ) : null}
    </main>
  )
}
