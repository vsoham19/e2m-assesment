export const FLOW_STEPS = [
  { id: 'upload', label: 'Upload' },
  { id: 'scale', label: 'Scale' },
  { id: 'regions', label: 'Regions' },
  { id: 'design', label: 'Design' },
  { id: 'estimate', label: 'Estimate' },
]

const HINTS = {
  upload: 'Upload a photo to start.',
  scale: "Pick a door's top and bottom, then save.",
  regionsLoading: 'Loading your saved regions…',
  regions: 'Draw a region, or press Detect regions.',
  design: 'Choose materials or ask the assistant.',
  estimate: 'Review the estimate, render, and download.',
}

export function flowGuide({
  hasPhoto = false,
  scaleSaved = false,
  regionsLoaded = false,
  regionCount = 0,
  assignmentCount = 0,
} = {}) {
  let index = 0
  let hint = HINTS.upload
  if (hasPhoto) {
    if (!scaleSaved) {
      index = 1
      hint = HINTS.scale
    } else if (!regionsLoaded) {
      index = 2
      hint = HINTS.regionsLoading
    } else if (regionCount === 0) {
      index = 2
      hint = HINTS.regions
    } else if (assignmentCount === 0) {
      index = 3
      hint = HINTS.design
    } else {
      index = 4
      hint = HINTS.estimate
    }
  }
  return { step: FLOW_STEPS[index], index, hint }
}
