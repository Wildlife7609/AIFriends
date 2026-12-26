<script setup>
import { Camera, Mic, SendHorizontal, X } from '@lucide/vue'
import { ref, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { transcribeAudio } from '@/modules/friend.js'
import { useGeminiKeyStore } from '@/stores/geminiKey.js'
import { useToastStore } from '@/stores/toast'

const geminiKey = useGeminiKeyStore()
const toast = useToastStore()

const props = defineProps({
    friendId: {
        type: [Number, String],
        required: true
    }
})

// 只管输入本身：send 提交一条消息，interrupt 通知父组件打断当前回复与语音播放
const emit = defineEmits(['send', 'interrupt'])

const inputText = ref('')
const inputRef = ref(null)
const voiceBtnRef = ref(null)

// Audio / Recording states
const inputMode = ref('text') // 'text' or 'voice'

// 📷：为下一条消息要一张照片。单次有效，发送后自动取消（大多数时候都是纯聊天）
const photoOn = ref(false)

function togglePhoto() {
    if (geminiKey.photoUnavailable) {
        toast.show("Photos need a Gemini API key with billing enabled — Google's free tier doesn't include image generation.", 'warning', 4000)
        return
    }
    photoOn.value = !photoOn.value
}
const isSpeaking = ref(false)
// MediaRecorder 录音状态（按单次录音实例保存 discard，避免异步 onstop 与下一次开录互相覆盖）
let activeRecording = null
let recordingSessionId = 0
let isStartingRecording = false
let isUnmounted = false

function focus() {
    if (inputMode.value === 'text') {
        nextTick(() => inputRef.value?.focus())
    }
}

function close() {
    inputText.value = ''
    inputMode.value = 'text'
    photoOn.value = false
    stopRecordingManual({ discard: true })
    emit('interrupt')
}

const startRecordingManual = async () => {
    if (isSpeaking.value || isStartingRecording) return
    isStartingRecording = true
    const sessionId = ++recordingSessionId
    emit('interrupt')

    let stream = null
    let recording = null
    try {
        let audioChunks = []
        let recordedMimeType = 'audio/webm'
        stream = await navigator.mediaDevices.getUserMedia({
            audio: {
                echoCancellation: true,
                noiseSuppression: true,
                autoGainControl: true
            }
        })

        // 如果在等待麦克风权限/硬件就绪期间已经松手、切换模式或卸载，立刻释放音轨，避免泄漏或滞后开录
        if (sessionId !== recordingSessionId || inputMode.value !== 'voice' || isUnmounted) {
            stream.getTracks().forEach(track => track.stop())
            return
        }

        if (!MediaRecorder.isTypeSupported(recordedMimeType)) {
            recordedMimeType = 'audio/mp4' // 苹果设备使用 mp4 (AAC) 格式
        }

        // 初始化 MediaRecorder
        const recorder = new MediaRecorder(stream, { mimeType: recordedMimeType })
        recording = { recorder, discard: false }
        activeRecording = recording

        // 录音数据产生时的回调，将其塞入缓存
        recorder.ondataavailable = (e) => {
            if (e.data && e.data.size > 0) {
                audioChunks.push(e.data)
            }
        }

        // 录音结束回调（处理数据）
        recorder.onstop = async () => {
            // 1. 停止推流
            stream.getTracks().forEach(track => track.stop())

            const shouldDiscard = recording.discard || isUnmounted
            if (activeRecording === recording) {
                activeRecording = null
            }

            // 2. 组合音频数据
            if (shouldDiscard || audioChunks.length === 0) {
                audioChunks = []
                return
            }

            const blob = new Blob(audioChunks, { type: recordedMimeType })
            audioChunks = []
            if (blob.size > 2000) {
                sendToBackend(blob)
            } else {
                console.warn("⚠️ Audio clip too short, ignored.")
            }
        }

        recorder.start()
        isSpeaking.value = true
        console.log("🎙️ Recording started with mime type:", recordedMimeType)
    } catch (e) {
        stream?.getTracks().forEach(track => track.stop())
        if (recording && activeRecording === recording) {
            activeRecording = null
        }
        console.error("🎤 Failed to start recording:", e)
        if (!isUnmounted) {
            toast.show('Voice input needs microphone access. Please allow it in your browser and try again.', 'error', 4000)
        }
    } finally {
        if (sessionId === recordingSessionId) {
            isStartingRecording = false
        }
    }
}

const stopRecordingManual = ({ discard = false } = {}) => {
    // 递增 sessionId 取消仍在等待 getUserMedia 的启动请求
    recordingSessionId++
    isStartingRecording = false

    const recording = activeRecording
    if (!isSpeaking.value && !recording) return
    isSpeaking.value = false
    console.log("🎙️ Recording stopped, processing...")

    if (recording && recording.recorder.state !== 'inactive') {
        recording.discard = discard
        recording.recorder.stop()
    }
}

const toggleInputMode = () => {
    if (inputMode.value === 'text') {
        inputMode.value = 'voice'
        nextTick(() => voiceBtnRef.value?.focus())
    } else {
        inputMode.value = 'text'
        stopRecordingManual({ discard: true })
        nextTick(() => inputRef.value?.focus())
    }
}

const sendToBackend = async (blob) => {
    emit('interrupt')

    let text
    try {
        text = await transcribeAudio(props.friendId, blob)
    } catch (e) {
        console.error("ASR Error:", e)
        if (!e.handledByBanner) {
            toast.show(e.message, 'error', 4000)
        }
        return
    }

    if (text) {
        inputText.value = text
        handleSend()
    } else {
        console.warn("ASR returned empty text")
        toast.show("Didn't catch that. Please try speaking again.", 'warning')
    }
}

const handleSend = () => {
    // 要照片时可以不写文字，角色会根据聊天内容自己选场景
    const text = inputText.value.trim() || (photoOn.value ? '📷' : '')
    if (!text) return

    const photo = photoOn.value
    photoOn.value = false
    inputText.value = ''

    emit('send', { text, photo })
}

const handleKeydown = (e) => {
    if (e.isComposing) return
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault()
        handleSend()
    }
}

