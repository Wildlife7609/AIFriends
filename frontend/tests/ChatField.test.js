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
                    props: ['history'],
                    template: '<div data-test="chat-history">{{ history.length }}</div>',
                    methods: { scrollToBottom: vi.fn() },
                },
                InputField: {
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
        api.get.mockResolvedValue({ data: { result: 'success', status: 'pending' } })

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
                result: 'success',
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
                result: 'success',
                status: 'ready',
                message: { id: 1000, output: '/media/photo2.png', create_time: '2026-12-21T00:00:00Z' },
            },
        })
        await flushPromises()
        expect(api.get).toHaveBeenCalledTimes(1)
    })
})
