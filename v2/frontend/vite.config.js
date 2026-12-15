import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

// 开发期：vite dev server 把 /api 与 /ws 反代到本机后端（打包后同源，无需代理）
const target = process.env.VITE_API_TARGET || 'http://127.0.0.1:8765'

export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5273,
    strictPort: false,
    proxy: {
      '/api': { target, changeOrigin: true },
      '/ws': { target: target.replace(/^http/, 'ws'), ws: true },
    },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    chunkSizeWarningLimit: 1400,
  },
})
