import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// In sviluppo il frontend gira su :5173 e inoltra la WebSocket al programma Python su :8000.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { '/ws': { target: 'ws://127.0.0.1:8000', ws: true }, '/api': 'http://127.0.0.1:8000' } },
  build: { chunkSizeWarningLimit: 1500 },
})
