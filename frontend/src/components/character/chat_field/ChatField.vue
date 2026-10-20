<script setup>
import { computed, nextTick, ref, useTemplateRef, onUnmounted, watch } from 'vue'
import InputField from '@/components/character/chat_field/input_field/InputField.vue'
import ChatHistory from '@/components/character/chat_field/chat_history/ChatHistory.vue'
import CharacterPhotoField from '@/components/character/chat_field/character_photo_field/CharacterPhotoField.vue'
import api from '@/js/http/api.js'
import CONFIG_API from '@/js/config/config.js'
import { useGeminiKeyStore, isGeminiKeyError } from '@/stores/geminiKey.js'
import { useToastStore } from '@/stores/toast'

function resolveMediaUrl(url) {
    if (!url) return url
    return url.startsWith('/') ? CONFIG_API.HTTP_URL + url : url
}


const props = defineProps(['friend'])
const geminiKey = useGeminiKeyStore()
const toast = useToastStore()

const inputRef = useTemplateRef('input-ref')
const chatHistoryRef = useTemplateRef('chat-history-ref')

const isOpen = ref(false)
const isFullscreen = ref(false)
const history = ref([])
const isTyping = ref(false)

// Lock/unlock body scroll when modal opens/closes to prevent background page scrolling
watch(isOpen, (open) => {
    if (open) {
        document.body.style.overflow = 'hidden'
    } else {
        document.body.style.overflow = ''
    }
})

async function showModal() {
    isFullscreen.value = false
    isOpen.value = true
    await nextTick()
    inputRef.value?.focus()
}

function closeModal() {
    isOpen.value = false
    isFullscreen.value = false
    history.value = []
    isTyping.value = false
    inputRef.value?.close()
}

function toggleFullscreen() {
    isFullscreen.value = !isFullscreen.value
}

const modalStyle = computed(() => {
    if (props.friend?.character?.background_image) {
        return {
            backgroundImage: `url(${props.friend.character.background_image})`,
            backgroundSize: 'cover',
            backgroundPosition: 'center',
            backgroundRepeat: 'no-repeat',
        }
    }
    return {}
})

function handlePushBackMessage(msg) {
    // Prevent duplicate messages (only check the last 5 messages since duplicates only occur on the latest response)
    const isDuplicate = history.value.slice(-5).some(m => {
        if (msg.id && m.id === msg.id) return true
        if (msg.message_type === 'image' && m.message_type === 'image' && m.content === msg.content) return true
        return false
    })

    if (isDuplicate) {
        console.log("📸 [handlePushBackMessage] Suppressed duplicate image/message:", msg)
        return
    }

    history.value.push(msg)
    chatHistoryRef.value?.scrollToBottom()
}

// 系统提示（不是角色说的话、不保存）：居中显示。如果角色那条回复还是空的"正在输入"占位，先移除它
// level: 'error' = it failed, 'warning' = it worked differently or needs the user's attention
function handleSystemNotice(text, level = 'warning') {
    const last = history.value[history.value.length - 1]
    if (last && last.role === 'assistant' && !last.content && last.message_type !== 'image') {
        history.value.pop()
    }
    history.value.push({ role: 'system', content: text, level, time: new Date().toISOString() })
    chatHistoryRef.value?.scrollToBottom()
}

function handleAddToLastMessage(delta, meta) {
    // Find the last assistant message that is NOT an image, to avoid overwriting image content
    const last = [...history.value].reverse().find(msg => msg.role === 'assistant' && msg.message_type !== 'image')
    if (!last) {
        console.warn("⚠️ [handleAddToLastMessage] No target assistant text message found in history to append to.")
        return
    }

    if (meta) {
        console.log("📝 [handleAddToLastMessage] Applying final meta to message:", last.id || 'placeholder', "meta:", meta)
        last.content = meta.output
        last.time = meta.create_time
        last.id = `ai-${meta.id}`
        last.audio_url = resolveMediaUrl(meta.audio_url)

        // Autoplay if enabled, but only if we weren't already playing the chunks in real-time,
        // we haven't already played/queued the streaming chunks for this message,
        // and the user hasn't manually interrupted/interacted with other audio.
        if (autoplayVoice.value && last.audio_url && !isPlayingStreamingQueue && !last.hasPlayedStreaming && !ignoreIncomingChunks.value) {
            playMessageAudio(last)
        }
    } else if (delta) {
        last.content += delta
    }
    chatHistoryRef.value?.scrollToBottom()
}

