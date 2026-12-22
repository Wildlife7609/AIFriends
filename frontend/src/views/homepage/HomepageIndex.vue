<script setup>
import { RotateCw, Sparkles, TriangleAlert } from '@lucide/vue'
import { ref, onMounted, onBeforeUnmount, nextTick, useTemplateRef, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import api from '@/js/http/api'
import Character from '@/components/character/Character.vue'

const characters = ref([])
const isLoading = ref(false)
const hasCharacters = ref(true)
const loadError = ref('')
const sentinelRef = useTemplateRef('sentinel-ref')
const router = useRouter()
const route = useRoute()

let observer = null

watch(() => route.query.q, () => {
    reset()
})

function checkSentinelVisible() {
    if (!sentinelRef.value) return false
    const rect = sentinelRef.value.getBoundingClientRect()
    return rect.top < window.innerHeight && rect.bottom > 0
}

async function loadMore() {
    if (isLoading.value || !hasCharacters.value) return
    isLoading.value = true
    loadError.value = ''
    let newCharacters = []
    let succeeded = false

    try {
        const res = await api.get('/api/homepage/index/', {
            params: {
                items_count: characters.value.length,
                search_query: route.query.q || '',
            }
        })
        if (res.data.result) {
            newCharacters = res.data.data || []
            succeeded = true
        } else {
            loadError.value = res.data.msg || 'Failed to load characters.'
        }
    } catch (err) {
        console.error(err)
        loadError.value = err.message
    } finally {
        isLoading.value = false
        if (succeeded) {
            if (newCharacters.length < 20) {
                hasCharacters.value = false
            }

            if (newCharacters.length > 0) {
                characters.value.push(...newCharacters)
                await nextTick()
                if (checkSentinelVisible()) {
                    await loadMore()
                }
            }
        }
    }
}

function reset() {
    characters.value = []
    hasCharacters.value = true
    loadError.value = ''
    loadMore()
}

const handleAuthorClick = (authorId) => {
    if (authorId) {
        router.push(`/space/${authorId}`)
    }
}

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
</script>

<template>
    <div class="min-h-screen py-8 px-4 sm:px-6 lg:px-8 w-full">
        <div class="max-w-7xl mx-auto space-y-8">

            <!-- Hero / Search Section -->
            <div class="flex flex-col items-center text-center space-y-6 mb-12">
                <h1
                    class="text-4xl md:text-5xl font-extrabold text-transparent bg-clip-text bg-gradient-to-r from-primary to-secondary drop-shadow-sm">
                    Discover Characters
                </h1>
                <p class="text-base-content/70 max-w-2xl text-lg">
                    Explore a diverse world of unique characters created by the community. Find your next favorite
                    companion today.
                </p>
            </div>

            <!-- Characters Grid -->
            <div class="flex flex-wrap justify-center sm:justify-start gap-8 mt-8">
                <Character v-for="character in characters" :key="character.id" :character="character"
                    @author-click="handleAuthorClick" class="w-full sm:w-72 shrink-0" />
            </div>

            <!-- Loading & Sentinel (kept mounted so IntersectionObserver stays attached across retries/resets) -->
            <div ref="sentinel-ref" class="h-4 mt-8 w-full"></div>

            <div v-if="isLoading" class="flex justify-center mt-4">
                <span class="loading loading-dots loading-lg text-primary"></span>
            </div>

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

            <div v-else-if="!hasCharacters"
                class="text-center text-base-content/50 mt-12 mb-24 font-medium flex flex-col items-center">
                <Sparkles class="h-12 w-12 mb-4 opacity-50" />
                <span>No more characters to discover.</span>
            </div>
        </div>
    </div>
</template>

<style scoped></style>