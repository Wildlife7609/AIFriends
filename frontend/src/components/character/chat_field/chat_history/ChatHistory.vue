<script setup>
import { ref, nextTick, onMounted, onBeforeUnmount, watch } from 'vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import api from '@/js/http/api.js'
import CONFIG_API from '@/js/config/config.js'
import SearchSuggestions from './SearchSuggestions.vue'

function resolveMediaUrl(url) {
    if (!url) return url
    return url.startsWith('/') ? CONFIG_API.HTTP_URL + url : url
}

const props = defineProps({
    friendId: {
        type: [Number, String],
        required: true
    },
    character: {
        type: Object,
        required: true
    },
    history: {
        type: Array,
        default: () => []
    }
})

const emit = defineEmits(['pushFrontMessage', 'playAudio'])

const containerRef = ref(null)
const sentinelRef = ref(null)
const activeZoomUrl = ref(null)
const renderedZoomUrl = ref(null)

watch(activeZoomUrl, (newVal) => {
    if (newVal) {
        renderedZoomUrl.value = newVal
    } else {
        // Wait for the modal fade-out transition to complete (300ms) before clearing the image source
        setTimeout(() => {
            if (!activeZoomUrl.value) {
                renderedZoomUrl.value = null
            }
        }, 300)
    }
})



let isLoading = false
let hasMessages = true
let lastMessageId = 0

function checkSentinelVisible() {
    if (!sentinelRef.value || !containerRef.value) return false
    const sentinelRect = sentinelRef.value.getBoundingClientRect()
    const scrollRect = containerRef.value.getBoundingClientRect()
    return sentinelRect.top < scrollRect.bottom && sentinelRect.bottom > scrollRect.top
}

async function loadMore() {
    if (isLoading || !hasMessages) return
    isLoading = true

    let newMessages = []
    try {
        const res = await api.get('/api/friend/message/get_history/', {
            params: {
                last_message_id: lastMessageId,
                friend_id: props.friendId,
            }
        })
        const data = res.data
        if (data.result === 'success') {
            newMessages = data.messages
        }
    } catch (err) {
        console.error(err)
    } finally {
        isLoading = false

        if (newMessages.length === 0) {
            hasMessages = false
        } else {
            const oldHeight = containerRef.value.scrollHeight
            const oldTop = containerRef.value.scrollTop

            for (const m of newMessages) {
                if (m.replies && m.replies.length > 0) {
                    const reversedReplies = [...m.replies].reverse()
                    for (const r of reversedReplies) {
                        emit('pushFrontMessage', {
                            id: `ai-${r.id}`,
                            role: 'assistant',
                            content: r.message_type === 'image' ? resolveMediaUrl(r.output) : r.output,
                            message_type: r.message_type,
                            time: r.create_time
                        })
                    }
                }
                emit('pushFrontMessage', {
                    id: `ai-${m.id}`,
                    role: 'assistant',
                    content: m.message_type === 'image' ? resolveMediaUrl(m.output) : m.output,
                    message_type: m.message_type,
                    time: m.create_time,
                    audio_url: resolveMediaUrl(m.audio_url)
                })
                if (m.message_type === 'text') {
                    emit('pushFrontMessage', {
                        id: `user-${m.id}`,
                        role: 'user',
                        content: m.user_message,
                        time: m.create_time
                    })
                }
                lastMessageId = m.id
            }

            await nextTick()

            const newHeight = containerRef.value.scrollHeight
            containerRef.value.scrollTop = oldTop + newHeight - oldHeight

            if (checkSentinelVisible()) {
                await loadMore()
            }
        }
    }
}

let observer = null
onMounted(async () => {
    // If history has initial messages, find the oldest message ID to start paginating from
    if (props.history && props.history.length > 0) {
        // Find the oldest message id
        const oldestMsg = props.history.find(m => m.id)
        if (oldestMsg) {
            lastMessageId = oldestMsg.id
        }
    }

    await loadMore()
    scrollToBottom()

    observer = new IntersectionObserver(
        entries => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    loadMore()
                }
            })
        },
        { root: containerRef.value, rootMargin: '2px', threshold: 0 }
    )

    if (sentinelRef.value) {
        observer.observe(sentinelRef.value)
    }
})

