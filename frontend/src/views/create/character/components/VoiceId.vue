<script setup>
import { ref, computed, watch, onUnmounted } from 'vue'
import api from '@/js/http/api.js'

const modelValue = defineModel()
const props = defineProps({
    ttsPreset: {
        type: Object,
        default: () => ({})
    },
    greeting: {
        type: String,
        default: ''
    }
})

const isModalOpen = ref(false)
const activeTab = ref('gemini')
const previewLoadingId = ref(null)
const previewPlayingId = ref(null)

// 组件顶层
const audioCache = new Map()        // cacheKey → base64 audioUrl，上限约 30 条（单一 style 配置）
let previewAudio = null
let currentAbortController = null

// style/pace/accent 或 greeting 改变时清空缓存，防止无限增长
watch(() => [props.ttsPreset, props.greeting], () => {
    audioCache.clear()
}, { deep: true })

const presetVoices = [
    // Gemini TTS Voices
    {
        id: 'gemini:Zephyr',
        name: 'Zephyr',
        provider: 'Gemini',
        gender: 'female',
        desc: 'Gemini 官方音色 (Bright)。明亮悦耳、音质清脆。',
        tags: ['Female ♀️', 'Gemini TTS', 'English (US)', 'Bright']
    },
    {
        id: 'gemini:Puck',
        name: 'Puck',
        provider: 'Gemini',
        gender: 'male',
        desc: 'Gemini 官方音色 (Upbeat)。阳光活泼、充满跃动感。',
        tags: ['Male ♂️', 'Gemini TTS', 'English (US)', 'Upbeat']
    },
    {
        id: 'gemini:Charon',
        name: 'Charon',
        provider: 'Gemini',
        gender: 'male',
        desc: 'Gemini 官方音色 (Informative)。沉稳且富有知识感。',
        tags: ['Male ♂️', 'Gemini TTS', 'English (US)', 'Informative']
    },
    {
        id: 'gemini:Kore',
        name: 'Kore',
        provider: 'Gemini',
        gender: 'female',
        desc: 'Gemini 官方音色 (Firm)。语调坚定、自信沉着。',
        tags: ['Female ♀️', 'Gemini TTS', 'English (US)', 'Firm']
    },
    {
        id: 'gemini:Fenrir',
        name: 'Fenrir',
        provider: 'Gemini',
        gender: 'female',
        desc: 'Gemini 官方音色 (Excitable)。热情饱满、情绪张力十足。',
        tags: ['Female ♀️', 'Gemini TTS', 'English (US)', 'Excitable']
    },
    {
        id: 'gemini:Leda',
        name: 'Leda',
        provider: 'Gemini',
        gender: 'female',
        desc: 'Gemini 官方音色 (Youthful)。洋溢青春与朝气。',
        tags: ['Female ♀️', 'Gemini TTS', 'English (US)', 'Youthful']
    },
    {
        id: 'gemini:Orus',
        name: 'Orus',
        provider: 'Gemini',
        gender: 'male',
        desc: 'Gemini 官方音色 (Firm)。坚毅笃定、冷静自信。',
        tags: ['Male ♂️', 'Gemini TTS', 'English (US)', 'Firm']
    },
    {
        id: 'gemini:Aoede',
        name: 'Aoede',
        provider: 'Gemini',
        gender: 'female',
        desc: 'Gemini 官方音色 (Breezy)。轻松自然、舒缓亲切。',
        tags: ['Female ♀️', 'Gemini TTS', 'English (US)', 'Breezy']
    },
    {
        id: 'gemini:Callirrhoe',
        name: 'Callirrhoe',
        provider: 'Gemini',
        gender: 'female',
        desc: 'Gemini 官方音色 (Easy-going)。随性亲切、温和从容。',
        tags: ['Female ♀️', 'Gemini TTS', 'English (US)', 'Easy-going']
    },
    {
        id: 'gemini:Autonoe',
        name: 'Autonoe',
        provider: 'Gemini',
        gender: 'female',
        desc: 'Gemini 官方音色 (Bright)。通透清亮、元气满满。',
        tags: ['Female ♀️', 'Gemini TTS', 'English (US)', 'Bright']
    },
    {
        id: 'gemini:Enceladus',
        name: 'Enceladus',
        provider: 'Gemini',
        gender: 'male',
        desc: 'Gemini 官方音色 (Breathy)。略带微呼吸声，极具真实感。',
        tags: ['Male ♂️', 'Gemini TTS', 'English (US)', 'Breathy']
    },
    {
        id: 'gemini:Iapetus',
        name: 'Iapetus',
        provider: 'Gemini',
        gender: 'male',
        desc: 'Gemini 官方音色 (Clear)。吐字清晰、干净利落。',
        tags: ['Male ♂️', 'Gemini TTS', 'English (US)', 'Clear']
    },
    {
        id: 'gemini:Umbriel',
        name: 'Umbriel',
        provider: 'Gemini',
        gender: 'male',
        desc: 'Gemini 官方音色 (Easy-going)。和蔼可亲、节奏悠闲。',
        tags: ['Male ♂️', 'Gemini TTS', 'English (US)', 'Easy-going']
    },
    {
        id: 'gemini:Algieba',
        name: 'Algieba',
        provider: 'Gemini',
        gender: 'male',
        desc: 'Gemini 官方音色 (Smooth)。圆润饱满、舒缓动听。',
        tags: ['Male ♂️', 'Gemini TTS', 'English (US)', 'Smooth']
    },
    {
        id: 'gemini:Despina',
        name: 'Despina',
        provider: 'Gemini',
        gender: 'female',
        desc: 'Gemini 官方音色 (Smooth)。柔和优雅、富有磁性。',
        tags: ['Female ♀️', 'Gemini TTS', 'English (US)', 'Smooth']
    },
    {
        id: 'gemini:Erinome',
        name: 'Erinome',
        provider: 'Gemini',
        gender: 'female',
        desc: 'Gemini 官方音色 (Clear)。嗓音明澈、听感清晰。',
        tags: ['Female ♀️', 'Gemini TTS', 'English (US)', 'Clear']
    },
    {
        id: 'gemini:Algenib',
        name: 'Algenib',
        provider: 'Gemini',
        gender: 'male',
        desc: 'Gemini 官方音色 (Gravelly)。略带沙哑与颗粒感，沧桑有磁性。',
        tags: ['Male ♂️', 'Gemini TTS', 'English (US)', 'Gravelly']
    },
    {
        id: 'gemini:Alnilam',
        name: 'Alnilam',
        provider: 'Gemini',
        gender: 'male',
        desc: 'Gemini 官方音色 (Firm)。语调稳重笃定。',
        tags: ['Male ♂️', 'Gemini TTS', 'English (US)', 'Firm']
    },
    {
        id: 'gemini:Schedar',
        name: 'Schedar',
        provider: 'Gemini',
        gender: 'female',
        desc: 'Gemini 官方音色 (Even)。语速均匀、情绪平稳。',
        tags: ['Female ♀️', 'Gemini TTS', 'English (US)', 'Even']
    },
    {
        id: 'gemini:Gacrux',
        name: 'Gacrux',
        provider: 'Gemini',
        gender: 'female',
        desc: 'Gemini 官方音色 (Mature)。成熟厚重、富有阅历感。',
        tags: ['Female ♀️', 'Gemini TTS', 'English (US)', 'Mature']
    },
    {
        id: 'gemini:Pulcherrima',
        name: 'Pulcherrima',
        provider: 'Gemini',
        gender: 'male',
        desc: 'Gemini 官方音色 (Forward)。极具穿透力与清晰度。',
        tags: ['Male ♂️', 'Gemini TTS', 'English (US)', 'Forward']
    },
    {
        id: 'gemini:Achird',
        name: 'Achird',
        provider: 'Gemini',
        gender: 'male',
        desc: 'Gemini 官方音色 (Friendly)。阳光开朗、富有亲切感。',
        tags: ['Male ♂️', 'Gemini TTS', 'English (US)', 'Friendly']
    },
    {
        id: 'gemini:Zubenelgenubi',
        name: 'Zubenelgenubi',
        provider: 'Gemini',
        gender: 'male',
        desc: 'Gemini 官方音色 (Casual)。随性自然、亲切友好。',
        tags: ['Male ♂️', 'Gemini TTS', 'English (US)', 'Casual']
    },
    {
        id: 'gemini:Vindemiatrix',
        name: 'Vindemiatrix',
        provider: 'Gemini',
        gender: 'female',
        desc: 'Gemini 官方音色 (Gentle)。轻柔温和、细腻动听。',
        tags: ['Female ♀️', 'Gemini TTS', 'English (US)', 'Gentle']
    },
    {
        id: 'gemini:Sadachbia',
        name: 'Sadachbia',
        provider: 'Gemini',
        gender: 'female',
        desc: 'Gemini 官方音色 (Lively)。活泼灵动、元气满满。',
        tags: ['Female ♀️', 'Gemini TTS', 'English (US)', 'Lively']
    },
    {
        id: 'gemini:Sadaltager',
        name: 'Sadaltager',
        provider: 'Gemini',
        gender: 'male',
        desc: 'Gemini 官方音色 (Knowledgeable)。沉稳睿智、富有学识。',
        tags: ['Male ♂️', 'Gemini TTS', 'English (US)', 'Knowledgeable']
    },
    {
        id: 'gemini:Sulafat',
        name: 'Sulafat',
        provider: 'Gemini',
        gender: 'female',
        desc: 'Gemini 官方音色 (Warm)。温暖治愈、亲切和蔼。',
        tags: ['Female ♀️', 'Gemini TTS', 'English (US)', 'Warm']
    }
]

