export default function StatusNotice({
  tone = 'info',
  title = null,
  busy = false,
  role,
  className = '',
  children = null,
}) {
  const resolvedRole = role ?? (tone === 'error' ? 'alert' : 'status')
  return (
    <div
      className={`status-notice status-${tone}${className ? ` ${className}` : ''}`}
      role={resolvedRole}
      aria-busy={busy || undefined}
    >
      {busy ? <span className="status-spinner" aria-hidden="true" /> : null}
      <div className="status-content">
        {title ? <p className="status-title">{title}</p> : null}
        {children !== null && children !== undefined ? (
          <div className="status-message">{children}</div>
        ) : null}
      </div>
    </div>
  )
}
