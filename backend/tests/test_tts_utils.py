from django.test import TestCase
from web.utils.tts import truncate_text_for_tts, clean_text_for_tts

class TTSUtilsTestCase(TestCase):
    def test_truncate_text_with_punctuation(self):
        # 1. Punctuation found: 130th char has '。', total length > 150
        short_sentence = "我是测试句子。"  # len = 7
        long_text = "我是一个非常长的句子，在这里有一个标点符号。接下来是一段无关紧要的填充文本，用来凑齐字数以超过一百五十字的限制。希望这个测试能够完美地通过，从而验证我们的截断逻辑是否正确。"
        # Punctuation '。' is located before index 150. Let's make sure it is truncated correctly.
        truncated = truncate_text_for_tts(long_text, max_len=100)
        self.assertTrue(truncated.endswith("。"))
        self.assertLessEqual(len(truncated), 100)

    def test_truncate_text_no_punctuation(self):
        # 2. No punctuation found: a long string of characters without punctuation
        long_text_no_punc = "我" * 200
        truncated = truncate_text_for_tts(long_text_no_punc, max_len=150)
        self.assertEqual(len(truncated), 153)  # 150 + len("...") = 153
        self.assertTrue(truncated.endswith("..."))

    def test_truncate_text_short(self):
        # 3. Short text under max_len
        short_text = "这是一段非常短的文字。"
        truncated = truncate_text_for_tts(short_text, max_len=150)
        self.assertEqual(truncated, short_text)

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