function handlePushFrontMessage(msg) {
    history.value.unshift(msg)
}

const activePollIntervals = ref([])

// "Taking a photo" placeholder: message_type 'image' so the text/voice handlers skip it like a real photo
function imagePlaceholderId(parentMessageId) {
    return `image-pending-${parentMessageId}`
}

// Replaces the placeholder with msg, or just removes it when msg is null. Returns whether it was there.
function replaceImagePlaceholder(parentMessageId, msg) {
    const index = history.value.findIndex(m => m.id === imagePlaceholderId(parentMessageId))
    if (index === -1) return false
    if (msg) history.value.splice(index, 1, msg)
    else history.value.splice(index, 1)
    return true
}

function handleImagePending(parentMessageId) {
    console.log("📸 [handleImagePending] Background image generation started for parent text message:", parentMessageId)
    handlePushBackMessage({
        id: imagePlaceholderId(parentMessageId),
        role: 'assistant',
        content: '',
        message_type: 'image',
        pending: true,
    })

    let attempts = 0
    let finished = false
    const maxAttempts = 40 // Poll every 1s, up to 40s (HD photos take ~10s; failures are reported immediately)

    const stop = () => {
        finished = true
        clearInterval(pollInterval)
        activePollIntervals.value = activePollIntervals.value.filter(i => i !== pollInterval)
    }

    const poll = async () => {
        if (finished) return
        attempts++
        if (attempts > maxAttempts) {
            console.warn("📸 [handleImagePending] Polling timed out.")
            stop()
            replaceImagePlaceholder(parentMessageId, null)
            handleSystemNotice("The photo is taking longer than usual. If it finishes, it will appear when you reopen this chat.")
            return
        }

        try {
            const res = await api.get('/api/friend/message/check_image/', {
                params: { parent_message_id: parentMessageId }
            })
            if (finished) return // another poll already handled the result
            if (res.data.result === 'success' && res.data.status === 'ready') {
                console.log("📸 [handleImagePending] Image ready!", res.data.message)
                stop()
                const imageMsg = {
                    id: `ai-${res.data.message.id}`,
                    role: 'assistant',
                    content: resolveMediaUrl(res.data.message.output),
                    message_type: 'image',
                    time: res.data.message.create_time
                }
                // Swap in place so the photo appears where the placeholder was
                if (!replaceImagePlaceholder(parentMessageId, imageMsg)) handlePushBackMessage(imageMsg)
                chatHistoryRef.value?.scrollToBottom()
            } else if (res.data.result === 'success' && res.data.status === 'failed') {
                // 生图失败：移除占位，在对话里说明原因
                stop()
                replaceImagePlaceholder(parentMessageId, null)
                handleSystemNotice(res.data.msg, 'error')
                if (isGeminiKeyError(res.data.code)) geminiKey.reportProblem(res.data.code, res.data.msg)
            } else {
                console.log(`📸 [handleImagePending] Image still generating... (Attempt ${attempts}/${maxAttempts})`)
            }
        } catch (e) {
            console.error("📸 [handleImagePending] Error polling image:", e)
        }
    }

    const pollInterval = setInterval(poll, 1000)
    activePollIntervals.value.push(pollInterval)
    poll() // check right away instead of waiting the first second
}

// ================= Voice Player & Web Audio API (PCM Streaming) =================
const autoplayVoice = ref(true)
const currentPlayingMsg = ref(null)
let activeAudio = null

// Web Audio API Context & Scheduler for PCM Stream
let audioCtx = null
let scheduledEndTime = 0
let activeSources = []
let isPlayingStreamingQueue = false
const streamingPlayingMsg = ref(null)
const ignoreIncomingChunks = ref(false)
let pcmRemainder = null

function getAudioContext() {
    if (!audioCtx || audioCtx.state === 'closed') {
        const AudioContextClass = window.AudioContext || window.webkitAudioContext
        audioCtx = new AudioContextClass({ sampleRate: 24000 })
    }
    if (audioCtx.state === 'suspended') {
        audioCtx.resume()
    }
    return audioCtx
}

