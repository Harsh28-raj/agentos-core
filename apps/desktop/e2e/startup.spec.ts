import { expect, type Page, test } from '@playwright/test'

/** The backdrop canvas as an image (a blank canvas of the same size gives `blank`). */
const sampleAtmosphere = (page: Page) => page.getByTestId('home-atmosphere').evaluate((element) => {
  const canvas = element as HTMLCanvasElement
  const empty = document.createElement('canvas')
  empty.width = canvas.width
  empty.height = canvas.height
  return { image: canvas.toDataURL(), blank: empty.toDataURL() }
})

/** Exercise the production startup sequence with actual browser animation clocks. */
test('the processor scene changes camera angle and reveals the glass dashboard', async ({ page }) => {
  await page.goto('/', { waitUntil: 'domcontentloaded' })
  const board = page.getByTestId('startup-camera')
  const sampleCamera = () => board.evaluate((element) => getComputedStyle(element).transform)
  const firstAngle = await sampleCamera()
  await expect.poll(sampleCamera).not.toBe(firstAngle)
  await expect(page.getByTestId('startup-hologram')).toHaveCount(6)
  await expect(board).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Home', exact: true })).toHaveAttribute('aria-current', 'page')
  const { image } = await sampleAtmosphere(page)
  await expect.poll(async () => (await sampleAtmosphere(page)).image).not.toBe(image)
  for (const title of ['Assistant', "Today's Brief", 'Calendar', 'System Health', 'Tools']) {
    await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible()
  }
})

test('reduced motion provides a still processor scene that can be skipped', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/', { waitUntil: 'domcontentloaded' })
  await expect(page.getByTestId('startup-camera')).toHaveCSS('animation-name', 'none')
  await page.getByRole('button', { name: 'Skip intro' }).click()
  await expect.poll(async () => {
    const { image, blank } = await sampleAtmosphere(page)
    return image !== blank
  }).toBe(true)
  const { image } = await sampleAtmosphere(page)
  await page.waitForTimeout(400)
  expect((await sampleAtmosphere(page)).image).toBe(image)
  await expect(page.getByRole('button', { name: 'Home', exact: true })).toHaveAttribute('aria-current', 'page')
})
