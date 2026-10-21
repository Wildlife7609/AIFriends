"""
Page backgrounds: the presets a user can pick, how thick the veil over the picture may be,
and the styles offered when a user generates their own background.

The preset pictures themselves live in the frontend (src/assets/backgrounds/); the backend
only stores which one the user picked. Keep PRESETS in sync with frontend/src/js/backgrounds.js.
"""

# street is the default; custom is the user's own image
PRESETS = {'none', 'street', 'cats', 'seaside', 'cyber', 'custom'}

# Percent of the theme's background color laid over the picture. Below 30 text over the picture gets
# hard to read; users may still go down to 0 (the page warns them), since only their own view changes.
VEIL_MIN, VEIL_MAX = 0, 90

DESCRIPTION_MAX = 200

# Longest side an uploaded background is saved at: enough for a 4K screen at native scaling (3840 wide)
IMAGE_SIDE = 3840

# Generation quality: 'fast' (Lite, 1K) or 'hd' (2K, slower and a bit dearer); see web/utils/image_models.py
QUALITIES = {'fast', 'hd'}

STYLES = {
    # No style of our own: the picture follows the user's description alone, so a description is required
    'any': "",
    'oil': "Bright, light-filled impasto oil painting with thick visible brushstrokes and palette-knife texture, "
           "sunny and cheerful",
    'watercolor': "Soft, airy watercolor painting with gentle washes, soft bleeding edges and visible paper texture",
    'impressionist': "Impressionist oil painting in the manner of Claude Monet, broken dabs of luminous color, "
                     "loose brushwork, soft pastel light",
    'ukiyoe': "Japanese ukiyo-e woodblock print with flat colors, fine outlines and washi paper texture",
    'anime': "Warm hand-painted anime background art, soft golden light, gentle gouache texture, cozy and relaxing",
    'cyberpunk': "Cyberpunk scene at night, glowing magenta and cyan neon, rain and reflections, drifting fog, "
                 "cinematic painterly digital art",
}

# Used when the user leaves the description empty
DEFAULT_SCENES = {
    'oil': "looking up at orange and yellow houses with white shutters, green tree branches casting leaf shadows "
           "on the sunlit walls, a vivid blue sky",
    'watercolor': "a quiet lakeside with distant hills and a few trees",
    'impressionist': "a seaside on a bright morning with a shimmering sea and two tiny sailboats",
    'ukiyoe': "a great curling ocean wave with a small Mount Fuji in the distance",
    'anime': "a sunlit room by a big window with plants and cushions",
    'cyberpunk': "a rainy city street with towering buildings",
}


def background_prompt(style: str, description: str) -> str:
    """The image prompt; for 'any' the caller has made sure there is a description."""
    scene = description or DEFAULT_SCENES[style]
    lead = f"{STYLES[style]}. Scene: {scene}." if STYLES[style] else f"{scene}."
    return (
        f"{lead} Wide website background artwork with a calm composition. "
        "No text, no letters, no signature, no watermark, no border."
    )
