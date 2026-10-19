<script setup>
import { ref, computed, watch, onUnmounted } from 'vue'
import api from '@/js/http/api.js'
import { useToastStore } from '@/stores/toast'

const toast = useToastStore()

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
const previewLoadingId = ref(null)
const previewPlayingId = ref(null)

// 音频缓存与播放控制器
const audioCache = new Map() // cacheKey → base64 audioUrl
let previewAudio = null
let currentAbortController = null

// style/pace/accent 或 greeting 改变时清空缓存
watch(() => [props.ttsPreset, props.greeting], () => {
    audioCache.clear()
}, { deep: true })

// 预设音色列表：[Name, Gender, Trait, Description]
const RAW_VOICES = [
    ['Zephyr', 'female', 'Bright', '明亮悦耳、音质清脆'],
    ['Puck', 'male', 'Upbeat', '阳光活泼、充满跃动感'],
    ['Charon', 'male', 'Informative', '沉稳且富有知识感'],
    ['Kore', 'female', 'Firm', '语调坚定、自信沉着'],
    ['Fenrir', 'female', 'Excitable', '热情饱满、情绪张力十足'],
    ['Leda', 'female', 'Youthful', '洋溢青春与朝气'],
    ['Orus', 'male', 'Firm', '坚毅笃定、冷静自信'],
    ['Aoede', 'female', 'Breezy', '轻松自然、舒缓亲切'],
    ['Callirrhoe', 'female', 'Easy-going', '随性亲切、温和从容'],
    ['Autonoe', 'female', 'Bright', '通透清亮、元气满满'],
    ['Enceladus', 'male', 'Breathy', '略带微呼吸声，极具真实感'],
    ['Iapetus', 'male', 'Clear', '吐字清晰、干净利落'],
    ['Umbriel', 'male', 'Easy-going', '和蔼可亲、节奏悠闲'],
    ['Algieba', 'male', 'Smooth', '圆润饱满、舒缓动听'],
    ['Despina', 'female', 'Smooth', '柔和优雅、富有磁性'],
    ['Erinome', 'female', 'Clear', '嗓音明澈、听感清晰'],
    ['Algenib', 'male', 'Gravelly', '略带沙哑与颗粒感，沧桑有磁性'],
    ['Alnilam', 'male', 'Firm', '语调稳重笃定'],
    ['Schedar', 'female', 'Even', '语速均匀、情绪平稳'],
    ['Gacrux', 'female', 'Mature', '成熟厚重、富有阅历感'],
    ['Pulcherrima', 'male', 'Forward', '极具穿透力与清晰度'],
    ['Achird', 'male', 'Friendly', '阳光开朗、富有亲切感'],
    ['Zubenelgenubi', 'male', 'Casual', '随性自然、亲切友好'],
    ['Vindemiatrix', 'female', 'Gentle', '轻柔温和、细腻动听'],
    ['Sadachbia', 'female', 'Lively', '活泼灵动、元气满满'],
    ['Sadaltager', 'male', 'Knowledgeable', '沉稳睿智、富有学识'],
    ['Sulafat', 'female', 'Warm', '温暖治愈、亲切和蔼']
]

const presetVoices = RAW_VOICES.map(([name, gender, trait, desc]) => ({
    name,
    gender,
    trait,
    desc: `Gemini 官方音色 (${trait})。${desc}。`
}))

const voiceGroups = [
    { title: '👩 Female Voices', voices: presetVoices.filter(v => v.gender === 'female') },
    { title: '👨 Male Voices', voices: presetVoices.filter(v => v.gender === 'male') }
]

const currentVoiceName = computed(() => {
    if (!modelValue.value) return 'Default (Based on Gender)'
    return modelValue.value.replace(/^gemini:/i, '')
})

