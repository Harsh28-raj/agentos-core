import { useEffect, useRef } from 'react'
import {
  AdditiveBlending,
  Color,
  IcosahedronGeometry,
  Mesh,
  PerspectiveCamera,
  PlaneGeometry,
  Scene,
  ShaderMaterial,
  WebGLRenderer,
} from 'three'

import type { CoreLook } from './look'
import { CORE_FRAGMENT, CORE_VERTEX, GLOW_FRAGMENT, GLOW_VERTEX } from './shaders'

/** Frame cap at rest (SPEC-P1.10 no-lag budget). */
const FPS = 30
/** Frames arrive a little early or late; without this slack every early one is skipped and 30 fps drops to about 20. */
const FRAME_SLACK_MS = 2
const MAX_PIXEL_RATIO = 1.5
/** How fast uniforms glide to a new look (per second, exponential). */
const EASE_RATE = 3

interface Props {
  look: CoreLook
  size: number
  reducedMotion: boolean
}

declare global {
  interface Window {
    /** Render times in ms, only collected when the URL has `?perf` (Playwright budget test). */
    __coreStats?: number[]
  }
}

/** The animated AI core: one shader sphere + one additive glow plane (2 draw calls). Default export for React.lazy. */
export default function AiCoreCanvas({ look, size, reducedMotion }: Props) {
  const host = useRef<HTMLDivElement>(null)
  const target = useRef(look)
  const redraw = useRef<() => void>(() => {})

  useEffect(() => {
    target.current = look
    redraw.current()
  }, [look])

  useEffect(() => {
    const element = host.current
    if (!element) return
    const scene = createScene()
    const renderer = new WebGLRenderer({ antialias: true, alpha: true, powerPreference: 'high-performance' })
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO))
    renderer.setSize(size, size)
    element.appendChild(renderer.domElement)
    renderer.domElement.setAttribute('aria-hidden', 'true')

    const stats: number[] | null = new URLSearchParams(window.location.search).has('perf') ? [] : null
    if (stats) window.__coreStats = stats
    let time = 0
    let last = -1
    let visible = !document.hidden
    let onScreen = true

    const render = () => {
      const started = stats ? performance.now() : 0
      renderer.render(scene.scene, scene.camera)
      if (stats) {
        stats.push(performance.now() - started)
        if (stats.length > 600) stats.shift()
      }
    }

    const frame = (now: number) => {
      if (last >= 0 && now - last < 1000 / FPS - FRAME_SLACK_MS) return
      const dt = last < 0 ? 0 : Math.min((now - last) / 1000, 0.1)
      last = now
      const look = target.current
      time += dt * look.speed
      scene.ease(look, 1 - Math.exp(-EASE_RATE * dt), time)
      render()
    }

    const update = () => {
      const running = visible && onScreen && !reducedMotion
      last = -1
      renderer.setAnimationLoop(running ? frame : null)
    }

    // Reduced motion (or a look change while paused): one still frame at the target look.
    redraw.current = () => {
      if (reducedMotion || !visible || !onScreen) {
        scene.ease(target.current, 1, time)
        render()
      }
    }

    const onVisibility = () => {
      visible = !document.hidden
      update()
    }
    const observer = new IntersectionObserver(([entry]) => {
      onScreen = entry?.isIntersecting ?? true
      update()
    })
    observer.observe(element)
    document.addEventListener('visibilitychange', onVisibility)
    redraw.current()
    update()

    return () => {
      document.removeEventListener('visibilitychange', onVisibility)
      observer.disconnect()
      renderer.setAnimationLoop(null)
      redraw.current = () => {}
      scene.dispose()
      renderer.dispose()
      renderer.forceContextLoss()
      renderer.domElement.remove()
    }
  }, [size, reducedMotion])

  return <div ref={host} style={{ width: size, height: size }} />
}

/** Scene, camera and the two meshes, created once; `ease` moves the uniforms toward a look without allocating. */
function createScene() {
  const scene = new Scene()
  const camera = new PerspectiveCamera(35, 1, 0.1, 20)
  camera.position.z = 4.6

  const uniforms = {
    uTime: { value: 0 },
    uEnergy: { value: 0.2 },
    uPrimary: { value: new Color('#64748B') },
    uSecondary: { value: new Color('#1E293B') },
  }
  const sphereGeometry = new IcosahedronGeometry(1, 24)
  const sphereMaterial = new ShaderMaterial({
    uniforms,
    vertexShader: CORE_VERTEX,
    fragmentShader: CORE_FRAGMENT,
    transparent: true,
  })
  const sphere = new Mesh(sphereGeometry, sphereMaterial)

  const glowGeometry = new PlaneGeometry(4.2, 4.2)
  const glowMaterial = new ShaderMaterial({
    uniforms: { uPrimary: uniforms.uPrimary, uEnergy: uniforms.uEnergy },
    vertexShader: GLOW_VERTEX,
    fragmentShader: GLOW_FRAGMENT,
    transparent: true,
    depthWrite: false,
    blending: AdditiveBlending,
  })
  const glow = new Mesh(glowGeometry, glowMaterial)
  glow.position.z = -0.6
  glow.renderOrder = -1
  scene.add(glow, sphere)

  const primary = new Color()
  const secondary = new Color()

  return {
    scene,
    camera,
    ease(look: CoreLook, amount: number, time: number) {
      primary.set(look.primary)
      secondary.set(look.secondary)
      uniforms.uPrimary.value.lerp(primary, amount)
      uniforms.uSecondary.value.lerp(secondary, amount)
      uniforms.uEnergy.value += (look.energy - uniforms.uEnergy.value) * amount
      uniforms.uTime.value = time
      sphere.rotation.y = time * 0.4
      sphere.rotation.x = Math.sin(time * 0.3) * 0.15
    },
    dispose() {
      sphereGeometry.dispose()
      sphereMaterial.dispose()
      glowGeometry.dispose()
      glowMaterial.dispose()
    },
  }
}
