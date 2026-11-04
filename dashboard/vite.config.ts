import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Local development only: proxy dashboard API calls to FastAPI.
// In production, route /api/v1 through the deployment's reverse proxy.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api/v1': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
})
