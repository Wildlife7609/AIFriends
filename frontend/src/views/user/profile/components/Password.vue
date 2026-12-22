<script setup>
import { ref, watch } from 'vue'
import api from '@/js/http/api'
import { useFormErrors } from '@/composables/useFormErrors'

const emit = defineEmits(['toast'])

const oldPassword = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const isLoading = ref(false)
const { fieldErrors, formError, clear, clearField, setField, applyApiError } = useFormErrors()

watch(oldPassword, () => clearField('old_password'))
watch(newPassword, () => {
    clearField('new_password')
    clearField('confirm_password')
})
watch(confirmPassword, () => clearField('confirm_password'))

async function handleChangePassword() {
    clear()
    let hasClientError = false
    if (!oldPassword.value) {
        setField('old_password', 'Please enter your current password.')
        hasClientError = true
    }
    if (!newPassword.value) {
        setField('new_password', 'Please enter a new password.')
        hasClientError = true
    } else if (newPassword.value.length < 6) {
        setField('new_password', 'New password must be at least 6 characters long.')
        hasClientError = true
    }
    if (newPassword.value && newPassword.value !== confirmPassword.value) {
        setField('confirm_password', 'New passwords do not match.')
        hasClientError = true
    }
    if (hasClientError) return

    let res
    isLoading.value = true
    try {
        res = await api.post('/api/user/account/change_password/', {
            old_password: oldPassword.value,
            new_password: newPassword.value
        })
    } catch (err) {
        applyApiError(err, ['old_password', 'new_password'])
        return
    } finally {
        isLoading.value = false
    }

    if (res.data.result) {
        emit('toast', 'Password updated successfully!', true)
        oldPassword.value = ''
        newPassword.value = ''
        confirmPassword.value = ''
    } else {
        formError.value = res.data.msg || 'Failed to update password.'
    }
}
</script>

<template>
    <form @submit.prevent="handleChangePassword">
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-6">
            <fieldset class="fieldset p-0">
                <legend class="fieldset-legend font-semibold text-base-content/80">Current Password</legend>
                <input v-model="oldPassword" type="password" autocomplete="current-password"
                    :aria-invalid="!!fieldErrors.old_password"
                    placeholder="Enter current password" class="input input-bordered w-full"
                    :class="fieldErrors.old_password ? 'input-error' : 'input-primary'" />
                <p v-if="fieldErrors.old_password" role="alert" class="text-xs text-error mt-1">
                    {{ fieldErrors.old_password }}
                </p>
            </fieldset>

            <fieldset class="fieldset p-0">
                <legend class="fieldset-legend font-semibold text-base-content/80">New Password</legend>
                <input v-model="newPassword" type="password" autocomplete="new-password" placeholder="Min 6 characters"
                    :aria-invalid="!!fieldErrors.new_password"
                    class="input input-bordered w-full"
                    :class="fieldErrors.new_password ? 'input-error' : 'input-primary'" />
                <p v-if="fieldErrors.new_password" role="alert" class="text-xs text-error mt-1">
                    {{ fieldErrors.new_password }}
                </p>
            </fieldset>

            <fieldset class="fieldset p-0">
                <legend class="fieldset-legend font-semibold text-base-content/80">Confirm New Password</legend>
                <input v-model="confirmPassword" type="password" autocomplete="new-password"
                    :aria-invalid="!!fieldErrors.confirm_password"
                    placeholder="Re-enter new password" class="input input-bordered w-full"
                    :class="fieldErrors.confirm_password ? 'input-error' : 'input-primary'" />
                <p v-if="fieldErrors.confirm_password" role="alert" class="text-xs text-error mt-1">
                    {{ fieldErrors.confirm_password }}
                </p>
            </fieldset>
        </div>

        <p v-if="formError" role="alert" class="text-sm text-error mt-4">{{ formError }}</p>

        <div class="card-actions justify-end mt-6 pt-6 border-t border-base-200">
            <button type="submit" :disabled="isLoading"
                class="btn btn-primary px-8">
                <span v-if="isLoading" class="loading loading-spinner loading-xs"></span>
                Update Password
            </button>
        </div>
    </form>
</template>
