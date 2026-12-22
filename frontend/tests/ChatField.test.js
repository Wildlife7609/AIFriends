import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

let capturedStreamHandlers = null

vi.mock('@/js/http/api.js', () => ({ default: { get: vi.fn(), post: vi.fn() } }))
vi.mock('@/composables/useChatStream.js', () => ({
    useChatStream: (handlers) => {
        capturedStreamHandlers = handlers
        return {
            send: vi.fn(),
            abort: vi.fn(),
        }
    },
}))

import api from '@/js/http/api.js'
import ChatField from '@/components/character/chat_field/ChatField.vue'
import { useToastStore } from '@/stores/toast'

const mountedWrappers = []

function mountChatField() {
    const wrapper = mount(ChatField, {
        props: {
            friend: {
                friend_id: 42,
                character: { name: 'Mika', background_image: '' },
            },
        },
        global: {
            stubs: {
                Teleport: true,
                Transition: false,
                CharacterPhotoField: true,
                ChatHistory: {
                    name: 'ChatHistory',
                    props: ['history'],
                    emits: ['playAudio'],
                    template: '<div data-test="chat-history">{{ history.length }}</div>',
                    methods: { scrollToBottom: vi.fn() },
                },
                InputField: {
                    name: 'InputField',
                    emits: ['send', 'interrupt'],
                    template: '<div data-test="input-field" />',
                    methods: { focus: vi.fn(), close: vi.fn() },
                },
            },
        },
    })
    mountedWrappers.push(wrapper)
    return wrapper
}

beforeEach(() => {
    vi.useFakeTimers()
    localStorage.clear()
    vi.clearAllMocks()
    capturedStreamHandlers = null
    setActivePinia(createPinia())
})

afterEach(() => {
    while (mountedWrappers.length) {
        mountedWrappers.pop().unmount()
    }
    vi.useRealTimers()
})

describe('ChatField image polling cleanup', () => {
    it('stops polling interval when modal is closed', async () => {
        api.get.mockResolvedValue({ data: { result: true, status: 'pending' } })

        const wrapper = mountChatField()
        await wrapper.vm.showModal()
        await flushPromises()

        capturedStreamHandlers.onImagePending(101)
        await flushPromises()
        expect(api.get).toHaveBeenCalledTimes(1)

        // Next tick polls again while modal is open
        await vi.advanceTimersByTimeAsync(1000)
        await flushPromises()
        expect(api.get).toHaveBeenCalledTimes(2)

        // Close modal
        await wrapper.find('button[aria-label="Close"]').trigger('click')
        await flushPromises()

        // Advancing timers should NOT trigger any further polling
        await vi.advanceTimersByTimeAsync(5000)
        await flushPromises()
        expect(api.get).toHaveBeenCalledTimes(2)
    })

    it('ignores in-flight poll response that resolves after closeModal', async () => {
        let resolveInFlight
        api.get.mockImplementationOnce(() => new Promise((resolve) => {
            resolveInFlight = resolve
        }))

        const wrapper = mountChatField()
        await wrapper.vm.showModal()
        await flushPromises()

        capturedStreamHandlers.onImagePending(202)
        expect(api.get).toHaveBeenCalledTimes(1)

        // Close modal while the check_image request is still in flight
        await wrapper.find('button[aria-label="Close"]').trigger('click')
        await flushPromises()

        // Reopen modal (clean history)
        await wrapper.vm.showModal()
        await flushPromises()
        expect(wrapper.find('[data-test="chat-history"]').text()).toBe('0')

        // Now the stale in-flight poll resolves with a ready image
        resolveInFlight({
            data: {
                result: true,
                status: 'ready',
                message: { id: 999, output: '/media/photo.png', create_time: '2026-12-21T00:00:00Z' },
            },
        })
        await flushPromises()

        // Stale response must NOT pollute the reopened chat history
        expect(wrapper.find('[data-test="chat-history"]').text()).toBe('0')
    })

    it('stops polling and ignores in-flight responses on unmount', async () => {
        let resolveInFlight
        api.get.mockImplementationOnce(() => new Promise((resolve) => {
            resolveInFlight = resolve
        }))

        const wrapper = mountChatField()
        await wrapper.vm.showModal()
        await flushPromises()

        capturedStreamHandlers.onImagePending(303)
        expect(api.get).toHaveBeenCalledTimes(1)

        wrapper.unmount()

        // Advancing timers after unmount must not trigger any further polls
        await vi.advanceTimersByTimeAsync(5000)
        await flushPromises()
        expect(api.get).toHaveBeenCalledTimes(1)

        // Resolving the in-flight request after unmount must not throw or trigger more calls
        resolveInFlight({
            data: {
                result: true,
                status: 'ready',
                message: { id: 1000, output: '/media/photo2.png', create_time: '2026-12-21T00:00:00Z' },
            },
        })
        await flushPromises()
        expect(api.get).toHaveBeenCalledTimes(1)
    })
})

