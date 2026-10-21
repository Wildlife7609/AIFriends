<script setup>
import { ref, onMounted, watch } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { Menu, House, Users, SquarePlus, Search, Palette, Check, ImageIcon } from '@lucide/vue'
import UserMenu from './UserMenu.vue'
import BackgroundModal from './BackgroundModal.vue'
import { useBackgroundStore } from '@/stores/background'

const user = useUserStore()
const background = useBackgroundStore()
const router = useRouter()
const route = useRoute()

const searchQuery = ref(route.query.q || '')

watch(() => route.query.q, (newQ) => {
    searchQuery.value = newQ || ''
}, { immediate: true })

// On phones the search box is a button that opens a row under the navbar
const mobileSearchOpen = ref(false)

const handleSearch = () => {
    mobileSearchOpen.value = false
    const query = searchQuery.value.trim()
    if (query) {
        router.push({ name: 'homepage', query: { q: query } })
    } else {
        router.push({ name: 'homepage' })
    }
}

// Keep in sync with the themes list in assets/main.css.
// Every theme's primary and secondary read at least 3:1 on its background (headings use them as text);
// cupcake was dropped for failing that (1.4:1). nord's secondary is 2.3:1 but only ends the heading gradients.
const themes = [
    'light',
    'fantasy',
    'garden',
    'nord',
    'forest',
    'sunset',
    'dim',
    'dracula',
]

// A theme saved before it was removed from the list falls back to light
const savedTheme = localStorage.getItem('theme')
const currentTheme = ref(themes.includes(savedTheme) ? savedTheme : 'light')

const changeTheme = (theme) => {
    currentTheme.value = theme
    background.theme = theme
    localStorage.setItem('theme', theme)
    document.documentElement.setAttribute('data-theme', theme)
}

onMounted(() => {
    background.theme = currentTheme.value
    document.documentElement.setAttribute('data-theme', currentTheme.value)
})

const backgroundModalOpen = ref(false)
</script>

