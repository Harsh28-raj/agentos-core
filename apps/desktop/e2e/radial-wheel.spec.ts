import { expect, test } from '@playwright/test'

test('the wheel lights the outer part of a wedge and exposes additional shortcuts', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 320 })
  await page.goto('/?view=radial')
  const wheel = page.getByRole('menu', { name: 'Radial menu' })
  const brief = wheel.getByRole('menuitem', { name: 'Brief' })
  await expect(wheel.getByRole('menuitem', { name: 'Today' })).toHaveAttribute('data-lit', 'true')

  // Hover near Brief's rim, well outside its centered label.
  const bounds = await wheel.boundingBox()
  expect(bounds).not.toBeNull()
  if (!bounds) return
  await page.mouse.move(bounds.x + 281, bounds.y + 160)
  await expect(brief).toHaveAttribute('data-lit', 'true')

  await wheel.getByRole('menuitem', { name: 'More shortcuts' }).click()
  await expect(wheel.getByRole('menuitem', { name: 'Mail' })).toBeVisible()
  await page.keyboard.press('ArrowRight')
  await expect(wheel.getByRole('menuitem', { name: 'Chat' })).toBeFocused()
})