describe('ChatField playMessageAudio error paths', () => {
    it('shows backend msg and resets playState when TTS returns non-success', async () => {
        api.post.mockResolvedValueOnce({ data: { result: false, msg: 'Voice synthesis quota exceeded.' } })
        const wrapper = mountChatField()
        const toast = useToastStore()
        const toastSpy = vi.spyOn(toast, 'show')

        await wrapper.vm.showModal()
        await flushPromises()

        const msg = { id: 'ai-12', role: 'assistant', content: 'Hello', playState: 'idle' }
        wrapper.findComponent({ name: 'ChatHistory' }).vm.$emit('playAudio', msg)
        await flushPromises()

        expect(toastSpy).toHaveBeenCalledWith('Voice synthesis quota exceeded.', 'error', 4000)
        expect(msg.playState).toBe('idle')
    })

    it('shows fallback toast and resets playState when TTS succeeds without audio_url', async () => {
        api.post.mockResolvedValueOnce({ data: { result: true, audio_url: '' } })
        const wrapper = mountChatField()
        const toast = useToastStore()
        const toastSpy = vi.spyOn(toast, 'show')

        await wrapper.vm.showModal()
        await flushPromises()

        const msg = { id: 'ai-13', role: 'assistant', content: 'Hello', playState: 'idle' }
        wrapper.findComponent({ name: 'ChatHistory' }).vm.$emit('playAudio', msg)
        await flushPromises()

        expect(toastSpy).toHaveBeenCalledWith('No audio URL available', 'error', 4000)
        expect(msg.playState).toBe('idle')
    })

    it('displays normalized API error message and resets playState on TTS failure', async () => {
        api.post.mockRejectedValueOnce(
            Object.assign(new Error('Something went wrong. Please try again.'), { status: 502, isApiError: true })
        )
        const wrapper = mountChatField()
        const toast = useToastStore()
        const toastSpy = vi.spyOn(toast, 'show')

        await wrapper.vm.showModal()
        await flushPromises()

        const msg = { id: 'ai-14', role: 'assistant', content: 'Hello', playState: 'idle' }
        wrapper.findComponent({ name: 'ChatHistory' }).vm.$emit('playAudio', msg)
        await flushPromises()

        expect(toastSpy).toHaveBeenCalledWith('Something went wrong. Please try again.', 'error', 4000)
        expect(msg.playState).toBe('idle')
    })

    it('does not play audio if modal is closed while TTS request is in flight', async () => {
        let resolveTts
        api.post.mockImplementationOnce(() => new Promise((resolve) => {
            resolveTts = resolve
        }))

        const playSpy = vi.fn().mockResolvedValue(undefined)
        const AudioMock = vi.fn(function () { return { play: playSpy, pause: vi.fn() } })
        vi.stubGlobal('Audio', AudioMock)

        try {
            const wrapper = mountChatField()
            await wrapper.vm.showModal()
            await flushPromises()

            const msg = { id: 'ai-15', role: 'assistant', content: 'Hello', playState: 'idle' }
            wrapper.findComponent({ name: 'ChatHistory' }).vm.$emit('playAudio', msg)
            await flushPromises()

            // Close modal before TTS finishes
            await wrapper.find('button[aria-label="Close"]').trigger('click')
            await flushPromises()

            resolveTts({ data: { result: true, audio_url: '/media/voice.mp3' } })
            await flushPromises()

            expect(AudioMock).not.toHaveBeenCalled()
            expect(playSpy).not.toHaveBeenCalled()
            expect(msg.playState).toBe('idle')
        } finally {
            vi.unstubAllGlobals()
        }
    })

    it('ignores stale TTS failure toast if user switched to another message', async () => {
        let rejectFirst
        api.post.mockImplementationOnce(() => new Promise((_, reject) => {
            rejectFirst = reject
        }))

        const playSpy = vi.fn().mockResolvedValue(undefined)
        const pauseSpy = vi.fn()
        const AudioMock = vi.fn(function () { return { play: playSpy, pause: pauseSpy } })
        vi.stubGlobal('Audio', AudioMock)

        try {
            const wrapper = mountChatField()
            const toast = useToastStore()
            const toastSpy = vi.spyOn(toast, 'show')

            await wrapper.vm.showModal()
            await flushPromises()

            const msg1 = { id: 'ai-16', role: 'assistant', content: 'First', playState: 'idle' }
            const msg2 = { id: 'ai-17', role: 'assistant', content: 'Second', audio_url: '/media/two.mp3', playState: 'idle' }

            const chatHistory = wrapper.findComponent({ name: 'ChatHistory' })
            chatHistory.vm.$emit('playAudio', msg1)
            await flushPromises()

            // Switch to msg2 before msg1's TTS settles
            chatHistory.vm.$emit('playAudio', msg2)
            await flushPromises()
            expect(AudioMock).toHaveBeenCalledTimes(1)

            // First request rejects — must neither toast nor stop msg2
            rejectFirst(new Error('TTS failed'))
            await flushPromises()

            expect(toastSpy).not.toHaveBeenCalled()
            expect(playSpy).toHaveBeenCalledTimes(1)
            expect(pauseSpy).not.toHaveBeenCalled()
            expect(msg1.playState).toBe('idle')
        } finally {
            vi.unstubAllGlobals()
        }
    })

    it('does not stop newly started audio when previous audio.play() rejects with AbortError', async () => {
        let rejectFirstPlay
        const firstAudio = {
            play: vi.fn(() => new Promise((_, reject) => { rejectFirstPlay = reject })),
            pause: vi.fn(),
        }
        const secondAudio = {
            play: vi.fn().mockResolvedValue(undefined),
            pause: vi.fn(),
        }
        const AudioMock = vi.fn(function () {
            return AudioMock.mock.calls.length === 1 ? firstAudio : secondAudio
        })
        vi.stubGlobal('Audio', AudioMock)

        try {
            const wrapper = mountChatField()
            await wrapper.vm.showModal()
            await flushPromises()

            const msg1 = { id: 'ai-18', role: 'assistant', content: 'First', audio_url: '/media/one.mp3', playState: 'idle' }
            const msg2 = { id: 'ai-19', role: 'assistant', content: 'Second', audio_url: '/media/two.mp3', playState: 'idle' }

            const chatHistory = wrapper.findComponent({ name: 'ChatHistory' })
            chatHistory.vm.$emit('playAudio', msg1)
            await flushPromises()

            // Switch to msg2 while msg1.play() is still pending
            chatHistory.vm.$emit('playAudio', msg2)
            await flushPromises()
            expect(firstAudio.pause).toHaveBeenCalledTimes(1)
            secondAudio.onplaying()
            expect(msg2.playState).toBe('playing')

            // Browser rejects msg1's play() with AbortError — must not stop msg2
            rejectFirstPlay(Object.assign(new Error('The play() request was interrupted'), { name: 'AbortError' }))
            await flushPromises()

            expect(secondAudio.pause).not.toHaveBeenCalled()
            expect(msg2.playState).toBe('playing')
        } finally {
            vi.unstubAllGlobals()
        }
    })
})

