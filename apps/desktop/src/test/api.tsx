import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ApiClient, SettingsView } from 'api-client'
import type { ReactElement } from 'react'
import { vi } from 'vitest'

import { ApiContext } from '../lib/api/apiContextValue'

export function settingsView(overrides: Partial<SettingsView> = {}): SettingsView {
  return {
    values: {},
    effective: {
      groq_model: 'qwen/qwen3.8-27b',
      default_timezone: 'UTC',
      usage_budget_weekly_usd: 0,
      usage_budget_monthly_usd: 0,
      scheduler_enabled: true,
      search_folders: [],
    },
    keys: { groq: 'not_set', tavily: 'not_set', openai: 'not_set', anthropic: 'not_set' },
    first_run_complete: true,
    data_dir: 'C:\\Users\\me\\.agentos\\data',
    config_file: 'C:\\Users\\me\\.agentos\\config.toml',
    restart_required: false,
    ...overrides,
  }
}

/** A fake API client whose settings service answers from `view`; other services are unused in these tests. */
export function fakeClient(view: SettingsView = settingsView()) {
  const settings = {
    get: vi.fn(async () => view),
    update: vi.fn(async (values: Record<string, unknown>) => ({
      ...view,
      effective: { ...view.effective, ...values },
      restart_required: Object.keys(values).some((k) => k !== 'search_folders'),
    })),
    completeFirstRun: vi.fn(async () => ({ ...view, first_run_complete: true })),
    setKey: vi.fn(async (provider: string) => ({ provider, status: 'set', restart_required: true })),
    deleteKey: vi.fn(async (provider: string) => ({ provider, status: 'not_set', restart_required: true })),
  }
  return { client: { settings } as unknown as ApiClient, settings }
}

/** Renders with a fresh query cache and the given client as if the backend were ready. */
export function renderWithApi(ui: ReactElement, client: ApiClient) {
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={queries}>
      <ApiContext value={{ status: { state: 'ready' }, client }}>{ui}</ApiContext>
    </QueryClientProvider>,
  )
}
