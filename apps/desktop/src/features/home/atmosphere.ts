/* The moving light behind the Home cards: dotted terrain, light ribbons and particles (SPEC-P1.10c).
   Pure drawing code; DashboardAtmosphere owns the canvas and the clock. */

type Rgb = readonly [number, number, number]

const CYAN: Rgb = [70, 220, 255]
const VIOLET: Rgb = [168, 96, 255]
const COLUMNS = 92
const ROWS = 26
const PARTICLE_COUNT = 170
const SPRITE_SIZE = 32
/** Terrain starts here, as a share of the height. */
const HORIZON = 0.62

const rgba = ([r, g, b]: Rgb, alpha: number) => `rgba(${r}, ${g}, ${b}, ${alpha})`
const between = (from: number, to: number, t: number) => Math.round(from + (to - from) * t)
const mix = (a: Rgb, b: Rgb, t: number): Rgb => [between(a[0], b[0], t), between(a[1], b[1], t), between(a[2], b[2], t)]

interface Ribbon {
  /** Centre line, side-to-side sway and distance between strands, as shares of the height. */
  readonly y: number
  readonly sway: number
  readonly gap: number
  readonly strands: number
  readonly waves: number
  /** Negative flows to the left. */
  readonly speed: number
  readonly alpha: number
}

const RIBBONS: readonly Ribbon[] = [
  { y: 0.8, sway: 0.1, gap: 0.011, strands: 7, waves: 5.2, speed: 0.32, alpha: 0.62 },
  { y: 0.9, sway: 0.07, gap: 0.014, strands: 5, waves: 7.4, speed: -0.24, alpha: 0.5 },
  { y: 0.27, sway: 0.13, gap: 0.016, strands: 4, waves: 3.6, speed: 0.2, alpha: 0.24 },
]
const RIBBON_STEPS = 64
const PULSES = 3

/** Evenly scattered without randomness, so a still frame looks the same every time. */
const PARTICLES = Array.from({ length: PARTICLE_COUNT }, (_, i) => ({
  x: (i * 0.61803) % 1,
  y: (i * 0.75488 + 0.13) % 1,
  size: i % 17 === 0 ? 13 : i % 5 === 0 ? 8 : 4.5,
  speed: 0.004 + (i % 7) * 0.0016,
  phase: i * 1.7,
  violet: i % 3 === 0,
}))

function glowSprite(color: Rgb): HTMLCanvasElement {
  const sprite = document.createElement('canvas')
  sprite.width = sprite.height = SPRITE_SIZE
  const context = sprite.getContext('2d')
  if (context) {
    const half = SPRITE_SIZE / 2
    const glow = context.createRadialGradient(half, half, 0, half, half, half)
    glow.addColorStop(0, 'rgba(255, 255, 255, 1)')
    glow.addColorStop(0.16, rgba(color, 0.95))
    glow.addColorStop(0.45, rgba(color, 0.22))
    glow.addColorStop(1, rgba(color, 0))
    context.fillStyle = glow
    context.fillRect(0, 0, SPRITE_SIZE, SPRITE_SIZE)
  }
  return sprite
}

const ribbonY = (ribbon: Ribbon, strand: number, x: number, time: number, height: number) =>
  height * (ribbon.y + strand * ribbon.gap
    + Math.sin(x * ribbon.waves + time * ribbon.speed + strand * 0.17) * ribbon.sway
    + Math.sin(x * ribbon.waves * 2.3 - time * ribbon.speed * 0.7 + strand * 0.3) * ribbon.sway * 0.22)

export type DrawAtmosphere = (time: number, width: number, height: number) => void

