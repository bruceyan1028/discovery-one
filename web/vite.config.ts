import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig(({ command, mode }) => ({
  // `./` so the built app also runs from a subpath like /app/ (site/app/index.html)
  base: command === 'build' ? './' : '/',
  plugins: [react()],
  // No workspace modules or their dynamically imported dependencies in the reader.
  resolve: mode === 'pages' ? {
    alias: {
      './ResearchPanel': new URL('./src/ReadingOnly.ts', import.meta.url).pathname,
      '../lib/researchView': new URL('./src/ReadingOnly.ts', import.meta.url).pathname,
    },
  } : undefined,
  server: {
    proxy: {
      '/data': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
      '/api': {
        target: 'http://127.0.0.1:8080',
        changeOrigin: true,
      },
    },
  },
}))
