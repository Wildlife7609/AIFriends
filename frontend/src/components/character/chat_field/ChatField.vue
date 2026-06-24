<script setup>
import { computed, nextTick, ref, useTemplateRef, onUnmounted } from 'vue'
import InputField from '@/components/character/chat_field/input_field/InputField.vue'
import ChatHistory from '@/components/character/chat_field/chat_history/ChatHistory.vue'
import CharacterPhotoField from '@/components/character/chat_field/character_photo_field/CharacterPhotoField.vue'


const props = defineProps(['friend'])

const inputRef = useTemplateRef('input-ref')
const chatHistoryRef = useTemplateRef('chat-history-ref')

const isOpen = ref(false)
const isFullscreen = ref(false)
const history = ref([])
const currentEmotion = ref('default')
const isTyping = ref(false)


const emotionClass = computed(() => {
    return {
        'emotion-default': currentEmotion.value === 'default',
        'emotion-happy': currentEmotion.value === 'happy',
        'emotion-shy': currentEmotion.value === 'shy',
        'emotion-sad': currentEmotion.value === 'sad',
        'emotion-angry': currentEmotion.value === 'angry',
        'emotion-surprised': currentEmotion.value === 'surprised',
        'emotion-love': currentEmotion.value === 'love',
    }
})

const panelEmotionClass = computed(() => {
    return {
        'panel-default': currentEmotion.value === 'default',
        'panel-happy': currentEmotion.value === 'happy',
        'panel-shy': currentEmotion.value === 'shy',
        'panel-sad': currentEmotion.value === 'sad',
        'panel-angry': currentEmotion.value === 'angry',
        'panel-surprised': currentEmotion.value === 'surprised',
        'panel-love': currentEmotion.value === 'love',
    }
})

let emotionTimer = null
const particles = ref([])
let pId = 0

const emotionLabel = computed(() => {
    const labels = {
        'default': 'Normal',
        'happy': '😊 Cheerful',
        'shy': '😳 Shy',
        'sad': '😢 Sad',
        'angry': '😡 Angry',
        'surprised': '😲 Surprised',
        'love': '🥰 In Love'
    }
    return labels[currentEmotion.value] || 'Normal'
})

const badgeClass = computed(() => {
    const classes = {
        'happy': 'bg-amber-500/25 text-amber-300 border border-amber-500/40 ring-1 ring-amber-500/20',
        'shy': 'bg-pink-500/25 text-pink-300 border border-pink-500/40 ring-1 ring-pink-500/20',
        'sad': 'bg-slate-700/40 text-slate-300 border border-slate-600/30 ring-1 ring-slate-600/10',
        'angry': 'bg-red-500/25 text-red-300 border border-red-500/40 ring-1 ring-red-500/20',
        'surprised': 'bg-purple-500/25 text-purple-300 border border-purple-500/40 ring-1 ring-purple-500/20',
        'love': 'bg-rose-500/30 text-rose-300 border border-rose-500/40 ring-1 ring-rose-500/25'
    }
    return classes[currentEmotion.value] || ''
})

function spawnParticles(emotion) {
    const emojisMap = {
        'happy': ['✨', '🌟', '😆', '🎉', '😸'],
        'shy': ['😳', '🌸', '💓', '💭', '🎀'],
        'sad': ['😢', '💧', '🌧️', '💔', '🐾'],
        'angry': ['😡', '💢', '🔥', '💥', '⚡'],
        'surprised': ['😲', '⚡', '❗', '💥', '🌀'],
        'love': ['🥰', '❤️', '💖', '💘', '💝']
    }
    const emojis = emojisMap[emotion]
    if (!emojis) return

    // Clear old particles first
    particles.value = []

    // Spawn 12 particles
    for (let i = 0; i < 12; i++) {
        const id = pId++
        const emoji = emojis[Math.floor(Math.random() * emojis.length)]
        const startX = 15 + Math.random() * 70 // between 15% and 85% width
        const tx = (Math.random() - 0.5) * 160 // drift -80px to 80px
        const ty = -(150 + Math.random() * 250) // float up -150px to -400px
        const rot = (Math.random() - 0.5) * 180 // rotate
        const size = 18 + Math.floor(Math.random() * 18) // 18px to 36px
        const duration = 1.5 + Math.random() * 1.5
        const delay = Math.random() * 0.4

        particles.value.push({
            id,
            emoji,
            style: {
                left: `${startX}%`,
                bottom: '80px',
                fontSize: `${size}px`,
                animationDuration: `${duration}s`,
                animationDelay: `${delay}s`,
                '--tx': `${tx}px`,
                '--ty': `${ty}px`,
                '--rot': `${rot}deg`
            }
        })
    }

    setTimeout(() => {
        particles.value = particles.value.filter(p => p.id >= pId - 12)
    }, 3500)
}

