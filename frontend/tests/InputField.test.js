import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { nextTick } from 'vue'

const { mockTranscribeAudio } = vi.hoisted(() => ({
    mockTranscribeAudio: vi.fn(),
}))

vi.mock('@/modules/friend.js', () => ({
    transcribeAudio: mockTranscribeAudio,
}))

import InputField from '@/components/character/chat_field/input_field/InputField.vue'
import { useToastStore } from '@/stores/toast.js'

function createDeferred() {
    let resolve, reject
    const promise = new Promise((res, rej) => {
        resolve = res
        reject = rej
    })
    return { promise, resolve, reject }
}

function createFakeStream() {
    const track = { stop: vi.fn() }
    return {
        track,
        stream: {
            getTracks: () => [track],
        },
    }
}

describe('InputField voice focus guard and getUserMedia race conditions', () => {
    let getUserMediaMock
    let recorderInstances
    let originalMediaDevices
    let originalMediaRecorder
    let deferRecorderStop
    let mountedWrappers

    beforeEach(() => {
        setActivePinia(createPinia())
        vi.clearAllMocks()
        recorderInstances = []
        deferRecorderStop = false
        mountedWrappers = []

        getUserMediaMock = vi.fn()
        originalMediaDevices = navigator.mediaDevices
        Object.defineProperty(navigator, 'mediaDevices', {
            configurable: true,
            value: { getUserMedia: getUserMediaMock },
        })

        originalMediaRecorder = globalThis.MediaRecorder
        class FakeMediaRecorder {
            static isTypeSupported() {
                return true
            }
            constructor(stream, options) {
                this.stream = stream
                this.options = options
                this.state = 'inactive'
                this.ondataavailable = null
                this.onstop = null
                this.start = vi.fn(() => {
                    this.state = 'recording'
                })
                this.finishStop = () => {
                    this.ondataavailable?.({ data: new Blob(['x'.repeat(3000)], { type: 'audio/webm' }) })
                    this.onstop?.()
                }
                this.stop = vi.fn(() => {
                    this.state = 'inactive'
                    if (!deferRecorderStop) {
                        this.finishStop()
                    }
                })
                recorderInstances.push(this)
            }
        }
        globalThis.MediaRecorder = FakeMediaRecorder
    })

    afterEach(() => {
        for (const wrapper of mountedWrappers) {
            wrapper.unmount()
        }
        mountedWrappers = []
        Object.defineProperty(navigator, 'mediaDevices', {
            configurable: true,
            value: originalMediaDevices,
        })
        globalThis.MediaRecorder = originalMediaRecorder
    })

    async function mountInVoiceMode() {
        const wrapper = mount(InputField, {
            props: { friendId: 42 },
            attachTo: document.body,
        })
        mountedWrappers.push(wrapper)
        await wrapper.find('button[aria-label="Voice input"]').trigger('click')
        await nextTick()
        return wrapper
    }

    it('ignores global Spacebar when focus is on another button or an editable field', async () => {
        const wrapper = await mountInVoiceMode()
        const photoBtn = wrapper.find('button[aria-label="Ask for a photo"]').element

        const btnEvent = new KeyboardEvent('keydown', { code: 'Space', bubbles: true, cancelable: true })
        photoBtn.dispatchEvent(btnEvent)
        expect(btnEvent.defaultPrevented).toBe(false)
        expect(getUserMediaMock).not.toHaveBeenCalled()

        const externalInput = document.createElement('input')
        document.body.appendChild(externalInput)
        const inputEvent = new KeyboardEvent('keydown', { code: 'Space', bubbles: true, cancelable: true })
        externalInput.dispatchEvent(inputEvent)
        expect(inputEvent.defaultPrevented).toBe(false)
        expect(getUserMediaMock).not.toHaveBeenCalled()

        // Modifier + Space is also ignored
        const ctrlSpace = new KeyboardEvent('keydown', { code: 'Space', ctrlKey: true, bubbles: true, cancelable: true })
        document.body.dispatchEvent(ctrlSpace)
        expect(ctrlSpace.defaultPrevented).toBe(false)
        expect(getUserMediaMock).not.toHaveBeenCalled()

        externalInput.remove()
        wrapper.unmount()
    })

    it('starts and stops recording when holding Space on the push-to-talk button or page body', async () => {
        const { stream } = createFakeStream()
        getUserMediaMock.mockResolvedValueOnce(stream)
        mockTranscribeAudio.mockResolvedValueOnce('hello there')

        const wrapper = await mountInVoiceMode()
        const voiceBtn = wrapper.find('button[type="button"].flex-1').element

        const downEvent = new KeyboardEvent('keydown', { code: 'Space', bubbles: true, cancelable: true })
        voiceBtn.dispatchEvent(downEvent)
        expect(downEvent.defaultPrevented).toBe(true)
        await vi.waitFor(() => expect(recorderInstances).toHaveLength(1))
        expect(recorderInstances[0].start).toHaveBeenCalledTimes(1)

        const upEvent = new KeyboardEvent('keyup', { code: 'Space', bubbles: true, cancelable: true })
        voiceBtn.dispatchEvent(upEvent)
        expect(upEvent.defaultPrevented).toBe(true)
        expect(recorderInstances[0].stop).toHaveBeenCalledTimes(1)

        await vi.waitFor(() => expect(mockTranscribeAudio).toHaveBeenCalledTimes(1))
        wrapper.unmount()
    })

    it('stops stream tracks and does not start recording if released before getUserMedia resolves', async () => {
        const deferred = createDeferred()
        const { stream, track } = createFakeStream()
        getUserMediaMock.mockReturnValueOnce(deferred.promise)

        const wrapper = await mountInVoiceMode()

        // Press Space -> starts pending getUserMedia
        document.body.dispatchEvent(new KeyboardEvent('keydown', { code: 'Space', bubbles: true, cancelable: true }))
        expect(getUserMediaMock).toHaveBeenCalledTimes(1)

        // Duplicate press while still pending must not call getUserMedia a second time
        document.body.dispatchEvent(new KeyboardEvent('keydown', { code: 'Space', bubbles: true, cancelable: true }))
        expect(getUserMediaMock).toHaveBeenCalledTimes(1)

        // Release Space BEFORE getUserMedia resolves
        document.body.dispatchEvent(new KeyboardEvent('keyup', { code: 'Space', bubbles: true, cancelable: true }))

        // Now getUserMedia resolves late
        deferred.resolve(stream)
        await Promise.resolve()
        await nextTick()

        expect(track.stop).toHaveBeenCalledTimes(1)
        expect(recorderInstances).toHaveLength(0)
        expect(wrapper.text()).toContain('Hold to talk')

        wrapper.unmount()
    })

    it('cleans up pending getUserMedia on unmount without starting recording or showing a toast', async () => {
        const deferred = createDeferred()
        getUserMediaMock.mockReturnValueOnce(deferred.promise)

        const wrapper = await mountInVoiceMode()
        const toast = useToastStore()

        document.body.dispatchEvent(new KeyboardEvent('keydown', { code: 'Space', bubbles: true, cancelable: true }))
        wrapper.unmount()

        deferred.reject(new Error('Permission denied'))
        await Promise.resolve()
        await nextTick()

        expect(toast.visible).toBe(false)
    })

    it('discards active recording when close() is called instead of sending to ASR', async () => {
        const { stream, track } = createFakeStream()
        getUserMediaMock.mockResolvedValueOnce(stream)

        const wrapper = await mountInVoiceMode()
        document.body.dispatchEvent(new KeyboardEvent('keydown', { code: 'Space', bubbles: true, cancelable: true }))
        await vi.waitFor(() => expect(recorderInstances).toHaveLength(1))

        wrapper.vm.close()
        await nextTick()

        expect(recorderInstances[0].stop).toHaveBeenCalledTimes(1)
        expect(track.stop).toHaveBeenCalledTimes(1)
        expect(mockTranscribeAudio).not.toHaveBeenCalled()
    })

    it('keeps discarded recording discarded even if a new recording starts before async onstop fires', async () => {
        deferRecorderStop = true
        const first = createFakeStream()
        const second = createFakeStream()
        getUserMediaMock.mockResolvedValueOnce(first.stream).mockResolvedValueOnce(second.stream)

        const wrapper = await mountInVoiceMode()
        document.body.dispatchEvent(new KeyboardEvent('keydown', { code: 'Space', bubbles: true, cancelable: true }))
        await vi.waitFor(() => expect(recorderInstances).toHaveLength(1))

        // Switch voice -> text (discards recording 1; onstop has NOT fired yet) -> back to voice -> start recording 2
        await wrapper.find('button[aria-label="Voice input"]').trigger('click')
        await nextTick()
        await wrapper.find('button[aria-label="Voice input"]').trigger('click')
        await nextTick()

        document.body.dispatchEvent(new KeyboardEvent('keydown', { code: 'Space', bubbles: true, cancelable: true }))
        await vi.waitFor(() => expect(recorderInstances).toHaveLength(2))

        // Now recording 1's async onstop finally fires: must still be discarded
        recorderInstances[0].finishStop()
        await Promise.resolve()

        expect(first.track.stop).toHaveBeenCalledTimes(1)
        expect(mockTranscribeAudio).not.toHaveBeenCalled()
    })

    it('stops acquired microphone tracks if MediaRecorder fails to start', async () => {
        const { stream, track } = createFakeStream()
        getUserMediaMock.mockResolvedValueOnce(stream)
        globalThis.MediaRecorder = class FailingMediaRecorder {
            static isTypeSupported() {
                return true
            }
            constructor() {
                throw new Error('NotSupportedError')
            }
        }

        await mountInVoiceMode()
        document.body.dispatchEvent(new KeyboardEvent('keydown', { code: 'Space', bubbles: true, cancelable: true }))
        await vi.waitFor(() => expect(track.stop).toHaveBeenCalledTimes(1))
    })
})
