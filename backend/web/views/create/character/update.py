from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from web.models.character import Character
from django.utils.timezone import now

class CharacterUpdateView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        try:
            # 1. Get Character ID
            character_id = request.data.get('character_id')
            if not character_id:
                return Response({
                    'result': False,
                    'msg': 'Character ID is required.'
                })
            
            # 2. Find Character and Verify Ownership
            try:
                character = Character.objects.get(id=character_id, author__user=request.user)
            except Character.DoesNotExist:
                return Response({
                    'result': False,
                    'msg': 'Character not found or you do not have permission to edit it.'
                })

            # 3. Update Text Fields (only if provided in request)
            if 'name' in request.data:
                character.name = request.data.get('name', '').strip()
            
            if 'profile' in request.data:
                character.profile = request.data.get('profile', '').strip()[:100000]
                
            if 'prompt' in request.data:
                character.prompt = request.data.get('prompt', '').strip()
                
            if 'greeting' in request.data:
                character.greeting = request.data.get('greeting', '').strip()[:500]
                
            if 'tags' in request.data:
                character.tags = request.data.get('tags', '').strip()[:500]
                
            if 'voice_id' in request.data:
                character.voice_id = request.data.get('voice_id', '').strip()[:100]

            if 'model_provider' in request.data:
                character.model_provider = request.data.get('model_provider', 'gemini').strip()[:50]

            if 'is_public' in request.data:
                is_public_raw = request.data.get('is_public')
                character.is_public = str(is_public_raw).lower() == 'true'

            # ---------- lore 文本处理（支持 GB18030） ----------
            import chardet
            lore_changed = False
            # 支持两种方式：直接字段或上传文件
            # ---------- lore 文本处理（支持 GB18030，限制大小） ----------
            if 'lore_file' in request.FILES:
                # 读取二进制并检测大小（默认10 MB）
                raw_bytes = request.FILES['lore_file'].read()
                MAX_SIZE = 10 * 1024 * 1024  # 10 MB
                if len(raw_bytes) > MAX_SIZE:
                    return Response({
                        'result': False,
                        'msg': f'Uploaded file exceeds the maximum allowed size of {MAX_SIZE // (1024*1024)} MB.'
                    })
                # 检测并解码字符集
                try:
                    new_lore = raw_bytes.decode('utf-8')
                except UnicodeDecodeError:
                    detected = chardet.detect(raw_bytes)
                    encoding = detected.get('encoding') or 'utf-8'
                    new_lore = raw_bytes.decode(encoding, errors='replace')
                new_lore = new_lore.strip()
            else:
                new_lore = request.data.get('lore_text', '').strip()

            if character.lore_text != new_lore or character.lore_status == 'failed':
                character.lore_text = new_lore
                character.lore_status = 'pending'
                lore_changed = True

            # 4. Update File Fields (only if new files are uploaded)
            if 'photo' in request.FILES:
                character.photo = request.FILES.get('photo')
                
            if 'background_image' in request.FILES:
                character.background_image = request.FILES.get('background_image')

            # 5. Update timestamp and save
            character.update_time = now()
            character.save()

            if lore_changed:
                from web.utils.vector_db import index_character_lore
                index_character_lore(character.id, character.lore_text)

            return Response({
                'result': True,
                'msg': 'Character updated successfully!',
                'data': {
                    'id': character.id
                }
            })
            
        except Exception as e:
            return Response({
                'result': False,
                'msg': str(e)
            })
