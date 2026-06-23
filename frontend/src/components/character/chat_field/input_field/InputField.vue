<script setup>
import { ref, nextTick } from 'vue'
import streamApi from '@/js/http/streamApi.js'

const props = defineProps({
    friendId: {
        type: [Number, String],
        required: true
    }
})

const emit = defineEmits(['pushBackMessage', 'addToLastMessage', 'emotionChange', 'typingState'])

const inputText = ref('')
const isSending = ref(false)
const inputRef = ref(null)

const searchEnabled = ref(localStorage.getItem('ai_search_enabled') === 'true')

function toggleSearch() {
    searchEnabled.value = !searchEnabled.value
    localStorage.setItem('ai_search_enabled', searchEnabled.value)
}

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
    emit('typingState', true)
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
                message: text,
                search_enabled: searchEnabled.value
            },
            onmessage(json, isDone) {
                if (isDone) return
                if (json.content) {
                    // Stream chunk into the last assistant message
                    emit('addToLastMessage', json.content)
                } else if (json.meta) {
                    if (json.meta.message_type === 'image') {
                        // Image-type message: push as a new chat card rather than overwriting the text message placeholder
                        emit('pushBackMessage', {
                            role: 'assistant',
                            content: json.meta.output,
                            message_type: 'image',
                            time: json.meta.create_time
                        })
                    } else {
                        // Finalize the text message placeholder
                        emit('addToLastMessage', null, json.meta)
                    }
                } else if (json.type === 'emotion') {
                    // Bubble the emotion change up to the parent component
                    emit('emotionChange', json.value)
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
        emit('typingState', false)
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

        <!-- Search Toggle Button -->
        <button
            @click="toggleSearch"
            type="button"
            class="w-10 h-10 rounded-full flex items-center justify-center transition-all duration-200 shrink-0 border"
            :class="searchEnabled ? 'bg-primary border-primary text-primary-content hover:bg-primary/80 shadow-lg shadow-primary/30' : 'bg-white/5 border-white/10 text-white/50 hover:bg-white/10 hover:text-white/80'"
            title="Toggle Web Search">
            <svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="1.5" stroke="currentColor" class="w-5 h-5">
                <path stroke-linecap="round" stroke-linejoin="round" d="M12 21a9.004 9.004 0 0 0 8.716-6.747M12 21a9.004 9.004 0 0 1-8.716-6.747M12 21c2.485 0 4.5-4.03 4.5-9S14.485 3 12 3m0 18c-2.485 0-4.5-4.03-4.5-9S9.515 3 12 3m0 0a8.997 8.997 0 0 1 7.843 4.582M12 3a8.997 8.997 0 0 0-7.843 4.582m15.686 0A11.953 11.953 0 0 1 12 10.5c-2.998 0-5.74-1.1-7.843-2.918m15.686 0A8.959 8.959 0 0 1 21 12c0 .778-.099 1.533-.284 2.253m0 0A17.919 17.919 0 0 1 12 16.5c-3.162 0-6.133-.815-8.716-2.247m0 0A9.015 9.015 0 0 1 3 12c0-.778.099-1.533.284-2.253m0 0A17.919 17.919 0 0 0 12 10.5a17.918 17.918 0 0 0 8.716-2.253" />
            </svg>
        </button>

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
