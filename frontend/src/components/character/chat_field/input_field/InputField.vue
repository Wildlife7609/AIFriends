<script setup>
import { ref, nextTick, onMounted, onBeforeUnmount } from 'vue'
import streamApi from '@/js/http/streamApi.js'
import api from '@/js/http/api.js'
import CONFIG_API from '@/js/config/config.js'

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
    'stopAudio',
    'audioChunk',
    'initAudioStream',
    'imagePending'
])

const inputText = ref('')
const inputRef = ref(null)

// Audio / Recording states
const inputMode = ref('text') // 'text' or 'voice'
const isSpeaking = ref(false)
let currentAbortController = null

// Web Audio API states for manual PCM recording
let audioContext = null
let mediaStream = null
let scriptProcessor = null
let audioChunks = []

function focus() {
    nextTick(() => inputRef.value?.focus())
}

function close() {
    inputText.value = ''
    inputMode.value = 'text'
    stopRecordingManual()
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

const startRecordingManual = async () => {
    if (isSpeaking.value) return
    
    // Interrupt AI voice
    emit('stopAudio')
    if (currentAbortController) {
        handleStop()
    }

    try {
        audioChunks = []
        mediaStream = await navigator.mediaDevices.getUserMedia({
            audio: {
                echoCancellation: true,
                noiseSuppression: true,
                autoGainControl: true
            }
        })

        audioContext = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 16000 })
        const source = audioContext.createMediaStreamSource(mediaStream)

        // 16000Hz, mono channel, buffer size 4096
        scriptProcessor = audioContext.createScriptProcessor(4096, 1, 1)

        scriptProcessor.onaudioprocess = (e) => {
            const inputData = e.inputBuffer.getChannelData(0)
            audioChunks.push(new Float32Array(inputData))
        }

        source.connect(scriptProcessor)
        scriptProcessor.connect(audioContext.destination)

        isSpeaking.value = true
        console.log("🎙️ Recording started...")
    } catch (e) {
        console.error("🎤 Failed to start recording:", e)
    }
}

const stopRecordingManual = async () => {
    if (!isSpeaking.value) return
    isSpeaking.value = false
    console.log("🎙️ Recording stopped, processing...")

    // Disconnect and stop audio recording nodes
    if (scriptProcessor) {
        scriptProcessor.disconnect()
        scriptProcessor = null
    }
    if (audioContext) {
        audioContext.close()
        audioContext = null
    }
    if (mediaStream) {
        mediaStream.getTracks().forEach(track => track.stop())
        mediaStream = null
    }

    if (audioChunks.length === 0) return

    // Merge Float32 chunks
    let totalLength = 0
    audioChunks.forEach(chunk => totalLength += chunk.length)

    const mergedArray = new Float32Array(totalLength)
    let offset = 0
    audioChunks.forEach(chunk => {
        mergedArray.set(chunk, offset)
        offset += chunk.length
    })

    // Convert Float32 to Int16 PCM
    const pcm16 = float32ToInt16(mergedArray)

    // Ensure we send enough data (e.g. at least ~0.2 seconds of audio)
    if (pcm16.byteLength > 6400) {
        sendToBackend(pcm16)
    } else {
        console.warn("⚠️ Audio clip too short, ignored.")
    }
}

const toggleInputMode = () => {
    if (inputMode.value === 'text') {
        inputMode.value = 'voice'
    } else {
        inputMode.value = 'text'
        stopRecordingManual()
    }
}

const sendToBackend = async (arrayBuffer) => {
    emit('stopAudio')

    try {
        const response = await api.post(`/api/friend/message/asr/?friend_id=${props.friendId}`, arrayBuffer, {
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
    }
}

const handleSend = async () => {
    const text = inputText.value.trim()
    if (!text) return

    if (currentAbortController) {
        currentAbortController.abort()
    }
    emit('stopAudio')

    currentAbortController = new AbortController()
    const signal = currentAbortController.signal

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
        currentAbortController = null
        if (inputMode.value === 'text') {
            nextTick(() => inputRef.value?.focus())
        }
    }
}

const handleStop = () => {
    if (currentAbortController) {
        currentAbortController.abort()
        currentAbortController = null
    }
    emit('stopAudio')
}

const handleKeydown = (e) => {
    if (e.isComposing) return
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault()
        handleSend()
    }
}

