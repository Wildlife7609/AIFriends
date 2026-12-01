import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import vueDevTools from 'vite-plugin-vue-devtools'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig(({ command, mode }) => {
  return {
    // 👈 如果是 build (打包)，使用 Django 的静态资源路径；如果是 dev 开发，使用 '/'
    base: command === 'build' ? '/static/frontend/' : '/',

    plugins: [
      vue(),
      // 开发者工具只在 dev 时有用，跑测试时不加载
      mode !== 'test' && vueDevTools(),
      tailwindcss(),
    ],

    server: {
      host: '127.0.0.1',
      port: 5173,
      proxy: {
        '/api': { target: 'http://127.0.0.1:8000', changeOrigin: false },
        '/accounts/google': { target: 'http://127.0.0.1:8000', changeOrigin: false },
        '/media': {
          target: 'http://127.0.0.1:8000',
          changeOrigin: true,
        }
      }
    },

    resolve: {
      alias: {
        '@': fileURLToPath(new URL('./src', import.meta.url))
      },
    },
    build: {
      outDir: fileURLToPath(new URL('../backend/static/frontend', import.meta.url)), // 打包到 Django static
      emptyOutDir: true,
    },
    // npm test：组件和逻辑测试在 jsdom（模拟浏览器）里跑，不需要打开真的浏览器
    test: {
      environment: 'jsdom',
      include: ['tests/**/*.test.js'],
    },
    esbuild: {
      drop: command === 'build' ? ['console', 'debugger'] : []
    }
  }
})
