/**
 * Character domain module: client-side form validation, request serialization,
 * and HTTP API calls with normalized responses.
 */
import api from '@/js/http/api.js'

export const CHARACTER_ERROR_FIELDS = ['name', 'profile', 'photo', 'background_image', 'lore_text']

// -- Validation ---------------------------------------------------------------

export function validateCharacterForm(character, { photoFile = null, bgFile = null } = {}, options = {}) {
    const { isUpdate = false, hasInitialPhoto = false } = options
    const errors = {}

    const name = character?.name?.trim() || ''
    const profile = character?.profile?.trim() || ''

    if (!name) {
        errors.name = 'Character Name is required.'
    } else if (name.length > 50) {
        errors.name = 'Name must be at most 50 characters.'
    }

    if (!profile) {
        errors.profile = 'Profile Description is required.'
    } else if (profile.length > 500) {
        errors.profile = 'Profile must be at most 500 characters.'
    }

    if (!photoFile && !(isUpdate && hasInitialPhoto)) {
        errors.photo = 'Avatar Photo is required.'
    }

    if (!isUpdate && !bgFile) {
        errors.background_image = 'Background Image is required.'
    }

    return errors
}

// -- Request builders ---------------------------------------------------------

export function buildCreateFormData(character, { photoFile, bgFile, previewFile } = {}) {
    const { tts_preset, is_public, ...fields } = character
    const formData = new FormData()
    const payload = {
        photo: photoFile,
        background_image: bgFile,
        preview_image: previewFile,
        ...fields,
        ...tts_preset,
        is_public: is_public ? 'true' : 'false',
    }

    for (const [key, val] of Object.entries(payload)) {
        if (val !== undefined && val !== null && val !== '') {
            formData.append(key, val)
        }
    }
    return formData
}

export function buildUpdateFormData(characterId, character, { photoFile, bgFile, previewFile } = {}) {
    const {
        tts_preset,
        is_public,
        preview_image,
        photo,
        background_image,
        lore_status,
        lore_error,
        ...fields
    } = character
    const formData = new FormData()
    const payload = {
        character_id: characterId,
        photo: photoFile,
        background_image: bgFile,
        preview_image: previewFile,
        ...fields,
        ...tts_preset,
        is_public: is_public ? 'true' : 'false',
    }

    // 空字符串也要发送：作者清空了某一栏（如生图描述、背景资料），后端才知道要清空，否则会保留旧内容
    for (const [key, val] of Object.entries(payload)) {
        if (val !== undefined && val !== null) {
            formData.append(key, val)
        }
    }
    return formData
}

// -- API & Responses ----------------------------------------------------------

function assertOk(data, fallbackMsg) {
    if (data?.result !== true) {
        const err = new Error(data?.msg || fallbackMsg)
        err.isApiError = true
        throw err
    }
    return data
}

export async function createCharacter(character, files) {
    const formData = buildCreateFormData(character, files)
    const { data } = await api.post('/api/create/character/create/', formData)
    return assertOk(data, 'Creation failed.').data
}

export async function updateCharacter(characterId, character, files) {
    const formData = buildUpdateFormData(characterId, character, files)
    const { data } = await api.post('/api/create/character/update/', formData)
    return assertOk(data, 'Update failed.').data
}

export async function getCharacter(characterId) {
    const { data } = await api.get('/api/create/character/get_single/', {
        params: { character_id: characterId },
    })
    return assertOk(data, 'Failed to fetch character.').data
}

export async function getCharacterLoreStatus(characterId) {
    const { data } = await api.get('/api/create/character/get_single/', {
        params: { character_id: characterId, only_status: 'true' },
    })
    return assertOk(data, 'Failed to fetch lore status.').data
}

export async function listSpaceCharacters(userId, itemsCount = 0) {
    const { data } = await api.get('/api/create/character/get_list/', {
        params: { items_count: itemsCount, user_id: userId },
    })
    const ok = assertOk(data, 'Failed to load characters.')
    return {
        userProfile: ok.user_profile,
        characters: ok.data || [],
    }
}

export async function listHomepageCharacters(itemsCount = 0, searchQuery = '') {
    const { data } = await api.get('/api/homepage/index/', {
        params: {
            items_count: itemsCount,
            search_query: searchQuery || '',
        },
    })
    return assertOk(data, 'Failed to load characters.').data || []
}

export async function removeCharacter(characterId) {
    const { data } = await api.post('/api/create/character/remove/', {
        character_id: characterId,
    })
    return assertOk(data, "Couldn't delete the character. Please try again.")
}

export async function previewCharacterImage(imagePrompt) {
    const { data } = await api.post('/api/create/character/preview_image/', {
        image_prompt: (imagePrompt || '').trim(),
    })
    if (data?.result === true && data.image_base64) {
        return data.image_base64
    }
    const err = new Error(data?.msg || 'Failed to generate preview image.')
    err.isApiError = true
    throw err
}
