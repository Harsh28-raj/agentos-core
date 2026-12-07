import type { ExtensionView } from 'api-client'
import { type LucideIcon, Puzzle } from 'lucide-react'

import type { RadialTarget } from '../../lib/tauri'

/** One button on the ring (SPEC-P6.1). `target` is what the main window opens. */
export interface RadialSlice {
  id: string
  label: string
  icon: LucideIcon
  target: RadialTarget
}

/** What a slice needs from a panel: no component, so the menu window stays independent of panel code. */
export interface SlicePanel {
  id: string
  title: string
  icon: LucideIcon
}

export const MAX_SLICES = 8
export const MAX_EXTENSION_SLICES = 3

/** Built-in slices, in ring order (12 o'clock first, clockwise). */
export const BUILTIN_SLICE_IDS = ['chat', 'search', 'brief', 'mail', 'watches', 'calendar', 'usage', 'health'] as const

/** Text an extension slice puts in the chat composer: the user finishes the request (never sent by itself). */
export const extensionDraft = (name: string) => `Using ${name}: `

/** Enabled extensions that ask for a radial slot come first (by name, at most 3), then built-ins up to 8.
 *  An extension adds a label only: its own code never runs in the menu (D-53). */
export function radialSlices(panels: readonly SlicePanel[], extensions: readonly ExtensionView[] = []): RadialSlice[] {
  const fromExtensions: RadialSlice[] = extensions
    .filter((ext) => ext.enabled && ext.ui_slot === 'radial')
    .toSorted((a, b) => a.name.localeCompare(b.name))
    .slice(0, MAX_EXTENSION_SLICES)
    .map((ext) => ({
      id: `ext:${ext.id}`,
      label: ext.name,
      icon: Puzzle,
      target: { panel: 'chat', draft: extensionDraft(ext.name) },
    }))
  const byId = new Map(panels.map((panel) => [panel.id, panel]))
  const builtins: RadialSlice[] = BUILTIN_SLICE_IDS.flatMap((id) => {
    const panel = byId.get(id)
    return panel ? [{ id, label: panel.title, icon: panel.icon, target: { panel: id } }] : []
  })
  return [...fromExtensions, ...builtins].slice(0, MAX_SLICES)
}

/** Centre offsets of `n` buttons on a circle of `radius` px: the first at 12 o'clock, then clockwise. */
export function slicePositions(n: number, radius: number): { x: number; y: number }[] {
  return Array.from({ length: n }, (_, i) => {
    const angle = -Math.PI / 2 + (2 * Math.PI * i) / n
    return { x: Math.round(radius * Math.cos(angle) * 100) / 100, y: Math.round(radius * Math.sin(angle) * 100) / 100 }
  })
}
