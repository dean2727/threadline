import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// In development, Vite proxies to the daemon. In use, the daemon serves dist/.
const daemon = 'http://127.0.0.1:47821'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: { proxy: { '/api': daemon, '/login': daemon } },
})
