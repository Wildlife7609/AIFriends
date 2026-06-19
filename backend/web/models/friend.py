from django.db import models
from web.models.user import UserProfile
from django.utils.timezone import now, localtime
from web.models.character import Character


class Friend(models.Model):
    me = models.ForeignKey(UserProfile, on_delete=models.CASCADE)
    character = models.ForeignKey(Character, on_delete=models.CASCADE)
    memory = models.TextField(default="", max_length=5000, blank=True, null=True)
    last_chat_time = models.DateTimeField(null=True, blank=True)  # Updated on each new message
    create_time = models.DateTimeField(default=now)
    update_time = models.DateTimeField(default=now)

    class Meta:
        unique_together = ('me', 'character')

    def __str__(self):
        return f"{self.character.name} - {self.me.user.username} - {localtime(self.create_time).strftime('%Y-%m-%d %H:%M:%S')}"


class Message(models.Model):
    friend = models.ForeignKey(Friend, on_delete=models.CASCADE, related_name='messages')
    user_message = models.TextField(max_length=500)
    input = models.TextField(max_length=10000)
    output = models.TextField(max_length=500)
    input_tokens = models.IntegerField(default=0)
    output_tokens = models.IntegerField(default=0)
    total_tokens = models.IntegerField(default=0)
    message_type = models.CharField(
        max_length=10, 
        default='text', 
        choices=[('text', 'Text'), ('image', 'Image')]
    )
    create_time = models.DateTimeField(default=now)

    def __str__(self):
        return f"{self.friend.character.name} - {self.friend.me.user.username} - {self.user_message[:50]} - {localtime(self.create_time).strftime('%Y-%m-%d %H:%M:%S')}"
