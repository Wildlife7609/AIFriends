<script setup>
import { ChevronDown, Drama } from '@lucide/vue'
import { watch } from 'vue'

const modelValue = defineModel({
    type: Object,
    default: () => ({})
})

watch(() => modelValue.value, (newVal) => {
    if (!newVal) {
        modelValue.value = {}
    }
}, { immediate: true })
</script>

<template>
    <details class="group w-full rounded-box border border-base-200 bg-base-100 overflow-hidden">
        <summary
            class="flex items-center justify-between cursor-pointer px-4 py-3 select-none hover:bg-base-200/50 transition-colors">
            <span class="flex items-center gap-2 text-sm font-semibold text-base-content">
                <Drama class="w-4 h-4 text-primary" />
                TTS Voice Style
                <span class="badge badge-xs badge-ghost">Optional</span>
                <span class="text-xs font-normal text-base-content/50">Gemini Voice Style Settings</span>
            </span>
            <ChevronDown class="h-4 w-4 text-base-content/40 transition-transform duration-200 group-open:rotate-180" />
        </summary>

        <div class="px-4 pb-4 pt-2 flex flex-col gap-3 border-t border-base-200 bg-base-200/20">
            <!-- Style -->
            <div class="flex flex-col gap-1">
                <span class="text-xs font-semibold text-base-content/70">Style</span>
                <input v-model="modelValue.style" type="text"
                    placeholder="e.g. Natural conversation, warm and expressive"
                    class="input input-bordered input-sm text-xs focus:input-primary transition-all w-full" />
            </div>

            <!-- Pace / Accent -->
            <div class="grid grid-cols-2 gap-3">
                <div class="flex flex-col gap-1">
                    <span class="text-xs font-semibold text-base-content/70">Pace</span>
                    <input v-model="modelValue.pace" type="text"
                        placeholder="e.g. very slow, slow, fast, very fast"
                        class="input input-bordered input-sm text-xs focus:input-primary transition-all w-full" />
                </div>
                <div class="flex flex-col gap-1">
                    <span class="text-xs font-semibold text-base-content/70">Accent</span>
                    <input v-model="modelValue.accent" type="text"
                        placeholder="e.g. American, British..."
                        class="input input-bordered input-sm text-xs focus:input-primary transition-all w-full" />
                </div>
            </div>
        </div>
    </details>
</template>

<style scoped>
details>summary::-webkit-details-marker {
    display: none;
}
</style>
