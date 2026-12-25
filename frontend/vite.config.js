import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  // While developing, the page runs on port 5173 and passes API calls on to FastAPI.
  server: { proxy: { '/api': 'http://127.0.0.1:8000' } },
})
