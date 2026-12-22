<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { useBackgroundStore } from '@/stores/background'
import api from '@/js/http/api'
import { getApiErrorMessage } from '@/js/http/apiError.js'

const router = useRouter()
const user = useUserStore()
const background = useBackgroundStore()
const username = ref('')
const password = ref('')
const confirmPassword = ref('')
const errorMessage = ref('')
const isLoading = ref(false)

async function handleRegister() {
    errorMessage.value = ''

    // 卫语句校验
    if (!username.value.trim()) {
        errorMessage.value = 'Please fill in your username'
        return
    }
    if (!password.value.trim()) {
        errorMessage.value = 'Please fill in your password'
        return
    }
    if (password.value !== confirmPassword.value) {
        errorMessage.value = 'Passwords do not match'
        return
    }

    try {
        isLoading.value = true
        const res = await api.post('/api/user/account/register/', {
            username: username.value.trim(),
            password: password.value
        })
        const data = res.data

        if (data.result) {
            user.setAccessToken(data.data.access_token)
            user.setUserInfo(data.data)
            // A new account keeps the background picked before signing up
            background.update({ preset: background.preset, veil: background.veil }).catch(() => {})
            await router.push({ name: 'homepage' })
        } else {
            errorMessage.value = data.msg || 'Registration failed'
        }
    } catch (error) {
        errorMessage.value = getApiErrorMessage(error, 'Registration failed. Please try again.')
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
                Create your account
            </div>

            <!-- Form -->
            <form @submit.prevent="handleRegister" class="flex flex-col gap-2">
                <fieldset class="fieldset p-0">
                    <legend class="fieldset-legend text-base">Username</legend>
                    <input v-model="username" id="username" name="username" type="text" autocomplete="username"
                        class="input input-bordered input-primary w-full" placeholder="Enter your username" />
                </fieldset>
                <fieldset class="fieldset p-0">
                    <legend class="fieldset-legend text-base">Password</legend>
                    <input v-model="password" id="password" name="password" type="password" autocomplete="new-password"
                        class="input input-bordered input-primary w-full" placeholder="••••••••" />
                </fieldset>
                <fieldset class="fieldset p-0">
                    <legend class="fieldset-legend text-base">Confirm Password</legend>
                    <input v-model="confirmPassword" id="confirmPassword" name="confirmPassword" type="password"
                        autocomplete="new-password" class="input input-bordered input-primary w-full"
                        placeholder="••••••••" />
                </fieldset>

                <!-- Error -->
                <div class="min-h-[1.25rem] text-error text-center text-sm">
                    <p v-if="errorMessage" class="m-0">{{ errorMessage }}</p>
                </div>

                <button type="submit" :disabled="isLoading" class="btn btn-primary w-full text-base">
                    <span v-if="isLoading" class="loading loading-spinner loading-sm"></span>
                    Register
                </button>
            </form>

            <!-- Footer -->
            <div class="flex items-center justify-between mt-4 text-sm">
                <span class="text-base-content/50">Already have an account?</span>
                <RouterLink :to="{ name: 'login' }" class="btn btn-outline btn-primary btn-sm">
                    Login
                </RouterLink>
            </div>
        </div>
    </div>
</template>