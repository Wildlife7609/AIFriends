<script setup>
import { ref, onMounted, watch, nextTick } from 'vue'

const props = defineProps({
    disabled: {
        type: Boolean,
        default: false
    },
    placeholder: {
        type: String,
        default: 'Type a message...'
    }
})

const emit = defineEmits(['send', 'voice'])

const inputText = ref('')
const inputRef = ref(null)

onMounted(() => {
    // Focus the input field after modal entry transition finishes
    setTimeout(() => {
        inputRef.value?.focus()
    }, 300)
})

// Auto-refocus the input field when it transitions from disabled back to enabled
watch(
    () => props.disabled,
    (newVal) => {
        if (!newVal) {
            nextTick(() => {
                inputRef.value?.focus()
            })
        }
    }
)

const handleSend = () => {
    const text = inputText.value.trim()
    if (!text || props.disabled) return
    emit('send', text)
    inputText.value = ''
}

const handleKeydown = (e) => {
    // Send on Enter, newline on Shift+Enter
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault()
        handleSend()
    }
}
</script>

<template>
    <div class="flex items-center gap-3 px-4 py-3 bg-black/50 backdrop-blur-md border-t border-white/10">
        <!-- Text area -->
        <div class="flex-1 relative">
            <textarea
                ref="inputRef"
                autofocus
                v-model="inputText"
                @keydown="handleKeydown"
                :disabled="disabled"
                :placeholder="placeholder"
                rows="1"
                class="w-full resize-none rounded-2xl px-4 py-2.5 text-base leading-relaxed bg-white/10 border border-white/20 text-white placeholder-white/40 focus:outline-none focus:border-white/40 transition-all duration-200 max-h-32 overflow-y-auto backdrop-blur-sm"
                :class="{ 'opacity-50 cursor-not-allowed': disabled }"
                style="field-sizing: content;"
            />
        </div>

        <!-- Voice button -->
        <button
            @click="emit('voice')"
            :disabled="disabled"
            class="w-10 h-10 rounded-full flex items-center justify-center bg-white/10 hover:bg-white/20 border border-white/20 text-white hover:scale-105 active:scale-95 transition-all duration-200 shrink-0"
            :class="{ 'opacity-50 cursor-not-allowed': disabled }"
            title="Voice input">
            <svg xmlns="http://www.w3.org/2000/svg" class="h-5 w-5" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 11a7 7 0 01-7 7m0 0a7 7 0 01-7-7m7 7v4m0 0H8m4 0h4m-4-8a3 3 0 01-3-3V5a3 3 0 116 0v6a3 3 0 01-3 3z" />
            </svg>
        </button>

        <!-- Send button -->
        <button
            @click="handleSend"
            :disabled="disabled || !inputText.trim()"
            class="w-10 h-10 rounded-full flex items-center justify-center bg-primary hover:bg-primary/80 border-0 text-primary-content hover:scale-105 active:scale-95 transition-all duration-200 shrink-0 shadow-lg shadow-primary/40"
            :class="{ 'opacity-40 cursor-not-allowed': disabled || !inputText.trim() }"
            title="Send (Enter)">
            <span v-if="disabled" class="loading loading-spinner loading-sm"></span>
            <svg v-else xmlns="http://www.w3.org/2000/svg" class="h-5 w-5" viewBox="0 0 24 24" fill="currentColor">
                <path d="M3.478 2.405a.75.75 0 00-.926.94l2.432 7.905H13.5a.75.75 0 010 1.5H4.984l-2.432 7.905a.75.75 0 00.926.94 60.519 60.519 0 0018.445-8.986.75.75 0 000-1.218A60.517 60.517 0 003.478 2.405z" />
            </svg>
        </button>
    </div>
</template>

<style scoped></style>
