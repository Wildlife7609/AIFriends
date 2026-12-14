"""
一轮对话在数据库里的生命周期：
    start_turn   请求一进来就存一条 GENERATING 的记录（这样照片等附属内容一开始就能挂在它下面）
    finish_turn  回复生成完（或被用户打断时已生成一部分）：写入文字、token 统计、计数，状态改为 DONE
    discard_turn 回复失败：删除这条记录（挂在下面的照片记录一起级联删除），不留下空回复
构建模型上下文和读取聊天记录时只用 DONE 的记录（见 AgentService.get_initial_messages、GetHistoryView）。
"""
import logging

from django.db import transaction
from django.db.models import F
from django.utils.timezone import now

from web.models.character import Character
from web.models.friend import Friend, Message, MessageLlmDetail, MessageStatus
from web.tasks import update_friend_memory

logger = logging.getLogger('chat')

MEMORY_UPDATE_EVERY = 10  # 每聊这么多轮更新一次长期记忆


def start_turn(friend: Friend, user_message_text: str) -> Message:
    return Message.objects.create(
        friend=friend, user_message=user_message_text, output='', status=MessageStatus.GENERATING,
    )


def start_photo(turn: Message) -> Message:
    """这一轮要发照片：先建一条生成中的照片记录，生成完由 photo_service 填上图片或失败原因。"""
    return Message.objects.create(
        friend_id=turn.friend_id, reply_to=turn, user_message='', output='',
        message_type='image', status=MessageStatus.GENERATING,
    )


@transaction.atomic
def finish_turn(turn: Message, ai_response_text: str, dumped_input: str, usage: dict, model_usage: dict) -> Message:
    input_tokens = usage.get('input_tokens', 0)
    output_tokens = usage.get('output_tokens', 0)
    if logger.isEnabledFor(logging.INFO):
        lines = [f"📊 [Token 统计] friend={turn.friend_id}"]
        lines += [f"   🤖 {name}: Input={t['input']}, Output={t['output']}" for name, t in model_usage.items()]
        lines.append(f"   [汇总] Input={input_tokens}  Output={output_tokens}")
        logger.info("\n" + "\n".join(lines))

    turn.output = ai_response_text
    turn.status = MessageStatus.DONE
    turn.save(update_fields=['output', 'status'])
    MessageLlmDetail.objects.create(
        message=turn, input=dumped_input,
        input_tokens=input_tokens, output_tokens=output_tokens, total_tokens=input_tokens + output_tokens,
    )

    # 计数用 F() 原子自增：同一个用户可能同时开着几个窗口聊天
    Friend.objects.filter(id=turn.friend_id).update(last_chat_time=now(), message_count=F('message_count') + 1)
    Character.objects.filter(id=turn.friend.character_id).update(chat_count=F('chat_count') + 1)
    message_count = Friend.objects.values_list('message_count', flat=True).get(id=turn.friend_id)

    # 每 10 轮在后台更新长期记忆（执行时才取聊天用户的 Key）。在这个事务里投递，消息存成功才会执行
    if message_count % MEMORY_UPDATE_EVERY == 0:
        update_friend_memory.enqueue(turn.friend_id)
    return turn


def discard_turn(turn: Message) -> None:
    Message.objects.filter(id=turn.id).delete()
