<script setup>
import { computed, nextTick, ref, useTemplateRef, onUnmounted, watch } from 'vue'
import InputField from '@/components/character/chat_field/input_field/InputField.vue'
import ChatHistory from '@/components/character/chat_field/chat_history/ChatHistory.vue'
import CharacterPhotoField from '@/components/character/chat_field/character_photo_field/CharacterPhotoField.vue'
import api from '@/js/http/api.js'
import CONFIG_API from '@/js/config/config.js'

function resolveMediaUrl(url) {
    if (!url) return url
    return url.startsWith('/') ? CONFIG_API.HTTP_URL + url : url
}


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

onUnmounted(() => {
    activePollIntervals.value.forEach(interval => clearInterval(interval))
})

function handleImagePending(parentMessageId) {
    console.log("📸 [handleImagePending] Background image generation started for parent text message:", parentMessageId)
    
    let attempts = 0
    const maxAttempts = 40 // Poll every 3s, total 120s (2 minutes) max wait
    
    const pollInterval = setInterval(async () => {
        attempts++
        if (attempts > maxAttempts) {
            console.warn("📸 [handleImagePending] Polling timed out after 2 minutes.")
            clearInterval(pollInterval)
            activePollIntervals.value = activePollIntervals.value.filter(i => i !== pollInterval)
            return
        }
        
        try {
            const res = await api.get('/api/friend/message/check_image/', {
                params: { parent_message_id: parentMessageId }
            })
            if (res.data.result === 'success' && res.data.status === 'ready') {
                console.log("📸 [handleImagePending] Image ready!", res.data.message)
                clearInterval(pollInterval)
                activePollIntervals.value = activePollIntervals.value.filter(i => i !== pollInterval)
                
                const imgUrl = resolveMediaUrl(res.data.message.output)
                
                // Add the image to the message list
                handlePushBackMessage({
                    id: `ai-${res.data.message.id}`,
                    role: 'assistant',
                    content: imgUrl,
                    message_type: 'image',
                    time: res.data.message.create_time
                })
            } else {
                console.log(`📸 [handleImagePending] Image still generating... (Attempt ${attempts}/${maxAttempts})`)
            }
        } catch (e) {
            console.error("📸 [handleImagePending] Error polling image:", e)
        }
    }, 3000)
    
    activePollIntervals.value.push(pollInterval)
}

// ================= Voice Player & Caching =================
const autoplayVoice = ref(true)
const currentPlayingMsg = ref(null)
let activeAudio = null

// Streaming Audio Queue (for real-time zero-latency autoplay)
let streamingAudioQueue = []
let currentStreamingAudio = null
let isPlayingStreamingQueue = false
const streamingPlayingMsg = ref(null)
const ignoreIncomingChunks = ref(false)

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
}

const initAudioStream = () => {
    ignoreIncomingChunks.value = false
    stopCurrentMessageAudio()
    stopStreamingQueueAudio()
}

const stopAudio = () => {
    stopCurrentMessageAudio()
}

const handleAudioChunk = (base64Data) => {
    try {
        // Find the last assistant message that is NOT an image, so audio chunks go to the text message
        const last = [...history.value].reverse().find(msg => msg.role === 'assistant' && msg.message_type !== 'image')
        if (last) {
            if (!last.audioChunks) {
                last.audioChunks = []
            }
            last.audioChunks.push(base64Data)

            if (autoplayVoice.value && !ignoreIncomingChunks.value) {
                const isWav = props.friend?.character?.voice_id?.startsWith('gemini:') || !props.friend?.character?.voice_id
                const mimeType = isWav ? 'audio/wav' : 'audio/mpeg'
                const audioUrl = `data:${mimeType};base64,${base64Data}`
                
                streamingAudioQueue.push(audioUrl)
                streamingPlayingMsg.value = last
                last.hasPlayedStreaming = true // Mark that streaming audio has been played/queued for this message
                
                if (!isPlayingStreamingQueue) {
                    playNextStreamingChunk()
                }
            }
        } else {
            console.warn("⚠️ [handleAudioChunk] No target assistant text message found to append audio chunk.")
        }
    } catch (e) {
        console.error("Error collecting audio chunk:", e)
    }
}

