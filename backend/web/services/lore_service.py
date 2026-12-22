"""
背景资料（lore）的索引流程：投递、执行，以及判断是否被中断。
向量怎么存在 web/utils/vector_db.py，这里只管业务状态。

- schedule_indexing：作者保存背景资料后调用，标记 pending 并投递后台任务。
  投递写在调用方的事务里：事务回滚，任务也一起撤销；提交后 worker 才看得到，读到的一定是新内容。
- run_indexing：worker 执行的内容，用作者自己的 Key 建索引。
- display_status：给前端看的状态。worker 被杀（部署、OOM）时状态会停在 pending/indexing，
  长时间没有进展就报告为失败，作者点 Retry 或原样保存都能重新索引。
"""
import logging
from datetime import timedelta

from django.utils.timezone import now

from web.models.character import Character, CharacterDetail, LoreStatus
from web.utils import vector_db
from web.utils.gemini_key import GeminiKeyError, classify_gemini_error, get_user_gemini_key

logger = logging.getLogger('chat')

# 这么久没有进展（投递、开始、每处理完一批都会更新时间）就当作被中断。
# 一批 15 段的 embedding 通常几秒；排队等前面的大任务也很少超过几分钟
STALE_AFTER = timedelta(minutes=10)
INTERRUPTED_MSG = "Indexing was interrupted. Please click Retry."
BATCH_SIZE = 15


def schedule_indexing(character_id: int) -> None:
    """标记为 pending 并投递索引任务。要在保存完角色之后调用，否则 character.save() 会把状态写回旧值。"""
    from web.tasks import index_character_lore  # web.tasks 依赖本模块，这里延迟导入避免循环
    _set_status(character_id, LoreStatus.PENDING)
    index_character_lore.enqueue(character_id)


def is_interrupted(character: Character) -> bool:
    if character.lore_status == LoreStatus.INDEXING and character.lore_status_at is None:
        return True  # 加上时间戳之前就卡在 indexing 的旧数据：那个线程早就不在了
    if character.lore_status not in (LoreStatus.PENDING, LoreStatus.INDEXING) or character.lore_status_at is None:
        return False  # 没有背景资料的角色一直是 pending、没有时间戳，不算中断
    return now() - character.lore_status_at > STALE_AFTER


def display_status(character: Character) -> tuple[str, str]:
    """(状态, 错误原因)。被中断的索引报告为 failed，前端会显示 Retry 按钮、停止轮询。"""
    if is_interrupted(character):
        return LoreStatus.FAILED, INTERRUPTED_MSG
    return character.lore_status, character.lore_error


def needs_indexing(character: Character, old_lore: str, new_lore: str) -> bool:
    """内容变了要重新索引；上次失败或被中断时，原样保存也重新索引（这就是 Retry）。"""
    return old_lore != new_lore or display_status(character)[0] == LoreStatus.FAILED


def run_indexing(character_id: int, *, api_key: str | None = None) -> None:
    """建索引（worker 里执行）。api_key 不传时用作者自己的 Key。"""
    raw_text = _current_lore(character_id)
    character = Character.objects.select_related('author__user').filter(id=character_id).first()
    if character is None or raw_text is None:
        logger.info("Lore indexing skipped: character %s no longer exists", character_id)
        return

    _set_status(character_id, LoreStatus.INDEXING)
    try:
        chunks = vector_db.chunk_text(raw_text)
        vectors: list[list[float]] = []
        if chunks:  # 清空背景资料只需要删除旧索引，不调用 AI，所以不需要 Key
            api_key = api_key or get_user_gemini_key(character.author.user)
            for start in range(0, len(chunks), BATCH_SIZE):
                if _current_lore(character_id) != raw_text:
                    logger.info("Lore indexing for character %s stopped: lore changed or character deleted", character_id)
                    return  # 新内容已经投递了新任务，由它来更新状态
                vectors += vector_db.get_embeddings(chunks[start:start + BATCH_SIZE], api_key)
                _set_status(character_id, LoreStatus.INDEXING)  # 记录进展，避免被当作中断
        if _current_lore(character_id) != raw_text:
            logger.info("Lore indexing for character %s stopped: lore changed or character deleted", character_id)
            return
        # 先算完新向量再删旧索引：中途失败（网络、Key 失效等）时保留原有可用索引
        vector_db.delete_character_lore_index(character_id)
        if chunks:
            vector_db.add_lore_chunks(character_id, chunks, vectors)
        _set_status(character_id, LoreStatus.SUCCESS)
    except Exception as e:
        key_error = e if isinstance(e, GeminiKeyError) else classify_gemini_error(e)
        if key_error:
            logger.warning("Lore indexing for character %s failed: %s", character_id, key_error.code)
        else:
            logger.error("Lore indexing for character %s failed", character_id, exc_info=True)
        if _current_lore(character_id) == raw_text:
            _set_status(character_id, LoreStatus.FAILED, key_error.msg if key_error else f"{type(e).__name__}: {e}")


def _current_lore(character_id: int) -> str | None:
    """数据库里现在的背景资料；角色（或它的详情）已删除时返回 None。"""
    return CharacterDetail.objects.filter(character_id=character_id).values_list('lore_text', flat=True).first()


def _set_status(character_id: int, status: str, error: str = '') -> None:
    Character.objects.filter(id=character_id).update(lore_status=status, lore_error=error, lore_status_at=now())
