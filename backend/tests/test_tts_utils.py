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

    def test_clean_text_for_tts_ellipses(self):
        # Middle ellipses become gentle pauses (commas), trailing ellipses become periods
        self.assertEqual(clean_text_for_tts("我知道了……其实我一直都在。"), "我知道了，其实我一直都在。")
        self.assertEqual(clean_text_for_tts("好吧... [laughs] 听你的..."), "好吧， [laughs] 听你的。")
        self.assertEqual(clean_text_for_tts("这个嘛。。。 怎么说呢？"), "这个嘛。 怎么说呢？")
        self.assertEqual(clean_text_for_tts("……好的！"), "好的！")

    def test_synthesize_audio_empty_text(self):
        from web.utils.tts import synthesize_audio
        audio_bytes, fmt = synthesize_audio("   ")
        self.assertEqual(audio_bytes, b"")
        self.assertEqual(fmt, "wav")

    def test_synthesize_audio_combines_stream_chunks(self):
        from unittest.mock import patch
        from web.utils.tts import synthesize_audio

        # Mock call_google_tts_stream to yield two chunks of dummy PCM bytes
        fake_pcm_1 = b"\x00\x01" * 100
        fake_pcm_2 = b"\x02\x03" * 100
        with patch("web.utils.tts.call_google_tts_stream", return_value=iter([fake_pcm_1, fake_pcm_2])):
            audio_bytes, fmt = synthesize_audio("你好呀")
            self.assertEqual(fmt, "wav")
            # Should have standard 44-byte WAV header + 400 bytes PCM = 444 bytes
            self.assertEqual(len(audio_bytes), 44 + 400)
            self.assertTrue(audio_bytes.startswith(b"RIFF"))


