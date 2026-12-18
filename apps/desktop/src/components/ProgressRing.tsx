/* A circular reading (SPEC-P1.10d), drawn like Home's CPU gauge. The value is always written in the middle, so the
   ring never carries meaning by colour alone. */
import { cx } from './ui'

interface ProgressRingProps {
  /** 0–100; values outside are clamped. */
  readonly percent: number
  /** Names the meter for assistive tech. Leave it out when the text next to the ring already says the value. */
  readonly label?: string
  /** Shown in red, e.g. a nearly full drive. */
  readonly alarming?: boolean
  readonly className?: string
}

const RADIUS = 42

export function ProgressRing({ percent, label, alarming = false, className }: ProgressRingProps) {
  const value = Math.round(Math.max(0, Math.min(100, percent)))
  const meter = label
    ? { role: 'meter', 'aria-label': label, 'aria-valuenow': value, 'aria-valuemin': 0, 'aria-valuemax': 100 }
    : { 'aria-hidden': true }
  return (
    <div className={cx('progress-ring', className)} data-alarming={alarming} {...meter}>
      <svg viewBox="0 0 100 100" aria-hidden="true" focusable="false">
        <circle className="progress-ring-track" cx="50" cy="50" r={RADIUS} />
        {value > 0 && (
          <circle className="progress-ring-value" cx="50" cy="50" r={RADIUS} pathLength="100"
                  strokeDasharray={`${value} 100`} />
        )}
      </svg>
      <span aria-hidden="true">{value}%</span>
    </div>
  )
}
