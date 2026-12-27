<script setup>
import { ref, onMounted, useTemplateRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { useToastStore } from '@/stores/toast'
import { useFormErrors } from '@/composables/useFormErrors'
import { getUserInfo, updateProfile, validateProfileForm } from '@/modules/account.js'

import Username from './components/Username.vue'
import Photo from '@/components/photo/Photo.vue'
import Profile from './components/Profile.vue'
import Password from './components/Password.vue'
import SetPassword from './components/SetPassword.vue'
import GoogleAuth from './components/GoogleAuth.vue'
import GeminiKey from './components/GeminiKey.vue'
import DeleteAccount from './components/DeleteAccount.vue'

const GOOGLE_CONNECT_MESSAGES = {
    success: { msg: 'Google account connected successfully.', ok: true },
    already_connected: { msg: 'This Google account is already connected to your account.', ok: true },
    already_linked: { msg: 'This Google account is already linked to another account.', ok: false },
    already_has_google: { msg: 'Your account is already connected to a Google account. Disconnect it first to link another.', ok: false },
    cancelled: { msg: 'Google connection was cancelled.', ok: false },
    expired: { msg: 'The Google connection request expired. Please try again.', ok: false },
    error: { msg: 'Could not connect Google account. Please try again.', ok: false },
}

const GOOGLE_REAUTH_MESSAGES = {
    verified: { msg: 'Google identity verified. You can set your password now.', ok: true },
    mismatch: { msg: 'Please verify with the Google account linked to this account.', ok: false },
    cancelled: { msg: 'Google verification was cancelled.', ok: false },
    expired: { msg: 'Google verification expired. Please try again.', ok: false },
    error: { msg: 'Could not verify with Google. Please try again.', ok: false },
}

// 从全局提示条跳转过来（/profile#gemini-key）或 OAuth 回调跳回（/profile?google_connect=...#security）
const route = useRoute()
const router = useRouter()
onMounted(async () => {
    const connectCode = route.query.google_connect
    const reauthCode = route.query.google_reauth
    const nextQuery = { ...route.query }
    let shouldReplace = false
    let shouldRefreshUserInfo = false

    if (typeof connectCode === 'string' && connectCode) {
        shouldReplace = true
        delete nextQuery.google_connect
        if (connectCode === 'success' || connectCode === 'already_connected') {
            shouldRefreshUserInfo = true
        }
    }
    if (typeof reauthCode === 'string' && reauthCode) {
        shouldReplace = true
        delete nextQuery.google_reauth
        if (reauthCode === 'verified') {
            shouldRefreshUserInfo = true
        }
    }

    if (shouldRefreshUserInfo) {
        try {
            const userInfo = await getUserInfo()
            if (userInfo) user.setUserInfo(userInfo)
        } catch { /* Toast still informs the user of the callback result. */ }
    }

    if (typeof connectCode === 'string' && connectCode) {
        const entry = GOOGLE_CONNECT_MESSAGES[connectCode] || GOOGLE_CONNECT_MESSAGES.error
        showToast(entry.msg, entry.ok)
    }
    if (typeof reauthCode === 'string' && reauthCode) {
        const entry = GOOGLE_REAUTH_MESSAGES[reauthCode] || GOOGLE_REAUTH_MESSAGES.error
        showToast(entry.msg, entry.ok)
    }

    if (shouldReplace) {
        router.replace({ query: nextQuery, hash: route.hash }).catch(() => { })
    }
    if (route.hash) document.querySelector(route.hash)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
})

const user = useUserStore()
const photoRef = useTemplateRef('photoRef')

const form = ref({
    username: user.username || '',
    profile: user.profile || ''
})
const { fieldErrors, formError, clear, clearField, setField, applyApiError } = useFormErrors()

watch(() => [user.username, user.profile], ([newUsername, newProfile]) => {
    form.value.username = newUsername || ''
    form.value.profile = newProfile || ''
}, { immediate: true })

watch(() => form.value.username, () => clearField('username'))
watch(() => form.value.profile, () => clearField('profile'))

// Child components report through emit('toast', msg, isSuccess); all of it goes to the one global toast
const globalToast = useToastStore()
const showToast = (msg, isSuccess = true) => {
    globalToast.show(msg, isSuccess ? 'success' : 'error', isSuccess ? 2000 : 3000)
}

async function saveChanges() {
    clear()
    const errors = validateProfileForm(form.value)
    if (Object.keys(errors).length > 0) {
        for (const [field, msg] of Object.entries(errors)) setField(field, msg)
        return
    }

    try {
        const updated = await updateProfile({
            username: form.value.username,
            profile: form.value.profile,
            photoFile: photoRef.value?.getUploadFile() || null,
        })
        user.setProfile(updated)
        showToast('Profile updated successfully!', true)
    } catch (error) {
        applyApiError(error, ['username', 'profile', 'photo'])
    }
}
</script>

<template>
    <div class="flex flex-col items-center h-full p-6 bg-base-200/30 overflow-y-auto gap-8">
        <!-- Card 1: Personal Profile -->
        <div class="card bg-base-100 shadow-2xl w-full max-w-4xl border border-base-200/60 mt-8">
            <div class="card-body p-8 sm:p-10">
                <div class="border-b border-base-200 pb-4 mb-8">
                    <h2
                        class="text-3xl font-extrabold bg-clip-text text-transparent bg-gradient-to-r from-primary to-secondary">
                        Edit Profile
                    </h2>
                    <p class="text-base-content/60 mt-1">Update your personal information and bio.</p>
                </div>

                <div class="flex flex-col lg:flex-row gap-12">
                    <!-- Left Column: Photo (1/3 width on large screens) -->
                    <div class="flex flex-col items-center lg:w-1/3">
                        <Photo ref="photoRef" :photo="user.photo" label="Profile photo" :error="fieldErrors.photo"
                            @update-photo-file="clearField('photo')"></Photo>
                    </div>

                    <!-- Right Column: Details (2/3 width on large screens) -->
                    <div class="flex flex-col gap-6 lg:w-2/3">
                        <Username v-model="form.username" :error="fieldErrors.username" />
                        <Profile v-model="form.profile" :error="fieldErrors.profile" />

                        <p v-if="formError" role="alert" class="text-sm text-error">{{ formError }}</p>

                        <div class="card-actions justify-end mt-4 pt-6 border-t border-base-200">
                            <button class="btn btn-ghost hover:bg-base-200 transition-transform">Cancel</button>
                            <button @click="saveChanges" class="btn btn-primary px-8">
                                Save Profile
                            </button>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- Card 2: Gemini API Key (bring your own key) -->
        <div id="gemini-key" class="card bg-base-100 shadow-2xl w-full max-w-4xl border border-base-200/60">
            <div class="card-body p-8 sm:p-10">
                <div class="border-b border-base-200 pb-4 mb-8">
                    <h2
                        class="text-3xl font-extrabold bg-clip-text text-transparent bg-gradient-to-r from-primary to-secondary">
                        Gemini API Key
                    </h2>
                    <p class="text-base-content/60 mt-1">AIFriends runs on your own Google Gemini key, so you stay in
                        control of usage and cost.</p>
                </div>

                <GeminiKey @toast="showToast" />
            </div>
        </div>

        <!-- Card 3: Account Security / Sign-in Methods -->
        <div id="security" class="card bg-base-100 shadow-2xl w-full max-w-4xl border border-base-200/60 mb-8">
            <div class="card-body p-8 sm:p-10">
                <div class="border-b border-base-200 pb-4 mb-8">
                    <h2
                        class="text-3xl font-extrabold bg-clip-text text-transparent bg-gradient-to-r from-primary to-secondary">
                        Account Security
                    </h2>
                    <p class="text-base-content/60 mt-1">Manage your sign-in methods and account security.</p>
                </div>

                <!-- Sign-in Method 1: Password -->
                <div>
                    <div class="flex flex-wrap items-center justify-between gap-2 mb-4">
                        <h3 class="text-lg font-bold">Password</h3>
                        <span v-if="user.authMethods.password" class="badge badge-success badge-soft">Configured</span>
                        <span v-else class="badge badge-ghost">Not set</span>
                    </div>

                    <Password v-if="user.authMethods.password" @toast="showToast" />
                    <SetPassword v-else @toast="showToast" />
                </div>

                <!-- Sign-in Method 2: Google -->
                <div v-if="user.authMethods.google.enabled" class="mt-8 pt-8 border-t border-base-200">
                    <GoogleAuth @toast="showToast" />
                </div>
            </div>
        </div>

        <!-- Card 4: Delete Account -->
        <div class="card bg-base-100 shadow-2xl w-full max-w-4xl border border-error/30 mb-8">
            <div class="card-body p-8 sm:p-10">
                <div class="border-b border-base-200 pb-4 mb-6">
                    <h2 class="text-2xl font-extrabold text-error">Delete Account</h2>
                </div>

                <DeleteAccount />
            </div>
        </div>
    </div>
</template>

<style scoped></style>
