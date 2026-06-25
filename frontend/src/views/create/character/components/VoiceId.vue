<script setup>
import { ref, computed } from 'vue'
import api from '@/js/http/api.js'

const modelValue = defineModel()

const isModalOpen = ref(false)
const activeTab = ref('edge')
const previewLoadingId = ref(null)
const previewPlayingId = ref(null)
let previewAudio = null

const presetVoices = [
    // Edge TTS
    {
        id: 'edge:zh-CN-XiaoxiaoNeural',
        name: '晓晓 (Xiaoxiao)',
        provider: 'Edge',
        gender: 'female',
        desc: '甜美、清澈、自然的中文女声，适合绝大多数女性角色。',
        tags: ['Female ♀️', 'Young Adult', 'Chinese', 'Sweet']
    },
    {
        id: 'edge:zh-CN-YunxiNeural',
        name: '云希 (Yunxi)',
        provider: 'Edge',
        gender: 'male',
        desc: '阳光、温柔、有活力的中文男声，配音极其口语化。',
        tags: ['Male ♂️', 'Young Adult', 'Chinese', 'Sunny']
    },
    {
        id: 'edge:zh-CN-YunjianNeural',
        name: '云健 (Yunjian)',
        provider: 'Edge',
        gender: 'male',
        desc: '低沉、有磁性、成熟稳重的中文男声，适合大叔或成熟男性。',
        tags: ['Male ♂️', 'Mature', 'Chinese', 'Magnetic']
    },
    {
        id: 'edge:zh-CN-XiaoyiNeural',
        name: '晓伊 (Xiaoyi)',
        provider: 'Edge',
        gender: 'female',
        desc: '活泼、好动、充满元气的中文少女/儿童声。',
        tags: ['Female ♀️', 'Child', 'Chinese', 'Energetic']
    },
    // Gemini
    {
        id: 'gemini:Aoede',
        name: 'Aoede',
        provider: 'Gemini',
        gender: 'female',
        desc: '柔和、冷静的英文女声，非常标准的美式发音。',
        tags: ['Female ♀️', 'Young Adult', 'English (US)', 'Soft']
    },
    {
        id: 'gemini:Charon',
        name: 'Charon',
        provider: 'Gemini',
        gender: 'male',
        desc: '沉稳、浑厚的英文男声，语速平缓，适合学者角色。',
        tags: ['Male ♂️', 'Mature', 'English (US)', 'Steady']
    },
    {
        id: 'gemini:Puck',
        name: 'Puck',
        provider: 'Gemini',
        gender: 'male',
        desc: '明快、轻松的英文男声，适合年轻活泼的男性角色。',
        tags: ['Male ♂️', 'Young Adult', 'English (US)', 'Playful']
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

const customVoiceId = ref(modelValue.value && !presetVoices.find(v => v.id === modelValue.value) ? modelValue.value : '')

function selectVoice(voiceId) {
    modelValue.value = voiceId
    isModalOpen.value = false
    stopPreview()
}

function selectCustom() {
    if (customVoiceId.value.trim()) {
        modelValue.value = customVoiceId.value.trim()
    } else {
        modelValue.value = ''
    }
    isModalOpen.value = false
    stopPreview()
}

async function togglePreview(voice) {
    if (previewPlayingId.value === voice.id) {
        stopPreview()
        return
    }
    
    stopPreview()
    previewLoadingId.value = voice.id
    
    try {
        const text = voice.tags.includes('Chinese') 
            ? "你好！我是这个音色，听起来怎么样？" 
            : "Hello! This is how I sound. Do you like it?"

        const res = await api.post('/api/friend/message/tts/', {
            text: text,
            voice_id: voice.id,
            gender: voice.gender
        })
        
        if (res.data && res.data.audio) {
            const format = res.data.format || 'mp3'
            const mime = format === 'wav' ? 'audio/wav' : 'audio/mpeg'
            const audioUrl = `data:${mime};base64,${res.data.audio}`
            
            previewAudio = new Audio(audioUrl)
            previewPlayingId.value = voice.id
            previewLoadingId.value = null
            
            previewAudio.play()
            previewAudio.onended = () => {
                stopPreview()
            }
            previewAudio.onerror = () => {
                stopPreview()
            }
        }
    } catch (e) {
        console.error("Preview failed:", e)
        stopPreview()
    }
}

function stopPreview() {
    if (previewAudio) {
        try {
            previewAudio.pause()
        } catch (e) {}
        previewAudio = null
    }
    previewPlayingId.value = null
    previewLoadingId.value = null
}
</script>

<template>
    <div class="form-control w-full">
        <label class="label mb-2">
            <span class="label-text font-bold">Voice Configuration</span>
            <span class="label-text-alt text-base-content/60">Optional</span>
        </label>
        
        <!-- Trigger Card Button -->
        <button 
            type="button"
            @click="isModalOpen = true"
            class="flex items-center justify-between w-full px-4 py-3 bg-base-200/50 hover:bg-base-200 border border-base-300 rounded-xl transition-all duration-200 text-left"
        >
            <div class="flex items-center gap-3">
                <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 text-primary" viewBox="0 0 20 20" fill="currentColor">
                    <path fill-rule="evenodd" d="M9.383 3.076A1 1 0 0110 4v12a1 1 0 01-1.707.707L4.586 13H2a1 1 0 01-1-1V8a1 1 0 011-1h2.586l3.707-3.707a1 1 0 011.09-.217zM12.293 5.293a1 1 0 011.414 0 6 6 0 010 8.486 1 1 0 01-1.414-1.414 4 4 0 000-5.656 1 1 0 010-1.414zm3.536-1.414a1 1 0 011.414 0 10 10 0 010 14.142 1 1 0 01-1.414-1.414 8 8 0 000-11.314 1 1 0 010-1.414z" clip-rule="evenodd" />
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
            <div class="modal-box max-w-2xl rounded-3xl border border-base-300 shadow-2xl p-6 flex flex-col h-[75vh]">
                <h3 class="font-extrabold text-xl mb-4 bg-clip-text text-transparent bg-gradient-to-r from-primary to-secondary flex items-center gap-2">
                    🔊 Character Voice Marketplace
                </h3>
                
                <!-- Navigation Tabs -->
                <div class="tabs tabs-boxed mb-4 gap-1 p-1 bg-base-200/80 rounded-xl">
                    <button 
                        type="button"
                        class="tab tab-sm rounded-lg flex-1 font-bold transition-all"
                        :class="{ 'tab-active bg-primary text-primary-content': activeTab === 'edge' }"
                        @click="activeTab = 'edge'; stopPreview()"
                    >
                        Edge TTS (Free)
                    </button>
                    <button 
                        type="button"
                        class="tab tab-sm rounded-lg flex-1 font-bold transition-all"
                        :class="{ 'tab-active bg-primary text-primary-content': activeTab === 'gemini' }"
                        @click="activeTab = 'gemini'; stopPreview()"
                    >
                        Gemini TTS
                    </button>
                    <button 
                        type="button"
                        class="tab tab-sm rounded-lg flex-1 font-bold transition-all"
                        :class="{ 'tab-active bg-primary text-primary-content': activeTab === 'custom' }"
                        @click="activeTab = 'custom'; stopPreview()"
                    >
                        Custom ID
                    </button>
                </div>

                <!-- Tab Content: Presets -->
                <div v-if="activeTab !== 'custom'" class="flex-1 overflow-y-auto pr-1 space-y-3 min-h-0">
                    <!-- Default Option -->
                    <div 
                        class="p-4 border rounded-2xl flex items-center justify-between transition-all"
                        :class="[!modelValue ? 'border-primary bg-primary/5' : 'border-base-300 bg-base-200/20']"
                    >
                        <div>
                            <div class="font-extrabold text-sm flex items-center gap-1.5">
                                ⚙️ Auto Matching
                            </div>
                            <p class="text-xs text-base-content/60 mt-1">智能匹配：女性角色默认使用“晓晓”，男性角色默认使用“云希”音色。</p>
                        </div>
                        <button type="button" @click="selectVoice('')" class="btn btn-sm btn-primary rounded-xl px-4">Use Default</button>
                    </div>

                    <!-- Preset Cards -->
                    <div 
                        v-for="voice in filteredVoices" 
                        :key="voice.id"
                        class="p-4 border rounded-2xl flex flex-col sm:flex-row sm:items-center justify-between gap-4 transition-all hover:border-base-300"
                        :class="[modelValue === voice.id ? 'border-primary bg-primary/5' : 'border-base-300 bg-base-200/20']"
                    >
                        <div class="flex-1">
                            <div class="flex items-center gap-2">
                                <span class="font-extrabold text-sm text-base-content/95">{{ voice.name }}</span>
                                <span class="text-xs opacity-60">({{ voice.provider }})</span>
                            </div>
                            <p class="text-xs text-base-content/60 mt-1.5 leading-relaxed">{{ voice.desc }}</p>
                            
                            <!-- Badges -->
                            <div class="flex flex-wrap gap-1 mt-3">
                                <span 
                                    v-for="tag in voice.tags" 
                                    :key="tag" 
                                    class="badge badge-sm badge-outline text-[10px] py-1 opacity-80"
                                    :class="{
                                        'badge-primary': tag.includes('Female') || tag.includes('女'),
                                        'badge-secondary': tag.includes('Male') || tag.includes('男'),
                                        'badge-info': tag.includes('Chinese') || tag.includes('中文'),
                                        'badge-accent': tag.includes('English') || tag.includes('英文')
                                    }"
                                >
                                    {{ tag }}
                                </span>
                            </div>
                        </div>

                        <!-- Card Action Buttons -->
                        <div class="flex items-center gap-2 sm:self-center shrink-0">
                            <!-- Play Sample -->
                            <button 
                                type="button"
                                @click="togglePreview(voice)"
                                class="btn btn-circle btn-sm bg-base-100 hover:bg-base-200 border-base-300 shadow-sm"
                                :title="previewPlayingId === voice.id ? 'Stop' : 'Listen'"
                            >
                                <span v-if="previewLoadingId === voice.id" class="loading loading-spinner loading-xs text-primary"></span>
                                <div v-else-if="previewPlayingId === voice.id" class="flex gap-0.5 items-end h-3">
                                    <span class="w-0.5 h-3 bg-primary animate-pulse"></span>
                                    <span class="w-0.5 h-2 bg-primary animate-pulse" style="animation-delay: 150ms"></span>
                                    <span class="w-0.5 h-1.5 bg-primary animate-pulse" style="animation-delay: 300ms"></span>
                                </div>
                                <svg v-else xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 text-primary" viewBox="0 0 20 20" fill="currentColor">
                                    <path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zM9.555 7.168A1 1 0 008 8v4a1 1 0 001.555.832l3-2a1 1 0 000-1.664l-3-2z" clip-rule="evenodd" />
                                </svg>
                            </button>

                            <!-- Use Voice -->
                            <button 
                                type="button"
                                @click="selectVoice(voice.id)" 
                                class="btn btn-sm btn-primary rounded-xl px-4"
                            >
                                Select
                            </button>
                        </div>
                    </div>
                </div>

                <!-- Tab Content: Custom -->
                <div v-else class="flex-1 flex flex-col gap-4 justify-center py-6 min-h-0">
                    <div class="text-center max-w-sm mx-auto">
                        <div class="text-3xl mb-2">⚙️</div>
                        <h4 class="font-extrabold text-sm text-base-content/90">Custom Voice ID</h4>
                        <p class="text-xs text-base-content/50 mt-1 leading-relaxed">
                            输入特定平台的音色标识符。例如 ElevenLabs 语音 ID，或者格式为 <code>provider:voice_id</code> 的标识符。
                        </p>
                    </div>
                    <div class="max-w-md w-full mx-auto flex flex-col gap-3">
                        <input 
                            v-model="customVoiceId" 
                            type="text" 
                            placeholder="例如 edge:zh-CN-YunxiNeural" 
                            class="input input-bordered w-full rounded-xl focus:input-primary transition-all text-center" 
                        />
                        <button type="button" @click="selectCustom" class="btn btn-primary w-full rounded-xl">
                            Save Custom Voice
                        </button>
                    </div>
                </div>

                <!-- Close Modal Action -->
                <div class="modal-action border-t border-base-200 pt-4 mt-4 shrink-0">
                    <button type="button" class="btn rounded-xl px-6" @click="isModalOpen = false; stopPreview()">Close</button>
                </div>
            </div>
            <form method="dialog" class="modal-backdrop">
                <button type="button" @click="isModalOpen = false; stopPreview()">close</button>
            </form>
        </dialog>
    </div>
</template>

<style scoped></style>
