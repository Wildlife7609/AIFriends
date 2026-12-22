<script setup>
import { Lock, MessageCircle } from '@lucide/vue'
import { computed, ref, useTemplateRef } from 'vue';
import api from '@/js/http/api.js';
import ChatField from './chat_field/ChatField.vue';
import { useUserStore } from '@/stores/user';
import { useToastStore } from '@/stores/toast';

const props = defineProps({
    character: {
        type: Object,
        required: true
    },
    friendData: {
        type: Object,
        default: null
    },
    messageCount: {
        type: Number,
        default: null
    }
})

const emit = defineEmits(['author-click']);
const userStore = useUserStore();
const toast = useToastStore();

const chatFieldRef = useTemplateRef('chat-field-ref')
const isLoadingFriend = ref(false)
const friend = ref(props.friendData || null)

const displayCount = computed(() => {
    if (props.messageCount !== null && props.messageCount !== undefined) {
        return props.messageCount;
    }
    return props.character?.chat_count || 0;
});

const countTooltip = computed(() => {
    if (props.messageCount !== null && props.messageCount !== undefined) {
        return `Chats with you: ${props.messageCount}`;
    }
    return `Total Chats: ${props.character?.chat_count || 0}`;
});

const openChat = async () => {
    if (!userStore.isLogin()) return

    // Load friend data once, then open modal
    if (!friend.value) {
        isLoadingFriend.value = true
        try {
            const res = await api.post('/api/friend/get_or_create/', {
                character_id: props.character.id
            })
            if (res.data.result) {
                friend.value = res.data.data
            }
        } catch (err) {
            console.error(err)
            if (!err.handledByBanner) {
                toast.show(err.message, 'error', 4000)
            }
            return
        } finally {
            isLoadingFriend.value = false
        }
    }

    chatFieldRef.value.showModal()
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
    emit('author-click', props.character.author?.user_id);
};

// Helper to get array of tags (max 3)
const tagList = computed(() => {
    if (!props.character.tags) return [];
    return props.character.tags.split(/[, ]+/).filter(t => t.trim().length > 0).slice(0, 3);
})
</script>

<template>
    <!-- Card Container -->
    <div @click="openChat"
        class="card bg-base-300 shadow-2xl rounded-box hover:-translate-y-1 transition-all duration-300 overflow-hidden group h-[32rem] relative cursor-pointer">

        <!-- Full Background Image -->
        <div class="absolute inset-0 w-full h-full z-0">
            <img v-if="character.background_image" :src="character.background_image" alt="Background"
                class="object-cover w-full h-full group-hover:scale-105 transition-transform duration-700" />
            <div v-else class="w-full h-full bg-gradient-to-br from-primary/40 to-secondary/40"></div>
        </div>

        <!-- Dark Gradient Overlay for Readability -->
        <div
            class="absolute inset-0 bg-gradient-to-t from-black/90 via-black/40 to-black/10 z-0 pointer-events-none group-hover:from-black/95 transition-colors duration-500">
        </div>

        <!-- Private Badge (Top Left) -->
        <div v-if="!character.is_public"
            class="absolute top-4 left-4 z-20 badge bg-black/40 backdrop-blur-md text-white border-white/10 px-3 py-2 text-xs font-bold tracking-wide shadow-md">
            <Lock class="w-3 h-3 mr-1" />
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
                    <div class="w-16 h-16 rounded-full ring-2 ring-white/50 shadow-md bg-base-300">
                        <img v-if="character.photo" :src="character.photo" alt="Avatar" class="object-cover" />
                        <span v-else
                            class="text-2xl font-bold text-base-content/50 flex items-center justify-center w-full h-full">
                            {{ character.name?.charAt(0)?.toUpperCase() || '?' }}
                        </span>
                    </div>
                </div>

                <!-- Name & New Badge -->
                <div class="flex-1 min-w-0 pb-1">
                    <h2 class="text-2xl font-extrabold text-white truncate drop-shadow-lg tracking-tight">
                        {{ character.name }}
                    </h2>
                    <div v-if="isNew"
                        class="badge badge-error badge-sm mt-1 animate-pulse shadow-md font-bold border-0 text-white">
                        NEW</div>
                </div>
            </div>

            <!-- Bio / Profile -->
            <p class="text-sm text-white/80 line-clamp-3 mb-4 drop-shadow-md min-h-[3.75rem] leading-relaxed">
                {{ character.profile || 'This character is a mystery...' }}
            </p>

            <!-- Tags -->
            <div class="flex flex-wrap gap-2 mb-4">
                <span v-for="(tag, index) in tagList" :key="index"
                    class="badge badge-sm bg-white/10 text-white/90 border-white/20 backdrop-blur-md shadow-md">
                    #{{ tag }}
                </span>
            </div>

            <!-- Divider -->
            <div class="w-full h-px bg-white/20 my-1 shrink-0"></div>

            <!-- Footer: Author & Stats -->
            <div class="flex items-center justify-between mt-3 shrink-0">
                <!-- Author Info -->
                <div @click.stop="goToUserSpace"
                    class="flex items-center gap-2 max-w-[60%] cursor-pointer hover:opacity-70 transition-opacity"
                    title="Visit User Space">
                    <div class="avatar">
                        <div class="w-6 h-6 rounded-full ring-1 ring-white/30">
                            <img v-if="character.author?.photo" :src="character.author.photo" alt="Author" />
                            <div v-else
                                class="bg-black/50 w-full h-full flex items-center justify-center text-[10px] text-white font-bold">
                                {{ character.author?.username?.charAt(0)?.toUpperCase() || '?' }}
                            </div>
                        </div>
                    </div>
                    <span class="text-xs font-medium text-white/90 truncate drop-shadow-sm">
                        {{ character.author?.username || 'Unknown' }}
                    </span>
                </div>

                <!-- Chat Count -->
                <div class="flex items-center gap-1 text-white/90 bg-white/10 px-2.5 py-1 rounded-selector tooltip tooltip-top tooltip-primary before:text-xs font-semibold backdrop-blur-md shadow-md border border-white/5"
                    :data-tip="countTooltip">
                    <MessageCircle class="w-3 h-3 drop-shadow-sm" />
                    <span class="text-xs">{{ displayCount }}</span>
                </div>
            </div>
        </div>

        <!-- ChatField (uses native <dialog>, teleports itself) -->
        <ChatField ref="chat-field-ref" :friend="friend" />
    </div>
</template>

<style scoped></style>
