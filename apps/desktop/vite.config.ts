import process from 'node:process'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { BRAND } from 'shared/brand'
import type { Plugin } from 'vite'
import { defineConfig } from 'vitest/config'

// Tauri dev on a phone/remote device sets TAURI_DEV_HOST; on a desktop it is unset.
const host = process.env.TAURI_DEV_HOST

/** Fills %BRAND_NAME% in index.html from the one brand constant (D-31). */
function brandHtml(): Plugin {
  return { name: 'brand-html', transformIndexHtml: (html) => html.replaceAll('%BRAND_NAME%', BRAND.name) }
}

export default defineConfig({
  plugins: [react(), tailwindcss(), brandHtml()],
  clearScreen: false, // keep Rust errors visible
  server: {
    port: 1420, // fixed: tauri.conf.json devUrl points here
    strictPort: true,
    host: host || false,
    hmr: host ? { protocol: 'ws', host, port: 1421 } : undefined,
    watch: { ignored: ['**/src-tauri/**'] },
  },
  build: {
    target: 'es2023', // WebView2 / WKWebView / WebKitGTK are all evergreen
    chunkSizeWarningLimit: 600, // the lazy three.js chunk (AiCoreCanvas) is ~530 kB; it never blocks first paint
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    exclude: ['e2e/**', 'node_modules/**', 'dist/**'],
  },
})
