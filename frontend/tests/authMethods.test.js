import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

const { api, route, replace, toastShow } = vi.hoisted(() => ({
    api: { get: vi.fn(), post: vi.fn() },
    route: { hash: '', query: {} },
    replace: vi.fn().mockResolvedValue(),
    toastShow: vi.fn(),
}))
vi.mock('@/js/http/api', () => ({ default: api }))
vi.mock('vue-router', () => ({ useRoute: () => route, useRouter: () => ({ replace }) }))
vi.mock('@/stores/toast', () => ({ useToastStore: () => ({ show: toastShow }) }))

import { useUserStore } from '@/stores/user'
import ProfileIndex from '@/views/user/profile/ProfileIndex.vue'
import GoogleAuth from '@/views/user/profile/components/GoogleAuth.vue'
import SetPassword from '@/views/user/profile/components/SetPassword.vue'

const stubs = {
    Username: true,
    Photo: true,
    Profile: true,
    Password: { template: '<div data-test="password-form">Change password form</div>' },
    GeminiKey: true,
    DeleteAccount: true,
}

beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    route.hash = ''
    route.query = {}
})

describe('Account Security auth_methods display', () => {
    it('stores authMethods from setUserInfo and resets on logout', () => {
        const user = useUserStore()
        user.setUserInfo({
            user_id: 7,
            username: 'alice',
            photo: '',
            profile: 'hi',
            has_usable_password: false,
            auth_methods: {
                password: false,
                google: { enabled: true, connected: true, email: 'alice@example.invalid' },
            },
        })
        expect(user.authMethods).toEqual({
            password: false,
            google: { enabled: true, connected: true, email: 'alice@example.invalid' },
        })
        expect(user.hasUsablePassword).toBe(false)

        // setProfile updates profile fields without clobbering authMethods
        user.setProfile({ username: 'alice_new', photo: '/a.png', profile: 'updated bio' })
        expect(user.username).toBe('alice_new')
        expect(user.authMethods.google.email).toBe('alice@example.invalid')

        // setAuthMethods updates both authMethods and computed hasUsablePassword
        user.setAuthMethods({
            password: true,
            google: { enabled: true, connected: false, email: null },
        })
        expect(user.hasUsablePassword).toBe(true)
        expect(user.authMethods.google.connected).toBe(false)

        user.logout()
        expect(user.authMethods).toEqual({
            password: true,
            google: { enabled: false, connected: false, email: null },
        })
        expect(user.hasUsablePassword).toBe(true)
    })

    it('renders Password-only state when Google login is enabled', () => {
        const user = useUserStore()
        user.setUserInfo({
            user_id: 1,
            username: 'pw_user',
            has_usable_password: true,
            auth_methods: {
                password: true,
                google: { enabled: true, connected: false, email: null },
            },
        })
        const wrapper = mount(ProfileIndex, { global: { stubs } })
        expect(wrapper.find('[data-test="password-form"]').exists()).toBe(true)
        expect(wrapper.text()).toContain('Google')
        expect(wrapper.text()).toContain('Not connected')
        expect(wrapper.text()).toContain('Connect Google')
    })

    it('hides Google section when Google login is disabled', () => {
        const user = useUserStore()
        user.setUserInfo({
            user_id: 1,
            username: 'pw_user',
            has_usable_password: true,
            auth_methods: {
                password: true,
                google: { enabled: false, connected: true, email: 'hidden@example.invalid' },
            },
        })
        const wrapper = mount(ProfileIndex, { global: { stubs } })
        expect(wrapper.find('[data-test="password-form"]').exists()).toBe(true)
        expect(wrapper.text()).not.toContain('hidden@example.invalid')
        expect(wrapper.text()).not.toContain('Not connected')
    })

    it('renders Google-only state with email and disconnect-disabled hint', () => {
        const user = useUserStore()
        user.setUserInfo({
            user_id: 2,
            username: 'google_abcdefghij',
            has_usable_password: false,
            auth_methods: {
                password: false,
                google: { enabled: true, connected: true, email: 'solo@example.invalid' },
            },
        })
        const wrapper = mount(ProfileIndex, { global: { stubs } })
        expect(wrapper.find('[data-test="password-form"]').exists()).toBe(false)
        expect(wrapper.text()).toContain('Not set')
        expect(wrapper.text()).toContain('solo@example.invalid')
        expect(wrapper.text()).toContain('Set a password before disconnecting Google so you can still sign in to your account.')
    })

    it('renders Password + Google state with email and without disconnect-disabled hint', () => {
        const user = useUserStore()
        user.setUserInfo({
            user_id: 3,
            username: 'both_user',
            has_usable_password: true,
            auth_methods: {
                password: true,
                google: { enabled: true, connected: true, email: 'both@example.invalid' },
            },
        })
        const wrapper = mount(ProfileIndex, { global: { stubs } })
        expect(wrapper.find('[data-test="password-form"]').exists()).toBe(true)
        expect(wrapper.text()).toContain('both@example.invalid')
        expect(wrapper.text()).not.toContain('Set a password before disconnecting Google')
    })
})

