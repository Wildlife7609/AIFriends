<script setup>
import { ref, nextTick } from 'vue'
import streamApi from '@/js/http/streamApi.js'

const props = defineProps({
    friendId: {
        type: [Number, String],
        required: true
    }
})

const emit = defineEmits(['pushBackMessage', 'addToLastMessage'])

const inputText = ref('')
const isSending = ref(false)
const inputRef = ref(null)

function focus() {
    nextTick(() => inputRef.value?.focus())
}

function close() {
    inputText.value = ''
    isSending.value = false
}

const handleSend = async () => {
    const text = inputText.value.trim()
    if (!text || isSending.value) return

    isSending.value = true
    inputText.value = ''

    // 1. Push user message
    emit('pushBackMessage', {
        role: 'user',
        content: text,
        time: new Date().toISOString()
    })

    // 2. Push empty assistant placeholder (triggers typing dots)
    emit('pushBackMessage', {
        role: 'assistant',
        content: '',
        time: null
    })

    try {
        await streamApi('/api/friend/chat/', {
            method: 'POST',
            body: {
                friend_id: props.friendId,
                message: text
            },
            onmessage(json, isDone) {
                if (isDone) return
                if (json.content) {
                    // Stream chunk into the last assistant message
                    emit('addToLastMessage', json.content)
                } else if (json.meta) {
                    // Finalize: set the exact saved output and timestamp
                    emit('addToLastMessage', null, json.meta)
                }
            },
            onerror(err) {
                console.error(err)
                emit('addToLastMessage', '[Error getting response]')
            }
        })
    } catch (err) {
        console.error(err)
    } finally {
        isSending.value = false
        nextTick(() => inputRef.value?.focus())
    }
}

const handleKeydown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault()
        handleSend()
    }
}

defineExpose({ focus, close })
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
                :disabled="isSending"
                placeholder="Type a message..."
                rows="1"
                class="w-full resize-none rounded-2xl px-4 py-2.5 text-base leading-relaxed bg-white/10 border border-white/20 text-white placeholder-white/40 focus:outline-none focus:border-white/40 transition-all duration-200 max-h-32 overflow-y-auto backdrop-blur-sm"
                :class="{ 'opacity-50 cursor-not-allowed': isSending }"
                style="field-sizing: content;"
            />
        </div>

        <!-- Send button -->
        <button
            @click="handleSend"
            :disabled="isSending || !inputText.trim()"
            class="w-10 h-10 rounded-full flex items-center justify-center bg-primary hover:bg-primary/80 border-0 text-primary-content hover:scale-105 active:scale-95 transition-all duration-200 shrink-0 shadow-lg shadow-primary/40"
            :class="{ 'opacity-40 cursor-not-allowed': isSending || !inputText.trim() }"
            title="Send (Enter)">
            <span v-if="isSending" class="loading loading-spinner loading-sm"></span>
            <svg v-else xmlns="http://www.w3.org/2000/svg" class="h-5 w-5" viewBox="0 0 24 24" fill="currentColor">
                <path d="M3.478 2.405a.75.75 0 00-.926.94l2.432 7.905H13.5a.75.75 0 010 1.5H4.984l-2.432 7.905a.75.75 0 00.926.94 60.519 60.519 0 0018.445-8.986.75.75 0 000-1.218A60.517 60.517 0 003.478 2.405z" />
            </svg>
        </button>
    </div>
</template>

<style scoped></style>
