import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

const { api, route, ask, push } = vi.hoisted(() => ({
    api: { get: vi.fn(), post: vi.fn() }, route: { query: {} }, ask: vi.fn(), push: vi.fn(),
}))
vi.mock('@/js/http/api', () => ({ default: api }))
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ push }) }))
vi.mock('@/stores/confirm', () => ({ useConfirmStore: () => ({ ask }) }))
vi.mock('@/stores/toast', () => ({ useToastStore: () => ({ show: vi.fn() }) }))
vi.mock('@/stores/background', () => ({ useBackgroundStore: () => ({ load: vi.fn().mockResolvedValue(), forgetAccountImage: vi.fn() }) }))

import { useUserStore } from '@/stores/user'
import LoginIndex from '@/views/user/account/LoginIndex.vue'
import GoogleComplete from '@/views/user/account/GoogleComplete.vue'
import DeleteAccount from '@/views/user/profile/components/DeleteAccount.vue'

beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    route.query = {}
})
const options = { global: { stubs: { RouterLink: true } } }

describe('Google account flows', () => {
    it('shows Google sign-in only when enabled and warns existing users', async () => {
        api.get.mockResolvedValue({ data: { enabled: true, csrf_token: 'csrf-fixture' } })
        const wrapper = mount(LoginIndex, options)
        await flushPromises()
        expect(wrapper.text()).toContain('Continue with Google')
        expect(wrapper.text()).toContain('creates a separate account')
        expect(wrapper.find('input[name="csrfmiddlewaretoken"]').element.value).toBe('csrf-fixture')
    })
    it('keeps password sign-in available when Google is disabled', async () => {
        api.get.mockResolvedValue({ data: { enabled: false, csrf_token: 'csrf-fixture' } })
        const wrapper = mount(LoginIndex, options)
        await flushPromises()
        expect(wrapper.text()).not.toContain('Continue with Google')
        expect(wrapper.find('input[name="username"]').exists()).toBe(true)
    })
    it('shows the new-account notice and recovery limitation after refresh', async () => {
        route.query = { new: '1' }
        api.get.mockResolvedValue({ data: { result: true, data: { user_id: 1, username: 'google_fixture', has_usable_password: false } } })
        const wrapper = mount(GoogleComplete, options)
        await flushPromises()
        expect(wrapper.text()).toContain('Your new account is ready')
        expect(wrapper.text()).toContain('self-service account recovery is not currently available')
        expect(useUserStore().hasUsablePassword).toBe(false)
    })
    it('asks Google-only users for their selectable username to delete', async () => {
        const user = useUserStore()
        user.setUserInfo({ user_id: 1, username: 'google_fixture', has_usable_password: false })
        api.get.mockResolvedValue({ data: { result: true, data: { characters: 0, others_chats: 0 } } })
        api.post.mockResolvedValue({ data: { result: true } })
        ask.mockResolvedValue(true)
        const wrapper = mount(DeleteAccount, options)
        expect(wrapper.find('.select-all').text()).toBe('google_fixture')
        expect(wrapper.text()).toContain("Other users' chats")
        await wrapper.find('input').setValue(' google_fixture ')
        await wrapper.find('form').trigger('submit.prevent')
        await flushPromises()
        expect(api.post).toHaveBeenCalledWith('/api/user/account/delete/', { username_confirmation: ' google_fixture ' })
    })
})
