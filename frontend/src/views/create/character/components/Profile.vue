<script setup>
const modelValue = defineModel()
</script>

<template>
    <div class="form-control w-full">
        <label class="label mb-2 flex justify-between items-center">
            <span class="label-text font-bold">Public Profile / Description <span class="text-error">*</span></span>
            <span class="label-text-alt opacity-60" :class="{ 'text-error font-bold': (modelValue?.length || 0) >= 500 }">
                {{ modelValue?.length || 0 }} / 500
            </span>
        </label>
        <textarea v-model="modelValue" maxlength="500" class="textarea textarea-bordered w-full h-32 rounded-xl focus:textarea-primary transition-colors" placeholder="Describe the character's public persona..."></textarea>
    </div>
</template>

<style scoped></style>