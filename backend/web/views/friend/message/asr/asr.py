import os
import io
import wave
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from rest_framework.parsers import BaseParser
from google import genai
from google.genai import types

class OctetStreamParser(BaseParser):
    """
    Parser for raw binary data.
    """
    media_type = 'application/octet-stream'

    def parse(self, stream, media_type=None, parser_context=None):
        return stream.read()

def pcm_to_wav(pcm_bytes: bytes, sample_rate: int = 16000) -> bytes:
    """
    Wrap raw PCM16 bytes in a WAV container.
    """
    wav_buf = io.BytesIO()
    with wave.open(wav_buf, "wb") as wav_file:
        wav_file.setnchannels(1)       # Mono
        wav_file.setsampwidth(2)        # 16-bit
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm_bytes)
    return wav_buf.getvalue()

class ASRView(APIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [OctetStreamParser]

    def post(self, request):
        try:
            # The parsed body is raw pcm bytes because of OctetStreamParser
            pcm_bytes = request.data
            if not pcm_bytes:
                return Response({'result': False, 'msg': 'Empty audio data.'}, status=400)

            api_key = os.environ.get("GEMINI_API_KEY")
            if not api_key:
                return Response({'result': False, 'msg': 'GEMINI_API_KEY not configured.'}, status=500)

            # Wrap raw PCM16 (16000Hz) in WAV format
            wav_bytes = pcm_to_wav(pcm_bytes, sample_rate=16000)

            # Get friend context if friend_id is provided
            friend_id = request.query_params.get('friend_id')
            context_hint = ""
            if friend_id:
                try:
                    from web.models.friend import Friend, Message
                    friend = Friend.objects.select_related('character').get(id=friend_id, me__user=request.user)
                    char_name = friend.character.name
                    tags = friend.character.tags or ""
                    profile = friend.character.profile or ""
                    
                    # Fetch the last message of this conversation to provide context
                    last_msg = Message.objects.filter(friend=friend).order_by('-id').first()
                    
                    context_hint = (
                        f"\n[CONTEXT CLUES]\n"
                        f"- AI Character name: '{char_name}'\n"
                    )
                    if tags:
                        context_hint += f"- Specialized Vocabulary/Tags related to this character: '{tags}'\n"
                    if profile:
                        # Extract first 250 characters of character profile for proper noun context
                        context_hint += f"- Character Setting/Profile Context: '{profile[:250].strip()}'\n"
                        
                    if last_msg:
                        if last_msg.user_message:
                            context_hint += f"- Previous User message: '{last_msg.user_message[:100]}'\n"
                        if last_msg.output:
                            context_hint += f"- Last AI reply: '{last_msg.output[:100]}'\n"
                except Exception:
                    pass

            system_instruction = (
                "You are a precise, verbatim Speech-to-Text (ASR) engine.\n"
                "\n"
                "TASK:\n"
                "Transcribe the attached audio exactly as spoken. You MUST auto-detect the spoken language and output the transcription in that exact same language.\n"
                "\n"
                "RULES:\n"
                "1. LANGUAGE MATCHING: DO NOT TRANSLATE. Output the exact language spoken. (e.g., Output Japanese characters for Japanese speech, English for English speech, and Simplified Chinese for Chinese speech).\n"
                "2. CODE-SWITCHING: If the speaker mixes multiple languages in a single sentence (e.g., Chinese mixed with English terms), transcribe the mixed languages exactly as spoken.\n"
                "3. PUNCTUATION: Insert standard punctuation (.,?!) based on audio pauses and intonation.\n"
                "4. NO HALLUCINATIONS: If the audio is silent, background noise, or unintelligible, you MUST output EXACTLY this token: <EMPTY_AUDIO>\n"
                "5. VOCABULARY BIASING: Use the provided [CONTEXT CLUES] (including character name, tags, and settings context) to bias and correct homophones, proper nouns, specialized terminology, and character names. If a spoken phrase sounds phonetically similar to any name or term mentioned in the context cues, you MUST prioritize transcribing it as that specific proper noun instead of a common word or homophone.\n"
                "\n"
                "OUTPUT CONSTRAINT:\n"
                "Provide ONLY the final transcript or the <EMPTY_AUDIO> token. NO preambles, NO markdown formatting, NO explanations."
            )
            if context_hint:
                system_instruction += context_hint

            # Call Gemini to transcribe
            client = genai.Client(api_key=api_key)
            response = client.models.generate_content(
                model='gemini-3.1-flash-lite',
                # pyrefly: ignore [bad-argument-type]
                contents=[
                    types.Part.from_bytes(
                        data=wav_bytes,
                        mime_type='audio/wav'
                    ),
                    types.Part.from_text(
                        text=system_instruction
                    )
                ]
            )

            transcription = response.text or ""
            # Strip whitespace
            transcription = transcription.strip()

            # Filter out the empty audio token so it doesn't get sent as chat text
            if transcription == "<EMPTY_AUDIO>":
                transcription = ""

            return Response({
                'result': True,
                'text': transcription
            })

        except Exception as e:
            return Response({
                'result': False,
                'msg': f"ASR Error: {str(e)}"
            }, status=500)
