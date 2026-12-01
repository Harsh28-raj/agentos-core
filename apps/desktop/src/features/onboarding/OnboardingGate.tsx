import type { ReactNode } from 'react'

import { useSettings } from '../settings/queries'
import { FirstRunWizard } from './FirstRunWizard'

/** Shows the first-run wizard until it was completed once; the app otherwise. While the backend is still
 *  starting (no settings yet) the app renders, so its status card stays visible. */
export function OnboardingGate({ children }: { children: ReactNode }) {
  const { data } = useSettings()
  if (data && !data.first_run_complete) return <FirstRunWizard />
  return <>{children}</>
}
