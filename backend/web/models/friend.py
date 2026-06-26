from django.db import models
from web.models.user import UserProfile
from django.utils.timezone import now, localtime
from web.models.character import Character


class Friend(models.Model):
    me = models.ForeignKey(UserProfile, on_delete=models.CASCADE)
    character = models.ForeignKey(Character, on_delete=models.CASCADE)
    memory = models.TextField(default="", max_length=5000, blank=True, null=True)
    tts_config = models.JSONField(default=dict, blank=True)
    last_chat_time = models.DateTimeField(null=True, blank=True)  # Updated on each new message
    create_time = models.DateTimeField(default=now)
    update_time = models.DateTimeField(default=now)

    class Meta:
        unique_together = ('me', 'character')

    def __str__(self):
        return f"{self.character.name} - {self.me.user.username} - {localtime(self.create_time).strftime('%Y-%m-%d %H:%M:%S')}"


class Message(models.Model):
    friend = models.ForeignKey(Friend, on_delete=models.CASCADE, related_name='messages')
    reply_to = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='replies')
    user_message = models.TextField(max_length=500, blank=True)
    output = models.TextField(max_length=500)
    message_type = models.CharField(
        max_length=10,
        default='text',
        choices=[('text', 'Text'), ('image', 'Image')]
    )
    audio_file = models.CharField(max_length=255, blank=True, null=True)
    create_time = models.DateTimeField(default=now)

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