// Convert Base64 raw PCM (16-bit signed, mono, 24000Hz) to AudioBuffer with remainder buffering
function base64PcmToAudioBuffer(base64Data, ctx) {
    const binaryStr = atob(base64Data)
    const incomingBytes = new Uint8Array(binaryStr.length)
    for (let i = 0; i < binaryStr.length; i++) {
        incomingBytes[i] = binaryStr.charCodeAt(i)
    }

    // 1. 拼接上一次遗留的单字节
    let bytes = incomingBytes
    if (pcmRemainder !== null) {
        bytes = new Uint8Array(incomingBytes.length + 1)
        bytes[0] = pcmRemainder
        bytes.set(incomingBytes, 1)
        pcmRemainder = null
    }

    // 2. 如果拼完后总字节数为奇数，暂存最后一个字节供下次拼接，本次只处理偶数部分
    if (bytes.length % 2 !== 0) {
        pcmRemainder = bytes[bytes.length - 1]
        bytes = bytes.subarray(0, bytes.length - 1)
    }

    if (bytes.length === 0) {
        return null
    }

    // 16-bit PCM = 2 bytes per sample
    const int16Array = new Int16Array(bytes.buffer, bytes.byteOffset, bytes.length / 2)
    const float32Array = new Float32Array(int16Array.length)
    for (let i = 0; i < int16Array.length; i++) {
        float32Array[i] = int16Array[i] / 32768.0
    }

    const audioBuffer = ctx.createBuffer(1, float32Array.length, 24000)
    audioBuffer.copyToChannel(float32Array, 0)
    return audioBuffer
}

// Load individual friend's autoplay preference
watch(() => props.friend?.friend_id, (newId) => {
    if (newId) {
        const stored = localStorage.getItem(`autoplay_voice_friend_${newId}`)
        autoplayVoice.value = stored !== 'false' // default to true
    }
}, { immediate: true })

function toggleAutoplay() {
    autoplayVoice.value = !autoplayVoice.value
    if (props.friend?.friend_id) {
        localStorage.setItem(`autoplay_voice_friend_${props.friend.friend_id}`, String(autoplayVoice.value))
    }
    toast.show(autoplayVoice.value ? 'Voice autoplay on — replies will be read aloud'
        : 'Voice autoplay off — tap Play Voice on a reply to listen', 'success')
}

// 回复被打断：还没出字的空气泡直接移除；已经有字的，隐藏会一直卡在"Generating Voice..."的语音按钮
// （服务器会保存已生成的部分，刷新后照常显示，可以播放）
function handleReplyInterrupted() {
    const last = history.value[history.value.length - 1]
    if (!last || last.role !== 'assistant' || last.message_type === 'image' || last.id) return
    if (!last.content) {
        history.value.pop()
    } else {
        last.interrupted = true
    }
}

// 🌐 联网开关：每个对话单独记住，默认关闭。开着时角色需要现实信息才会搜索（不是每条都搜）
const webSearch = ref(false)

watch(() => props.friend?.friend_id, (newId) => {
    if (newId) webSearch.value = localStorage.getItem(`web_search_friend_${newId}`) === 'true'
}, { immediate: true })

function setWebSearch(on) {
    webSearch.value = on
    if (props.friend?.friend_id) {
        localStorage.setItem(`web_search_friend_${props.friend.friend_id}`, String(on))
    }
}

function toggleWebSearch() {
    if (!webSearch.value && geminiKey.searchUnavailable) {
        toast.show("Web search isn't available with your Gemini API key — Google's free tier doesn't include it.", 'warning', 4000)
        return
    }
    setWebSearch(!webSearch.value)
    const name = props.friend?.character?.name || 'Your friend'
    toast.show(webSearch.value ? `Web search on — ${name} can look things up when needed`
        : `Web search off — ${name} won't look anything up`, 'success')
}

// 联网用不了（免费 Key 等）：关掉开关，提示已经显示在对话里
function handleSearchUnavailable() {
    setWebSearch(false)
}

// 模型真的联网搜索了：把 Google 的搜索建议挂到这条回复下（按条款不保存，刷新后不再显示）
function handleSearchSuggestions(html) {
    const last = [...history.value].reverse().find(msg => msg.role === 'assistant' && msg.message_type !== 'image')
    if (last) last.search_suggestions = html
}

const initAudioStream = () => {
    pcmRemainder = null
    ignoreIncomingChunks.value = false
    stopCurrentMessageAudio()
    stopStreamingQueueAudio()
    if (audioCtx && audioCtx.state !== 'closed') {
        scheduledEndTime = audioCtx.currentTime
    } else {
        scheduledEndTime = 0
    }
}

