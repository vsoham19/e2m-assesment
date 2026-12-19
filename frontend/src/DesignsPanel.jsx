import { useEffect, useState } from 'react'
import StatusNotice from './StatusNotice.jsx'

export default function DesignsPanel({
  designs,
  selectedId,
  loading = false,
  loadError = null,
  onSelect,
  onCreate,
  onCopy,
  onRename,
  onDelete,
  children,
}) {
  const [renaming, setRenaming] = useState(false)
  const [nameInput, setNameInput] = useState('')
  const [error, setError] = useState(null)
  const [pending, setPending] = useState(null)

  const selected = designs.find((design) => design.id === selectedId) ?? null
  const atLimit = designs.length >= 5
  const limitNote = atLimit ? 'Maximum of 5 designs reached. Delete one to add another.' : null

  useEffect(() => {
    setRenaming(false)
    setError(null)
  }, [selectedId])

  async function run(kind, action) {
    setPending(kind)
    setError(null)
    try {
      await action()
      return true
    } catch (err) {
      setError(err.message)
      return false
    } finally {
      setPending(null)
    }
  }

  function startRenaming() {
    setNameInput(selected?.name ?? '')
    setRenaming(true)
    setError(null)
  }

  async function submitRename(event) {
    event.preventDefault()
    const name = nameInput.trim()
    if (!name) {
      setError('Design name must not be empty.')
      return
    }
    const ok = await run('rename', () => onRename(name))
    if (ok) setRenaming(false)
  }

  return (
    <section className="tool-panel" aria-label="Designs">
      <div className="panel-head">
        <h2>Designs</h2>
        <div className="design-actions">
          <button
            type="button"
            className="button secondary small"
            onClick={() => run('create', onCreate)}
            disabled={pending !== null || loading || atLimit}
            title={atLimit ? limitNote : 'Create an empty design'}
          >
            New
          </button>
          <button
            type="button"
            className="button secondary small"
            onClick={() => run('copy', onCopy)}
            disabled={pending !== null || loading || atLimit || !selected}
            title={atLimit ? limitNote : 'Create a copy of the selected design'}
          >
            Copy current
          </button>
          <button
            type="button"
            className="button secondary small"
            onClick={startRenaming}
            disabled={pending !== null || loading || !selected || renaming}
          >
            Rename
          </button>
          <button
            type="button"
            className="button danger small"
            onClick={() => run('delete', onDelete)}
            disabled={pending !== null || loading || designs.length <= 1}
            title={
              designs.length <= 1
                ? 'At least one design is required'
                : 'Delete the selected design'
            }
          >
            Delete
          </button>
        </div>
      </div>

      {loading ? (
        <StatusNotice tone="loading" title="Loading designs…" busy>
          Fetching the saved designs for this photo.
        </StatusNotice>
      ) : loadError ? (
        <StatusNotice tone="error" title="Designs unavailable">
          {loadError}
        </StatusNotice>
      ) : (
        <div className="design-tabs" role="tablist" aria-label="Designs">
          {designs.map((design) => (
            <button
              key={design.id}
              type="button"
              role="tab"
              aria-selected={design.id === selectedId}
              className={`design-tab${design.id === selectedId ? ' active' : ''}`}
              onClick={() => onSelect(design.id)}
            >
              {design.name}
            </button>
          ))}
        </div>
      )}

      {renaming ? (
        <form className="rename-form" onSubmit={submitRename}>
          <input
            className="rename-input"
            type="text"
            value={nameInput}
            onChange={(event) => setNameInput(event.target.value)}
            maxLength={60}
            aria-label="Design name"
            disabled={pending !== null}
          />
          <button
            type="submit"
            className="button primary small"
            disabled={pending !== null}
          >
            {pending === 'rename' ? 'Saving…' : 'Save name'}
          </button>
          <button
            type="button"
            className="button secondary small"
            onClick={() => {
              setRenaming(false)
              setError(null)
            }}
            disabled={pending !== null}
          >
            Cancel
          </button>
        </form>
      ) : null}

      {limitNote ? <p className="preview-note">{limitNote}</p> : null}
      {error ? <StatusNotice tone="error">{error}</StatusNotice> : null}

      {children}
    </section>
  )
}
