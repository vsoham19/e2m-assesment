import { useEffect, useState } from 'react'
import { fetchAuthenticatedBlob } from './api.js'

export function useApiBlob(url) {
  const [state, setState] = useState({
    url: null,
    loading: Boolean(url),
    error: null,
  })

  useEffect(() => {
    if (!url) {
      setState({ url: null, loading: false, error: null })
      return undefined
    }
    let cancelled = false
    let objectUrl = null
    setState({ url: null, loading: true, error: null })
    fetchAuthenticatedBlob(url)
      .then((blob) => {
        if (cancelled) return
        objectUrl = URL.createObjectURL(blob)
        setState({ url: objectUrl, loading: false, error: null })
      })
      .catch((error) => {
        if (cancelled) return
        setState({ url: null, loading: false, error: error.message })
      })
    return () => {
      cancelled = true
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [url])

  return state
}
