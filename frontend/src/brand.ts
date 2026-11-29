/** The product name, in one place (D-31). "AgentOS" is a working name: it changes before the public launch, together
 *  with backend/app/core/brand.py. index.html gets it at build time (see vite.config.ts).
 *  Not derived from here on purpose: the localStorage key `agentos_thread_<user>` (stored data) and the internal
 *  `agentos:logout` event name. */
export const BRAND = {
  name: 'AgentOS',
  tagline: 'agents you control',
  description: 'a multi-agent assistant for your inbox, calendar and research. Every action waits for your approval.',
} as const
