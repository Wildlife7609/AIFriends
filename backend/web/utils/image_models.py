"""
The image model behind 📷 photos and character previews; the model name lives here alone,
so a retired model is a one-line change.
"""
from google.genai import types as google_types

# Measured 2026-10-19 on a 3:4 1K image: 4–6 s. It barely thinks, so a thinking level changes nothing.
# Nano Banana 2.1 was offered as an "HD" choice (better quality, 8–11 s with minimal thinking) and removed
# on 2026-10-20: too slow for chat, and when it was overloaded a photo failed (503) after 54 s.
IMAGE_MODEL = 'gemini-3.1-flash-lite-image'


def image_request(aspect_ratio: str = "3:4") -> tuple[str, google_types.GenerateContentConfig]:
    """The model and config for one image: 3:4 portraits, 16:9 for page backgrounds (Lite draws 1376×768, 1K only)."""
    config = google_types.GenerateContentConfig(
        response_modalities=["IMAGE"],
        image_config=google_types.ImageConfig(aspect_ratio=aspect_ratio),
    )
    return IMAGE_MODEL, config
