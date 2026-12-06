import { createContext } from 'react'

/** Opens another panel by id (SPEC-P5.3: a notification or "Draft follow-up" opens Watches / Chat). The shell
 *  provides it; outside the shell it does nothing. */
export const NavigationContext = createContext<(panelId: string) => void>(() => undefined)
