<script setup>
import { ref, watch } from 'vue'
import { useUserStore } from '@/stores/user'
import { changePassword, validateChangePasswordForm } from '@/modules/account.js'
import { useFormErrors } from '@/composables/useFormErrors'

const emit = defineEmits(['toast'])

const user = useUserStore()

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
    const errors = validateChangePasswordForm({
        oldPassword: oldPassword.value,
        newPassword: newPassword.value,
        confirmPassword: confirmPassword.value,
    })
    if (Object.keys(errors).length > 0) {
        for (const [field, msg] of Object.entries(errors)) setField(field, msg)
        return
    }

    isLoading.value = true
    try {
        const res = await changePassword({
            oldPassword: oldPassword.value,
            newPassword: newPassword.value,
        })
        if (res?.data?.access_token) user.setAccessToken(res.data.access_token)
        emit('toast', 'Password updated successfully!', true)
        oldPassword.value = ''
        newPassword.value = ''
        confirmPassword.value = ''
    } catch (err) {
        applyApiError(err, ['old_password', 'new_password'])
    } finally {
        isLoading.value = false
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
                <input v-model="newPassword" type="password" autocomplete="new-password" placeholder="Min 8 characters"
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
