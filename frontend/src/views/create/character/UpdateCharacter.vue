<script setup>
import { RotateCw, TriangleAlert } from '@lucide/vue'
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import api from '@/js/http/api.js'
import { useToastStore } from '@/stores/toast'
import { useFormErrors } from '@/composables/useFormErrors'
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
const { fieldErrors, formError, clear, clearField, setField, applyApiError, scrollToFirstError } = useFormErrors()

watch(() => character.value?.name, () => clearField('name'))
watch(() => character.value?.profile, () => clearField('profile'))

// Watch for lore text clearance on frontend to stop polling
watch(() => character.value?.lore_text, (newVal) => {
    clearField('lore_text')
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
const fetchError = ref('')
const isSubmitting = ref(false)

const characterId = ref(route.params.character_id)
const initialPhoto = ref(null)
const initialBackground = ref(null)

async function fetchCharacter() {
    if (!characterId.value) {
        router.push('/404')
        return
    }

    isFetching.value = true
    fetchError.value = ''

    let data
    try {
        const res = await api.get('/api/create/character/get_single/', {
            params: {
                character_id: characterId.value
            }
        })
        data = res.data
    } catch (error) {
        if (error.status === 404 || error.status === 403) {
            globalToast.show(error.message, 'error', 3000)
            safeSetTimeout(() => router.push('/404'), 1500)
        } else {
            isFetching.value = false
            fetchError.value = error.message
        }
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
        isFetching.value = false
        fetchError.value = data.msg || 'Failed to fetch character.'
    }
}

onMounted(fetchCharacter)

const submitCharacter = async ({ photoFile, bgFile, previewFile }) => {
    clear()
    const { tts_preset, is_public, preview_image, photo, background_image, lore_status, lore_error, ...fields } = character.value

    let hasClientError = false
    if (!fields.name?.trim()) {
        setField('name', 'Character Name is required.')
        hasClientError = true
    }
    if (!fields.profile?.trim()) {
        setField('profile', 'Profile Description is required.')
        hasClientError = true
    }
    if (!photoFile && !initialPhoto.value) {
        setField('photo', 'Avatar Photo is required.')
        hasClientError = true
    }
    if (hasClientError) {
        await scrollToFirstError()
        return
    }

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
        const mapped = applyApiError(error, ['name', 'profile', 'photo', 'background_image', 'lore_text'])
        if (mapped) await scrollToFirstError()
        return
    } finally {
        isSubmitting.value = false
    }

    if (data.result === true) {
        // 全局提示：跳转后仍然显示
        globalToast.show('Character updated successfully!')
        router.push('/')
    } else {
        formError.value = data.msg || 'Update failed.'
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

        <div v-else-if="fetchError" role="alert"
            class="card bg-base-100 shadow-xl w-full max-w-lg border border-base-200 mt-16">
            <div class="card-body items-center text-center gap-4">
                <TriangleAlert class="h-10 w-10 text-error" />
                <p class="text-base font-medium">{{ fetchError }}</p>
                <div class="card-actions">
                    <button type="button" class="btn btn-ghost" @click="router.push('/')">Back</button>
                    <button type="button" class="btn btn-primary gap-2" @click="fetchCharacter">
                        <RotateCw class="h-4 w-4" />
                        Retry
                    </button>
                </div>
            </div>
        </div>

        <CharacterForm v-else v-model="character" title="Update AI Character"
            subtitle="Modify your AI companion's personality and appearance." submit-label="Save Changes"
            :is-submitting="isSubmitting" :initial-photo="initialPhoto" :initial-background="initialBackground"
            :initial-preview-url="character.preview_image" :lore-status="character.lore_status"
            :lore-error="character.lore_error" :field-errors="fieldErrors" :form-error="formError"
            @clear-field="clearField" @submit="submitCharacter" @cancel="router.push('/')" />
    </div>
</template>

<style scoped></style>
