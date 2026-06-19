<script setup>
import { ref, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { marked } from 'marked'
import api from '@/js/http/api.js'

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

const emit = defineEmits(['pushFrontMessage'])

const containerRef = ref(null)
const sentinelRef = ref(null)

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
                emit('pushFrontMessage', {
                    id: `ai-${m.id}`,
                    role: 'assistant',
                    content: m.output,
                    message_type: m.message_type,
                    time: m.create_time
                })
                emit('pushFrontMessage', {
                    id: `user-${m.id}`,
                    role: 'user',
                    content: m.user_message,
                    time: m.create_time
                })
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

const renderMarkdown = (text) => {
    if (!text) return ''
    return marked.parse(text)
}

const formatTime = (dateStr) => {
    if (!dateStr) return ''
    const d = new Date(dateStr)
    return d.toLocaleTimeString([], {
        hour: '2-digit',
        minute: '2-digit',
        timeZone: 'America/Los_Angeles'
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
            <div class="max-w-[85%] bg-white/15 backdrop-blur-md text-white rounded-2xl rounded-bl-sm px-4 py-2.5 text-base leading-relaxed shadow-md border border-white/10 markdown-content"
                v-html="renderMarkdown(character.greeting)">
            </div>
        </div>

        <!-- Message history -->
        <template v-for="(msg, index) in history" :key="msg.id || index">

            <!-- User message -->
            <div v-if="msg.role === 'user'" class="flex items-end gap-2 flex-row-reverse">
                <div class="max-w-[85%]">
                    <div class="bg-primary/90 text-primary-content rounded-2xl rounded-br-sm px-4 py-2.5 text-base leading-relaxed shadow-md whitespace-pre-wrap">
                        {{ msg.content }}
                    </div>
                    <p class="text-xs text-white/30 mt-1 mr-1 text-right">{{ formatTime(msg.time) }}</p>
                </div>
            </div>

            <!-- Assistant message -->
            <div v-else-if="msg.role === 'assistant'" class="flex items-end gap-2">
                <div class="avatar shrink-0">
                    <div class="w-12 h-12 rounded-full bg-base-300 overflow-hidden ring-2 ring-white/20">
                        <img v-if="character.photo" :src="character.photo" class="object-cover w-full h-full" />
                        <span v-else class="flex items-center justify-center w-full h-full text-lg font-black text-primary">
                            {{ character.name?.charAt(0) }}
                        </span>
                    </div>
                </div>
                <div class="max-w-[85%]">
                    <!-- Typing dots: only when content is empty -->
                    <div v-if="!msg.content && index === history.length - 1"
                        class="bg-white/15 backdrop-blur-md border border-white/10 rounded-2xl rounded-bl-sm px-4 py-2.5 shadow-md">
                        <div class="flex gap-1 items-center h-4">
                            <span class="w-2 h-2 bg-white/60 rounded-full animate-bounce" style="animation-delay: 0ms"></span>
                            <span class="w-2 h-2 bg-white/60 rounded-full animate-bounce" style="animation-delay: 150ms"></span>
                            <span class="w-2 h-2 bg-white/60 rounded-full animate-bounce" style="animation-delay: 300ms"></span>
                        </div>
                    </div>
                    <!-- Content when streaming or complete -->
                    <div v-else-if="msg.message_type === 'image'" class="overflow-hidden rounded-2xl rounded-bl-sm shadow-md border border-white/10 max-w-xs sm:max-w-sm">
                        <img :src="msg.content" alt="Selfie" class="object-cover w-full h-auto max-h-80 hover:scale-105 transition-transform duration-300" />
                    </div>
                    <div v-else
                        class="bg-white/15 backdrop-blur-md text-white rounded-2xl rounded-bl-sm px-4 py-2.5 text-base leading-relaxed shadow-md border border-white/10 markdown-content"
                        v-html="renderMarkdown(msg.content)">
                    </div>
                    <p class="text-xs text-white/30 mt-1 ml-1">{{ formatTime(msg.time) }}</p>
                </div>
            </div>
        </template>
    </div>
</template>

<style scoped>
/* 隐藏 Chrome, Safari 和 Opera 的滚动条 */
.no-scrollbar::-webkit-scrollbar {
    display: none;
}

/* 隐藏 IE, Edge 和 Firefox 的滚动条 */
.no-scrollbar {
    -ms-overflow-style: none; /* IE and Edge */
    scrollbar-width: none; /* Firefox */
}

.markdown-content :deep(h1), .markdown-content :deep(h2), .markdown-content :deep(h3) {
    font-weight: bold;
    margin-top: 0.5em;
    margin-bottom: 0.25em;
}
.markdown-content :deep(h1) { font-size: 1.3em; }
.markdown-content :deep(h2) { font-size: 1.2em; }
.markdown-content :deep(h3) { font-size: 1.1em; }
.markdown-content :deep(p) { margin-bottom: 0.5em; }
.markdown-content :deep(p:last-child) { margin-bottom: 0; }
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
.markdown-content :deep(li) { margin-bottom: 0.25em; }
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
.markdown-content :deep(strong) { font-weight: bold; }
.markdown-content :deep(em) { font-style: italic; }
.markdown-content :deep(blockquote) {
    border-left: 3px solid rgba(255, 255, 255, 0.3);
    padding-left: 0.75rem;
    color: rgba(255, 255, 255, 0.7);
    margin: 0.5em 0;
}
.markdown-content :deep(a) {
    color: #38bdf8;
    text-decoration: underline;
}
</style>
