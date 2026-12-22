<script setup>
import { ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { useToastStore } from '@/stores/toast'
import { useFormErrors } from '@/composables/useFormErrors'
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
const { fieldErrors, formError, clear, clearField, setField, applyApiError, scrollToFirstError } = useFormErrors()

watch(() => character.value?.name, () => clearField('name'))
watch(() => character.value?.profile, () => clearField('profile'))
watch(() => character.value?.lore_text, () => clearField('lore_text'))

const submitCharacter = async ({ photoFile, bgFile, previewFile }) => {
    clear()
    const { tts_preset, is_public, ...fields } = character.value

    let hasClientError = false
    if (!fields.name?.trim()) {
        setField('name', 'Character Name is required.')
        hasClientError = true
    }
    if (!fields.profile?.trim()) {
        setField('profile', 'Profile Description is required.')
        hasClientError = true
    }
    if (!photoFile) {
        setField('photo', 'Avatar Photo is required.')
        hasClientError = true
    }
    if (!bgFile) {
        setField('background_image', 'Background Image is required.')
        hasClientError = true
    }
    if (hasClientError) {
        await scrollToFirstError()
        return
    }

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
        const mapped = applyApiError(error, ['name', 'profile', 'photo', 'background_image', 'lore_text'])
        if (mapped) await scrollToFirstError()
        return
    } finally {
        isSubmitting.value = false
    }

    if (data.result === true) {
        // 全局提示：跳转到个人空间后仍然显示
        globalToast.show('Character created successfully!')
        router.push(`/space/${userStore.id}`)
    } else {
        formError.value = data.msg || 'Creation failed.'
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
            :field-errors="fieldErrors"
            :form-error="formError"
            @clear-field="clearField"
            @submit="submitCharacter"
            @cancel="router.push('/')"
        />
    </div>
</template>

<style scoped></style>
