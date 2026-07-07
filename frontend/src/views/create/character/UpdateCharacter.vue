<script setup>
import { ref, onMounted, onBeforeUnmount, useTemplateRef, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import api from '@/js/http/api.js'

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

// Loading & Toast State
const isFetching = ref(true)
const isSubmitting = ref(false)
const showSuccessToast = ref(false)
const showErrorToast = ref(false)
const toastMessage = ref('')

const characterId = ref(route.params.character_id)

// Initial Photo/Bg state for binding
const initialPhoto = ref(null)

const showToast = (msg, isSuccess = true) => {
    toastMessage.value = msg
    if (isSuccess) {
        showSuccessToast.value = true
        showErrorToast.value = false
        safeSetTimeout(() => showSuccessToast.value = false, 2000)
    } else {
        showErrorToast.value = true
        showSuccessToast.value = false
        safeSetTimeout(() => showErrorToast.value = false, 3000)
    }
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
            // Pre-fill all fields beautifully using data-driven approach
            character.value = charData
            originalLoreText.value = charData.lore_text || ''

            // Photos
            initialPhoto.value = charData.photo
            // Background image needs special handling since it doesn't use props currently
            if (bgRef.value) bgRef.value.previewUrl = charData.background_image

            if ((charData.lore_status === 'indexing' || charData.lore_status === 'pending') && charData.lore_text) {
                startPollingLoreStatus()
            }
        } else {
            showToast(data.msg || 'Failed to fetch character', false)
            safeSetTimeout(() => router.push('/404'), 1500)
        }
    } catch (error) {
        showToast(error.message || 'An error occurred fetching character', false)
        safeSetTimeout(() => router.push('/404'), 1500)
    } finally {
        isFetching.value = false
    }
})

