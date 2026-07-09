from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.friend import Friend

class FriendRemoveView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            friend_id = request.data.get('friend_id')
            if not friend_id:
                return Response({
                    'result': False,
                    'msg': 'friend_id is required.'
                }, status=400)

            try:
                # Only allow user to delete their own friend
                friend = Friend.objects.get(id=friend_id, me__user=request.user)
            except Friend.DoesNotExist:
                return Response({
                    'result': False,
                    'msg': 'Friend not found or you do not have permission to remove it.'
                }, status=404)

            # Delete the Friend relation (will cascade delete its Messages).
            # The signals defined in web/signals.py will automatically clean up the files.
            friend.delete()

            return Response({
                'result': True,
                'msg': 'Friend removed successfully.'
            })

        except Exception as e:
            return Response({
                'result': False,
                'msg': str(e)
            }, status=500)
