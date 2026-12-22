import { describe, it, expect, vi, beforeEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'

const { mockAxiosPost, mockApiCall, mockIsCancel, interceptorHolder } = vi.hoisted(() => ({
    mockAxiosPost: vi.fn(),
    mockApiCall: vi.fn(),
    mockIsCancel: vi.fn(() => false),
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
            isCancel: mockIsCancel,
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
        mockIsCancel.mockReturnValue(false)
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

        // 429: do NOT log out and do NOT show a side-effect toast in api.js (caller displays once)
        const rateLimitErr = Object.assign(new Error('Request failed with status code 429'), {
            response: { status: 429, data: { code: 'throttled', msg: 'Please wait 30 seconds.' } },
        })
        mockAxiosPost.mockRejectedValueOnce(rateLimitErr)
        await expect(refreshAccessToken()).rejects.toMatchObject({
            message: 'Please wait 30 seconds.',
            status: 429,
            code: 'throttled',
            isApiError: true,
        })
        expect(logoutSpy).not.toHaveBeenCalled()
        expect(toast.visible).toBe(false)

        // 429 without msg falls back to rate-limit message
        mockAxiosPost.mockRejectedValueOnce(
            Object.assign(new Error('429'), { response: { status: 429, data: { msg: '   ' } } })
        )
        await expect(refreshAccessToken()).rejects.toMatchObject({
            message: 'Too many requests. Please wait a moment and try again.',
            status: 429,
            isApiError: true,
        })
        expect(toast.visible).toBe(false)

        // 200 without access: reject with safe fallback without logging out or leaking internal detail
        mockAxiosPost.mockResolvedValueOnce({ status: 200, data: { result: true } })
        await expect(refreshAccessToken()).rejects.toMatchObject({
            message: 'Something went wrong. Please try again.',
            isApiError: true,
        })
        expect(logoutSpy).not.toHaveBeenCalled()

        // 401 with concurrent waiters: reject both with normalized Error, call logout() only once
        let rejectAuth
        mockAxiosPost.mockImplementationOnce(
            () => new Promise((_resolve, reject) => { rejectAuth = reject })
        )
        const p1 = refreshAccessToken()
        const p2 = refreshAccessToken()
        const authErr = Object.assign(new Error('Request failed with status code 401'), {
            response: { status: 401, data: { code: 'unauthenticated', msg: 'Session expired.' } },
        })
        rejectAuth(authErr)

        await expect(p1).rejects.toMatchObject({ message: 'Session expired.', status: 401, isApiError: true })
        await expect(p2).rejects.toMatchObject({ message: 'Session expired.', status: 401, isApiError: true })
        expect(logoutSpy).toHaveBeenCalledTimes(1)
        expect(user.id).toBe(0)
    })

    it('retries 401 once and does not double-convert errors when retry fails again', async () => {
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

        // Second 401 with _retry=true does NOT call refresh again and rejects with normalized Error
        const secondRawErr = {
            config: { url: '/api/test/', _retry: true },
            response: { status: 401, data: { code: 'unauthenticated', msg: 'Invalid token.' } },
        }
        const normalizedErr = await interceptorHolder.responseRejected(secondRawErr).catch(e => e)
        expect(normalizedErr).toBeInstanceOf(Error)
        expect(normalizedErr.message).toBe('Invalid token.')
        expect(normalizedErr.status).toBe(401)
        expect(normalizedErr.code).toBe('unauthenticated')
        expect(normalizedErr.isApiError).toBe(true)
        expect(mockAxiosPost).toHaveBeenCalledTimes(1)

        // Passing an already-normalized Error back through the interceptor returns the exact same instance
        await expect(interceptorHolder.responseRejected(normalizedErr)).rejects.toBe(normalizedErr)

        // When refreshAccessToken fails during 401 handling, interceptor propagates the normalized error directly
        mockAxiosPost.mockRejectedValueOnce(
            Object.assign(new Error('401'), {
                response: { status: 401, data: { code: 'unauthenticated', msg: 'Refresh expired.' } },
            })
        )
        const refreshFailedErr = await interceptorHolder.responseRejected({
            config: { url: '/api/protected/' },
            response: { status: 401, data: {} },
        }).catch(e => e)
        expect(refreshFailedErr).toBeInstanceOf(Error)
        expect(refreshFailedErr.message).toBe('Refresh expired.')
        expect(refreshFailedErr.status).toBe(401)
        expect(refreshFailedErr.isApiError).toBe(true)
    })

    it('normalizes 400, 429, 500, and DRF detail responses into standard Error', async () => {
        // Ordinary 400 error
        await expect(interceptorHolder.responseRejected({
            config: { url: '/api/create/' },
            response: { status: 400, data: { result: false, code: 'bad_request', msg: 'Name is required.' } },
        })).rejects.toMatchObject({
            message: 'Name is required.',
            code: 'bad_request',
            status: 400,
            isApiError: true,
        })

        // 429 throttled error
        await expect(interceptorHolder.responseRejected({
            config: { url: '/api/login/' },
            response: {
                status: 429,
                data: { result: false, code: 'throttled', msg: 'Too many attempts. Please wait 42 seconds and try again.' },
            },
        })).rejects.toMatchObject({
            message: 'Too many attempts. Please wait 42 seconds and try again.',
            code: 'throttled',
            status: 429,
            isApiError: true,
        })

        // 500 sanitized backend error
        await expect(interceptorHolder.responseRejected({
            config: { url: '/api/profile/' },
            response: {
                status: 500,
                data: { result: false, code: 'internal_error', msg: 'An internal server error occurred. Please try again later.' },
            },
        })).rejects.toMatchObject({
            message: 'An internal server error occurred. Please try again later.',
            code: 'internal_error',
            status: 500,
            isApiError: true,
        })

        // DRF detail fallback
        await expect(interceptorHolder.responseRejected({
            config: { url: '/api/admin/' },
            response: { status: 403, data: { detail: 'Forbidden action.' } },
        })).rejects.toMatchObject({
            message: 'Forbidden action.',
            status: 403,
            isApiError: true,
        })
    })

    it('reports Gemini key errors to geminiKey store, marks handledByBanner, and respects suppressGlobalBanner', async () => {
        const geminiKey = useGeminiKeyStore()

        // Paid-only feature error does NOT show global banner -> handledByBanner stays falsy
        const paidErr = {
            config: { url: '/api/test/' },
            response: { status: 402, data: { code: 'gemini_paid_required', msg: 'Billing required.' } },
        }
        const paidRejected = await interceptorHolder.responseRejected(paidErr).catch(e => e)
        expect(paidRejected).toMatchObject({
            message: 'Billing required.',
            code: 'gemini_paid_required',
            status: 402,
            isApiError: true,
        })
        expect(paidRejected.handledByBanner).toBeUndefined()
        expect(geminiKey.photoUnavailable).toBe(true)

        // Key-level error triggers global banner -> handledByBanner = true
        const invalidKeyErr = {
            config: { url: '/api/test/' },
            response: { status: 400, data: { code: 'gemini_key_invalid', msg: 'Invalid key.' } },
        }
        await expect(interceptorHolder.responseRejected(invalidKeyErr)).rejects.toMatchObject({
            message: 'Invalid key.',
            code: 'gemini_key_invalid',
            status: 400,
            isApiError: true,
            handledByBanner: true,
        })
        expect(geminiKey.problemCode).toBe('gemini_key_invalid')

        // suppressGlobalBanner prevents polluting global banner (e.g. saving a new key in Profile)
        geminiKey.clearProblem()
        const suppressedErr = {
            config: { url: '/api/user/gemini_key/', suppressGlobalBanner: true },
            response: { status: 400, data: { code: 'gemini_key_invalid', msg: 'Key rejected.' } },
        }
        const suppressedRejected = await interceptorHolder.responseRejected(suppressedErr).catch(e => e)
        expect(suppressedRejected.message).toBe('Key rejected.')
        expect(suppressedRejected.handledByBanner).toBeUndefined()
        expect(geminiKey.problemCode).toBe('')
    })

    it('preserves field-level details dict on normalized API errors', async () => {
        const err = await interceptorHolder.responseRejected({
            config: { url: '/api/user/profile/update/' },
            response: {
                status: 400,
                data: {
                    result: false,
                    code: 'bad_request',
                    msg: 'Username already exists',
                    details: { username: ['Username already exists'] },
                },
            },
        }).catch(e => e)

        expect(err.details).toEqual({ username: ['Username already exists'] })
    })

    it('provides safe fallbacks for network errors, timeouts, non-JSON proxy responses, and blank fields', async () => {
        // Network disconnected
        await expect(interceptorHolder.responseRejected({
            config: { url: '/api/test/' },
            code: 'ERR_NETWORK',
            message: 'Network Error',
        })).rejects.toMatchObject({
            message: 'Network error. Please check your connection.',
            isApiError: true,
        })

        // Request timeout
        await expect(interceptorHolder.responseRejected({
            config: { url: '/api/test/' },
            code: 'ECONNABORTED',
            message: 'timeout of 5000ms exceeded',
        })).rejects.toMatchObject({
            message: 'Request timed out. Please try again.',
            isApiError: true,
        })

        // Non-JSON 502 HTML from proxy
        await expect(interceptorHolder.responseRejected({
            config: { url: '/api/test/' },
            response: { status: 502, data: '<html><body>502 Bad Gateway</body></html>' },
        })).rejects.toMatchObject({
            message: 'Something went wrong. Please try again.',
            status: 502,
            isApiError: true,
        })

        // Blank msg / detail fields
        await expect(interceptorHolder.responseRejected({
            config: { url: '/api/test/' },
            response: { status: 400, data: { msg: '   ', detail: '' } },
        })).rejects.toMatchObject({
            message: 'Something went wrong. Please try again.',
            status: 400,
            isApiError: true,
        })
    })

    it('preserves original canceled request errors without conversion', async () => {
        const canceledErr = Object.assign(new Error('canceled'), { name: 'CanceledError', code: 'ERR_CANCELED' })
        await expect(interceptorHolder.responseRejected(canceledErr)).rejects.toBe(canceledErr)
        expect(canceledErr.isApiError).toBeUndefined()

        const abortErr = Object.assign(new Error('The operation was aborted.'), { name: 'AbortError' })
        await expect(interceptorHolder.responseRejected(abortErr)).rejects.toBe(abortErr)

        const axiosCancelErr = new Error('custom cancel')
        mockIsCancel.mockReturnValueOnce(true)
        await expect(interceptorHolder.responseRejected(axiosCancelErr)).rejects.toBe(axiosCancelErr)
    })

    it('sanitizes unexpected non-API program exceptions so internal details are never shown', async () => {
        const internalBug = new TypeError("Cannot read properties of undefined (reading 'foo')")
        const rejected = await interceptorHolder.responseRejected(internalBug).catch(e => e)
        expect(rejected).toBeInstanceOf(Error)
        expect(rejected.message).toBe('Something went wrong. Please try again.')
        expect(rejected.cause).toBe(internalBug)
        expect(rejected.isApiError).toBe(true)
    })
})
