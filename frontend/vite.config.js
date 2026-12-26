import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // The Content-Security-Policy only allows files from this origin, so no data: URLs.
  build: { assetsInlineLimit: 0 },
  server: {
    proxy: {
      // Keep the Host header: the API compares it with Origin.
      '/api': { target: 'http://127.0.0.1:8000', changeOrigin: false },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: './src/test/setup.js',
    testTimeout: 20000,
  },
})
