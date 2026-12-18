/* Page themes share the AgentOS spectrum while making each destination easy to recognize. */
import type { CSSProperties } from 'react'

export const SCENES = {
  chat: { motif: 'signal', hue: 198, secondary: 260 },
  brief: { motif: 'horizon', hue: 254, secondary: 35 },
  search: { motif: 'scan', hue: 185, secondary: 225 },
  calendar: { motif: 'orbit', hue: 219, secondary: 268 },
  mail: { motif: 'packets', hue: 204, secondary: 168 },
  health: { motif: 'wave', hue: 165, secondary: 200 },
  settings: { motif: 'controls', hue: 229, secondary: 272 },
  watches: { motif: 'radar', hue: 267, secondary: 218 },
  usage: { motif: 'bands', hue: 247, secondary: 196 },
  'app-usage': { motif: 'clock', hue: 204, secondary: 275 },
  extensions: { motif: 'network', hue: 280, secondary: 192 },
} as const

export type SceneTheme = (typeof SCENES)[keyof typeof SCENES]
export type SceneMotif = SceneTheme['motif']

export function sceneFor(id: string): SceneTheme | undefined {
  return Object.hasOwn(SCENES, id) ? SCENES[id as keyof typeof SCENES] : undefined
}

export function sceneColors(theme: SceneTheme): CSSProperties {
  return { '--scene-hue': theme.hue, '--scene-secondary': theme.secondary } as CSSProperties
}
