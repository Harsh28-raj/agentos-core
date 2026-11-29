const envUrl = import.meta.env.VITE_API_BASE_URL || "http://localhost:10000"
let baseUrl = envUrl ? envUrl.replace(/\/+$/, '') : 'http://localhost:10000'

if (baseUrl && !baseUrl.endsWith('/api/v1')) {
  baseUrl += '/api/v1'
}

export const API_BASE_URL = baseUrl

/** Where the out-of-quota banner sends people to install the app themselves (shown on the shared demo). */
export const INSTALL_URL: string =
  import.meta.env.VITE_INSTALL_URL || 'https://github.com/Harsh28-raj/agentos-core#readme'
