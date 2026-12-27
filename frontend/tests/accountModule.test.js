import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/js/http/api.js', () => ({
    default: {
        get: vi.fn(),
        post: vi.fn(),
        delete: vi.fn(),
    },
}))

import api from '@/js/http/api.js'
import {
    disconnectGoogle,
    generateBackground,
    getUserInfo,
    initGoogleConnect,
    initGoogleReauth,
    saveGeminiKey,
    setPassword,
    updateProfile,
    validateChangePasswordForm,
    validateLoginForm,
    validateProfileForm,
    validateRegisterForm,
    validateSetPasswordForm,
} from '@/modules/account.js'

describe('account domain module', () => {
    beforeEach(() => {
        vi.clearAllMocks()
    })

    it('validates login, register, password, and profile forms', () => {
        expect(validateLoginForm({ username: ' ', password: '' })).toEqual({
            username: 'Please fill in your username.',
            password: 'Please fill in your password.',
        })

        expect(validateRegisterForm({ username: 'alice', password: '123', confirmPassword: '456' })).toEqual({
            password: 'The password must be at least 8 characters long.',
            confirmPassword: 'Passwords do not match.',
        })

        expect(validateChangePasswordForm({ oldPassword: '', newPassword: '123', confirmPassword: '456' })).toEqual({
            old_password: 'Please enter your current password.',
            new_password: 'New password must be at least 8 characters long.',
            confirm_password: 'New passwords do not match.',
        })

        expect(validateSetPasswordForm({ newPassword: 'short', confirmPassword: 'other' })).toEqual({
            new_password: 'New password must be at least 8 characters long.',
            confirm_password: 'New passwords do not match.',
        })

        expect(validateSetPasswordForm({ newPassword: 'a'.repeat(129), confirmPassword: 'a'.repeat(129) })).toEqual({
            new_password: 'New password must be at most 128 characters long.',
        })

        expect(validateLoginForm({ username: 'alice', password: ' secret ' })).toEqual({
            password: 'Password cannot start or end with spaces.',
        })
        expect(validateRegisterForm({ username: 'alice', password: '    a    ', confirmPassword: '    a    ' })).toEqual({
            password: 'Password cannot start or end with spaces.',
        })
        expect(validateChangePasswordForm({ oldPassword: ' old', newPassword: 'new pass ', confirmPassword: 'new pass ' })).toEqual({
            old_password: 'Password cannot start or end with spaces.',
            new_password: 'Password cannot start or end with spaces.',
        })
        expect(validateSetPasswordForm({ newPassword: ' my pass', confirmPassword: ' my pass' })).toEqual({
            new_password: 'Password cannot start or end with spaces.',
        })
        // Internal spaces (passphrase) are allowed
        expect(validateRegisterForm({ username: 'alice', password: 'my secret phrase', confirmPassword: 'my secret phrase' })).toEqual({})

        expect(validateProfileForm({ username: '', profile: '  ' })).toEqual({
            username: 'Please enter a username.',
            profile: 'Please enter a bio.',
        })
    })

    it('builds FormData when updating profile with optional photo', async () => {
        const photo = new File(['img'], 'avatar.png', { type: 'image/png' })
        api.post.mockResolvedValueOnce({ data: { data: { username: 'alice' } } })

        const res = await updateProfile({ username: ' alice ', profile: ' hi ', photoFile: photo })
        expect(res).toEqual({ username: 'alice' })
        const [url, formData] = api.post.mock.calls[0]
        expect(url).toBe('/api/user/profile/update/')
        expect(formData).toBeInstanceOf(FormData)
        expect(formData.get('username')).toBe('alice')
        expect(formData.get('profile')).toBe('hi')
        expect(formData.get('photo')).toBe(photo)

        api.post.mockResolvedValueOnce({ data: { data: { username: 'alice' } } })
        await updateProfile({ username: 'alice', profile: 'hi' })
        const [, formWithoutPhoto] = api.post.mock.calls[1]
        expect(formWithoutPhoto.has('photo')).toBe(false)
    })

    it('rejects malformed or non-JSON 200 responses via assertOk', async () => {
        api.get.mockResolvedValueOnce({ data: '<!doctype html>' })
        await expect(getUserInfo()).rejects.toMatchObject({
            message: 'Could not fetch user info.',
            isApiError: true,
        })

        api.get.mockResolvedValueOnce({ data: [] })
        await expect(getUserInfo()).rejects.toMatchObject({
            message: 'Could not fetch user info.',
            isApiError: true,
        })
    })

    it('passes suppressGlobalBanner when saving Gemini API key', async () => {
        api.post.mockResolvedValueOnce({ data: { data: { has_key: true, key_hint: '1234' } } })
        const res = await saveGeminiKey('  AIzaTestKey1234  ')
        expect(res).toEqual({ has_key: true, key_hint: '1234' })
        expect(api.post).toHaveBeenCalledWith(
            '/api/user/gemini_key/',
            { api_key: 'AIzaTestKey1234' },
            { suppressGlobalBanner: true },
        )
    })

    it('validates Google connect init response tokens', async () => {
        api.post.mockResolvedValueOnce({
            data: { data: { csrf_token: 'csrf', connect_token: 'tok' } },
        })
        await expect(initGoogleConnect('secret')).resolves.toEqual({
            csrfToken: 'csrf',
            connectToken: 'tok',
        })

        api.post.mockResolvedValueOnce({ data: { data: {} } })
        await expect(initGoogleConnect('secret')).rejects.toThrow('Could not start Google connection.')
    })

    it('calls disconnectGoogle, initGoogleReauth, and setPassword endpoints', async () => {
        api.post.mockResolvedValueOnce({
            data: { data: { access_token: 'new-tok', auth_methods: { password: true, google: { enabled: true, connected: false, email: null } } } },
        })
        await expect(disconnectGoogle('MySecret123!')).resolves.toMatchObject({ access_token: 'new-tok' })
        expect(api.post).toHaveBeenCalledWith('/api/user/account/google/disconnect/', { password: 'MySecret123!' })

        api.post.mockResolvedValueOnce({
            data: { data: { csrf_token: 'csrf-r', reauth_token: 'reauth-tok' } },
        })
        await expect(initGoogleReauth()).resolves.toEqual({ csrfToken: 'csrf-r', reauthToken: 'reauth-tok' })
        expect(api.post).toHaveBeenCalledWith('/api/user/account/google/reauth/init/')

        api.post.mockResolvedValueOnce({ data: { data: {} } })
        await expect(initGoogleReauth()).rejects.toThrow('Could not start Google verification.')

        api.post.mockResolvedValueOnce({
            data: { data: { access_token: 'set-tok', has_usable_password: true } },
        })
        await expect(setPassword({ newPassword: 'StrongPassword!9' })).resolves.toMatchObject({ access_token: 'set-tok' })
        expect(api.post).toHaveBeenCalledWith('/api/user/account/set_password/', { new_password: 'StrongPassword!9' })
    })

    it('returns base64 image from generateBackground and throws when missing', async () => {
        api.post.mockResolvedValueOnce({ data: { image_base64: 'data:image/jpeg;base64,AAA' } })
        await expect(generateBackground({ style: 'oil', description: ' harbor ', quality: 'hd' }))
            .resolves.toBe('data:image/jpeg;base64,AAA')
        expect(api.post).toHaveBeenCalledWith('/api/user/background/generate/', {
            style: 'oil',
            description: 'harbor',
            quality: 'hd',
        })

        api.post.mockResolvedValueOnce({ data: { msg: 'No image' } })
        await expect(generateBackground({ style: 'oil' })).rejects.toThrow('No image')
    })
})
