/** Typed client for the backend API, shared by the web frontend and the desktop app (SPEC-P1.2).
 *  Host apps inject the base URL, token and 401 handling; nothing here reads globals or storage. */
import { type ClientConfig, createHttp } from './http'
import {
  createAuthService,
  createCalendarService,
  createChatService,
  createExtensionsService,
  createFastService,
  createSearchService,
  createIntegrationsService,
  createMailService,
  createBriefService,
  createNotificationsService,
  createWatchesService,
  createSettingsService,
  createSystemService,
} from './services'

export { ApiError, errorMessage } from './errors'
export type { ClientConfig, Http } from './http'
export { createHttp } from './http'
export { readSse } from './sse'
export * from './types'

export function createApiClient(config: ClientConfig) {
  const http = createHttp(config)
  return {
    http,
    auth: createAuthService(http),
    chat: createChatService(http),
    system: createSystemService(http),
    integrations: createIntegrationsService(http),
    settings: createSettingsService(http),
    extensions: createExtensionsService(http),
    search: createSearchService(http),
    fast: createFastService(http),
    calendar: createCalendarService(http),
    mail: createMailService(http),
    watches: createWatchesService(http),
    notifications: createNotificationsService(http),
    brief: createBriefService(http),
  }
}

export type ApiClient = ReturnType<typeof createApiClient>

/** `http://127.0.0.1:1234` or `https://host/` → `…/api/v1` (idempotent). */
export function apiBase(url: string): string {
  const trimmed = url.replace(/\/+$/, '')
  return trimmed.endsWith('/api/v1') ? trimmed : `${trimmed}/api/v1`
}
