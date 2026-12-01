import { defineConfig, devices } from '@playwright/test'

/** E2E against the production build (vite preview), outside the Tauri shell: the UI renders its "offline" state.
 *  Measures the SPEC-P1.10 no-lag budget. Run: pnpm --filter desktop test:e2e */
export default defineConfig({
  testDir: 'e2e',
  timeout: 60_000,
  reporter: 'list',
  use: { baseURL: 'http://127.0.0.1:4173', ...devices['Desktop Chrome'] },
  webServer: {
    command: 'pnpm build && pnpm exec vite preview --host 127.0.0.1 --port 4173 --strictPort',
    url: 'http://127.0.0.1:4173',
    reuseExistingServer: false,
    timeout: 120_000,
  },
})