function handleEmotionChange(emotion) {
    if (emotion !== currentEmotion.value) {
        currentEmotion.value = emotion
        spawnParticles(emotion)
    }
    
    // Clear any existing reversion timer
    if (emotionTimer) {
        clearTimeout(emotionTimer)
        emotionTimer = null
    }
    
    // Set a timer to automatically revert to default after 15 seconds (15,000ms)
    if (emotion !== 'default') {
        emotionTimer = setTimeout(() => {
            currentEmotion.value = 'default'
        }, 15000)
    }
}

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
    currentEmotion.value = 'default'
    isTyping.value = false
    if (emotionTimer) {
        clearTimeout(emotionTimer)
        emotionTimer = null
    }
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
    history.value.push(msg)
    chatHistoryRef.value?.scrollToBottom()
}

function handleAddToLastMessage(delta, meta) {
    const last = history.value[history.value.length - 1]
    if (!last || last.role !== 'assistant') return
    if (meta) {
        last.content = meta.output
        last.time = meta.create_time
    } else if (delta) {
        last.content += delta
    }
    chatHistoryRef.value?.scrollToBottom()
}

function handlePushFrontMessage(msg) {
    history.value.unshift(msg)
}

// ================= Sequential Audio Queue Player =================
let audioQueue = []             // Playlist queue containing Data URLs
let currentAudio = null         // Currently playing Audio instance
let isPlaying = false           // Playback state

const initAudioStream = () => {
    stopAudio()
    audioQueue = []
    isPlaying = false
}

const playNext = () => {
    if (audioQueue.length === 0) {
        isPlaying = false
        currentAudio = null
        return
    }
    
    isPlaying = true
    const audioUrl = audioQueue.shift()
    currentAudio = new Audio(audioUrl)
    
    currentAudio.play().catch(e => {
        console.warn("Audio playback interrupted or blocked by browser policy:", e)
        playNext()
    })
    
    currentAudio.onended = () => {
        playNext()
    }
    
    currentAudio.onerror = (e) => {
        console.error("Audio playback error, skipping chunk:", e)
        playNext()
    }
}

const stopAudio = () => {
    if (currentAudio) {
        try {
            currentAudio.pause()
        } catch (e) {
            // Ignore error
        }
        currentAudio = null
    }
    audioQueue = []
    isPlaying = false
}

const handleAudioChunk = (base64Data) => {
    try {
        const audioUrl = `data:audio/wav;base64,${base64Data}`
        audioQueue.push(audioUrl)
        
        if (!isPlaying) {
            playNext()
        }
    } catch (e) {
        console.error("Error queueing audio chunk:", e)
    }
}

onUnmounted(() => {
    stopAudio()
})

defineExpose({ showModal })
</script>

