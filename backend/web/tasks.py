"""
所有后台任务都在这里定义（Django 自带的任务框架，配置见 settings.TASKS）。

- 任务存在数据库里，由单独的 worker 进程执行（python manage.py db_worker），Web 进程重启不会丢任务。
- 在事务里投递的任务，事务提交后 worker 才看得到；事务回滚，任务也一起撤销。所以不需要 transaction.on_commit。
- 参数只放 ID 和文件名，不放 API Key 或大段文本：执行时再从数据库读最新的数据和用户的 Key，任务表里不留密钥。
- 这里只是入口，具体逻辑在 services 里，方便单独测试。
"""
import logging

from django.core.files.storage import default_storage
from django.tasks import task

from web.services import lore_service, memory_service
from web.utils import vector_db

logger = logging.getLogger(__name__)


@task
def index_character_lore(character_id: int) -> None:
    """用作者的 Key 给背景资料建向量索引。"""
    lore_service.run_indexing(character_id)


def schedule_lore_indexing(character_id: int) -> None:
    """标记为 pending 并投递索引任务。要在保存完角色之后调用，否则 character.save() 会把状态写回旧值。"""
    lore_service.mark_pending(character_id)
    index_character_lore.enqueue(character_id)


@task
def update_friend_memory(friend_id: int) -> None:
    """根据最近的对话更新长期记忆。"""
    memory_service.update_memory_for_friend(friend_id)


@task
def delete_lore_index(character_id: int) -> None:
    """角色删除后，删掉它的向量索引。"""
    vector_db.delete_character_lore_index(character_id)


@task
def delete_storage_files(names: list[str]) -> None:
    """删除存储（本地或 GCS）里不再使用的文件。某个文件删除失败时继续删其他的，最后再报错（任务记为失败）。"""
    failed = []
    for name in names:
        try:
            if name and default_storage.exists(name):
                default_storage.delete(name)
                logger.info("Deleted stored file: %s", name)
        except Exception:
            logger.error("Failed to delete stored file: %s", name, exc_info=True)
            failed.append(name)
    if failed:
        raise RuntimeError(f"Failed to delete {len(failed)} file(s): {failed}")
