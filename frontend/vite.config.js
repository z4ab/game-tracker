import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // The Content-Security-Policy only allows files from this origin, so no data: URLs.
  build: {
    assetsInlineLimit: 0,
    // Splitting by page leaves the library that the front page needs in dozens of small files.
    // Keep those together: fewer requests, and it compresses better.
    rolldownOptions: { output: { codeSplitting: { groups: [{ name: 'vendor', test: /node_modules/, tags: ['$initial'] }] } } },
  },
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
