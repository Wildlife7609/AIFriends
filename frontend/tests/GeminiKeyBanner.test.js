import { beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { nextTick } from 'vue'

const { mockGetGeminiKey } = vi.hoisted(() => ({
    mockGetGeminiKey: vi.fn(),
}))

vi.mock('@/modules/account.js', () => ({
    getGeminiKey: mockGetGeminiKey,
}))

vi.mock('vue-router', () => ({
    useRoute: () => ({ name: 'homepage' }),
}))

import GeminiKeyBanner from '@/components/GeminiKeyBanner.vue'
import { useUserStore } from '@/stores/user.js'
import { useGeminiKeyStore } from '@/stores/geminiKey.js'

function createDeferred() {
    let resolve, reject
    const promise = new Promise((res, rej) => {
        resolve = res
        reject = rej
    })
    return { promise, resolve, reject }
}

describe('GeminiKeyBanner in-flight request sequence guard', () => {
    beforeEach(() => {
        setActivePinia(createPinia())
        vi.clearAllMocks()
    })

    it('ignores stale getGeminiKey response after logout and same-account re-login', async () => {
        const firstReq = createDeferred()
        const secondReq = createDeferred()
        mockGetGeminiKey
            .mockReturnValueOnce(firstReq.promise)
            .mockReturnValueOnce(secondReq.promise)

        const user = useUserStore()
        const geminiKey = useGeminiKeyStore()

        const wrapper = mount(GeminiKeyBanner, {
            global: {
                stubs: {
                    RouterLink: true,
                    Teleport: true,
                },
            },
        })

        // Initial login as user 7 -> fires firstReq
        user.setAccessToken('token-1')
        user.id = 7
        await nextTick()
        expect(mockGetGeminiKey).toHaveBeenCalledTimes(1)

        // Logout -> then re-login as the same user 7 -> fires secondReq
        user.logout()
        await nextTick()
        user.setAccessToken('token-2')
        user.id = 7
        await nextTick()
        expect(mockGetGeminiKey).toHaveBeenCalledTimes(2)

        // Second request resolves first with fresh status
        secondReq.resolve({ has_key: true, key_hint: '9999', update_time: '2026-12-25' })
        await Promise.resolve()
        await nextTick()
        expect(geminiKey.hasKey).toBe(true)
        expect(geminiKey.keyHint).toBe('9999')

        // Earlier firstReq resolves late with stale status -> must be ignored
        firstReq.resolve({ has_key: false, key_hint: '', update_time: null })
        await Promise.resolve()
        await nextTick()
        expect(geminiKey.hasKey).toBe(true)
        expect(geminiKey.keyHint).toBe('9999')

        wrapper.unmount()
    })
})
