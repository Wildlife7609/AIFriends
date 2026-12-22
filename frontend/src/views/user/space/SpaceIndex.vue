<script setup>
import { Pencil, RotateCw, Trash2, TriangleAlert } from '@lucide/vue'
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
const loadError = ref('')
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
    loadError.value = ''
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
    loadError.value = '';
    let newCharacters = []
    let succeeded = false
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
            succeeded = true
        } else {
            loadError.value = data.msg || 'Failed to load characters.'
        }
    } catch (err) {
        console.error('Failed to load characters:', err)
        loadError.value = err.message
    } finally {
        isLoading.value = false;
        if (succeeded) {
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
}

let observer = null
onMounted(async () => {
    await loadMore()

    observer = new IntersectionObserver(
        entries => {
            entries.forEach(entry => {
                if (entry.isIntersecting && !loadError.value) {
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
    let res
    try {
        res = await api.post('/api/create/character/remove/', {
            character_id: id
        });
    } catch (err) {
        console.error(err);
        toast.show(err.message, 'error', 4000)
        return
    }

    if (res.data.result) {
        removeCharacter(id);
        toast.show(`${name} deleted`)
    } else {
        toast.show(res.data.msg || "Couldn't delete the character. Please try again.", 'error', 4000)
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
                    @author-click="handleAuthorClick" class="w-72 shrink-0">
                    <template #actions v-if="isSpaceOwner">
                        <button @click.stop="handleUpdate(character.id)"
                            class="btn btn-circle btn-sm bg-white/20 hover:bg-white/40 text-white border-white/30 backdrop-blur-md shadow-md transition-colors"
                            title="Update">
                            <Pencil class="h-4 w-4 drop-shadow-md" />
                        </button>
                        <button @click.stop="handleDelete(character.id)"
                            class="btn btn-circle btn-sm bg-error/80 hover:bg-error text-error-content border-white/30 backdrop-blur-md shadow-md transition-colors"
                            title="Delete">
                            <Trash2 class="h-4 w-4 drop-shadow-md" />
                        </button>
                    </template>
                </Character>
            </div>
            <div ref="sentinel-ref" class="h-2"></div>
            <div v-if="isLoading" class="text-center text-base-content/60 mt-4 font-medium">Loading...</div>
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
            <div v-else-if="!hasCharacters" class="text-center text-base-content/60 mt-4 font-medium">No more characters
            </div>
        </div>
    </div>
</template>