import '@fontsource-variable/jetbrains-mono'
import '@fontsource-variable/manrope'
import '@fontsource-variable/space-grotesk'
import './index.css'

import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

import { App } from './app/App'
import { OnboardingGate } from './features/onboarding/OnboardingGate'
import { ApiProvider } from './lib/api/ApiProvider'
import { queryClient } from './lib/queryClient'

const root = document.getElementById('root')
if (!root) throw new Error('#root element missing from index.html')

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ApiProvider>
        <OnboardingGate>
          <App />
        </OnboardingGate>
      </ApiProvider>
    </QueryClientProvider>
  </StrictMode>,
)