<template>
    <Teleport to="body">
        <Transition name="chat-modal">
            <div
                v-if="isOpen"
                class="fixed inset-0 z-[9999] flex items-center justify-center"
                :class="isFullscreen ? 'p-0' : 'p-4'"
                @click.self="closeModal">

                <!-- Backdrop -->
                <div class="absolute inset-0 bg-black/60 backdrop-blur-sm pointer-events-none"></div>

                <!-- Modal panel -->
                <div
                    class="relative z-10 flex flex-col border transition-all duration-1000 overflow-hidden"
                    :class="[
                        isFullscreen ? 'w-full h-full rounded-none' : 'w-full max-w-lg h-[65vh] rounded-3xl',
                        panelEmotionClass
                    ]"
                    :style="modalStyle">

                    <!-- Background overlay -->
                    <div class="absolute inset-0 bg-black/45 pointer-events-none z-0"></div>

                    <!-- Emotion Glow Overlay -->
                    <div 
                        class="absolute inset-0 pointer-events-none z-0 transition-all duration-1000 ease-in-out"
                        :class="emotionClass"
                    ></div>

                    <!-- Floating Emojis Particle Burst Layer -->
                    <div class="absolute inset-0 pointer-events-none z-30 overflow-hidden">
                        <span 
                            v-for="p in particles" 
                            :key="p.id" 
                            class="particle-item"
                            :style="p.style"
                        >
                            {{ p.emoji }}
                        </span>
                    </div>

                    <!-- Controls: top-right, same as original -->
                    <div class="absolute top-4 right-4 z-50 flex items-center gap-2">
                        <!-- Fullscreen toggle -->
                        <button
                            @click="toggleFullscreen"
                            class="btn btn-circle btn-sm bg-base-100/80 backdrop-blur-sm border-base-300 hover:bg-base-200 transition-colors shadow-md text-base-content"
                            :title="isFullscreen ? 'Exit Fullscreen' : 'Fullscreen'">
                            <svg v-if="!isFullscreen" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="2" stroke="currentColor" class="w-4 h-4">
                                <path stroke-linecap="round" stroke-linejoin="round" d="M3.75 3.75v4.5m0-4.5h4.5m-4.5 0L9 9M3.75 20.25v-4.5m0 4.5h4.5m-4.5 0L9 15M20.25 3.75h-4.5m4.5 0v4.5m0-4.5L15 9m5.25 11.25h-4.5m4.5 0v-4.5m0 4.5L15 15" />
                            </svg>
                            <svg v-else xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="2" stroke="currentColor" class="w-4 h-4">
                                <path stroke-linecap="round" stroke-linejoin="round" d="M9 9V4.5M9 9H4.5M9 9L3.75 3.75M9 15v4.5M9 15H4.5M9 15l-5.25 5.25M15 9h4.5M15 9V4.5M15 9l5.25-5.25M15 15h4.5M15 15v4.5M15 15l5.25 5.25" />
                            </svg>
                        </button>

                        <!-- Close button -->
                        <button
                            @click="closeModal"
                            class="btn btn-circle btn-sm bg-base-100/80 backdrop-blur-sm border-base-300 hover:bg-error hover:text-error-content hover:border-error transition-colors shadow-md">
                            <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
                            </svg>
                        </button>
                    </div>

                    <!-- Header: character strip -->
                    <div class="relative z-10 flex items-center gap-3 pl-4 pr-28 py-3 bg-black/50 backdrop-blur-md border-b border-white/10 shadow-sm shrink-0">
                        <CharacterPhotoField
                            v-if="friend"
                            :character="friend.character"
                            :isTyping="isTyping"
                        >
                            <template #name-badge>
                                <Transition name="fade-badge">
                                    <span v-if="currentEmotion !== 'default'" 
                                          class="text-[11px] px-2 py-0.5 rounded-full font-bold flex items-center gap-1 shadow-sm transition-all duration-300"
                                          :class="badgeClass">
                                        {{ emotionLabel }}
                                    </span>
                                </Transition>
                            </template>
                        </CharacterPhotoField>
                    </div>

                    <!-- Chat history -->
                    <div class="relative z-10 flex-1 min-h-0 flex flex-col">
                        <ChatHistory
                            ref="chat-history-ref"
                            v-if="friend"
                            :history="history"
                            :friendId="friend.friend_id"
                            :character="friend.character"
                            @pushFrontMessage="handlePushFrontMessage"
                        />
                    </div>

                    <!-- Input -->
                    <div class="relative z-10 shrink-0">
                        <InputField
                            v-if="friend"
                            ref="input-ref"
                            :friendId="friend.friend_id"
                            @pushBackMessage="handlePushBackMessage"
                            @addToLastMessage="handleAddToLastMessage"
                            @emotionChange="handleEmotionChange"
                            @typingState="isTyping = $event"
                            @stopAudio="stopAudio"
                            @audioChunk="handleAudioChunk"
                            @initAudioStream="initAudioStream"
                        />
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

/* Emotion Overlays */
.emotion-default {
    background: transparent;
}

.emotion-happy {
    background: radial-gradient(circle at 20% 30%, rgba(251, 191, 36, 0.25) 0%, transparent 60%),
                radial-gradient(circle at 80% 70%, rgba(245, 158, 11, 0.2) 0%, transparent 60%),
                radial-gradient(circle at center, transparent 30%, rgba(251, 191, 36, 0.15) 100%);
    box-shadow: inset 0 0 120px rgba(251, 191, 36, 0.5);
    background-size: 200% 200%;
    animation: shimmer-happy 4s infinite ease-in-out;
}

