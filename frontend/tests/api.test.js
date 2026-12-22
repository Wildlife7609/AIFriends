import { describe, it, expect, vi, beforeEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'

const { mockAxiosPost, mockApiCall, interceptorHolder } = vi.hoisted(() => ({
    mockAxiosPost: vi.fn(),
    mockApiCall: vi.fn(),
    interceptorHolder: {
        responseRejected: null,
    },
}))

vi.mock('axios', () => {
    const createInstance = () => {
        const instance = (...args) => mockApiCall(...args)
        instance.interceptors = {
            request: { use: vi.fn() },
            response: {
                use: vi.fn((_onFulfilled, onRejected) => {
                    interceptorHolder.responseRejected = onRejected
                }),
            },
        }
        return instance
    }
    return {
        default: {
            create: vi.fn(createInstance),
            post: mockAxiosPost,
        },
    }
})

import { refreshAccessToken } from '@/js/http/api.js'
import { useUserStore } from '@/stores/user.js'
import { useToastStore } from '@/stores/toast.js'
import { useGeminiKeyStore } from '@/stores/geminiKey.js'

describe('api.js refreshAccessToken & response interceptor', () => {
    beforeEach(() => {
        setActivePinia(createPinia())
        vi.clearAllMocks()
    })

    it('deduplicates concurrent refreshAccessToken calls (single-flight) and resets after settling', async () => {
        const user = useUserStore()
        let resolveFirst
        mockAxiosPost.mockImplementationOnce(
            () => new Promise(resolve => { resolveFirst = resolve })
        )

        const p1 = refreshAccessToken()
        const p2 = refreshAccessToken()
        expect(mockAxiosPost).toHaveBeenCalledTimes(1)

        resolveFirst({ status: 200, data: { result: true, access: 'token-1' } })
        await expect(Promise.all([p1, p2])).resolves.toEqual(['token-1', 'token-1'])
        expect(user.accessToken).toBe('token-1')

        // Subsequent call after settle triggers a fresh refresh POST
        mockAxiosPost.mockResolvedValueOnce({ status: 200, data: { result: true, access: 'token-2' } })
        await expect(refreshAccessToken()).resolves.toBe('token-2')
        expect(mockAxiosPost).toHaveBeenCalledTimes(2)
        expect(user.accessToken).toBe('token-2')
    })

    it('logs out once on 401 refresh failure and does not log out on 429 or missing access', async () => {
        const user = useUserStore()
        const toast = useToastStore()
        user.id = 7
        user.setAccessToken('old-token')
        const logoutSpy = vi.spyOn(user, 'logout')

        // 429: show warning toast once, do NOT log out
        const rateLimitErr = Object.assign(new Error('Too many requests'), {
            response: { status: 429, data: { msg: 'Please wait 30 seconds.' } },
        })
        mockAxiosPost.mockRejectedValueOnce(rateLimitErr)
        await expect(refreshAccessToken()).rejects.toThrow('Too many requests')
        expect(logoutSpy).not.toHaveBeenCalled()
        expect(toast.visible).toBe(true)
        expect(toast.type).toBe('warning')
        expect(toast.message).toBe('Please wait 30 seconds.')

        // 200 without access: reject without logging out
        mockAxiosPost.mockResolvedValueOnce({ status: 200, data: { result: true } })
        await expect(refreshAccessToken()).rejects.toThrow('without an access token')
        expect(logoutSpy).not.toHaveBeenCalled()

        // 401 with concurrent waiters: reject both, call logout() only once
        let rejectAuth
        mockAxiosPost.mockImplementationOnce(
            () => new Promise((_resolve, reject) => { rejectAuth = reject })
        )
        const p1 = refreshAccessToken()
        const p2 = refreshAccessToken()
        const authErr = Object.assign(new Error('Expired'), { response: { status: 401 } })
        rejectAuth(authErr)

        await expect(p1).rejects.toThrow('Expired')
        await expect(p2).rejects.toThrow('Expired')
        expect(logoutSpy).toHaveBeenCalledTimes(1)
        expect(user.id).toBe(0)
    })

    it('retries 401 once via response interceptor and reports Gemini key errors on non-401', async () => {
        const geminiKey = useGeminiKeyStore()
        mockAxiosPost.mockResolvedValueOnce({ status: 200, data: { access: 'new-jwt' } })
        mockApiCall.mockResolvedValueOnce({ status: 200, data: { ok: true } })

        // Config with missing headers object should be initialized defensively
        const config = { url: '/api/test/' }
        const res = await interceptorHolder.responseRejected({
            config,
            response: { status: 401, data: {} },
        })

        expect(res).toEqual({ status: 200, data: { ok: true } })
        expect(config._retry).toBe(true)
        expect(config.headers.Authorization).toBe('Bearer new-jwt')

        // Second 401 with _retry=true does NOT call refresh again
        const secondErr = { config: { url: '/api/test/', _retry: true }, response: { status: 401, data: {} } }
        await expect(interceptorHolder.responseRejected(secondErr)).rejects.toBe(secondErr)
        expect(mockAxiosPost).toHaveBeenCalledTimes(1)

        // Non-401 Gemini errors report problem to geminiKey store
        const paidErr = {
            config: { url: '/api/test/' },
            response: { status: 402, data: { code: 'gemini_paid_required', msg: 'Billing required.' } },
        }
        await expect(interceptorHolder.responseRejected(paidErr)).rejects.toBe(paidErr)
        expect(geminiKey.photoUnavailable).toBe(true)

        const invalidKeyErr = {
            config: { url: '/api/test/' },
            response: { status: 400, data: { code: 'gemini_key_invalid', msg: 'Invalid key.' } },
        }
        await expect(interceptorHolder.responseRejected(invalidKeyErr)).rejects.toBe(invalidKeyErr)
        expect(geminiKey.problemCode).toBe('gemini_key_invalid')
    })
})
