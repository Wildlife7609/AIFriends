<script setup>
const props = defineProps({
    modelValue: {
        type: Object,
        default: () => ({})
    }
})
const emit = defineEmits(['update:modelValue'])

function update(field, value) {
    emit('update:modelValue', { ...(props.modelValue || {}), [field]: value })
}
</script>

<template>
    <details class="group w-full rounded-xl border border-base-200 bg-base-100 overflow-hidden shadow-sm">
        <summary class="flex items-center justify-between cursor-pointer px-4 py-3 select-none hover:bg-base-200/50 transition-colors">
            <span class="flex items-center gap-2 text-sm font-semibold text-base-content">
                🎭 TTS Voice Style
                <span class="badge badge-xs badge-ghost">Optional</span>
                <span class="text-xs font-normal text-base-content/50">Gemini 语音风格配置</span>
            </span>
            <svg
                class="h-4 w-4 text-base-content/40 transition-transform duration-200 group-open:rotate-180"
                xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor"
            >
                <path fill-rule="evenodd" d="M5.23 7.21a.75.75 0 011.06.02L10 11.168l3.71-3.938a.75.75 0 111.08 1.04l-4.25 4.5a.75.75 0 01-1.08 0l-4.25-4.5a.75.75 0 01.02-1.06z" clip-rule="evenodd" />
            </svg>
        </summary>

        <div class="px-4 pb-4 pt-2 flex flex-col gap-3 border-t border-base-200 bg-base-200/20">
            <!-- Scene -->
            <div class="flex flex-col gap-1">
                <span class="text-xs font-semibold text-base-content/70">Scene / 场景</span>
                <textarea
                    :value="modelValue?.scene || ''"
                    @input="update('scene', $event.target.value)"
                    placeholder="e.g. A quiet, intimate space late at night..."
                    class="textarea textarea-bordered textarea-sm rounded-xl text-xs resize-none h-14 focus:textarea-primary transition-all w-full"
                ></textarea>
            </div>

            <!-- Style -->
            <div class="flex flex-col gap-1">
                <span class="text-xs font-semibold text-base-content/70">Style / 表达风格</span>
                <input
                    :value="modelValue?.style || ''"
                    @input="update('style', $event.target.value)"
                    type="text"
                    placeholder="e.g. Natural conversation, warm and expressive"
                    class="input input-bordered input-sm rounded-xl text-xs focus:input-primary transition-all w-full"
                />
            </div>

            <!-- Pace / Accent -->
            <div class="grid grid-cols-2 gap-3">
                <div class="flex flex-col gap-1">
                    <span class="text-xs font-semibold text-base-content/70">Pace / 语速</span>
                    <select
                        :value="modelValue?.pace || ''"
                        @change="update('pace', $event.target.value)"
                        class="select select-bordered select-sm rounded-xl text-xs focus:select-primary transition-all w-full"
                    >
                        <option value="">Default</option>
                        <option value="slow">Slow 慢</option>
                        <option value="normal">Normal 正常</option>
                        <option value="fast">Fast 快</option>
                    </select>
                </div>
                <div class="flex flex-col gap-1">
                    <span class="text-xs font-semibold text-base-content/70">Accent / 口音</span>
                    <input
                        :value="modelValue?.accent || ''"
                        @input="update('accent', $event.target.value)"
                        type="text"
                        placeholder="e.g. American, British..."
                        class="input input-bordered input-sm rounded-xl text-xs focus:input-primary transition-all w-full"
                    />
                </div>
            </div>

            <!-- Breathiness / Vocal Texture -->
            <div class="grid grid-cols-2 gap-3">
                <div class="flex flex-col gap-1">
                    <span class="text-xs font-semibold text-base-content/70">Breathiness / 气息感</span>
                    <select
                        :value="modelValue?.breathiness || ''"
                        @change="update('breathiness', $event.target.value)"
                        class="select select-bordered select-sm rounded-xl text-xs focus:select-primary transition-all w-full"
                    >
                        <option value="">Default</option>
                        <option value="none">None 无</option>
                        <option value="normal">Normal 正常</option>
                        <option value="breathy">Breathy 气息感强</option>
                    </select>
                </div>
                <div class="flex flex-col gap-1">
                    <span class="text-xs font-semibold text-base-content/70">Vocal Texture / 音色质感</span>
                    <select
                        :value="modelValue?.vocal_texture || ''"
                        @change="update('vocal_texture', $event.target.value)"
                        class="select select-bordered select-sm rounded-xl text-xs focus:select-primary transition-all w-full"
                    >
                        <option value="">Default</option>
                        <option value="clear">Clear 清澈</option>
                        <option value="warm">Warm 温暖</option>
                        <option value="raspy">Raspy 沙哑</option>
                        <option value="smooth">Smooth 圆润</option>
                    </select>
                </div>
            </div>

            <!-- Emotional Arc -->
            <div class="flex flex-col gap-1">
                <span class="text-xs font-semibold text-base-content/70">Emotional Arc / 情绪弧度</span>
                <input
                    :value="modelValue?.emotional_arc || ''"
                    @input="update('emotional_arc', $event.target.value)"
                    type="text"
                    placeholder="e.g. starts calm, ends warmer"
                    class="input input-bordered input-sm rounded-xl text-xs focus:input-primary transition-all w-full"
                />
            </div>
        </div>
    </details>
</template>

<style scoped>
details > summary::-webkit-details-marker {
    display: none;
}
</style>
