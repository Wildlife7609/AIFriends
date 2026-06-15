<script setup>
import { computed, ref } from 'vue';
import api from '@/js/http/api.js';
import streamApi from '@/js/http/streamApi.js';
import ChatField from './chat_field/ChatField.vue';
import { useUserStore } from '@/stores/user';

const props = defineProps({
    character: {
        type: Object,
        required: true
    }
})

const emit = defineEmits(['author-click', 'click']);
const userStore = useUserStore();

// --- Chat Modal State ---
const isChatOpen = ref(false)
const isLoadingFriend = ref(false)
const friend = ref(null)
const messages = ref([])
const isTyping = ref(false)
const isFullscreen = ref(false)

const openChat = async () => {
    if (!userStore.isLogin()) return
    isChatOpen.value = true
    if (friend.value) return  // already loaded

    isLoadingFriend.value = true
    try {
        const res = await api.post('/api/friend/get_or_create/', {
            character_id: props.character.id
        })
        if (res.data.result) {
            friend.value = res.data.data
            messages.value = res.data.data.messages || []
        }
    } catch (err) {
        console.error(err)
    } finally {
        isLoadingFriend.value = false
    }
}

const closeChat = () => {
    isChatOpen.value = false
    isFullscreen.value = false
}

const toggleFullscreen = () => {
    isFullscreen.value = !isFullscreen.value
}

const handleSend = async (text) => {
    if (!friend.value || isTyping.value) return
    isTyping.value = true
    // Optimistic: add user message immediately so UI feels instant
    const tempMsg = {
        id: Date.now(),
        user_message: text,
        output: '',
        create_time: new Date().toISOString()
    }
    messages.value.push(tempMsg)

    try {
        await streamApi('/api/friend/chat/', {
            method: 'POST',
            body: {
                friend_id: friend.value.friend_id,
                message: text
            },
            onmessage(json, isDone) {
                if (isDone) {
                    return
                }
                if (json.content) {
                    tempMsg.output += json.content
                } else if (json.meta) {
                    tempMsg.id = json.meta.id
                    tempMsg.output = json.meta.output // Sync with exact backend saved response
                }
            },
            onerror(err) {
                console.error(err)
                tempMsg.output = '[Error getting response]'
                isTyping.value = false
            }
        })
    } catch (err) {
        console.error(err)
        if (!tempMsg.output) {
            tempMsg.output = '[Error getting response]'
        }
    } finally {
        isTyping.value = false
    }
}

// Determine if the character is "New" (created in the last 3 days)
const isNew = computed(() => {
    if (!props.character.create_time) return false;
    const createDate = new Date(props.character.create_time);
    const now = new Date();
    const diffTime = Math.abs(now - createDate);
    const diffDays = Math.ceil(diffTime / (1000 * 60 * 60 * 24));
    return diffDays <= 3;
});

const goToUserSpace = (event) => {
    event.stopPropagation();
    emit('author-click', props.character.author?.id);
};

// Helper to get array of tags (max 3)
const tagList = computed(() => {
    if (!props.character.tags) return [];
    // Split by comma or space and remove empty
    return props.character.tags.split(/[, ]+/).filter(t => t.trim().length > 0).slice(0, 3);
})

// Ensures media paths work depending on how your Vite/Django proxy is setup
const getImageUrl = (url) => {
    if (!url) return '';
    if (url.startsWith('http')) return url;
    return url; 
}
</script>

