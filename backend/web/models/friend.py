from django.core.files.storage import default_storage
from django.db import models
from web.models.user import UserProfile
from django.utils.timezone import localtime
from web.models.character import Character


class Friend(models.Model):
    me = models.ForeignKey(UserProfile, on_delete=models.CASCADE)
    character = models.ForeignKey(Character, on_delete=models.CASCADE)
    memory = models.TextField(default="", max_length=5000, blank=True)
    last_chat_time = models.DateTimeField(null=True, blank=True)  # Updated on each new message
    message_count = models.IntegerField(default=0)
    create_time = models.DateTimeField(auto_now_add=True)
    update_time = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('me', 'character')

    def __str__(self):
        return f"{self.character.name} - {self.me.user.username} - {localtime(self.create_time).strftime('%Y-%m-%d %H:%M:%S')}"


class MessageStatus(models.TextChoices):
    """
    一轮对话在请求一进来就先存一条 GENERATING 的记录，生成完再改成 DONE（失败则删除）；
    这样照片等附属内容从一开始就能挂在它下面。照片记录自己也有状态：生成中 / 完成 / 失败。
    构建模型上下文和读取聊天记录时只用 DONE 的记录。
    """
    GENERATING = 'generating', 'Generating'
    DONE = 'done', 'Done'
    FAILED = 'failed', 'Failed'  # 只用于照片：失败原因在 error_code / error_msg


class Message(models.Model):
    friend = models.ForeignKey(Friend, on_delete=models.CASCADE, related_name='messages')
    reply_to = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='replies')
    user_message = models.TextField(max_length=500, blank=True)
    output = models.TextField(max_length=5000, blank=True, default='')
    message_type = models.CharField(
        max_length=10,
        default='text',
        choices=[('text', 'Text'), ('image', 'Image')]
    )
    image_file = models.CharField(max_length=255, blank=True, default='')
    audio_file = models.CharField(max_length=255, blank=True, null=True)
    status = models.CharField(max_length=12, choices=MessageStatus.choices, default=MessageStatus.DONE)
    error_code = models.CharField(max_length=50, blank=True, default='')
    error_msg = models.TextField(blank=True, default='')
    create_time = models.DateTimeField(auto_now_add=True)

    @property
    def image_url(self) -> str:
        return default_storage.url(self.image_file) if self.image_file else ''

    def __str__(self):
        return f"{self.friend.character.name} - {self.friend.me.user.username} - {self.user_message[:50]} - {localtime(self.create_time).strftime('%Y-%m-%d %H:%M:%S')}"


class MessageLlmDetail(models.Model):
    """
    One-to-One extension of Message that stores LLM audit/billing data.
    Kept in a separate table so that high-frequency read queries on Message
    (chat history loading, context building) never have to load these
    large and infrequently accessed columns.
    """
    message = models.OneToOneField(Message, on_delete=models.CASCADE, related_name='llm_detail')
    input = models.TextField(max_length=10000, blank=True, default='')
    input_tokens = models.IntegerField(default=0)
    output_tokens = models.IntegerField(default=0)
    total_tokens = models.IntegerField(default=0)

    def __str__(self):
        return f"LLM Detail for Message {self.message_id} (tokens: {self.total_tokens})"
