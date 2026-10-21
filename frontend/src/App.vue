<script setup>
import { onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import api from '@/js/http/api'
import NavBar from './components/navbar/NavBar.vue'
import GeminiKeyBanner from './components/GeminiKeyBanner.vue'
import GlobalToast from './components/GlobalToast.vue'
import GlobalConfirm from './components/GlobalConfirm.vue'
import AppBackground from './components/AppBackground.vue'
import { useBackgroundStore } from '@/stores/background'

const user = useUserStore()
const background = useBackgroundStore()
const route = useRoute()
const router = useRouter()

onMounted(async () => {
    try {
        const res = await api.get('/api/user/account/get_user_info/')
        const data = res.data
        if (data.result) {
            user.setUserInfo(data.data)
            // The page already shows the cached background; this brings in changes made on another device
            background.load().catch(() => {})
        }
    } catch (err) {
        // 未登录或 Token 失效在此忽略，由 finally 统一拦截。
        // 换到了新 Token 却仍然 401（账号已删除或停用）：不能停在"已登录但没有用户信息"的状态
        if (err.response?.status === 401) user.logout()
    } finally {
        user.setHasPulledUserInfo(true)
        // The session ran out while away: the cached image belongs to that account
        if (!user.isLogin()) background.forgetAccountImage()
        if (route.meta.requiresAuth && !user.isLogin()) {
            router.replace({ name: 'login' })
        }
    }
})
</script>

<template>
    <AppBackground />
    <NavBar>
        <GeminiKeyBanner />
        <router-view />
    </NavBar>
    <GlobalToast />
    <GlobalConfirm />
</template>
