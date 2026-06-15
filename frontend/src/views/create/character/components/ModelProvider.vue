<script setup>
const modelValue = defineModel()
</script>

<template>
    <div class="form-control w-full">
        <label class="label mb-2">
            <span class="label-text font-bold">Model Provider</span>
            <span class="label-text-alt text-primary font-semibold">Required</span>
        </label>
        <select v-model="modelValue" class="select select-bordered w-full focus:select-primary transition-colors">
            <option value="gemini">Gemini (Google)</option>
            <option value="deepseek">DeepSeek (Alibaba Bailian)</option>
        </select>
    </div>
</template>

<style scoped></style>
