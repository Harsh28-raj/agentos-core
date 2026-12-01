import { useContext } from 'react'

import { ApiContext, type ApiContextValue } from './apiContextValue'

/** The backend status and (when ready) the API client. */
export function useApi(): ApiContextValue {
  return useContext(ApiContext)
}