const INTERACTIVE_SELECTOR = 'input, textarea, select, button, a[href], summary, [contenteditable=""], [contenteditable="true"], [role="button"], [role="textbox"]'

function shouldIgnoreGlobalSpace(target) {
    if (!(target instanceof Element)) return false
    if (voiceBtnRef.value && (target === voiceBtnRef.value || voiceBtnRef.value.contains(target))) {
        return false
    }
    return Boolean(target.closest(INTERACTIVE_SELECTOR))
}

// Global Spacebar shortcut handlers for Push-to-Talk
const handleGlobalKeydown = (e) => {
    if (inputMode.value !== 'voice') return
    if (e.code !== 'Space') return
    if (e.ctrlKey || e.metaKey || e.altKey || e.isComposing) return
    if (shouldIgnoreGlobalSpace(e.target)) return
    e.preventDefault() // Always prevent default page scroll down
    if (!e.repeat) {
        startRecordingManual()
    }
}

const handleGlobalKeyup = (e) => {
    if (inputMode.value !== 'voice') return
    if (e.code !== 'Space') return
    if (!isSpeaking.value && !isStartingRecording && shouldIgnoreGlobalSpace(e.target)) return
    e.preventDefault()
    stopRecordingManual()
}

const handleWindowBlur = () => {
    if (isSpeaking.value || isStartingRecording) {
        stopRecordingManual()
    }
}

onMounted(() => {
    window.addEventListener('keydown', handleGlobalKeydown)
    window.addEventListener('keyup', handleGlobalKeyup)
    window.addEventListener('blur', handleWindowBlur)
})

onBeforeUnmount(() => {
    isUnmounted = true
    window.removeEventListener('keydown', handleGlobalKeydown)
    window.removeEventListener('keyup', handleGlobalKeyup)
    window.removeEventListener('blur', handleWindowBlur)
    stopRecordingManual({ discard: true })
    emit('interrupt')
})

defineExpose({ focus, close })
</script>

