/*
 * 功能：在每个请求头里自动添加`access token`。
 * 然后拦截请求结果，如果返回结果是身份认证失败（401），
 * 则说明`access_token`过期了，复用 api.js 的共享刷新逻辑更新 token，
 * 如果刷新成功，则最多重试一次原请求。
*/

import { fetchEventSource } from '@microsoft/fetch-event-source';
import { useUserStore } from "@/stores/user.js";
import { useGeminiKeyStore, isGeminiKeyError } from "@/stores/geminiKey.js";
import { refreshAccessToken } from "./api.js";
import CONFIG_API from '../config/config.js';

const BASE_URL = CONFIG_API.HTTP_URL

class TokenRefreshedSignal extends Error {
    constructor() {
        super('TOKEN_REFRESHED');
    }
}

/**
 * 通用的流式请求工具
 * @param {string} url 请求地址
 * @param {object} options 配置项 (method, body, onmessage, onerror等)
 */
export default async function streamApi(url, options = {}) {
    const userStore = useUserStore();
    let hasRetried = false;

    const startFetch = async () => {
        if (options.signal?.aborted) return;

        try {
            return await fetchEventSource(BASE_URL + url, {
                method: options.method || 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'Authorization': `Bearer ${userStore.accessToken}`,
                    ...options.headers,
                },
                body: JSON.stringify(options.body || {}),
                signal: options.signal,

                openWhenHidden: true,  // 允许后台运行，防止浏览器因隐藏页面而强制关闭它
                async onopen(response) {
                    // 1. 处理 401 Token 过期（最多刷新并重试一次，防止持续 401 无限递归）
                    if (response.status === 401 && !hasRetried) {
                        hasRetried = true;
                        await refreshAccessToken();
                        throw new TokenRefreshedSignal();
                    }

                    if (!response.ok || !response.headers.get('content-type')?.includes('text/event-stream')) {
                        const errorData = await response.json().catch(() => ({}));
                        const message =
                            (typeof errorData?.msg === 'string' && errorData.msg.trim())
                            || (typeof errorData?.detail === 'string' && errorData.detail.trim())
                            || 'Something went wrong. Please try again.';
                        const error = new Error(message);
                        error.isApiError = true;
                        error.status = response.status;
                        if (typeof errorData?.code === 'string' && errorData.code.trim()) {
                            error.code = errorData.code.trim();
                        }
                        if (isGeminiKeyError(error.code)) {
                            if (useGeminiKeyStore().reportProblem(error.code, error.message)) {
                                error.handledByBanner = true;
                            }
                        }
                        throw error;
                    }
                },

                onmessage(msg) {
                    if (msg.data === '[DONE]') {
                        if (options.onmessage) options.onmessage('', true);
                        return
                    }
                    try {
                        const json = JSON.parse(msg.data);
                        if (options.onmessage) options.onmessage(json, false);
                    } catch (e) {
                        console.error("流解析失败:", e);
                    }
                },

                onerror(err) {
                    // 2. 必须 throw 才能让 @microsoft/fetch-event-source 立刻停止当前实例并释放资源，
                    //    再由外层 try/catch 发起带新 Token 的重试（不能在 onerror 里 return Promise）
                    if (err instanceof TokenRefreshedSignal) {
                        throw err;
                    }

                    let finalErr = err;
                    if (err?.name !== 'AbortError' && !err?.isApiError) {
                        const msg = err instanceof TypeError
                            ? 'Network error. Please check your connection.'
                            : 'Something went wrong. Please try again.';
                        finalErr = new Error(msg, { cause: err });
                        finalErr.isApiError = true;
                    }

                    // 其他错误则按用户定义的 onerror 处理
                    if (options.onerror) {
                        options.onerror(finalErr);
                    }
                    throw finalErr; // 停止自动重试
                },

                onclose: options.onclose,
            });
        } catch (err) {
            if (err instanceof TokenRefreshedSignal) {
                if (options.signal?.aborted) return;
                return await startFetch();
            }
            throw err;
        }
    };

    return await startFetch();
}
