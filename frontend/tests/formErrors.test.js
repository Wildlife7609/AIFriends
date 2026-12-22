import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/js/http/api', () => ({
    default: {
        get: vi.fn(),
        post: vi.fn(),
        delete: vi.fn(),
    },
}))
vi.mock('vue-router', () => ({
    useRouter: () => ({ push: vi.fn() }),
}))

import api from '@/js/http/api'
import { useFormErrors } from '@/composables/useFormErrors'
import GeminiKey from '@/views/user/profile/components/GeminiKey.vue'
import Password from '@/views/user/profile/components/Password.vue'
import FriendIndex from '@/views/friend/FriendIndex.vue'

beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
})

describe('useFormErrors', () => {
    it('maps details to fieldErrors and falls back to formError otherwise', () => {
        const { fieldErrors, formError, applyApiError, clearField } = useFormErrors()

        const mapped = applyApiError({
            message: 'Username already exists',
            details: { username: ['Username already exists'], ignored: ['x'] },
        }, ['username', 'profile'])

        expect(mapped).toBe(true)
        expect(fieldErrors.value).toEqual({ username: 'Username already exists' })
        expect(formError.value).toBe('')

        clearField('username')
        expect(fieldErrors.value).toEqual({})

        const fallback = applyApiError(new Error('Network error.'), ['username'])
        expect(fallback).toBe(false)
        expect(formError.value).toBe('Network error.')
    })
})

describe('GeminiKey inline validation', () => {
    it('shows inline error and passes suppressGlobalBanner on save', async () => {
        api.get.mockResolvedValueOnce({ data: { result: true, data: { has_key: false } } })
        api.post.mockRejectedValueOnce(new Error('That key does not look valid.'))

        const wrapper = mount(GeminiKey)
        await flushPromises()

        // Empty submit -> inline error, no toast
        await wrapper.find('form').trigger('submit.prevent')
        expect(wrapper.find('[role="alert"]').text()).toBe('Please paste your Gemini API key.')
        expect(wrapper.emitted('toast')).toBeUndefined()

        // Typing clears error, then invalid key shows backend message inline
        await wrapper.find('input').setValue('bad-key')
        expect(wrapper.find('[role="alert"]').exists()).toBe(false)

        await wrapper.find('form').trigger('submit.prevent')
        await flushPromises()

        expect(api.post).toHaveBeenCalledWith(
            '/api/user/gemini_key/',
            { api_key: 'bad-key' },
            { suppressGlobalBanner: true },
        )
        expect(wrapper.find('[role="alert"]').text()).toBe('That key does not look valid.')
        expect(wrapper.emitted('toast')).toBeUndefined()
    })
})

describe('Password inline validation', () => {
    it('shows field-level errors for client checks and backend details', async () => {
        const wrapper = mount(Password)

        await wrapper.find('form').trigger('submit.prevent')
        const alerts = wrapper.findAll('[role="alert"]').map(n => n.text())
        expect(alerts).toContain('Please enter your current password.')
        expect(alerts).toContain('Please enter a new password.')
        expect(wrapper.emitted('toast')).toBeUndefined()

        const inputs = wrapper.findAll('input[type="password"]')
        await inputs[0].setValue('wrong-old')
        await inputs[1].setValue('newpass123')
        await inputs[2].setValue('newpass123')

        api.post.mockRejectedValueOnce(Object.assign(new Error('The original password is incorrect.'), {
            status: 400,
            isApiError: true,
            details: { old_password: ['The original password is incorrect.'] },
        }))

        await wrapper.find('form').trigger('submit.prevent')
        await flushPromises()

        expect(wrapper.findAll('[role="alert"]').map(n => n.text())).toEqual([
            'The original password is incorrect.',
        ])
        expect(wrapper.emitted('toast')).toBeUndefined()
    })
})

describe('FriendIndex load error state', () => {
    it('shows inline error + retry, skips observer auto-retry on error, and keeps infinite scroll working after retry', async () => {
        vi.spyOn(console, 'error').mockImplementation(() => {})
        let observerCallback = null
        let observedTarget = null
        globalThis.IntersectionObserver = class {
            constructor(cb) { observerCallback = cb }
            observe(el) { observedTarget = el }
            disconnect() {}
        }

        // Initial load fails -> shows Retry, does NOT show "No friends yet", sentinel stays observed
        api.get.mockRejectedValueOnce(new Error('Network error. Please check your connection.'))
        const wrapper = mount(FriendIndex, {
            global: { stubs: { Character: true, RouterLink: true } },
        })
        await flushPromises()

        expect(observedTarget).not.toBeNull()
        expect(wrapper.find('[role="alert"]').text()).toContain('Network error. Please check your connection.')
        expect(wrapper.text()).not.toContain('No friends yet')
        expect(api.get).toHaveBeenCalledTimes(1)

        // Observer firing while loadError is active must NOT auto-retry
        observerCallback([{ isIntersecting: true }])
        await flushPromises()
        expect(api.get).toHaveBeenCalledTimes(1)

        // Clicking Retry loads a full page (20 items) so hasMore stays true
        const page1 = Array.from({ length: 20 }, (_, i) => ({
            friend_id: i + 1,
            character: { id: i + 1, name: `Char ${i + 1}` },
            message_count: 0,
        }))
        api.get.mockResolvedValueOnce({ data: { result: true, data: page1 } })
        const retryBtn = wrapper.findAll('button').find(b => b.text().includes('Retry'))
        await retryBtn.trigger('click')
        await flushPromises()

        expect(wrapper.find('[role="alert"]').exists()).toBe(false)
        expect(api.get).toHaveBeenCalledTimes(2)

        // Subsequent scroll intersection still triggers page 2 because sentinel was never unmounted
        api.get.mockResolvedValueOnce({ data: { result: true, data: [] } })
        observerCallback([{ isIntersecting: true }])
        await flushPromises()

        expect(api.get).toHaveBeenCalledTimes(3)
        expect(api.get).toHaveBeenLastCalledWith('/api/friend/get_list/', { params: { items_count: 20 } })
    })
})
