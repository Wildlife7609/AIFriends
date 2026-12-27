<script setup>
import { nextTick, ref, useTemplateRef, watch } from 'vue'
import { useUserStore } from '@/stores/user'
import { disconnectGoogle, initGoogleConnect } from '@/modules/account.js'

const emit = defineEmits(['toast'])

const user = useUserStore()
const showConnectForm = ref(false)
const showDisconnectForm = ref(false)
const password = ref('')
const errorMessage = ref('')
const isSubmitting = ref(false)
const csrfToken = ref('')
const connectToken = ref('')
const oauthFormRef = useTemplateRef('oauthFormRef')

watch(password, () => {
    if (errorMessage.value) errorMessage.value = ''
})

function openConnectForm() {
    password.value = ''
    errorMessage.value = ''
    showConnectForm.value = true
}

function cancelConnectForm() {
    password.value = ''
    errorMessage.value = ''
    showConnectForm.value = false
}

function openDisconnectForm() {
    password.value = ''
    errorMessage.value = ''
    showDisconnectForm.value = true
}

function cancelDisconnectForm() {
    password.value = ''
    errorMessage.value = ''
    showDisconnectForm.value = false
}

async function handleConnectSubmit() {
    errorMessage.value = ''
    if (!password.value || !password.value.trim()) {
        errorMessage.value = 'Please enter your current password.'
        return
    }
    if (password.value !== password.value.trim()) {
        errorMessage.value = 'Password cannot start or end with spaces.'
        return
    }
    isSubmitting.value = true
    try {
        const tokens = await initGoogleConnect(password.value)
        csrfToken.value = tokens.csrfToken
        connectToken.value = tokens.connectToken
        password.value = ''
        await nextTick()
        if (oauthFormRef.value) {
            oauthFormRef.value.submit()
            return
        }
        isSubmitting.value = false
    } catch (err) {
        errorMessage.value = err.message
        isSubmitting.value = false
    }
}

async function handleDisconnectSubmit() {
    errorMessage.value = ''
    if (!password.value || !password.value.trim()) {
        errorMessage.value = 'Please enter your current password.'
        return
    }
    if (password.value !== password.value.trim()) {
        errorMessage.value = 'Password cannot start or end with spaces.'
        return
    }
    isSubmitting.value = true
    try {
        const data = await disconnectGoogle(password.value)
        if (data?.access_token) user.setAccessToken(data.access_token)
        if (data?.auth_methods) user.setAuthMethods(data.auth_methods)
        password.value = ''
        showDisconnectForm.value = false
        emit('toast', 'Google account disconnected.', true)
    } catch (err) {
        errorMessage.value = err.message
    } finally {
        isSubmitting.value = false
    }
}
</script>

<template>
    <div>
        <div class="flex flex-wrap items-center justify-between gap-2 mb-3">
            <h3 class="text-lg font-bold">Google</h3>
            <span v-if="user.authMethods.google.connected" class="badge badge-success badge-soft">Connected</span>
            <span v-else class="badge badge-ghost">Not connected</span>
        </div>

        <div v-if="user.authMethods.google.connected" class="space-y-4">
            <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                <div class="space-y-1">
                    <p class="text-sm text-base-content/80">
                        Connected<span v-if="user.authMethods.google.email"> · {{ user.authMethods.google.email }}</span>
                    </p>
                    <p v-if="!user.authMethods.password" class="text-sm text-base-content/60">
                        Set a password before disconnecting Google so you can still sign in to your account.
                    </p>
                </div>
                <button v-if="!user.authMethods.password" type="button" disabled class="btn btn-outline btn-error btn-sm">
                    Disconnect
                </button>
                <button v-else-if="!showDisconnectForm" type="button" class="btn btn-outline btn-error btn-sm"
                    @click="openDisconnectForm">
                    Disconnect
                </button>
            </div>

            <form v-if="user.authMethods.password && showDisconnectForm" @submit.prevent="handleDisconnectSubmit"
                class="p-4 rounded-box bg-base-200/50 border border-base-200 space-y-4">
                <fieldset class="fieldset p-0">
                    <legend class="fieldset-legend font-semibold text-base-content/80">
                        Confirm Current Password
                    </legend>
                    <input v-model="password" type="password" autocomplete="current-password"
                        :aria-invalid="!!errorMessage"
                        placeholder="Enter your current password to disconnect Google"
                        class="input input-bordered w-full max-w-md"
                        :class="{ 'input-error': errorMessage }" />
                    <p v-if="errorMessage" role="alert" class="text-xs text-error mt-1">{{ errorMessage }}</p>
                </fieldset>
                <div class="flex flex-wrap items-center gap-2">
                    <button type="submit" :disabled="isSubmitting" class="btn btn-error btn-sm">
                        <span v-if="isSubmitting" class="loading loading-spinner loading-xs"></span>
                        Disconnect Google
                    </button>
                    <button type="button" :disabled="isSubmitting" class="btn btn-ghost btn-sm"
                        @click="cancelDisconnectForm">
                        Cancel
                    </button>
                </div>
            </form>
        </div>

        <div v-else class="space-y-4">
            <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                <p class="text-sm text-base-content/70">
                    Connect your Google account so you can also sign in with Google.
                </p>
                <button v-if="!showConnectForm" type="button" class="btn btn-sm" @click="openConnectForm">
                    Connect Google
                </button>
            </div>

            <form v-if="showConnectForm" @submit.prevent="handleConnectSubmit"
                class="p-4 rounded-box bg-base-200/50 border border-base-200 space-y-4">
                <fieldset class="fieldset p-0">
                    <legend class="fieldset-legend font-semibold text-base-content/80">
                        Confirm Current Password
                    </legend>
                    <input v-model="password" type="password" autocomplete="current-password"
                        :aria-invalid="!!errorMessage"
                        placeholder="Enter your current password to continue"
                        class="input input-bordered w-full max-w-md"
                        :class="{ 'input-error': errorMessage }" />
                    <p v-if="errorMessage" role="alert" class="text-xs text-error mt-1">{{ errorMessage }}</p>
                </fieldset>
                <div class="flex flex-wrap items-center gap-2">
                    <button type="submit" :disabled="isSubmitting" class="btn btn-primary btn-sm">
                        <span v-if="isSubmitting" class="loading loading-spinner loading-xs"></span>
                        Continue with Google
                    </button>
                    <button type="button" :disabled="isSubmitting" class="btn btn-ghost btn-sm"
                        @click="cancelConnectForm">
                        Cancel
                    </button>
                </div>
            </form>

            <form ref="oauthFormRef" action="/accounts/google/connect/" method="post" class="hidden">
                <input type="hidden" name="csrfmiddlewaretoken" :value="csrfToken" />
                <input type="hidden" name="connect_token" :value="connectToken" />
            </form>
        </div>
    </div>
</template>
