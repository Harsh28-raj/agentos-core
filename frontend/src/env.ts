import { apiBase } from 'api-client'

/** Backend URL compiled into the bundle (Vite env), with `/api/v1` appended once. */
export const API_BASE_URL = apiBase(import.meta.env.VITE_API_BASE_URL || 'http://localhost:10000')

/** Where the out-of-quota banner sends people to install the app themselves (shown on the shared demo). */
export const INSTALL_URL: string =
  import.meta.env.VITE_INSTALL_URL || 'https://github.com/Harsh28-raj/agentos-core#readme'
