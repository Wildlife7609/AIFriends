import sys
sys.path.append("backend")
from unittest import TestCase
from web.services.tts_service import clean_text_for_tts, _resolve_tts_config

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

    def test_clean_text_for_tts(self):
        # Keeps valid Gemini 3.8 audio tags <...> but cleans action descriptions
        raw_text = "（整了整衣襟）你好啊 <laugh> *微笑* (叹气) 今天天气真好。"
        self.assertEqual(clean_text_for_tts(raw_text), "你好啊 <laugh> 今天天气真好。")

    def test_clean_text_for_tts_tags(self):
        # Old [laughs]-style tags from earlier chats become 3.8 tags; tone tags 3.8 doesn't have are dropped
        self.assertEqual(clean_text_for_tts("你好啊 [laughs] 今天 [serious] 天气真好。"), "你好啊 <laugh> 今天 天气真好。")
        # Unknown tags are removed (TTS would read them aloud); valid ones are normalised
        self.assertEqual(clean_text_for_tts("<smile>嗨<LAUGH>，<short   pause>走吧。"), "嗨<laugh>，<short pause>走吧。")

    def test_clean_text_for_tts_pure_punctuation(self):
        # Check that sentences with only punctuation or only audio tags are skipped (returns empty string)
        self.assertEqual(clean_text_for_tts("。"), "")
        self.assertEqual(clean_text_for_tts("」"), "")
        self.assertEqual(clean_text_for_tts("」 <laugh>"), "")
        self.assertEqual(clean_text_for_tts("」 [laughs]"), "")
        self.assertEqual(clean_text_for_tts("  !!!  "), "")

    def test_clean_text_for_tts_ellipses(self):
        # Ellipses become a natural comma pause
        self.assertEqual(clean_text_for_tts("我知道了……其实我一直都在。"), "我知道了，其实我一直都在。")
        self.assertEqual(clean_text_for_tts("好吧... <laugh> 听你的..."), "好吧， <laugh> 听你的。")
        self.assertEqual(clean_text_for_tts("这个嘛。。。 怎么说呢？"), "这个嘛。 怎么说呢？")
        self.assertEqual(clean_text_for_tts("……好的！"), "好的！")

    def test_build_tts_style(self):
        from web.services.tts_service import build_tts_style
        self.assertEqual(build_tts_style({"style": "warm", "pace": "slow", "accent": "British"}),
                         "warm; slow pace; British accent")
        self.assertEqual(build_tts_style({"style": "", "pace": "none", "accent": ""}), "")
        self.assertEqual(build_tts_style(None), "")

    def test_call_google_tts_stream_request(self):
        # The request uses the 3.8 model, the chosen voice, and the preset as speech_metadata.style
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch
        from web.services.tts_service import TTS_MODEL, call_google_tts_stream

        audio_part = SimpleNamespace(inline_data=SimpleNamespace(data=b"pcm"))
        chunk = SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[audio_part]))])
        client = MagicMock()
        client.models.generate_content_stream.return_value = iter([chunk])
        with patch("web.services.tts_service.gemini_client", return_value=client) as make_client:
            chunks = list(call_google_tts_stream("你好<laugh>", "kore", {"style": "cheerful"}, api_key="k"))
        self.assertEqual(chunks, [b"pcm"])
        # Gives up after 10s without a new chunk, instead of waiting ~60s for Google's own 504
        self.assertEqual(make_client.call_args.kwargs["timeout_seconds"], 10)
        kwargs = client.models.generate_content_stream.call_args.kwargs
        self.assertEqual(kwargs["model"], TTS_MODEL)
        self.assertTrue(TTS_MODEL.startswith("gemini-3.8"))
        part = kwargs["contents"][0].parts[0]
        self.assertEqual(part.text, "你好<laugh>")
        self.assertEqual(part.speech_metadata.style, "cheerful")
        voice = kwargs["config"].speech_config.voice_config.prebuilt_voice_config.voice_name
        self.assertEqual(voice, "Kore")

    def test_tts_stream_retries_without_style_only_before_any_audio(self):
        # Refused before any audio: retry once without the style. Cut off after audio went out: no retry,
        # or the listener hears the start twice (and it is saved that way)
        from types import SimpleNamespace
        from unittest.mock import MagicMock, patch
        from web.services.tts_service import call_google_tts_stream

        audio_part = SimpleNamespace(inline_data=SimpleNamespace(data=b"pcm"))
        chunk = SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[audio_part]))])

        def refused():
            raise RuntimeError("style refused")
            yield

        def cut_off():
            yield chunk
            raise RuntimeError("504 DEADLINE_EXCEEDED")

        client = MagicMock()
        client.models.generate_content_stream.side_effect = [refused(), iter([chunk])]
        with patch("web.services.tts_service.gemini_client", return_value=client):
            self.assertEqual(list(call_google_tts_stream("hi", "kore", {"style": "lazy"}, api_key="k")), [b"pcm"])
        calls = client.models.generate_content_stream.call_args_list
        self.assertEqual(len(calls), 2)
        self.assertIsNone(calls[1].kwargs["contents"][0].parts[0].speech_metadata)

        client = MagicMock()
        client.models.generate_content_stream.side_effect = [cut_off(), iter([chunk])]
        received = []
        with patch("web.services.tts_service.gemini_client", return_value=client):
            with self.assertRaises(RuntimeError):
                for pcm in call_google_tts_stream("hi", "kore", {"style": "lazy"}, api_key="k"):
                    received.append(pcm)
        self.assertEqual(received, [b"pcm"])
        self.assertEqual(client.models.generate_content_stream.call_count, 1)

        # Stalled before any audio: the style isn't the problem, so don't retry (it would double the wait)
        import httpx

        def stalled():
            raise httpx.ReadTimeout("no chunk within the timeout")
            yield

        client = MagicMock()
        client.models.generate_content_stream.side_effect = [stalled(), iter([chunk])]
        with patch("web.services.tts_service.gemini_client", return_value=client):
            with self.assertRaises(httpx.ReadTimeout):
                list(call_google_tts_stream("hi", "kore", {"style": "lazy"}, api_key="k"))
        self.assertEqual(client.models.generate_content_stream.call_count, 1)

    def test_synthesize_audio_empty_text(self):
        from web.services.tts_service import synthesize_audio
        audio_bytes, fmt = synthesize_audio("   ", api_key="test-key")
        self.assertEqual(audio_bytes, b"")
        self.assertEqual(fmt, "wav")

    def test_synthesize_audio_combines_stream_chunks(self):
        from unittest.mock import patch
        from web.services.tts_service import synthesize_audio

        # Mock call_google_tts_stream to yield two chunks of dummy PCM bytes
        fake_pcm_1 = b"\x00\x01" * 100
        fake_pcm_2 = b"\x02\x03" * 100
        with patch("web.services.tts_service.call_google_tts_stream", return_value=iter([fake_pcm_1, fake_pcm_2])):
            audio_bytes, fmt = synthesize_audio("你好呀", api_key="test-key")
            self.assertEqual(fmt, "wav")
            # Should have standard 44-byte WAV header + 400 bytes PCM = 444 bytes
            self.assertEqual(len(audio_bytes), 44 + 400)
            self.assertTrue(audio_bytes.startswith(b"RIFF"))


