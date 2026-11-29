import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { BRAND } from './src/brand.js'

// https://vite.dev/config/
export default defineConfig({
  plugins: [
    tailwindcss(),
    react(),
    // Fills %BRAND_NAME% etc. in index.html from src/brand.ts (D-31: the name lives in one place)
    {
      name: 'brand-html',
      transformIndexHtml: (html) =>
        html
          .replaceAll('%BRAND_NAME%', BRAND.name)
          .replaceAll('%BRAND_TAGLINE%', BRAND.tagline)
          .replaceAll('%BRAND_DESCRIPTION%', BRAND.description),
    },
  ],
  server: {
    proxy: {
      '/api': {
        target: 'http://localhost:10000',
        changeOrigin: true,
        secure: false,
      },
    },
  },
})
