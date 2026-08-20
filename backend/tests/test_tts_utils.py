import sys
sys.path.append("backend")
from unittest import TestCase
from web.utils.tts import clean_text_for_tts, StreamingTTSFilter, _resolve_tts_config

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

    def test_streaming_tts_filter_basic(self):
        filtr = StreamingTTSFilter()
        res = filtr.filter_chunk("你好啊，今天天气不错。")
        self.assertEqual(res, "你好啊，今天天气不错。")

    def test_streaming_tts_filter_asterisks(self):
        filtr = StreamingTTSFilter()
        res1 = filtr.filter_chunk("*轻轻摘下")
        res2 = filtr.filter_chunk("眼罩*你好")
        res3 = filtr.filter_chunk("啊。")
        self.assertEqual(res1, "")
        self.assertEqual(res2, "你好")
        self.assertEqual(res3, "啊。")

    def test_streaming_tts_filter_parentheses(self):
        filtr = StreamingTTSFilter()
        res1 = filtr.filter_chunk("（中文括号描述）hello ")
        res2 = filtr.filter_chunk("(english text)world")
        self.assertEqual(res1, "hello ")
        self.assertEqual(res2, "world")

    def test_streaming_tts_filter_brackets(self):
        filtr = StreamingTTSFilter()
        res1 = filtr.filter_chunk("[laughs] 哈哈 ")
        res2 = filtr.filter_chunk("[invalid_tag] 嘿嘿")
        self.assertEqual(res1, "[laughs] 哈哈 ")
        self.assertEqual(res2, " 嘿嘿")

    def test_streaming_tts_filter_unclosed_tag_reset(self):
        filtr = StreamingTTSFilter()
        # Start a tag but don't close it, and output >120 characters
        res1 = filtr.filter_chunk("*")
        self.assertEqual(res1, "")
        self.assertTrue(filtr.in_asterisk)
        
        # Output 125 characters inside asterisk
        ignored_text = "x" * 125
        res2 = filtr.filter_chunk(ignored_text)
        # It resets mid-chunk after the 121st character, so the last 4 characters ('xxxx') are outputted!
        self.assertEqual(res2, "xxxx")
        
        # The next characters should be accepted because the state resets automatically!
        res3 = filtr.filter_chunk("hello")
        self.assertEqual(res3, "hello")
        self.assertFalse(filtr.in_asterisk)