// Global Spacebar shortcut handlers for Push-to-Talk
const handleGlobalKeydown = (e) => {
    if (inputMode.value !== 'voice') return
    if (e.code === 'Space' && !e.repeat) {
        e.preventDefault()
        startRecordingManual()
    }
}

const handleGlobalKeyup = (e) => {
    if (inputMode.value !== 'voice') return
    if (e.code === 'Space') {
        e.preventDefault()
        stopRecordingManual()
    }
}

onMounted(() => {
    window.addEventListener('keydown', handleGlobalKeydown)
    window.addEventListener('keyup', handleGlobalKeyup)
})

onBeforeUnmount(() => {
    window.removeEventListener('keydown', handleGlobalKeydown)
    window.removeEventListener('keyup', handleGlobalKeyup)
    stopRecordingManual()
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
            <textarea ref="inputRef" autofocus v-model="inputText" @keydown="handleKeydown"
                placeholder="Type a message..." rows="1"
                class="w-full resize-none rounded-2xl px-4 py-2.5 text-base leading-relaxed bg-white/10 border border-white/20 text-white placeholder-white/40 focus:outline-none focus:border-white/40 transition-all duration-200 max-h-32 overflow-y-auto backdrop-blur-sm"
                style="field-sizing: content;" />
        </div>

        <!-- Audio Speaking Sound Waves (Voice Mode) -->
        <button v-else
            @mousedown="startRecordingManual"
            @mouseup="stopRecordingManual"
            @mouseleave="stopRecordingManual"
            @touchstart.prevent="startRecordingManual"
            @touchend.prevent="stopRecordingManual"
            class="flex-1 relative flex items-center justify-center h-[54px] rounded-2xl px-4 overflow-hidden transition-all duration-200 select-none cursor-pointer border"
            :class="isSpeaking ? 'bg-red-500/20 border-red-500/30 text-red-400' : 'bg-white/5 border-white/10 text-white/50 hover:bg-white/10 hover:text-white/80'">
            <div v-if="isSpeaking" class="flex items-center justify-center gap-1 h-6 flex-1">
                <span class="w-2 h-2 bg-red-500 rounded-full animate-ping mr-2 shrink-0"></span>
                <div v-for="i in 24" :key="i" class="w-0.5 bg-red-400 rounded-full animate-wave"
                    :style="{ animationDelay: `${i * 0.02}s` }"></div>
                <span class="text-xs text-red-400/80 font-medium ml-2 select-none">松开发送</span>
            </div>
            <div v-else class="text-sm tracking-wide select-none flex items-center gap-2 font-medium">
                <span>🎤 按住说话 (或按住空格键)</span>
            </div>
        </button>



        <!-- Microphone Toggle Button -->
        <button @click="toggleInputMode" type="button"
            class="w-10 h-10 rounded-full flex items-center justify-center transition-all duration-200 shrink-0 border"
            :class="inputMode === 'voice' ? 'bg-primary border-primary text-primary-content hover:bg-primary/80 shadow-lg shadow-primary/30' : 'bg-white/5 border-white/10 text-white/50 hover:bg-white/10 hover:text-white/80'"
            title="Toggle Voice Input">
            <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.5"
                stroke="currentColor" class="w-5 h-5">
                <path stroke-linecap="round" stroke-linejoin="round"
                    d="M12 18.75a6 6 0 0 0 6-6v-1.5m-6 7.5a6 6 0 0 1-6-6v-1.5m6 7.5v3.75m-3.75 0h7.5M12 15.75a3 3 0 0 1-3-3V4.5a3 3 0 1 1 6 0v8.25a3 3 0 0 1-3 3Z" />
            </svg>
        </button>

        <!-- Send Button -->
        <button @click="handleSend"
            :disabled="!inputText.trim() || inputMode === 'voice'"
            class="w-10 h-10 rounded-full flex items-center justify-center bg-primary hover:bg-primary/80 border-0 text-primary-content hover:scale-105 active:scale-95 transition-all duration-200 shrink-0 shadow-lg shadow-primary/40"
            :class="{ 'opacity-40 cursor-not-allowed': !inputText.trim() || inputMode === 'voice' }"
            title="Send (Enter)">
            <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5" viewBox="0 0 24 24" fill="currentColor">
                <path
                    d="M3.478 2.405a.75.75 0 00-.926.94l2.432 7.905H13.5a.75.75 0 010 1.5H4.984l-2.432 7.905a.75.75 0 00.926.94 60.519 60.519 0 0018.445-8.986.75.75 0 000-1.218A60.517 60.517 0 003.478 2.405z" />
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
