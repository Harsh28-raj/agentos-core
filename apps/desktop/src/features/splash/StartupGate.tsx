/* Main window startup gate; floating windows never mount it (SPEC-P1.10b). */
import { useCallback, useState, type ReactNode } from 'react'

import { readAppearance } from '../appearance/preferences'
import { StartupSplash } from './StartupSplash'

export function StartupGate({ children }: { children: ReactNode }) {
  const [starting, setStarting] = useState(() => readAppearance().splash)
  const finish = useCallback(() => setStarting(false), [])
  return starting ? <StartupSplash onComplete={finish} /> : children
}
