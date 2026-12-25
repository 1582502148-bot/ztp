import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  // 单测要 import router.js，它直接引 .vue 页面，需要 vue 插件才能解析
  plugins: [vue()],
  test: {
    environment: 'node',
    include: ['src/**/*.test.js'],
  },
})
