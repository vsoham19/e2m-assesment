export function clientToImage(clientX, clientY, rect, naturalWidth, naturalHeight) {
  if (rect.width <= 0 || rect.height <= 0 || naturalWidth <= 0 || naturalHeight <= 0) {
    return { x: 0, y: 0 }
  }
  const x = ((clientX - rect.left) / rect.width) * naturalWidth
  const y = ((clientY - rect.top) / rect.height) * naturalHeight
  return {
    x: Math.round(Math.min(Math.max(x, 0), naturalWidth) * 100) / 100,
    y: Math.round(Math.min(Math.max(y, 0), naturalHeight) * 100) / 100,
  }
}
