<script setup>
import { ref, nextTick, onMounted, onBeforeUnmount } from 'vue'
import streamApi from '@/js/http/streamApi.js'
import api from '@/js/http/api.js'
import { useGeminiKeyStore, isGeminiKeyError } from '@/stores/geminiKey.js'
import { useToastStore } from '@/stores/toast'

const geminiKey = useGeminiKeyStore()
const toast = useToastStore()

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
    'imagePending',
    'systemNotice'
])

const inputText = ref('')
const inputRef = ref(null)

// Audio / Recording states
const inputMode = ref('text') // 'text' or 'voice'

// ＋ 菜单：为下一条消息要一张照片 / 联网搜索。单次有效，发送后自动关闭（大多数时候都是纯聊天）
const showToolMenu = ref(false)
const photoOn = ref(false)
const searchOn = ref(false)

// 联网结果的系统提示：搜索词 + 来源网站；开了联网但模型判断不需要搜索时也说明
function describeSearch({ queries = [], sources = [] }) {
    if (!queries.length && !sources.length) return '🌐 Web search was on, but this reply didn\'t need a search.'
    let text = '🌐 Searched the web'
    if (queries.length) text += ` for ${queries.map(q => `"${q}"`).join(', ')}`
    if (sources.length) text += ` · Sources: ${sources.join(', ')}`
    return text
}

function choosePhoto() {
    if (geminiKey.photoUnavailable) return
    photoOn.value = true
    showToolMenu.value = false
}

function chooseSearch() {
    searchOn.value = true
    showToolMenu.value = false
}
const isSpeaking = ref(false)
let currentAbortController = null
// MediaRecorder 录音状态
let mediaRecorder = null

function focus() {
    nextTick(() => inputRef.value?.focus())
}

const handleStop = () => {
    if (currentAbortController) {
        currentAbortController.abort()
        currentAbortController = null
    }
    emit('stopAudio')
}

function close() {
    inputText.value = ''
    inputMode.value = 'text'
    stopRecordingManual()
    handleStop()
}

const startRecordingManual = async () => {
    if (isSpeaking.value) return
    handleStop()

    try {
        let audioChunks = []
        let recordedMimeType = 'audio/webm'
        const stream = await navigator.mediaDevices.getUserMedia({
            audio: {
                echoCancellation: true,
                noiseSuppression: true,
                autoGainControl: true
            }
        })

        if (!MediaRecorder.isTypeSupported(recordedMimeType)) {
            recordedMimeType = 'audio/mp4' // 苹果设备使用 mp4 (AAC) 格式
        }

         // 初始化 MediaRecorder
        mediaRecorder = new MediaRecorder(stream, { mimeType: recordedMimeType })
        
        // 录音数据产生时的回调，将其塞入缓存
        mediaRecorder.ondataavailable = (e) => {
            if (e.data && e.data.size > 0) {
                audioChunks.push(e.data)
            }
        }

        // 录音结束回调（处理数据）
        mediaRecorder.onstop = async () => {
            // 1. 停止推流
            stream.getTracks().forEach(track => track.stop());

            // 2. 组合音频数据
            if (audioChunks.length === 0) return

            const blob = new Blob(audioChunks, { type: recordedMimeType });
            if (blob.size > 2000) {
                sendToBackend(blob)
            } else {
                console.warn("⚠️ Audio clip too short, ignored.")
            }

            // 3. 清理状态
            audioChunks = []
            mediaRecorder = null
        }

        mediaRecorder.start()
        isSpeaking.value = true
        console.log("🎙️ Recording started with mime type:", recordedMimeType)
    } catch (e) {
        console.error("🎤 Failed to start recording:", e)
        toast.show('Voice input needs microphone access. Please allow it in your browser and try again.', 'error', 4000)
    }
}

const stopRecordingManual = async () => {
    if (!isSpeaking.value || !mediaRecorder) return
    isSpeaking.value = false
    console.log("🎙️ Recording stopped, processing...")

    mediaRecorder.stop()
}

const toggleInputMode = () => {
    if (inputMode.value === 'text') {
        inputMode.value = 'voice'
    } else {
        inputMode.value = 'text'
        stopRecordingManual()
    }
}

const sendToBackend = async (blob) => {
    emit('stopAudio')

    try {
        const response = await api.post(`/api/friend/message/asr/?friend_id=${props.friendId}`, blob, {
            headers: {
                'Content-Type': blob.type
            }
        })
        const text = response.data?.text?.trim()
        if (text) {
            inputText.value = text
            await handleSend()
        } else {
            console.warn("ASR returned empty text")
            toast.show("Didn't catch that. Please try speaking again.", 'error')
        }
    } catch (e) {
        console.error("ASR Error:", e)
        toast.show(e.response?.data?.msg || 'Speech recognition failed. Please try again.', 'error', 4000)
    }
}

