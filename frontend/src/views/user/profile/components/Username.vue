<script setup>
const username = defineModel({ default: '' })
defineProps({
    error: { type: String, default: '' },
})
</script>

<template>
    <fieldset class="fieldset p-0" :data-error-field="error ? 'true' : null">
        <legend class="fieldset-legend font-semibold text-base-content/80">Username</legend>
        <input v-model="username" type="text" autocomplete="username" placeholder="Enter your username"
            :aria-invalid="!!error"
            class="input input-bordered w-full"
            :class="error ? 'input-error' : 'input-primary'" />
        <p v-if="error" role="alert" class="text-xs text-error mt-1">{{ error }}</p>
    </fieldset>
</template>

<style scoped></style>