const submitCharacter = async () => {
    try {
        isSubmitting.value = true

        const { name, profile, prompt, image_prompt, greeting, tags, voice_id: voiceId, model_provider: modelProvider, is_public: isPublic, lore_text: loreText, gender, tts_preset: ttsPreset } = character.value

        const photoFile = photoRef.value?.getUploadFile()
        const bgFile = bgRef.value?.getUploadFile()
        const previewFile = imagePromptRef.value?.getPreviewFile()

        // Validation
        if (!name) {
            showToast('Character Name is required', false)
            return
        }
        if (!profile) {
            showToast('Profile Description is required', false)
            return
        }
        if (!photoFile && !initialPhoto.value) {
            showToast('Photo is required', false)
            return
        }

        const formData = new FormData()
        formData.append('character_id', characterId.value)
        formData.append('name', name)
        formData.append('profile', profile)

        // Only append files if they selected new ones
        if (photoFile) formData.append('photo', photoFile)
        if (bgFile) formData.append('background_image', bgFile)
        if (previewFile) formData.append('preview_image', previewFile)

        if (prompt) formData.append('prompt', prompt)
        if (image_prompt) formData.append('image_prompt', image_prompt)
        if (greeting) formData.append('greeting', greeting)
        if (loreText !== undefined) formData.append('lore_text', loreText)
        if (tags) formData.append('tags', tags)
        if (voiceId) formData.append('voice_id', voiceId)
        if (gender) formData.append('gender', gender)
        formData.append('model_provider', modelProvider || 'gemini')
        // Append tts_preset fields individually
        if (ttsPreset) {
            for (const key of ['style', 'pace', 'accent']) {
                formData.append(key, ttsPreset[key] || '')
            }
        }

        formData.append('is_public', isPublic ? 'true' : 'false')

        const res = await api.post('/api/create/character/update/', formData)
        const data = res.data

        if (data.result === true) {
            showToast('Character updated successfully!', true)
            // If the lore was updated, we could start polling if they stay on page,
            // but since we are redirecting, we just let it redirect.
            safeSetTimeout(() => {
                router.push('/')
            }, 1000)
        } else {
            showToast(data.msg || 'Update failed', false)
        }
    } catch (error) {
        showToast(error.message || 'An error occurred', false)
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
            class="card bg-base-100 shadow-2xl shadow-base-300/50 w-full max-w-5xl border border-base-200/60 mt-4 sm:mt-8 transition-shadow">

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
                                <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 text-primary" viewBox="0 0 20 20"
                                    fill="currentColor">
                                    <path fill-rule="evenodd" d="M10 9a3 3 0 100-6 3 3 0 000 6zm-7 9a7 7 0 1114 0H3z"
                                        clip-rule="evenodd" />
                                </svg>
                                Avatar Photo <span class="text-error">*</span>
                            </h3>
                            <Photo ref="photoRef" :photo="initialPhoto"></Photo>
                        </div>
                        <!-- Identity Details Column (2/3) -->
                        <div class="w-full lg:w-2/3 flex flex-col gap-4">
                            <h3 class="text-lg font-bold flex items-center gap-2">
                                <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 text-primary" viewBox="0 0 20 20"
                                    fill="currentColor">
                                    <path
                                        d="M10.894 2.553a1 1 0 00-1.788 0l-7 14a1 1 0 001.169 1.409l5-1.429A1 1 0 009 15.571V11a1 1 0 112 0v4.571a1 1 0 00.725.962l5 1.428a1 1 0 001.17-1.408l-7-14z" />
                                </svg>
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
                                <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 text-primary" viewBox="0 0 20 20"
                                    fill="currentColor">
                                    <path fill-rule="evenodd"
                                        d="M4 3a2 2 0 00-2 2v10a2 2 0 002 2h12a2 2 0 002-2V5a2 2 0 00-2-2H4zm12 12H4l4-8 3 6 2-4 3 6z"
                                        clip-rule="evenodd" />
                                </svg>
                                Background Image <span class="text-error">*</span>
                            </h3>
                            <BackgroundImage ref="bgRef" class="min-h-[525px] max-h-[525px]"></BackgroundImage>
                        </div>
                        <!-- Configuration Details Column (2/3) -->
                        <div class="w-full lg:w-2/3 flex flex-col gap-4">
                            <h3 class="text-lg font-bold flex items-center gap-2">
                                <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5 text-primary" viewBox="0 0 20 20"
                                    fill="currentColor">
                                    <path fill-rule="evenodd"
                                        d="M11.49 3.17c-.38-1.56-2.6-1.56-2.98 0a1.532 1.532 0 01-2.286.948c-1.372-.836-2.942.734-2.106 2.106.54.886.061 2.042-.947 2.287-1.561.379-1.561 2.6 0 2.978a1.532 1.532 0 01.947 2.287c-.836 1.372.734 2.942 2.106 2.106a1.532 1.532 0 012.287.947c.379 1.561 2.6 1.561 2.978 0a1.533 1.533 0 012.287-.947c1.372.836 2.942-.734 2.106-2.106a1.533 1.533 0 01.947-2.287c1.561-.379 1.561-2.6 0-2.978a1.532 1.532 0 01-.947-2.287c.836-1.372-.734-2.942-2.106-2.106a1.532 1.532 0 01-2.287-.947zM10 13a3 3 0 100-6 3 3 0 000 6z"
                                        clip-rule="evenodd" />
                                </svg>
                                Advanced Configuration
                            </h3>
                            <div
                                class="bg-base-200/40 rounded-2xl p-6 flex flex-col gap-5 border border-base-200 shadow-sm flex-1">
                                <Prompt v-model="character.prompt"></Prompt>
                                <ImagePrompt 
                                    ref="imagePromptRef"
                                    v-model="character.image_prompt"
                                    :initialPreviewUrl="character.preview_image"
                                    @use-as-avatar="(url) => photoRef?.setPhotoFromBase64(url)"
                                    @use-as-background="(url) => bgRef?.setBackgroundFromBase64(url)"
                                ></ImagePrompt>
                                <Greeting v-model="character.greeting"></Greeting>
                                <div class="flex flex-col sm:flex-row gap-5">
                                    <Tags v-model="character.tags" class="flex-1"></Tags>
                                    <VoiceId v-model="character.voice_id" :ttsPreset="character.tts_preset" :greeting="character.greeting" class="flex-1"></VoiceId>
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
                        <button @click="$router.push('/')"
                            class="btn btn-ghost hover:bg-base-200 transition-transform">Cancel</button>
                        <button @click="submitCharacter" :disabled="isSubmitting"
                            class="btn btn-primary px-8 shadow-lg shadow-primary/30 hover:scale-[1.02] transition-transform">
                            <span v-if="isSubmitting" class="loading loading-spinner loading-sm"></span>
                            Save Changes
                        </button>
                    </div>
                </div>
            </div>
        </div>

        <!-- Beautiful DaisyUI Toast Notification -->
        <div v-if="showSuccessToast || showErrorToast"
            class="toast toast-top mt-16 z-50 transition-all duration-300 transform left-1/2 -translate-x-1/2"
            :class="[showSuccessToast || showErrorToast ? 'translate-y-0 opacity-100' : '-translate-y-10 opacity-0']">
            <div
                :class="['alert shadow-2xl flex items-center gap-3 px-6 py-4 rounded-full', showSuccessToast ? 'alert-success text-success-content' : 'alert-error text-error-content']">
                <!-- Success Icon -->
                <svg v-if="showSuccessToast" xmlns="http://www.w3.org/2000/svg" class="stroke-current shrink-0 h-6 w-6"
                    fill="none" viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                        d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
                </svg>
                <!-- Error Icon -->
                <svg v-else xmlns="http://www.w3.org/2000/svg" class="stroke-current shrink-0 h-6 w-6" fill="none"
                    viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                        d="M10 14l2-2m0 0l2-2m-2 2l-2-2m2 2l2 2m7-2a9 9 0 11-18 0 9 9 0 0118 0z" />
                </svg>
                <span class="font-bold text-sm">{{ toastMessage }}</span>
            </div>
        </div>
    </div>
</template>

<style scoped></style>