<template>
    <div class="drawer lg:drawer-open">
        <input id="sidebar-toggle" type="checkbox" class="drawer-toggle" />
        <div class="drawer-content flex flex-col min-h-screen">
            <!-- Navbar -->
            <!-- navbar-start/end default to 50% width each, which overflows phones once the search box sits between them -->
            <nav
                class="navbar sticky top-0 z-45 w-full bg-base-100/60 backdrop-blur-md border-b border-base-content/10 shadow-md px-2 sm:px-4 gap-1">
                <div class="navbar-start w-auto shrink-0">
                    <label for="sidebar-toggle" aria-label="open sidebar" class="btn btn-circle btn-ghost">
                        <!-- Sidebar toggle icon -->
                        <Menu class="w-5 h-5" />
                    </label>
                    <div
                        class="px-1 sm:px-2 font-black text-xl sm:text-2xl bg-gradient-to-r from-primary to-secondary bg-clip-text text-transparent tracking-tight">
                        AIFriends</div>
                </div>
                <div class="navbar-center hidden sm:flex flex-1 min-w-0 justify-center px-2">
                    <div class="join w-full max-w-xl flex justify-center items-center">
                        <input v-model="searchQuery" @keyup.enter="handleSearch"
                            class="input input-bordered join-item w-full gap-0 focus:outline-none transition-all"
                            placeholder="Search characters or profiles..." />
                        <button @click="handleSearch" aria-label="Search"
                            class="btn btn-primary join-item">
                            <Search class="w-5 h-5" />
                            <span class="hidden md:inline">Search</span>
                        </button>
                    </div>
                </div>

                <div class="navbar-end w-auto ml-auto shrink-0 gap-1">
                    <button type="button" class="btn btn-circle btn-ghost sm:hidden" aria-label="Search"
                        :aria-expanded="mobileSearchOpen" @click="mobileSearchOpen = !mobileSearchOpen">
                        <Search class="w-5 h-5" />
                    </button>

                    <!-- Dynamic Theme Selector -->
                    <div class="dropdown dropdown-end">
                        <div tabindex="0" role="button" class="btn btn-circle btn-ghost tooltip tooltip-bottom"
                            data-tip="Change Theme" aria-label="Change theme">
                            <Palette class="w-5 h-5" />
                        </div>
                        <ul tabindex="0"
                            class="dropdown-content menu bg-base-200 rounded-box z-50 w-52 p-2 shadow-2xl max-h-80 overflow-y-auto border border-base-300">
                            <li v-for="t in themes" :key="t">
                                <button :class="{ 'bg-primary text-primary-content': currentTheme === t }"
                                    @click="changeTheme(t)" class="capitalize justify-between">
                                    {{ t }}
                                    <Check v-if="currentTheme === t" class="w-4 h-4" />
                                </button>
                            </li>
                        </ul>
                    </div>

                    <!-- Background picker (guests can pick a preset too, so it lives here rather than in Profile) -->
                    <button type="button" class="btn btn-circle btn-ghost tooltip tooltip-bottom"
                        data-tip="Change Background" aria-label="Change background" @click="backgroundModalOpen = true">
                        <ImageIcon class="w-5 h-5" />
                    </button>
                    <BackgroundModal v-model:open="backgroundModalOpen" />

                    <!-- Show skeleton while pulling user info -->
                    <template v-if="!user.hasPulledUserInfo">
                        <div class="flex items-center">
                            <!-- Skeleton for Create button -->
                            <div class="skeleton w-24 h-10 rounded-field shrink-0 mr-4 hidden md:block"></div>
                            <!-- Skeleton for Avatar -->
                            <div class="skeleton w-10 h-10 rounded-full shrink-0 mr-2"></div>
                        </div>
                    </template>

                    <!-- Show Login button when not logged in -->
                    <template v-else-if="!user.isLogin()">
                        <RouterLink :to="{ name: 'login' }"
                            class="btn btn-primary px-5">
                            Login
                        </RouterLink>
                    </template>

                    <!-- Show user action buttons when logged in -->
                    <template v-else-if="user.isLogin()">
                        <!-- Hidden on phones to leave room for the avatar; the sidebar (☰) has Create too -->
                        <RouterLink :to="{ name: 'create' }"
                            class="btn btn-ghost hover:text-primary tooltip tooltip-bottom md:mr-2 hidden sm:inline-flex"
                            data-tip="Create Character" aria-label="Create character" exact-active-class="btn-active text-primary">
                            <SquarePlus class="w-5 h-5" />
                            <span class="font-semibold hidden md:inline">Create</span>
                        </RouterLink>

                        <UserMenu />
                    </template>
                </div>

                <!-- Phone search row, opened by the search button -->
                <div v-if="mobileSearchOpen"
                    class="sm:hidden absolute left-0 right-0 top-full px-2 py-2 bg-base-100 border-b border-base-300 shadow-md">
                    <div class="join w-full">
                        <input v-model="searchQuery" @keyup.enter="handleSearch" aria-label="Search characters or profiles"
                            class="input input-bordered join-item w-full focus:outline-none"
                            placeholder="Search characters or profiles..." />
                        <button @click="handleSearch" aria-label="Search" class="btn btn-primary join-item">
                            <Search class="w-5 h-5" />
                        </button>
                    </div>
                </div>
            </nav>
            <!-- Page content here -->
            <div class="grow">
                <slot></slot>
            </div>
        </div>

        <div class="drawer-side is-drawer-close:overflow-visible z-50">
            <label for="sidebar-toggle" aria-label="close sidebar" class="drawer-overlay"></label>
            <div
                class="flex min-h-full flex-col items-start bg-base-200 lg:bg-base-200/75 border-r border-base-content/10 is-drawer-close:w-16 is-drawer-open:w-64 transition-[width] duration-300">
                <!-- See-through only on desktop, where the sidebar sits beside the page over the (already blurred) background;
                     on phones it slides over the page, so it is solid. No backdrop-blur: on a tall strip it made the edge
                     flicker, and only width animates. -->
                <!-- Collapsed width w-16: minus the menu padding each item gets 48px = 14px padding (px-3.5) + 20px icon + 14px,
                     so the icon sits centered and the highlight keeps the same gap on both sides -->
                <ul class="menu w-full grow p-2 gap-1">
                    <!-- List item -->
                    <li>
                        <RouterLink :to="{ name: 'homepage' }"
                            class="is-drawer-close:tooltip is-drawer-close:tooltip-right py-3 px-3.5 rounded-field hover:bg-primary hover:text-primary-content transition-all duration-200"
                            active-class="bg-base-300 text-base-content font-bold" data-tip="Homepage">
                            <House class="w-5 h-5" />
                            <span class="is-drawer-close:hidden text-base font-medium whitespace-nowrap">Homepage</span>
                        </RouterLink>
                    </li>

                    <li>
                        <RouterLink :to="{ name: 'friend' }"
                            class="is-drawer-close:tooltip is-drawer-close:tooltip-right py-3 px-3.5 rounded-field hover:bg-primary hover:text-primary-content transition-all duration-200"
                            active-class="bg-base-300 text-base-content font-bold" data-tip="Friends">
                            <Users class="w-5 h-5" />
                            <span class="is-drawer-close:hidden text-base font-medium whitespace-nowrap">Friends</span>
                        </RouterLink>
                    </li>

                    <li>
                        <RouterLink :to="{ name: 'create' }"
                            class="is-drawer-close:tooltip is-drawer-close:tooltip-right py-3 px-3.5 rounded-field hover:bg-primary hover:text-primary-content transition-all duration-200"
                            active-class="bg-base-300 text-base-content font-bold" data-tip="Create Character">
                            <SquarePlus class="w-5 h-5" />
                            <span class="is-drawer-close:hidden text-base font-medium whitespace-nowrap">Create</span>
                        </RouterLink>
                    </li>
                </ul>
            </div>
        </div>
    </div>
</template>

<style scoped></style>
