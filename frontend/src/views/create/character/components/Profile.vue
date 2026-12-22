<script setup>
const modelValue = defineModel()
defineProps({
    error: { type: String, default: '' },
})
</script>

<template>
    <div class="form-control w-full" :data-error-field="error ? 'true' : null">
        <label class="label mb-2 flex justify-between items-center">
            <span class="label-text font-bold">Public Profile / Description <span class="text-error">*</span></span>
            <span class="label-text-alt opacity-60" :class="{ 'text-error font-bold': (modelValue?.length || 0) >= 500 }">
                {{ modelValue?.length || 0 }} / 500
            </span>
        </label>
        <textarea v-model="modelValue" maxlength="500" :aria-invalid="!!error"
            class="textarea textarea-bordered w-full h-32 transition-colors"
            :class="error ? 'textarea-error' : 'focus:textarea-primary'"
            placeholder="Describe the character's public persona..."></textarea>
        <p v-if="error" role="alert" class="text-xs text-error mt-1">{{ error }}</p>
    </div>
</template>

<style scoped></style>