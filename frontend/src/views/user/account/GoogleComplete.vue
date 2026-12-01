<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { useBackgroundStore } from '@/stores/background'
import api from '@/js/http/api'

const route = useRoute()
const user = useUserStore()
const background = useBackgroundStore()
const loading = ref(true)
const error = ref('')

onMounted(async () => {
    try {
        // The shared API interceptor refreshes the HttpOnly cookie if needed.
        const { data } = await api.get('/api/user/account/get_user_info/')
        if (!data.result) throw new Error('Could not finish signing in.')
        user.setUserInfo(data.data)
        background.load().catch(() => {})
    } catch {
        error.value = 'Could not finish Google sign-in. Please try again.'
    } finally {
        loading.value = false
    }
})
</script>

<template>
    <div class="flex justify-center items-center min-h-[70vh] p-6">
        <div class="card bg-base-200 shadow-xl w-full max-w-md">
            <div class="card-body">
                <p v-if="loading">Finishing sign-in…</p>
                <template v-else-if="error">
                    <div role="alert" class="alert">{{ error }}</div>
                    <RouterLink :to="{ name: 'login' }" class="btn">Back to sign in</RouterLink>
                </template>
                <template v-else>
                    <h1 class="card-title">{{ route.query.new === '1' ? 'Your new account is ready' : 'Welcome back' }}</h1>
                    <p v-if="route.query.new === '1'">Your Google sign-in created a separate account. You can change your username in Profile. If you lose access to your Google account, self-service account recovery is not currently available.</p>
                    <div class="card-actions justify-end mt-4">
                        <RouterLink :to="{ name: 'profile' }" class="btn">Profile</RouterLink>
                        <RouterLink :to="{ name: 'homepage' }" class="btn">Continue</RouterLink>
                    </div>
                </template>
            </div>
        </div>
    </div>
</template>
