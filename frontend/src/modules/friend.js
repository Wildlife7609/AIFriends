/**
 * Friend & Message domain module: HTTP API calls with normalized responses.
 */
import api from '@/js/http/api.js'

function assertOk(data, fallbackMsg) {
    if (!data || data.result === false) {
        const err = new Error(data?.msg || fallbackMsg)
        err.isApiError = true
        throw err
    }
    return data
}

export async function listFriends(itemsCount = 0) {
    const { data } = await api.get('/api/friend/get_list/', {
        params: { items_count: itemsCount },
    })
    return assertOk(data, 'Failed to load friends.').data || []
}

export async function getOrCreateFriend(characterId) {
    const { data } = await api.post('/api/friend/get_or_create/', {
        character_id: characterId,
    })
    return assertOk(data, 'Failed to start chat.').data
}

export async function removeFriend(friendId) {
    const { data } = await api.post('/api/friend/remove/', {
        friend_id: friendId,
    })
    return assertOk(data, "Couldn't delete the chat. Please try again.")
}

export async function getChatHistory(friendId, lastMessageId = 0) {
    const { data } = await api.get('/api/friend/message/get_history/', {
        params: {
            friend_id: friendId,
            last_message_id: lastMessageId,
        },
    })
    return assertOk(data, 'Failed to load chat history.').messages || []
}

export async function checkMessageImage(parentMessageId) {
    const { data } = await api.get('/api/friend/message/check_image/', {
        params: { parent_message_id: parentMessageId },
    })
    return data
}

export async function transcribeAudio(friendId, blob) {
    const { data } = await api.post(`/api/friend/message/asr/?friend_id=${friendId}`, blob, {
        headers: {
            'Content-Type': blob.type,
        },
    })
    return (data?.text || '').trim()
}

export async function synthesizeMessageAudio(messageId) {
    const cleanId = String(messageId).replace('ai-', '')
    const { data } = await api.post('/api/friend/message/tts/', {
        message_id: cleanId,
    })
    return assertOk(data, 'Failed to synthesize audio').audio_url
}

export async function auditionVoice({ text, voiceId, gender, style = '', pace = '', accent = '' }, options = {}) {
    const { data } = await api.post(
        '/api/friend/message/tts/',
        {
            text,
            voice_id: voiceId,
            gender,
            style,
            pace,
            accent,
        },
        options,
    )
    if (!data?.audio) return null
    const format = data.format || 'mp3'
    const mime = format === 'wav' ? 'audio/wav' : 'audio/mpeg'
    return `data:${mime};base64,${data.audio}`
}
