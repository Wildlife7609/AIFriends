"""
聊天时的照片：生成、保存，以及给前端看的状态。
在 web 进程的线程池里执行（web/realtime.py），用户正在等，提交后立刻开始。

照片记录（message_type='image'）在模型调用 generate_selfie 时就建好，挂在这一轮对话下面，状态是生成中；
这里生成完把它改成完成（output 是图片路径）或失败（error_code / error_msg）。
web 进程在生成途中重启的话记录会停在生成中，超过 PHOTO_TIMEOUT 就当作失败告诉前端，不会一直转圈。
"""
import logging
import uuid
from datetime import timedelta

from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.utils.timezone import now

from web.models.friend import Message, MessageLlmDetail, MessageStatus
from web.utils.gemini_key import classify_gemini_error, gemini_client
from web.utils.image_models import image_request

logger = logging.getLogger('chat')

# 一张照片正常 4–6 秒；超过 2 分钟还没完成，只可能是生成它的进程已经不在了
PHOTO_TIMEOUT = timedelta(minutes=2)
INTERRUPTED = ('image_interrupted', "This photo couldn't be finished. Please try again.")
NOT_GENERATED = ('image_not_generated', "I couldn't take that photo this time. Try describing a different scene.")
FAILED = ('image_failed', "Something went wrong while taking the photo. Please try again.")


def generate(photo_id: int, scene: str, api_key: str) -> None:
    """按角色固定的外貌描述 + 这次的场景生成照片，用聊天用户自己的 Key。"""
    photo = (Message.objects.select_related('friend__character__detail')
             .filter(id=photo_id, status=MessageStatus.GENERATING).first())
    if photo is None:
        return  # 这一轮对话已经因为出错被删除

    detail = getattr(photo.friend.character, 'detail', None)
    stable_look = detail.image_prompt.strip() if detail else ''
    prompt = f"{stable_look}, {scene}." if stable_look else f"{scene}, high quality, detailed."

    try:
        image_bytes = _draw(prompt, api_key)
    except Exception as e:
        key_error = classify_gemini_error(e)
        if key_error:
            logger.warning("📸 Photo %s failed: %s", photo_id, key_error.code)
            _fail(photo_id, key_error.code, key_error.msg)
        else:
            logger.error("📸 Photo %s failed", photo_id, exc_info=True)
            _fail(photo_id, *FAILED)
        return
    if not image_bytes:
        logger.warning("📸 Photo %s: the model returned no image", photo_id)
        _fail(photo_id, *NOT_GENERATED)
        return

    name = default_storage.save(f"selfies/{uuid.uuid4().hex}.jpg", ContentFile(image_bytes))
    saved = Message.objects.filter(id=photo_id, status=MessageStatus.GENERATING).update(
        output=name, status=MessageStatus.DONE)
    if not saved:
        default_storage.delete(name)  # 生成期间这一轮对话被删除了，图片也不需要了
        return
    MessageLlmDetail.objects.create(message_id=photo_id, input=prompt)
    logger.info("📸 Photo %s saved: %s", photo_id, name)


def status_of(photo: Message) -> tuple[str, str, str]:
    """(状态, 错误代码, 错误原因)。生成中但已超时的报告为失败。"""
    if photo.status == MessageStatus.GENERATING and now() - photo.create_time > PHOTO_TIMEOUT:
        return MessageStatus.FAILED, *INTERRUPTED
    return photo.status, photo.error_code, photo.error_msg


def _draw(prompt: str, api_key: str) -> bytes | None:
    client = gemini_client(api_key)
    model, config = image_request()
    response = client.models.generate_content(model=model, contents=prompt, config=config)
    if response.candidates and response.candidates[0].content and response.candidates[0].content.parts:
        for part in response.candidates[0].content.parts:
            if part.inline_data and part.inline_data.data:
                return part.inline_data.data
    return None


def _fail(photo_id: int, code: str, msg: str) -> None:
    Message.objects.filter(id=photo_id, status=MessageStatus.GENERATING).update(
        status=MessageStatus.FAILED, error_code=code, error_msg=msg)
