/**
 * Account, profile, Gemini key, and background domain module:
 * client-side form validation, request building, and HTTP API calls.
 */
import api from '@/js/http/api.js'
import { assertOk } from '@/modules/common.js'

// -- Validation ---------------------------------------------------------------

export function validateLoginForm({ username = '', password = '' } = {}) {
    const errors = {}
    if (!username.trim()) errors.username = 'Please fill in your username.'
    if (!password || !password.trim()) {
        errors.password = 'Please fill in your password.'
    } else if (password !== password.trim()) {
        errors.password = 'Password cannot start or end with spaces.'
    }
    return errors
}

export function validateRegisterForm({ username = '', password = '', confirmPassword = '' } = {}) {
    const errors = {}
    if (!username.trim()) errors.username = 'Please fill in your username.'
    if (!password || !password.trim()) {
        errors.password = 'Please fill in your password.'
    } else if (password !== password.trim()) {
        errors.password = 'Password cannot start or end with spaces.'
    } else if (password.length < 8) {
        errors.password = 'The password must be at least 8 characters long.'
    } else if (password.length > 128) {
        errors.password = 'The password must be at most 128 characters long.'
    }
    if (password && password !== confirmPassword) {
        errors.confirmPassword = 'Passwords do not match.'
    }
    return errors
}

export function validateChangePasswordForm({ oldPassword = '', newPassword = '', confirmPassword = '' } = {}) {
    const errors = {}
    if (!oldPassword || !oldPassword.trim()) {
        errors.old_password = 'Please enter your current password.'
    } else if (oldPassword !== oldPassword.trim()) {
        errors.old_password = 'Password cannot start or end with spaces.'
    }
    if (!newPassword || !newPassword.trim()) {
        errors.new_password = 'Please enter a new password.'
    } else if (newPassword !== newPassword.trim()) {
        errors.new_password = 'Password cannot start or end with spaces.'
    } else if (newPassword.length < 8) {
        errors.new_password = 'New password must be at least 8 characters long.'
    } else if (newPassword.length > 128) {
        errors.new_password = 'New password must be at most 128 characters long.'
    }
    if (newPassword && newPassword !== confirmPassword) {
        errors.confirm_password = 'New passwords do not match.'
    }
    return errors
}

export function validateSetPasswordForm({ newPassword = '', confirmPassword = '' } = {}) {
    const errors = {}
    if (!newPassword || !newPassword.trim()) {
        errors.new_password = 'Please enter a new password.'
    } else if (newPassword !== newPassword.trim()) {
        errors.new_password = 'Password cannot start or end with spaces.'
    } else if (newPassword.length < 8) {
        errors.new_password = 'New password must be at least 8 characters long.'
    } else if (newPassword.length > 128) {
        errors.new_password = 'New password must be at most 128 characters long.'
    }
    if (newPassword && newPassword !== confirmPassword) {
        errors.confirm_password = 'New passwords do not match.'
    }
    return errors
}

export function validateProfileForm({ username = '', profile = '' } = {}) {
    const errors = {}
    if (!username?.trim()) errors.username = 'Please enter a username.'
    if (!profile?.trim()) errors.profile = 'Please enter a bio.'
    return errors
}

// -- Auth & Session API -------------------------------------------------------

export async function getUserInfo() {
    const { data } = await api.get('/api/user/account/get_user_info/')
    return assertOk(data, 'Could not fetch user info.').data
}

export async function login({ username, password }) {
    const { data } = await api.post('/api/user/account/login/', {
        username: username.trim(),
        password,
    })
    return assertOk(data, 'Login failed').data
}

export async function register({ username, password }) {
    const { data } = await api.post('/api/user/account/register/', {
        username: username.trim(),
        password,
    })
    return assertOk(data, 'Registration failed').data
}

export async function logout() {
    await api.post('/api/user/account/logout/')
}

export async function changePassword({ oldPassword, newPassword }) {
    const { data } = await api.post('/api/user/account/change_password/', {
        old_password: oldPassword,
        new_password: newPassword,
    })
    return assertOk(data, 'Failed to update password.')
}

