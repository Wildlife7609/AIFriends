"""
Image generation request builders for 📷 photos, character previews, and page backgrounds.
Model names live in web/utils/ai_models.py.
"""
from google.genai import types as google_types
from web.utils.ai_models import HD_IMAGE_MODEL, IMAGE_MODEL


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
