import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'

const pushMock = vi.fn()
const routeState = { params: { character_id: '42' } }

vi.mock('vue-router', () => ({
    useRouter: () => ({ push: pushMock }),
    useRoute: () => routeState,
}))

vi.mock('@/js/http/api.js', () => ({
    default: {
        get: vi.fn(),
        post: vi.fn(),
    },
}))

import api from '@/js/http/api.js'
import { useUserStore } from '@/stores/user'
import BackgroundImage from '@/views/create/character/components/BackgroundImage.vue'
import CharacterForm from '@/views/create/character/components/CharacterForm.vue'
import CreateCharacter from '@/views/create/character/CreateCharacter.vue'
import UpdateCharacter from '@/views/create/character/UpdateCharacter.vue'

function makeFileStub(name, methodName, file) {
    return defineComponent({
        name,
        props: ['photo', 'image', 'initialPreviewUrl', 'modelValue'],
        emits: ['toast', 'useAsAvatar', 'useAsBackground', 'update:modelValue'],
        setup(_, { expose }) {
            expose({ [methodName]: () => file })
            return () => h('div', { 'data-stub': name })
        },
    })
}

const LoreStub = defineComponent({
    name: 'Lore',
    props: ['modelValue', 'status', 'error'],
    emits: ['update:modelValue', 'retry'],
    setup(_, { emit }) {
        return () => h('button', { 'data-test': 'lore-retry', onClick: () => emit('retry') }, 'Retry')
    },
})

const ModalStub = defineComponent({
    name: 'Modal',
    emits: ['crop', 'invalid'],
    setup(_, { expose }) {
        expose({ showModal: vi.fn() })
        return () => h('div', { 'data-stub': 'Modal' })
    },
})

beforeEach(() => {
    vi.clearAllMocks()
    setActivePinia(createPinia())
    routeState.params = { character_id: '42' }
})

afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
})

describe('BackgroundImage', () => {
    it('syncs preview from image prop and updates upload file on crop', async () => {
        const fakeBlob = new Blob(['png-bytes'], { type: 'image/png' })
        vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ blob: () => Promise.resolve(fakeBlob) }))

        const wrapper = mount(BackgroundImage, {
            props: { image: '/media/bg-initial.png' },
            global: { stubs: { Modal: ModalStub } },
        })

        expect(wrapper.find('img').attributes('src')).toBe('/media/bg-initial.png')

        await wrapper.setProps({ image: '/media/bg-updated.png' })
        expect(wrapper.find('img').attributes('src')).toBe('/media/bg-updated.png')

        wrapper.findComponent(ModalStub).vm.$emit('crop', 'data:image/png;base64,AAAA')
        await flushPromises()

        expect(wrapper.find('img').attributes('src')).toBe('data:image/png;base64,AAAA')
        const file = wrapper.vm.getUploadFile()
        expect(file).toBeInstanceOf(File)
        expect(file.name).toBe('background.png')
    })
})

describe('CharacterForm', () => {
    it('collects upload files on submit button and Lore retry', async () => {
        const photoFile = new File(['p'], 'avatar.png', { type: 'image/png' })
        const bgFile = new File(['b'], 'background.png', { type: 'image/png' })
        const previewFile = new File(['v'], 'preview.png', { type: 'image/png' })

        const wrapper = mount(CharacterForm, {
            props: {
                modelValue: { name: 'Alice', profile: 'Hi', lore_text: '', tts_preset: {} },
                title: 'Update AI Character',
                subtitle: 'Edit details',
                submitLabel: 'Save Changes',
            },
            global: {
                stubs: {
                    Photo: makeFileStub('Photo', 'getUploadFile', photoFile),
                    BackgroundImage: makeFileStub('BackgroundImage', 'getUploadFile', bgFile),
                    ImagePrompt: makeFileStub('ImagePrompt', 'getPreviewFile', previewFile),
                    Lore: LoreStub,
                    Name: true,
                    Gender: true,
                    Profile: true,
                    Prompt: true,
                    Greeting: true,
                    Tags: true,
                    VoiceId: true,
                    IsPublic: true,
                    TtsPreset: true,
                },
            },
        })

        const submitBtn = wrapper.findAll('button').find(b => b.text() === 'Save Changes')
        await submitBtn.trigger('click')
        await wrapper.find('[data-test="lore-retry"]').trigger('click')

        expect(wrapper.emitted('submit')).toHaveLength(2)
        expect(wrapper.emitted('submit')[0][0]).toEqual({ photoFile, bgFile, previewFile })
        expect(wrapper.emitted('submit')[1][0]).toEqual({ photoFile, bgFile, previewFile })
    })
})

