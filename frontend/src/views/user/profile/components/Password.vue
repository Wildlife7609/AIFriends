<script setup>
import { ref } from 'vue'
import api from '@/js/http/api.js'

const emit = defineEmits(['toast'])

const oldPassword = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const isLoading = ref(false)

async function handleChangePassword() {
    if (!oldPassword.value) {
        emit('toast', 'Please enter your current password', false)
        return
    }
    if (!newPassword.value) {
        emit('toast', 'Please enter a new password', false)
        return
    }
    if (newPassword.value.length < 6) {
        emit('toast', 'New password must be at least 6 characters long', false)
        return
    }
    if (newPassword.value !== confirmPassword.value) {
        emit('toast', 'New passwords do not match', false)
        return
    }

    try {
        isLoading.value = true
        const res = await api.post('/api/user/account/change_password/', {
            old_password: oldPassword.value,
            new_password: newPassword.value
        })

        if (res.data.result) {
            emit('toast', 'Password updated successfully!', true)
            oldPassword.value = ''
            newPassword.value = ''
            confirmPassword.value = ''
        } else {
            emit('toast', res.data.msg || 'Failed to update password', false)
        }
    } catch (err) {
        const msg = err.response?.data?.msg || err.message || 'An error occurred'
        emit('toast', msg, false)
    } finally {
        isLoading.value = false
    }
}
</script>

<template>
    <div>
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-6">
            <div class="form-control w-full">
                <label class="label">
                    <span class="label-text font-semibold text-base-content/80">Current Password</span>
                </label>
                <input v-model="oldPassword" type="password" placeholder="Enter current password"
                    class="input input-bordered input-primary w-full bg-base-100/50 focus:bg-base-100 transition-shadow shadow-sm focus:shadow-md" />
            </div>

            <div class="form-control w-full">
                <label class="label">
                    <span class="label-text font-semibold text-base-content/80">New Password</span>
                </label>
                <input v-model="newPassword" type="password" placeholder="Min 6 characters"
                    class="input input-bordered input-primary w-full bg-base-100/50 focus:bg-base-100 transition-shadow shadow-sm focus:shadow-md" />
            </div>

            <div class="form-control w-full">
                <label class="label">
                    <span class="label-text font-semibold text-base-content/80">Confirm New Password</span>
                </label>
                <input v-model="confirmPassword" type="password" placeholder="Re-enter new password"
                    class="input input-bordered input-primary w-full bg-base-100/50 focus:bg-base-100 transition-shadow shadow-sm focus:shadow-md" />
            </div>
        </div>

        <div class="card-actions justify-end mt-6 pt-6 border-t border-base-200">
            <button @click="handleChangePassword" :disabled="isLoading"
                class="btn btn-primary px-8 shadow-lg shadow-primary/30 hover:scale-[1.02] transition-transform">
                <span v-if="isLoading" class="loading loading-spinner loading-xs"></span>
                Update Password
            </button>
        </div>
    </div>
</template>
