<script setup>
const profile = defineModel({ default: '' })
</script>

<template>
    <div class="form-control w-full">
        <label class="label justify-between items-end">
            <span class="label-text font-semibold text-base-content/80">Bio</span>
            <span class="label-text-alt text-xs text-base-content/50">
                <span :class="{ 'text-error font-bold': (profile?.length || 0) >= 500 }">
                    {{ profile?.length || 0 }}
                </span>
                / 500
            </span>
        </label>
        <textarea v-model="profile" maxlength="500" placeholder="Tell us about yourself..."
            class="textarea textarea-bordered textarea-primary w-full h-32 bg-base-100/50 focus:bg-base-100 shadow-sm focus:shadow-md transition-shadow leading-relaxed resize-none"></textarea>
    </div>
</template>

<style scoped></style>