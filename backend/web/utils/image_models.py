"""
The image model behind 📷 photos and character previews; the model name lives here alone,
so a retired model is a one-line change.
"""
from google.genai import types as google_types

# Measured 2026-10-19 on a 3:4 1K image: 4–6 s. It barely thinks, so a thinking level changes nothing.
# Nano Banana 2.1 was offered as an "HD" choice (better quality, 8–11 s with minimal thinking) and removed
# on 2026-10-20: too slow for chat, and when it was overloaded a photo failed (503) after 54 s.
IMAGE_MODEL = 'gemini-3.1-flash-lite-image'

# Page backgrounds can be drawn "HD": Lite only draws 1K (1376×768 at 16:9), which looks soft stretched over a
# 4K screen. Nano Banana 2.1 draws 2K (2752×1536), $0.050 vs $0.034 an image (2026-10-20 pricing page);
# with minimal thinking it took 8–11 s in our 2026-10-19 tests. Too slow for chat photos, fine for a background.
HD_IMAGE_MODEL = 'gemini-nano-banana-2.1'


def image_request(aspect_ratio: str = "3:4") -> tuple[str, google_types.GenerateContentConfig]:
    """The model and config for one image: 3:4 portraits, 16:9 for page backgrounds (Lite draws 1376×768, 1K only)."""
    config = google_types.GenerateContentConfig(
        response_modalities=["IMAGE"],
        image_config=google_types.ImageConfig(aspect_ratio=aspect_ratio),
    )
    return IMAGE_MODEL, config


def background_image_request(hd: bool) -> tuple[str, google_types.GenerateContentConfig]:
    """The model and config for one 16:9 page background: Lite at 1K, or HD_IMAGE_MODEL at 2K."""
    if not hd:
        return image_request(aspect_ratio="16:9")
    config = google_types.GenerateContentConfig(
        response_modalities=["IMAGE"],
        image_config=google_types.ImageConfig(aspect_ratio="16:9", image_size="2K"),
        thinking_config=google_types.ThinkingConfig(thinking_level="minimal"),
    )
    return HD_IMAGE_MODEL, config
