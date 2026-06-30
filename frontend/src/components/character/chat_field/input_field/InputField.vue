<script setup>
import { ref, nextTick, onBeforeUnmount } from 'vue'
import streamApi from '@/js/http/streamApi.js'
import api from '@/js/http/api.js'
import CONFIG_API from '@/js/config/config.js'
import { MicVAD } from '@ricky0123/vad-web'

const props = defineProps({
    friendId: {
        type: [Number, String],
        required: true
    },
    voiceEnabled: {
        type: Boolean,
        default: true
    }
})

const emit = defineEmits([
    'pushBackMessage',
    'addToLastMessage',
    'emotionChange',
    'typingState',
    'stopAudio',
    'audioChunk',
    'initAudioStream',
    'imagePending'
])

const inputText = ref('')
const isSending = ref(false)
const inputRef = ref(null)
const searchEnabled = ref(localStorage.getItem('ai_search_enabled') === 'true')

// Audio / VAD states
const inputMode = ref('text') // 'text' or 'voice'
const isSpeaking = ref(false)
let vadInstance = null
let currentAbortController = null

function toggleSearch() {
    searchEnabled.value = !searchEnabled.value
    localStorage.setItem('ai_search_enabled', searchEnabled.value)
}

function focus() {
    nextTick(() => inputRef.value?.focus())
}

function close() {
    inputText.value = ''
    isSending.value = false
    inputMode.value = 'text'
    stopRecording()
    if (currentAbortController) {
        currentAbortController.abort()
        currentAbortController = null
    }
    emit('stopAudio')
}

// float32 array to 16-bit PCM buffer conversion
const float32ToInt16 = (float32Array) => {
    const buffer = new Int16Array(float32Array.length)
    for (let i = 0; i < float32Array.length; i++) {
        let s = Math.max(-1, Math.min(1, float32Array[i]))
        buffer[i] = s < 0 ? s * 0x8000 : s * 0x7fff
    }
    return buffer.buffer
}

const startRecording = async () => {
    const baseUrl = window.location.port === '5173'
        ? window.location.origin + "/vad/"
        : window.location.origin + "/static/frontend/vad/"
    try {
        vadInstance = await MicVAD.new({
            baseAssetPath: baseUrl,
            onSpeechStart: () => {
                isSpeaking.value = true
            },
            onSpeechEnd: (audio) => {
                isSpeaking.value = false
                if (inputMode.value !== 'voice') return
                const pcm16 = float32ToInt16(audio)
                sendToBackend(pcm16)
            },
            ortConfig: (ort) => {
                ort.env.wasm.wasmPaths = baseUrl
                ort.env.wasm.numThreads = 1
                ort.env.logLevel = "error"
            },
            positiveSpeechThreshold: 0.5,
            negativeSpeechThreshold: 0.35,
            minSpeechFrames: 5,
            redemptionFrames: 8,
        })
        await vadInstance.start()
    } catch (e) {
        console.error("VAD 初始化失败:", e)
    }
}

const stopRecording = () => {
    if (vadInstance) {
        try {
            vadInstance.destroy()
        } catch (e) {
            console.error("VAD destroy error:", e)
        }
        vadInstance = null
    }
    isSpeaking.value = false
}

const toggleInputMode = () => {
    if (inputMode.value === 'text') {
        inputMode.value = 'voice'
        startRecording()
    } else {
        inputMode.value = 'text'
        stopRecording()
    }
}

const sendToBackend = async (arrayBuffer) => {
    isSending.value = true
    emit('typingState', true)
    emit('stopAudio')

    try {
        const response = await api.post('/api/friend/message/asr/', arrayBuffer, {
            headers: {
                'Content-Type': 'application/octet-stream'
            }
        })
        const text = response.data?.text?.trim()
        if (text) {
            inputText.value = text
            await handleSend()
        } else {
            console.warn("ASR returned empty text")
        }
    } catch (e) {
        console.error("ASR Error:", e)
    } finally {
        isSending.value = false
        emit('typingState', false)
    }
}

