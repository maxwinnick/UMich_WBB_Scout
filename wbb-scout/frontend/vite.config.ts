import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// API_PORT lets parallel checkouts run their own backend (default 8000)
const apiPort = process.env.API_PORT ?? '8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // fs.allow '..': the glossary imports backend/app/glossary.json
  server: { proxy: { '/api': `http://localhost:${apiPort}` }, fs: { allow: ['..'] } },
})
