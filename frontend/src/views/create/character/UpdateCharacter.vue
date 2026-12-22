<script setup>
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import api from '@/js/http/api.js'
import { useToastStore } from '@/stores/toast'
import CharacterForm from './components/CharacterForm.vue'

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

const character = ref({})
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

const isFetching = ref(true)
const isSubmitting = ref(false)

const characterId = ref(route.params.character_id)
const initialPhoto = ref(null)
const initialBackground = ref(null)

// Child components report through emit('toast', msg, isSuccess); all of it goes to the one global toast
const showToast = (msg, isSuccess = true) => {
    globalToast.show(msg, isSuccess ? 'success' : 'error', isSuccess ? 2000 : 3000)
}

onMounted(async () => {
    if (!characterId.value) {
        router.push('/404')
        return
    }

    let data
    try {
        const res = await api.get('/api/create/character/get_single/', {
            params: {
                character_id: characterId.value
            }
        })
        data = res.data
    } catch (error) {
        showToast(error.message, false)
        safeSetTimeout(() => router.push('/404'), 1500)
        return
    }

    if (data.result === true) {
        const charData = data.data
        character.value = charData
        initialPhoto.value = charData.photo
        initialBackground.value = charData.background_image
        isFetching.value = false

        if ((charData.lore_status === 'indexing' || charData.lore_status === 'pending') && charData.lore_text) {
            startPollingLoreStatus()
        }
    } else {
        showToast(data.msg || 'Failed to fetch character', false)
        safeSetTimeout(() => router.push('/404'), 1500)
    }
})

const submitCharacter = async ({ photoFile, bgFile, previewFile }) => {
    const { tts_preset, is_public, preview_image, photo, background_image, lore_status, lore_error, ...fields } = character.value

    if (!fields.name) return showToast('Character Name is required', false)
    if (!fields.profile) return showToast('Profile Description is required', false)
    if (!photoFile && !initialPhoto.value) return showToast('Photo is required', false)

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

    let data
    isSubmitting.value = true
    try {
        const res = await api.post('/api/create/character/update/', formData)
        data = res.data
    } catch (error) {
        showToast(error.message, false)
        return
    } finally {
        isSubmitting.value = false
    }

    if (data.result === true) {
        // 全局提示：跳转后仍然显示
        globalToast.show('Character updated successfully!')
        router.push('/')
    } else {
        showToast(data.msg || 'Update failed', false)
    }
}
</script>

<template>
    <div class="flex justify-center items-start min-h-screen p-4 sm:p-6 bg-base-200/30 pb-24">
        <!-- Skeleton loader while fetching data -->
        <div v-if="isFetching" class="flex flex-col gap-4 w-full max-w-5xl mt-8">
            <div class="skeleton h-32 w-full"></div>
            <div class="skeleton h-4 w-28"></div>
            <div class="skeleton h-4 w-full"></div>
            <div class="skeleton h-4 w-full"></div>
        </div>

        <CharacterForm
            v-else
            v-model="character"
            title="Update AI Character"
            subtitle="Modify your AI companion's personality and appearance."
            submit-label="Save Changes"
            :is-submitting="isSubmitting"
            :initial-photo="initialPhoto"
            :initial-background="initialBackground"
            :initial-preview-url="character.preview_image"
            :lore-status="character.lore_status"
            :lore-error="character.lore_error"
            @submit="submitCharacter"
            @cancel="router.push('/')"
            @toast="showToast"
        />
    </div>
</template>

<style scoped></style>