const handleSend = async () => {
    const text = inputText.value.trim()
    if (!text || isSending.value) return

    if (currentAbortController) {
        currentAbortController.abort()
    }
    emit('stopAudio')

    currentAbortController = new AbortController()
    const signal = currentAbortController.signal

    isSending.value = true
    emit('typingState', true)
    inputText.value = ''

    // 1. Push user message
    emit('pushBackMessage', {
        role: 'user',
        content: text,
        time: new Date().toISOString()
    })

    // 2. Push empty assistant placeholder (triggers typing dots)
    emit('pushBackMessage', {
        role: 'assistant',
        content: '',
        time: null
    })

    // Init the audio player stream (in parent ChatField)
    emit('initAudioStream')

    try {
        await streamApi('/api/friend/chat/', {
            method: 'POST',
            signal: signal,
            body: {
                friend_id: props.friendId,
                message: text,
                search_enabled: searchEnabled.value,
                voice_enabled: props.voiceEnabled
            },
            onmessage(json, isDone) {
                if (isDone) return
                if (json.content) {
                    emit('addToLastMessage', json.content)
                } else if (json.audio) {
                    emit('audioChunk', json.audio)
                } else if (json.meta) {
                    console.log("📥 [SSE onmessage] Received meta:", json.meta)
                    if (json.meta.message_type === 'image') {
                        // 拼接绝对 URL，避免相对路径被 Vite dev server 解析错误
                        const imgUrl = json.meta.output?.startsWith('/')
                            ? CONFIG_API.HTTP_URL + json.meta.output
                            : json.meta.output
                        console.log("📸 [SSE onmessage] Rendering Image Message:", imgUrl)
                        emit('pushBackMessage', {
                            role: 'assistant',
                            content: imgUrl,
                            message_type: 'image',
                            time: json.meta.create_time
                        })
                    } else {
                        console.log("📝 [SSE onmessage] Routing standard text meta to addToLastMessage")
                        emit('addToLastMessage', null, json.meta)
                    }
                } else if (json.type === 'image_pending') {
                    emit('imagePending', json.parent_message_id)
                } else if (json.type === 'emotion') {
                    emit('emotionChange', json.value)
                }
            },
            onerror(err) {
                if (err.name === 'AbortError') {
                    console.log("Stream aborted by user")
                    return
                }
                console.error(err)
                emit('addToLastMessage', '[Error getting response]')
            }
        })
    } catch (err) {
        if (err.name === 'AbortError') {
            console.log("Stream request aborted")
        } else {
            console.error(err)
        }
    } finally {
        isSending.value = false
        emit('typingState', false)
        currentAbortController = null
        nextTick(() => inputRef.value?.focus())
    }
}

const handleStop = () => {
    if (currentAbortController) {
        currentAbortController.abort()
        currentAbortController = null
    }
    emit('stopAudio')
    isSending.value = false
    emit('typingState', false)
}

const handleKeydown = (e) => {
    if (e.isComposing) return
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault()
        handleSend()
    }
}

onBeforeUnmount(() => {
    stopRecording()
    if (currentAbortController) {
        currentAbortController.abort()
    }
})

defineExpose({ focus, close })
</script>

