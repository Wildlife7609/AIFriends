import { fileURLToPath, URL } from 'node:url'

import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import vueDevTools from 'vite-plugin-vue-devtools'
import path from 'path'
import tailwindcss from '@tailwindcss/vite'

// https://vite.dev/config/
export default defineConfig(({ command }) => {
  return {
    // 👈 如果是 build (打包)，使用 Django 的静态资源路径；如果是 dev 开发，使用 '/'
    base: command === 'build' ? '/static/frontend/' : '/',

    plugins: [
      vue(),
      vueDevTools(),
      tailwindcss(),
    ],

    server: {
      host: '127.0.0.1',
      port: 5173,
      proxy: {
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
      outDir: path.resolve(__dirname, '../backend/static/frontend'), // 打包到 Django static
      emptyOutDir: true,
    },
    esbuild: {
      drop: command === 'build' ? ['console', 'debugger'] : []
    }
  }
})