import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/js/http/api.js', () => ({ default: { get: vi.fn(), post: vi.fn(), delete: vi.fn() } }))

import api from '@/js/http/api.js'
import BackgroundModal from '@/components/navbar/BackgroundModal.vue'
import { useUserStore } from '@/stores/user'

// 1x1 JPEG-ish payload: only the type matters to the component
const PREVIEW = 'data:image/jpeg;base64,/9j/4AAQSkZJRgABAQ=='

function loginAs(id) {
    const user = useUserStore()
    user.setAccessToken(`token-${id}`)
    user.setUserInfo({ user_id: id, username: `u${id}`, photo: '', profile: '' })
}

function mountPicker() {
    return mount(BackgroundModal, {
        props: { open: true },
        global: { stubs: { Teleport: true, RouterLink: true } },
    })
}

const button = (wrapper, text) => wrapper.findAll('button').find(b => b.text() === text)
const generator = wrapper => ({
    words: wrapper.find('input[placeholder]').element.value,
    error: wrapper.find('p.text-error').exists() ? wrapper.find('p.text-error').text() : null,
    preview: wrapper.find('img[alt="Generated background"]').exists(),
    style: wrapper.findAll('button.btn-xs.btn-primary').map(b => b.text())[0],
})

beforeEach(() => {
    localStorage.clear()
    vi.clearAllMocks()
    setActivePinia(createPinia())
})

describe('BackgroundModal generator', () => {
    it("starts clean for the next account: no error, words, preview or style from the last one", async () => {
        loginAs(1)
        const wrapper = mountPicker()
        await button(wrapper, 'Watercolor').trigger('click')
        await wrapper.find('input[placeholder]').setValue('a secret garden only account 1 should see')
        api.post.mockRejectedValueOnce({ response: { data: { msg: 'AI features need your own Gemini API key.' } } })
        await button(wrapper, 'Generate').trigger('click')
        await flushPromises()
        expect(generator(wrapper)).toEqual({
            words: 'a secret garden only account 1 should see',
            error: 'AI features need your own Gemini API key.',
            preview: false,
            style: 'Watercolor',
        })

        useUserStore().logout()
        loginAs(2)
        await flushPromises()
        expect(generator(wrapper)).toEqual({ words: '', error: null, preview: false, style: 'Any style' })
    })

    it('keeps the words after Generate, and clears them once the picture is used', async () => {
        loginAs(1)
        const wrapper = mountPicker()
        await button(wrapper, 'Oil painting').trigger('click')
        await wrapper.find('input[placeholder]').setValue('a sunny street in Lisbon')
        api.post.mockResolvedValueOnce({ data: { result: true, image_base64: PREVIEW } })
        await button(wrapper, 'Generate').trigger('click')
        await flushPromises()
        expect(generator(wrapper)).toMatchObject({ words: 'a sunny street in Lisbon', preview: true })

        api.post.mockResolvedValueOnce({ data: { data: { preset: 'custom', veil: null, image: '/media/user/backgrounds/1_x.jpg' } } })
        await button(wrapper, 'Use as background').trigger('click')
        await flushPromises()
        const [, form] = api.post.mock.calls[1]
        expect(form.get('image').name).toBe('generated.jpeg')
        expect(generator(wrapper)).toEqual({ words: '', error: null, preview: false, style: 'Oil painting' })
    })

    it('needs a description for "Any style"', async () => {
        loginAs(1)
        const wrapper = mountPicker()
        expect(button(wrapper, 'Generate').attributes('disabled')).toBeDefined()
        await wrapper.find('input[placeholder]').setValue('a lighthouse')
        expect(button(wrapper, 'Generate').attributes('disabled')).toBeUndefined()
    })
})
