import { useRef, useState } from 'react'

export default function BeforeAfter({ beforeUrl, afterUrl }) {
  const [position, setPosition] = useState(50)
  const frameRef = useRef(null)
  const draggingRef = useRef(false)

  function updateFromClientX(clientX) {
    const frame = frameRef.current
    if (!frame) return
    const rect = frame.getBoundingClientRect()
    if (rect.width <= 0) return
    const next = ((clientX - rect.left) / rect.width) * 100
    setPosition(Math.min(100, Math.max(0, Math.round(next))))
  }

  function handlePointerDown(event) {
    if (event.pointerType === 'mouse' && event.button !== 0) return
    draggingRef.current = true
    event.currentTarget.setPointerCapture?.(event.pointerId)
    updateFromClientX(event.clientX)
  }

  function handlePointerMove(event) {
    if (!draggingRef.current) return
    updateFromClientX(event.clientX)
  }

  function endDrag(event) {
    draggingRef.current = false
    if (event.currentTarget.hasPointerCapture?.(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId)
    }
  }

  return (
    <div className="compare">
      <div
        className="compare-frame"
        ref={frameRef}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
      >
        <img className="compare-base" src={beforeUrl} alt="Before renovation" draggable={false} />
        <img
          className="compare-overlay"
          src={afterUrl}
          alt="After renovation"
          draggable={false}
          style={{ clipPath: `inset(0 0 0 ${position}%)` }}
        />
        <span className="compare-badge left">Before</span>
        <span className="compare-badge right">After</span>
        <span className="compare-handle" style={{ left: `${position}%` }} aria-hidden="true" />
      </div>
      <input
        className="compare-range"
        type="range"
        min="0"
        max="100"
        step="1"
        value={position}
        onChange={(event) => setPosition(Number(event.target.value))}
        aria-label="Drag to compare before and after"
      />
    </div>
  )
}
