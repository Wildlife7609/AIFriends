import logging
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from google.genai import types
from web.models.friend import Friend, Message
from web.utils.gemini_key import GeminiKeyError, get_user_gemini_key, classify_gemini_error, gemini_client

logger = logging.getLogger('chat')

BASE_SYSTEM_INSTRUCTION = """You are a precise, verbatim Speech-to-Text (ASR) engine.

TASK:
Transcribe the attached audio exactly as spoken. You MUST auto-detect the spoken language and output the transcription in that exact same language.

RULES:
1. LANGUAGE MATCHING: DO NOT TRANSLATE. Output the exact language spoken. (e.g., Output Japanese characters for Japanese speech, English for English speech, and Simplified Chinese for Chinese speech).
   CHINESE SCRIPT: Always write Chinese speech in Simplified Chinese characters (简体中文), never Traditional Chinese, whatever the speaker's accent.
2. CODE-SWITCHING: If the speaker mixes multiple languages in a single sentence (e.g., Chinese mixed with English terms), transcribe the mixed languages exactly as spoken.
3. PUNCTUATION: Insert standard punctuation (.,?!) based on audio pauses and intonation.
4. VOCABULARY BIASING: Use the provided [CONTEXT CLUES] (including character name, tags, and settings context) to bias and correct homophones, proper nouns, specialized terminology, and character names. If a spoken phrase sounds phonetically similar to any name or term mentioned in the context cues, you MUST prioritize transcribing it as that specific proper noun instead of a common word or homophone.

OUTPUT CONSTRAINT:
Provide ONLY the final transcript. NO preambles, NO markdown formatting, NO explanations."""


class ASRView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            # 1. 获取音频字节流（webm 或 mp4）
            audio_data = request.body
            if not audio_data:
                return Response({'result': False, 'msg': 'Empty audio data.'}, status=400)

            try:
                api_key = get_user_gemini_key(request.user)
            except GeminiKeyError as e:
                return e.to_response()

            mime_type = request.content_type or 'audio/webm'
            friend_id = request.query_params.get('friend_id')
            context_clues = []

            # 2. 获取好友与对话上下文（用于纠正专有名词/同音字）
            if friend_id:
                try:
                    friend = Friend.objects.select_related('character').filter(
                        id=friend_id, me__user=request.user
                    ).first()
                    if friend and friend.character:
                        char = friend.character
                        context_clues.append(f"- AI Character name: '{char.name}'")
                        if char.tags:
                            context_clues.append(f"- Specialized Vocabulary/Tags: '{char.tags}'")
                        if char.profile:
                            context_clues.append(f"- Character Setting/Profile Context: '{char.profile[:250].strip()}'")

                        last_msg = Message.objects.filter(friend=friend).order_by('-id').first()
                        if last_msg:
                            if last_msg.user_message:
                                context_clues.append(f"- Previous User message: '{last_msg.user_message[:100]}'")
                            if last_msg.output:
                                context_clues.append(f"- Last AI reply: '{last_msg.output[:100]}'")
                except Exception:
                    pass

            instruction = BASE_SYSTEM_INSTRUCTION
            if context_clues:
                instruction += "\n\n[CONTEXT CLUES]\n" + "\n".join(context_clues)

            # 3. 调用 Gemini 进行 ASR 转录
            client = gemini_client(api_key)
            # 指令放在 system_instruction 里：放在内容里时，模型偶尔会把普通话转写成繁体（实测）
            response = client.models.generate_content(
                model='gemini-3.5-flash-lite',
                contents=[
                    types.Part.from_bytes(
                        data=audio_data,
                        mime_type=mime_type
                    ),
                ],
                config=types.GenerateContentConfig(system_instruction=instruction),
            )

            transcription = (response.text or "").strip()
            return Response({
                'result': True,
                'text': transcription
            })

        except Exception as e:
            key_error = classify_gemini_error(e)
            if key_error:
                return key_error.to_response()
            logger.error("ASR Exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': "Speech recognition failed. Please try speaking again."
            }, status=500)
