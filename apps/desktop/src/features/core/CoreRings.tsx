interface Props {
  size: number
  color: string
}

const TICKS = Array.from({ length: 48 }, (_, i) => i * 7.5)

/** Two thin HUD rings around the core: an outer ring of tick marks and an inner dashed arc ring, turning slowly in
 *  opposite directions. CSS transform animation on its own layer (compositor-only, no WebGL); still under reduced
 *  motion. Decorative. */
export function CoreRings({ size, color }: Props) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="-100 -100 200 200"
      className="pointer-events-none absolute inset-0"
      style={{ color }}
    >
      <g className="origin-center motion-safe:animate-[spin_60s_linear_infinite]" style={{ transformBox: 'fill-box' }}>
        {TICKS.map((angle) => (
          <line
            key={angle}
            x1="0"
            y1={angle % 30 === 0 ? -97 : -95}
            x2="0"
            y2="-91"
            transform={`rotate(${angle})`}
            stroke="currentColor"
            strokeOpacity={angle % 30 === 0 ? 0.7 : 0.3}
            strokeWidth="0.6"
          />
        ))}
      </g>
      <g
        className="origin-center motion-safe:animate-[spin_40s_linear_infinite_reverse]"
        style={{ transformBox: 'fill-box' }}
      >
        <circle r="84" fill="none" stroke="currentColor" strokeOpacity="0.35" strokeWidth="0.5" strokeDasharray="22 10 4 10" />
      </g>
      <circle r="76" fill="none" stroke="currentColor" strokeOpacity="0.12" strokeWidth="0.4" />
    </svg>
  )
}