/** Returns the frame function. `time` is in seconds; sizes are CSS pixels (the caller sets the pixel ratio). */
export function createAtmosphere(context: CanvasRenderingContext2D): DrawAtmosphere {
  const cyanGlow = glowSprite(CYAN)
  const violetGlow = glowSprite(VIOLET)

  function drawTerrain(time: number, width: number, height: number) {
    const top = height * HORIZON
    const dot = Math.max(1.1, height / 520)
    for (let column = 0; column <= COLUMNS; column += 1) {
      const u = column / COLUMNS
      const edge = 0.3 + Math.abs(u - 0.5) * 1.7 // the hills rise towards both sides
      context.fillStyle = rgba(mix(CYAN, VIOLET, u), 1)
      for (let row = 0; row <= ROWS; row += 1) {
        const depth = row / ROWS
        const wave = Math.sin(u * 10 + time * 0.55 + depth * 4) * 0.62 + Math.sin(u * 19 - time * 0.4 + depth * 7) * 0.38
        const x = width * (0.5 + (u - 0.5) * (1.02 + depth * 0.7))
        const y = top + depth ** 1.45 * (height - top) * 1.08 - wave * edge * height * (0.025 + depth * 0.075)
        const size = dot * (0.8 + depth * 0.9)
        context.globalAlpha = Math.min(1, (0.3 + depth * 0.8) * (0.62 + wave * 0.5) * (0.55 + edge * 0.7))
        context.fillRect(x, y, size, size)
      }
    }
  }

  function drawRibbon(ribbon: Ribbon, time: number, width: number, height: number) {
    const light = context.createLinearGradient(0, 0, width, 0)
    light.addColorStop(0, rgba(CYAN, 0.95))
    light.addColorStop(0.35, rgba(CYAN, 0.25))
    light.addColorStop(0.62, rgba(VIOLET, 0.35))
    light.addColorStop(1, rgba(VIOLET, 0.95))
    context.strokeStyle = light
    const middle = Math.floor(ribbon.strands / 2)
    for (let strand = 0; strand < ribbon.strands; strand += 1) {
      context.beginPath()
      for (let step = 0; step <= RIBBON_STEPS; step += 1) {
        const x = step / RIBBON_STEPS
        context.lineTo(x * width, ribbonY(ribbon, strand, x, time, height))
      }
      if (strand === middle) {
        context.globalAlpha = ribbon.alpha * 0.22
        context.lineWidth = height / 75
        context.stroke()
      }
      context.globalAlpha = Math.min(1, ribbon.alpha * (strand === middle ? 1.5 : 0.75))
      context.lineWidth = strand === middle ? 1.5 : 0.8
      context.stroke()
    }
    drawPulses(ribbon, middle, time, width, height)
  }

  /** Points of light that travel along the middle strand. */
  function drawPulses(ribbon: Ribbon, strand: number, time: number, width: number, height: number) {
    const size = height / 26
    for (let pulse = 0; pulse < PULSES; pulse += 1) {
      const travelled = (time * 0.07 + pulse / PULSES + ribbon.y) % 1
      const x = ribbon.speed > 0 ? travelled : 1 - travelled
      const y = ribbonY(ribbon, strand, x, time, height)
      context.globalAlpha = Math.min(1, ribbon.alpha * 2 * Math.sin(travelled * Math.PI))
      context.drawImage(x < 0.55 ? cyanGlow : violetGlow, x * width - size / 2, y - size / 2, size, size)
    }
  }

  function drawParticles(time: number, width: number, height: number) {
    for (const { x, y, size, speed, phase, violet } of PARTICLES) {
      const rise = (((y - time * speed) % 1) + 1) % 1
      const sway = Math.sin(time * 0.35 + phase) * 0.008
      context.globalAlpha = 0.3 + 0.55 * (0.5 + 0.5 * Math.sin(time * 1.3 + phase))
      context.drawImage(violet ? violetGlow : cyanGlow, (x + sway) * width, rise * height, size, size)
    }
  }

  return (time, width, height) => {
    context.clearRect(0, 0, width, height)
    context.globalCompositeOperation = 'lighter'
    drawTerrain(time, width, height)
    for (const ribbon of RIBBONS) drawRibbon(ribbon, time, width, height)
    drawParticles(time, width, height)
  }
}
