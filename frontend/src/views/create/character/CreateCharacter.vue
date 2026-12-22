<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { useToastStore } from '@/stores/toast'
import api from '@/js/http/api.js'
import CharacterForm from './components/CharacterForm.vue'

const router = useRouter()
const userStore = useUserStore()
const globalToast = useToastStore()

const character = ref({
    is_public: true,
    gender: 'female',
    lore_text: '',
    image_prompt: '',
    tts_preset: {}
})

const isSubmitting = ref(false)

// Child components report through emit('toast', msg, isSuccess); all of it goes to the one global toast
const showToast = (msg, isSuccess = true) => {
    globalToast.show(msg, isSuccess ? 'success' : 'error', isSuccess ? 2000 : 3000)
}

const submitCharacter = async ({ photoFile, bgFile, previewFile }) => {
    const { tts_preset, is_public, ...fields } = character.value

    if (!fields.name) return showToast('Character Name is required', false)
    if (!fields.profile) return showToast('Profile Description is required', false)
    if (!photoFile) return showToast('Avatar Photo is required', false)
    if (!bgFile) return showToast('Background Image is required', false)

    const formData = new FormData()
    const payload = {
        photo: photoFile,
        background_image: bgFile,
        preview_image: previewFile,
        ...fields,
        ...tts_preset,
        is_public: is_public ? 'true' : 'false'
    }

    for (const [key, val] of Object.entries(payload)) {
        if (val !== undefined && val !== null && val !== '') {
            formData.append(key, val)
        }
    }

    let data
    isSubmitting.value = true
    try {
        const res = await api.post('/api/create/character/create/', formData)
        data = res.data
    } catch (error) {
        showToast(error.message, false)
        return
    } finally {
        isSubmitting.value = false
    }

    if (data.result === true) {
        // 全局提示：跳转到个人空间后仍然显示
        globalToast.show('Character created successfully!')
        router.push(`/space/${userStore.id}`)
    } else {
        showToast(data.msg || 'Creation failed', false)
    }
}
</script>

<template>
    <div class="flex justify-center items-start min-h-screen p-4 sm:p-6 bg-base-200/30 pb-24">
        <CharacterForm
            v-model="character"
            title="Create AI Character"
            subtitle="Design a new AI companion with a unique personality and appearance."
            submit-label="Create Character"
            :is-submitting="isSubmitting"
            @submit="submitCharacter"
            @cancel="router.push('/')"
            @toast="showToast"
        />
    </div>
</template>

<style scoped></style>
