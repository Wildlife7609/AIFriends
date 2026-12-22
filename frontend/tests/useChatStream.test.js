import { describe, expect, it, vi } from 'vitest'
import { useChatStream } from '@/composables/useChatStream.js'

function createFakeStream(events = [], { error = null } = {}) {
    return vi.fn(async (_url, options) => {
        for (const ev of events) {
            options.onmessage(ev, false)
        }
        if (error) {
            options.onerror(error)
            throw error
        }
        options.onmessage('', true)
    })
}

describe('useChatStream', () => {
    it('dispatches all SSE event types and forwards request parameters', async () => {
        const fakeStream = createFakeStream([
            { type: 'content', content: 'Hello ' },
            { type: 'content', content: 'world' },
            { type: 'search_suggestions', html: '<a href="https://google.com">q</a>' },
            { type: 'image_pending', parent_message_id: 42 },
            { type: 'audio', audio: 'AQID', format: 'pcm' },
            { type: 'meta', meta: { id: 42, output: 'Hello world' } },
        ])
        const handlers = {
            onContent: vi.fn(),
            onSearchSuggestions: vi.fn(),
            onImagePending: vi.fn(),
            onAudioChunk: vi.fn(),
            onMeta: vi.fn(),
            onFinally: vi.fn(),
        }

        const { send } = useChatStream(handlers, {
            streamApi: fakeStream,
            getGeminiKey: () => ({ reportProblem: vi.fn() }),
        })

        await send({ friendId: 7, message: 'hi', voiceEnabled: true, photo: true, search: true })

        expect(fakeStream).toHaveBeenCalledWith('/api/friend/chat/', expect.objectContaining({
            method: 'POST',
            body: { friend_id: 7, message: 'hi', voice_enabled: true, photo: true, search: true },
        }))
        expect(handlers.onContent).toHaveBeenNthCalledWith(1, 'Hello ')
        expect(handlers.onContent).toHaveBeenNthCalledWith(2, 'world')
        expect(handlers.onSearchSuggestions).toHaveBeenCalledWith('<a href="https://google.com">q</a>')
        expect(handlers.onImagePending).toHaveBeenCalledWith(42)
        expect(handlers.onAudioChunk).toHaveBeenCalledWith('AQID')
        expect(handlers.onMeta).toHaveBeenCalledWith({ id: 42, output: 'Hello world' })
        expect(handlers.onFinally).toHaveBeenCalledTimes(1)
    })

    it('reports Gemini key warnings/errors and suppresses duplicate chat notice when handled by global banner', async () => {
        const fakeStream = createFakeStream([
            { type: 'warning', msg: 'Search needs billing', code: 'gemini_search_unavailable' },
            { type: 'error', msg: 'Invalid key', code: 'gemini_key_invalid' },
        ])
        // Simulate real store behavior: search_unavailable returns false (no banner), key_invalid returns true (banner)
        const reportProblem = vi.fn((code) => code !== 'gemini_search_unavailable' && code !== 'gemini_paid_required')
        const handlers = {
            onSystemNotice: vi.fn(),
            onClearPendingReply: vi.fn(),
            onSearchUnavailable: vi.fn(),
        }

        const { send } = useChatStream(handlers, {
            streamApi: fakeStream,
            getGeminiKey: () => ({ reportProblem }),
        })

        await send({ friendId: 1, message: 'hi', voiceEnabled: false })

        expect(handlers.onSystemNotice).toHaveBeenCalledTimes(1)
        expect(handlers.onSystemNotice).toHaveBeenCalledWith('Search needs billing', 'warning')
        expect(handlers.onSearchUnavailable).toHaveBeenCalledTimes(1)
        expect(handlers.onClearPendingReply).toHaveBeenCalledTimes(1)
        expect(reportProblem).toHaveBeenCalledWith('gemini_search_unavailable', 'Search needs billing')
        expect(reportProblem).toHaveBeenCalledWith('gemini_key_invalid', 'Invalid key')
    })

    it('aborts an in-flight stream when abort() or a new send() is called', async () => {
        const signals = []
        const resolvers = []
        const hangingStream = vi.fn((_url, options) => {
            signals.push(options.signal)
            return new Promise((resolve) => {
                resolvers.push(resolve)
            })
        })
        const onInterrupted = vi.fn()
        const { send, abort } = useChatStream({ onInterrupted }, {
            streamApi: hangingStream,
            getGeminiKey: () => ({ reportProblem: vi.fn() }),
        })

        const p1 = send({ friendId: 1, message: 'first', voiceEnabled: false })
        expect(signals[0].aborted).toBe(false)

        // Starting a second send aborts the first
        const p2 = send({ friendId: 1, message: 'second', voiceEnabled: false })
        expect(signals[0].aborted).toBe(true)
        expect(signals[1].aborted).toBe(false)
        expect(onInterrupted).toHaveBeenCalledTimes(1)

        // Finishing the first (aborted) promise must NOT clear the second stream's controller
        resolvers[0]()
        await p1

        expect(abort()).toBe(true)
        expect(signals[1].aborted).toBe(true)
        expect(onInterrupted).toHaveBeenCalledTimes(2)

        resolvers[1]()
        await p2
    })

    it('shows a fallback notice on unexpected network errors, but stays silent on AbortError', async () => {
        vi.spyOn(console, 'error').mockImplementation(() => {})
        const onSystemNotice = vi.fn()

        const netErr = new Error('Failed to fetch')
        await useChatStream({ onSystemNotice }, {
            streamApi: createFakeStream([], { error: netErr }),
            getGeminiKey: () => ({ reportProblem: vi.fn() }),
        }).send({ friendId: 1, message: 'hi', voiceEnabled: false })
        expect(onSystemNotice).toHaveBeenCalledWith("Couldn't get a reply. Please try again.", 'error')

        onSystemNotice.mockClear()
        const onClearPendingReply = vi.fn()
        const bannerErr = Object.assign(new Error('Your Gemini API key is invalid.'), {
            code: 'gemini_key_invalid',
            handledByBanner: true,
        })
        await useChatStream({ onSystemNotice, onClearPendingReply }, {
            streamApi: createFakeStream([], { error: bannerErr }),
            getGeminiKey: () => ({ reportProblem: vi.fn() }),
        }).send({ friendId: 1, message: 'hi', voiceEnabled: false })
        expect(onSystemNotice).not.toHaveBeenCalled()
        expect(onClearPendingReply).toHaveBeenCalledTimes(1)

        onSystemNotice.mockClear()
        const abortErr = Object.assign(new Error('Aborted'), { name: 'AbortError' })
        await useChatStream({ onSystemNotice }, {
            streamApi: createFakeStream([], { error: abortErr }),
            getGeminiKey: () => ({ reportProblem: vi.fn() }),
        }).send({ friendId: 1, message: 'hi', voiceEnabled: false })
        expect(onSystemNotice).not.toHaveBeenCalled()
    })
})