describe('ChatField AudioContext cleanup', () => {
    it('closes AudioContext when modal is closed', async () => {
        const closeSpy = vi.fn()
        const mockCtx = {
            state: 'running',
            currentTime: 0,
            destination: {},
            resume: vi.fn(),
            close: closeSpy,
            createBuffer: vi.fn(() => ({ duration: 0.1, copyToChannel: vi.fn() })),
            createBufferSource: vi.fn(() => ({
                buffer: null,
                connect: vi.fn(),
                start: vi.fn(),
                stop: vi.fn(),
                disconnect: vi.fn(),
                onended: null,
            })),
        }
        const AudioContextMock = vi.fn(function () { return mockCtx })
        vi.stubGlobal('AudioContext', AudioContextMock)

        try {
            const wrapper = mountChatField()
            await wrapper.vm.showModal()
            await flushPromises()

            // Seed an assistant message and feed a valid 2-byte PCM chunk (base64 "AAA=")
            wrapper.findComponent({ name: 'InputField' }).vm.$emit('send', { text: 'Hi' })
            await flushPromises()
            capturedStreamHandlers.onAudioChunk('AAA=')
            await flushPromises()

            expect(AudioContextMock).toHaveBeenCalledTimes(1)

            await wrapper.find('button[aria-label="Close"]').trigger('click')
            await flushPromises()

            expect(closeSpy).toHaveBeenCalledTimes(1)
        } finally {
            vi.unstubAllGlobals()
        }
    })
})