function isVoiceSelected(name) {
    return modelValue.value === name || modelValue.value === `gemini:${name}`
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

function closeModal() {
    isModalOpen.value = false
    stopPreview()
}

function selectVoice(name) {
    modelValue.value = name
    closeModal()
}

async function togglePreview(voice) {
    if (previewPlayingId.value === voice.name) {
        stopPreview()
        return
    }

    stopPreview()
    previewLoadingId.value = voice.name

    try {
        const text = props.greeting?.trim() || "Hello! This is how I sound. Do you like it?"
        const style = props.ttsPreset?.style || ''
        const pace = props.ttsPreset?.pace || ''
        const accent = props.ttsPreset?.accent || ''
        const cacheKey = `${voice.name}|${style}|${pace}|${accent}|${text}`
        let audioUrl = audioCache.get(cacheKey)

        if (!audioUrl) {
            const controller = new AbortController()
            currentAbortController = controller

            const res = await api.post('/api/friend/message/tts/', {
                text,
                voice_id: voice.name,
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
            audioCache.set(cacheKey, audioUrl)
        }

        if (previewLoadingId.value !== voice.name) return

        const audio = new Audio(audioUrl)
        previewAudio = audio
        previewPlayingId.value = voice.name
        previewLoadingId.value = null

        audio.play().catch(() => stopPreview())
        audio.onended = stopPreview
        audio.onerror = stopPreview

    } catch (e) {
        if (e.name !== 'CanceledError' && e.name !== 'AbortError') {
            console.error('Preview failed:', e)
            toast.show(e.response?.data?.msg || "Couldn't play the voice preview. Please try again.", 'error', 4000)
        }
        stopPreview()
    }
}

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
            <div
                class="modal-box max-w-4xl w-11/12 rounded-3xl border border-base-300 shadow-2xl p-6 flex flex-col h-[75vh]">
                <h3
                    class="font-extrabold text-xl mb-4 bg-clip-text text-transparent bg-gradient-to-r from-primary to-secondary flex items-center gap-2">
                    🔊 Character Voice Marketplace
                </h3>

                <!-- Tab Content: Presets -->
                <div class="flex-1 overflow-y-auto pr-1 space-y-4 min-h-0">
                    <!-- Default Option -->
                    <div class="p-4 border rounded-2xl flex items-center justify-between transition-all"
                        :class="[!modelValue ? 'border-primary bg-primary/5' : 'border-base-300 bg-base-200/20']">
                        <div>
                            <div class="font-extrabold text-sm flex items-center gap-1.5">
                                ⚙️ Auto Matching
                            </div>
                            <p class="text-xs text-base-content/60 mt-1">Auto-match: "Aoede" for female, "Charon" for
                                male.</p>
                        </div>
                        <button type="button" @click="selectVoice('')"
                            class="btn btn-sm btn-primary rounded-xl px-4">Use Default</button>
                    </div>

                    <!-- Two-column Grid for Male and Female Voices -->
                    <div class="grid grid-cols-1 md:grid-cols-2 gap-6 items-start">
                        <div v-for="group in voiceGroups" :key="group.title" class="space-y-3">
                            <h4
                                class="font-extrabold text-sm text-base-content/80 border-b border-base-200 pb-2 flex items-center gap-1.5 sticky top-0 bg-base-100 z-10 py-1">
                                {{ group.title }} ({{ group.voices.length }})
                            </h4>
                            <div class="space-y-3">
                                <div v-for="voice in group.voices" :key="voice.name"
                                    class="p-4 border rounded-2xl flex flex-col justify-between gap-3 transition-all hover:border-base-300"
                                    :class="[isVoiceSelected(voice.name) ? 'border-primary bg-primary/5 shadow-sm' : 'border-base-300 bg-base-200/20']">
                                    <div>
                                        <div class="flex items-center justify-between gap-2">
                                            <span class="font-extrabold text-sm text-base-content/95">{{ voice.name }}</span>
                                        </div>
                                        <p class="text-xs text-base-content/60 mt-1.5 leading-relaxed min-h-[32px]">
                                            {{ voice.desc }}
                                        </p>

                                        <!-- Badges -->
                                        <div class="flex flex-wrap gap-1.5 mt-2.5">
                                            <span class="badge badge-sm badge-outline text-[10px] py-1 opacity-80"
                                                :class="voice.gender === 'female' ? 'badge-primary' : 'badge-secondary'">
                                                {{ voice.trait }}
                                            </span>
                                            <span class="badge badge-sm badge-outline badge-accent text-[10px] py-1 opacity-80">
                                                English (US)
                                            </span>
                                        </div>
                                    </div>

                                    <!-- Card Action Buttons -->
                                    <div class="flex items-center justify-end gap-2 pt-2 border-t border-base-200/40">
                                        <!-- Play Sample -->
                                        <button type="button" @click="togglePreview(voice)"
                                            class="btn btn-circle btn-sm bg-base-100 hover:bg-base-200 border-base-300 shadow-sm"
                                            :title="previewPlayingId === voice.name ? 'Stop' : 'Listen'">
                                            <span v-if="previewLoadingId === voice.name"
                                                class="loading loading-spinner loading-xs text-primary"></span>
                                            <div v-else-if="previewPlayingId === voice.name"
                                                class="flex gap-0.5 items-end h-3">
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
                                        <button type="button" @click="selectVoice(voice.name)"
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
                    <button type="button" class="btn rounded-xl px-6" @click="closeModal">Close</button>
                </div>
            </div>
            <form method="dialog" class="modal-backdrop">
                <button type="button" @click="closeModal">close</button>
            </form>
        </dialog>
    </div>
</template>

<style scoped></style>
