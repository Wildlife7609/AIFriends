<script setup>
import { ref, onMounted } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { useBackgroundStore } from '@/stores/background'
import api from '@/js/http/api'
import { getApiErrorMessage } from '@/js/http/apiError.js'

const router = useRouter()
const route = useRoute()
const user = useUserStore()
const background = useBackgroundStore()
const username = ref('')
const password = ref('')
const errorMessage = ref('')
const isLoading = ref(false)
const googleEnabled = ref(false)
const csrfToken = ref('')

onMounted(async () => {
    const messages = {
        signup_closed: 'Registration is currently unavailable.',
        google_cancelled: 'Google sign-in was cancelled.',
        google_state_invalid: 'The sign-in request expired. Please try again.',
        google_error: 'Google sign-in failed. Please try again.',
    }
    if (route.query.error) errorMessage.value = messages[route.query.error] || 'Google sign-in failed. Please try again.'
    try {
        const { data } = await api.get('/api/user/account/google/config/')
        googleEnabled.value = data.enabled
        csrfToken.value = data.csrf_token
    } catch { /* Existing username sign-in remains available. */ }
})

async function handleLogin() {
    errorMessage.value = ''

    // 卫语句校验，扁平化流程
    if (!username.value.trim()) {
        errorMessage.value = 'Please fill in your username'
        return
    }
    if (!password.value.trim()) {
        errorMessage.value = 'Please fill in your password'
        return
    }

    try {
        isLoading.value = true
        const res = await api.post('/api/user/account/login/', {
            username: username.value.trim(),
            password: password.value
        })
        const data = res.data

        if (data.result) {
            user.setAccessToken(data.data.access_token)
            user.setUserInfo(data.data)
            background.load().catch(() => { })  // the account's background replaces this device's
            await router.push({ name: 'homepage' })
        } else {
            errorMessage.value = data.msg || 'Login failed'
        }
    } catch (error) {
        errorMessage.value = getApiErrorMessage(error, 'Login failed. Please try again.')
    } finally {
        isLoading.value = false
    }
}
</script>

<template>
    <div class="flex justify-center items-center min-h-[80vh] pb-[20vh] w-full">
        <div class="card card-border bg-base-200 shadow-2xl p-8 w-96 max-w-[92vw] card-animation">
            <!-- Header -->
            <div
                class="text-center text-5xl font-black tracking-tighter bg-gradient-to-r from-primary to-secondary bg-clip-text text-transparent">
                AIFriends
            </div>
            <div class="divider text-xs text-base-content/75 uppercase tracking-widest my-2">
                Sign in to continue
            </div>

            <!-- Form -->
            <form class="flex flex-col gap-2" @submit.prevent="handleLogin">
                <fieldset class="fieldset p-0">
                    <legend class="fieldset-legend text-base">Username</legend>
                    <input v-model="username" name="username" type="text" autocomplete="username"
                        class="input input-bordered input-primary w-full" placeholder="Enter your username" />
                </fieldset>
                <fieldset class="fieldset p-0">
                    <legend class="fieldset-legend text-base">Password</legend>
                    <input v-model="password" name="password" type="password" autocomplete="current-password"
                        class="input input-bordered input-primary w-full" placeholder="Enter your password" />
                </fieldset>

                <!-- Error from backend -->
                <div class="min-h-[1.25rem] text-error text-center text-sm">
                    <p v-if="errorMessage" class="m-0">{{ errorMessage }}</p>
                </div>

                <button type="submit" :disabled="isLoading" class="btn btn-primary w-full">
                    <span v-if="isLoading" class="loading loading-spinner loading-sm"></span>
                    Login
                </button>
            </form>

            <div v-if="googleEnabled" class="mt-4">
                <div class="divider">or</div>
                <form action="/accounts/google/login/" method="post">
                    <input type="hidden" name="csrfmiddlewaretoken" :value="csrfToken" />
                    <button type="submit" class="btn w-full">Continue with Google</button>
                </form>
                <p class="text-sm text-base-content/70 mt-2">The first sign-in with an unlinked Google account creates a
                    separate account. Existing users can link Google in Profile → Account Security.</p>
            </div>

            <!-- Footer -->
            <div class="flex items-center justify-between mt-4 text-sm">
                <span class="text-base-content/50">New here?</span>
                <RouterLink :to="{ name: 'register' }" class="btn btn-outline btn-primary btn-sm">
                    Register
                </RouterLink>
            </div>
        </div>
    </div>
</template>
<style scoped></style>
