<script setup>
const modelValue = defineModel()
defineProps({
    error: { type: String, default: '' },
})
</script>

<template>
    <div class="form-control w-full" :data-error-field="error ? 'true' : null">
        <label class="label mb-2">
            <span class="label-text font-bold">Character Name <span class="text-error">*</span></span>
        </label>
        <input v-model="modelValue" type="text" placeholder="e.g. Alice" :aria-invalid="!!error"
            class="input input-bordered w-full transition-colors"
            :class="error ? 'input-error' : 'focus:input-primary'" />
        <p v-if="error" role="alert" class="text-xs text-error mt-1">{{ error }}</p>
    </div>
</template>

<style scoped></style>