const playNextStreamingChunk = () => {
    if (streamingAudioQueue.length === 0) {
        isPlayingStreamingQueue = false
        currentStreamingAudio = null
        if (streamingPlayingMsg.value) {
            streamingPlayingMsg.value.playState = 'idle'
            streamingPlayingMsg.value = null
        }
        return
    }

    isPlayingStreamingQueue = true
    const chunkUrl = streamingAudioQueue.shift()
    currentStreamingAudio = new Audio(chunkUrl)
    
    if (streamingPlayingMsg.value) {
        streamingPlayingMsg.value.playState = 'playing'
    }

    currentStreamingAudio.play().catch(e => {
        console.warn("Streaming chunk playback interrupted:", e)
        playNextStreamingChunk()
    })

    currentStreamingAudio.onended = () => {
        playNextStreamingChunk()
    }

    currentStreamingAudio.onerror = (e) => {
        console.error("Streaming chunk playback error, skipping:", e)
        playNextStreamingChunk()
    }
}

const stopStreamingQueueAudio = () => {
    if (currentStreamingAudio) {
        try {
            currentStreamingAudio.pause()
        } catch (e) {}
        currentStreamingAudio = null
    }
    streamingAudioQueue = []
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
        stopCurrentMessageAudio()
    }
}

const stopCurrentMessageAudio = () => {
    if (activeAudio) {
        try {
            activeAudio.pause()
        } catch (e) {}
        activeAudio = null
    }
    stopStreamingQueueAudio()
    if (currentPlayingMsg.value) {
        currentPlayingMsg.value.playState = 'idle'
        currentPlayingMsg.value = null
    }
}

onUnmounted(() => {
    stopCurrentMessageAudio()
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
                        <!-- Autoplay Voice Toggle -->
                        <button
                            @click="toggleAutoplay"
                            class="btn btn-circle btn-sm bg-base-100/80 backdrop-blur-sm border-base-300 hover:bg-base-200 transition-colors shadow-md text-base-content"
                            :title="autoplayVoice ? 'Voice Autoplay Enabled' : 'Voice Autoplay Disabled'">
                            <svg v-if="autoplayVoice" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="2" stroke="currentColor" class="w-4 h-4 text-primary">
                                <path stroke-linecap="round" stroke-linejoin="round" d="M19.114 5.636a9 9 0 010 12.728M16.463 8.288a5.25 5.25 0 010 7.424M6.75 8.25l4.72-4.72a.75.75 0 011.28.53v15.88a.75.75 0 01-1.28.53l-4.72-4.72H4.51c-.88 0-1.704-.507-1.938-1.354A9.01 9.01 0 012.25 12c0-.83.112-1.633.322-2.396C2.806 8.756 3.63 8.25 4.51 8.25H6.75z" />
                            </svg>
                            <svg v-else xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="2" stroke="currentColor" class="w-4 h-4 text-base-content/60">
                                <path stroke-linecap="round" stroke-linejoin="round" d="M17.25 9.75L19.5 12m0 0l2.25 2.25M19.5 12l2.25-2.25M19.5 12l-2.25 2.25m-10.5-6L11.47 3.53a.75.75 0 011.28.53v15.88a.75.75 0 01-1.28.53l-4.72-4.72H4.51c-.88 0-1.704-.507-1.938-1.354A9.009 9.009 0 012.25 12c0-.83.112-1.633.322-2.396C2.806 8.756 3.63 8.25 4.51 8.25H6.75z" />
                            </svg>
                        </button>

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
                            @playAudio="playMessageAudio"
                        />
                    </div>

                    <!-- Input -->
                    <div class="relative z-10 shrink-0">
                        <InputField
                            v-if="friend"
                            ref="input-ref"
                            :friendId="friend.friend_id"
                            :voiceEnabled="autoplayVoice"
                            @pushBackMessage="handlePushBackMessage"
                            @addToLastMessage="handleAddToLastMessage"
                            @emotionChange="handleEmotionChange"
                            @typingState="isTyping = $event"
                            @stopAudio="stopAudio"
                            @audioChunk="handleAudioChunk"
                            @initAudioStream="initAudioStream"
                            @imagePending="handleImagePending"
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
