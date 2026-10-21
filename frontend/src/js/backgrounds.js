// Page backgrounds: the preset pictures, how thick the veil over them is, and the styles for generating one.
// Keep the preset ids in sync with PRESETS in backend/web/utils/backgrounds.py.
import street from '@/assets/backgrounds/street.webp'
import streetHd from '@/assets/backgrounds/street-hd.webp'
import streetThumb from '@/assets/backgrounds/street-thumb.webp'
import cats from '@/assets/backgrounds/cats.webp'
import catsHd from '@/assets/backgrounds/cats-hd.webp'
import catsThumb from '@/assets/backgrounds/cats-thumb.webp'
import seaside from '@/assets/backgrounds/seaside.webp'
import seasideHd from '@/assets/backgrounds/seaside-hd.webp'
import seasideThumb from '@/assets/backgrounds/seaside-thumb.webp'
import cyber from '@/assets/backgrounds/cyber.webp'
import cyberHd from '@/assets/backgrounds/cyber-hd.webp'
import cyberThumb from '@/assets/backgrounds/cyber-thumb.webp'

// The dark themes in NavBar.vue's theme list; each picture's default veil is a bit thicker on them,
// since light text on a bright picture needs more cover than dark text does
export const DARK_THEMES = ['forest', 'sunset', 'dim', 'dracula']

export const VEIL_MIN = 0
export const VEIL_MAX = 90
// Below this, text sitting right on the picture (headings, hints) can get hard to read; the picker says so
export const READABLE_VEIL = 30

// veil: percent of the theme's background color over the picture, [light themes, dark themes].
// Each picture got the thinnest veil that still keeps text easy to read; users can change it.
// image: 1920 wide; imageHd: 2752 wide (the painting's full size), for screens with more than 1920 device pixels
// across, such as a 4K monitor or a Retina laptop. Only the picked picture is downloaded.
export const PRESETS = [
    { id: 'street', label: 'Sunlit Street', image: street, imageHd: streetHd, thumb: streetThumb, veil: [55, 78] },
    { id: 'cats', label: 'Napping Cats', image: cats, imageHd: catsHd, thumb: catsThumb, veil: [62, 78] },
    { id: 'seaside', label: 'Seaside Morning', image: seaside, imageHd: seasideHd, thumb: seasideThumb, veil: [55, 75] },
    { id: 'cyber', label: 'Neon City', image: cyber, imageHd: cyberHd, thumb: cyberThumb, veil: [75, 65] },
]
const wideScreen = () => window.screen.width * (window.devicePixelRatio || 1) > 1920
const CUSTOM_VEIL = [62, 75]

// emptyScene: what the backend draws when the description is left empty (DEFAULT_SCENES in
// backend/web/utils/backgrounds.py); 'any' has none, so it needs a description.
export const STYLES = [
    { id: 'any', label: 'Any style', hint: 'Draws just what you describe, in whatever style fits.' },
    { id: 'oil', label: 'Oil painting', hint: 'Bright and sunny, with thick visible brushstrokes.',
      emptyScene: 'sunlit orange houses, leaf shadows and a blue sky' },
    { id: 'watercolor', label: 'Watercolor', hint: 'Soft washes of color that bleed into the paper.',
      emptyScene: 'a quiet lakeside with distant hills' },
    { id: 'impressionist', label: 'Impressionist', hint: 'Dabs of luminous color, like Monet.',
      emptyScene: 'a seaside morning with two small sailboats' },
    { id: 'ukiyoe', label: 'Ukiyo-e', hint: 'Japanese woodblock print: flat colors and fine outlines.',
      emptyScene: 'a great wave with Mount Fuji in the distance' },
    { id: 'anime', label: 'Anime', hint: 'Warm, hand-painted anime background art.',
      emptyScene: 'a sunlit room with plants and cushions' },
    { id: 'cyberpunk', label: 'Cyberpunk', hint: 'Night city, neon lights, rain and reflections.',
      emptyScene: 'a rainy street between towering buildings' },
]
export const DESCRIPTION_MAX = 200

// Generation quality (QUALITIES in backend/web/utils/backgrounds.py)
export const QUALITIES = [
    { id: 'fast', label: 'Fast', hint: 'About 5 seconds, $0.03 a picture. A bit soft on big screens.' },
    { id: 'hd', label: 'HD', hint: 'About 15 seconds, $0.05 a picture. Sharp even on a 4K screen.' },
]

export const DEFAULT_PRESET = 'street'
export const PRESET_IDS = ['none', 'custom', ...PRESETS.map(p => p.id)]

/** The picture and veil to show for these settings in this theme, or null for no background. */
export function resolveBackground({ preset, veil, image }, theme) {
    const dark = DARK_THEMES.includes(theme) ? 1 : 0
    if (preset === 'none') return null
    if (preset === 'custom') {
        return image ? { src: image, veil: veil ?? CUSTOM_VEIL[dark] } : null
    }
    const found = PRESETS.find(p => p.id === preset) || PRESETS.find(p => p.id === DEFAULT_PRESET)
    return { src: wideScreen() ? found.imageHd : found.image, veil: veil ?? found.veil[dark] }
}
