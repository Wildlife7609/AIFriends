import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { setActivePinia, createPinia } from 'pinia'

const { mockAxiosPost } = vi.hoisted(() => ({
    mockAxiosPost: vi.fn(),
}))

vi.mock('axios', () => {
    const createInstance = () => ({
        interceptors: {
            request: { use: vi.fn() },
            response: { use: vi.fn() },
        },
    })
    return {
        default: {
            create: vi.fn(createInstance),
            post: mockAxiosPost,
        },
    }
})

// Uses the REAL @microsoft/fetch-event-source implementation with stubbed fetch
import streamApi from '@/js/http/streamApi.js'
import { useUserStore } from '@/stores/user.js'
import { useGeminiKeyStore } from '@/stores/geminiKey.js'

function sseResponse(frames) {
    const encoder = new TextEncoder()
    const stream = new ReadableStream({
        start(controller) {
            for (const frame of frames) {
                controller.enqueue(encoder.encode(`data: ${frame}\n\n`))
            }
            controller.close()
        },
    })
    return new Response(stream, {
        status: 200,
        headers: { 'content-type': 'text/event-stream' },
    })
}

function jsonErrorResponse(status, body) {
    return new Response(JSON.stringify(body), {
        status,
        headers: { 'content-type': 'application/json' },
    })
}