onBeforeUnmount(() => {
    observer?.disconnect()
})

function scrollToBottom() {
    nextTick(() => {
        if (containerRef.value) {
            containerRef.value.scrollTop = containerRef.value.scrollHeight
        }
    })
}

// 开场白由角色作者填写，回复由模型生成（角色设定可以诱导模型输出任意内容），都不可信：
// marked 会原样保留其中的 HTML，必须先用 DOMPurify 去掉脚本、事件属性等再交给 v-html。
// 另外禁止表单、内嵌框架和 style，防止伪造登录框或盖住整个页面
const SANITIZE_OPTIONS = {
    FORBID_TAGS: ['style', 'form', 'input', 'button', 'textarea', 'select', 'iframe', 'object', 'embed'],
    FORBID_ATTR: ['style'],
}

// 语音用的声音标签（Gemini 3.8 TTS，如 <laugh>），与后端 web/utils/tts.py 的 VALID_AUDIO_TAGS 一致；只给语音用，不显示
const AUDIO_TAG_RE = /<\s*(laugh|chuckle|giggle|snicker|sigh|gasp|groan|whispers|cry|sob|whimper|scream|shout|yawn|breath|exhales|phew|tsk|short\s+pause|long\s+pause)\s*>/gi

const renderMarkdown = (text) => {
    if (!text) return ''
    // 去掉声音标签和旧版的中括号情绪标签，保留括号()或（）表示的动作/心情，排除 Markdown 链接形式
    const cleaned = text.replace(AUDIO_TAG_RE, '').replace(/\[[^\]]+\](?!\()/g, '')
    return DOMPurify.sanitize(marked.parse(cleaned), SANITIZE_OPTIONS)
}

const formatTime = (dateStr) => {
    if (!dateStr) return ''
    const d = new Date(dateStr)
    return d.toLocaleTimeString([], {
        hour: '2-digit',
        minute: '2-digit'
    })
}

defineExpose({ scrollToBottom })
</script>

