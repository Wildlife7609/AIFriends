import { describe, expect, it, vi, beforeEach } from 'vitest'

vi.mock('@/js/http/api.js', () => ({
    default: {
        get: vi.fn(),
        post: vi.fn(),
    },
}))

import api from '@/js/http/api.js'
import {
    buildCreateFormData,
    buildUpdateFormData,
    createCharacter,
    getCharacter,
    getCharacterLoreStatus,
    listHomepageCharacters,
    listSpaceCharacters,
    previewCharacterImage,
    removeCharacter,
    updateCharacter,
    validateCharacterForm,
} from '@/modules/character.js'

beforeEach(() => {
    vi.clearAllMocks()
})

describe('validateCharacterForm', () => {
    it('requires name, profile, photo, and background_image on create', () => {
        expect(validateCharacterForm({ name: '   ', profile: '' }, {})).toEqual({
            name: 'Character Name is required.',
            profile: 'Profile Description is required.',
            photo: 'Avatar Photo is required.',
            background_image: 'Background Image is required.',
        })
    })

    it('enforces max length for name (50) and profile (500)', () => {
        const photoFile = new File(['p'], 'a.png', { type: 'image/png' })
        const bgFile = new File(['b'], 'b.png', { type: 'image/png' })
        const errors = validateCharacterForm(
            { name: 'a'.repeat(51), profile: 'b'.repeat(501) },
            { photoFile, bgFile },
        )
        expect(errors).toEqual({
            name: 'Name must be at most 50 characters.',
            profile: 'Profile must be at most 500 characters.',
        })
    })

    it('allows omitting new photo/background on update when initial photo exists', () => {
        expect(validateCharacterForm(
            { name: 'Alice', profile: 'Bio' },
            { photoFile: null, bgFile: null },
            { isUpdate: true, hasInitialPhoto: true },
        )).toEqual({})

        expect(validateCharacterForm(
            { name: 'Alice', profile: 'Bio' },
            { photoFile: null, bgFile: null },
            { isUpdate: true, hasInitialPhoto: false },
        )).toEqual({ photo: 'Avatar Photo is required.' })
    })
})

describe('FormData builders & API adapters', () => {
    it('omits empty strings on create and preserves empty strings while stripping read-only fields on update', () => {
        const photoFile = new File(['p'], 'a.png', { type: 'image/png' })
        const bgFile = new File(['b'], 'b.png', { type: 'image/png' })

        const createFd = buildCreateFormData(
            { name: 'Alice', profile: 'Bio', is_public: true, lore_text: '', tts_preset: { style: 'warm' } },
            { photoFile, bgFile, previewFile: null },
        )
        expect(createFd.get('name')).toBe('Alice')
        expect(createFd.get('style')).toBe('warm')
        expect(createFd.get('is_public')).toBe('true')
        expect(createFd.has('lore_text')).toBe(false)

        const updateFd = buildUpdateFormData(
            42,
            { name: 'Alice', profile: 'Bio', is_public: false, lore_text: '', lore_status: 'success', tts_preset: {} },
            { photoFile: null, bgFile: null, previewFile: null },
        )
        expect(updateFd.get('character_id')).toBe('42')
        expect(updateFd.get('lore_text')).toBe('')
        expect(updateFd.get('is_public')).toBe('false')
        expect(updateFd.has('lore_status')).toBe(false)
    })

    it('normalizes listSpaceCharacters response and throws ApiError on result=false', async () => {
        api.get.mockResolvedValueOnce({
            data: { result: true, user_profile: { user_id: 7 }, data: [{ id: 1 }] },
        })
        await expect(listSpaceCharacters(7, 10)).resolves.toEqual({
            userProfile: { user_id: 7 },
            characters: [{ id: 1 }],
        })

        api.get.mockResolvedValueOnce({ data: { result: false, msg: 'Denied' } })
        await expect(listSpaceCharacters(7, 0)).rejects.toMatchObject({
            message: 'Denied',
            isApiError: true,
        })
    })

    it('unwraps getCharacter, removeCharacter, and previewCharacterImage cleanly', async () => {
        api.get.mockResolvedValueOnce({ data: { result: true, data: { id: 9, name: 'Mika' } } })
        await expect(getCharacter(9)).resolves.toEqual({ id: 9, name: 'Mika' })

        api.post.mockResolvedValueOnce({ data: { result: true } })
        await expect(removeCharacter(9)).resolves.toEqual({ result: true })

        api.post.mockResolvedValueOnce({ data: { result: true, image_base64: 'data:image/jpeg;base64,AA==' } })
        await expect(previewCharacterImage('  portrait  ')).resolves.toBe('data:image/jpeg;base64,AA==')
        expect(api.post).toHaveBeenLastCalledWith('/api/create/character/preview_image/', {
            image_prompt: 'portrait',
        })

        api.post.mockResolvedValueOnce({ data: { result: true, image_base64: '' } })
        await expect(previewCharacterImage('portrait')).rejects.toMatchObject({
            message: 'Failed to generate preview image.',
            isApiError: true,
        })
    })

    it('covers createCharacter, updateCharacter, getCharacterLoreStatus, and listHomepageCharacters', async () => {
        const photoFile = new File(['p'], 'a.png', { type: 'image/png' })
        const bgFile = new File(['b'], 'b.png', { type: 'image/png' })

        api.post.mockResolvedValueOnce({ data: { result: true, data: { id: 10 } } })
        await expect(createCharacter({ name: 'Mika', profile: 'Bio', is_public: false, tts_preset: {} }, { photoFile, bgFile }))
            .resolves.toEqual({ id: 10 })
        expect(api.post.mock.calls[0][0]).toBe('/api/create/character/create/')

        api.post.mockResolvedValueOnce({ data: { result: true, data: { id: 10 } } })
        await expect(updateCharacter(10, { name: 'Mika', profile: 'Bio', is_public: true, tts_preset: {} }, {}))
            .resolves.toEqual({ id: 10 })
        expect(api.post.mock.calls[1][0]).toBe('/api/create/character/update/')

        api.get.mockResolvedValueOnce({ data: { result: true, data: { id: 10, lore_status: 'success', lore_error: '' } } })
        await expect(getCharacterLoreStatus(10)).resolves.toEqual({ id: 10, lore_status: 'success', lore_error: '' })
        expect(api.get).toHaveBeenCalledWith('/api/create/character/get_single/', {
            params: { character_id: 10, only_status: 'true' },
        })

        api.get.mockResolvedValueOnce({ data: { result: true, data: [{ id: 1 }] } })
        await expect(listHomepageCharacters(20, 'mika')).resolves.toEqual([{ id: 1 }])
        expect(api.get).toHaveBeenLastCalledWith('/api/homepage/index/', {
            params: { items_count: 20, search_query: 'mika' },
        })
    })
})