.emotion-shy {
    background: radial-gradient(circle at center, transparent 10%, rgba(244, 114, 182, 0.3) 100%);
    box-shadow: inset 0 0 100px rgba(244, 114, 182, 0.55);
    animation: pulse-glow 3s infinite ease-in-out;
}

.emotion-sad {
    background: radial-gradient(circle at center, transparent 15%, rgba(15, 23, 42, 0.75) 100%);
    box-shadow: inset 0 0 120px rgba(15, 23, 42, 0.95);
    backdrop-filter: grayscale(85%) brightness(50%) contrast(85%);
    animation: pulse-sad 5s infinite ease-in-out;
}

.emotion-angry {
    background: radial-gradient(circle at center, transparent 20%, rgba(185, 28, 28, 0.4) 100%);
    box-shadow: inset 0 0 150px rgba(0, 0, 0, 0.95), inset 0 0 80px rgba(185, 28, 28, 0.6);
    backdrop-filter: contrast(140%) brightness(35%) saturate(180%);
    animation: pulse-angry 3s infinite ease-in-out;
}

.emotion-surprised {
    background: radial-gradient(circle at center, rgba(6, 182, 212, 0.2) 0%, rgba(168, 85, 247, 0.25) 50%, transparent 100%);
    box-shadow: inset 0 0 120px rgba(168, 85, 247, 0.65), inset 0 0 60px rgba(6, 182, 212, 0.35);
    backdrop-filter: brightness(130%) saturate(150%) contrast(110%);
    animation: shockwave-surprised 2s infinite ease-in-out;
}

.emotion-love {
    background: radial-gradient(circle at center, transparent 15%, rgba(244, 63, 94, 0.2) 100%);
    box-shadow: inset 0 0 120px rgba(244, 63, 94, 0.65);
    backdrop-filter: saturate(160%) brightness(105%) blur(1.5px) contrast(95%);
    animation: pulse-love 2.5s infinite ease-in-out;
}

/* Animations */
@keyframes pulse-glow {
    0%, 100% { opacity: 0.5; }
    50% { opacity: 0.95; }
}

@keyframes pulse-sad {
    0%, 100% { opacity: 0.85; backdrop-filter: grayscale(85%) brightness(50%); }
    50% { opacity: 0.98; backdrop-filter: grayscale(98%) brightness(35%); }
}

@keyframes pulse-angry {
    0%, 100% { opacity: 0.75; }
    50% { opacity: 0.95; }
}

@keyframes pulse-love {
    0%, 100% { opacity: 0.6; }
    15% { opacity: 0.85; }
    30% { opacity: 0.7; }
    45% { opacity: 0.95; }
    70% { opacity: 0.65; }
}

/* Twinkling liquid gold shift for happy */
@keyframes shimmer-happy {
    0%, 100% { background-position: 0% 50%; opacity: 0.65; }
    50% { background-position: 100% 50%; opacity: 0.95; }
}

/* Pulsing color shift shockwave for surprised */
@keyframes shockwave-surprised {
    0%, 100% { opacity: 0.65; transform: scale(1); filter: hue-rotate(0deg); }
    50% { opacity: 0.95; transform: scale(1.025); filter: hue-rotate(15deg); }
}

/* Jitter/Shake animation on activation for anger */
@keyframes panel-shake {
    0%, 100% { transform: translate3d(0, 0, 0) rotate(0deg); }
    10%, 90% { transform: translate3d(-2px, 1px, 0) rotate(-0.2deg); }
    20%, 80% { transform: translate3d(3px, -1px, 0) rotate(0.3deg); }
    30%, 50%, 70% { transform: translate3d(-5px, 2px, 0) rotate(-0.5deg); }
    40%, 60% { transform: translate3d(5px, -2px, 0) rotate(0.5deg); }
}

/* Shock scale-up animation on activation for surprise */
@keyframes panel-shock {
    0% { transform: scale(1); }
    15% { transform: scale(1.025); }
    40% { transform: scale(0.99); }
    100% { transform: scale(1); }
}

/* Cheerful light float animation for happy */
@keyframes panel-happy-float {
    0%, 100% { transform: translateY(0); box-shadow: 0 0 35px rgba(251, 191, 36, 0.35), 0 20px 40px rgba(0, 0, 0, 0.55); }
    50% { transform: translateY(-4px); box-shadow: 0 0 55px rgba(251, 191, 36, 0.55), 0 25px 45px rgba(0, 0, 0, 0.45); }
}

