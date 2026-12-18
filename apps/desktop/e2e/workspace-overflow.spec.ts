/* Long text never spills out of the chat history or a page header (SPEC-P1.10d). The page runs against a faked
   desktop backend so the history has real, very long conversation titles; every other request fails and the pages
   show their error state, which is enough for the headers. */
import { expect, type Page, test } from '@playwright/test'

const FAKE_API = 'http://fake.local'
const LONG_TITLE = 'add a meet on the calendar tomorrow from 3pm to 4pm with the whole product design and engineering team please'
const UNBROKEN_TITLE = 'x'.repeat(140)
const DESTINATIONS = ['Chat', 'Brief', 'Search', 'Calendar', 'Mail', 'Health', 'Settings', 'Watches', 'AI Usage', 'Screen time',
  'Extensions'] as const
const VIEWPORTS = [{ width: 1072, height: 720 }, { width: 390, height: 844 }] as const
const TOLERANCE_PX = 1

async function fakeDesktop(page: Page) {
  await page.addInitScript((baseUrl) => {
    localStorage.setItem('agentos.appearance', JSON.stringify({ splash: false, sound: false }))
    let id = 1
    Object.assign(window, {
      isTauri: true,
      __TAURI_EVENT_PLUGIN_INTERNALS__: { unregisterListener() {} },
      __TAURI_INTERNALS__: {
        metadata: { currentWindow: { label: 'main' }, currentWebview: { windowLabel: 'main', label: 'main' } },
        transformCallback: () => id++,
        unregisterCallback: () => {},
        invoke: async (cmd: string) => {
          if (cmd === 'backend_status') return { state: 'ready', baseUrl, token: 't' }
          if (cmd.startsWith('plugin:event|listen')) return id++
          return null
        },
      },
    })
  }, FAKE_API)
  const updated = new Date(Date.now() - 86_400_000).toISOString().slice(0, 19)
  const threads = [LONG_TITLE, UNBROKEN_TITLE, 'hlo'].map((title, index) =>
    ({ thread_id: `t${index}`, title, created_at: updated, updated_at: updated }))
  await page.route(`${FAKE_API}/**`, (route) => {
    const path = new URL(route.request().url()).pathname
    if (path.endsWith('/threads')) return route.fulfill({ json: { threads } })
    if (path.includes('/history/')) return route.fulfill({ json: { history: [], pending: null } })
    return route.fulfill({ status: 503, json: { detail: 'offline' } })
  })
}

async function open(page: Page, label: string) {
  const nav = page.getByRole('navigation', { name: 'Main' })
  const link = nav.getByRole('button', { name: label, exact: true })
  if (!(await link.isVisible())) await nav.getByRole('button', { name: 'More' }).click()
  await link.click()
  await expect(link).toHaveAttribute('aria-current', 'page')
}

/** How far any element inside `selector` reaches past its right edge, in px. */
function spillPx(page: Page, selector: string) {
  return page.locator(selector).first().evaluate((box) => {
    const edge = box.getBoundingClientRect().right
    const reach = Math.max(...[...box.querySelectorAll('*')].map((el) => el.getBoundingClientRect().right))
    return Math.max(box.scrollWidth - box.clientWidth, reach - edge)
  })
}

test.use({ reducedMotion: 'reduce' })

for (const viewport of VIEWPORTS) {
  test(`history and page headers keep long text inside at ${viewport.width} × ${viewport.height}`, async ({ page }) => {
    await page.setViewportSize(viewport)
    await fakeDesktop(page)
    await page.goto('/')

    await open(page, 'Chat')
    const history = page.getByRole('complementary', { name: 'Chat history' })
    await expect(history.getByText(LONG_TITLE)).toBeAttached()
    await expect(history.getByText(UNBROKEN_TITLE)).toBeAttached()
    expect(await spillPx(page, '.chat-history')).toBeLessThanOrEqual(TOLERANCE_PX)

    for (const label of DESTINATIONS) {
      await open(page, label)
      await expect(page.getByRole('heading', { level: 1, name: label, exact: true })).toBeVisible()
      expect(await spillPx(page, '.workspace-header'), `${label} header`).toBeLessThanOrEqual(TOLERANCE_PX)
      expect(await page.getByRole('main').evaluate((main) => main.scrollWidth - main.clientWidth), `${label} page`)
        .toBeLessThanOrEqual(TOLERANCE_PX)
    }
  })
}
