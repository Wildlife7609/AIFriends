import logging
import threading
from django.db import transaction
from django.db.models import F
from django.utils.timezone import now

from web.models.character import Character
from web.models.friend import Friend, Message, MessageLlmDetail
from web.views.friend.message.memory.update import update_memory

logger = logging.getLogger('chat')


def _get_token_field(obj, *keys):
    for k in keys:
        v = getattr(obj, k, None) if not isinstance(obj, dict) else obj.get(k)
        if v:
            return v
    return 0


class ChatHistoryService:
    @staticmethod
    @transaction.atomic
    def save_chat_to_db(
        friend: Friend,
        user_message_text: str,
        ai_response_text: str,
        dumped_input: str,
        final_usage: dict,
        model_usage: dict,
        api_key: str,
    ) -> Message:
        input_tokens = _get_token_field(final_usage, 'input_tokens', 'prompt_tokens')
        output_tokens = _get_token_field(final_usage, 'output_tokens', 'completion_tokens')
        total_tokens = _get_token_field(final_usage, 'total_tokens') or (input_tokens + output_tokens)

        # Log Token Statistics only when INFO logging is enabled
        if logger.isEnabledFor(logging.INFO):
            char_name = getattr(getattr(friend, 'character', None), 'name', f"ID:{friend.character_id}")
            token_stats = [f"📊 [Token 统计] 与角色 '{char_name}' 的对话:"]
            if model_usage:
                for m_name, m_tokens in model_usage.items():
                    m_total = m_tokens['input'] + m_tokens['output']
                    token_stats.append(f"   🤖 {m_name}: Input={m_tokens['input']}, Output={m_tokens['output']}, Total={m_total}")
            token_stats.append(f"   [汇总] Input={input_tokens}  Output={output_tokens}  Total={total_tokens}")
            logger.info("\n" + "\n".join(token_stats))

        # Save main message log
        new_msg = Message.objects.create(
            friend=friend,
            user_message=user_message_text,
            output=ai_response_text,
            message_type='text',
        )

        # Save LLM audit detail
        MessageLlmDetail.objects.create(
            message=new_msg,
            input=dumped_input,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
        )

        # Update Friend last chat timestamp and increment message count atomically
        current_time = now()
        Friend.objects.filter(id=friend.id).update(
            last_chat_time=current_time,
            message_count=F('message_count') + 1,
        )
        # 同步 Python 内存实例（避免产生额外的 SELECT 查询以保持高性能）
        friend.message_count = (friend.message_count or 0) + 1
        friend.last_chat_time = current_time

        # Increment Character chat count atomically
        Character.objects.filter(id=friend.character_id).update(chat_count=F('chat_count') + 1)

        # Update memory every 10 conversations asynchronously after transaction commits
        if friend.message_count and friend.message_count % 10 == 0:
            transaction.on_commit(
                lambda: threading.Thread(target=update_memory, args=(friend, api_key), daemon=True).start()
            )

        return new_msg

    @staticmethod
    def save_image_message(
        friend: Friend,
        parent_message: Message | None,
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
        )
        return img_msg
