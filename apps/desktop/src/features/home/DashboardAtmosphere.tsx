/* Animated backdrop of Home (SPEC-P1.10c): one canvas, paused while the window is hidden, one still frame under
   reduced motion. */
import { useReducedMotion } from 'motion/react'
import { useEffect, useRef } from 'react'

import { createAtmosphere } from './atmosphere'

/** 30 fps, less a little slack for frames that arrive early. */
const FRAME_MS = 1000 / 30 - 2
const MAX_PIXEL_RATIO = 1.5
/** A moment where the ribbons and hills are well spread: the first frame, and the still one. */
const START_TIME = 12

export function DashboardAtmosphere() {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const still = useReducedMotion() ?? false

  useEffect(() => {
    const canvas = canvasRef.current
    const context = canvas?.getContext('2d')
    if (!canvas || !context) return // the CSS light behind it stays
    const draw = createAtmosphere(context)
    let time = START_TIME
    let last = 0
    let request = 0

    const paint = () => draw(time, canvas.clientWidth, canvas.clientHeight)
    const frame = (now: number) => {
      request = requestAnimationFrame(frame)
      const elapsed = now - last
      if (elapsed < FRAME_MS) return
      last = now
      time += Math.min(elapsed, 100) / 1000
      paint()
    }
    const resize = () => {
      const ratio = Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO)
      canvas.width = Math.round(canvas.clientWidth * ratio)
      canvas.height = Math.round(canvas.clientHeight * ratio)
      context.setTransform(ratio, 0, 0, ratio, 0, 0)
      paint()
    }
    const run = () => {
      cancelAnimationFrame(request)
      if (!still && !document.hidden) request = requestAnimationFrame(frame)
    }

    const observer = new ResizeObserver(resize)
    observer.observe(canvas)
    document.addEventListener('visibilitychange', run)
    run()
    return () => {
      cancelAnimationFrame(request)
      observer.disconnect()
      document.removeEventListener('visibilitychange', run)
    }
  }, [still])

  return (
    <div className="command-atmosphere" aria-hidden="true">
      <canvas ref={canvasRef} data-testid="home-atmosphere" />
    </div>
  )
}
