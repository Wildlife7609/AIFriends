import sys
sys.path.append("backend")
from unittest import TestCase
from web.utils.tts import clean_text_for_tts, _resolve_tts_config

class TTSUtilsTestCase(TestCase):
    def test_resolve_tts_config(self):
        # 1. Explicit override
        res = _resolve_tts_config(tts_config={"style": "happy", "pace": "fast"})
        self.assertEqual(res, {"style": "happy", "pace": "fast", "accent": ""})

        # 2. From character object
        class MockCharacter:
            tts_preset = {"style": "cute", "pace": "slow", "accent": "british"}
        res = _resolve_tts_config(character=MockCharacter())
        self.assertEqual(res, {"style": "cute", "pace": "slow", "accent": "british"})

        # 3. From friend object (character relation)
        class MockFriend:
            character = MockCharacter()
        res = _resolve_tts_config(friend=MockFriend())
        self.assertEqual(res, {"style": "cute", "pace": "slow", "accent": "british"})

        # 4. Defaults when empty
        res = _resolve_tts_config()
        self.assertEqual(res, {"style": "", "pace": "", "accent": ""})

    def test_clean_text_for_tts_gemini(self):
        # Gemini retains [...] but cleans other action brackets
        raw_text = "（整了整衣襟）你好啊 [laughs] *微笑* (叹气) 今天天气真好。"
        cleaned = clean_text_for_tts(raw_text, provider="gemini")
        self.assertEqual(cleaned, "你好啊 [laughs] 今天天气真好。")

    def test_clean_text_for_tts_edge(self):
        # Edge cleans everything including [...]
        raw_text = "（整了整衣襟）你好啊 [laughs] *微笑* (叹气) 今天天气真好。"
        cleaned = clean_text_for_tts(raw_text, provider="edge")
        self.assertEqual(cleaned, "你好啊 今天天气真好。")

    def test_clean_text_for_tts_pure_punctuation(self):
        # Check that sentences with only punctuation or only emotion tags are skipped (returns empty string)
        self.assertEqual(clean_text_for_tts("。"), "")
        self.assertEqual(clean_text_for_tts("」"), "")
        self.assertEqual(clean_text_for_tts("」 [laughs]"), "")
        self.assertEqual(clean_text_for_tts("  !!!  "), "")

