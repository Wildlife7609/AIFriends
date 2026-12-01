// 自动检测：生产打包时自动为 'cloud'，本地开发时自动为 'vue'
const platform = import.meta.env.PROD ? 'cloud' : 'vue'

const CONFIG_API = {
    HTTP_URL: '',
    VAD_URL: '',
}

if (platform === 'vue') {
    CONFIG_API.HTTP_URL = '' // Vite proxies API requests so OAuth cookies use the same origin
    CONFIG_API.VAD_URL = 'http://localhost:5173/vad/'
} else if (platform === 'cloud') {
    CONFIG_API.HTTP_URL = '' // 生产环境使用相对路径（由 Caddy 网关代理到后端）
    CONFIG_API.VAD_URL = '/static/frontend/vad/'
}

export default CONFIG_API
