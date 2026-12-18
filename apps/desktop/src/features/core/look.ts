import type { BackendState } from '../../lib/tauri'

/** What the AI core shows; `offline` = outside the desktop shell or no status yet. */
export type CoreState = BackendState | 'offline'

/** How the core looks for a state. Colours are hex; energy 0..1 drives displacement and glow; speed scales time. */
export interface CoreLook {
  primary: string
  secondary: string
  energy: number
  speed: number
  label: string
}

const LOOKS: Record<CoreState, CoreLook> = {
  offline: { primary: '#7DD3FC', secondary: '#4B43B8', energy: 0.2, speed: 0.25, label: 'Core offline' },
  stopped: { primary: '#94A3B8', secondary: '#1E293B', energy: 0.15, speed: 0.2, label: 'Core stopped' },
  starting: { primary: '#FBBF24', secondary: '#8B5CF6', energy: 0.45, speed: 0.6, label: 'Core starting' },
  ready: { primary: '#22D3EE', secondary: '#8B5CF6', energy: 0.6, speed: 0.45, label: 'Core online' },
  restarting: { primary: '#FBBF24', secondary: '#F87171', energy: 0.7, speed: 0.9, label: 'Core restarting' },
  failed: { primary: '#F87171', secondary: '#3B0D12', energy: 0.25, speed: 0.3, label: 'Core error' },
}

export function coreLook(state: CoreState): CoreLook {
  return LOOKS[state]
}
