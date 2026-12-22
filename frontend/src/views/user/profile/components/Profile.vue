<script setup>
const profile = defineModel({ default: '' })
defineProps({
    error: { type: String, default: '' },
})
</script>

<template>
    <fieldset class="fieldset p-0" :data-error-field="error ? 'true' : null">
        <div class="flex justify-between items-end w-full">
            <legend class="fieldset-legend font-semibold text-base-content/80">Bio</legend>
            <span class="text-xs text-base-content/50">
                <span :class="{ 'text-error font-bold': (profile?.length || 0) >= 500 }">
                    {{ profile?.length || 0 }}
                </span>
                / 500
            </span>
        </div>
        <textarea v-model="profile" maxlength="500" placeholder="Tell us about yourself..."
            :aria-invalid="!!error"
            class="textarea textarea-bordered w-full h-32 leading-relaxed resize-none"
            :class="error ? 'textarea-error' : 'textarea-primary'"></textarea>
        <p v-if="error" role="alert" class="text-xs text-error mt-1">{{ error }}</p>
    </fieldset>
</template>

<style scoped></style>