<template>
    <div ref="containerRef" class="flex-1 overflow-y-auto px-4 py-4 space-y-4 scroll-smooth min-h-0 no-scrollbar">
        <!-- Sentinel for scroll detection -->
        <div ref="sentinelRef" class="h-2 shrink-0"></div>

        <!-- Greeting bubble (only if no history yet) -->
        <div v-if="character.greeting && history.length === 0" class="flex items-end gap-2">
            <div class="avatar shrink-0">
                <div class="w-12 h-12 rounded-full bg-base-300 overflow-hidden ring-2 ring-white/20">
                    <img v-if="character.photo" :src="character.photo" class="object-cover w-full h-full" />
                    <span v-else class="flex items-center justify-center w-full h-full text-lg font-black text-primary">
                        {{ character.name?.charAt(0) }}
                    </span>
                </div>
            </div>
            <div class="max-w-[85%] bg-white/15 backdrop-blur-md text-white rounded-box rounded-bl-sm px-4 py-2.5 text-base leading-relaxed shadow-md border border-white/10 markdown-content"
                v-html="renderMarkdown(character.greeting)">
            </div>
        </div>

        <!-- Message history -->
        <template v-for="(msg, index) in history" :key="msg.id || index">

            <!-- User message -->
            <div v-if="msg.role === 'user'" class="flex items-end gap-2 flex-row-reverse">
                <div class="max-w-[85%]">
                    <div
                        class="bg-primary/90 text-primary-content rounded-box rounded-br-sm px-4 py-2.5 text-base leading-relaxed shadow-md whitespace-pre-wrap">
                        {{ msg.content }}
                    </div>
                    <p class="text-xs text-white/30 mt-1 mr-1 text-right">{{ formatTime(msg.time) }}</p>
                </div>
            </div>

            <!-- System notice (e.g. photo failed, key problem): not said by the character, not saved -->
            <div v-else-if="msg.role === 'system'" class="flex justify-center">
                <p class="max-w-[90%] flex items-start gap-1.5 text-xs text-white/80 bg-black/40 backdrop-blur-md rounded-selector px-4 py-1.5">
                    <!-- Severity shows as a small colored icon: red circle for failures, amber triangle for warnings -->
                    <svg v-if="msg.level === 'error'" xmlns="http://www.w3.org/2000/svg" class="w-3.5 h-3.5 mt-px shrink-0 text-error"
                        fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2" aria-hidden="true">
                        <circle cx="12" cy="12" r="9" /><path stroke-linecap="round" d="M12 8v4m0 4h.01" />
                    </svg>
                    <svg v-else xmlns="http://www.w3.org/2000/svg" class="w-3.5 h-3.5 mt-px shrink-0 text-warning"
                        fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2" aria-hidden="true">
                        <path stroke-linecap="round" stroke-linejoin="round" d="M12 9v4m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z" />
                    </svg>
                    <span>{{ msg.content }}</span>
                </p>
            </div>

            <!-- Assistant message -->
            <div v-else-if="msg.role === 'assistant'" class="flex items-end gap-2">
                <div class="avatar shrink-0">
                    <div class="w-12 h-12 rounded-full bg-base-300 overflow-hidden ring-2 ring-white/20">
                        <img v-if="character.photo" :src="character.photo" class="object-cover w-full h-full" />
                        <span v-else
                            class="flex items-center justify-center w-full h-full text-lg font-black text-primary">
                            {{ character.name?.charAt(0) }}
                        </span>
                    </div>
                </div>
                <div class="max-w-[85%]">
                    <!-- Photo still being taken: a camera-shaped placeholder, replaced by the photo or a notice -->
                    <div v-if="msg.pending" role="status" aria-label="Taking a photo"
                        class="flex items-center justify-center w-48 aspect-[3/4] rounded-box rounded-bl-sm shadow-md border border-white/10 bg-white/10 backdrop-blur-md animate-pulse">
                        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                            stroke-width="1.5" class="w-10 h-10 text-white/60">
                            <path stroke-linecap="round" stroke-linejoin="round"
                                d="M6.827 6.175A2.31 2.31 0 0 1 5.186 7.23c-.38.054-.757.112-1.134.175C2.999 7.58 2.25 8.507 2.25 9.574V18a2.25 2.25 0 0 0 2.25 2.25h15A2.25 2.25 0 0 0 21.75 18V9.574c0-1.067-.75-1.994-1.802-2.169a47.865 47.865 0 0 0-1.134-.175 2.31 2.31 0 0 1-1.64-1.055l-.822-1.316a2.192 2.192 0 0 0-1.736-1.039 48.774 48.774 0 0 0-5.232 0 2.192 2.192 0 0 0-1.736 1.039l-.821 1.316Z" />
                            <path stroke-linecap="round" stroke-linejoin="round"
                                d="M16.5 12.75a4.5 4.5 0 1 1-9 0 4.5 4.5 0 0 1 9 0Z" />
                        </svg>
                    </div>
                    <!-- Typing dots: only when content is empty -->
                    <div v-else-if="!msg.content && index === history.length - 1"
                        class="bg-white/15 backdrop-blur-md border border-white/10 rounded-box rounded-bl-sm px-4 py-2.5 shadow-md">
                        <div class="flex gap-1 items-center h-4">
                            <span class="w-2 h-2 bg-white/60 rounded-full animate-bounce"
                                style="animation-delay: 0ms"></span>
                            <span class="w-2 h-2 bg-white/60 rounded-full animate-bounce"
                                style="animation-delay: 150ms"></span>
                            <span class="w-2 h-2 bg-white/60 rounded-full animate-bounce"
                                style="animation-delay: 300ms"></span>
                        </div>
                    </div>
                    <!-- Content when streaming or complete -->
                    <div v-else-if="msg.message_type === 'image'"
                        class="overflow-hidden rounded-box rounded-bl-sm shadow-md border border-white/10 max-w-xs sm:max-w-sm cursor-zoom-in"
                        @click="activeZoomUrl = msg.content">
                        <img :src="msg.content" alt="Selfie"
                            class="object-cover w-full h-auto max-h-80 hover:scale-105 transition-transform duration-300" />
                    </div>
                    <div v-else>
                        <!-- Voice Play Button (shows as disabled placeholder during generation, active when completed) -->
                        <div v-if="msg.content && !msg.interrupted" class="flex justify-start mb-1.5">
                            <button @click="msg.id ? $emit('playAudio', msg) : null"
                                class="flex items-center gap-1.5 px-3 py-1 rounded-selector text-xs font-semibold backdrop-blur-md transition-all duration-300 shadow-md border"
                                :class="[
                                    msg.playState === 'playing'
                                        ? 'bg-primary/20 text-primary border-primary/30'
                                        : msg.playState === 'loading'
                                            ? 'bg-warning/20 text-warning border-warning/30'
                                            : !msg.id
                                                ? 'bg-white/5 text-white/40 border-white/5 cursor-not-allowed opacity-55'
                                                : 'bg-white/10 text-white/80 border-white/10 hover:bg-white/20'
                                ]" :disabled="!msg.id">
                                <!-- Spinner for Loading -->
                                <span v-if="msg.playState === 'loading'"
                                    class="loading loading-spinner loading-xs w-3 h-3"></span>

                                <!-- Animated Equalizer for Playing -->
                                <div v-else-if="msg.playState === 'playing'"
                                    class="flex items-end gap-[2px] w-3 h-2.5 mb-[1px]">
                                    <div class="w-[2px] bg-primary rounded-full animate-eq-bar-1 h-1"></div>
                                    <div class="w-[2px] bg-primary rounded-full animate-eq-bar-2 h-2"></div>
                                    <div class="w-[2px] bg-primary rounded-full animate-eq-bar-3 h-0.5"></div>
                                </div>

                                <!-- Static Speaker for Idle / Generating -->
                                <svg v-else xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24"
                                    stroke-width="2.5" stroke="currentColor" class="w-3.5 h-3.5">
                                    <path stroke-linecap="round" stroke-linejoin="round"
                                        d="M19.114 5.636a9 9 0 010 12.728M16.463 8.288a5.25 5.25 0 010 7.424M6.75 8.25l4.72-4.72a.75.75 0 011.28.53v15.88a.75.75 0 01-1.28.53l-4.72-4.72H4.51c-.88 0-1.704-.507-1.938-1.354A9.01 9.01 0 012.25 12c0-.83.112-1.633.322-2.396C2.806 8.756 3.63 8.25 4.51 8.25H6.75z" />
                                </svg>

                                <span>
                                    {{ msg.playState === 'playing' ? 'Playing' : msg.playState === 'loading' ? 'Loading'
                                        : !msg.id ? 'Generating Voice...' : 'Play Voice' }}
                                </span>
                            </button>
                        </div>

                        <!-- Text Bubble -->
                        <div class="bg-white/15 backdrop-blur-md text-white rounded-box rounded-bl-sm px-4 py-2.5 text-base leading-relaxed shadow-md border border-white/10 markdown-content"
                            v-html="renderMarkdown(msg.content)">
                        </div>
                    </div>
                    <p class="text-xs text-white/30 mt-1 ml-1">{{ formatTime(msg.time) }}</p>
                </div>
            </div>
            <!-- 这条回复用了联网搜索：Google 要求显示的搜索建议。放在气泡外、占满聊天宽度
                 （放在气泡里会被短回复的宽度挤住，显示不全）；左边和气泡对齐（头像 48px + 间距 8px） -->
            <div v-if="msg.role === 'assistant' && msg.search_suggestions" class="pl-14 -mt-1">
                <SearchSuggestions :html="msg.search_suggestions" />
            </div>
        </template>
    </div>

    <!-- Image Zoom Lightbox Modal (Teleported to Body for Viewport-wide Overlays) -->
    <Teleport to="body">
        <dialog id="chat_image_zoom_modal" class="modal z-[100000]" :class="{ 'modal-open': activeZoomUrl }">
            <div class="modal-box p-0 max-w-2xl bg-base-100 rounded-box overflow-hidden relative flex flex-col items-center border border-base-200/50 shadow-2xl">
                <button @click="activeZoomUrl = null"
                    class="btn btn-sm btn-circle absolute right-4 top-4 text-white bg-black/40 border-none hover:bg-black/60 hover:scale-105 active:scale-95 z-20">✕</button>
                <img v-if="renderedZoomUrl" :src="renderedZoomUrl"
                    class="max-w-full max-h-[85vh] object-contain rounded-box"
                    alt="Enlarged Chat Image" />
            </div>
            <form method="dialog" class="modal-backdrop bg-black/75 backdrop-blur-xs">
                <button @click="activeZoomUrl = null">close</button>
            </form>
        </dialog>
    </Teleport>
