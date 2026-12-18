/* Geometry shared by the shortcut wheel artwork and its clipped buttons (SPEC-P1.10d). */
const CENTER = 160
const OUTER_RADIUS = 130
const INNER_RADIUS = 56
const LABEL_RADIUS = 95
const HALF_GAP_DEGREES = 1.8

function point(radius: number, degrees: number): [number, number] {
  const radians = (degrees * Math.PI) / 180
  return [CENTER + radius * Math.cos(radians), CENTER + radius * Math.sin(radians)]
}

function wedgePath(start: number, end: number) {
  const large = end - start > 180 ? 1 : 0
  const outerStart = point(OUTER_RADIUS, start)
  const outerEnd = point(OUTER_RADIUS, end)
  const innerStart = point(INNER_RADIUS, start)
  const innerEnd = point(INNER_RADIUS, end)
  return [
    `M ${outerStart.join(' ')}`,
    `A ${OUTER_RADIUS} ${OUTER_RADIUS} 0 ${large} 1 ${outerEnd.join(' ')}`,
    `L ${innerEnd.join(' ')}`,
    `A ${INNER_RADIUS} ${INNER_RADIUS} 0 ${large} 0 ${innerStart.join(' ')} Z`,
  ].join(' ')
}

export function wheelSegments(count: number) {
  if (!count) return []
  const span = 360 / count
  return Array.from({ length: count }, (_, index) => {
    const start = -90 + index * span
    const angle = start + span / 2
    const [x, y] = point(LABEL_RADIUS, angle)
    return {
      path: wedgePath(start + HALF_GAP_DEGREES, start + span - HALF_GAP_DEGREES),
      x,
      y,
      rotation: angle + 90,
    }
  })
}