<template>
    <!-- Card Container -->
    <div
        @click="openChat"
        class="card bg-base-300 shadow-xl border border-base-200/20 rounded-3xl hover:shadow-2xl hover:-translate-y-1 transition-all duration-300 overflow-hidden group h-[32rem] relative cursor-pointer">
        
        <!-- Full Background Image -->
        <div class="absolute inset-0 w-full h-full z-0">
            <img v-if="character.background_image" :src="getImageUrl(character.background_image)" alt="Background"
                class="object-cover w-full h-full group-hover:scale-105 transition-transform duration-700" />
            <div v-else class="w-full h-full bg-gradient-to-br from-primary/40 to-secondary/40"></div>
        </div>
        
        <!-- Dark Gradient Overlay for Readability -->
        <div class="absolute inset-0 bg-gradient-to-t from-black/90 via-black/40 to-black/10 z-0 pointer-events-none group-hover:from-black/95 transition-colors duration-500"></div>

        <!-- Private Badge (Top Left) -->
        <div v-if="!character.is_public" class="absolute top-4 left-4 z-20 badge bg-black/40 backdrop-blur-md text-white border-white/10 px-3 py-2 text-xs font-bold tracking-wide rounded-full shadow-sm">
            <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" fill="currentColor" class="w-3 h-3 mr-1">
              <path fill-rule="evenodd" d="M8 1a3.5 3.5 0 0 0-3.5 3.5V7A1.5 1.5 0 0 0 3 8.5v5A1.5 1.5 0 0 0 4.5 15h7a1.5 1.5 0 0 0 1.5-1.5v-5A1.5 1.5 0 0 0 11.5 7V4.5A3.5 3.5 0 0 0 8 1Zm2 6V4.5a2 2 0 1 0-4 0V7h4Z" clip-rule="evenodd" />
            </svg>
            Private
        </div>

        <!-- Actions (Top Right) -->
        <div v-if="$slots.actions" class="absolute top-4 right-4 z-20 flex gap-2">
            <slot name="actions"></slot>
        </div>

        <!-- Card Content (Pushed to bottom) -->
        <div class="relative z-10 flex flex-col h-full p-6 justify-end text-white">
            
            <!-- Avatar and Name Row -->
            <div class="flex items-end gap-4 mb-3">
                <!-- Circular Avatar -->
                <div class="avatar shrink-0">
                    <div class="w-16 h-16 rounded-full ring-2 ring-white/50 shadow-2xl bg-base-300">
                        <img v-if="character.photo" :src="getImageUrl(character.photo)" alt="Avatar" class="object-cover" />
                        <span v-else class="text-2xl font-bold text-base-content/50 flex items-center justify-center w-full h-full">
                            {{ character.name?.charAt(0)?.toUpperCase() || '?' }}
                        </span>
                    </div>
                </div>
                
                <!-- Name & New Badge -->
                <div class="flex-1 min-w-0 pb-1">
                    <h2 class="text-2xl font-extrabold text-white truncate drop-shadow-lg tracking-tight">
                        {{ character.name }}
                    </h2>
                    <div v-if="isNew" class="badge badge-error badge-sm mt-1 animate-pulse shadow-sm font-bold border-0 text-white">NEW</div>
                </div>
            </div>

            <!-- Bio / Profile -->
            <p class="text-sm text-white/80 line-clamp-3 mb-4 drop-shadow-md min-h-[3.75rem] leading-relaxed">
                {{ character.profile || 'This character is a mystery...' }}
            </p>

            <!-- Tags -->
            <div class="flex flex-wrap gap-2 mb-4">
                <span v-for="(tag, index) in tagList" :key="index"
                    class="badge badge-sm bg-white/10 text-white/90 border-white/20 backdrop-blur-md shadow-sm">
                    #{{ tag }}
                </span>
            </div>

            <!-- Divider -->
            <div class="w-full h-px bg-white/20 my-1 shrink-0"></div>

            <!-- Footer: Author & Stats -->
            <div class="flex items-center justify-between mt-3 shrink-0">
                <!-- Author Info -->
                <div @click.stop="goToUserSpace" class="flex items-center gap-2 max-w-[60%] cursor-pointer hover:opacity-70 transition-opacity" title="Visit User Space">
                    <div class="avatar">
                        <div class="w-6 h-6 rounded-full ring-1 ring-white/30">
                            <img v-if="character.author?.photo" :src="getImageUrl(character.author.photo)" alt="Author" />
                            <div v-else class="bg-black/50 w-full h-full flex items-center justify-center text-[10px] text-white font-bold">
                                {{ character.author?.username?.charAt(0)?.toUpperCase() || '?' }}
                            </div>
                        </div>
                    </div>
                    <span class="text-xs font-medium text-white/90 truncate drop-shadow-sm">
                        {{ character.author?.username || 'Unknown' }}
                    </span>
                </div>

                <!-- Chat Count -->
                <div class="flex items-center gap-1 text-white/90 bg-white/10 px-2.5 py-1 rounded-full tooltip tooltip-top tooltip-primary before:text-xs font-semibold backdrop-blur-md shadow-sm border border-white/5" :data-tip="`Total Chats: ${character.chat_count || 0}`">
                    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="currentColor" class="w-3.5 h-3.5 drop-shadow-sm">
                        <path fill-rule="evenodd" d="M10 2c-5.523 0-10 3.582-10 8 0 2.651 1.545 5.006 3.905 6.444-1.282 2.193-3.666 3.037-3.766 3.072a.5.5 0 0 0 .319.923c2.721.036 5.215-1.127 6.64-2.585C8.01 17.863 8.98 18 10 18c5.523 0 10-3.582 10-8s-4.477-8-10-8Zm0 14c-1.13 0-2.22-.16-3.238-.456a.5.5 0 0 0-.414.076c-1.135.795-2.614 1.503-4.14 1.765 1.054-1.163 1.944-2.735 2.225-4.32a.5.5 0 0 0-.166-.454C2.395 11.464 1 9.851 1 10c0-3.866 4.03-7 9-7s9 3.134 9 7-4.03 7-9 7Z" clip-rule="evenodd" />
                    </svg>
                    <span class="text-xs">{{ character.chat_count || 0 }}</span>
                </div>
            </div>
        </div>

        <!-- Chat Modal: inside card div but Teleport moves it to <body> -->
        <Teleport to="body">
        <Transition name="chat-modal">
            <div v-if="isChatOpen"
                class="fixed inset-0 z-[9999] flex items-center justify-center"
                :class="isFullscreen ? 'p-0' : 'p-4'"
                @click.self="closeChat">
                <!-- Backdrop -->
                <div class="absolute inset-0 bg-black/60 backdrop-blur-sm"></div>

                <!-- Modal panel -->
                <div class="relative z-10 flex flex-col border border-white/10 shadow-2xl transition-all duration-300 overflow-hidden"
                    :class="isFullscreen ? 'w-full h-full rounded-none' : 'w-full max-w-lg h-[85vh] rounded-3xl'">
                    <!-- Controls header (top right) -->
                    <div class="absolute top-4 right-4 z-50 flex items-center gap-2">
                        <!-- Fullscreen toggle -->
                        <button @click="toggleFullscreen"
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
                        <button @click="closeChat"
                            class="btn btn-circle btn-sm bg-base-100/80 backdrop-blur-sm border-base-300 hover:bg-error hover:text-error-content hover:border-error transition-colors shadow-md">
                            <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
                            </svg>
                        </button>
                    </div>

                    <!-- Loading state -->
                    <div v-if="isLoadingFriend" class="flex-1 flex flex-col items-center justify-center gap-4 bg-base-300">
                        <span class="loading loading-spinner loading-lg text-primary"></span>
                        <p class="text-base-content/50 text-sm">Opening chat...</p>
                    </div>

                    <!-- ChatField -->
                    <ChatField
                        v-else-if="friend"
                        :friend="friend"
                        :messages="messages"
                        :isTyping="isTyping"
                        @send="handleSend"
                        class="flex-1 min-h-0"
                    />
                </div>
            </div>
        </Transition>
        </Teleport>
    </div>  <!-- end card -->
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
