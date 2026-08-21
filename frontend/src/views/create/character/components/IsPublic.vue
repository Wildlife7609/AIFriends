<script setup>
const modelValue = defineModel({ default: true })
</script>

<template>
    <div class="form-control w-max mt-2">
        <label class="label cursor-pointer flex items-center gap-4 hover:opacity-85 transition-opacity">
            <div class="flex flex-col">
                <span class="label-text font-bold">Public Character</span>
                <span class="label-text-alt text-base-content/60">Allow others to chat with this character</span>
            </div>
            <input v-model="modelValue" type="checkbox" class="toggle toggle-primary" />
        </label>
    </div>
</template>

<style scoped></style>
