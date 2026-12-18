/* Verify the dashboard layout at desktop and narrow viewport sizes (SPEC-P1.10c). */
import { expect, type Locator, test } from '@playwright/test'

const VIEWPORTS = [
  { width: 2560, height: 1080, wide: true },
  { width: 1920, height: 1080, wide: true },
  { width: 1720, height: 760, wide: true },
  { width: 1100, height: 720, wide: true },
  { width: 1080, height: 1920, wide: true },
  { width: 720, height: 650, wide: false },
  { width: 390, height: 844, wide: false },
] as const

/** The main window's size in tauri.conf.json. */
const DEFAULT_WINDOW = { width: 1100, height: 720 }

const WIDGET_TITLES = ['Assistant', "Today's Brief", 'Calendar', 'System Health'] as const
const GEOMETRY_TOLERANCE_PX = 4

test.use({ reducedMotion: 'reduce' })

test.beforeEach(async ({ page }) => {
  // Keep the intro from covering the dashboard: every test opens the page and skips it.
  await page.goto('/')
  await page.getByRole('button', { name: 'Skip intro' }).click()
})

for (const { width, height, wide } of VIEWPORTS) {
  test(`Home widgets fit and remain reachable at ${width} × ${height}`, async ({ page }) => {
    await page.setViewportSize({ width, height })

    const main = page.getByRole('main')
    const dashboard = main.getByRole('region', { name: 'Dashboard widgets' })
    const hero = dashboard.locator('.command-hero')

    await expect(hero.getByRole('heading', { name: /^Welcome to / })).toBeVisible()
    await expect(dashboard.getByRole('textbox', { name: 'Ask the assistant' })).toBeVisible()
    await expect(page.getByRole('navigation', { name: 'Main' }).getByRole('button', { name: 'Home', exact: true }))
      .toHaveAttribute('aria-current', 'page')

    if (wide) {
      const card = (title: typeof WIDGET_TITLES[number]) => dashboard.getByRole('article', { name: title, exact: true })
      const [heroBox, assistant, brief, calendar, health] = await Promise.all([
        bounds(hero),
        bounds(card('Assistant')),
        bounds(card("Today's Brief")),
        bounds(card('Calendar')),
        bounds(card('System Health')),
      ])
      expect(Math.abs(heroBox.y - assistant.y)).toBeLessThanOrEqual(GEOMETRY_TOLERANCE_PX)
      expect(heroBox.x + heroBox.width).toBeLessThanOrEqual(assistant.x + GEOMETRY_TOLERANCE_PX)
      expect(brief.y + GEOMETRY_TOLERANCE_PX).toBeGreaterThanOrEqual(assistant.y + assistant.height)
      expect(Math.abs(brief.y - calendar.y)).toBeLessThanOrEqual(GEOMETRY_TOLERANCE_PX)
      expect(Math.abs(brief.y - health.y)).toBeLessThanOrEqual(GEOMETRY_TOLERANCE_PX)
      expect(brief.x + brief.width).toBeLessThanOrEqual(calendar.x + GEOMETRY_TOLERANCE_PX)
      expect(calendar.x + calendar.width).toBeLessThanOrEqual(health.x + GEOMETRY_TOLERANCE_PX)
    }

    for (const title of [...WIDGET_TITLES, 'Tools']) {
      const heading = main.getByRole('heading', { name: title, exact: true })
      await heading.scrollIntoViewIfNeeded()
      await expect(heading).toBeInViewport()
    }

    await expect.poll(() => main.evaluate((node) => node.scrollWidth - node.clientWidth)).toBeLessThanOrEqual(1)
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1)
  })
}

test('Home fits the default window without scrolling', async ({ page }) => {
  await page.setViewportSize(DEFAULT_WINDOW)
  await expect(page.getByRole('heading', { name: 'Tools', exact: true })).toBeVisible()
  await expect.poll(() => page.getByRole('main').evaluate((node) => node.scrollHeight - node.clientHeight)).toBeLessThanOrEqual(1)
})

async function bounds(locator: Locator) {
  const rect = await locator.boundingBox()
  if (!rect) throw new Error(`Expected a visible dashboard element: ${locator}`)
  return rect
}
