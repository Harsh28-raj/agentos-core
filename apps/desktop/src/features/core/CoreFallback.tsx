import type { CoreLook } from './look'

interface Props {
  look: CoreLook
  size: number
}

/** CSS-only core: shown while the WebGL chunk loads and wherever WebGL is unavailable. Same silhouette as the 3D
 *  core so the swap is invisible. Breathes unless the user prefers reduced motion. */
export function CoreFallback({ look, size }: Props) {
  const orb = size * 0.46
  return (
    <div aria-hidden="true" className="relative grid place-items-center" style={{ width: size, height: size }}>
      <div
        className="absolute rounded-full blur-2xl"
        style={{ width: orb * 1.6, height: orb * 1.6, background: look.primary, opacity: 0.12 + look.energy * 0.15 }}
      />
      <div
        data-testid="core-fallback"
        className="rounded-full motion-safe:animate-[core-breathe_4s_ease-in-out_infinite]"
        style={{
          width: orb,
          height: orb,
          background: `radial-gradient(circle at 35% 30%, ${look.primary}, ${look.secondary} 70%)`,
          boxShadow: `0 0 ${24 + look.energy * 40}px ${look.primary}66, inset 0 0 24px ${look.primary}55`,
        }}
      />
    </div>
  )
}
