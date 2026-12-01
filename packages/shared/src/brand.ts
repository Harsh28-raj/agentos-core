/** The product name, in one place for every TypeScript app (D-31). "AgentOS" is a working name: it changes before
 *  the public launch, together with backend/app/core/brand.py and the Tauri config (productName, identifier).
 *  Not derived from here on purpose: stored keys such as `agentos_thread_<user>` and internal event names. */
export const BRAND = {
  name: 'AgentOS',
  tagline: 'agents you control',
  description: 'a multi-agent assistant for your inbox, calendar and research. Every action waits for your approval.',
} as const
