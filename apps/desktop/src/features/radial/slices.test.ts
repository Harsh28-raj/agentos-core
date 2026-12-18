import type { ExtensionView } from 'api-client'
import { Bot, Mail, Search } from 'lucide-react'

import { extensionDraft, MAX_SLICES, primaryRadialSlices, radialSlices, type SlicePanel } from './slices'
import { wheelSegments } from './wheelGeometry'

const panels: SlicePanel[] = [
  { id: 'home', title: 'Home', icon: Bot },
  ...['chat', 'search', 'brief', 'mail', 'watches', 'calendar', 'usage', 'health'].map((id) => ({
    id, title: id[0]!.toUpperCase() + id.slice(1), icon: id === 'mail' ? Mail : Search,
  })),
]

const ext = (id: string, overrides: Partial<ExtensionView> = {}) =>
  ({ id, name: id.toUpperCase(), enabled: true, ui_slot: 'radial', ...overrides }) as ExtensionView

describe('radialSlices', () => {
  it('arranges six primary shortcuts in the reference order', () => {
    const shortcuts = primaryRadialSlices(panels)
    expect(shortcuts.map(({ id }) => id)).toEqual(['home', 'brief', 'calendar', 'health', 'search', 'chat'])
    expect(shortcuts[0]).toMatchObject({ label: 'Today', target: { panel: 'home' } })
  })

  it('fills the ring with the built-ins in order, never Home', () => {
    const slices = radialSlices(panels)
    expect(slices.map((s) => s.id)).toEqual(['chat', 'search', 'brief', 'mail', 'watches', 'calendar', 'usage', 'health'])
    expect(slices[3]).toMatchObject({ label: 'Mail', icon: Mail, target: { panel: 'mail' } })
  })

  it('puts radial extensions first by name, at most 3, and keeps 8 slices', () => {
    const slices = radialSlices(panels, [ext('zeta'), ext('alpha'), ext('mid'), ext('beta')])
    expect(slices).toHaveLength(MAX_SLICES)
    expect(slices.slice(0, 4).map((s) => s.id)).toEqual(['ext:alpha', 'ext:beta', 'ext:mid', 'chat'])
    expect(slices[0]!.target).toEqual({ panel: 'chat', draft: extensionDraft('ALPHA') })
  })

  it('skips disabled and panel-slot extensions and panels this window does not have', () => {
    const slices = radialSlices(panels.filter((p) => p.id !== 'brief'), [
      ext('off', { enabled: false }), ext('panel', { ui_slot: 'panel' }), ext('plain', { ui_slot: null }),
    ])
    expect(slices.map((s) => s.id)).toEqual(['chat', 'search', 'mail', 'watches', 'calendar', 'usage', 'health'])
  })
})

describe('wheelSegments', () => {
  it('places the reference slices clockwise from the top boundary', () => {
    expect(wheelSegments(6).map(({ rotation }) => rotation)).toEqual([30, 90, 150, 210, 270, 330])
    expect(wheelSegments(0)).toEqual([])
  })
})
