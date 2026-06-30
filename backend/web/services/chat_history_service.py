import os
import uuid
import threading
import logging
from django.conf import settings
from django.utils.timezone import now

logger = logging.getLogger('chat')


from web.models.friend import Friend, Message, MessageLlmDetail
from web.views.friend.message.memory.update import update_memory

#封装并处理“用户与 AI 角色聊天结束后，所有数据持久化、音频文件保存、统计更新以及副作用触发”的复杂后端逻辑。

class ChatHistoryService:
    @staticmethod
    def save_chat_to_db(
        friend: Friend,
        user_message_text: str,
        ai_response_text: str,
        dumped_input: str,
        final_usage: dict,
        model_usage: dict,
        use_tts: bool,
        accumulated_audio_bytes: list[bytes],
        audio_format: str
    ) -> Message:
        # Token statistics extraction
        # final_usage can be a LangChain UsageMetadata object or a plain dict
        def _get_field(obj, *keys):
            for k in keys:
                # Try attribute access (UsageMetadata object)
                v = getattr(obj, k, None)
                if v:
                    return v
                # Try dict access
                if isinstance(obj, dict):
                    v = obj.get(k)
                    if v:
                        return v
            return 0

        input_tokens  = _get_field(final_usage, 'input_tokens',  'prompt_tokens')
        output_tokens = _get_field(final_usage, 'output_tokens', 'completion_tokens')
        total_tokens  = _get_field(final_usage, 'total_tokens')  or (input_tokens + output_tokens)

        # Log Token Statistics to console
        token_stats = [f"📊 [Token 统计] 与角色 '{friend.character.name}' 的对话:"]
        if model_usage:
            for m_name, m_tokens in model_usage.items():
                m_total = m_tokens['input'] + m_tokens['output']
                token_stats.append(f"   🤖 {m_name}:")
                token_stats.append(f"      Input:  {m_tokens['input']}")
                token_stats.append(f"      Output: {m_tokens['output']}")
                token_stats.append(f"      Total:  {m_total}")
        token_stats.append(f"   [汇总] Input={input_tokens}  Output={output_tokens}  Total={total_tokens}")
        logger.info("\n" + "\n".join(token_stats))

        # Save the accumulated audio to media directory
        audio_relative_path = None
        if use_tts and accumulated_audio_bytes:
            try:
                if audio_format == "wav":
                    # Strip the WAV headers using the wave module and combine raw PCM
                    import wave
                    import io
                    raw_pcm = bytearray()
                    for chunk in accumulated_audio_bytes:
                        try:
                            with wave.open(io.BytesIO(chunk), "rb") as wf:
                                raw_pcm.extend(wf.readframes(wf.getnframes()))
                        except Exception as wave_err:
                            logger.error("Error reading WAV chunk via wave module: %s", wave_err)
                            if len(chunk) > 44:
                                raw_pcm.extend(chunk[44:])
                    # Re-wrap the combined PCM in a fresh WAV header
                    from web.utils.tts import pcm_to_wav
                    final_audio = pcm_to_wav(bytes(raw_pcm), sample_rate=24000)
                else:
                    # MP3 can be concatenated directly
                    final_audio = b"".join(accumulated_audio_bytes)
                    
                # Save file to media/audio_replies/
                filename = f"msg_{uuid.uuid4().hex}.{audio_format}"
                relative_path = f"audio_replies/{filename}"
                full_path = os.path.join(settings.MEDIA_ROOT, "audio_replies", filename)
                os.makedirs(os.path.dirname(full_path), exist_ok=True)
                
                with open(full_path, "wb") as f:
                    f.write(final_audio)
                    
                audio_relative_path = relative_path
            except Exception as e:
                logger.error("Error saving persistent audio file in ChatHistoryService: %s", e, exc_info=True)

        # Save main message log
        new_msg = Message.objects.create(
            friend=friend,
            user_message=user_message_text,
            output=ai_response_text,
            message_type='text',
            audio_file=audio_relative_path
        )

        # Save LLM detail
        MessageLlmDetail.objects.create(
            message=new_msg,
            input=dumped_input,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
        )

        # Update Friend last chat timestamp
        friend.last_chat_time = now()
        friend.save()

        # Increment Character chat count atomically
        from django.db.models import F
        from web.models.character import Character
        Character.objects.filter(id=friend.character_id).update(chat_count=F('chat_count') + 1)

        # Update memory every 10 conversations asynchronously
        total_messages = Message.objects.filter(friend=friend).count()
        if total_messages % 10 == 0:
            threading.Thread(target=update_memory, args=(friend,), daemon=True).start()

        return new_msg

    @staticmethod
    def save_image_message(
        friend: Friend,
        parent_message: Message,
        img_url: str,
        dumped_input: str
    ) -> Message:
        img_msg = Message.objects.create(
            friend=friend,
            reply_to=parent_message,
            user_message="",
            output=img_url,
            message_type='image'
        )
        MessageLlmDetail.objects.create(
            message=img_msg,
            input=dumped_input,
            input_tokens=0,
            output_tokens=0,
            total_tokens=0,
        )
        return img_msg