describe('GoogleAuth connect flow & ProfileIndex callback toasts', () => {
    it('verifies password via init endpoint and submits hidden OAuth form', async () => {
        const user = useUserStore()
        user.setUserInfo({
            user_id: 1,
            username: 'alice',
            has_usable_password: true,
            auth_methods: { password: true, google: { enabled: true, connected: false, email: null } },
        })
        api.post.mockResolvedValue({
            data: { data: { csrf_token: 'csrf-tok', connect_token: 'conn-tok' } },
        })
        const submitSpy = vi.spyOn(HTMLFormElement.prototype, 'submit').mockImplementation(() => {})

        const wrapper = mount(GoogleAuth)
        await wrapper.find('button').trigger('click')
        await wrapper.find('input[type="password"]').setValue('MyPassword123!')
        await wrapper.find('form').trigger('submit.prevent')
        await flushPromises()

        expect(api.post).toHaveBeenCalledWith('/api/user/account/google/connect/init/', {
            password: 'MyPassword123!',
        })
        expect(wrapper.find('input[name="csrfmiddlewaretoken"]').element.value).toBe('csrf-tok')
        expect(wrapper.find('input[name="connect_token"]').element.value).toBe('conn-tok')
        expect(submitSpy).toHaveBeenCalledTimes(1)
        submitSpy.mockRestore()
    })

    it('surfaces 429 rate-limit message verbatim instead of misreporting wrong password', async () => {
        const user = useUserStore()
        user.setUserInfo({
            user_id: 1,
            username: 'alice',
            has_usable_password: true,
            auth_methods: { password: true, google: { enabled: true, connected: false, email: null } },
        })
        api.post.mockRejectedValue(
            Object.assign(new Error('Too many attempts. Please wait 42 seconds and try again.'), {
                code: 'throttled',
                status: 429,
                isApiError: true,
            })
        )

        const wrapper = mount(GoogleAuth)
        await wrapper.find('button').trigger('click')
        await wrapper.find('input[type="password"]').setValue('MyPassword123!')
        await wrapper.find('form').trigger('submit.prevent')
        await flushPromises()

        expect(wrapper.find('[role="alert"]').text()).toBe(
            'Too many attempts. Please wait 42 seconds and try again.'
        )
    })

    const callbackCases = [
        ['success', 'Google account connected successfully.', 'success', true],
        ['already_connected', 'This Google account is already connected to your account.', 'success', true],
        ['already_linked', 'This Google account is already linked to another account.', 'error', false],
        ['already_has_google', 'Your account is already connected to a Google account. Disconnect it first to link another.', 'error', false],
        ['cancelled', 'Google connection was cancelled.', 'error', false],
        ['expired', 'The Google connection request expired. Please try again.', 'error', false],
        ['error', 'Could not connect Google account. Please try again.', 'error', false],
        ['unknown_code', 'Could not connect Google account. Please try again.', 'error', false],
    ]

    it.each(callbackCases)(
        'handles ?google_connect=%s callback toast and cleans URL query',
        async (code, expectedMsg, expectedType, shouldRefresh) => {
            route.query = { google_connect: code }
            route.hash = '#security'
            api.get.mockResolvedValue({
                data: { data: {
                        user_id: 1,
                        username: 'alice',
                        has_usable_password: true,
                        auth_methods: {
                            password: true,
                            google: { enabled: true, connected: true, email: 'alice@example.invalid' },
                        },
                    },
                },
            })

            mount(ProfileIndex, { global: { stubs } })
            await flushPromises()

            if (shouldRefresh) {
                expect(api.get).toHaveBeenCalledWith('/api/user/account/get_user_info/')
            } else {
                expect(api.get).not.toHaveBeenCalled()
            }
            expect(toastShow).toHaveBeenCalledWith(expectedMsg, expectedType, expectedType === 'success' ? 2000 : 3000)
            expect(replace).toHaveBeenCalledWith({ query: {}, hash: '#security' })
        }
    )

    const reauthCallbackCases = [
        ['verified', 'Google identity verified. You can set your password now.', 'success', true],
        ['mismatch', 'Please verify with the Google account linked to this account.', 'error', false],
        ['cancelled', 'Google verification was cancelled.', 'error', false],
        ['expired', 'Google verification expired. Please try again.', 'error', false],
        ['error', 'Could not verify with Google. Please try again.', 'error', false],
        ['unknown_code', 'Could not verify with Google. Please try again.', 'error', false],
    ]

    it.each(reauthCallbackCases)(
        'handles ?google_reauth=%s callback toast and cleans URL query',
        async (code, expectedMsg, expectedType, shouldRefresh) => {
            route.query = { google_reauth: code }
            route.hash = '#security'
            api.get.mockResolvedValue({
                data: {
                    data: {
                        user_id: 2,
                        username: 'google_solo',
                        has_usable_password: false,
                        reauth_set_password_valid: true,
                        auth_methods: {
                            password: false,
                            google: { enabled: true, connected: true, email: 'solo@example.invalid' },
                        },
                    },
                },
            })

            mount(ProfileIndex, { global: { stubs } })
            await flushPromises()

            if (shouldRefresh) {
                expect(api.get).toHaveBeenCalledWith('/api/user/account/get_user_info/')
                expect(useUserStore().reauthSetPasswordValid).toBe(true)
            } else {
                expect(api.get).not.toHaveBeenCalled()
            }
            expect(toastShow).toHaveBeenCalledWith(expectedMsg, expectedType, expectedType === 'success' ? 2000 : 3000)
            expect(replace).toHaveBeenCalledWith({ query: {}, hash: '#security' })
        }
    )
})