<template>
    <div class="relative px-4 py-3 bg-black/50 backdrop-blur-md border-t border-white/10">
        <!-- The character will reply to the next message with a photo -->
        <!-- The hint sits here, not in the placeholder: on a phone the text box only fits ~11 characters per line -->
        <div v-if="photoOn" class="flex items-center gap-2 mb-2">
            <span class="badge badge-primary gap-1 py-3 shrink-0">
                <Camera class="w-4 h-4" />
                Ask for a photo
                <button type="button" class="opacity-70 hover:opacity-100" aria-label="Don't ask for a photo"
                    @click="photoOn = false">
                    <X class="w-4 h-4" />
                </button>
            </span>
            <span class="text-xs text-white/50 leading-snug">Optional: describe the scene, outfit or style</span>
        </div>

        <div class="flex items-center gap-3">
            <!-- 按钮提示统一用 daisyUI tooltip，朝窗口内侧显示（窗口边缘会裁掉超出的部分） -->
            <!-- 📷 Ask the character for a photo with the next message -->
            <div class="tooltip tooltip-right shrink-0" :data-tip="geminiKey.photoUnavailable ? 'Photos need a paid Gemini API key'
                : photoOn ? 'The reply will come with a photo' : 'Ask for a photo'">
                <button type="button" @click="togglePhoto"
                    class="w-10 h-10 rounded-full flex items-center justify-center transition-all duration-200 shrink-0 border"
                    :class="photoOn ? 'bg-primary border-primary text-primary-content'
                        : geminiKey.photoUnavailable ? 'bg-white/5 border-white/10 text-white/25'
                            : 'bg-white/5 border-white/10 text-white/50 hover:bg-white/10 hover:text-white/80'"
                    aria-label="Ask for a photo">
                    <Camera class="w-6 h-6" />
                </button>
            </div>

            <!-- Text area (Text Mode) -->
            <div v-if="inputMode === 'text'" class="flex-1 relative">
                <textarea ref="inputRef" autofocus v-model="inputText" @keydown="handleKeydown"
                    :placeholder="photoOn ? 'Describe it…' : 'Type a message...'" rows="1"
                    class="w-full resize-none rounded-field px-4 py-2.5 text-base leading-relaxed bg-white/10 border border-white/20 text-white placeholder-white/40 focus:outline-none focus:border-white/40 transition-all duration-200 max-h-32 overflow-y-auto backdrop-blur-sm"
                    style="field-sizing: content;" />
            </div>

            <!-- Audio Speaking Sound Waves (Voice Mode) -->
            <button v-else ref="voiceBtnRef" type="button" @mousedown="startRecordingManual"
                @mouseup="stopRecordingManual()" @mouseleave="stopRecordingManual()"
                @touchstart.prevent="startRecordingManual" @touchend.prevent="stopRecordingManual()"
                @touchcancel.prevent="stopRecordingManual()"
                class="flex-1 relative flex items-center justify-center h-[54px] rounded-field px-4 overflow-hidden transition-all duration-200 select-none cursor-pointer border"
                :class="isSpeaking ? 'bg-error/20 border-error/30 text-error' : 'bg-white/5 border-white/10 text-white/50 hover:bg-white/10 hover:text-white/80'">
                <div v-if="isSpeaking" class="flex items-center justify-center gap-1 h-6 flex-1">
                    <span class="w-2 h-2 bg-error rounded-full animate-ping mr-2 shrink-0"></span>
                    <div v-for="i in 24" :key="i" class="w-0.5 bg-error rounded-full animate-wave"
                        :style="{ animationDelay: `${i * 0.02}s` }"></div>
                    <span class="text-xs text-error/80 font-medium ml-2 select-none">Release to send</span>
                </div>
                <div v-else class="text-sm tracking-wide select-none flex items-center gap-2 font-medium">
                    <Mic class="w-4 h-4" />
                    <span>Hold to talk (or hold Space)</span>
                </div>
            </button>

            <!-- Microphone Toggle Button -->
            <div class="tooltip tooltip-left shrink-0"
                :data-tip="inputMode === 'voice' ? 'Switch to typing' : 'Switch to voice input'">
                <button @click="toggleInputMode" type="button"
                    class="w-10 h-10 rounded-full flex items-center justify-center transition-all duration-200 shrink-0 border"
                    :class="inputMode === 'voice' ? 'bg-primary border-primary text-primary-content hover:bg-primary/80' : 'bg-white/5 border-white/10 text-white/50 hover:bg-white/10 hover:text-white/80'"
                    aria-label="Voice input">
                    <Mic class="w-6 h-6" />
                </button>
            </div>

            <!-- Send Button -->
            <div class="tooltip tooltip-left shrink-0" data-tip="Send (Enter)">
                <button @click="handleSend" :disabled="(!inputText.trim() && !photoOn) || inputMode === 'voice'"
                    class="w-10 h-10 rounded-full flex items-center justify-center bg-primary hover:bg-primary/80 border-0 text-primary-content transition-colors duration-200 shrink-0 disabled:opacity-40 disabled:cursor-not-allowed"
                    aria-label="Send">
                    <SendHorizontal class="h-6 w-6" />
                </button>
            </div>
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
