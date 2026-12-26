"""Character domain HTTP views (thin routes: parse_input -> service -> Response)."""
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from web.serializers.character import (
    CharacterCreateInput,
    CharacterGetSingleQuery,
    CharacterListQuery,
    CharacterPreviewImageInput,
    CharacterRemoveInput,
    CharacterUpdateInput,
    HomepageListQuery,
    character_card_to_dict,
    character_detail_to_dict,
    character_status_to_dict,
)
from web.serializers.common import parse_input
from web.services import character_service


class CharacterCreateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        data = parse_input(CharacterCreateInput, request.data)
        character = character_service.create_character(request.user, data)
        return Response({
            'result': True,
            'msg': 'Character created successfully!',
            'data': {'id': character.id},
        })


class CharacterUpdateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        data = parse_input(CharacterUpdateInput, request.data)
        character = character_service.update_character(request.user, data)
        return Response({
            'result': True,
            'msg': 'Character updated successfully!',
            'data': {'id': character.id},
        })


class CharacterGetSingleView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        query = parse_input(CharacterGetSingleQuery, request.query_params)
        only_status = query['only_status']
        character, lore_status, lore_error = character_service.get_character_for_author(
            request.user, query['character_id'], only_status=only_status
        )
        payload = (
            character_status_to_dict(character, lore_status, lore_error)
            if only_status
            else character_detail_to_dict(character, lore_status, lore_error)
        )
        return Response({'result': True, 'msg': 'Success', 'data': payload})


class CharacterGetListView(APIView):
    # 与前端空间页的 requiresAuth 保持一致
    permission_classes = [IsAuthenticated]

    def get(self, request):
        query = parse_input(CharacterListQuery, request.query_params)
        user_profile, characters = character_service.list_characters_for_space(
            request.user, query['user_id'], query['items_count']
        )
        return Response({
            'result': True,
            'msg': 'Success',
            'user_profile': user_profile.to_dict(),
            'data': [character_card_to_dict(c) for c in characters],
        })


class CharacterRemoveView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        data = parse_input(CharacterRemoveInput, request.data)
        character_service.remove_character(request.user, data['character_id'])
        return Response({'result': True, 'msg': 'Character deleted successfully!'})


class CharacterPreviewImageView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        data = parse_input(CharacterPreviewImageInput, request.data)
        image_base64 = character_service.generate_preview_image(request.user, data['image_prompt'])
        return Response({'result': True, 'image_base64': image_base64})


class HomepageIndexView(APIView):
    def get(self, request):
        query = parse_input(HomepageListQuery, request.query_params)
        characters = character_service.list_public_characters(
            items_count=query['items_count'],
            search_query=query['search_query'],
        )
        return Response({
            'result': True,
            'msg': 'Success',
            'data': [character_card_to_dict(c) for c in characters],
        })