describe('GoogleAuth disconnect flow & SetPassword flow', () => {
    it('disables Disconnect button for Google-only users', () => {
        const user = useUserStore()
        user.setUserInfo({
            user_id: 2,
            username: 'google_solo',
            has_usable_password: false,
            auth_methods: {
                password: false,
                google: { enabled: true, connected: true, email: 'solo@example.invalid' },
            },
        })
        const wrapper = mount(GoogleAuth)
        const disconnectBtn = wrapper.find('button')
        expect(disconnectBtn.text()).toBe('Disconnect')
        expect(disconnectBtn.attributes('disabled')).toBeDefined()
    })

    it('disconnects Google for password+Google users and updates store + accessToken', async () => {
        const user = useUserStore()
        user.setAccessToken('old-access')
        user.setUserInfo({
            user_id: 3,
            username: 'both_user',
            has_usable_password: true,
            auth_methods: {
                password: true,
                google: { enabled: true, connected: true, email: 'both@example.invalid' },
            },
        })
        api.post.mockResolvedValue({
            data: {
                msg: 'Google account disconnected.',
                data: {
                    access_token: 'fresh-access',
                    auth_methods: {
                        password: true,
                        google: { enabled: true, connected: false, email: null },
                    },
                },
            },
        })

        const wrapper = mount(GoogleAuth)
        await wrapper.find('button').trigger('click')
        await wrapper.find('input[type="password"]').setValue('CurrentPass!9')
        await wrapper.find('form').trigger('submit.prevent')
        await flushPromises()

        expect(api.post).toHaveBeenCalledWith('/api/user/account/google/disconnect/', {
            password: 'CurrentPass!9',
        })
        expect(user.accessToken).toBe('fresh-access')
        expect(user.authMethods.google.connected).toBe(false)
        expect(wrapper.emitted('toast')).toEqual([['Google account disconnected.', true]])
    })

    it('starts Google Re-Auth via hidden form when unverified', async () => {
        const user = useUserStore()
        user.setUserInfo({
            user_id: 2,
            username: 'google_solo',
            has_usable_password: false,
            reauth_set_password_valid: false,
            auth_methods: {
                password: false,
                google: { enabled: true, connected: true, email: 'solo@example.invalid' },
            },
        })
        api.post.mockResolvedValue({
            data: { data: { csrf_token: 'csrf-r', reauth_token: 'reauth-tok' } },
        })
        const submitSpy = vi.spyOn(HTMLFormElement.prototype, 'submit').mockImplementation(() => {})

        const wrapper = mount(SetPassword)
        expect(wrapper.text()).toContain('google_solo')
        await wrapper.find('button').trigger('click')
        await flushPromises()

        expect(api.post).toHaveBeenCalledWith('/api/user/account/google/reauth/init/')
        expect(wrapper.find('input[name="csrfmiddlewaretoken"]').element.value).toBe('csrf-r')
        expect(wrapper.find('input[name="reauth_token"]').element.value).toBe('reauth-tok')
        expect(submitSpy).toHaveBeenCalledTimes(1)
        submitSpy.mockRestore()
    })

    it('sets initial password after Google Re-Auth and switches user state', async () => {
        const user = useUserStore()
        user.setAccessToken('old-access')
        user.setUserInfo({
            user_id: 2,
            username: 'google_solo',
            has_usable_password: false,
            reauth_set_password_valid: true,
            auth_methods: {
                password: false,
                google: { enabled: true, connected: true, email: 'solo@example.invalid' },
            },
        })
        api.post.mockResolvedValue({
            data: {
                msg: 'Password set successfully!',
                data: {
                    user_id: 2,
                    username: 'google_solo',
                    photo: '',
                    profile: '',
                    access_token: 'new-set-access',
                    has_usable_password: true,
                    reauth_set_password_valid: false,
                    auth_methods: {
                        password: true,
                        google: { enabled: true, connected: true, email: 'solo@example.invalid' },
                    },
                },
            },
        })

        const wrapper = mount(SetPassword)
        expect(wrapper.text()).toContain('google_solo')
        expect(wrapper.text()).toContain('5 minutes')
        const inputs = wrapper.findAll('input[type="password"]')
        await inputs[0].setValue('StrongPass!2026')
        await inputs[1].setValue('StrongPass!2026')
        await wrapper.find('form').trigger('submit.prevent')
        await flushPromises()

        expect(api.post).toHaveBeenCalledWith('/api/user/account/set_password/', {
            new_password: 'StrongPass!2026',
        })
        expect(user.accessToken).toBe('new-set-access')
        expect(user.hasUsablePassword).toBe(true)
        expect(user.reauthSetPasswordValid).toBe(false)
        expect(wrapper.emitted('toast')).toEqual([['Password set successfully!', true]])
    })

    it('recovers to Verify with Google view when set_password returns reauth_required', async () => {
        const user = useUserStore()
        user.setUserInfo({
            user_id: 2,
            username: 'google_solo',
            has_usable_password: false,
            reauth_set_password_valid: true,
            auth_methods: {
                password: false,
                google: { enabled: true, connected: true, email: 'solo@example.invalid' },
            },
        })
        api.post.mockRejectedValue(
            Object.assign(new Error('Google verification has expired. Please verify with Google again.'), {
                code: 'reauth_required',
                status: 400,
                isApiError: true,
            })
        )

        const wrapper = mount(SetPassword)
        const inputs = wrapper.findAll('input[type="password"]')
        await inputs[0].setValue('StrongPass!2026')
        await inputs[1].setValue('StrongPass!2026')
        await wrapper.find('form').trigger('submit.prevent')
        await flushPromises()

        expect(user.reauthSetPasswordValid).toBe(false)
        expect(wrapper.find('button').text()).toBe('Verify with Google')
        expect(wrapper.find('[role="alert"]').text()).toBe(
            'Google verification has expired. Please verify with Google again.'
        )
    })

    it('surfaces 429 rate-limit message on Google disconnect', async () => {
        const user = useUserStore()
        user.setUserInfo({
            user_id: 3,
            username: 'both_user',
            has_usable_password: true,
            auth_methods: {
                password: true,
                google: { enabled: true, connected: true, email: 'both@example.invalid' },
            },
        })
        api.post.mockRejectedValue(
            Object.assign(new Error('Too many attempts. Please wait 30 seconds and try again.'), {
                code: 'throttled',
                status: 429,
                isApiError: true,
            })
        )

        const wrapper = mount(GoogleAuth)
        await wrapper.find('button').trigger('click')
        await wrapper.find('input[type="password"]').setValue('CurrentPass!9')
        await wrapper.find('form').trigger('submit.prevent')
        await flushPromises()

        expect(wrapper.find('[role="alert"]').text()).toBe(
            'Too many attempts. Please wait 30 seconds and try again.'
        )
    })
})
