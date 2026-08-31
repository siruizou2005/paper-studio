import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5181,
    proxy: { '/api': { target: 'http://localhost:8788', changeOrigin: true } },
  },
  build: { outDir: 'dist', sourcemap: false },
  // pdf.js 的 worker 走 ESM
  optimizeDeps: { include: ['pdfjs-dist'] },
})
