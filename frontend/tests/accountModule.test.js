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
    generateBackground,
    getUserInfo,
    initGoogleConnect,
    saveGeminiKey,
    updateProfile,
    validateChangePasswordForm,
    validateLoginForm,
    validateProfileForm,
    validateRegisterForm,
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
            password: 'The password must be at least 6 characters long.',
            confirmPassword: 'Passwords do not match.',
        })

        expect(validateChangePasswordForm({ oldPassword: '', newPassword: '123', confirmPassword: '456' })).toEqual({
            old_password: 'Please enter your current password.',
            new_password: 'New password must be at least 6 characters long.',
            confirm_password: 'New passwords do not match.',
        })

        expect(validateProfileForm({ username: '', profile: '  ' })).toEqual({
            username: 'Please enter a username.',
            profile: 'Please enter a bio.',
        })
    })

    it('builds FormData when updating profile with optional photo', async () => {
        const photo = new File(['img'], 'avatar.png', { type: 'image/png' })
        api.post.mockResolvedValueOnce({ data: { result: true, data: { username: 'alice' } } })

        const res = await updateProfile({ username: ' alice ', profile: ' hi ', photoFile: photo })
        expect(res).toEqual({ username: 'alice' })
        const [url, formData] = api.post.mock.calls[0]
        expect(url).toBe('/api/user/profile/update/')
        expect(formData).toBeInstanceOf(FormData)
        expect(formData.get('username')).toBe('alice')
        expect(formData.get('profile')).toBe('hi')
        expect(formData.get('photo')).toBe(photo)

        api.post.mockResolvedValueOnce({ data: { result: true, data: { username: 'alice' } } })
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

        api.get.mockResolvedValueOnce({ data: {} })
        await expect(getUserInfo()).rejects.toMatchObject({
            message: 'Could not fetch user info.',
            isApiError: true,
        })
    })

    it('passes suppressGlobalBanner when saving Gemini API key', async () => {
        api.post.mockResolvedValueOnce({ data: { result: true, data: { has_key: true, key_hint: '1234' } } })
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
            data: { result: true, data: { csrf_token: 'csrf', connect_token: 'tok' } },
        })
        await expect(initGoogleConnect('secret')).resolves.toEqual({
            csrfToken: 'csrf',
            connectToken: 'tok',
        })

        api.post.mockResolvedValueOnce({ data: { result: true, data: {} } })
        await expect(initGoogleConnect('secret')).rejects.toThrow('Could not start Google connection.')
    })

    it('returns base64 image from generateBackground and throws when missing', async () => {
        api.post.mockResolvedValueOnce({ data: { result: true, image_base64: 'data:image/jpeg;base64,AAA' } })
        await expect(generateBackground({ style: 'oil', description: ' harbor ', quality: 'hd' }))
            .resolves.toBe('data:image/jpeg;base64,AAA')
        expect(api.post).toHaveBeenCalledWith('/api/user/background/generate/', {
            style: 'oil',
            description: 'harbor',
            quality: 'hd',
        })

        api.post.mockResolvedValueOnce({ data: { result: false, msg: 'No image' } })
        await expect(generateBackground({ style: 'oil' })).rejects.toThrow('No image')
    })
})
