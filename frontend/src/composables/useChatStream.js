/**
 * 聊天流式请求（SSE）：发送消息、取消当前流、按后端统一的 type 字段分发事件。
 * 事件清单与 backend/web/services/chat_stream.py 一一对应：
 *   content | audio | meta | image_pending | search_suggestions | warning | error
 */
import streamApi from '@/js/http/streamApi.js'
import { useGeminiKeyStore, isGeminiKeyError } from '@/stores/geminiKey.js'

export function useChatStream(handlers = {}, deps = {}) {
    const requestStream = deps.streamApi || streamApi
    const getGeminiKey = deps.getGeminiKey || useGeminiKeyStore
    let abortController = null

    function abort() {
        if (!abortController) return false
        abortController.abort()
        abortController = null
        handlers.onInterrupted?.()
        return true
    }

    async function send({ friendId, message, voiceEnabled, photo = false, search = false }) {
        abort()

        const controller = new AbortController()
        abortController = controller

        try {
            await requestStream('/api/friend/chat/', {
                method: 'POST',
                signal: controller.signal,
                body: {
                    friend_id: friendId,
                    message,
                    voice_enabled: voiceEnabled,
                    photo,
                    search,
                },
                onmessage(json, isDone) {
                    if (isDone) return
                    switch (json.type) {
                        case 'error':
                            // 回复失败：若已交给顶部全局横幅接管，只清理占位气泡，避免横幅+聊天红字双重展示
                            if (isGeminiKeyError(json.code) && getGeminiKey().reportProblem(json.code, json.msg)) {
                                handlers.onClearPendingReply?.()
                            } else {
                                handlers.onSystemNotice?.(json.msg, 'error')
                            }
                            break
                        case 'warning':
                            // 文字已回复，但联网、照片或语音没成功：免费版限制不弹横幅，只在对话里提示原因
                            if (isGeminiKeyError(json.code) && getGeminiKey().reportProblem(json.code, json.msg)) {
                                // 全局横幅已接管
                            } else {
                                handlers.onSystemNotice?.(json.msg, 'warning')
                            }
                            // 联网用不了（免费 Key 等）：关掉这个对话的联网开关，避免每条消息都重复失败
                            if (json.code === 'gemini_search_unavailable') handlers.onSearchUnavailable?.()
                            break
                        case 'search_suggestions':
                            // 模型真的联网搜索了：Google 要求在这条回复下原样显示搜索建议
                            handlers.onSearchSuggestions?.(json.html)
                            break
                        case 'content':
                            handlers.onContent?.(json.content)
                            break
                        case 'audio':
                            handlers.onAudioChunk?.(json.audio)
                            break
                        case 'meta':
                            handlers.onMeta?.(json.meta)
                            break
                        case 'image_pending':
                            handlers.onImagePending?.(json.parent_message_id)
                            break
                    }
                },
                onerror(err) {
                    if (err.name === 'AbortError') return
                    console.error(err)
                    if (err.handledByBanner) {
                        handlers.onClearPendingReply?.()
                        return
                    }
                    const msg = isGeminiKeyError(err.code) ? err.message : "Couldn't get a reply. Please try again."
                    handlers.onSystemNotice?.(msg, 'error')
                },
            })
        } catch (err) {
            if (err.name !== 'AbortError') {
                console.error(err)
            }
        } finally {
            // 只清理自己的 controller，避免被中断的旧流误清掉新启动的流
            if (abortController === controller) {
                abortController = null
            }
            handlers.onFinally?.()
        }
    }

    return { send, abort }
}