describe('CreateCharacter', () => {
    it('omits empty strings in FormData and redirects to user space', async () => {
        const user = useUserStore()
        user.setUserInfo({ user_id: 7, username: 'u7', photo: '', profile: '' })

        const photoFile = new File(['p'], 'avatar.png', { type: 'image/png' })
        const bgFile = new File(['b'], 'bg.png', { type: 'image/png' })
        api.post.mockResolvedValueOnce({ data: { result: true } })

        const wrapper = mount(CreateCharacter, {
            global: {
                stubs: { CharacterForm: true },
            },
        })

        const form = wrapper.findComponent(CharacterForm)
        form.vm.$emit('update:modelValue', {
            name: 'Alice',
            profile: 'Friendly AI',
            is_public: true,
            gender: 'female',
            lore_text: '',
            image_prompt: '',
            tts_preset: {},
        })
        await flushPromises()

        form.vm.$emit('submit', { photoFile, bgFile, previewFile: null })
        await flushPromises()

        expect(api.post).toHaveBeenCalledTimes(1)
        const [url, formData] = api.post.mock.calls[0]
        expect(url).toBe('/api/create/character/create/')
        expect(formData.get('name')).toBe('Alice')
        expect(formData.get('photo')).toBe(photoFile)
        expect(formData.get('background_image')).toBe(bgFile)
        expect(formData.has('lore_text')).toBe(false)
        expect(formData.has('image_prompt')).toBe(false)
        expect(pushMock).toHaveBeenCalledWith('/space/7')
    })
    it('shows inline field errors on missing required fields and maps backend details without toast', async () => {
        const wrapper = mount(CreateCharacter, {
            global: {
                stubs: { CharacterForm: true },
            },
        })

        const form = wrapper.findComponent(CharacterForm)
        form.vm.$emit('submit', { photoFile: null, bgFile: null, previewFile: null })
        await flushPromises()

        expect(api.post).not.toHaveBeenCalled()
        expect(form.props('fieldErrors')).toEqual({
            name: 'Character Name is required.',
            profile: 'Profile Description is required.',
            photo: 'Avatar Photo is required.',
            background_image: 'Background Image is required.',
        })

        // Backend details map directly to fieldErrors
        const photoFile = new File(['p'], 'avatar.png', { type: 'image/png' })
        const bgFile = new File(['b'], 'bg.png', { type: 'image/png' })
        form.vm.$emit('update:modelValue', {
            name: 'Alice',
            profile: 'Friendly AI',
            is_public: true,
            gender: 'female',
            lore_text: 'x',
            image_prompt: '',
            tts_preset: {},
        })
        api.post.mockRejectedValueOnce(Object.assign(new Error('Lore too long'), {
            status: 400,
            isApiError: true,
            details: { lore_text: ['Lore is too long.'] },
        }))
        form.vm.$emit('submit', { photoFile, bgFile, previewFile: null })
        await flushPromises()

        expect(form.props('fieldErrors')).toEqual({ lore_text: 'Lore is too long.' })
        expect(form.props('formError')).toBe('')
    })
})

describe('UpdateCharacter', () => {
    it('preserves empty strings and strips read-only fields in FormData', async () => {
        api.get.mockResolvedValueOnce({
            data: {
                result: true,
                data: {
                    name: 'Alice',
                    profile: 'Bio',
                    photo: '/media/old-photo.png',
                    background_image: '/media/old-bg.png',
                    preview_image: '/media/old-preview.png',
                    lore_text: '',
                    image_prompt: '',
                    lore_status: 'success',
                    lore_error: '',
                    is_public: true,
                    tts_preset: { speed: 1.0 },
                },
            },
        })
        api.post.mockResolvedValueOnce({ data: { result: true } })

        const wrapper = mount(UpdateCharacter, {
            global: {
                stubs: { CharacterForm: true },
            },
        })
        await flushPromises()

        const form = wrapper.findComponent(CharacterForm)
        expect(form.exists()).toBe(true)
        expect(form.props('initialPhoto')).toBe('/media/old-photo.png')
        expect(form.props('initialBackground')).toBe('/media/old-bg.png')

        form.vm.$emit('submit', { photoFile: null, bgFile: null, previewFile: null })
        await flushPromises()

        expect(api.post).toHaveBeenCalledTimes(1)
        const [url, formData] = api.post.mock.calls[0]
        expect(url).toBe('/api/create/character/update/')
        expect(formData.get('character_id')).toBe('42')
        expect(formData.get('lore_text')).toBe('')
        expect(formData.get('image_prompt')).toBe('')
        expect(formData.has('photo')).toBe(false)
        expect(formData.has('background_image')).toBe(false)
        expect(formData.has('preview_image')).toBe(false)
        expect(formData.has('lore_status')).toBe(false)
        expect(formData.has('lore_error')).toBe(false)
        expect(pushMock).toHaveBeenCalledWith('/')
    })

    it('keeps skeleton visible on 404 fetch failure until 404 redirect', async () => {
        vi.useFakeTimers()
        api.get.mockRejectedValueOnce(Object.assign(new Error('Character not found'), { status: 404, isApiError: true }))

        const wrapper = mount(UpdateCharacter, {
            global: {
                stubs: { CharacterForm: true },
            },
        })
        await flushPromises()

        expect(wrapper.findComponent(CharacterForm).exists()).toBe(false)
        expect(wrapper.find('.skeleton').exists()).toBe(true)

        vi.advanceTimersByTime(1500)
        expect(pushMock).toHaveBeenCalledWith('/404')
    })

    it('shows retry error state on temporary 5xx/network fetch failure instead of redirecting to 404', async () => {
        api.get.mockRejectedValueOnce(Object.assign(new Error('Network error.'), { status: 500, isApiError: true }))

        const wrapper = mount(UpdateCharacter, {
            global: {
                stubs: { CharacterForm: true },
            },
        })
        await flushPromises()

        expect(wrapper.find('[role="alert"]').text()).toContain('Network error.')
        expect(pushMock).not.toHaveBeenCalled()

        api.get.mockResolvedValueOnce({
            data: {
                result: true,
                data: {
                    name: 'Alice',
                    profile: 'Bio',
                    photo: '/media/p.png',
                    background_image: '/media/b.png',
                },
            },
        })
        const retryBtn = wrapper.findAll('button').find(b => b.text().includes('Retry'))
        await retryBtn.trigger('click')
        await flushPromises()

        expect(wrapper.findComponent(CharacterForm).exists()).toBe(true)
    })
})