const handleAudioChunk = (base64Data) => {
    try {
        const last = [...history.value].reverse().find(msg => msg.role === 'assistant' && msg.message_type !== 'image')
        if (last) {
            if (autoplayVoice.value && !ignoreIncomingChunks.value) {
                const ctx = getAudioContext()
                const audioBuffer = base64PcmToAudioBuffer(base64Data, ctx)
                if (!audioBuffer) return

                const source = ctx.createBufferSource()
                source.buffer = audioBuffer
                source.connect(ctx.destination)

                const now = ctx.currentTime
                const startTime = Math.max(now, scheduledEndTime)
                source.start(startTime)
                scheduledEndTime = startTime + audioBuffer.duration

                activeSources.push(source)
                isPlayingStreamingQueue = true
                streamingPlayingMsg.value = last
                last.playState = 'playing'
                last.hasPlayedStreaming = true

                source.onended = () => {
                    const idx = activeSources.indexOf(source)
                    if (idx !== -1) {
                        activeSources.splice(idx, 1)
                    }
                    if (activeSources.length === 0 && ctx.currentTime >= scheduledEndTime - 0.05) {
                        isPlayingStreamingQueue = false
                        if (streamingPlayingMsg.value) {
                            streamingPlayingMsg.value.playState = 'idle'
                            streamingPlayingMsg.value = null
                        }
                    }
                }
            }
        } else {
            console.warn("⚠️ [handleAudioChunk] No target assistant text message found to append audio chunk.")
        }
    } catch (e) {
        console.error("Error scheduling PCM audio chunk:", e)
    }
}

const stopStreamingQueueAudio = () => {
    pcmRemainder = null
    activeSources.forEach(source => {
        try {
            source.stop()
            source.disconnect()
        } catch (e) { }
    })
    activeSources = []
    scheduledEndTime = 0
    isPlayingStreamingQueue = false
    if (streamingPlayingMsg.value) {
        streamingPlayingMsg.value.playState = 'idle'
        streamingPlayingMsg.value = null
    }
}

const playMessageAudio = async (msg) => {
    if (!msg.id) {
        console.warn("Cannot play audio: message has no database ID yet (still generating).")
        return
    }

    // Since the user is manually playing a message, ignore any new incoming stream chunks
    ignoreIncomingChunks.value = true

    // If the clicked message is already playing, pause it and stop
    if (currentPlayingMsg.value === msg) {
        if (msg.playState === 'playing' || msg.playState === 'loading') {
            stopCurrentMessageAudio()
            return
        }
    }

    // Stop any currently playing audio first
    stopCurrentMessageAudio()

    currentPlayingMsg.value = msg
    msg.playState = 'loading'

    try {
        let url = msg.audio_url

        // If we still don't have a URL, request it from the backend MessageTTSView
        if (!url) {
            const cleanId = String(msg.id).replace('ai-', '')
            const res = await api.post('/api/friend/message/tts/', {
                message_id: cleanId
            })
            if (res.data && res.data.result === 'success') {
                url = resolveMediaUrl(res.data.audio_url)
                msg.audio_url = url // Cache it on the message object
            } else {
                throw new Error(res.data?.msg || 'Failed to synthesize audio')
            }
        }

        if (!url) {
            throw new Error('No audio URL available')
        }

        // Create new Audio element and play
        activeAudio = new Audio(resolveMediaUrl(url))

        activeAudio.onplaying = () => {
            if (currentPlayingMsg.value === msg) {
                msg.playState = 'playing'
            }
        }

        activeAudio.onended = () => {
            stopCurrentMessageAudio()
        }

        activeAudio.onerror = (e) => {
            console.error("Audio error:", e)
            stopCurrentMessageAudio()
        }

        // Play immediately, the browser will buffer and stream it
        activeAudio.play().catch(err => {
            console.error("Playback failed:", err)
            stopCurrentMessageAudio()
        })

    } catch (err) {
        console.error("Failed to play message audio:", err)
        toast.show(err.response?.data?.msg || err.message || "Couldn't play this message. Please try again.", 'error', 4000)
        stopCurrentMessageAudio()
    }
}

const stopCurrentMessageAudio = () => {
    if (activeAudio) {
        try {
            activeAudio.pause()
        } catch (e) { }
        activeAudio = null
    }
    stopStreamingQueueAudio()
    if (currentPlayingMsg.value) {
        currentPlayingMsg.value.playState = 'idle'
        currentPlayingMsg.value = null
    }
}

onUnmounted(() => {
    document.body.style.overflow = ''
    activePollIntervals.value.forEach(interval => clearInterval(interval))
    stopCurrentMessageAudio()
    if (audioCtx && audioCtx.state !== 'closed') {
        try {
            audioCtx.close()
        } catch (e) { }
        audioCtx = null
    }
})

