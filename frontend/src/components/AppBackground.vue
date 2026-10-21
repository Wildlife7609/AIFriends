<script setup>
import { watch } from 'vue'
import { useBackgroundStore } from '@/stores/background'
import { useUserStore } from '@/stores/user'

const background = useBackgroundStore()
const user = useUserStore()

// Only on an actual logout, not while the page is still finding out who is logged in
watch(() => user.isLogin(), (loggedIn, wasLoggedIn) => {
    if (wasLoggedIn && !loggedIn) background.forgetAccountImage()
})
</script>

<template>
    <!-- Behind everything: the picture, slightly blurred so it stays scenery, under a veil of the theme's background
         color so text stays readable. The picture overhangs by 1.5rem so the blur has no soft edge. -->
    <div v-if="background.current" class="fixed inset-0 -z-10 overflow-hidden pointer-events-none" aria-hidden="true">
        <div class="absolute -inset-6 bg-cover bg-center blur-[3px]"
            :style="{ backgroundImage: `url(${background.current.src})` }"></div>
        <div class="absolute inset-0"
            :style="{ backgroundColor: `color-mix(in oklab, var(--color-base-100) ${background.current.veil}%, transparent)` }">
        </div>
    </div>
</template>
