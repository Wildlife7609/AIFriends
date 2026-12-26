import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useUserStore } from '@/stores/user.js'
import { useBackgroundStore } from '@/stores/background.js'
import { useGeminiKeyStore } from '@/stores/geminiKey.js'

describe('user.logout() centralized cleanup', () => {
    beforeEach(() => {
        localStorage.clear()
        setActivePinia(createPinia())
    })

    it('clears user session, account background image, and Gemini key state in one place', () => {
        localStorage.setItem(
            'background',
            JSON.stringify({ preset: 'custom', veil: 45, image: '/media/user/backgrounds/mine.jpg' })
        )

        const user = useUserStore()
        const background = useBackgroundStore()
        const geminiKey = useGeminiKeyStore()

        user.setAccessToken('jwt-token')
        user.setUserInfo({
            user_id: 9,
            username: 'alice',
            photo: '/media/alice.png',
            profile: 'hi',
            auth_methods: {
                password: true,
                google: { enabled: true, connected: true, email: 'alice@example.com' },
            },
        })
        geminiKey.setStatus({ has_key: true, key_hint: '1234', update_time: '2026-01-01' })
        geminiKey.reportProblem('gemini_key_invalid', 'Invalid key')
        geminiKey.reportProblem('gemini_paid_required', 'Paid required')

        user.logout()

        // User store cleared
        expect(user.id).toBe(0)
        expect(user.username).toBe('')
        expect(user.photo).toBe('')
        expect(user.profile).toBe('')
        expect(user.isLogin()).toBe(false)
        expect(user.authMethods.google.connected).toBe(false)

        // Account custom background dropped from store and localStorage
        expect(background.image).toBe('')
        expect(background.preset).toBe('street')
        expect(background.veil).toBe(45)
        expect(JSON.parse(localStorage.getItem('background'))).toEqual({
            preset: 'street',
            veil: 45,
            image: '',
        })

        // Gemini key store reset
        expect(geminiKey.hasKey).toBeNull()
        expect(geminiKey.keyHint).toBe('')
        expect(geminiKey.problem).toBe('')
        expect(geminiKey.problemCode).toBe('')
        expect(geminiKey.photoUnavailable).toBe(false)
        expect(geminiKey.searchUnavailable).toBe(false)
    })
})
