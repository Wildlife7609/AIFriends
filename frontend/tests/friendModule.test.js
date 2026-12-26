import { beforeEach, describe, expect, it, vi } from 'vitest'

vi.mock('@/js/http/api.js', () => ({
    default: {
        get: vi.fn(),
        post: vi.fn(),
    },
}))

import api from '@/js/http/api.js'
import {
    auditionVoice,
    checkMessageImage,
    getChatHistory,
    getOrCreateFriend,
    listFriends,
    removeFriend,
    synthesizeMessageAudio,
    transcribeAudio,
} from '@/modules/friend.js'

describe('friend domain module', () => {
    beforeEach(() => {
        vi.clearAllMocks()
    })

    it('lists, creates, and removes friends', async () => {
        api.get.mockResolvedValueOnce({ data: { result: true, data: [{ friend_id: 1 }] } })
        await expect(listFriends(20)).resolves.toEqual([{ friend_id: 1 }])
        expect(api.get).toHaveBeenCalledWith('/api/friend/get_list/', { params: { items_count: 20 } })

        api.post.mockResolvedValueOnce({ data: { result: true, data: { friend_id: 2 } } })
        await expect(getOrCreateFriend(9)).resolves.toEqual({ friend_id: 2 })
        expect(api.post).toHaveBeenCalledWith('/api/friend/get_or_create/', { character_id: 9 })

        api.post.mockResolvedValueOnce({ data: { result: true, msg: 'Friend removed successfully.' } })
        await expect(removeFriend(2)).resolves.toMatchObject({ result: true })
        expect(api.post).toHaveBeenCalledWith('/api/friend/remove/', { friend_id: 2 })
    })

    it('fetches chat history and strips ai- prefix for message TTS', async () => {
        api.get.mockResolvedValueOnce({ data: { result: true, messages: [{ id: 10 }] } })
        await expect(getChatHistory(5, 11)).resolves.toEqual([{ id: 10 }])
        expect(api.get).toHaveBeenCalledWith('/api/friend/message/get_history/', {
            params: { friend_id: 5, last_message_id: 11 },
        })

        api.post.mockResolvedValueOnce({ data: { result: true, audio_url: '/media/a.mp3' } })
        await expect(synthesizeMessageAudio('ai-42')).resolves.toBe('/media/a.mp3')
        expect(api.post).toHaveBeenCalledWith('/api/friend/message/tts/', { message_id: '42' })
    })

    it('transcribes audio and builds data URL for voice audition', async () => {
        const blob = new Blob(['audio'], { type: 'audio/webm' })
        api.post.mockResolvedValueOnce({ data: { result: true, text: '  hello  ' } })
        await expect(transcribeAudio(7, blob)).resolves.toBe('hello')
        expect(api.post).toHaveBeenCalledWith('/api/friend/message/asr/?friend_id=7', blob, {
            headers: { 'Content-Type': 'audio/webm' },
        })

        api.post.mockResolvedValueOnce({ data: { result: true, audio: 'BASE64', format: 'wav' } })
        const controller = new AbortController()
        await expect(
            auditionVoice({ text: 'hi', voiceId: 'Kore', gender: 'female' }, { signal: controller.signal })
        ).resolves.toBe('data:audio/wav;base64,BASE64')
        expect(api.post).toHaveBeenLastCalledWith(
            '/api/friend/message/tts/',
            { text: 'hi', voice_id: 'Kore', gender: 'female', style: '', pace: '', accent: '' },
            { signal: controller.signal },
        )

        api.post.mockResolvedValueOnce({ data: { result: false, msg: 'TTS failed' } })
        await expect(synthesizeMessageAudio('ai-99')).rejects.toThrow('TTS failed')
    })

    it('handles checkMessageImage, default mp3 MIME, missing audition audio, and malformed responses', async () => {
        api.get.mockResolvedValueOnce({ data: { result: true, status: 'pending' } })
        await expect(checkMessageImage(77)).resolves.toEqual({ result: true, status: 'pending' })
        expect(api.get).toHaveBeenCalledWith('/api/friend/message/check_image/', {
            params: { parent_message_id: 77 },
        })

        api.post.mockResolvedValueOnce({ data: { result: true, audio: 'MP3DATA' } })
        await expect(auditionVoice({ text: 'hi', voiceId: 'Kore', gender: 'female' }))
            .resolves.toBe('data:audio/mpeg;base64,MP3DATA')

        api.post.mockResolvedValueOnce({ data: { result: true } })
        await expect(auditionVoice({ text: 'hi', voiceId: 'Kore', gender: 'female' })).resolves.toBeNull()

        api.get.mockResolvedValueOnce({ data: '<html>error</html>' })
        await expect(listFriends()).rejects.toMatchObject({
            message: 'Failed to load friends.',
            isApiError: true,
        })
    })
})
