<script setup>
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
    let newFriends = []

    try {
        const res = await api.get('/api/friend/get_list/', {
            params: { items_count: friends.value.length }
        })
        if (res.data.result) {
            newFriends = res.data.data || []
        }
    } catch (err) {
        console.error(err)
    } finally {
        isLoading.value = false
        if (newFriends.length < 20) hasMore.value = false
        if (newFriends.length > 0) {
            friends.value.push(...newFriends)
            await nextTick()
            if (checkSentinelVisible()) await loadMore()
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
    try {
        const res = await api.post('/api/friend/remove/', { friend_id: friend.friend_id })
        if (res.data.result) {
            friends.value = friends.value.filter(f => f.friend_id !== friend.friend_id)
            toast.show(`Chat with ${name} deleted`)
        } else {
            toast.show(res.data.msg || "Couldn't delete the chat. Please try again.", 'error', 4000)
        }
    } catch (err) {
        console.error(err)
        toast.show(err.response?.data?.msg || "Couldn't delete the chat. Please try again.", 'error', 4000)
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
                if (entry.isIntersecting) loadMore()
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
                <div class="p-3 rounded-2xl bg-primary/10 text-primary">
                    <svg xmlns="http://www.w3.org/2000/svg" class="h-7 w-7" viewBox="0 0 24 24" fill="currentColor">
                        <path
                            d="M4.913 2.658c2.075-.27 4.19-.408 6.337-.408 2.147 0 4.262.139 6.337.408 1.922.25 3.291 1.861 3.405 3.727a4.403 4.403 0 0 0-1.032-.211 50.89 50.89 0 0 0-8.42 0c-2.358.196-4.04 2.19-4.04 4.434v4.286a4.47 4.47 0 0 0 2.433 3.984L7.28 21.53A.75.75 0 0 1 6 21v-4.03a48.527 48.527 0 0 1-1.087-.128C2.905 16.58 1.5 14.833 1.5 12.862V6.638c0-1.97 1.405-3.718 3.413-3.979Z" />
                        <path
                            d="M15.75 7.5c-1.376 0-2.739.057-4.086.169C10.124 7.797 9 9.103 9 10.609v4.285c0 1.507 1.128 2.814 2.67 2.94 1.243.102 2.5.157 3.768.165l2.782 2.781a.75.75 0 0 0 1.28-.53v-2.39l.33-.026c1.542-.125 2.67-1.433 2.67-2.94v-4.286c0-1.505-1.125-2.811-2.664-2.94A49.392 49.392 0 0 0 15.75 7.5Z" />
                    </svg>
                </div>
                <div>
                    <h1 class="text-3xl font-extrabold text-base-content tracking-tight">My Friends</h1>
                    <p class="text-base-content/50 text-sm mt-0.5">Your AI companions are waiting for you!</p>
                </div>
            </div>

            <!-- Empty state -->
            <div v-if="!isLoading && friends.length === 0 && !hasMore"
                class="flex flex-col items-center justify-center py-24 gap-5 text-base-content/40">
                <svg xmlns="http://www.w3.org/2000/svg" class="h-20 w-20 opacity-30" fill="none" viewBox="0 0 24 24"
                    stroke="currentColor">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="1.5"
                        d="M17 8h2a2 2 0 012 2v6a2 2 0 01-2 2h-2v4l-4-4H9a1.994 1.994 0 01-1.414-.586m0 0L11 14h4a2 2 0 002-2V6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2v4l.586-.586z" />
                </svg>
                <p class="text-xl font-semibold">No friends yet</p>
                <p class="text-sm">Browse the homepage and click a character to start chatting!</p>
                <RouterLink :to="{ name: 'homepage' }" class="btn btn-primary rounded-full px-6 mt-2">
                    Explore Characters
                </RouterLink>
            </div>

            <!-- Friends grid -->
            <div class="flex flex-wrap justify-start gap-8">
                <Character v-for="friend in friends" :key="friend.friend_id" :character="friend.character"
                    :friend-data="friend" :message-count="friend.message_count"
                    @author-click="handleAuthorClick" class="w-72 shrink-0">
                    <!-- Delete friend button in the actions slot -->
                    <template #actions>
                        <button @click.stop="handleRemoveFriend(friend)"
                            class="btn btn-circle btn-sm bg-red-500/80 hover:bg-red-500 text-white border-white/30 backdrop-blur-md shadow-sm transition-colors"
                            title="Delete chat" aria-label="Delete chat">
                            <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 drop-shadow-md" fill="none"
                                viewBox="0 0 24 24" stroke="currentColor">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2"
                                    d="M13 7a4 4 0 11-8 0 4 4 0 018 0zM9 14a6 6 0 00-6 6v1h12v-1a6 6 0 00-6-6zM21 12h-6" />
                            </svg>
                        </button>
                    </template>
                </Character>
            </div>

            <!-- Infinite scroll sentinel -->
            <div v-if="hasMore" ref="sentinel-ref" class="h-2 mt-8 w-full"></div>

            <!-- Loading -->
            <div v-if="isLoading" class="flex justify-center mt-4">
                <span class="loading loading-dots loading-lg text-primary"></span>
            </div>

            <!-- End of list -->
            <div v-else-if="!hasMore && friends.length > 0" class="text-center text-base-content/30 mt-8 text-sm">
                You've seen all your friends!
            </div>
        </div>
    </div>
</template>

<style scoped></style>