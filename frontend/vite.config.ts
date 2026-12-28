import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // During development, send API calls to the Python server
    proxy: { '/api': 'http://127.0.0.1:8000' },
  },
})
