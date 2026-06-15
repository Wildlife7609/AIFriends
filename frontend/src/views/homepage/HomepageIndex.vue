<script setup>
import { ref, onMounted, onBeforeMount, nextTick, useTemplateRef, watch } from 'vue';
import { useRouter, useRoute } from 'vue-router';
import api from '@/js/http/api';
import Character from '@/components/character/Character.vue';

const characters = ref([])
const isLoading = ref(false)
const hasCharacters = ref(true)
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
    if (isLoading.value || !hasCharacters.value) return;
    isLoading.value = true;
    let newCharacters = []
    
    try {
        const res = await api.get('/api/homepage/index/', {
            params: {
                items_count: characters.value.length,
                search_query: route.query.q || '',
            }
        })
        const data = res.data
        if (data.result === true) {
            newCharacters = data.data || []
        }
    } catch (err) {
        console.error(err)
    } finally {
        isLoading.value = false;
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

function reset() {
    characters.value = []
    hasCharacters.value = true
    loadMore()
}

function removeCharacter(characterId) {
    characters.value = characters.value.filter(c => c.id !== characterId)
}

const handleAuthorClick = (authorId) => {
    if (authorId) {
        router.push(`/space/${authorId}`);
    }
}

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

onBeforeMount(() => {
    observer?.disconnect()
})
</script>

<template>
    <div class="min-h-screen py-8 px-4 sm:px-6 lg:px-8 w-full">
        <div class="max-w-7xl mx-auto space-y-8">
            
            <!-- Hero / Search Section -->
            <div class="flex flex-col items-center text-center space-y-6 mb-12">
                <h1 class="text-4xl md:text-5xl font-extrabold text-transparent bg-clip-text bg-gradient-to-r from-primary to-secondary drop-shadow-sm">
                    Discover Characters
                </h1>
                <p class="text-base-content/70 max-w-2xl text-lg">
                    Explore a diverse world of unique characters created by the community. Find your next favorite companion today.
                </p>
            </div>

            <!-- Characters Grid -->
            <div class="flex flex-wrap justify-center sm:justify-start gap-8 mt-8">
                <Character 
                    v-for="character in characters" 
                    :key="character.id" 
                    :character="character"
                    :showActions="false"
                    @author-click="handleAuthorClick" 
                    class="w-full sm:w-72 shrink-0" 
                />
            </div>

            <!-- Loading & Sentinel -->
            <div ref="sentinel-ref" class="h-4 mt-8 w-full"></div>
            
            <div v-if="isLoading" class="flex justify-center mt-4">
                <span class="loading loading-dots loading-lg text-primary"></span>
            </div>
            
            <div v-else-if="!hasCharacters" class="text-center text-base-content/50 mt-12 mb-24 font-medium flex flex-col items-center">
                <svg xmlns="http://www.w3.org/2000/svg" class="h-12 w-12 mb-4 opacity-50" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                  <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M19.428 15.428a2 2 0 00-1.022-.547l-2.387-.477a6 6 0 00-3.86.517l-.318.158a6 6 0 01-3.86.517L6.05 15.21a2 2 0 00-1.806.547M8 4h8l-1 1v5.172a2 2 0 00.586 1.414l5 5c1.26 1.26.367 3.414-1.415 3.414H4.828c-1.782 0-2.674-2.154-1.414-3.414l5-5A2 2 0 009 10.172V5L8 4z" />
                </svg>
                <span>No more characters to discover.</span>
            </div>
        </div>
    </div>
</template>

<style scoped></style>