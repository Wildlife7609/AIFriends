<script setup>
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import UserProfileIcon from './icons/UserProfile.vue'
import UserLogoutIcon from './icons/UserLogout.vue'
import api from "@/js/http/api.js"

const user = useUserStore()
const router = useRouter()

const closeMenu = () => {
    const element = document.activeElement
    if (element && element instanceof HTMLElement) element.blur()
}

async function handleLogout() {
    try {
        await api.post('/api/user/account/logout/')
    } catch (error) {
        console.error('Logout error:', error)
    } finally {
        user.logout()
        router.push({ name: 'homepage' })
    }
}
</script>

<template>
    <div class="dropdown dropdown-end">
        <div tabindex="0" role="button"
            class="avatar btn btn-circle btn-ghost hover:bg-base-200 transition-colors mr-2 w-10 h-10">
            <div class="w-10 rounded-full ring ring-base-300 ring-offset-base-100 ring-offset-1">
                <img :src="user.photo" />
            </div>
        </div>
        <ul tabindex="-1"
            class="dropdown-content menu bg-base-100/95 backdrop-blur-xl rounded-box z-1 w-60 p-2 shadow-2xl mt-4 border border-base-200/50">
            <li class="mb-2">
                <RouterLink @click="closeMenu" :to="{ name: 'user-space', params: { user_id: user.id } }"
                    class="group flex items-center justify-between py-2.5 px-3 hover:bg-base-200/60 rounded-field transition-all">
                    <div class="flex items-center gap-3 min-w-0">
                        <div class="avatar shrink-0">
                            <div class="w-11 h-11 rounded-full ring-2 ring-primary/40 ring-offset-base-100 ring-offset-2">
                                <img :src="user.photo" alt="avatar" />
                            </div>
                        </div>
                        <div class="flex flex-col justify-center min-w-0">
                            <span class="text-base font-bold line-clamp-1 break-all leading-tight">{{ user.username }}</span>
                            <span class="text-xs text-primary font-medium mt-0.5">User Space</span>
                        </div>
                    </div>
                    <svg xmlns="http://www.w3.org/2000/svg"
                        class="size-4 text-base-content/40 group-hover:text-primary group-hover:translate-x-0.5 transition-all shrink-0 ml-1"
                        fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2.2">
                        <path stroke-linecap="round" stroke-linejoin="round" d="m8.25 4.5 7.5 7.5-7.5 7.5" />
                    </svg>
                </RouterLink>
            </li>
            <div class="divider my-0 px-2 opacity-50"></div>
            <li class="mt-1">
                <RouterLink @click="closeMenu" :to="{ name: 'profile' }"
                    class="group text-base font-medium py-3 px-3 flex items-center gap-4 hover:bg-primary/10 hover:text-primary rounded-field transition-colors">
                    <UserProfileIcon class="w-[22px] h-[22px] opacity-70 group-hover:opacity-100 transition-opacity" />
                    Profile
                </RouterLink>
            </li>
            <div class="divider my-1 px-2 opacity-50"></div>
            <li class="mb-1">
                <a @click="handleLogout"
                    class="group text-base font-medium py-3 px-3 flex items-center gap-4 text-error hover:bg-error/10 hover:text-error rounded-field transition-colors">
                    <UserLogoutIcon class="w-[22px] h-[22px] opacity-80 group-hover:opacity-100 transition-opacity" />
                    Logout
                </a>
            </li>
        </ul>
    </div>
</template>

<style scoped></style>