import { useApiBlob } from './useApiBlob.js'

export default function ApiImage({ url, alt = '', className = '', draggable = false, fallback = null }) {
  const { url: blobUrl, loading, error } = useApiBlob(url)
  if (blobUrl) {
    return <img className={className} src={blobUrl} alt={alt} draggable={draggable} />
  }
  if (fallback) return fallback
  if (loading) {
    return (
      <span
        className={`${className} image-placeholder image-loading`}
        role={alt ? 'img' : undefined}
        aria-label={alt || undefined}
        aria-hidden={alt ? undefined : 'true'}
      />
    )
  }
  return (
    <span
      className={`${className} image-placeholder image-error`}
      role={alt ? 'img' : undefined}
      aria-label={alt ? `${alt} could not be loaded` : undefined}
      title={error || undefined}
      aria-hidden={alt ? undefined : 'true'}
    />
  )
}
