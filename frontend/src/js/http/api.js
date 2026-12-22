/*
 * 功能：在每个请求头里自动添加`access token`。
 * 然后拦截请求结果，如果返回结果是身份认证失败（401），
 * 则说明`access_token`过期了，
 * 那么先用`cookie`中的`refresh_token`刷新`access_token`。
 * 如果刷新返回 401，说明`refresh_token`也无效了（过期、已作废或账号已删除），
 * 则调用`user.logout()`在浏览器内存中删除登录状态；
 * 被限流（429）或网络出错时不退出登录：refresh_token 还有效，稍后重试即可；
 * 如果刷新成功，则重新发送原请求。
*/

import axios from "axios"
import { useUserStore } from "@/stores/user.js";
import { useGeminiKeyStore, isGeminiKeyError } from "@/stores/geminiKey.js";
import { useToastStore } from "@/stores/toast.js";
import { getApiErrorMessage } from "@/js/http/apiError.js";
import CONFIG_API from "@/js/config/config.js";

const api = axios.create({
    baseURL: CONFIG_API.HTTP_URL,
    withCredentials: true,
})

api.interceptors.request.use(config => {
    const user = useUserStore()
    if (user.accessToken) {
        config.headers.Authorization = `Bearer ${user.accessToken}`
    }
    return config
})

let refreshPromise = null

/**
 * 共享单飞（single-flight）Token 刷新：
 * 普通 Axios 请求与 SSE streamApi 共用同一个刷新 Promise，
 * 避免并发 401 同时旋转 refresh_token Cookie 导致其中一个被拉黑。
 */
export function refreshAccessToken() {
    if (!refreshPromise) {
        const user = useUserStore()
        refreshPromise = axios.post(
            `${CONFIG_API.HTTP_URL}/api/user/account/refresh_token/`,
            {},
            { withCredentials: true, timeout: 5000 }
        ).then(res => {
            const access = res.data?.access
            if (!access) {
                throw new Error('Token refresh succeeded without an access token.')
            }
            user.setAccessToken(access)
            return access
        }).catch(error => {
            const status = error.response?.status
            if (status === 401) {
                user.logout()
            } else if (status === 429) {
                // Many visitors behind one IP share the rate limit; don't log anyone out over it
                useToastStore().show(
                    getApiErrorMessage(error, 'Too many requests. Please wait a moment and try again.'),
                    'warning',
                    4000
                )
            }
            throw error
        }).finally(() => {
            refreshPromise = null
        })
    }
    return refreshPromise
}

api.interceptors.response.use(
    response => response,
    async error => {
        const originalRequest = error?.config
        if (!originalRequest) {
            return Promise.reject(error)
        }

        if (error.response?.status === 401 && !originalRequest._retry) {
            originalRequest._retry = true
            const token = await refreshAccessToken()
            originalRequest.headers = originalRequest.headers || {}
            originalRequest.headers.Authorization = `Bearer ${token}`
            return api(originalRequest)
        }

        // 用户的 Gemini Key 缺失、失效或额度用完时，交给全局提示条显示
        const data = error.response?.data
        if (isGeminiKeyError(data?.code)) {
            useGeminiKeyStore().reportProblem(data.code, data.msg)
        }

        return Promise.reject(error)
    }
)

export default api
