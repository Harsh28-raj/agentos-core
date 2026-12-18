/** The product name, in one place for every TypeScript app (D-31). Change it together with
 *  backend/app/core/brand.py and the Tauri config (productName, identifier); checklist: scripts/brand_places.py.
 *  Not derived from here on purpose: stored keys such as `agentos_thread_<user>` and internal event names. */
export const BRAND = {
  name: 'Orbavel',
  tagline: 'agents you control',
  description: 'a multi-agent assistant for your inbox, calendar and research. Every action waits for your approval.',
} as const
