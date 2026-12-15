import { fileURLToPath, URL } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  base: '/shop/',
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) }, dedupe: ['react', 'react-dom', 'react-router-dom', '@tanstack/react-query'] },
  server: {
    port: 5174,
    proxy: { '/api': { target: 'http://127.0.0.1:8088', changeOrigin: true } },
  },
})
