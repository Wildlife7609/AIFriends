import os
from django.conf import settings
from django.http import HttpResponse

def index(request):
    index_html_path = os.path.join(settings.BASE_DIR, 'static/frontend/index.html')
    if os.path.exists(index_html_path):
        with open(index_html_path, 'r', encoding='utf-8') as f:
            return HttpResponse(f.read())
    return HttpResponse("Frontend build not found. Please run npm run build in frontend directory.", status=500)
