<script setup>
import { nextTick, ref, useTemplateRef } from 'vue'
import { useUserStore } from '@/stores/user'
import api from '@/js/http/api'
import { getApiErrorMessage } from '@/js/http/apiError.js'

const emit = defineEmits(['toast'])

const user = useUserStore()
const showConnectForm = ref(false)
const password = ref('')
const isSubmitting = ref(false)
const csrfToken = ref('')
const connectToken = ref('')
const oauthFormRef = useTemplateRef('oauthFormRef')

function openConnectForm() {
    password.value = ''
    showConnectForm.value = true
}

function cancelConnectForm() {
    password.value = ''
    showConnectForm.value = false
}

async function handleConnectSubmit() {
    if (!password.value) {
        emit('toast', 'Please enter your current password', false)
        return
    }
    try {
        isSubmitting.value = true
        const res = await api.post('/api/user/account/google/connect/init/', {
            password: password.value,
        })
        const data = res.data
        if (!data.result || !data.data?.csrf_token || !data.data?.connect_token) {
            emit('toast', data.msg || 'Could not start Google connection.', false)
            return
        }
        csrfToken.value = data.data.csrf_token
        connectToken.value = data.data.connect_token
        password.value = ''
        await nextTick()
        oauthFormRef.value?.submit()
    } catch (err) {
        emit('toast', getApiErrorMessage(err, 'Could not start Google connection.'), false)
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

        <div v-if="user.authMethods.google.connected" class="space-y-2">
            <p class="text-sm text-base-content/80">
                Connected<span v-if="user.authMethods.google.email"> · {{ user.authMethods.google.email }}</span>
            </p>
            <p v-if="!user.authMethods.password" class="text-sm text-base-content/60">
                Set a password before disconnecting Google so you can still sign in to your account.
            </p>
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
                        placeholder="Enter your current password to continue"
                        class="input input-bordered w-full max-w-md" />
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
