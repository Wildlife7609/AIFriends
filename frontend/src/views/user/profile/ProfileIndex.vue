<script setup>
import { ref, onMounted, useTemplateRef, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { useToastStore } from '@/stores/toast'
import api from '@/js/http/api'

import Username from './components/Username.vue'
import Photo from '@/components/photo/Photo.vue'
import Profile from './components/Profile.vue'
import Password from './components/Password.vue'
import GeminiKey from './components/GeminiKey.vue'
import PhotoQuality from './components/PhotoQuality.vue'
import DeleteAccount from './components/DeleteAccount.vue'

// 从全局提示条跳转过来（/profile#gemini-key）时，直接滚动到 Key 设置卡片
const route = useRoute()
onMounted(() => {
    if (route.hash) document.querySelector(route.hash)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
})

const user = useUserStore()
const photoRef = useTemplateRef('photoRef')

const form = ref({
    username: user.username || '',
    profile: user.profile || ''
})

watch(() => [user.username, user.profile], ([newUsername, newProfile]) => {
    form.value.username = newUsername || ''
    form.value.profile = newProfile || ''
}, { immediate: true })

// Child components report through emit('toast', msg, isSuccess); all of it goes to the one global toast
const globalToast = useToastStore()
const showToast = (msg, isSuccess = true) => {
    globalToast.show(msg, isSuccess ? 'success' : 'error', isSuccess ? 2000 : 3000)
}

async function saveChanges() {
    try {
        const currentUsername = form.value.username?.trim()
        const currentProfile = form.value.profile?.trim()

        if (!currentUsername) {
            showToast('Please enter a username', false)
            return
        }
        if (!currentProfile) {
            showToast('Please enter a profile', false)
            return
        }

        const formData = new FormData()
        formData.append('username', currentUsername)
        formData.append('profile', currentProfile)

        const file = photoRef.value?.getUploadFile()
        if (file) {
            formData.append('photo', file)
        }

        const res = await api.post('/api/user/profile/update/', formData)
        const data = res.data

        if (data.result) {
            user.setUserInfo(data.data)
            showToast('Profile updated successfully!', true)
        } else {
            showToast(data.msg || 'Update failed', false)
        }
    } catch (error) {
        showToast(error.response?.data?.msg || error.message || 'Update failed', false)
    }
}
</script>

<template>
    <div class="flex flex-col items-center h-full p-6 bg-base-200/30 overflow-y-auto gap-8">
        <!-- Card 1: Personal Profile -->
        <div
            class="card bg-base-100 shadow-2xl w-full max-w-4xl border border-base-200/60 mt-8">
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
                        <Photo ref="photoRef" :photo="user.photo"></Photo>
                    </div>

                    <!-- Right Column: Details (2/3 width on large screens) -->
                    <div class="flex flex-col gap-6 lg:w-2/3">
                        <Username v-model="form.username" />
                        <Profile v-model="form.profile" />

                        <div class="card-actions justify-end mt-4 pt-6 border-t border-base-200">
                            <button class="btn btn-ghost hover:bg-base-200 transition-transform">Cancel</button>
                            <button @click="saveChanges"
                                class="btn btn-primary px-8">
                                Save Profile
                            </button>
                        </div>
                    </div>
                </div>
            </div>
        </div>

        <!-- Card 2: Gemini API Key (bring your own key) -->
        <div id="gemini-key"
            class="card bg-base-100 shadow-2xl w-full max-w-4xl border border-base-200/60">
            <div class="card-body p-8 sm:p-10">
                <div class="border-b border-base-200 pb-4 mb-8">
                    <h2
                        class="text-3xl font-extrabold bg-clip-text text-transparent bg-gradient-to-r from-primary to-secondary">
                        Gemini API Key
                    </h2>
                    <p class="text-base-content/60 mt-1">AIFriends runs on your own Google Gemini key, so you stay in control of usage and cost.</p>
                </div>

                <GeminiKey @toast="showToast" />
            </div>
        </div>

        <!-- Card 3: Photo quality (which image model photos use) -->
        <div
            class="card bg-base-100 shadow-2xl w-full max-w-4xl border border-base-200/60">
            <div class="card-body p-8 sm:p-10">
                <div class="border-b border-base-200 pb-4 mb-8">
                    <h2
                        class="text-3xl font-extrabold bg-clip-text text-transparent bg-gradient-to-r from-primary to-secondary">
                        Photo Quality
                    </h2>
                    <p class="text-base-content/60 mt-1">Choose between faster photos and higher quality ones.</p>
                </div>

                <PhotoQuality @toast="showToast" />
            </div>
        </div>

        <!-- Card 4: Account Security / Change Password -->
        <div
            class="card bg-base-100 shadow-2xl w-full max-w-4xl border border-base-200/60 mb-8">
            <div class="card-body p-8 sm:p-10">
                <div class="border-b border-base-200 pb-4 mb-8">
                    <h2
                        class="text-3xl font-extrabold bg-clip-text text-transparent bg-gradient-to-r from-primary to-secondary">
                        Account Security
                    </h2>
                    <p class="text-base-content/60 mt-1">Change your account password securely.</p>
                </div>

                <Password @toast="showToast" />
            </div>
        </div>

        <!-- Card 5: Delete Account -->
        <div class="card bg-base-100 shadow-2xl w-full max-w-4xl border border-error/30 mb-8">
            <div class="card-body p-8 sm:p-10">
                <div class="border-b border-base-200 pb-4 mb-6">
                    <h2 class="text-2xl font-extrabold text-error">Delete Account</h2>
                </div>

                <DeleteAccount @toast="showToast" />
            </div>
        </div>
    </div>
</template>

<style scoped></style>