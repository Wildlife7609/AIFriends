<script setup>
import { computed, nextTick, ref, useTemplateRef } from 'vue'
import InputField from '@/components/character/chat_field/input_field/InputField.vue'
import ChatHistory from '@/components/character/chat_field/chat_history/ChatHistory.vue'

const props = defineProps(['friend'])

const inputRef = useTemplateRef('input-ref')
const chatHistoryRef = useTemplateRef('chat-history-ref')

const isOpen = ref(false)
const isFullscreen = ref(false)
const history = ref([])

async function showModal() {
    isFullscreen.value = false
    isOpen.value = true
    await nextTick()
    inputRef.value?.focus()
}

function closeModal() {
    isOpen.value = false
    isFullscreen.value = false
    history.value = []
    inputRef.value?.close()
}

function toggleFullscreen() {
    isFullscreen.value = !isFullscreen.value
}

const modalStyle = computed(() => {
    if (props.friend?.character?.background_image) {
        return {
            backgroundImage: `url(${props.friend.character.background_image})`,
            backgroundSize: 'cover',
            backgroundPosition: 'center',
            backgroundRepeat: 'no-repeat',
        }
    }
    return {}
})

function handlePushBackMessage(msg) {
    history.value.push(msg)
    chatHistoryRef.value?.scrollToBottom()
}

function handleAddToLastMessage(delta, meta) {
    const last = history.value[history.value.length - 1]
    if (!last || last.role !== 'assistant') return
    if (meta) {
        last.content = meta.output
        last.time = meta.create_time
    } else if (delta) {
        last.content += delta
    }
    chatHistoryRef.value?.scrollToBottom()
}

function handlePushFrontMessage(msg) {
    history.value.unshift(msg)
}

defineExpose({ showModal })
</script>

<template>
    <Teleport to="body">
        <Transition name="chat-modal">
            <div
                v-if="isOpen"
                class="fixed inset-0 z-[9999] flex items-center justify-center"
                :class="isFullscreen ? 'p-0' : 'p-4'"
                @click.self="closeModal">

                <!-- Backdrop -->
                <div class="absolute inset-0 bg-black/60 backdrop-blur-sm pointer-events-none"></div>

                <!-- Modal panel -->
                <div
                    class="relative z-10 flex flex-col border border-white/10 shadow-2xl transition-all duration-300 overflow-hidden"
                    :class="isFullscreen ? 'w-full h-full rounded-none' : 'w-full max-w-lg h-[65vh] rounded-3xl'"
                    :style="modalStyle">

                    <!-- Background overlay -->
                    <div class="absolute inset-0 bg-black/45 pointer-events-none z-0"></div>

                    <!-- Controls: top-right, same as original -->
                    <div class="absolute top-4 right-4 z-50 flex items-center gap-2">
                        <!-- Fullscreen toggle -->
                        <button
                            @click="toggleFullscreen"
                            class="btn btn-circle btn-sm bg-base-100/80 backdrop-blur-sm border-base-300 hover:bg-base-200 transition-colors shadow-md text-base-content"
                            :title="isFullscreen ? 'Exit Fullscreen' : 'Fullscreen'">
                            <svg v-if="!isFullscreen" xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="2" stroke="currentColor" class="w-4 h-4">
                                <path stroke-linecap="round" stroke-linejoin="round" d="M3.75 3.75v4.5m0-4.5h4.5m-4.5 0L9 9M3.75 20.25v-4.5m0 4.5h4.5m-4.5 0L9 15M20.25 3.75h-4.5m4.5 0v4.5m0-4.5L15 9m5.25 11.25h-4.5m4.5 0v-4.5m0 4.5L15 15" />
                            </svg>
                            <svg v-else xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24" stroke-width="2" stroke="currentColor" class="w-4 h-4">
                                <path stroke-linecap="round" stroke-linejoin="round" d="M9 9V4.5M9 9H4.5M9 9L3.75 3.75M9 15v4.5M9 15H4.5M9 15l-5.25 5.25M15 9h4.5M15 9V4.5M15 9l5.25-5.25M15 15h4.5M15 15v4.5M15 15l5.25 5.25" />
                            </svg>
                        </button>

                        <!-- Close button -->
                        <button
                            @click="closeModal"
                            class="btn btn-circle btn-sm bg-base-100/80 backdrop-blur-sm border-base-300 hover:bg-error hover:text-error-content hover:border-error transition-colors shadow-md">
                            <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
                            </svg>
                        </button>
                    </div>

                    <!-- Header: character strip -->
                    <div class="relative z-10 flex items-center gap-3 pl-4 pr-28 py-3 bg-black/50 backdrop-blur-md border-b border-white/10 shadow-sm shrink-0">
                        <div v-if="friend" class="avatar shrink-0 relative">
                            <div class="w-16 h-16 rounded-full overflow-hidden ring-2 ring-white/30 shadow-lg bg-base-300">
                                <img v-if="friend.character.photo" :src="friend.character.photo" class="object-cover w-full h-full" />
                                <span v-else class="flex items-center justify-center w-full h-full text-2xl font-black text-primary">
                                    {{ friend.character.name?.charAt(0) }}
                                </span>
                            </div>
                            <span class="absolute bottom-0 right-0 flex h-3.5 w-3.5">
                                <span class="relative inline-flex rounded-full h-3.5 w-3.5 bg-success border-2 border-black/50"></span>
                            </span>
                        </div>
                        <div v-if="friend" class="flex flex-col min-w-0">
                            <span class="text-white font-bold text-xl leading-tight truncate">{{ friend.character.name }}</span>
                            <span class="text-sm text-white/50 mt-1">Online</span>
                        </div>
                    </div>

                    <!-- Chat history -->
                    <div class="relative z-10 flex-1 min-h-0 flex flex-col">
                        <ChatHistory
                            ref="chat-history-ref"
                            v-if="friend"
                            :history="history"
                            :friendId="friend.friend_id"
                            :character="friend.character"
                            @pushFrontMessage="handlePushFrontMessage"
                        />
                    </div>

                    <!-- Input -->
                    <div class="relative z-10 shrink-0">
                        <InputField
                            v-if="friend"
                            ref="input-ref"
                            :friendId="friend.friend_id"
                            @pushBackMessage="handlePushBackMessage"
                            @addToLastMessage="handleAddToLastMessage"
                        />
                    </div>
                </div>
            </div>
        </Transition>
    </Teleport>
</template>

<style scoped>
.chat-modal-enter-active,
.chat-modal-leave-active {
    transition: opacity 0.25s ease, transform 0.25s ease;
}
.chat-modal-enter-from,
.chat-modal-leave-to {
    opacity: 0;
    transform: scale(0.95);
}
</style>
