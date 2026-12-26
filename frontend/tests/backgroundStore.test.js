import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('@/js/http/api.js', () => ({ default: { get: vi.fn(), post: vi.fn(), delete: vi.fn() } }))

import api from '@/js/http/api.js'
import { useBackgroundStore } from '@/stores/background'
import { useUserStore } from '@/stores/user'

const saved = () => JSON.parse(localStorage.getItem('background'))

beforeEach(() => {
    localStorage.clear()
    vi.clearAllMocks()
    setActivePinia(createPinia())
})

describe('background store', () => {
    it('starts with the default picture when nothing is cached', () => {
        const store = useBackgroundStore()
        expect([store.preset, store.veil, store.image]).toEqual(['street', null, ''])
    })

    it('reads the cached choice, and replaces a preset that no longer exists', () => {
        localStorage.setItem('background', JSON.stringify({ preset: 'cats', veil: 40, image: '' }))
        expect(useBackgroundStore().preset).toBe('cats')

        setActivePinia(createPinia())
        localStorage.setItem('background', JSON.stringify({ preset: 'auto', veil: null, image: '' }))
        expect(useBackgroundStore().preset).toBe('street')
    })

    it('survives a broken cache', () => {
        localStorage.setItem('background', '{not json')
        expect(useBackgroundStore().preset).toBe('street')
    })

    it('keeps a guest\'s change in the browser only', async () => {
        const store = useBackgroundStore()
        await store.update({ preset: 'seaside', veil: 0 })
        expect(api.post).not.toHaveBeenCalled()
        expect(saved()).toEqual({ preset: 'seaside', veil: 0, image: '' })
    })

    it('saves a logged-in change to the account, and undoes it if saving fails', async () => {
        useUserStore().setAccessToken('token')
        const store = useBackgroundStore()
        api.post.mockResolvedValueOnce({ data: { result: true, data: { preset: 'cyber', veil: null, image: '' } } })
        await store.update({ preset: 'cyber' })
        expect(api.post).toHaveBeenCalledWith('/api/user/background/', { preset: 'cyber' })
        expect(store.preset).toBe('cyber')

        api.post.mockRejectedValueOnce(new Error('offline'))
        await expect(store.update({ preset: 'cats' })).rejects.toThrow('offline')
        expect(store.preset).toBe('cyber')
    })

    it("drops the account's own picture from this device on logout", () => {
        localStorage.setItem('background', JSON.stringify({ preset: 'custom', veil: 50, image: '/media/user/backgrounds/a.jpg' }))
        const store = useBackgroundStore()
        store.forgetAccountImage()
        expect(saved()).toEqual({ preset: 'street', veil: 50, image: '' })
    })
})
