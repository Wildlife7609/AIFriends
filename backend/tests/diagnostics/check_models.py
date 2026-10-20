"""
检查一个 Gemini API Key 能使用哪些模型（不打印 Key 本身）。

用法：
    python -m tests.diagnostics.check_models        # 优先读取 ~/.config/aifriends/free-test-key
    GEMINI_API_KEY=你的Key python -m tests.diagnostics.check_models   # 没有 Key 文件时使用

TTS 模型会把合成的语音保存成 WAV 文件，方便试听对比，路径打印在最后。
"""
import os
import time
import tempfile
from pathlib import Path

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.settings")
import django  # noqa: E402
django.setup()

from google import genai  # noqa: E402
from google.genai import types  # noqa: E402
from web.utils.tts import pcm_to_wav  # noqa: E402
from web.utils.gemini_key import classify_gemini_error  # noqa: E402
from web.utils.image_models import IMAGE_MODELS, image_request  # noqa: E402
from tests.diagnostics.diag_utils import load_test_key  # noqa: E402

OUT_DIR = Path(os.environ.get("TTS_SAMPLE_DIR", tempfile.gettempdir())) / "aifriends-tts-samples"

TTS_SAMPLES = {
    "zh": "你好呀，今天过得怎么样？我刚刚还在想你呢。",
    "en": "Hey, how was your day? I was just thinking about you.",
    "ja": "こんにちは、今日はどうだった？ちょうどあなたのことを考えていたよ。",
}


def describe_error(e: Exception) -> str:
    key_error = classify_gemini_error(e)
    code = getattr(e, "code", None)
    status = getattr(e, "status", None)
    message = getattr(e, "message", None) or str(e)
    summary = f"{type(e).__name__} {code or ''} {status or ''}".strip()
    mapped = f" → 网站会显示: {key_error.code}" if key_error else " → 网站未识别为 Key 问题"
    return f"{summary}{mapped}\n      Google 原文: {message[:300]}"


def check(label: str, fn):
    start = time.monotonic()
    try:
        detail = fn()
        print(f"✅ {label:42} {time.monotonic() - start:5.2f}s  {detail or ''}")
    except Exception as e:
        print(f"❌ {label:42} {time.monotonic() - start:5.2f}s  {describe_error(e)}")


def main():
    client = genai.Client(api_key=load_test_key())
    print(f"google-genai SDK 版本: {genai.__version__}\n")

    check("聊天 gemini-3.6-flash", lambda: client.models.generate_content(
        model="gemini-3.6-flash", contents="Reply with the single word: ok").text.strip())
    check("语音识别模型 gemini-3.5-flash-lite（文字测试）", lambda: client.models.generate_content(
        model="gemini-3.5-flash-lite", contents="Reply with the single word: ok").text.strip())
    check("背景资料嵌入 gemini-embedding-2", lambda: f"{len(client.models.embed_content(model='gemini-embedding-2', contents=['hi'], config={'output_dimensionality': 768}).embeddings[0].values)} 维")

    def image(quality):
        model, config = image_request(quality)
        response = client.models.generate_content(model=model, contents="a cup of coffee on a table, photo", config=config)
        for candidate in response.candidates or []:
            for part in candidate.content.parts or []:
                if part.inline_data and part.inline_data.data:
                    return f"{len(part.inline_data.data)} 字节图片"
        return "没有返回图片"
    for quality, (model, _) in IMAGE_MODELS.items():
        check(f"生成图片 {quality}: {model}", lambda q=quality: image(q))

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for model in ["gemini-3.1-flash-tts-preview", "gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts"]:
        for lang, text in TTS_SAMPLES.items():
            def tts_stream(model=model, lang=lang, text=text):
                start = time.monotonic()
                chunks, first = [], None
                for chunk in client.models.generate_content_stream(
                    model=model, contents=text,
                    config=types.GenerateContentConfig(
                        response_modalities=["AUDIO"],
                        speech_config=types.SpeechConfig(voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Aoede"))),
                    ),
                ):
                    for candidate in chunk.candidates or []:
                        for part in (candidate.content.parts if candidate.content else None) or []:
                            if part.inline_data and part.inline_data.data:
                                first = first or time.monotonic() - start
                                chunks.append(part.inline_data.data)
                if not chunks:
                    raise RuntimeError("流式请求成功，但没有返回任何音频")
                audio = b"".join(chunks)
                wav = audio if audio[:4] == b"RIFF" else pcm_to_wav(audio)
                path = OUT_DIR / f"{model}_{lang}.wav"
                path.write_bytes(wav)
                return f"流式 {len(chunks)} 段，首段 {first:.2f}s → {path.name}"
            check(f"TTS 流式 {model} [{lang}]", tts_stream)

    print(f"\n语音样本保存在: {OUT_DIR}")


if __name__ == "__main__":
    main()