export async function setPassword({ newPassword }) {
    const { data } = await api.post('/api/user/account/set_password/', {
        new_password: newPassword,
    })
    return assertOk(data, 'Failed to set password.').data
}

export async function getDeleteAccountSummary() {
    const { data } = await api.get('/api/user/account/delete/')
    return assertOk(data, 'Could not load account summary.').data
}

export async function deleteAccount(payload) {
    const { data } = await api.post('/api/user/account/delete/', payload)
    return assertOk(data, "Couldn't delete your account.")
}

// -- Google Auth API ----------------------------------------------------------

export async function getGoogleConfig() {
    const { data } = await api.get('/api/user/account/google/config/')
    return {
        enabled: !!data?.enabled,
        csrfToken: data?.csrf_token || '',
    }
}

export async function initGoogleConnect(password) {
    const { data } = await api.post('/api/user/account/google/connect/init/', { password })
    const ok = assertOk(data, 'Could not start Google connection.')
    if (!ok.data?.csrf_token || !ok.data?.connect_token) {
        const err = new Error(ok.msg || 'Could not start Google connection.')
        err.isApiError = true
        throw err
    }
    return {
        csrfToken: ok.data.csrf_token,
        connectToken: ok.data.connect_token,
    }
}

export async function disconnectGoogle(password) {
    const { data } = await api.post('/api/user/account/google/disconnect/', { password })
    return assertOk(data, 'Could not disconnect Google account.').data
}

export async function initGoogleReauth() {
    const { data } = await api.post('/api/user/account/google/reauth/init/')
    const ok = assertOk(data, 'Could not start Google verification.')
    if (!ok.data?.csrf_token || !ok.data?.reauth_token) {
        const err = new Error(ok.msg || 'Could not start Google verification.')
        err.isApiError = true
        throw err
    }
    return {
        csrfToken: ok.data.csrf_token,
        reauthToken: ok.data.reauth_token,
    }
}

// -- Profile API --------------------------------------------------------------

export async function updateProfile({ username, profile, photoFile = null }) {
    const formData = new FormData()
    formData.append('username', username.trim())
    formData.append('profile', profile.trim())
    if (photoFile) {
        formData.append('photo', photoFile)
    }
    const { data } = await api.post('/api/user/profile/update/', formData)
    return assertOk(data, 'Update failed').data
}

// -- Gemini Key API -----------------------------------------------------------

export async function getGeminiKey() {
    const { data } = await api.get('/api/user/gemini_key/')
    return assertOk(data, 'Could not fetch Gemini key status.').data
}

export async function saveGeminiKey(apiKey) {
    const { data } = await api.post(
        '/api/user/gemini_key/',
        { api_key: apiKey.trim() },
        { suppressGlobalBanner: true },
    )
    return assertOk(data, 'Failed to save the key.').data
}

export async function deleteGeminiKey() {
    const { data } = await api.delete('/api/user/gemini_key/')
    return assertOk(data, 'Failed to remove the key.').data
}

// -- Background API -----------------------------------------------------------

export async function getBackground() {
    const { data } = await api.get('/api/user/background/')
    return assertOk(data, 'Could not load background.').data
}

export async function updateBackground(changes) {
    const { data } = await api.post('/api/user/background/', changes)
    return assertOk(data, 'Could not update background.').data
}

export async function uploadBackground(file) {
    const form = new FormData()
    form.append('image', file)
    const { data } = await api.post('/api/user/background/', form)
    return assertOk(data, 'Could not upload background.').data
}

export async function deleteBackground() {
    const { data } = await api.delete('/api/user/background/')
    return assertOk(data, 'Could not remove background.').data
}

export async function generateBackground({ style, description = '', quality = 'fast' }) {
    const { data } = await api.post('/api/user/background/generate/', {
        style,
        description: description.trim(),
        quality,
    })
    if (data?.image_base64) {
        return data.image_base64
    }
    const err = new Error(data?.msg || 'Failed to generate background.')
    err.isApiError = true
    throw err
}
