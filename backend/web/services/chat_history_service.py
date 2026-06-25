import os
import uuid
import threading
from django.conf import settings
from django.utils.timezone import now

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
        use_tts: bool,
        accumulated_audio_bytes: list[bytes],
        audio_format: str
    ) -> Message:
        # Token statistics extraction
        input_tokens = final_usage.get('input_tokens') or final_usage.get('prompt_tokens') or 0
        output_tokens = final_usage.get('output_tokens') or final_usage.get('completion_tokens') or 0
        total_tokens = final_usage.get('total_tokens') or (input_tokens + output_tokens)

        # Print Token Statistics to console
        print(f"\n📊 [Token 统计] 与角色 '{friend.character.name}' 的对话:")
        print(f"   - 输入 Token (Input):  {input_tokens}")
        print(f"   - 输出 Token (Output): {output_tokens}")
        print(f"   - 总计 Token (Total):  {total_tokens}\n")

        # Save the accumulated audio to media directory
        audio_relative_path = None
        if use_tts and accumulated_audio_bytes:
            try:
                if audio_format == "wav":
                    # Strip the 44-byte WAV headers and combine raw PCM
                    raw_pcm = bytearray()
                    for chunk in accumulated_audio_bytes:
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
                print(f"Error saving persistent audio file in ChatHistoryService: {e}")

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
        user_message_text: str,
        img_url: str,
        dumped_input: str
    ) -> Message:
        img_msg = Message.objects.create(
            friend=friend,
            user_message=user_message_text,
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
