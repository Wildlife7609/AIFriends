<script setup>
import { nextTick, ref, useTemplateRef, watch } from 'vue'
import { useUserStore } from '@/stores/user'
import { useFormErrors } from '@/composables/useFormErrors'
import { initGoogleReauth, setPassword, validateSetPasswordForm } from '@/modules/account.js'

const emit = defineEmits(['toast'])

const user = useUserStore()
const newPassword = ref('')
const confirmPassword = ref('')
const isStartingReauth = ref(false)
const isSubmitting = ref(false)
const reauthError = ref('')
const csrfToken = ref('')
const reauthToken = ref('')
const reauthFormRef = useTemplateRef('reauthFormRef')

const { fieldErrors, formError, clear, clearField, setField, applyApiError } = useFormErrors()

watch(newPassword, () => {
    clearField('new_password')
    clearField('confirm_password')
})
watch(confirmPassword, () => clearField('confirm_password'))

async function handleStartReauth() {
    reauthError.value = ''
    isStartingReauth.value = true
    try {
        const tokens = await initGoogleReauth()
        csrfToken.value = tokens.csrfToken
        reauthToken.value = tokens.reauthToken
        await nextTick()
        if (reauthFormRef.value) {
            reauthFormRef.value.submit()
            return
        }
        isStartingReauth.value = false
    } catch (err) {
        reauthError.value = err.message
        isStartingReauth.value = false
    }
}

async function handleSetPassword() {
    clear()
    const errors = validateSetPasswordForm({
        newPassword: newPassword.value,
        confirmPassword: confirmPassword.value,
    })
    if (Object.keys(errors).length > 0) {
        for (const [field, msg] of Object.entries(errors)) setField(field, msg)
        return
    }

    isSubmitting.value = true
    try {
        const data = await setPassword({ newPassword: newPassword.value })
        if (data?.access_token) user.setAccessToken(data.access_token)
        if (data) user.setUserInfo(data)
        newPassword.value = ''
        confirmPassword.value = ''
        emit('toast', 'Password set successfully!', true)
    } catch (err) {
        if (err.code === 'reauth_required') {
            user.setReauthSetPasswordValid(false)
            reauthError.value = err.message
            return
        }
        applyApiError(err, ['new_password'])
    } finally {
        isSubmitting.value = false
    }
}
</script>

<template>
    <div v-if="!user.reauthSetPasswordValid" class="space-y-4">
        <div class="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
            <p class="text-sm text-base-content/70">
                Verify your identity with Google to set a password for username
                <span class="font-semibold text-base-content">{{ user.username }}</span>.
            </p>
            <button type="button" :disabled="isStartingReauth || !user.authMethods.google.enabled"
                class="btn btn-sm" @click="handleStartReauth">
                <span v-if="isStartingReauth" class="loading loading-spinner loading-xs"></span>
                Verify with Google
            </button>
        </div>

        <p v-if="reauthError" role="alert" class="text-xs text-error">{{ reauthError }}</p>

        <form ref="reauthFormRef" action="/accounts/google/reauth/" method="post" class="hidden">
            <input type="hidden" name="csrfmiddlewaretoken" :value="csrfToken" />
            <input type="hidden" name="reauth_token" :value="reauthToken" />
        </form>
    </div>

    <form v-else @submit.prevent="handleSetPassword" class="space-y-4">
        <div role="alert" class="alert alert-soft alert-info text-sm">
            <span>
                Setting a password for username <strong>{{ user.username }}</strong>.
                Google verification is valid for 5 minutes.
            </span>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-6">
            <fieldset class="fieldset p-0">
                <legend class="fieldset-legend font-semibold text-base-content/80">New Password</legend>
                <input v-model="newPassword" type="password" autocomplete="new-password"
                    placeholder="Min 8 characters" :aria-invalid="!!fieldErrors.new_password"
                    class="input input-bordered w-full"
                    :class="fieldErrors.new_password ? 'input-error' : 'input-primary'" />
                <p v-if="fieldErrors.new_password" role="alert" class="text-xs text-error mt-1">
                    {{ fieldErrors.new_password }}
                </p>
            </fieldset>

            <fieldset class="fieldset p-0">
                <legend class="fieldset-legend font-semibold text-base-content/80">Confirm New Password</legend>
                <input v-model="confirmPassword" type="password" autocomplete="new-password"
                    placeholder="Re-enter new password" :aria-invalid="!!fieldErrors.confirm_password"
                    class="input input-bordered w-full"
                    :class="fieldErrors.confirm_password ? 'input-error' : 'input-primary'" />
                <p v-if="fieldErrors.confirm_password" role="alert" class="text-xs text-error mt-1">
                    {{ fieldErrors.confirm_password }}
                </p>
            </fieldset>
        </div>

        <p v-if="formError" role="alert" class="text-sm text-error">{{ formError }}</p>

        <div class="card-actions justify-end pt-4 border-t border-base-200">
            <button type="submit" :disabled="isSubmitting" class="btn btn-primary px-8">
                <span v-if="isSubmitting" class="loading loading-spinner loading-xs"></span>
                Set Password
            </button>
        </div>
    </form>
</template>
