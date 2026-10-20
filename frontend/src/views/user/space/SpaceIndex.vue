<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useTemplateRef, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { useUserStore } from '@/stores/user';
import { useConfirmStore } from '@/stores/confirm';
import { useToastStore } from '@/stores/toast';
import api from '@/js/http/api';
import Character from '@/components/character/Character.vue';
import UserInfoField from './components/UserInfoField.vue';

const userProfile = ref(null)
const characters = ref([])
const isLoading = ref(false)
const hasCharacters = ref(true)
const sentinelRef = useTemplateRef('sentinel-ref')
const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const confirmDialog = useConfirmStore()
const toast = useToastStore()

const isSpaceOwner = computed(() => {
    return userStore.id && String(userStore.id) === String(route.params.user_id);
});

function reset() {
    userProfile.value = null
    characters.value = []
    hasCharacters.value = true
    loadMore()
}

watch(() => route.params.user_id, () => {
    reset()
})

function checkSentinelVisible() {
    if (!sentinelRef.value) return false
    const rect = sentinelRef.value.getBoundingClientRect()
    return rect.top < window.innerHeight && rect.bottom > 0
}

async function loadMore() {
    if (isLoading.value || !hasCharacters.value) return;

    isLoading.value = true;
    let newCharacters = []
    try {
        const res = await api.get('/api/create/character/get_list/', {
            params: {
                items_count: characters.value.length,
                user_id: route.params.user_id,
            }
        })

        const data = res.data
        if (data.result === true) {
            userProfile.value = data.user_profile
            newCharacters = data.data || []
        }
    } catch (err) {
        console.error('Failed to load characters:', err)
    } finally {
        isLoading.value = false;
        if (newCharacters.length < 1) {
            hasCharacters.value = false
        } else {
            characters.value.push(...newCharacters)
            await nextTick()

            if (checkSentinelVisible()) {
                await loadMore()
            }
        }
    }
}

let observer = null
onMounted(async () => {
    await loadMore()

    observer = new IntersectionObserver(
        entries => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    loadMore()
                }
            })
        },
        { root: null, rootMargin: '2px', threshold: 0 }
    )
    if (sentinelRef.value) observer.observe(sentinelRef.value)
})

onBeforeUnmount(() => {
    observer?.disconnect()
    observer = null
})

function removeCharacter(characterId) {
    characters.value = characters.value.filter(c => c.id !== characterId)
}

const handleUpdate = (id) => {
    router.push(`/update/${id}`);
}

const handleDelete = async (id) => {
    const name = characters.value.find(c => c.id === id)?.name || 'this character'
    // 删除角色会连同所有人和它的聊天一起删掉
    const ok = await confirmDialog.ask({
        title: `Delete ${name}?`,
        message: `${name} and every chat with them, including other people's, will be permanently deleted. This can't be undone.`,
        confirmText: 'Delete character',
    })
    if (!ok) return
    try {
        const res = await api.post('/api/create/character/remove/', {
            character_id: id
        });
        if (res.data.result) {
            removeCharacter(id);
            toast.show(`${name} deleted`)
        } else {
            toast.show(res.data.msg || "Couldn't delete the character. Please try again.", 'error', 4000)
        }
    } catch (err) {
        console.error(err);
        toast.show(err.response?.data?.msg || "Couldn't delete the character. Please try again.", 'error', 4000)
    }
}

const handleAuthorClick = (authorId) => {
    if (authorId && String(authorId) !== String(route.params.user_id)) {
        router.push(`/space/${authorId}`);
    }
}
</script>

<template>
    <div class="min-h-screen py-8 px-4 sm:px-6 lg:px-8 w-full">
        <div class="max-w-7xl mx-auto space-y-8">
            <UserInfoField :userInfo="userProfile" class="w-full" />
            <div class="flex flex-wrap justify-start gap-8">
                <Character v-for="character in characters" :key="character.id" :character="character"
                    @author-click="handleAuthorClick"
                    class="w-72 shrink-0">
                    <template #actions v-if="isSpaceOwner">
                        <button @click.stop="handleUpdate(character.id)" class="btn btn-circle btn-sm bg-white/20 hover:bg-white/40 text-white border-white/30 backdrop-blur-md shadow-md transition-colors" title="Update">
                            <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 drop-shadow-md" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M11 5H6a2 2 0 00-2 2v11a2 2 0 002 2h11a2 2 0 002-2v-5m-1.414-9.414a2 2 0 112.828 2.828L11.828 15H9v-2.828l8.586-8.586z" />
                            </svg>
                        </button>
                        <button @click.stop="handleDelete(character.id)" class="btn btn-circle btn-sm bg-error/80 hover:bg-error text-error-content border-white/30 backdrop-blur-md shadow-md transition-colors" title="Delete">
                            <svg xmlns="http://www.w3.org/2000/svg" class="h-4 w-4 drop-shadow-md" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                                <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19 7l-.867 12.142A2 2 0 0116.138 21H7.862a2 2 0 01-1.995-1.858L5 7m5 4v6m4-6v6m1-10V4a1 1 0 00-1-1h-4a1 1 0 00-1 1v3M4 7h16" />
                            </svg>
                        </button>
                    </template>
                </Character>
            </div>
            <div ref="sentinel-ref" class="h-2"></div>
            <div v-if="isLoading" class="text-center text-base-content/60 mt-4 font-medium">Loading...</div>
            <div v-else-if="!hasCharacters" class="text-center text-base-content/60 mt-4 font-medium">No more characters
            </div>
        </div>
    </div>
</template>