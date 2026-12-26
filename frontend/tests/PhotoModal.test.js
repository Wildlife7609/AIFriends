import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount } from '@vue/test-utils'
import { nextTick } from 'vue'

const { croppieInstances } = vi.hoisted(() => ({
    croppieInstances: [],
}))

vi.mock('croppie', () => {
    class FakeCroppie {
        constructor(el, options) {
            this.el = el
            this.options = options
            this.bind = vi.fn()
            this.destroy = vi.fn()
            this.result = vi.fn().mockResolvedValue('data:image/png;base64,abc')
            croppieInstances.push(this)
        }
    }
    return { default: FakeCroppie }
})

vi.mock('croppie/croppie.css', () => ({}))

import Modal from '@/components/photo/Modal.vue'

describe('photo Modal lifecycle', () => {
    let originalImage
    let rafCallbacks
    let nextRafId
    let rafSpy
    let cancelRafSpy

    beforeEach(() => {
        croppieInstances.length = 0
        rafCallbacks = new Map()
        nextRafId = 1

        originalImage = globalThis.Image
        globalThis.Image = class FakeImage {
            set src(val) {
                this._src = val
                queueMicrotask(() => {
                    if (val === 'invalid-url') {
                        this.onerror?.()
                    } else {
                        this.onload?.()
                    }
                })
            }
        }

        rafSpy = vi.spyOn(window, 'requestAnimationFrame').mockImplementation((cb) => {
            const id = nextRafId++
            rafCallbacks.set(id, cb)
            return id
        })
        cancelRafSpy = vi.spyOn(window, 'cancelAnimationFrame').mockImplementation((id) => {
            rafCallbacks.delete(id)
        })
    })

    afterEach(() => {
        globalThis.Image = originalImage
        rafSpy.mockRestore()
        cancelRafSpy.mockRestore()
    })

    function flushAnimationFrames() {
        const entries = [...rafCallbacks.entries()]
        rafCallbacks.clear()
        for (const [, cb] of entries) cb(performance.now())
    }

    function wireDialogMethods(dialogEl) {
        dialogEl.open = false
        dialogEl.returnValue = ''
        dialogEl.showModal = vi.fn(() => {
            dialogEl.open = true
        })
        dialogEl.close = vi.fn(() => {
            if (!dialogEl.open) return
            dialogEl.open = false
            dialogEl.dispatchEvent(new Event('close'))
        })
    }

    it('initializes Croppie on the next animation frame without double-closing on Cancel', async () => {
        const wrapper = mount(Modal)
        const dialogEl = wrapper.find('dialog').element
        wireDialogMethods(dialogEl)

        await wrapper.vm.showModal('data:image/png;base64,valid')
        expect(dialogEl.showModal).toHaveBeenCalledTimes(1)
        expect(croppieInstances).toHaveLength(0)

        flushAnimationFrames()
        expect(croppieInstances).toHaveLength(1)
        expect(croppieInstances[0].bind).toHaveBeenCalledWith({ url: 'data:image/png;base64,valid' })

        // Clicking Cancel calls dialog.close() exactly once and destroys Croppie once
        dialogEl.returnValue = 'apply'
        await wrapper.find('button.btn-ghost').trigger('click')
        expect(dialogEl.close).toHaveBeenCalledTimes(1)
        expect(croppieInstances[0].destroy).toHaveBeenCalledTimes(1)
        expect(dialogEl.returnValue).toBe('')

        wrapper.unmount()
    })

    it('cancels pending Croppie initialization if closed before animation frame fires', async () => {
        const wrapper = mount(Modal)
        const dialogEl = wrapper.find('dialog').element
        wireDialogMethods(dialogEl)

        await wrapper.vm.showModal('data:image/png;base64,valid')
        expect(rafCallbacks.size).toBe(1)

        wrapper.vm.closeModal()
        expect(cancelRafSpy).toHaveBeenCalledTimes(1)
        flushAnimationFrames()

        expect(croppieInstances).toHaveLength(0)
        wrapper.unmount()
    })

    it('destroys Croppie when closed natively via Esc / backdrop close event', async () => {
        const wrapper = mount(Modal)
        const dialogEl = wrapper.find('dialog').element
        wireDialogMethods(dialogEl)

        await wrapper.vm.showModal('data:image/png;base64,valid')
        flushAnimationFrames()
        expect(croppieInstances).toHaveLength(1)

        // Native dialog close (e.g. Esc or backdrop form method="dialog")
        dialogEl.open = false
        dialogEl.dispatchEvent(new Event('close'))
        await nextTick()

        expect(croppieInstances[0].destroy).toHaveBeenCalledTimes(1)
        expect(dialogEl.close).not.toHaveBeenCalled()
        wrapper.unmount()
    })

    it('destroys active Croppie on unmount', async () => {
        const wrapper = mount(Modal)
        const dialogEl = wrapper.find('dialog').element
        wireDialogMethods(dialogEl)

        await wrapper.vm.showModal('data:image/png;base64,valid')
        flushAnimationFrames()
        expect(croppieInstances).toHaveLength(1)

        wrapper.unmount()
        expect(croppieInstances[0].destroy).toHaveBeenCalledTimes(1)
    })

    it('cancels pending animation frame on unmount without instantiating Croppie', async () => {
        const wrapper = mount(Modal)
        const dialogEl = wrapper.find('dialog').element
        wireDialogMethods(dialogEl)

        await wrapper.vm.showModal('data:image/png;base64,valid')
        expect(rafCallbacks.size).toBe(1)

        wrapper.unmount()
        expect(cancelRafSpy).toHaveBeenCalledTimes(1)
        flushAnimationFrames()
        expect(croppieInstances).toHaveLength(0)
    })

    it('does not emit crop if closed while croppie.result() is pending', async () => {
        let resolveResult
        const wrapper = mount(Modal)
        const dialogEl = wrapper.find('dialog').element
        wireDialogMethods(dialogEl)

        await wrapper.vm.showModal('data:image/png;base64,valid')
        flushAnimationFrames()
        croppieInstances[0].result.mockImplementationOnce(
            () => new Promise(resolve => { resolveResult = resolve })
        )

        const clickPromise = wrapper.find('button.btn-primary').trigger('click')
        wrapper.vm.closeModal()
        resolveResult('data:image/png;base64,late')
        await clickPromise
        await nextTick()

        expect(wrapper.emitted('crop')).toBeUndefined()
        wrapper.unmount()
    })

    it('emits invalid and does not open dialog for unreadable images', async () => {
        const wrapper = mount(Modal)
        const dialogEl = wrapper.find('dialog').element
        wireDialogMethods(dialogEl)

        await wrapper.vm.showModal('invalid-url')
        expect(wrapper.emitted('invalid')).toHaveLength(1)
        expect(dialogEl.showModal).not.toHaveBeenCalled()
        wrapper.unmount()
    })
})
