<script setup>
import { ref, nextTick, watch } from 'vue'
import { marked } from 'marked'
import CharacterPhotoField from './character_photo_field/CharacterPhotoField.vue'
import InputField from './input_field/InputField.vue'

const props = defineProps({
    friend: {
        type: Object,
        required: true   // { friend_id, character: { id, name, photo, background_image, greeting, ... }, ... }
    },
    messages: {
        type: Array,
        default: () => []   // [{ id, user_message, output, create_time }]
    },
    isTyping: {
        type: Boolean,
        default: false
    }
})

const emit = defineEmits(['send'])

const messagesContainerRef = ref(null)

// Auto-scroll to bottom when messages change or typing indicator appears
watch(
    () => [props.messages.length, props.isTyping],
    async () => {
        await nextTick()
        if (messagesContainerRef.value) {
            messagesContainerRef.value.scrollTo({
                top: messagesContainerRef.value.scrollHeight,
                behavior: 'smooth'
            })
        }
    }
)

const handleSend = (text) => {
    emit('send', text)
}

const formatTime = (dateStr) => {
    if (!dateStr) return ''
    const d = new Date(dateStr)
    return d.toLocaleTimeString([], { 
        hour: '2-digit', 
        minute: '2-digit', 
        timeZone: 'America/Los_Angeles' 
    })
}

const renderMarkdown = (text) => {
    if (!text) return ''
    return marked.parse(text)
}
</script>

<template>
    <div class="flex flex-col h-full relative overflow-hidden bg-base-200/30">

        <!-- Background Image -->
        <div class="absolute inset-0 z-0 pointer-events-none">
            <img v-if="friend.character.background_image"
                :src="friend.character.background_image"
                alt="bg"
                class="w-full h-full object-cover scale-105" />
            <div v-else class="w-full h-full bg-gradient-to-br from-primary/60 to-secondary/60"></div>
            <!-- Dark overlay so text is always readable -->
            <div class="absolute inset-0 bg-black/45"></div>
        </div>

        <!-- Header: compact horizontal strip -->
        <div class="relative z-10 flex items-center gap-3 pl-4 pr-14 py-3 bg-black/50 backdrop-blur-md border-b border-white/10 shadow-sm">
            <!-- Character avatar -->
            <div class="avatar shrink-0 relative">
                <div class="w-16 h-16 rounded-full overflow-hidden ring-2 ring-white/30 shadow-lg bg-base-300">
                    <img v-if="friend.character.photo" :src="friend.character.photo" class="object-cover w-full h-full" />
                    <span v-else class="flex items-center justify-center w-full h-full text-2xl font-black text-primary">
                        {{ friend.character.name?.charAt(0) }}
                    </span>
                </div>
                <!-- Online / typing indicator -->
                <span class="absolute bottom-0 right-0 flex h-3.5 w-3.5">
                    <span v-if="isTyping"
                        class="animate-ping absolute inline-flex h-full w-full rounded-full bg-primary opacity-75"></span>
                    <span class="relative inline-flex rounded-full h-3.5 w-3.5 border-2 border-black/50"
                        :class="isTyping ? 'bg-primary' : 'bg-success'"></span>
                </span>
            </div>
            <!-- Name + status -->
            <div class="flex flex-col min-w-0">
                <span class="text-white font-bold text-xl leading-tight truncate">{{ friend.character.name }}</span>
                <span class="text-sm text-white/50 mt-1">
                    <span v-if="isTyping" class="text-primary/90 animate-pulse">typing...</span>
                    <span v-else>Online</span>
                </span>
            </div>
        </div>

        <!-- Messages -->
        <div ref="messagesContainerRef" class="relative z-10 flex-1 overflow-y-auto px-4 py-6 space-y-4 scroll-smooth">

            <!-- Greeting bubble -->
            <div v-if="friend.character.greeting && messages.length === 0" class="flex items-end gap-2">
                <div class="avatar shrink-0">
                    <div class="w-12 h-12 rounded-full bg-base-300 overflow-hidden ring-2 ring-white/20">
                        <img v-if="friend.character.photo" :src="friend.character.photo" class="object-cover w-full h-full" />
                        <span v-else class="flex items-center justify-center w-full h-full text-lg font-black text-primary">{{ friend.character.name?.charAt(0) }}</span>
                    </div>
                </div>
                <div class="max-w-[85%]">
                    <div class="bg-white/15 backdrop-blur-md text-white rounded-2xl rounded-bl-sm px-4 py-2.5 text-base leading-relaxed shadow-md border border-white/10 markdown-content" v-html="renderMarkdown(friend.character.greeting)">
                    </div>
                </div>
            </div>

            <!-- Message history -->
            <template v-for="msg in messages" :key="msg.id">
                <!-- User message -->
                <div class="flex items-end gap-2 flex-row-reverse">
                    <div class="max-w-[85%]">
                        <div class="bg-primary/90 text-primary-content rounded-2xl rounded-br-sm px-4 py-2.5 text-base leading-relaxed shadow-md whitespace-pre-wrap">
                            {{ msg.user_message }}
                        </div>
                        <p class="text-xs text-white/30 mt-1 mr-1 text-right">{{ formatTime(msg.create_time) }}</p>
                    </div>
                </div>

                <!-- Character message -->
                <div v-if="msg.output" class="flex items-end gap-2">
                    <div class="avatar shrink-0">
                        <div class="w-12 h-12 rounded-full bg-base-300 overflow-hidden ring-2 ring-white/20">
                            <img v-if="friend.character.photo" :src="friend.character.photo" class="object-cover w-full h-full" />
                            <span v-else class="flex items-center justify-center w-full h-full text-lg font-black text-primary">{{ friend.character.name?.charAt(0) }}</span>
                        </div>
                    </div>
                    <div class="max-w-[85%]">
                        <div class="bg-white/15 backdrop-blur-md text-white rounded-2xl rounded-bl-sm px-4 py-2.5 text-base leading-relaxed shadow-md border border-white/10 markdown-content" v-html="renderMarkdown(msg.output)">
                        </div>
                        <p class="text-xs text-white/30 mt-1 ml-1">{{ formatTime(msg.create_time) }}</p>
                    </div>
                </div>
            </template>

            <!-- Typing indicator -->
            <div v-if="isTyping" class="flex items-end gap-2">
                <div class="avatar shrink-0">
                    <div class="w-12 h-12 rounded-full bg-base-300 overflow-hidden ring-2 ring-white/20">
                        <img v-if="friend.character.photo" :src="friend.character.photo" class="object-cover w-full h-full" />
                    </div>
                </div>
                <div class="bg-white/15 backdrop-blur-md border border-white/10 rounded-2xl rounded-bl-sm px-4 py-2.5 shadow-md">
                    <div class="flex gap-1 items-center h-4">
                        <span class="w-2 h-2 bg-white/60 rounded-full animate-bounce" style="animation-delay: 0ms"></span>
                        <span class="w-2 h-2 bg-white/60 rounded-full animate-bounce" style="animation-delay: 150ms"></span>
                        <span class="w-2 h-2 bg-white/60 rounded-full animate-bounce" style="animation-delay: 300ms"></span>
                    </div>
                </div>
            </div>


        </div>

        <!-- Input -->
        <div class="relative z-10">
            <InputField
                :disabled="isTyping"
                :placeholder="`Message ${friend.character.name}...`"
                @send="handleSend"
            />
        </div>
    </div>