</template>

<style scoped>
/* 隐藏 Chrome, Safari 和 Opera 的滚动条 */
.no-scrollbar::-webkit-scrollbar {
    display: none;
}

/* 隐藏 IE, Edge 和 Firefox 的滚动条 */
.no-scrollbar {
    -ms-overflow-style: none;
    /* IE and Edge */
    scrollbar-width: none;
    /* Firefox */
}

.markdown-content :deep(h1),
.markdown-content :deep(h2),
.markdown-content :deep(h3) {
    font-weight: bold;
    margin-top: 0.5em;
    margin-bottom: 0.25em;
}

.markdown-content :deep(h1) {
    font-size: 1.3em;
}

.markdown-content :deep(h2) {
    font-size: 1.2em;
}

.markdown-content :deep(h3) {
    font-size: 1.1em;
}

.markdown-content :deep(p) {
    margin-bottom: 0.5em;
}

.markdown-content :deep(p:last-child) {
    margin-bottom: 0;
}

.markdown-content :deep(ul) {
    list-style-type: disc;
    margin-left: 1.25rem;
    margin-bottom: 0.5em;
}

.markdown-content :deep(ol) {
    list-style-type: decimal;
    margin-left: 1.25rem;
    margin-bottom: 0.5em;
}

.markdown-content :deep(li) {
    margin-bottom: 0.25em;
}

