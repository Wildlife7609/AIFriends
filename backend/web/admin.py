from django.contrib import admin
from web.models.user import UserProfile
from web.models.character import Character, CharacterDetail
from web.models.friend import Friend, Message, MessageLlmDetail

# Register your models here.


@admin.register(Friend)
class FriendAdmin(admin.ModelAdmin):
    raw_id_fields = ('me', 'character')
    list_display = ('me', 'character', 'create_time')
    ordering = ('-create_time',)
    readonly_fields = ('create_time', 'update_time')


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    raw_id_fields = ('friend',)
    list_display = ('friend', 'user_message', 'create_time')
    ordering = ('-create_time',)
    readonly_fields = ('create_time',)


@admin.register(MessageLlmDetail)
class MessageLlmDetailAdmin(admin.ModelAdmin):
    raw_id_fields = ('message',)
    list_display = ('message', 'total_tokens', 'input_tokens', 'output_tokens')
    ordering = ('-message',)


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    raw_id_fields = ('user',)
    list_display = ('user', 'create_time', 'update_time')
    list_filter = ('create_time',)
    search_fields = ('user__username', 'user__email')
    ordering = ('-create_time',)
    readonly_fields = ('create_time', 'update_time')


@admin.register(Character)
class CharacterAdmin(admin.ModelAdmin):
    raw_id_fields = ('author',)
    list_display = ('author', 'name', 'create_time')
    list_filter = ('author', 'create_time')
    search_fields = ('author__user__username', 'name')
    ordering = ('-create_time',)
    readonly_fields = ('create_time', 'update_time')


@admin.register(CharacterDetail)
class CharacterDetailAdmin(admin.ModelAdmin):
    raw_id_fields = ('character',)
    list_display = ('character',)
    search_fields = ('character__name',)

    def has_delete_permission(self, request, obj=None):
        # Keep Character <-> CharacterDetail 1:1 invariant intact; delete Character instead
        return False
