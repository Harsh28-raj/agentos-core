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
import { RadialRoot } from './features/radial/RadialRoot'
import { ApiProvider } from './lib/api/ApiProvider'
import { queryClient } from './lib/queryClient'
import { isRadialWindow } from './lib/tauri'

const root = document.getElementById('root')
if (!root) throw new Error('#root element missing from index.html')

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ApiProvider>
        {isRadialWindow() ? (
          <RadialRoot panels={PANELS} />
        ) : (
          <OnboardingGate>
            <App />
          </OnboardingGate>
        )}
      </ApiProvider>
    </QueryClientProvider>
  </StrictMode>,
)
