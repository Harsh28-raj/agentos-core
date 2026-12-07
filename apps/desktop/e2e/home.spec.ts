import { type BrowserContext, expect, type Page, test } from '@playwright/test'

/** SPEC-P1.10 no-lag budget, measured in Chromium against the production build. Outside the Tauri shell the app
 *  shows the "offline" core, which still runs the full WebGL render loop. */

// per-frame render time (SPEC-P1.10); measured 1.4 ms on software WebGL here. CI runners are slower: they pass a
// looser value through CORE_P95_BUDGET_MS.
const RENDER_P95_MS = Number(process.env.CORE_P95_BUDGET_MS ?? 4)
const LONG_TASK_MS = 50

declare global {
  interface Window {
    /** Filled by AiCoreCanvas when the URL has `?perf`. */
    __coreStats?: number[]
  }
}

function collectErrors(page: Page): string[] {
  const errors: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })
  page.on('pageerror', (error) => errors.push(error.message))
  return errors
}

// Not the day's first open, so the shell starts on Home (on the Brief otherwise, SPEC-P6.5). Same key and day format
// as features/brief/firstOfDay.ts; init scripts run in the page, so it can't be imported here.
const startOnHome = (target: Page | BrowserContext) =>
  target.addInitScript(() => localStorage.setItem('brief.lastOpened', new Date().toLocaleDateString('en-CA')))

test.beforeEach(({ page }) => startOnHome(page))

test('home renders the 3D core without errors and within the frame budget', async ({ page }) => {
  const errors = collectErrors(page)
  await page.addInitScript(() => {
    const longTasks: number[] = []
    ;(window as unknown as { __longTasks: number[] }).__longTasks = longTasks
    new PerformanceObserver((list) => list.getEntries().forEach((entry) => longTasks.push(entry.duration))).observe({
      type: 'longtask',
      buffered: true,
    })
  })
  await page.goto('/?perf')

  await expect(page.getByTestId('core-state')).toHaveText(/Core offline/)
  await expect(page.getByTestId('app-info')).toHaveText('Running outside the desktop shell')
  await expect(page.getByTestId('core-3d').locator('canvas')).toBeVisible()

  const loadedAt = await page.evaluate(() => performance.now())
  await page.waitForTimeout(3000)
  const { frames, longTasks } = await page.evaluate((after) => {
    const w = window as unknown as { __coreStats?: number[]; __longTasks: number[] }
    const entries = performance.getEntriesByType('longtask').filter((e) => e.startTime > after)
    return { frames: [...(w.__coreStats ?? [])], longTasks: entries.map((e) => e.duration) }
  }, loadedAt)

  const sorted = [...frames].sort((a, b) => a - b)
  const p95 = sorted[Math.floor(sorted.length * 0.95)] ?? Infinity
  const fps = frames.length / 3
  console.log(`core frames: ${frames.length} in ~3 s (${fps.toFixed(1)} fps incl. warm-up), render p95 ${p95.toFixed(2)} ms, long tasks after load: ${longTasks.length}`)

  expect(frames.length).toBeGreaterThan(30) // the loop runs (cap: 30 fps)
  expect(fps).toBeLessThanOrEqual(32) // and stays capped
  expect(p95).toBeLessThan(RENDER_P95_MS)
  expect(longTasks.filter((d) => d > LONG_TASK_MS)).toEqual([])
  expect(errors).toEqual([])
})

test('the core stops rendering while the window is hidden', async ({ page }) => {
  await page.goto('/?perf')
  await expect(page.getByTestId('core-3d').locator('canvas')).toBeVisible()
  await page.waitForTimeout(500)
  await page.evaluate(() => {
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => true })
    document.dispatchEvent(new Event('visibilitychange'))
  })
  const before = await page.evaluate(() => window.__coreStats?.length ?? 0)
  await page.waitForTimeout(1000)
  const after = await page.evaluate(() => window.__coreStats?.length ?? 0)
  expect(after - before).toBeLessThanOrEqual(1) // at most the frame in flight
})

test('reduced motion renders a still core (no loop)', async ({ browser }) => {
  const context = await browser.newContext({ reducedMotion: 'reduce' })
  await startOnHome(context)
  const page = await context.newPage()
  await page.goto('/?perf')
  await expect(page.getByTestId('core-3d').locator('canvas')).toBeVisible()
  await page.waitForTimeout(1500)
  const frames = await page.evaluate(() => window.__coreStats?.length ?? 0)
  expect(frames).toBeLessThanOrEqual(3) // initial still frame(s) only
  await context.close()
})

test('settings is reachable by keyboard', async ({ page }) => {
  await page.goto('/')
  const settings = page.getByRole('button', { name: 'Settings' })
  await settings.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Settings' })).toBeVisible()
  await expect(settings).toHaveAttribute('aria-current', 'page')
})
