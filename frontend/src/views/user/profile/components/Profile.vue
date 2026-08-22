<script setup>
const profile = defineModel({ default: '' })
</script>

<template>
    <fieldset class="fieldset p-0">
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
            class="textarea textarea-bordered textarea-primary w-full h-32 leading-relaxed resize-none"></textarea>
    </fieldset>
</template>

<style scoped></style>