import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { BRAND } from 'shared/brand'
import type { Plugin } from 'vite'
import { defineConfig } from 'vitest/config'

/** Fills %BRAND_NAME% etc. in index.html from the one brand constant (D-31: the name lives in one place). */
function brandHtml(): Plugin {
  return {
    name: 'brand-html',
    transformIndexHtml: (html) =>
      html
        .replaceAll('%BRAND_NAME%', BRAND.name)
        .replaceAll('%BRAND_TAGLINE%', BRAND.tagline)
        .replaceAll('%BRAND_DESCRIPTION%', BRAND.description),
  }
}

// https://vite.dev/config/
export default defineConfig({
  plugins: [tailwindcss(), react(), brandHtml()],
  server: {
    proxy: {
      '/api': {
        target: 'http://localhost:10000',
        changeOrigin: true,
        secure: false,
      },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    exclude: ['node_modules/**', 'dist/**'],
  },
})
