import '@fontsource-variable/jetbrains-mono'
import '@fontsource-variable/manrope'
import '@fontsource-variable/space-grotesk'
import './index.css'

import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { App } from './app/App'
import { PANELS } from './app/panels'
import { OnboardingGate } from './features/onboarding/OnboardingGate'
import { OrbRoot } from './features/orb/OrbRoot'
import { applyOrbSetting } from './features/orb/orbSetting'
import { RadialRoot } from './features/radial/RadialRoot'
import { StartupGate } from './features/splash/StartupGate'
import { ApiProvider } from './lib/api/ApiProvider'
import { queryClient } from './lib/queryClient'
import { windowView } from './lib/tauri'

const root = document.getElementById('root')
if (!root) throw new Error('#root element missing from index.html')

/** One bundle, three windows (SPEC-P6.1, SPEC-P6.2): the main window, the radial menu and the orb. */
const view = windowView()
if (view === 'main') void applyOrbSetting()

const windows = {
  main: (
    <StartupGate>
      <OnboardingGate>
        <App />
      </OnboardingGate>
    </StartupGate>
  ),
  radial: <RadialRoot panels={PANELS} />,
  orb: <OrbRoot />,
}

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ApiProvider>{windows[view]}</ApiProvider>
    </QueryClientProvider>
  </StrictMode>,
)
