<script setup>
import { MessagesSquare, RotateCw, TriangleAlert, UserMinus } from '@lucide/vue'
import { ref, nextTick, onMounted, onBeforeUnmount, useTemplateRef } from 'vue'
import { useRouter } from 'vue-router'
import api from '@/js/http/api'
import Character from '@/components/character/Character.vue'
import { useConfirmStore } from '@/stores/confirm'
import { useToastStore } from '@/stores/toast'

const router = useRouter()
const confirmDialog = useConfirmStore()
const toast = useToastStore()
const friends = ref([])
const isLoading = ref(false)
const hasMore = ref(true)
const loadError = ref('')
const sentinelRef = useTemplateRef('sentinel-ref')

let observer = null

function checkSentinelVisible() {
    if (!sentinelRef.value) return false
    const rect = sentinelRef.value.getBoundingClientRect()
    return rect.top < window.innerHeight && rect.bottom > 0
}

async function loadMore() {
    if (isLoading.value || !hasMore.value) return
    isLoading.value = true
    loadError.value = ''
    let newFriends = []
    let succeeded = false

    try {
        const res = await api.get('/api/friend/get_list/', {
            params: { items_count: friends.value.length }
        })
        if (res.data.result) {
            newFriends = res.data.data || []
            succeeded = true
        } else {
            loadError.value = res.data.msg || 'Failed to load friends.'
        }
    } catch (err) {
        console.error(err)
        loadError.value = err.message
    } finally {
        isLoading.value = false
        if (succeeded) {
            if (newFriends.length < 20) hasMore.value = false
            if (newFriends.length > 0) {
                friends.value.push(...newFriends)
                await nextTick()
                if (checkSentinelVisible()) await loadMore()
            }
        }
    }
}

const handleRemoveFriend = async (friend) => {
    const name = friend.character.name
    // 删除会连同聊天记录一起删掉；角色已改为私密时，删除后就不能再和它聊天了
    let message = `Your chat history with ${name} will be permanently deleted.`
    message += friend.can_restart
        ? ` You can start a new chat with ${name} anytime.`
        : `\n\n${name} is private now, so you won't be able to chat with them again.`
    const ok = await confirmDialog.ask({ title: `Delete your chat with ${name}?`, message, confirmText: 'Delete chat' })
    if (!ok) return
    let res
    try {
        res = await api.post('/api/friend/remove/', { friend_id: friend.friend_id })
    } catch (err) {
        console.error(err)
        toast.show(err.message, 'error', 4000)
        return
    }

    if (res.data.result) {
        friends.value = friends.value.filter(f => f.friend_id !== friend.friend_id)
        toast.show(`Chat with ${name} deleted`)
    } else {
        toast.show(res.data.msg || "Couldn't delete the chat. Please try again.", 'error', 4000)
    }
}

const handleAuthorClick = (authorId) => {
    if (authorId) router.push(`/space/${authorId}`)
}

onMounted(async () => {
    await loadMore()

    observer = new IntersectionObserver(
        entries => {
            entries.forEach(entry => {
                if (entry.isIntersecting && !loadError.value) loadMore()
            })
        },
        { root: null, rootMargin: '2px', threshold: 0 }
    )
    if (sentinelRef.value) observer.observe(sentinelRef.value)
})

onBeforeUnmount(() => {
    observer?.disconnect()
})
</script>

<template>
    <div class="min-h-screen py-8 px-4 sm:px-6 lg:px-8 w-full">
        <div class="max-w-7xl mx-auto space-y-8">

            <!-- Header -->
            <div class="flex items-center gap-3 border-b border-base-300 pb-6">
                <div class="p-3 rounded-box bg-primary/10 text-primary">
                    <MessagesSquare class="h-6 w-6" />
                </div>
                <div>
                    <h1 class="text-3xl font-extrabold text-base-content tracking-tight">My Friends</h1>
                    <p class="text-base-content/50 text-sm mt-0.5">Your AI companions are waiting for you!</p>
                </div>
            </div>

            <!-- Empty state -->
            <div v-if="!isLoading && !loadError && friends.length === 0 && !hasMore"
                class="flex flex-col items-center justify-center py-24 gap-5 text-base-content/40">
                <MessagesSquare class="h-12 w-12 opacity-30" />
                <p class="text-xl font-semibold">No friends yet</p>
                <p class="text-sm">Browse the homepage and click a character to start chatting!</p>
                <RouterLink :to="{ name: 'homepage' }" class="btn btn-primary px-6 mt-2">
                    Explore Characters
                </RouterLink>
            </div>

            <!-- Friends grid -->
            <div class="flex flex-wrap justify-start gap-8">
                <Character v-for="friend in friends" :key="friend.friend_id" :character="friend.character"
                    :friend-data="friend" :message-count="friend.message_count" @author-click="handleAuthorClick"
                    class="w-72 shrink-0">
                    <!-- Delete friend button in the actions slot -->
                    <template #actions>
                        <button @click.stop="handleRemoveFriend(friend)"
                            class="btn btn-circle btn-sm bg-error/80 hover:bg-error text-error-content border-white/30 backdrop-blur-md shadow-md transition-colors"
                            title="Delete chat" aria-label="Delete chat">
                            <UserMinus class="h-4 w-4 drop-shadow-md" />
                        </button>
                    </template>
                </Character>
            </div>

            <!-- Infinite scroll sentinel (kept mounted so IntersectionObserver stays attached across retries) -->
            <div ref="sentinel-ref" class="h-2 mt-8 w-full"></div>

            <!-- Loading -->
            <div v-if="isLoading" class="flex justify-center mt-4">
                <span class="loading loading-dots loading-lg text-primary"></span>
            </div>

            <!-- Load error -->
            <div v-else-if="loadError" role="alert"
                class="flex flex-col items-center justify-center py-12 gap-3 text-center">
                <div class="alert alert-error alert-soft max-w-md justify-center">
                    <TriangleAlert class="h-5 w-5 shrink-0" />
                    <span class="text-sm">{{ loadError }}</span>
                </div>
                <button type="button" class="btn btn-sm btn-outline gap-2" @click="loadMore">
                    <RotateCw class="h-4 w-4" />
                    Retry
                </button>
            </div>

            <!-- End of list -->
            <div v-else-if="!hasMore && friends.length > 0" class="text-center text-base-content/30 mt-8 text-sm">
                You've seen all your friends!
            </div>
        </div>
    </div>
</template>

<style scoped></style>