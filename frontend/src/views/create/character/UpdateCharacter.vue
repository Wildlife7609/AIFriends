<script setup>
import { IdCard, ImageIcon, Settings2, UserRound } from '@lucide/vue'
import { ref, onMounted, onBeforeUnmount, useTemplateRef, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import api from '@/js/http/api.js'
import { getApiErrorMessage } from '@/js/http/apiError.js'
import { useToastStore } from '@/stores/toast'

import Photo from '@/components/photo/Photo.vue'
import BackgroundImage from './components/BackgroundImage.vue'
import Name from './components/Name.vue'
import Profile from './components/Profile.vue'
import Prompt from './components/Prompt.vue'
import Greeting from './components/Greeting.vue'
import Tags from './components/Tags.vue'
import VoiceId from './components/VoiceId.vue'
import TtsPreset from './components/TtsPreset.vue'
import IsPublic from './components/IsPublic.vue'
import Lore from './components/Lore.vue'
import Gender from './components/Gender.vue'
import ImagePrompt from './components/ImagePrompt.vue'

const router = useRouter()
const globalToast = useToastStore()
const route = useRoute()

// Track active timeouts to prevent memory leaks
const activeTimeouts = []
const safeSetTimeout = (fn, delay) => {
    const id = setTimeout(fn, delay)
    activeTimeouts.push(id)
    return id
}

onBeforeUnmount(() => {
    activeTimeouts.forEach(clearTimeout)
    stopPollingLoreStatus()
})

// Refs to grab data from child components (File uploads only)
const photoRef = useTemplateRef('photoRef')
const bgRef = useTemplateRef('bgRef')
const imagePromptRef = useTemplateRef('imagePromptRef')

// Data-driven state for textual fields
const character = ref({})
const originalLoreText = ref('')
let pollInterval = null

// Watch for lore text clearance on frontend to stop polling
watch(() => character.value?.lore_text, (newVal) => {
    if (!newVal) {
        stopPollingLoreStatus()
        if (character.value) {
            character.value.lore_status = 'pending'
            character.value.lore_error = ''
        }
    }
})

const startPollingLoreStatus = () => {
    if (pollInterval) return
    pollInterval = setInterval(async () => {
        try {
            const res = await api.get('/api/create/character/get_single/', {
                params: {
                    character_id: characterId.value,
                    only_status: 'true'
                }
            })
            const data = res.data
            if (data.result === true) {
                character.value.lore_status = data.data.lore_status
                character.value.lore_error = data.data.lore_error
                if (data.data.lore_status === 'success' || data.data.lore_status === 'failed') {
                    stopPollingLoreStatus()
                }
            } else {
                stopPollingLoreStatus()
            }
        } catch (error) {
            console.error('Error polling lore status:', error)
            stopPollingLoreStatus()
        }
    }, 2000)
}

const stopPollingLoreStatus = () => {
    if (pollInterval) {
        clearInterval(pollInterval)
        pollInterval = null
    }
}

// Loading State
const isFetching = ref(true)
const isSubmitting = ref(false)

const characterId = ref(route.params.character_id)
const initialPhoto = ref(null)

// Child components report through emit('toast', msg, isSuccess); all of it goes to the one global toast
const showToast = (msg, isSuccess = true) => {
    globalToast.show(msg, isSuccess ? 'success' : 'error', isSuccess ? 2000 : 3000)
}

onMounted(async () => {
    if (!characterId.value) {
        router.push('/404')
        return
    }

    try {
        const res = await api.get('/api/create/character/get_single/', {
            params: {
                character_id: characterId.value
            }
        })
        const data = res.data

        if (data.result === true) {
            const charData = data.data
            character.value = charData
            originalLoreText.value = charData.lore_text || ''
            initialPhoto.value = charData.photo

            if (bgRef.value) bgRef.value.previewUrl = charData.background_image

            if ((charData.lore_status === 'indexing' || charData.lore_status === 'pending') && charData.lore_text) {
                startPollingLoreStatus()
            }
        } else {
            showToast(data.msg || 'Failed to fetch character', false)
            safeSetTimeout(() => router.push('/404'), 1500)
        }
    } catch (error) {
        showToast(getApiErrorMessage(error, 'An error occurred fetching character'), false)
        safeSetTimeout(() => router.push('/404'), 1500)
    } finally {
        isFetching.value = false
    }
})

const submitCharacter = async () => {
    try {
        isSubmitting.value = true
        const { tts_preset, is_public, preview_image, photo, background_image, lore_status, lore_error, ...fields } = character.value
        const photoFile = photoRef.value?.getUploadFile()
        const bgFile = bgRef.value?.getUploadFile()
        const previewFile = imagePromptRef.value?.getPreviewFile()

        // Validation
        if (!fields.name) return showToast('Character Name is required', false)
        if (!fields.profile) return showToast('Profile Description is required', false)
        if (!photoFile && !initialPhoto.value) return showToast('Photo is required', false)

        // 统一组装 Payload 并注入 FormData
        const formData = new FormData()
        const payload = {
            character_id: characterId.value,
            photo: photoFile,
            background_image: bgFile,
            preview_image: previewFile,
            ...fields,
            ...tts_preset,
            is_public: is_public ? 'true' : 'false'
        }

        // 空字符串也要发送：作者清空了某一栏（如生图描述、背景资料），后端才知道要清空，否则会保留旧内容
        for (const [key, val] of Object.entries(payload)) {
            if (val !== undefined && val !== null) {
                formData.append(key, val)
            }
        }

        const res = await api.post('/api/create/character/update/', formData)
        const data = res.data

        if (data.result === true) {
            // 全局提示：跳转后仍然显示
            globalToast.show('Character updated successfully!')
            router.push('/')
        } else {
            showToast(data.msg || 'Update failed', false)
        }
    } catch (error) {
        showToast(getApiErrorMessage(error, 'Update failed. Please try again.'), false)
    } finally {
        isSubmitting.value = false
    }
}
</script>

<template>
    <div class="flex justify-center items-start min-h-screen p-4 sm:p-6 bg-base-200/30 pb-24">
        <!-- Skeleton loader while fetching data -->
        <div v-show="isFetching" class="flex flex-col gap-4 w-full max-w-5xl mt-8">
            <div class="skeleton h-32 w-full"></div>
            <div class="skeleton h-4 w-28"></div>
            <div class="skeleton h-4 w-full"></div>
            <div class="skeleton h-4 w-full"></div>
        </div>

        <div v-show="!isFetching"
            class="card bg-base-100 shadow-2xl w-full max-w-5xl border border-base-200/60 mt-4 sm:mt-8">

            <div class="card-body p-6 sm:p-10">
                <div class="border-b border-base-200 pb-4 mb-8">
                    <h2
                        class="text-3xl font-extrabold bg-clip-text text-transparent bg-gradient-to-r from-primary to-secondary">
                        Update AI Character
                    </h2>
                    <p class="text-base-content/60 mt-1">Modify your AI companion's personality and appearance.</p>
                </div>

                <div class="flex flex-col gap-8">
                    <!-- Row 1: Avatar (1/3) & Identity Details (2/3) -->
                    <div class="flex flex-col lg:flex-row gap-8 items-start">
                        <!-- Avatar Column (1/3) -->
                        <div class="w-full lg:w-1/3 flex flex-col gap-4 items-center">
                            <h3
                                class="text-lg font-bold flex items-center gap-2 w-full justify-center lg:justify-start">
                                <UserRound class="h-6 w-6 text-primary" />
                                Avatar Photo <span class="text-error">*</span>
                            </h3>
                            <Photo ref="photoRef" :photo="initialPhoto" @toast="showToast"></Photo>
                        </div>
                        <!-- Identity Details Column (2/3) -->
                        <div class="w-full lg:w-2/3 flex flex-col gap-4">
                            <h3 class="text-lg font-bold flex items-center gap-2">
                                <IdCard class="h-6 w-6 text-primary" />
                                Identity & Personality
                            </h3>
                            <Name v-model="character.name"></Name>
                            <Gender v-model="character.gender"></Gender>
                            <Profile v-model="character.profile"></Profile>
                        </div>
                    </div>

                    <!-- Divider -->
                    <div class="border-t border-base-200 my-2"></div>

                    <!-- Row 2: Cover Visual (1/3) & Configuration Details (2/3) -->
                    <div class="flex flex-col lg:flex-row gap-8 items-start">
                        <!-- Cover Visual Column (1/3) -->
                        <div class="w-full lg:w-1/3 flex flex-col gap-4 items-stretch">
                            <h3 class="text-lg font-bold flex items-center gap-2">
                                <ImageIcon class="h-6 w-6 text-primary" />
                                Background Image <span class="text-error">*</span>
                            </h3>
                            <BackgroundImage ref="bgRef" class="min-h-[525px] max-h-[525px]" @toast="showToast"></BackgroundImage>
                        </div>
                        <!-- Configuration Details Column (2/3) -->
                        <div class="w-full lg:w-2/3 flex flex-col gap-4">
                            <h3 class="text-lg font-bold flex items-center gap-2">
                                <Settings2 class="h-6 w-6 text-primary" />
                                Advanced Configuration
                            </h3>
                            <div
                                class="bg-base-200/40 rounded-box p-6 flex flex-col gap-5 border border-base-200 flex-1">
                                <Prompt v-model="character.prompt"></Prompt>
                                <ImagePrompt ref="imagePromptRef" v-model="character.image_prompt"
                                    :initialPreviewUrl="character.preview_image"
                                    @use-as-avatar="(url) => photoRef?.setPhotoFromBase64(url)"
                                    @use-as-background="(url) => bgRef?.setBackgroundFromBase64(url)"></ImagePrompt>
                                <Greeting v-model="character.greeting"></Greeting>
                                <div class="flex flex-col sm:flex-row gap-5">
                                    <Tags v-model="character.tags" class="flex-1"></Tags>
                                    <VoiceId v-model="character.voice_id" :ttsPreset="character.tts_preset"
                                        :greeting="character.greeting" class="flex-1"></VoiceId>
                                </div>
                                <IsPublic v-model="character.is_public"></IsPublic>
                                <TtsPreset v-model="character.tts_preset"></TtsPreset>
                            </div>
                        </div>
                    </div>

                    <!-- Divider -->
                    <div class="border-t border-base-200 my-2"></div>

                    <!-- Row 3: Character Lore (Full Width) -->
                    <div class="w-full">
                        <Lore v-model="character.lore_text" :status="character.lore_status"
                            :error="character.lore_error" @retry="submitCharacter"></Lore>
                    </div>

                    <!-- Actions -->
                    <div class="card-actions justify-end mt-6 pt-6 border-t border-base-200">
                        <button type="button" @click="router.push('/')"
                            class="btn btn-ghost hover:bg-base-200 transition-transform">Cancel</button>
                        <button type="button" @click="submitCharacter" :disabled="isSubmitting"
                            class="btn btn-primary px-8">
                            <span v-if="isSubmitting" class="loading loading-spinner loading-sm"></span>
                            Save Changes
                        </button>
                    </div>
                </div>
            </div>
        </div>

    </div>
</template>

<style scoped></style>
