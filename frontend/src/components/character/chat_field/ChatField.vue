<script setup>
import { Globe, Maximize2, Minimize2, Volume2, VolumeX, X } from '@lucide/vue'
import { computed, nextTick, ref, useTemplateRef, onUnmounted, watch } from 'vue'
import InputField from '@/components/character/chat_field/input_field/InputField.vue'
import ChatHistory from '@/components/character/chat_field/chat_history/ChatHistory.vue'
import CharacterPhotoField from '@/components/character/chat_field/character_photo_field/CharacterPhotoField.vue'
import api from '@/js/http/api.js'
import CONFIG_API from '@/js/config/config.js'
import { useChatStream } from '@/composables/useChatStream.js'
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
    chatStream.abort()
    stopAllImagePolls()
    stopCurrentMessageAudio()
    closeAudioContext()
    history.value = []
    isTyping.value = false
    inputRef.value?.close()
}

function toggleFullscreen() {
    isFullscreen.value = !isFullscreen.value
}

const modalStyle = computed(() => {
    if (props.friend?.character?.background_image) {
        const image = `url(${props.friend.character.background_image})`
        if (isFullscreen.value) {
            return {
                backgroundImage: `${image}, linear-gradient(rgba(0, 0, 0, 0.65), rgba(0, 0, 0, 0.65)), ${image}`,
                backgroundSize: 'contain, cover, cover',
                backgroundPosition: 'center',
                backgroundRepeat: 'no-repeat',
            }
        }
        return {
            backgroundImage: image,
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

// 移除尚未出字的"正在输入"占位气泡（如全局横幅接管报错或插入系统提示前）
function clearEmptyPendingReply() {
    const last = history.value[history.value.length - 1]
    if (last && last.role === 'assistant' && !last.content && last.message_type !== 'image') {
        history.value.pop()
    }
}

// 系统提示（不是角色说的话、不保存）：居中显示。如果角色那条回复还是空的"正在输入"占位，先移除它
// level: 'error' = it failed, 'warning' = it worked differently or needs the user's attention
function handleSystemNotice(text, level = 'warning') {
    clearEmptyPendingReply()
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

const activeImagePollStoppers = new Set()

function stopAllImagePolls() {
    for (const stop of [...activeImagePollStoppers]) {
        stop()
    }
}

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
    let pollInterval = null
    const maxAttempts = 40 // Poll every 1s, up to 40s (photos take ~5s; failures are reported immediately)

    const stop = () => {
        if (finished) return
        finished = true
        if (pollInterval !== null) {
            clearInterval(pollInterval)
            pollInterval = null
        }
        activeImagePollStoppers.delete(stop)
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
            if (res.data.result && res.data.status === 'ready') {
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
            } else if (res.data.result && res.data.status === 'failed') {
                // 生图失败：移除占位；若已由全局横幅接管，不再在对话里重复插入错误提示
                stop()
                replaceImagePlaceholder(parentMessageId, null)
                const handledByBanner = isGeminiKeyError(res.data.code) && geminiKey.reportProblem(res.data.code, res.data.msg)
                if (!handledByBanner) {
                    handleSystemNotice(res.data.msg, 'error')
                }
            } else {
                console.log(`📸 [handleImagePending] Image still generating... (Attempt ${attempts}/${maxAttempts})`)
            }
        } catch (e) {
            console.error("📸 [handleImagePending] Error polling image:", e)
        }
    }

    activeImagePollStoppers.add(stop)
    pollInterval = setInterval(poll, 1000)
    poll() // check right away instead of waiting the first second
}

// ================= Voice Player & Web Audio API (PCM Streaming) =================
const autoplayVoice = ref(true)
const currentPlayingMsg = ref(null)
let activeAudio = null
let audioPlayToken = 0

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

function closeAudioContext() {
    if (audioCtx && audioCtx.state !== 'closed') {
        try {
            Promise.resolve(audioCtx.close()).catch(() => { })
        } catch (e) { }
    }
    audioCtx = null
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

    const playToken = ++audioPlayToken
    currentPlayingMsg.value = msg
    msg.playState = 'loading'

    let url = msg.audio_url

    // If we still don't have a URL, request it from the backend MessageTTSView
    if (!url) {
        try {
            const cleanId = String(msg.id).replace('ai-', '')
            const res = await api.post('/api/friend/message/tts/', {
                message_id: cleanId
            })
            if (res.data?.result) {
                url = resolveMediaUrl(res.data.audio_url)
                msg.audio_url = url // Cache it on the message object
            } else {
                if (!isOpen.value || playToken !== audioPlayToken) return
                toast.show(res.data?.msg || 'Failed to synthesize audio', 'error', 4000)
                stopCurrentMessageAudio()
                return
            }
        } catch (err) {
            if (!isOpen.value || playToken !== audioPlayToken) return
            console.error("Failed to play message audio:", err)
            if (!err.handledByBanner) {
                toast.show(err.message, 'error', 4000)
            }
            stopCurrentMessageAudio()
            return
        }
    }

    if (!isOpen.value || playToken !== audioPlayToken) return

    if (!url) {
        toast.show('No audio URL available', 'error', 4000)
        stopCurrentMessageAudio()
        return
    }

    // Create new Audio element and play
    const audio = new Audio(resolveMediaUrl(url))
    activeAudio = audio

    audio.onplaying = () => {
        if (playToken === audioPlayToken) {
            msg.playState = 'playing'
        }
    }

    audio.onended = () => {
        if (playToken === audioPlayToken) {
            stopCurrentMessageAudio()
        }
    }

    audio.onerror = (e) => {
        if (playToken !== audioPlayToken) return
        console.error("Audio error:", e)
        stopCurrentMessageAudio()
    }

    // Play immediately, the browser will buffer and stream it
    audio.play().catch(err => {
        if (playToken !== audioPlayToken) return
        console.error("Playback failed:", err)
        stopCurrentMessageAudio()
    })
}

const stopCurrentMessageAudio = () => {
    audioPlayToken++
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

const chatStream = useChatStream({
    onContent: (delta) => handleAddToLastMessage(delta),
    onMeta: (meta) => handleAddToLastMessage(null, meta),
    onAudioChunk: handleAudioChunk,
    onImagePending: handleImagePending,
    onSystemNotice: handleSystemNotice,
    onClearPendingReply: clearEmptyPendingReply,
    onSearchSuggestions: handleSearchSuggestions,
    onSearchUnavailable: handleSearchUnavailable,
    onInterrupted: handleReplyInterrupted,
    onFinally: () => inputRef.value?.focus(),
})

function handleInterrupt() {
    chatStream.abort()
    stopCurrentMessageAudio()
}

function handleSend({ text, photo }) {
    if (!props.friend) return
    handleInterrupt()

    const now = new Date().toISOString()
    handlePushBackMessage({ role: 'user', content: text, time: now })
    handlePushBackMessage({ role: 'assistant', content: '', time: now })
    initAudioStream()

    chatStream.send({
        friendId: props.friend.friend_id,
        message: text,
        voiceEnabled: autoplayVoice.value,
        photo,
        search: webSearch.value,
    })
}

onUnmounted(() => {
    document.body.style.overflow = ''
    chatStream.abort()
    stopAllImagePolls()
    stopCurrentMessageAudio()
    closeAudioContext()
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
                            <Globe :class="webSearch ? 'text-primary' : 'text-base-content/60'" class="w-4 h-4" />
                        </button>

                        </div>

                        <!-- Autoplay Voice Toggle -->
                        <div class="tooltip tooltip-bottom" :data-tip="autoplayVoice ? 'Voice autoplay: on' : 'Voice autoplay: off'">
                        <button @click="toggleAutoplay"
                            class="btn btn-circle btn-sm bg-base-100/80 backdrop-blur-sm border-base-300 hover:bg-base-200 transition-colors shadow-md text-base-content"
                            aria-label="Voice autoplay">
                            <Volume2 v-if="autoplayVoice" class="w-4 h-4 text-primary" />
                            <VolumeX v-else class="w-4 h-4 text-base-content/60" />
                        </button>

                        </div>

                        <!-- Fullscreen toggle -->
                        <div class="tooltip tooltip-bottom" :data-tip="isFullscreen ? 'Exit fullscreen' : 'Fullscreen'">
                        <button @click="toggleFullscreen"
                            class="btn btn-circle btn-sm bg-base-100/80 backdrop-blur-sm border-base-300 hover:bg-base-200 transition-colors shadow-md text-base-content"
                            aria-label="Fullscreen">
                            <Maximize2 v-if="!isFullscreen" class="w-4 h-4" />
                            <Minimize2 v-else class="w-4 h-4" />
                        </button>

                        <!-- Close button -->
                        </div>

                        <div class="tooltip tooltip-bottom" data-tip="Close">
                        <button @click="closeModal"
                            class="btn btn-circle btn-sm bg-base-100/80 backdrop-blur-sm border-base-300 hover:bg-error hover:text-error-content hover:border-error transition-colors shadow-md"
                            aria-label="Close">
                            <X class="h-4 w-4" />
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
                            @send="handleSend" @interrupt="handleInterrupt" />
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
