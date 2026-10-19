<script setup>
import { onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import api from '@/js/http/api'
import NavBar from './components/navbar/NavBar.vue'
import GeminiKeyBanner from './components/GeminiKeyBanner.vue'
import GlobalToast from './components/GlobalToast.vue'
import GlobalConfirm from './components/GlobalConfirm.vue'

const user = useUserStore()
const route = useRoute()
const router = useRouter()

onMounted(async () => {
    try {
        const res = await api.get('/api/user/account/get_user_info/')
        const data = res.data
        if (data.result) {
            user.setUserInfo(data.data)
        }
    } catch {
        // 未登录或 Token 失效在此忽略，由 finally 统一拦截
    } finally {
        user.setHasPulledUserInfo(true)
        if (route.meta.requiresAuth && !user.isLogin()) {
            router.replace({ name: 'login' })
        }
    }
})
</script>

<template>
    <NavBar>
        <GeminiKeyBanner />
        <router-view />
    </NavBar>
    <GlobalToast />
    <GlobalConfirm />
</template>