.markdown-content :deep(code) {
    background-color: rgba(255, 255, 255, 0.15);
    padding: 0.125rem 0.25rem;
    border-radius: 0.25rem;
    font-family: monospace;
    font-size: 0.9em;
}

.markdown-content :deep(pre) {
    background-color: rgba(0, 0, 0, 0.3);
    padding: 0.75rem;
    border-radius: 0.5rem;
    overflow-x: auto;
    margin-top: 0.5em;
    margin-bottom: 0.5em;
}

.markdown-content :deep(pre code) {
    background-color: transparent;
    padding: 0;
    font-size: 0.85em;
}

.markdown-content :deep(strong) {
    font-weight: bold;
}

.markdown-content :deep(em) {
    font-style: italic;
}

.markdown-content :deep(blockquote) {
    border-left: 3px solid rgba(255, 255, 255, 0.3);
    padding-left: 0.75rem;
    color: rgba(255, 255, 255, 0.7);
    margin: 0.5em 0;
}

.markdown-content :deep(a) {
    /* Bubbles sit on a darkened photo: a light tint of the theme's primary stays readable in every theme */
    color: color-mix(in oklab, var(--color-primary) 45%, white);
    text-decoration: underline;
}

/* Equalizer Animation */
.animate-eq-bar-1 {
    animation: eq-bounce 0.8s ease-in-out infinite alternate;
}

.animate-eq-bar-2 {
    animation: eq-bounce 0.5s ease-in-out infinite alternate;
    animation-delay: 0.15s;
}

.animate-eq-bar-3 {
    animation: eq-bounce 0.7s ease-in-out infinite alternate;
    animation-delay: 0.3s;
}

@keyframes eq-bounce {
    0% {
        height: 3px;
    }

    100% {
        height: 10px;
    }
}
</style>
