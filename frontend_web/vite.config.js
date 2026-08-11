import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Vite 配置
// - 开发模式: 前端运行在 8502 端口，代理 /api 到后端 8501
// - 生产模式: npm run build 后由 FastAPI 静态托管 dist/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 8502,
    host: '0.0.0.0',
    proxy: {
      '/api': {
        target: 'http://localhost:8501',
        changeOrigin: true,
      },
      '/ws': {
        target: 'ws://localhost:8501',
        ws: true,
      },
    },
  },
  build: {
    outDir: 'dist',
    assetsDir: 'assets',
  },
})
