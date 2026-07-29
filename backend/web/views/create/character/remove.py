from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.character import Character

class CharacterRemoveView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            character_id = request.data.get('character_id')
            if not character_id:
                return Response({
                    'result': False,
                    'msg': 'Character ID is required.'
                }, status=400)

            try:
                # Ensure only the author can delete their own character
                character = Character.objects.get(id=character_id, author__user=request.user)
            except Character.DoesNotExist:
                return Response({
                    'result': False,
                    'msg': 'Character not found or you do not have permission to delete it.'
                }, status=404)

            # Delete the character from the database.
            # Django signals in web/signals.py will automatically:
            # 1. Clean up all related users' chat messages' audio and selfie files.
            # 2. Clean up character profile photo and background image files.
            # 3. Clean up the LanceDB vector background settings index.
            character.delete()

            return Response({
                'result': True,
                'msg': 'Character deleted successfully!'
            })

        except Exception as e:
            import logging
            logging.getLogger('django').error("RemoveCharacter exception: %s", e, exc_info=True)
            return Response({
                'result': False,
                'msg': 'An internal server error occurred while deleting character. Please try again later.'
            }, status=500)
