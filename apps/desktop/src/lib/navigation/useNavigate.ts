import { useContext } from 'react'

import { NavigationContext } from './navigationValue'

export const useNavigate = () => useContext(NavigationContext)