const currentVoiceName = computed(() => {
    if (!modelValue.value) return 'Default (Based on Gender)'

    // Check preset voices
    const found = presetVoices.find(v => v.id === modelValue.value)
    if (found) return `${found.provider} - ${found.name}`

    // Custom voice ID
    if (modelValue.value.includes(':')) {
        const parts = modelValue.value.split(':')
        return `Custom (${parts[0].toUpperCase()}) - ${parts[1]}`
    }
    return `Custom - ${modelValue.value}`
})

const filteredVoices = computed(() => {
    return presetVoices.filter(v => v.provider.toLowerCase() === activeTab.value)
})

const femaleVoices = computed(() => {
    return filteredVoices.value.filter(v => v.gender === 'female')
})

const maleVoices = computed(() => {
    return filteredVoices.value.filter(v => v.gender === 'male')
})

function selectVoice(voiceId) {
    modelValue.value = voiceId
    isModalOpen.value = false
    stopPreview()
}

function stopPreview() {
    if (previewAudio) {
        previewAudio.pause()
        previewAudio = null
    }
    if (currentAbortController) {
        currentAbortController.abort()
        currentAbortController = null
    }
    previewPlayingId.value = null
    previewLoadingId.value = null
}

async function togglePreview(voice) {
    if (previewPlayingId.value === voice.id) {
        stopPreview()
        return
    }

    stopPreview()
    previewLoadingId.value = voice.id

    try {
        // 优先用角色 greeting，否则用默认试听文本
        const text = props.greeting?.trim()
            || (voice.tags.includes('Chinese')
                ? "你好！我是这个音色，听起来怎么样？"
                : "Hello! This is how I sound. Do you like it?")

        // 用 voice.id + tts 配置 + 文本内容 作为缓存 key，以便在参数或内容变化时重新请求
        const style = props.ttsPreset?.style || ''
        const pace = props.ttsPreset?.pace || ''
        const accent = props.ttsPreset?.accent || ''
        const cacheKey = `${voice.id}|${style}|${pace}|${accent}|${text}`
        let audioUrl = audioCache.get(cacheKey)

        if (!audioUrl) {
            const controller = new AbortController()
            currentAbortController = controller

            const res = await api.post('/api/friend/message/tts/', {
                text,
                voice_id: voice.id,
                gender: voice.gender,
                style,
                pace,
                accent,
            }, { signal: controller.signal })

            if (!res.data?.audio) {
                stopPreview()
                return
            }

            const format = res.data.format || 'mp3'
            const mime = format === 'wav' ? 'audio/wav' : 'audio/mpeg'
            audioUrl = `data:${mime};base64,${res.data.audio}`
            audioCache.set(cacheKey, audioUrl)  // 写入缓存
        }

        // 防止慢请求返回时已被取消
        if (previewLoadingId.value !== voice.id) return

        const audio = new Audio(audioUrl)
        previewAudio = audio
        previewPlayingId.value = voice.id
        previewLoadingId.value = null

        audio.play().catch(() => stopPreview())
        audio.onended = stopPreview
        audio.onerror = stopPreview

    } catch (e) {
        if (e.name !== 'CanceledError' && e.name !== 'AbortError') {
            console.error('Preview failed:', e)
        }
        stopPreview()
    }
}