const handleSend = async () => {
    // 要照片时可以不写文字，角色会根据聊天内容自己选场景
    const text = inputText.value.trim() || (photoOn.value ? '📷' : '')
    if (!text) return

    const photo = photoOn.value
    const search = searchOn.value
    photoOn.value = false
    searchOn.value = false

    handleStop()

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
        time: new Date().toISOString()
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
                voice_enabled: props.voiceEnabled,
                photo,
                search
            },
            onmessage(json, isDone) {
                if (isDone) return
                if (json.error) {
                    // 回复失败（如 Gemini Key 失效）：以系统提示显示原因，而不是写进角色的气泡
                    emit('systemNotice', `⚠️ ${json.error}`)
                    if (isGeminiKeyError(json.code)) geminiKey.reportProblem(json.code, json.error)
                } else if (json.warning) {
                    // 文字已回复，但联网或语音没成功：在对话里提示原因；Key 的问题同时显示在顶部提示条
                    emit('systemNotice', `⚠️ ${json.warning}`)
                    if (isGeminiKeyError(json.code)) geminiKey.reportProblem(json.code, json.warning)
                } else if (json.search) {
                    // 点了联网：告诉用户这条回复是否真的搜索了，搜了什么
                    emit('systemNotice', describeSearch(json.search))
                } else if (json.content) {
                    emit('addToLastMessage', json.content)
                } else if (json.audio) {
                    emit('audioChunk', json.audio)
                } else if (json.meta) {
                    console.log("📝 [SSE onmessage] Received text meta:", json.meta)
                    emit('addToLastMessage', null, json.meta)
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
                emit('systemNotice', isGeminiKeyError(err.code) ? `⚠️ ${err.message}` : "⚠️ Couldn't get a reply. Please try again.")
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
    if (e.code === 'Space') {
        e.preventDefault() // Always prevent default page scroll down
        if (!e.repeat) {
            startRecordingManual()
        }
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
    handleStop()
})

defineExpose({ focus, close })
</script>

<template>
    <div class="relative px-4 py-3 bg-black/50 backdrop-blur-md border-t border-white/10">
        <!-- Selected one-shot tools for the next message -->
        <div v-if="photoOn || searchOn" class="flex gap-2 mb-2">
            <span v-if="photoOn" class="badge badge-primary gap-1 py-3">
                📷 Photo
                <button type="button" class="opacity-70 hover:opacity-100" aria-label="Remove photo"
                    @click="photoOn = false">✕</button>
            </span>
            <span v-if="searchOn" class="badge badge-secondary gap-1 py-3">
                🌐 Web search
                <button type="button" class="opacity-70 hover:opacity-100" aria-label="Remove web search"
                    @click="searchOn = false">✕</button>
            </span>
        </div>

        <div class="flex items-center gap-3">
        <!-- ＋ Tools menu -->
        <div class="relative shrink-0">
            <button type="button" @click="showToolMenu = !showToolMenu"
                class="w-10 h-10 rounded-full flex items-center justify-center transition-all duration-200 border bg-white/5 border-white/10 text-white/70 hover:bg-white/10 hover:text-white"
                title="Photo or web search for the next message">
                <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="2"
                    stroke="currentColor" class="w-5 h-5">
                    <path stroke-linecap="round" stroke-linejoin="round" d="M12 4.5v15m7.5-7.5h-15" />
                </svg>
            </button>
            <div v-if="showToolMenu" class="fixed inset-0 z-10" @click="showToolMenu = false"></div>
            <ul v-if="showToolMenu"
                class="menu absolute bottom-12 left-0 z-20 w-56 rounded-box bg-base-100 text-base-content shadow-xl">
                <li :class="{ 'menu-disabled': geminiKey.photoUnavailable }">
                    <button type="button" @click="choosePhoto"
                        :title="geminiKey.photoUnavailable ? 'Photos need a Gemini API key with billing enabled' : ''">
                        📷 Photo
                        <span class="text-xs opacity-60">{{ geminiKey.photoUnavailable ? 'needs paid key' : 'this message' }}</span>
                    </button>
                </li>
                <li>
                    <button type="button" @click="chooseSearch">
                        🌐 Web search
                        <span class="text-xs opacity-60">this message</span>
                    </button>
                </li>
            </ul>
        </div>

        <!-- Text area (Text Mode) -->
        <div v-if="inputMode === 'text'" class="flex-1 relative">
            <textarea ref="inputRef" autofocus v-model="inputText" @keydown="handleKeydown"
                :placeholder="photoOn ? 'Describe the photo (optional)...' : searchOn ? 'What should I look up?' : 'Type a message...'" rows="1"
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
            :disabled="(!inputText.trim() && !photoOn) || inputMode === 'voice'"
            class="w-10 h-10 rounded-full flex items-center justify-center bg-primary hover:bg-primary/80 border-0 text-primary-content hover:scale-105 active:scale-95 transition-all duration-200 shrink-0 shadow-lg shadow-primary/40 disabled:opacity-40 disabled:cursor-not-allowed"
            title="Send (Enter)">
            <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5" viewBox="0 0 24 24" fill="currentColor">
                <path
                    d="M3.478 2.405a.75.75 0 00-.926.94l2.432 7.905H13.5a.75.75 0 010 1.5H4.984l-2.432 7.905a.75.75 0 00.926.94 60.519 60.519 0 0018.445-8.986.75.75 0 000-1.218A60.517 60.517 0 003.478 2.405z" />
            </svg>
        </button>
        </div>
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
