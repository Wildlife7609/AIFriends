<script setup>
import { ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { useBackgroundStore } from '@/stores/background'
import { useFormErrors } from '@/composables/useFormErrors'
import api from '@/js/http/api'

const router = useRouter()
const user = useUserStore()
const background = useBackgroundStore()
const username = ref('')
const password = ref('')
const confirmPassword = ref('')
const { fieldErrors, formError, clear, clearField, setField, applyApiError } = useFormErrors()
const isLoading = ref(false)

watch(username, () => clearField('username'))
watch(password, () => {
    clearField('password')
    clearField('confirmPassword')
})
watch(confirmPassword, () => clearField('confirmPassword'))

async function handleRegister() {
    clear()

    let hasClientError = false
    if (!username.value.trim()) {
        setField('username', 'Please fill in your username.')
        hasClientError = true
    }
    if (!password.value.trim()) {
        setField('password', 'Please fill in your password.')
        hasClientError = true
    } else if (password.value.length < 6) {
        setField('password', 'The password must be at least 6 characters long.')
        hasClientError = true
    }
    if (password.value && password.value !== confirmPassword.value) {
        setField('confirmPassword', 'Passwords do not match.')
        hasClientError = true
    }
    if (hasClientError) return

    let data
    isLoading.value = true
    try {
        const res = await api.post('/api/user/account/register/', {
            username: username.value.trim(),
            password: password.value
        })
        data = res.data
    } catch (error) {
        applyApiError(error, ['username', 'password'])
        return
    } finally {
        isLoading.value = false
    }

    if (data.result) {
        user.setAccessToken(data.data.access_token)
        user.setUserInfo(data.data)
        // A new account keeps the background picked before signing up
        background.update({ preset: background.preset, veil: background.veil }).catch(() => {})
        await router.push({ name: 'homepage' })
    } else {
        formError.value = data.msg || 'Registration failed'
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
                        :aria-invalid="!!fieldErrors.username"
                        class="input input-bordered w-full"
                        :class="fieldErrors.username ? 'input-error' : 'input-primary'"
                        placeholder="Enter your username" />
                    <p v-if="fieldErrors.username" role="alert" class="text-xs text-error mt-1">
                        {{ fieldErrors.username }}
                    </p>
                </fieldset>
                <fieldset class="fieldset p-0">
                    <legend class="fieldset-legend text-base">Password</legend>
                    <input v-model="password" id="password" name="password" type="password" autocomplete="new-password"
                        :aria-invalid="!!fieldErrors.password"
                        class="input input-bordered w-full"
                        :class="fieldErrors.password ? 'input-error' : 'input-primary'"
                        placeholder="••••••••" />
                    <p v-if="fieldErrors.password" role="alert" class="text-xs text-error mt-1">
                        {{ fieldErrors.password }}
                    </p>
                </fieldset>
                <fieldset class="fieldset p-0">
                    <legend class="fieldset-legend text-base">Confirm Password</legend>
                    <input v-model="confirmPassword" id="confirmPassword" name="confirmPassword" type="password"
                        autocomplete="new-password" :aria-invalid="!!fieldErrors.confirmPassword"
                        class="input input-bordered w-full"
                        :class="fieldErrors.confirmPassword ? 'input-error' : 'input-primary'"
                        placeholder="••••••••" />
                    <p v-if="fieldErrors.confirmPassword" role="alert" class="text-xs text-error mt-1">
                        {{ fieldErrors.confirmPassword }}
                    </p>
                </fieldset>

                <!-- Form-level error -->
                <div class="min-h-[1.25rem] text-error text-center text-sm">
                    <p v-if="formError" role="alert" class="m-0">{{ formError }}</p>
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