</template>

<style scoped>
.markdown-content :deep(h1), .markdown-content :deep(h2), .markdown-content :deep(h3) {
    font-weight: bold;
    margin-top: 0.5em;
    margin-bottom: 0.25em;
}
.markdown-content :deep(h1) { font-size: 1.3em; }
.markdown-content :deep(h2) { font-size: 1.2em; }
.markdown-content :deep(h3) { font-size: 1.1em; }
.markdown-content :deep(p) {
    margin-bottom: 0.5em;
}
.markdown-content :deep(p:last-child) {
    margin-bottom: 0;
}
.markdown-content :deep(ul) {
    list-style-type: disc;
    margin-left: 1.25rem;
    margin-bottom: 0.5em;
}
.markdown-content :deep(ol) {
    list-style-type: decimal;
    margin-left: 1.25rem;
    margin-bottom: 0.5em;
}
.markdown-content :deep(li) {
    margin-bottom: 0.25em;
}
.markdown-content :deep(code) {
    background-color: rgba(255, 255, 255, 0.15);
    padding: 0.125rem 0.25rem;
    border-radius: 0.25rem;
    font-family: monospace;
    font-size: 0.9em;
}
.markdown-content :deep(pre) {
    background-color: rgba(0, 0, 0, 0.3);
    padding: 0.75rem;
    border-radius: 0.5rem;
    overflow-x: auto;
    margin-top: 0.5em;
    margin-bottom: 0.5em;
}
.markdown-content :deep(pre code) {
    background-color: transparent;
    padding: 0;
    font-size: 0.85em;
}
.markdown-content :deep(strong) {
    font-weight: bold;
}
.markdown-content :deep(em) {
    font-style: italic;
}
.markdown-content :deep(blockquote) {
    border-left: 3px solid rgba(255, 255, 255, 0.3);
    padding-left: 0.75rem;
    color: rgba(255, 255, 255, 0.7);
    margin: 0.5em 0;
}
.markdown-content :deep(a) {
    color: #38bdf8;
    text-decoration: underline;
}
</style>
