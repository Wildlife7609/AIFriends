<script setup>
import { ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { useToastStore } from '@/stores/toast'
import { useFormErrors } from '@/composables/useFormErrors'
import {
    CHARACTER_ERROR_FIELDS,
    createCharacter,
    validateCharacterForm,
} from '@/modules/character.js'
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
const { fieldErrors, formError, clear, clearField, applyApiError, scrollToFirstError } = useFormErrors()

watch(() => character.value?.name, () => clearField('name'))
watch(() => character.value?.profile, () => clearField('profile'))
watch(() => character.value?.lore_text, () => clearField('lore_text'))

const submitCharacter = async (files) => {
    clear()
    const clientErrors = validateCharacterForm(character.value, files)
    if (Object.keys(clientErrors).length > 0) {
        fieldErrors.value = clientErrors
        await scrollToFirstError()
        return
    }

    isSubmitting.value = true
    try {
        await createCharacter(character.value, files)
    } catch (error) {
        const mapped = applyApiError(error, CHARACTER_ERROR_FIELDS)
        if (mapped) await scrollToFirstError()
        return
    } finally {
        isSubmitting.value = false
    }

    // 全局提示：跳转到个人空间后仍然显示
    globalToast.show('Character created successfully!')
    router.push(`/space/${userStore.id}`)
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