/* Electric cyber neon glow pulse for surprise */
@keyframes panel-glow-electric {
    0%, 100% { box-shadow: 0 0 30px rgba(168, 85, 247, 0.45), 0 0 10px rgba(6, 182, 212, 0.25), 0 20px 40px rgba(0, 0, 0, 0.6); }
    50% { box-shadow: 0 0 55px rgba(168, 85, 247, 0.75), 0 0 25px rgba(6, 182, 212, 0.55), 0 20px 40px rgba(0, 0, 0, 0.6), inset 0 0 15px rgba(168, 85, 247, 0.2); }
}

/* Romantic heartbeat scale and glow rhythm for love */
@keyframes panel-heartbeat {
    0%, 100% { transform: scale(1); box-shadow: 0 0 35px rgba(244, 63, 94, 0.45), 0 20px 40px rgba(0, 0, 0, 0.6); }
    14% { transform: scale(1.008); box-shadow: 0 0 45px rgba(244, 63, 94, 0.6), 0 20px 40px rgba(0, 0, 0, 0.6); }
    28% { transform: scale(1); box-shadow: 0 0 38px rgba(244, 63, 94, 0.5), 0 20px 40px rgba(0, 0, 0, 0.6); }
    42% { transform: scale(1.012); box-shadow: 0 0 50px rgba(244, 63, 94, 0.7), 0 20px 40px rgba(0, 0, 0, 0.6); }
    70% { transform: scale(1); box-shadow: 0 0 35px rgba(244, 63, 94, 0.45), 0 20px 40px rgba(0, 0, 0, 0.6); }
}

@keyframes panel-glow-angry {
    0%, 100% { box-shadow: 0 0 30px rgba(220, 38, 38, 0.4), 0 20px 40px rgba(0, 0, 0, 0.8); }
    50% { box-shadow: 0 0 55px rgba(220, 38, 38, 0.75), 0 20px 40px rgba(0, 0, 0, 0.8), inset 0 0 20px rgba(220, 38, 38, 0.2); }
}

/* Panel Borders and Outer Glows */
.panel-default {
    border-color: rgba(255, 255, 255, 0.1);
    box-shadow: 0 25px 50px -12px rgba(0, 0, 0, 0.55);
}

.panel-happy {
    border-color: rgba(251, 191, 36, 0.65);
    animation: panel-happy-float 4s infinite ease-in-out;
}

.panel-shy {
    border-color: rgba(244, 114, 182, 0.65);
    box-shadow: 0 0 40px rgba(244, 114, 182, 0.45), inset 0 0 25px rgba(244, 114, 182, 0.2);
}

.panel-sad {
    border-color: rgba(71, 85, 105, 0.6);
    box-shadow: 0 20px 45px rgba(0, 0, 0, 0.85), inset 0 0 30px rgba(15, 23, 42, 0.45);
}

.panel-angry {
    border-color: rgba(220, 38, 38, 0.85);
    animation: panel-shake 0.5s cubic-bezier(.36,.07,.19,.97) both, panel-glow-angry 2s infinite ease-in-out;
}

.panel-surprised {
    border-color: rgba(168, 85, 247, 0.85);
    animation: panel-shock 0.45s cubic-bezier(0.25, 0.8, 0.25, 1) both, panel-glow-electric 1.5s infinite ease-in-out;
}

.panel-love {
    border-color: rgba(244, 63, 94, 0.8);
    animation: panel-heartbeat 2s infinite ease-in-out;
}

/* Particle animation styles */
.particle-item {
    position: absolute;
    pointer-events: none;
    animation: particle-fly linear forwards;
    z-index: 35;
}

@keyframes particle-fly {
    0% {
        transform: translate3d(0, 0, 0) scale(0.5) rotate(0deg);
        opacity: 0;
    }
    15% {
        opacity: 0.95;
    }
    100% {
        transform: translate3d(var(--tx), var(--ty), 0) scale(1.3) rotate(var(--rot));
        opacity: 0;
    }
}

/* Badge transition */
.fade-badge-enter-active,
.fade-badge-leave-active {
    transition: opacity 0.3s cubic-bezier(0.34, 1.56, 0.64, 1), transform 0.3s cubic-bezier(0.34, 1.56, 0.64, 1);
}
.fade-badge-enter-from {
    opacity: 0;
    transform: scale(0.8) translateY(4px);
}
.fade-badge-leave-to {
    opacity: 0;
    transform: scale(0.8) translateY(-4px);
}
</style>