// 组件卸载时清理
onUnmounted(() => {
    stopPreview()
    audioCache.clear()
})
</script>

<template>
    <div class="form-control w-full">
        <label class="label mb-2">
            <span class="label-text font-bold">Voice Configuration</span>
            <span class="label-text-alt text-base-content/60">Optional</span>
        </label>

        <!-- Trigger Card Button -->
        <button type="button" @click="isModalOpen = true"
            class="flex items-center justify-between w-full px-4 py-3 bg-base-200/50 hover:bg-base-200 border border-base-300 rounded-xl transition-all duration-200 text-left">
            <div class="flex items-center gap-3">
                <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 text-primary" viewBox="0 0 20 20"
                    fill="currentColor">
                    <path fill-rule="evenodd"
                        d="M9.383 3.076A1 1 0 0110 4v12a1 1 0 01-1.707.707L4.586 13H2a1 1 0 01-1-1V8a1 1 0 011-1h2.586l3.707-3.707a1 1 0 011.09-.217zM12.293 5.293a1 1 0 011.414 0 6 6 0 010 8.486 1 1 0 01-1.414-1.414 4 4 0 000-5.656 1 1 0 010-1.414zm3.536-1.414a1 1 0 011.414 0 10 10 0 010 14.142 1 1 0 01-1.414-1.414 8 8 0 000-11.314 1 1 0 010-1.414z"
                        clip-rule="evenodd" />
                </svg>
                <div>
                    <div class="text-xs text-base-content/50 font-medium uppercase tracking-wider">Voice Character</div>
                    <div class="text-sm font-bold text-base-content/90">{{ currentVoiceName }}</div>
                </div>
            </div>
            <span class="btn btn-xs btn-outline btn-primary rounded-lg">Change</span>
        </button>

        <!-- Voice Selection Modal -->
        <dialog class="modal" :class="{ 'modal-open': isModalOpen }">
            <div class="modal-box max-w-4xl w-11/12 rounded-3xl border border-base-300 shadow-2xl p-6 flex flex-col h-[75vh]">
                <h3
                    class="font-extrabold text-xl mb-4 bg-clip-text text-transparent bg-gradient-to-r from-primary to-secondary flex items-center gap-2">
                    🔊 Character Voice Marketplace
                </h3>

                <!-- Navigation Tabs Removed (Only Gemini is supported) -->

                <!-- Tab Content: Presets -->
                <div class="flex-1 overflow-y-auto pr-1 space-y-4 min-h-0">
                    <!-- Default Option -->
                    <div class="p-4 border rounded-2xl flex items-center justify-between transition-all"
                        :class="[!modelValue ? 'border-primary bg-primary/5' : 'border-base-300 bg-base-200/20']">
                        <div>
                            <div class="font-extrabold text-sm flex items-center gap-1.5">
                                ⚙️ Auto Matching
                            </div>
                            <p class="text-xs text-base-content/60 mt-1">智能匹配：女性角色默认使用“Aoede”，男性角色默认使用“Charon”音色。</p>
                        </div>
                        <button type="button" @click="selectVoice('')"
                            class="btn btn-sm btn-primary rounded-xl px-4">Use Default</button>
                    </div>

                    <!-- Two-column Grid for Male and Female Voices -->
                    <div class="grid grid-cols-1 md:grid-cols-2 gap-6 items-start">
                        <!-- Female Column -->
                        <div class="space-y-3">
                            <h4 class="font-extrabold text-sm text-base-content/80 border-b border-base-200 pb-2 flex items-center gap-1.5 sticky top-0 bg-base-100 z-10 py-1">
                                👩 Female Voices / 女性音色 ({{ femaleVoices.length }})
                            </h4>
                            <div class="space-y-3">
                                <div v-for="voice in femaleVoices" :key="voice.id"
                                    class="p-4 border rounded-2xl flex flex-col justify-between gap-3 transition-all hover:border-base-300"
                                    :class="[modelValue === voice.id ? 'border-primary bg-primary/5 shadow-sm' : 'border-base-300 bg-base-200/20']">
                                    <div>
                                        <div class="flex items-center justify-between gap-2">
                                            <span class="font-extrabold text-sm text-base-content/95">{{ voice.name }}</span>
                                            <span class="text-[10px] opacity-60">({{ voice.provider }})</span>
                                        </div>
                                        <p class="text-xs text-base-content/60 mt-1.5 leading-relaxed min-h-[32px]">{{ voice.desc }}</p>

                                        <!-- Badges -->
                                        <div class="flex flex-wrap gap-1 mt-2.5">
                                            <span v-for="tag in voice.tags" :key="tag"
                                                class="badge badge-sm badge-outline text-[10px] py-1 opacity-80" :class="{
                                                    'badge-primary': tag.includes('Female') || tag.includes('女'),
                                                    'badge-secondary': tag.includes('Male') || tag.includes('男'),
                                                    'badge-info': tag.includes('Chinese') || tag.includes('中文'),
                                                    'badge-accent': tag.includes('English') || tag.includes('英文')
                                                }">
                                                {{ tag }}
                                            </span>
                                        </div>
                                    </div>

                                    <!-- Card Action Buttons -->
                                    <div class="flex items-center justify-end gap-2 pt-2 border-t border-base-200/40">
                                        <!-- Play Sample -->
                                        <button type="button" @click="togglePreview(voice)"
                                            class="btn btn-circle btn-sm bg-base-100 hover:bg-base-200 border-base-300 shadow-sm"
                                            :title="previewPlayingId === voice.id ? 'Stop' : 'Listen'">
                                            <span v-if="previewLoadingId === voice.id"
                                                class="loading loading-spinner loading-xs text-primary"></span>
                                            <div v-else-if="previewPlayingId === voice.id" class="flex gap-0.5 items-end h-3">
                                                <span class="w-0.5 h-3 bg-primary animate-pulse"></span>
                                                <span class="w-0.5 h-2 bg-primary animate-pulse"
                                                    style="animation-delay: 150ms"></span>
                                                <span class="w-0.5 h-1.5 bg-primary animate-pulse"
                                                    style="animation-delay: 300ms"></span>
                                            </div>
                                            <svg v-else xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 text-primary"
                                                viewBox="0 0 20 20" fill="currentColor">
                                                <path fill-rule="evenodd"
                                                    d="M10 18a8 8 0 100-16 8 8 0 000 16zM9.555 7.168A1 1 0 008 8v4a1 1 0 001.555.832l3-2a1 1 0 000-1.664l-3-2z"
                                                    clip-rule="evenodd" />
                                            </svg>
                                        </button>

                                        <!-- Use Voice -->
                                        <button type="button" @click="selectVoice(voice.id)"
                                            class="btn btn-sm btn-primary rounded-xl px-4 text-xs h-8 min-h-[32px]">
                                            Select
                                        </button>
                                    </div>
                                </div>
                            </div>
                        </div>

                        <!-- Male Column -->
                        <div class="space-y-3">
                            <h4 class="font-extrabold text-sm text-base-content/80 border-b border-base-200 pb-2 flex items-center gap-1.5 sticky top-0 bg-base-100 z-10 py-1">
                                👨 Male Voices / 男性音色 ({{ maleVoices.length }})
                            </h4>
                            <div class="space-y-3">
                                <div v-for="voice in maleVoices" :key="voice.id"
                                    class="p-4 border rounded-2xl flex flex-col justify-between gap-3 transition-all hover:border-base-300"
                                    :class="[modelValue === voice.id ? 'border-primary bg-primary/5 shadow-sm' : 'border-base-300 bg-base-200/20']">
                                    <div>
                                        <div class="flex items-center justify-between gap-2">
                                            <span class="font-extrabold text-sm text-base-content/95">{{ voice.name }}</span>
                                            <span class="text-[10px] opacity-60">({{ voice.provider }})</span>
                                        </div>
                                        <p class="text-xs text-base-content/60 mt-1.5 leading-relaxed min-h-[32px]">{{ voice.desc }}</p>

                                        <!-- Badges -->
                                        <div class="flex flex-wrap gap-1 mt-2.5">
                                            <span v-for="tag in voice.tags" :key="tag"
                                                class="badge badge-sm badge-outline text-[10px] py-1 opacity-80" :class="{
                                                    'badge-primary': tag.includes('Female') || tag.includes('女'),
                                                    'badge-secondary': tag.includes('Male') || tag.includes('男'),
                                                    'badge-info': tag.includes('Chinese') || tag.includes('中文'),
                                                    'badge-accent': tag.includes('English') || tag.includes('英文')
                                                }">
                                                {{ tag }}
                                            </span>
                                        </div>
                                    </div>

                                    <!-- Card Action Buttons -->
                                    <div class="flex items-center justify-end gap-2 pt-2 border-t border-base-200/40">
                                        <!-- Play Sample -->
                                        <button type="button" @click="togglePreview(voice)"
                                            class="btn btn-circle btn-sm bg-base-100 hover:bg-base-200 border-base-300 shadow-sm"
                                            :title="previewPlayingId === voice.id ? 'Stop' : 'Listen'">
                                            <span v-if="previewLoadingId === voice.id"
                                                class="loading loading-spinner loading-xs text-primary"></span>
                                            <div v-else-if="previewPlayingId === voice.id" class="flex gap-0.5 items-end h-3">
                                                <span class="w-0.5 h-3 bg-primary animate-pulse"></span>
                                                <span class="w-0.5 h-2 bg-primary animate-pulse"
                                                    style="animation-delay: 150ms"></span>
                                                <span class="w-0.5 h-1.5 bg-primary animate-pulse"
                                                    style="animation-delay: 300ms"></span>
                                            </div>
                                            <svg v-else xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 text-primary"
                                                viewBox="0 0 20 20" fill="currentColor">
                                                <path fill-rule="evenodd"
                                                    d="M10 18a8 8 0 100-16 8 8 0 000 16zM9.555 7.168A1 1 0 008 8v4a1 1 0 001.555.832l3-2a1 1 0 000-1.664l-3-2z"
                                                    clip-rule="evenodd" />
                                            </svg>
                                        </button>

                                        <!-- Use Voice -->
                                        <button type="button" @click="selectVoice(voice.id)"
                                            class="btn btn-sm btn-primary rounded-xl px-4 text-xs h-8 min-h-[32px]">
                                            Select
                                        </button>
                                    </div>
                                </div>
                            </div>
                        </div>
                    </div>
                </div>

                <!-- Close Modal Action -->
                <div class="modal-action border-t border-base-200 pt-4 mt-4 shrink-0">
                    <button type="button" class="btn rounded-xl px-6"
                        @click="isModalOpen = false; stopPreview()">Close</button>
                </div>
            </div>
            <form method="dialog" class="modal-backdrop">
                <button type="button" @click="isModalOpen = false; stopPreview()">close</button>
            </form>
        </dialog>
    </div>
</template>

<style scoped></style>
