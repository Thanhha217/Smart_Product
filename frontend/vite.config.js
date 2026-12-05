import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { assertNoMockBuild } from './mockGuard.js'

export default defineConfig(({ command, mode }) => {
  assertNoMockBuild(command, { ...loadEnv(mode, process.cwd(), ''), ...process.env })
  return {
    plugins: [react(), tailwindcss()],
  }
})