defineExpose({ showModal })
</script>

<template>
    <Teleport to="body">
        <Transition name="chat-modal">
            <div v-if="isOpen" class="fixed inset-0 z-[9999] flex items-center justify-center"
                :class="isFullscreen ? 'p-0' : 'p-4'" @click.self="closeModal">

                <!-- Backdrop -->
                <div class="absolute inset-0 bg-black/60 backdrop-blur-sm pointer-events-none"></div>

                <!-- Modal panel -->
                <div class="relative z-10 flex flex-col border transition-all duration-1000 overflow-hidden" :class="[
                    isFullscreen ? 'w-full h-full rounded-none' : 'w-full max-w-lg h-[65vh] rounded-box',
                    'panel-default'
                ]" :style="modalStyle">

                    <!-- Background overlay -->
                    <div class="absolute inset-0 bg-black/45 pointer-events-none z-0"></div>

                    <!-- Controls: top-right, same as original -->
                    <div class="absolute top-4 right-4 z-50 flex items-center gap-2">
                        <!-- 按钮提示统一用 daisyUI tooltip（显示在按钮下方）；开关类设置点击后再用 toast 说明新状态 -->
                        <!-- Web Search Toggle -->
                        <div class="tooltip tooltip-bottom" :data-tip="geminiKey.searchUnavailable ? 'Web search needs a paid Gemini API key'
                                : webSearch ? 'Web search: on' : 'Web search: off'">
                        <button @click="toggleWebSearch"
                            class="btn btn-circle btn-sm bg-base-100/80 backdrop-blur-sm border-base-300 hover:bg-base-200 transition-colors shadow-md text-base-content"
                            :class="{ 'opacity-50': geminiKey.searchUnavailable }"
                            aria-label="Web search">
                            <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="2"
                                stroke="currentColor" class="w-4 h-4" :class="webSearch ? 'text-primary' : 'text-base-content/60'">
                                <path stroke-linecap="round" stroke-linejoin="round"
                                    d="M12 21a9.004 9.004 0 0 0 8.716-6.747M12 21a9.004 9.004 0 0 1-8.716-6.747M12 21c2.485 0 4.5-4.03 4.5-9S14.485 3 12 3m0 18c-2.485 0-4.5-4.03-4.5-9S9.515 3 12 3m0 0a8.997 8.997 0 0 1 7.843 4.582M12 3a8.997 8.997 0 0 0-7.843 4.582m15.686 0A11.953 11.953 0 0 1 12 10.5c-2.998 0-5.74-1.1-7.843-2.918m15.686 0A8.959 8.959 0 0 1 21 12c0 .778-.099 1.533-.284 2.253m0 0A17.919 17.919 0 0 1 12 16.5c-3.162 0-6.133-.815-8.716-2.247m0 0A9.015 9.015 0 0 1 3 12c0-1.605.42-3.113 1.157-4.418" />
                            </svg>
                        </button>

                        </div>

                        <!-- Autoplay Voice Toggle -->
                        <div class="tooltip tooltip-bottom" :data-tip="autoplayVoice ? 'Voice autoplay: on' : 'Voice autoplay: off'">
                        <button @click="toggleAutoplay"
                            class="btn btn-circle btn-sm bg-base-100/80 backdrop-blur-sm border-base-300 hover:bg-base-200 transition-colors shadow-md text-base-content"
                            aria-label="Voice autoplay">
                            <svg v-if="autoplayVoice" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24"
                                stroke-width="2" stroke="currentColor" class="w-4 h-4 text-primary">
                                <path stroke-linecap="round" stroke-linejoin="round"
                                    d="M19.114 5.636a9 9 0 010 12.728M16.463 8.288a5.25 5.25 0 010 7.424M6.75 8.25l4.72-4.72a.75.75 0 011.28.53v15.88a.75.75 0 01-1.28.53l-4.72-4.72H4.51c-.88 0-1.704-.507-1.938-1.354A9.01 9.01 0 012.25 12c0-.83.112-1.633.322-2.396C2.806 8.756 3.63 8.25 4.51 8.25H6.75z" />
                            </svg>
                            <svg v-else xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24"
                                stroke-width="2" stroke="currentColor" class="w-4 h-4 text-base-content/60">
                                <path stroke-linecap="round" stroke-linejoin="round"
                                    d="M17.25 9.75L19.5 12m0 0l2.25 2.25M19.5 12l2.25-2.25M19.5 12l-2.25 2.25m-10.5-6L11.47 3.53a.75.75 0 011.28.53v15.88a.75.75 0 01-1.28.53l-4.72-4.72H4.51c-.88 0-1.704-.507-1.938-1.354A9.009 9.009 0 012.25 12c0-.83.112-1.633.322-2.396C2.806 8.756 3.63 8.25 4.51 8.25H6.75z" />
                            </svg>
                        </button>

                        </div>

                        <!-- Fullscreen toggle -->
                        <div class="tooltip tooltip-bottom" :data-tip="isFullscreen ? 'Exit fullscreen' : 'Fullscreen'">
                        <button @click="toggleFullscreen"
                            class="btn btn-circle btn-sm bg-base-100/80 backdrop-blur-sm border-base-300 hover:bg-base-200 transition-colors shadow-md text-base-content"
                            aria-label="Fullscreen">
                            <svg v-if="!isFullscreen" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24"
                                stroke-width="2" stroke="currentColor" class="w-4 h-4">
                                <path stroke-linecap="round" stroke-linejoin="round"
                                    d="M3.75 3.75v4.5m0-4.5h4.5m-4.5 0L9 9M3.75 20.25v-4.5m0 4.5h4.5m-4.5 0L9 15M20.25 3.75h-4.5m4.5 0v4.5m0-4.5L15 9m5.25 11.25h-4.5m4.5 0v-4.5m0 4.5L15 15" />
                            </svg>
                            <svg v-else xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24"
                                stroke-width="2" stroke="currentColor" class="w-4 h-4">
                                <path stroke-linecap="round" stroke-linejoin="round"
                                    d="M9 9V4.5M9 9H4.5M9 9L3.75 3.75M9 15v4.5M9 15H4.5M9 15l-5.25 5.25M15 9h4.5M15 9V4.5M15 9l5.25-5.25M15 15h4.5M15 15v4.5M15 15l5.25 5.25" />
                            </svg>
                        </button>

                        <!-- Close button -->
                        </div>

                        <div class="tooltip tooltip-bottom" data-tip="Close">
                        <button @click="closeModal"
                            class="btn btn-circle btn-sm bg-base-100/80 backdrop-blur-sm border-base-300 hover:bg-error hover:text-error-content hover:border-error transition-colors shadow-md"
                            aria-label="Close">
                            <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" fill="none" viewBox="0 0 24 24"
                                stroke="currentColor">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                                    d="M6 18L18 6M6 6l12 12" />
                            </svg>
                        </button>
                        </div>
                    </div>

                    <!-- Header: character strip -->
                    <div
                        class="relative z-10 flex items-center gap-3 pl-4 pr-28 py-3 bg-black/50 backdrop-blur-md border-b border-white/10 shadow-md shrink-0">
                        <CharacterPhotoField v-if="friend" :character="friend.character" :isTyping="isTyping" />
                    </div>

                    <!-- Chat history -->
                    <div class="relative z-10 flex-1 min-h-0 flex flex-col">
                        <ChatHistory ref="chat-history-ref" v-if="friend" :history="history"
                            :friendId="friend.friend_id" :character="friend.character"
                            @pushFrontMessage="handlePushFrontMessage" @playAudio="playMessageAudio" />
                    </div>

                    <!-- Input -->
                    <div class="relative z-10 shrink-0">
                        <InputField v-if="friend" ref="input-ref" :friendId="friend.friend_id"
                            :voiceEnabled="autoplayVoice" @pushBackMessage="handlePushBackMessage"
                            @addToLastMessage="handleAddToLastMessage"
                            :webSearch="webSearch"
                            @systemNotice="handleSystemNotice"
                            @searchSuggestions="handleSearchSuggestions" @searchUnavailable="handleSearchUnavailable"
                            @replyInterrupted="handleReplyInterrupted"
                            @stopAudio="stopCurrentMessageAudio" @audioChunk="handleAudioChunk" @initAudioStream="initAudioStream"
                            @imagePending="handleImagePending" />
                    </div>
                </div>
            </div>
        </Transition>
    </Teleport>
</template>

<style scoped>
.chat-modal-enter-active,
.chat-modal-leave-active {
    transition: opacity 0.25s ease, transform 0.25s ease;
}

.chat-modal-enter-from,
.chat-modal-leave-to {
    opacity: 0;
    transform: scale(0.95);
}

/* Panel Borders and Outer Glows */
.panel-default {
    border-color: rgba(255, 255, 255, 0.1);
    box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.55);
}
</style>
