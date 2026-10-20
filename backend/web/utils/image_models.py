"""
The image models behind the user's "Photo quality" setting.
The browser only ever sends 'fast' or 'hd'; the model names live here alone, so a retired model is a one-line change.
"""
from google.genai import types as google_types

from web.models.user import PhotoQuality, UserProfile

# (model, thinking level). Measured 2026-10-19 on a 3:4 1K image:
# - Flash-Lite: 4–6 s. It barely thinks, so a thinking level changes nothing.
# - Nano Banana 2.1: 15–16 s by default, 8–11 s with minimal thinking and no visible quality loss.
#   1K is its smallest size ("512" is rejected).
IMAGE_MODELS = {
    PhotoQuality.FAST: ('gemini-3.1-flash-lite-image', None),
    PhotoQuality.HD: ('gemini-nano-banana-2.1', 'minimal'),
}


def get_photo_quality(user) -> str:
    quality = UserProfile.objects.filter(user=user).values_list('photo_quality', flat=True).first()
    return quality if quality in IMAGE_MODELS else PhotoQuality.FAST


def image_request(quality: str) -> tuple[str, google_types.GenerateContentConfig]:
    """The model and config for one 3:4 image at the given quality."""
    model, thinking_level = IMAGE_MODELS.get(quality, IMAGE_MODELS[PhotoQuality.FAST])
    config = google_types.GenerateContentConfig(
        response_modalities=["IMAGE"],
        image_config=google_types.ImageConfig(aspect_ratio="3:4"),
    )
    if thinking_level:
        config.thinking_config = google_types.ThinkingConfig(thinking_level=thinking_level)
    return model, config
