/* Browser coverage for the glass destination scenes (SPEC-P1.10d). */
import { expect, test } from '@playwright/test'

const destinations = [
  ['Chat', 'chat', 'signal'],
  ['Brief', 'brief', 'horizon'],
  ['Search', 'search', 'scan'],
  ['Calendar', 'calendar', 'orbit'],
  ['Mail', 'mail', 'packets'],
  ['Health', 'health', 'wave'],
  ['Settings', 'settings', 'controls'],
  ['Watches', 'watches', 'radar'],
  ['AI Usage', 'usage', 'bands'],
  ['Screen time', 'app-usage', 'clock'],
  ['Extensions', 'extensions', 'network'],
] as const

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('agentos.appearance', JSON.stringify({ splash: false, sound: false }))
  })
})

test('every destination has a distinct scene and the original Home stays clear', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/')
  const nav = page.getByRole('navigation', { name: 'Main' })
  const scene = page.getByTestId('workspace-scene')

  await expect(page.getByRole('heading', { name: 'Welcome to AgentOS' })).toBeVisible()
  await expect(scene).toHaveCount(0)

  for (const [label, id, motif] of destinations) {
    const link = nav.getByRole('button', { name: label, exact: true })
    if (!(await link.isVisible())) await nav.getByRole('button', { name: 'More' }).click()
    await link.click()
    await expect(link).toHaveAttribute('aria-current', 'page')
    const layer = page.locator(`[data-testid="workspace-scene"][data-scene="${id}"]`)
    await expect(layer).toHaveAttribute('data-motif', motif)
    await expect(layer.locator('.scene-drift')).toHaveCSS('animation-name', 'none')
    await expect(scene).toHaveCount(1)
  }

  await nav.getByRole('button', { name: 'Home', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Welcome to AgentOS' })).toBeVisible()
  await expect(scene).toHaveCount(0)
})

test('navigation blends the outgoing and incoming backgrounds before settling', async ({ page }) => {
  await page.goto('/')
  const nav = page.getByRole('navigation', { name: 'Main' })
  const scene = page.getByTestId('workspace-scene')

  await nav.getByRole('button', { name: 'Search', exact: true }).click()
  await expect(scene).toHaveCSS('opacity', '1')
  const backdrop = page.locator('.workspace-atmosphere')
  await backdrop.evaluate((element) => {
    const observer = new MutationObserver(() => {
      if (element.querySelectorAll('[data-testid="workspace-scene"]').length < 2) return
      element.setAttribute('data-overlapped', 'true')
      observer.disconnect()
    })
    observer.observe(element, { childList: true })
  })
  await nav.getByRole('button', { name: 'Calendar', exact: true }).click()

  await expect(backdrop).toHaveAttribute('data-overlapped', 'true')
  await expect(scene).toHaveCount(1)
  await expect(scene).toHaveAttribute('data-scene', 'calendar')
  await expect(scene.locator('.scene-drift')).toHaveCSS('animation-name', 'scene-drift')
  const heading = page.getByRole('heading', { name: 'Calendar', exact: true })
  await heading.hover()
  await expect.poll(() => scene.evaluate((layer) =>
    getComputedStyle(layer).getPropertyValue('--parallax-x').trim(),
  )).not.toBe('')
  await expect(heading).toBeVisible()
})

test('the workspace remains reachable at a narrow width', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 760 })
  await page.goto('/')
  await page.getByRole('navigation', { name: 'Main' }).getByRole('button', { name: 'Settings', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeVisible()
  await expect(page.getByRole('region', { name: 'Appearance' })).toBeVisible()
  await expect.poll(() => page.getByRole('main').evaluate((node) => node.scrollWidth - node.clientWidth)).toBeLessThanOrEqual(1)
})