<template>
    <div class="flex items-center gap-3 px-4 py-3 bg-black/50 backdrop-blur-md border-t border-white/10">
        <!-- Text area (Text Mode) -->
        <div v-if="inputMode === 'text'" class="flex-1 relative">
            <textarea
                ref="inputRef"
                autofocus
                v-model="inputText"
                @keydown="handleKeydown"
                :disabled="isSending"
                placeholder="Type a message..."
                rows="1"
                class="w-full resize-none rounded-2xl px-4 py-2.5 text-base leading-relaxed bg-white/10 border border-white/20 text-white placeholder-white/40 focus:outline-none focus:border-white/40 transition-all duration-200 max-h-32 overflow-y-auto backdrop-blur-sm"
                :class="{ 'opacity-50 cursor-not-allowed': isSending }"
                style="field-sizing: content;"
            />
        </div>

        <!-- Audio Speaking Sound Waves (Voice Mode) -->
        <div v-else class="flex-1 relative flex items-center justify-center h-10 bg-white/5 border border-white/10 rounded-2xl px-4 overflow-hidden">
            <div v-if="isSpeaking" class="flex items-center justify-center gap-1 h-6 flex-1">
                <div
                    v-for="i in 32" :key="i"
                    class="w-0.5 bg-blue-400 rounded-full animate-wave"
                    :style="{ animationDelay: `${i * 0.015}s` }"
                ></div>
            </div>
            <div v-else class="text-white/50 text-sm tracking-wide select-none">
                Listening... (Start speaking)
            </div>
        </div>

        <!-- Search Toggle Button -->
        <button
            @click="toggleSearch"
            type="button"
            class="w-10 h-10 rounded-full flex items-center justify-center transition-all duration-200 shrink-0 border"
            :class="searchEnabled ? 'bg-primary border-primary text-primary-content hover:bg-primary/80 shadow-lg shadow-primary/30' : 'bg-white/5 border-white/10 text-white/50 hover:bg-white/10 hover:text-white/80'"
            title="Toggle Web Search">
            <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="currentColor" class="w-5 h-5">
                <path stroke-linecap="round" stroke-linejoin="round" d="M12 21a9.004 9.004 0 0 0 8.716-6.747M12 21a9.004 9.004 0 0 1-8.716-6.747M12 21c2.485 0 4.5-4.03 4.5-9S14.485 3 12 3m0 18c-2.485 0-4.5-4.03-4.5-9S9.515 3 12 3m0 0a8.997 8.997 0 0 1 7.843 4.582M12 3a8.997 8.997 0 0 0-7.843 4.582m15.686 0A11.953 11.953 0 0 1 12 10.5c-2.998 0-5.74-1.1-7.843-2.918m15.686 0A8.959 8.959 0 0 1 21 12c0 .778-.099 1.533-.284 2.253m0 0A17.919 17.919 0 0 1 12 16.5c-3.162 0-6.133-.815-8.716-2.247m0 0A9.015 9.015 0 0 1 3 12c0-.778.099-1.533.284-2.253m0 0A17.919 17.919 0 0 0 12 10.5a17.918 17.918 0 0 0 8.716-2.253" />
            </svg>
        </button>

        <!-- Microphone Toggle Button -->
        <button
            @click="toggleInputMode"
            type="button"
            class="w-10 h-10 rounded-full flex items-center justify-center transition-all duration-200 shrink-0 border"
            :class="inputMode === 'voice' ? 'bg-primary border-primary text-primary-content hover:bg-primary/80 shadow-lg shadow-primary/30' : 'bg-white/5 border-white/10 text-white/50 hover:bg-white/10 hover:text-white/80'"
            title="Toggle Voice Input">
            <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="currentColor" class="w-5 h-5">
                <path stroke-linecap="round" stroke-linejoin="round" d="M12 18.75a6 6 0 0 0 6-6v-1.5m-6 7.5a6 6 0 0 1-6-6v-1.5m6 7.5v3.75m-3.75 0h7.5M12 15.75a3 3 0 0 1-3-3V4.5a3 3 0 1 1 6 0v8.25a3 3 0 0 1-3 3Z" />
            </svg>
        </button>

        <!-- Send / Stop Button -->
        <button
            v-if="!isSending"
            @click="handleSend"
            :disabled="!inputText.trim()"
            class="w-10 h-10 rounded-full flex items-center justify-center bg-primary hover:bg-primary/80 border-0 text-primary-content hover:scale-105 active:scale-95 transition-all duration-200 shrink-0 shadow-lg shadow-primary/40"
            :class="{ 'opacity-40 cursor-not-allowed': !inputText.trim() }"
            title="Send (Enter)">
            <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5" viewBox="0 0 24 24" fill="currentColor">
                <path d="M3.478 2.405a.75.75 0 00-.926.94l2.432 7.905H13.5a.75.75 0 010 1.5H4.984l-2.432 7.905a.75.75 0 00.926.94 60.519 60.519 0 0018.445-8.986.75.75 0 000-1.218A60.517 60.517 0 003.478 2.405z" />
            </svg>
        </button>
        <button
            v-else
            @click="handleStop"
            class="w-10 h-10 rounded-full flex items-center justify-center bg-error hover:bg-error/80 border-0 text-error-content hover:scale-105 active:scale-95 transition-all duration-200 shrink-0 shadow-lg shadow-error/40"
            title="Stop generating">
            <svg xmlns="http://www.w3.org/2000/svg" fill="currentColor" class="w-4 h-4" viewBox="0 0 16 16">
                <rect width="10" height="10" x="3" y="3" rx="1.5" />
            </svg>
        </button>
    </div>
</template>

<style scoped>
.animate-wave {
    height: 4px;
    animation: wave-animation 0.6s ease-in-out infinite alternate;
}

@keyframes wave-animation {
    0% {
        height: 4px;
        opacity: 0.3;
    }
    100% {
        height: 20px;
        opacity: 1;
    }
}
</style>
