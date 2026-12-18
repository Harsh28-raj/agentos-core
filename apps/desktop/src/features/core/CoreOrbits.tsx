const ORBITS = [
  { rx: 98, ry: 25, tilt: -13, color: '#6FE9FF', width: 1.1, seconds: 7 },
  { rx: 112, ry: 34, tilt: 11, color: '#A66BFF', width: 0.8, seconds: 11 },
  { rx: 90, ry: 41, tilt: -34, color: '#5B8CFF', width: 0.5, seconds: 9 },
] as const

const PLATFORM = [
  { rx: 30, opacity: 0.9, color: '#B8F6FF' },
  { rx: 48, opacity: 0.75, color: '#5DEAFF' },
  { rx: 64, opacity: 0.5, color: '#5DA8FF' },
  { rx: 82, opacity: 0.6, color: '#8E60FF' },
  { rx: 100, opacity: 0.28, color: '#8E60FF' },
] as const
const PLATFORM_Y = 84

/** Light orbits around the AI core and the projector rings below it (SPEC-P1.10c). Render it once behind and once in
 *  front of the core: each side shows its half of every orbit, so the moving light passes around it. Decorative. */
export function CoreOrbits({ side }: { readonly side: 'behind' | 'front' }) {
  const clip = `core-orbit-${side}`
  return (
    <svg aria-hidden="true" viewBox="-100 -100 200 200" className="core-orbits">
      <defs>
        <clipPath id={clip}>
          <rect x="-130" width="260" height="130" y={side === 'behind' ? -130 : 0} />
        </clipPath>
      </defs>
      {side === 'behind' && <Platform />}
      {ORBITS.map(({ rx, ry, tilt, color, width, seconds }) => {
        const comet = { rx, ry, pathLength: 100, style: { animationDuration: `${seconds}s` } }
        return (
          <g key={tilt} transform={`rotate(${tilt})`} clipPath={`url(#${clip})`} fill="none" stroke={color}>
            <ellipse rx={rx} ry={ry} strokeOpacity={side === 'front' ? 0.75 : 0.3} strokeWidth={width} />
            <ellipse {...comet} className="core-comet core-comet-glow" strokeWidth={width * 5} />
            <ellipse {...comet} className="core-comet" stroke="#F2FDFF" strokeWidth={width * 1.7} />
          </g>
        )
      })}
    </svg>
  )
}

function Platform() {
  return (
    <g>
      <defs>
        <radialGradient id="core-platform-light">
          <stop offset="0" stopColor="#7FF0FF" stopOpacity="0.75" />
          <stop offset="0.45" stopColor="#4D6BFF" stopOpacity="0.28" />
          <stop offset="1" stopColor="#7C4FFF" stopOpacity="0" />
        </radialGradient>
      </defs>
      <ellipse cy={PLATFORM_Y} rx="112" ry="25" fill="url(#core-platform-light)" />
      {PLATFORM.map(({ rx, opacity, color }, index) => (
        <ellipse key={rx} className="core-platform-ring" style={{ animationDelay: `${index * 0.35}s` }} cy={PLATFORM_Y}
          rx={rx} ry={rx * 0.21} fill="none" stroke={color} strokeOpacity={opacity} strokeWidth="0.8" />
      ))}
    </g>
  )
}