describe('streamApi (real fetchEventSource)', () => {
    let fetchMock

    beforeEach(() => {
        setActivePinia(createPinia())
        vi.clearAllMocks()
        fetchMock = vi.fn()
        vi.stubGlobal('fetch', fetchMock)
    })

    afterEach(() => {
        vi.unstubAllGlobals()
    })

    it('refreshes accessToken on 401, stops old fetchEventSource, and succeeds on retry', async () => {
        const userStore = useUserStore()
        userStore.setAccessToken('expired-token')

        mockAxiosPost.mockResolvedValue({
            status: 200,
            data: { result: true, access: 'fresh-token' },
        })

        const seenAuthHeaders = []
        fetchMock.mockImplementation(async (_url, init) => {
            seenAuthHeaders.push(init.headers.Authorization)
            if (init.headers.Authorization !== 'Bearer fresh-token') {
                return jsonErrorResponse(401, { code: 'unauthenticated', msg: 'Token expired.' })
            }
            return sseResponse([JSON.stringify({ content: 'hello' }), '[DONE]'])
        })

        const chunks = []
        const onError = vi.fn()
        await streamApi('/api/friend/chat/', {
            body: { friend_id: 1, message: 'hi' },
            onmessage: (data, done) => chunks.push({ data, done }),
            onerror: onError,
        })

        expect(userStore.accessToken).toBe('fresh-token')
        expect(seenAuthHeaders).toEqual(['Bearer expired-token', 'Bearer fresh-token'])
        expect(mockAxiosPost).toHaveBeenCalledTimes(1)
        expect(onError).not.toHaveBeenCalled()
        expect(chunks).toEqual([
            { data: { content: 'hello' }, done: false },
            { data: '', done: true },
        ])
    })

    it('stops after one retry when the server keeps returning 401', async () => {
        const userStore = useUserStore()
        userStore.setAccessToken('expired-token')

        mockAxiosPost.mockResolvedValue({
            status: 200,
            data: { result: true, access: 'still-rejected-token' },
        })

        const seenAuthHeaders = []
        fetchMock.mockImplementation(async (_url, init) => {
            seenAuthHeaders.push(init.headers.Authorization)
            return jsonErrorResponse(401, { code: 'unauthenticated', msg: 'Invalid token.' })
        })

        const onError = vi.fn()
        await expect(
            streamApi('/api/friend/chat/', {
                body: { friend_id: 1, message: 'hi' },
                onerror: onError,
            })
        ).rejects.toThrow('Invalid token.')

        expect(mockAxiosPost).toHaveBeenCalledTimes(1)
        expect(seenAuthHeaders).toEqual(['Bearer expired-token', 'Bearer still-rejected-token'])
        expect(onError).toHaveBeenCalledTimes(1)
    })

    it('does not retry when refresh fails with 401 and logs user out', async () => {
        const userStore = useUserStore()
        userStore.setAccessToken('expired-token')
        userStore.id = 42

        const refreshErr = Object.assign(new Error('Refresh failed'), {
            response: { status: 401, data: { msg: 'Token expired.' } },
        })
        mockAxiosPost.mockRejectedValue(refreshErr)

        fetchMock.mockResolvedValue(jsonErrorResponse(401, { msg: 'Expired.' }))

        const onError = vi.fn()
        await expect(
            streamApi('/api/friend/chat/', {
                body: { friend_id: 1, message: 'hi' },
                onerror: onError,
            })
        ).rejects.toThrow('Token expired.')

        expect(fetchMock).toHaveBeenCalledTimes(1)
        expect(userStore.id).toBe(0)
        expect(userStore.accessToken).toBe('')
        expect(onError).toHaveBeenCalledTimes(1)
    })

    it('does not issue a retry request if aborted while token refresh is pending', async () => {
        const userStore = useUserStore()
        userStore.setAccessToken('expired-token')

        const controller = new AbortController()
        let resolveRefresh
        mockAxiosPost.mockImplementation(
            () => new Promise(resolve => { resolveRefresh = resolve })
        )

        fetchMock.mockResolvedValueOnce(jsonErrorResponse(401, { msg: 'Expired.' }))

        const onError = vi.fn()
        const streamPromise = streamApi('/api/friend/chat/', {
            body: { friend_id: 1, message: 'hi' },
            signal: controller.signal,
            onerror: onError,
        })

        await vi.waitFor(() => expect(mockAxiosPost).toHaveBeenCalledTimes(1))
        controller.abort()
        resolveRefresh({ status: 200, data: { result: true, access: 'fresh-token' } })

        await streamPromise
        expect(fetchMock).toHaveBeenCalledTimes(1)
        expect(onError).not.toHaveBeenCalled()
    })

    it('reports Gemini key errors to geminiKey store on non-401 error responses', async () => {
        const userStore = useUserStore()
        userStore.setAccessToken('valid-token')
        const geminiKey = useGeminiKeyStore()

        fetchMock.mockResolvedValueOnce(
            jsonErrorResponse(400, {
                result: false,
                code: 'gemini_key_invalid',
                msg: 'Your Gemini API key is invalid.',
            })
        )

        const onError = vi.fn()
        await expect(
            streamApi('/api/friend/chat/', {
                body: { friend_id: 1, message: 'hi' },
                onerror: onError,
            })
        ).rejects.toMatchObject({
            message: 'Your Gemini API key is invalid.',
            code: 'gemini_key_invalid',
        })

        expect(geminiKey.problemCode).toBe('gemini_key_invalid')
        expect(geminiKey.problem).toBe('Your Gemini API key is invalid.')
        expect(onError).toHaveBeenCalledTimes(1)
    })

    it('falls back to a safe message on non-JSON error responses', async () => {
        const userStore = useUserStore()
        userStore.setAccessToken('valid-token')

        fetchMock.mockResolvedValueOnce(
            new Response('<html>502 Bad Gateway</html>', {
                status: 502,
                headers: { 'content-type': 'text/html' },
            })
        )

        const onError = vi.fn()
        await expect(
            streamApi('/api/friend/chat/', {
                body: { friend_id: 1, message: 'hi' },
                onerror: onError,
            })
        ).rejects.toMatchObject({
            message: 'Something went wrong. Please try again.',
            status: 502,
            isApiError: true,
        })
        expect(onError).toHaveBeenCalledTimes(1)
    })

    it('normalizes fetch network TypeError to a safe network error message', async () => {
        const userStore = useUserStore()
        userStore.setAccessToken('valid-token')

        const networkTypeError = new TypeError('Failed to fetch')
        fetchMock.mockRejectedValueOnce(networkTypeError)

        const onError = vi.fn()
        const err = await streamApi('/api/friend/chat/', {
            body: { friend_id: 1, message: 'hi' },
            onerror: onError,
        }).catch(e => e)

        expect(err).toBeInstanceOf(Error)
        expect(err.message).toBe('Network error. Please check your connection.')
        expect(err.isApiError).toBe(true)
        expect(err.cause).toBe(networkTypeError)
        expect(onError).toHaveBeenCalledWith(err)
    })
})
