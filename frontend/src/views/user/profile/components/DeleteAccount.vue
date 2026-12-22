<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import api from '@/js/http/api'
import { useUserStore } from '@/stores/user'
import { useConfirmStore } from '@/stores/confirm'
import { useToastStore } from '@/stores/toast'

const router = useRouter()
const user = useUserStore()
const confirmDialog = useConfirmStore()
const toast = useToastStore()

const password = ref('')
const usernameConfirmation = ref('')
const errorMessage = ref('')
const isDeleting = ref(false)

async function handleDelete() {
    errorMessage.value = ''
    if (user.hasUsablePassword && !password.value) {
        errorMessage.value = 'Please enter your password.'
        return
    }
    if (!user.hasUsablePassword && usernameConfirmation.value.trim() !== user.username) {
        errorMessage.value = 'Please enter your username to confirm.'
        return
    }
    isDeleting.value = true
    let deleteRes
    try {
        let summaryRes
        try {
            // 先查清楚会删掉什么：自己的角色会一起删除，别人和这些角色的聊天也会消失
            summaryRes = await api.get('/api/user/account/delete/')
        } catch (err) {
            errorMessage.value = err.message
            return
        }

        const { characters, others_chats } = summaryRes.data.data
        let message = 'Your profile, chats, long-term memories, Gemini API key and everything else in your account will be permanently deleted.'
        if (characters > 0) {
            message += `\n\nThe ${characters} character${characters > 1 ? 's' : ''} you created will be deleted too`
            message += others_chats > 0
                ? `, along with ${others_chats} chat${others_chats > 1 ? 's' : ''} other people have with them.`
                : '.'
        }
        message += "\n\nThis can't be undone."
        const ok = await confirmDialog.ask({ title: 'Delete your account?', message, confirmText: 'Delete account' })
        if (!ok) return

        try {
            deleteRes = await api.post('/api/user/account/delete/', user.hasUsablePassword
                ? { password: password.value }
                : { username_confirmation: usernameConfirmation.value })
        } catch (err) {
            errorMessage.value = err.message
            return
        }
    } finally {
        isDeleting.value = false
        password.value = ''
        usernameConfirmation.value = ''
    }

    if (deleteRes.data.result) {
        user.logout()
        toast.show('Your account has been deleted')
        router.push({ name: 'homepage' })
    } else {
        errorMessage.value = deleteRes.data.msg || "Couldn't delete your account."
    }
}
</script>

<template>
    <form @submit.prevent="handleDelete">
        <p class="text-base-content/70">
            Permanently delete your account, your characters, chats and long-term memories. Other users' chats with your characters will also be deleted.
        </p>
        <p v-if="!user.hasUsablePassword" class="mt-3">Type your username to confirm: <strong class="select-all">{{ user.username }}</strong></p>
        <div class="flex flex-col sm:flex-row gap-4 mt-4">
            <input v-if="user.hasUsablePassword" v-model="password" type="password" autocomplete="current-password"
                :aria-invalid="!!errorMessage" placeholder="Your password"
                class="input input-bordered w-full sm:max-w-xs"
                :class="{ 'input-error': errorMessage }" @input="errorMessage = ''" />
            <input v-else v-model="usernameConfirmation" type="text" aria-label="Confirm your username" autocomplete="off"
                :aria-invalid="!!errorMessage" placeholder="Enter your username"
                class="input w-full sm:max-w-xs"
                :class="{ 'input-error': errorMessage }" @input="errorMessage = ''" />
            <button type="submit" :disabled="isDeleting" class="btn btn-error btn-outline px-6">
                <span v-if="isDeleting" class="loading loading-spinner loading-xs"></span>
                Delete Account
            </button>
        </div>
        <p v-if="errorMessage" role="alert" class="text-xs text-error mt-2">{{ errorMessage }}</p>
    </form>
</template>
