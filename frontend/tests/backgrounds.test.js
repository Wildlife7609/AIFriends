import { afterEach, describe, expect, it, vi } from 'vitest'
import { PRESETS, resolveBackground } from '@/js/backgrounds.js'

const street = PRESETS.find(p => p.id === 'street')
const cats = PRESETS.find(p => p.id === 'cats')

function screenOf(width, dpr) {
    vi.spyOn(window.screen, 'width', 'get').mockReturnValue(width)
    vi.stubGlobal('devicePixelRatio', dpr)
}

afterEach(() => {
    vi.restoreAllMocks()
    vi.unstubAllGlobals()
})

describe('resolveBackground', () => {
    it('shows the picked preset with its own veil for light and dark themes', () => {
        screenOf(1920, 1)
        expect(resolveBackground({ preset: 'cats', veil: null, image: '' }, 'light'))
            .toEqual({ src: cats.image, veil: cats.veil[0] })
        expect(resolveBackground({ preset: 'cats', veil: null, image: '' }, 'dracula'))
            .toEqual({ src: cats.image, veil: cats.veil[1] })
    })

    it('keeps a veil of 0 instead of falling back to the default (0 is falsy)', () => {
        screenOf(1920, 1)
        expect(resolveBackground({ preset: 'street', veil: 0, image: '' }, 'light').veil).toBe(0)
    })

    it('falls back to the default picture for a preset that no longer exists', () => {
        screenOf(1920, 1)
        expect(resolveBackground({ preset: 'auto', veil: null, image: '' }, 'light').src).toBe(street.image)
    })

    it('shows nothing for "none", or for "custom" without an image', () => {
        expect(resolveBackground({ preset: 'none', veil: null, image: '' }, 'light')).toBeNull()
        expect(resolveBackground({ preset: 'custom', veil: null, image: '' }, 'light')).toBeNull()
    })

    it("shows the user's own image for 'custom'", () => {
        expect(resolveBackground({ preset: 'custom', veil: 40, image: '/media/x.jpg' }, 'light'))
            .toEqual({ src: '/media/x.jpg', veil: 40 })
    })

    it('gives screens wider than 1920 device pixels the full-size picture', () => {
        screenOf(3840, 1)   // 4K monitor at native scaling
        expect(resolveBackground({ preset: 'street', veil: null, image: '' }, 'light').src).toBe(street.imageHd)
        screenOf(1440, 2)   // Retina laptop
        expect(resolveBackground({ preset: 'street', veil: null, image: '' }, 'light').src).toBe(street.imageHd)
        screenOf(390, 3)    // phone: 1170 device pixels
        expect(resolveBackground({ preset: 'street', veil: null, image: '' }, 'light').src).toBe(street.image)
    })
})
